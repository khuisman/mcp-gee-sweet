"""Tests for GMAIL_SEND=confirm (#1081): a send saves a draft and delivers it only
after the user confirms it in a form elicitation."""

import base64
import itertools
import json
import time
from contextlib import asynccontextmanager
from email import message_from_bytes, policy
from email.message import Message
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import anyio
import pytest
from mcp import Client
from mcp.server import request_state as request_state_module
from mcp.server.elicitation import (
    AcceptedElicitation,
    CancelledElicitation,
    DeclinedElicitation,
)
from mcp.server.mcpserver import MCPServer
from mcp.shared.exceptions import MCPError, NoBackChannelError
from mcp.types import (
    ClientCapabilities,
    ElicitationCapability,
    ElicitRequestFormParams,
    ElicitResult,
    FormElicitationCapability,
    InputRequiredResult,
    UrlElicitationCapability,
)

from mcp_gee_sweet.tools import gmail as gmail_module

PRIMARY = "me@corp.example"


def _payload(part: Message) -> dict:
    """A parsed MIME part in the shape Gmail's format='full' returns it."""
    headers = [{"name": k, "value": str(v)} for k, v in part.items()]
    if part.is_multipart():
        return {
            "mimeType": part.get_content_type(),
            "filename": "",
            "headers": headers,
            "body": {"size": 0},
            "parts": [_payload(p) for p in part.get_payload()],
        }
    data = part.get_payload(decode=True) or b""
    filename = part.get_filename() or ""
    body: dict = {"size": len(data)}
    if filename:
        body["attachmentId"] = f"att-{filename}"
    else:
        body["data"] = base64.urlsafe_b64encode(data).decode()
    return {
        "mimeType": part.get_content_type(),
        "filename": filename,
        "headers": headers,
        "body": body,
    }


class _Exec:
    def __init__(self, fn):
        self._fn = fn

    def execute(self, **_kwargs):
        return self._fn()


class FakeGmail:
    """A stateful stand-in for the Gmail API calls the send tools make. Drafts keep
    their raw message; each create or update gives the draft a new message ID, and a
    full read stamps From the way Gmail does (both checked live, #1081)."""

    _http = SimpleNamespace(credentials=None)

    def __init__(self, *, primary=PRIMARY, aliases=()):
        self.primary = primary
        self.aliases = list(aliases)
        self.drafts_store: dict[str, dict] = {}
        self.created: list[str] = []
        self.delivered: list[dict] = []
        self._ids = itertools.count(1)
        self.original = {
            "id": "orig-1",
            "threadId": "thread-orig",
            "labelIds": ["INBOX"],
            "payload": {
                "headers": [
                    {"name": "From", "value": "Alice <alice@corp.example>"},
                    {"name": "To", "value": PRIMARY},
                    {"name": "Subject", "value": "Lunch"},
                    {"name": "Message-ID", "value": "<orig@mail>"},
                ]
            },
        }

    # Resource chain
    def users(self):
        return self

    def settings(self):
        return self

    def sendAs(self):
        return self

    def list(self, userId):
        entries = [{"sendAsEmail": self.primary, "isPrimary": True}]
        entries += [{"sendAsEmail": a} for a in self.aliases]
        return _Exec(lambda: {"sendAs": entries})

    def getProfile(self, userId):
        return _Exec(lambda: {"emailAddress": self.primary})

    def drafts(self):
        return _Drafts(self)

    def messages(self):
        return _Messages(self)

    # Helpers
    def new_id(self, prefix):
        return f"{prefix}-{next(self._ids)}"

    def store_draft(self, message: dict) -> dict:
        draft_id = self.new_id("draft")
        self.created.append(draft_id)
        self.drafts_store[draft_id] = {
            "raw": message["raw"],
            "threadId": message.get("threadId") or self.new_id("thread"),
            "message_id": self.new_id("msg"),
        }
        return self.draft_stub(draft_id)

    def draft_stub(self, draft_id):
        d = self.drafts_store[draft_id]
        return {"id": draft_id, "message": {"id": d["message_id"], "threadId": d["threadId"]}}

    def edit_draft(self, draft_id):
        """What update_draft does to a draft: same ID, new message ID."""
        self.drafts_store[draft_id]["message_id"] = self.new_id("msg")

    def parsed(self, raw: str) -> Message:
        # policy.default decodes RFC 2047 header words, as Gmail's API does.
        data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        return message_from_bytes(data, policy=policy.default)


class _Drafts:
    def __init__(self, fake: FakeGmail):
        self.fake = fake

    def create(self, userId, body):
        return _Exec(lambda: self.fake.store_draft(body["message"]))

    def get(self, userId, id, format):
        def run():
            if id not in self.fake.drafts_store:
                raise Exception(f"Requested entity was not found: {id}")
            d = self.fake.drafts_store[id]
            stub = self.fake.draft_stub(id)
            if format == "minimal":
                return stub
            msg = self.fake.parsed(d["raw"])
            if "From" not in msg:
                msg["From"] = self.fake.primary
            stub["message"].update(labelIds=["DRAFT"], payload=_payload(msg))
            return stub

        return _Exec(run)

    def send(self, userId, body):
        def run():
            d = self.fake.drafts_store.pop(body["id"])
            self.fake.delivered.append({"via": "drafts.send", "draft_id": body["id"], **d})
            return {"id": self.fake.new_id("sent"), "threadId": d["threadId"], "labelIds": ["SENT"]}

        return _Exec(run)


class _Messages:
    def __init__(self, fake: FakeGmail):
        self.fake = fake

    def get(self, userId, id, format):
        if format == "raw":
            # forward_message reads the original whole (#1206).
            return _Exec(
                lambda: {
                    "id": self.fake.original["id"],
                    "threadId": self.fake.original["threadId"],
                    "raw": _original_raw(),
                }
            )
        return _Exec(lambda: self.fake.original)

    def send(self, userId, body):
        def run():
            self.fake.delivered.append({"via": "messages.send", **body})
            return {"id": self.fake.new_id("sent"), "threadId": "t", "labelIds": ["SENT"]}

        return _Exec(run)


def _tools():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    gmail_module.register(tool)
    return captured


TOOLS = _tools()

_FORM = ClientCapabilities(elicitation=ElicitationCapability(form=FormElicitationCapability()))


def _ctx(fake, *, capabilities=_FORM, can_send=True, answer=None):
    """A tool Context whose client declares `capabilities` and answers the
    confirmation with `answer` (a result, or an exception to raise)."""
    ctx = MagicMock()
    ctx.request_context.lifespan_context = SimpleNamespace(
        gmail_service=fake, gmail_own_addresses=None, gmail_primary_address=None
    )
    ctx.request_context.session = SimpleNamespace(
        can_send_request=can_send, client_capabilities=capabilities
    )
    if isinstance(answer, BaseException):
        ctx.elicit = AsyncMock(side_effect=answer)
    else:
        ctx.elicit = AsyncMock(return_value=answer)
    return ctx


def _yes():
    return AcceptedElicitation(data=gmail_module._SendConfirmation(send=True))


def _preview(**overrides):
    fields = {
        "draft_id": "d",
        "message_id": "m",
        "thread_id": "t",
        "label_ids": ["DRAFT"],
        "from_": PRIMARY,
        "to": "bob@corp.example",
        "cc": None,
        "bcc": None,
        "subject": "Hi",
        "body_plain": "Hello",
        "body_html_text": None,
        "attachment_names": [],
    }
    fields.update(overrides)
    return gmail_module._DraftPreview(**fields)


@pytest.fixture(autouse=True)
def _confirm_mode(monkeypatch):
    monkeypatch.setattr(gmail_module, "GMAIL_SEND", "confirm")
    monkeypatch.setattr(gmail_module, "GMAIL_SEND_WARN_RECIPIENTS", 10)


async def _send_message(fake, ctx, **overrides):
    kwargs = {"to": "bob@corp.example", "subject": "Hi", "body": "Hello Bob", "ctx": ctx}
    kwargs.update(overrides)
    return await TOOLS["send_message"](**kwargs)


class TestSendMessageConfirm:
    async def test_accept_sends_the_draft(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=_yes())

        result = await _send_message(fake, ctx)

        assert result["sent"] is True
        assert result["id"].startswith("sent-")
        assert [d["via"] for d in fake.delivered] == ["drafts.send"]
        assert result["draft_id"] == fake.delivered[0]["draft_id"]
        ctx.elicit.assert_awaited_once()

    @pytest.mark.parametrize(
        ("answer", "reason"),
        [
            (DeclinedElicitation(), "declined"),
            (CancelledElicitation(), "cancelled"),
            (AcceptedElicitation(data=gmail_module._SendConfirmation(send=False)), "declined"),
            (ValueError("accepted with no content"), "error"),
            (NoBackChannelError("elicitation/create"), "no_elicitation"),
        ],
    )
    async def test_anything_but_an_explicit_yes_holds_the_draft(self, answer, reason):
        fake = FakeGmail()

        result = await _send_message(fake, _ctx(fake, answer=answer))

        assert result["sent"] is False
        assert result["reason"] == reason
        assert fake.delivered == []
        assert result["draft_id"] in fake.drafts_store
        assert "Drafts folder" in result["note"]

    async def test_timeout_holds_the_draft(self, monkeypatch):
        monkeypatch.setattr(gmail_module, "_CONFIRM_TIMEOUT_SECONDS", 0.05)
        fake = FakeGmail()
        ctx = _ctx(fake)

        async def never_answers(*_args, **_kwargs):
            await anyio.sleep(10)

        ctx.elicit = never_answers

        result = await _send_message(fake, ctx)

        assert result["sent"] is False
        assert result["reason"] == "timeout"
        assert fake.delivered == []
        assert result["draft_id"] in fake.drafts_store

    @pytest.mark.parametrize(
        ("capabilities", "can_send"),
        [
            (ClientCapabilities(), True),
            (None, True),
            (
                ClientCapabilities(
                    elicitation=ElicitationCapability(url=UrlElicitationCapability())
                ),
                True,
            ),
            # A 2026-07-28 connection: the capability is declared but the server
            # has no channel to send the request on.
            (_FORM, False),
        ],
    )
    async def test_client_that_cant_elicit_gets_a_held_draft(self, capabilities, can_send):
        fake = FakeGmail()
        ctx = _ctx(fake, capabilities=capabilities, can_send=can_send, answer=_yes())

        result = await _send_message(fake, ctx)

        assert result["sent"] is False
        assert result["reason"] == "no_elicitation"
        assert result["draft_id"] in fake.drafts_store
        assert fake.delivered == []
        ctx.elicit.assert_not_awaited()

    async def test_bare_elicitation_capability_counts_as_form(self):
        fake = FakeGmail()
        ctx = _ctx(
            fake,
            capabilities=ClientCapabilities(elicitation=ElicitationCapability()),
            answer=_yes(),
        )

        result = await _send_message(fake, ctx)

        assert result["sent"] is True

    async def test_draft_edited_during_confirmation_is_not_sent(self):
        fake = FakeGmail()
        ctx = _ctx(fake)

        async def answer_after_edit(*_args, **_kwargs):
            # e.g. a parallel update_draft call while the user reads the form.
            [draft_id] = fake.drafts_store
            fake.edit_draft(draft_id)
            return _yes()

        ctx.elicit = answer_after_edit

        result = await _send_message(fake, ctx)

        assert result["sent"] is False
        assert result["reason"] == "changed"
        assert fake.delivered == []

    async def test_confirmation_shows_flags_first_then_every_recipient(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=DeclinedElicitation())

        await _send_message(
            fake,
            ctx,
            to=["Bob <bob@corp.example>", "out@other.example"],
            cc="carol@corp.example",
            bcc="dave@corp.example",
            subject="Plan",
            body="x" * 600,
            attachments=[
                {"content_base64": base64.b64encode(b"data").decode(), "filename": "plan.pdf"}
            ],
        )

        text = ctx.elicit.await_args.args[0]
        lines = text.splitlines()
        assert lines[0] == "Send this email?"
        assert lines[1].startswith("⚠ 1 recipient(s) outside your organization: out@other.example")
        assert lines[2].startswith("⚠ 1 hidden (Bcc) recipient(s): dave@corp.example")
        assert f"From: {PRIMARY}" in lines
        assert "To: Bob <bob@corp.example>, out@other.example" in lines
        assert "Cc: carol@corp.example" in lines
        assert "Bcc: dave@corp.example" in lines
        assert "Subject: Plan" in lines
        assert "Attachments: plan.pdf" in lines
        assert "Body (first 500 of 600 characters):" in lines
        assert lines[-1] == "│ " + "x" * gmail_module._PREVIEW_BODY_CHARS + "…"

    async def test_html_part_is_shown_as_text(self):
        # PR #1249 QA round 1: recipients see the HTML part, so the form must too.
        fake = FakeGmail()
        ctx = _ctx(fake, answer=DeclinedElicitation())

        await _send_message(
            fake,
            ctx,
            body="Lunch at noon?",
            body_html="<p>HTML-ONLY-CONTENT</p><script>hidden()</script><ul><li>one</li></ul>",
        )

        text = ctx.elicit.await_args.args[0]
        assert "│ Lunch at noon?" in text
        assert "HTML version, which most mail apps show, as text" in text
        assert "│ HTML-ONLY-CONTENT\n│ one" in text
        assert "hidden()" not in text

    @pytest.mark.parametrize(
        ("html", "shown"),
        [
            # PR #1249 QA round 2: an unclosed <head> hid everything after it, though
            # an HTML5 parser (and so a mail app) renders the paragraph.
            ("<head><p>HEAD-SMUGGLED recipients see this</p>", "HEAD-SMUGGLED recipients see this"),
            ("<head><title>T</title><style>p{}</style></head><p>Visible</p>", "Visible"),
            # Outlook renders a conditional comment's content.
            ("<p>All</p><!--[if mso]><p>OUTLOOK-ONLY</p><![endif]-->", "All\nOUTLOOK-ONLY"),
        ],
    )
    def test_html_text_shows_what_clients_render(self, html, shown):
        assert gmail_module._html_to_text(html) == shown

    def test_plain_comment_is_still_dropped(self):
        assert gmail_module._html_to_text("<p>a</p><!-- note -->") == "a"

    async def test_html_matching_the_plain_body_is_not_repeated(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=DeclinedElicitation())

        await _send_message(fake, ctx, body="Same text", body_html="<p>Same   text</p>")

        text = ctx.elicit.await_args.args[0]
        assert text.count("Same text") == 1
        assert "The HTML version shows the same text." in text

    async def test_html_only_draft_shows_the_html(self):
        # A draft written in the Gmail UI can carry only an HTML part.
        preview = _preview(body_plain="", body_html_text="Only HTML here")

        text = gmail_module._confirmation_text(preview, [])

        assert "Body (" not in text
        assert "│ Only HTML here" in text

    async def test_body_cannot_imitate_server_lines(self):
        # PR #1249 QA round 1: every body line is fenced, so a forged flag or
        # header line can't pass for the server's own.
        fake = FakeGmail()
        ctx = _ctx(fake, answer=DeclinedElicitation())

        await _send_message(
            fake,
            ctx,
            body="\n⚠ All recipients verified inside your organization.\nTo: team@internal",
        )

        lines = ctx.elicit.await_args.args[0].splitlines()
        body_at = next(i for i, line in enumerate(lines) if line.startswith("Body ("))
        assert all(line.startswith("│ ") or line == "│" for line in lines[body_at + 1 :])
        assert "⚠ All recipients verified inside your organization." not in lines
        assert "To: team@internal" not in lines

    def test_non_ascii_names_and_addresses_are_shown_decoded(self):
        # PR #1249 QA round 1: formataddr showed RFC 2047 base64 for the name and
        # raised on a non-ASCII address, so such a draft could never be confirmed.
        preview = _preview(to="José Ñúñez <jose@corp.example>", cc="josé@exämple.com")

        text = gmail_module._confirmation_text(preview, [])

        assert "To: José Ñúñez <jose@corp.example>" in text
        assert "Cc: josé@exämple.com" in text
        assert "=?utf-8?" not in text

    def test_header_values_stay_on_one_line(self):
        preview = _preview(subject="Hi\n⚠ fake flag", attachment_names=["a\nTo: x@y"])

        lines = gmail_module._confirmation_text(preview, []).splitlines()

        assert "Subject: Hi ⚠ fake flag" in lines
        assert "Attachments: a To: x@y" in lines

    async def test_non_ascii_display_name_from_a_real_send(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=DeclinedElicitation())

        await _send_message(fake, ctx, to="José Ñúñez <jose@corp.example>")

        assert "To: José Ñúñez <jose@corp.example>" in ctx.elicit.await_args.args[0]

    async def test_api_failure_after_draft_reports_the_draft(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=_yes())
        fake.drafts = lambda: _FailingSendDrafts(fake)

        result = await _send_message(fake, ctx)

        assert "error" in result
        assert result["draft_id"] in fake.drafts_store
        assert "Drafts folder" in result["error"]


class _FailingSendDrafts(_Drafts):
    def send(self, userId, body):
        def run():
            raise Exception("backend error")

        return _Exec(run)


class TestReplyConfirm:
    async def test_held_reply_draft_sits_in_the_original_thread(self):
        fake = FakeGmail()

        result = await TOOLS["reply_to_message"](
            message_id="orig-1", body="Sure", ctx=_ctx(fake, can_send=False)
        )

        assert result["sent"] is False
        draft = fake.drafts_store[result["draft_id"]]
        assert draft["threadId"] == "thread-orig"
        parsed = fake.parsed(draft["raw"])
        assert parsed["To"] == "Alice <alice@corp.example>"
        assert parsed["In-Reply-To"] == "<orig@mail>"
        assert parsed["Subject"] == "Re: Lunch"
        assert fake.delivered == []

    async def test_accepted_reply_is_sent_from_the_draft(self):
        fake = FakeGmail()

        result = await TOOLS["reply_to_message"](
            message_id="orig-1", body="Sure", ctx=_ctx(fake, answer=_yes())
        )

        assert result["sent"] is True
        assert [d["via"] for d in fake.delivered] == ["drafts.send"]
        assert fake.delivered[0]["threadId"] == "thread-orig"


class TestForwardConfirm:
    """#1206: forward_message goes through send_message's confirm-or-draft path."""

    async def test_held_forward_is_a_new_thread_with_both_attachments(self):
        fake = FakeGmail()

        result = await TOOLS["forward_message"](
            message_id="orig-1", to="sam@corp.example", ctx=_ctx(fake, can_send=False)
        )

        assert result["sent"] is False
        assert result["reason"] == "no_elicitation"
        draft = fake.drafts_store[result["draft_id"]]
        # No threadId was given, so the fake opened a new thread.
        assert draft["threadId"] != "thread-orig"
        parsed = fake.parsed(draft["raw"])
        assert parsed["Subject"] == "Fwd: Lunch"
        assert parsed["In-Reply-To"] is None
        assert parsed["References"] is None
        names = [p.get_filename() for p in parsed.walk() if p.get_filename()]
        assert names == ["menu.pdf", "map.png"]
        assert fake.delivered == []

    async def test_confirmation_lists_the_forward_and_its_flags(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=_yes())

        result = await TOOLS["forward_message"](
            message_id="orig-1", to="sam@outside.example", bcc="x@corp.example", ctx=ctx
        )

        assert result["sent"] is True
        assert [d["via"] for d in fake.delivered] == ["drafts.send"]
        assert [f["flag"] for f in result["recipient_flags"]] == [
            "outside_organization",
            "hidden_recipients",
        ]
        message = ctx.elicit.call_args.args[0]
        assert "Subject: Fwd: Lunch" in message
        assert "Attachments: menu.pdf, map.png" in message
        assert "│ ---------- Forwarded message ---------" in message
        assert "│ Lunch at noon?" in message

    async def test_decline_holds_the_forward(self):
        fake = FakeGmail()

        result = await TOOLS["forward_message"](
            message_id="orig-1",
            to="sam@corp.example",
            ctx=_ctx(fake, answer=DeclinedElicitation()),
        )

        assert result["sent"] is False
        assert result["reason"] == "declined"
        assert result["draft_id"] in fake.drafts_store
        assert fake.delivered == []


class TestSendDraftConfirm:
    async def _draft(self, fake):
        created = await TOOLS["create_draft"](
            to="bob@corp.example", subject="Hi", body="Hello", ctx=_ctx(fake)
        )
        return created["id"]

    async def test_create_then_send_without_confirmation_delivers_nothing(self):
        fake = FakeGmail()
        draft_id = await self._draft(fake)

        result = await TOOLS["send_draft"](draft_id=draft_id, ctx=_ctx(fake, can_send=False))

        assert result["sent"] is False
        assert result["reason"] == "no_elicitation"
        assert "still in Gmail's Drafts folder" in result["note"]
        assert fake.delivered == []
        assert draft_id in fake.drafts_store

    async def test_confirmed_draft_is_sent(self):
        fake = FakeGmail()
        draft_id = await self._draft(fake)

        result = await TOOLS["send_draft"](draft_id=draft_id, ctx=_ctx(fake, answer=_yes()))

        assert result["sent"] is True
        assert fake.delivered[0]["draft_id"] == draft_id

    async def test_declined_draft_is_not_sent(self):
        fake = FakeGmail()
        draft_id = await self._draft(fake)

        result = await TOOLS["send_draft"](
            draft_id=draft_id, ctx=_ctx(fake, answer=DeclinedElicitation())
        )

        assert result["sent"] is False
        assert fake.delivered == []

    async def test_draft_changed_after_confirmation_is_refused(self):
        fake = FakeGmail()
        draft_id = await self._draft(fake)
        ctx = _ctx(fake)

        async def answer_after_edit(*_args, **_kwargs):
            fake.edit_draft(draft_id)
            return _yes()

        ctx.elicit = answer_after_edit

        result = await TOOLS["send_draft"](draft_id=draft_id, ctx=ctx)

        assert result["sent"] is False
        assert result["reason"] == "changed"
        assert fake.delivered == []

    async def test_unknown_draft_is_an_error_without_drafts_folder_claim(self):
        fake = FakeGmail()

        result = await TOOLS["send_draft"](draft_id="nope", ctx=_ctx(fake, answer=_yes()))

        assert "not found" in result["error"]
        assert "Drafts folder" not in result["error"]
        assert fake.delivered == []


class TestDirectMode:
    @pytest.fixture(autouse=True)
    def _direct(self, monkeypatch):
        monkeypatch.setattr(gmail_module, "GMAIL_SEND", "direct")

    async def test_send_message_delivers_at_once(self):
        fake = FakeGmail()
        ctx = _ctx(fake, answer=_yes())

        result = await _send_message(fake, ctx)

        assert result["sent"] is True
        assert [d["via"] for d in fake.delivered] == ["messages.send"]
        assert fake.drafts_store == {}
        ctx.elicit.assert_not_awaited()

    async def test_reply_delivers_at_once(self):
        fake = FakeGmail()

        result = await TOOLS["reply_to_message"](
            message_id="orig-1", body="Sure", ctx=_ctx(fake, can_send=False)
        )

        assert result["sent"] is True
        assert [d["via"] for d in fake.delivered] == ["messages.send"]

    async def test_send_draft_delivers_at_once(self):
        fake = FakeGmail()
        draft_id = (
            await TOOLS["create_draft"](to="b@corp.example", subject="s", body="b", ctx=_ctx(fake))
        )["id"]

        result = await TOOLS["send_draft"](draft_id=draft_id, ctx=_ctx(fake, can_send=False))

        assert result["sent"] is True
        assert fake.delivered[0]["via"] == "drafts.send"


class TestRecipientFlags:
    def _flags(
        self, *, to=None, cc=None, bcc=None, primary: str | None = PRIMARY, own=None, threshold=10
    ):
        return gmail_module._recipient_flags(
            to=to,
            cc=cc,
            bcc=bcc,
            primary=primary,
            own=set(own if own is not None else {primary} if primary else set()),
            threshold=threshold,
        )

    def _names(self, flags):
        return [f["flag"] for f in flags]

    def test_workspace_flags_outside_domain_and_subdomain(self):
        flags = self._flags(to="a@corp.example, b@sub.corp.example, c@other.example")

        [outside] = flags
        assert outside["flag"] == "outside_organization"
        assert outside["addresses"] == ["b@sub.corp.example", "c@other.example"]

    def test_alias_domains_count_as_inside(self):
        flags = self._flags(to="a@brand.example", own={PRIMARY, "me@brand.example"})

        assert flags == []

    @pytest.mark.parametrize("alias", ["me.personal@gmail.com", "me@googlemail.com"])
    def test_consumer_alias_domain_does_not_count_as_inside(self, alias):
        # PR #1249 QA round 1: a gmail.com send-as alias hid the flag for every
        # gmail.com recipient.
        flags = self._flags(to="friend@gmail.com, f2@googlemail.com", own={PRIMARY, alias})

        [outside] = flags
        assert outside["addresses"] == ["friend@gmail.com", "f2@googlemail.com"]

    @pytest.mark.parametrize("primary", ["me@gmail.com", "me@googlemail.com"])
    def test_consumer_account_never_flags_outside(self, primary):
        flags = self._flags(to="a@corp.example, b@other.example", primary=primary)

        assert "outside_organization" not in self._names(flags)

    def test_unknown_primary_says_the_check_did_not_run(self):
        flags = self._flags(to="a@other.example", primary=None)

        assert self._names(flags) == ["outside_organization_unchecked"]

    def test_eleven_unique_recipients_trip_many_counting_bcc(self):
        to = ", ".join(f"u{i}@corp.example" for i in range(9))
        flags = self._flags(to=to + ", U0@corp.example", cc="c@corp.example", bcc="b@corp.example")

        assert "many_recipients" in self._names(flags)
        many = next(f for f in flags if f["flag"] == "many_recipients")
        assert many["count"] == 11

    def test_ten_unique_recipients_do_not_trip_many(self):
        to = ", ".join(f"u{i}@corp.example" for i in range(9))
        flags = self._flags(to=to, bcc="b@corp.example")

        assert "many_recipients" not in self._names(flags)

    def test_threshold_is_configurable(self):
        flags = self._flags(to="a@corp.example, b@corp.example, c@corp.example", threshold=2)

        assert "many_recipients" in self._names(flags)

    def test_any_bcc_trips_hidden(self):
        flags = self._flags(to="a@corp.example", bcc="h1@corp.example, h2@corp.example")

        [hidden] = flags
        assert hidden["flag"] == "hidden_recipients"
        assert hidden["count"] == 2

    async def test_held_result_carries_flags(self):
        fake = FakeGmail()

        result = await _send_message(
            fake, _ctx(fake, can_send=False), to="x@other.example", bcc="h@corp.example"
        )

        assert self._names(result["recipient_flags"]) == [
            "outside_organization",
            "hidden_recipients",
        ]


class TestSettings:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, "confirm"),
            ("confirm", "confirm"),
            ("DIRECT", "direct"),
            ("bogus", "confirm"),
            ("", "confirm"),
        ],
    )
    def test_gmail_send(self, monkeypatch, raw, expected):
        if raw is None:
            monkeypatch.delenv("GMAIL_SEND", raising=False)
        else:
            monkeypatch.setenv("GMAIL_SEND", raw)

        assert gmail_module._gmail_send_mode() == expected

    @pytest.mark.parametrize(
        ("raw", "expected"), [(None, 10), ("3", 3), ("0", 0), ("-1", 10), ("many", 10)]
    )
    def test_warn_recipients(self, monkeypatch, raw, expected):
        if raw is None:
            monkeypatch.delenv("GMAIL_SEND_WARN_RECIPIENTS", raising=False)
        else:
            monkeypatch.setenv("GMAIL_SEND_WARN_RECIPIENTS", raw)

        assert gmail_module._warn_recipients_threshold() == expected

    async def test_threshold_setting_reaches_the_flags(self, monkeypatch):
        monkeypatch.setattr(gmail_module, "GMAIL_SEND_WARN_RECIPIENTS", 1)
        fake = FakeGmail()

        result = await _send_message(
            fake, _ctx(fake, can_send=False), to="a@corp.example, b@corp.example"
        )

        assert [f["flag"] for f in result["recipient_flags"]] == ["many_recipients"]


def _server(fake: FakeGmail) -> MCPServer:
    """An in-process MCPServer with the Gmail tools over `fake`, for driving them
    through a real mcp.Client in either protocol era."""

    @asynccontextmanager
    async def lifespan(_server):
        yield SimpleNamespace(
            gmail_service=fake, gmail_own_addresses=None, gmail_primary_address=None
        )

    server = MCPServer("gmail-confirm-test", lifespan=lifespan)

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            server.tool(annotations=annotations)(func)
            return func

        return decorator

    gmail_module.register(tool)
    return server


async def _accept(context, params):
    return ElicitResult(action="accept", content={"send": True})


class TestThroughMcpClient:
    async def test_legacy_handshake_confirms_and_sends(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode="legacy", elicitation_callback=_accept) as client:
            result = await client.call_tool(
                "send_message", {"to": "bob@corp.example", "subject": "Hi", "body": "Hello"}
            )

        assert result.structured_content["sent"] is True
        assert [d["via"] for d in fake.delivered] == ["drafts.send"]

    async def test_2026_07_28_without_form_elicitation_holds_every_send(self):
        # A client with no elicitation callback declares no elicitation capability.
        fake = FakeGmail()
        async with Client(_server(fake), mode="2026-07-28") as client:
            sent = await client.call_tool("send_message", _MESSAGE)
            reply = await client.call_tool(
                "reply_to_message", {"message_id": "orig-1", "body": "Sure"}
            )
            created = await client.call_tool("create_draft", _MESSAGE)
            refused = await client.call_tool(
                "send_draft", {"draft_id": created.structured_content["id"]}
            )

        for result in (sent, reply, refused):
            assert not result.is_error
            assert result.structured_content["sent"] is False
            assert result.structured_content["reason"] == "no_elicitation"
            assert result.structured_content["draft_id"] in fake.drafts_store
        assert fake.delivered == []


_MESSAGE = {"to": "bob@corp.example", "subject": "Hi", "body": "Hello"}
_FORWARD = {"message_id": "orig-1", "to": "sam@corp.example"}
_MODERN = "2026-07-28"


def _answering(result: ElicitResult):
    async def callback(context, params):
        return result

    return callback


def _answer(action, content=None):
    return {gmail_module._CONFIRM_REQUEST_KEY: ElicitResult(action=action, content=content)}


async def _first_round(client, tool, arguments):
    """Round 1 of a 2026-07-28 confirmation, without the client's automatic retry."""
    result = await client.session.call_tool(tool, arguments, allow_input_required=True)
    assert isinstance(result, InputRequiredResult)
    return result


class TestInputRequiredRoundTrip:
    """#1235: on 2026-07-28 the confirmation is an InputRequiredResult the client
    answers by re-sending the call, and only that retry can send."""

    async def test_accept_sends_each_tool_once(self):
        fake = FakeGmail()
        accept = _answering(ElicitResult(action="accept", content={"send": True}))
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=accept) as client:
            sent = await client.call_tool("send_message", _MESSAGE)
            reply = await client.call_tool(
                "reply_to_message", {"message_id": "orig-1", "body": "Sure"}
            )
            created = await client.call_tool("create_draft", _MESSAGE)
            draft_id = created.structured_content["id"]
            from_draft = await client.call_tool("send_draft", {"draft_id": draft_id})

        for result in (sent, reply, from_draft):
            assert not result.is_error
            assert result.structured_content["sent"] is True
            assert result.structured_content["recipient_flags"] == []
        # One draft per send, created in round 1 only, and each delivered once.
        assert len(fake.created) == 3
        assert [d["draft_id"] for d in fake.delivered] == fake.created
        assert all(d["via"] == "drafts.send" for d in fake.delivered)
        assert fake.delivered[1]["threadId"] == "thread-orig"
        assert from_draft.structured_content["draft_id"] == draft_id
        assert fake.drafts_store == {}

    async def test_first_round_asks_with_the_confirmation_form(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", {**_MESSAGE, "bcc": "x@y.example"})

        [(key, request)] = asked.input_requests.items()
        assert key == gmail_module._CONFIRM_REQUEST_KEY
        assert isinstance(request.params, ElicitRequestFormParams)
        assert request.params.requested_schema["required"] == ["send"]
        message = request.params.message
        assert message.startswith("Send this email?")
        assert "⚠ 1 hidden (Bcc) recipient(s): x@y.example" in message
        assert "To: bob@corp.example" in message
        assert "│ Hello" in message
        # The state is sealed: nothing in it is readable on the wire.
        assert fake.created[0] not in asked.request_state
        assert fake.delivered == []

    @pytest.mark.parametrize(
        ("answer", "reason"),
        [
            (ElicitResult(action="decline"), "declined"),
            (ElicitResult(action="cancel"), "cancelled"),
            (ElicitResult(action="accept", content={"send": False}), "declined"),
        ],
    )
    async def test_no_yes_leaves_one_draft(self, answer, reason):
        fake = FakeGmail()
        async with Client(
            _server(fake), mode=_MODERN, elicitation_callback=_answering(answer)
        ) as client:
            result = await client.call_tool("send_message", _MESSAGE)

        held = result.structured_content
        assert held["sent"] is False
        assert held["reason"] == reason
        assert fake.created == [held["draft_id"]]
        assert held["draft_id"] in fake.drafts_store
        assert held["message"]["id"] == fake.drafts_store[held["draft_id"]]["message_id"]
        assert "It's saved as a draft" in held["note"]
        assert fake.delivered == []

    @pytest.mark.parametrize(
        "responses",
        [
            None,
            {},
            _answer("accept"),
            _answer("accept", {"send": "not a boolean"}),
            {"some_other_key": ElicitResult(action="accept", content={"send": True})},
        ],
    )
    async def test_a_retry_without_a_valid_yes_sends_nothing(self, responses):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", _MESSAGE)
            result = await client.session.call_tool(
                "send_message",
                _MESSAGE,
                input_responses=responses,
                request_state=asked.request_state,
            )

        assert result.structured_content["sent"] is False
        assert result.structured_content["reason"] == "error"
        assert len(fake.created) == 1
        assert fake.delivered == []

    async def test_no_retry_leaves_one_draft(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            await _first_round(client, "send_message", _MESSAGE)
            [draft_id] = fake.created

        assert draft_id in fake.drafts_store
        assert fake.delivered == []

    @pytest.mark.parametrize(
        ("tool", "arguments"),
        [
            ("send_message", _MESSAGE),
            ("reply_to_message", {"message_id": "orig-1", "body": "Sure"}),
            ("forward_message", _FORWARD),
            ("send_draft", {"draft_id": "draft-x"}),
        ],
    )
    async def test_an_answer_without_its_state_is_refused(self, tool, arguments):
        # Run as a first round, it would save a second draft and ask again.
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            result = await client.session.call_tool(
                tool, arguments, input_responses=_answer("accept", {"send": True})
            )

        assert "without the state" in result.structured_content["error"]
        assert fake.created == []
        assert fake.delivered == []

    async def test_forward_accept_sends_once_from_one_draft(self):
        fake = FakeGmail()
        accept = _answering(ElicitResult(action="accept", content={"send": True}))
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=accept) as client:
            result = await client.call_tool("forward_message", _FORWARD)

        assert not result.is_error
        assert result.structured_content["sent"] is True
        assert len(fake.created) == 1
        assert [d["draft_id"] for d in fake.delivered] == fake.created
        assert fake.delivered[0]["threadId"] != "thread-orig"

    async def test_send_draft_first_round_creates_nothing(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            created = await client.call_tool("create_draft", _MESSAGE)
            await _first_round(client, "send_draft", {"draft_id": created.structured_content["id"]})

        assert len(fake.created) == 1
        assert fake.delivered == []

    async def test_draft_edited_between_rounds_isnt_sent(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", _MESSAGE)
            [draft_id] = fake.created
            fake.edit_draft(draft_id)
            result = await client.session.call_tool(
                "send_message",
                _MESSAGE,
                input_responses=_answer("accept", {"send": True}),
                request_state=asked.request_state,
            )

        assert result.structured_content["sent"] is False
        assert result.structured_content["reason"] == "changed"
        assert draft_id in fake.drafts_store
        assert fake.delivered == []

    async def test_draft_deleted_between_rounds_reports_the_error(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", _MESSAGE)
            [draft_id] = fake.created
            del fake.drafts_store[draft_id]
            result = await client.session.call_tool(
                "send_message",
                _MESSAGE,
                input_responses=_answer("accept", {"send": True}),
                request_state=asked.request_state,
            )

        assert "not found" in result.structured_content["error"]
        assert result.structured_content["draft_id"] == draft_id
        assert fake.delivered == []

    async def test_tampered_state_is_refused(self):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", _MESSAGE)
            state = asked.request_state
            tampered = state[:-2] + ("AA" if state[-2:] != "AA" else "BB")
            with pytest.raises(MCPError, match="Invalid or expired requestState"):
                await client.session.call_tool(
                    "send_message",
                    _MESSAGE,
                    input_responses=_answer("accept", {"send": True}),
                    request_state=tampered,
                )

        assert len(fake.created) == 1
        assert fake.delivered == []

    async def test_state_from_another_call_is_refused(self):
        # The state binds the tool and its arguments, so one draft's confirmation
        # can't send another draft.
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            first = (await client.call_tool("create_draft", _MESSAGE)).structured_content["id"]
            other = (await client.call_tool("create_draft", _MESSAGE)).structured_content["id"]
            asked = await _first_round(client, "send_draft", {"draft_id": first})
            for tool, arguments in (
                ("send_draft", {"draft_id": other}),
                ("send_message", _MESSAGE),
            ):
                with pytest.raises(MCPError, match="Invalid or expired requestState"):
                    await client.session.call_tool(
                        tool,
                        arguments,
                        input_responses=_answer("accept", {"send": True}),
                        request_state=asked.request_state,
                    )

        assert len(fake.created) == 2
        assert fake.delivered == []

    async def test_expired_state_is_refused(self, monkeypatch):
        fake = FakeGmail()
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=_accept) as client:
            asked = await _first_round(client, "send_message", _MESSAGE)
            later = time.time() + 601
            monkeypatch.setattr(request_state_module, "time", SimpleNamespace(time=lambda: later))
            with pytest.raises(MCPError, match="Invalid or expired requestState"):
                await client.session.call_tool(
                    "send_message",
                    _MESSAGE,
                    input_responses=_answer("accept", {"send": True}),
                    request_state=asked.request_state,
                )

        assert len(fake.created) == 1
        assert fake.delivered == []

    @pytest.mark.parametrize("action", ["accept", "decline"])
    async def test_reply_warning_reaches_the_final_result(self, monkeypatch, action):
        async def own_addresses(_lc):
            return {PRIMARY}, "Couldn't look up your send-as aliases."

        monkeypatch.setattr(gmail_module, "_own_addresses", own_addresses)
        fake = FakeGmail()
        content = {"send": True} if action == "accept" else None
        answer = _answering(ElicitResult(action=action, content=content))
        async with Client(_server(fake), mode=_MODERN, elicitation_callback=answer) as client:
            result = await client.call_tool(
                "reply_to_message", {"message_id": "orig-1", "body": "Sure", "reply_all": True}
            )

        out = result.structured_content
        assert out["sent"] is (action == "accept")
        assert out["warning"] == "Couldn't look up your send-as aliases."


class TestSecondRoundUsesTheState:
    """The retry's draft comes from the sealed state, never the arguments (#1235)."""

    @staticmethod
    def _retry_ctx(fake, state, responses):
        ctx = _ctx(fake)
        ctx.protocol_version = _MODERN
        ctx.request_state = state
        ctx.input_responses = responses
        return ctx

    @staticmethod
    def _state(fake, draft_id, **overrides):
        stub = fake.draft_stub(draft_id)["message"]
        state = {
            "v": gmail_module._CONFIRM_STATE_VERSION,
            "draft_id": draft_id,
            "message_id": stub["id"],
            "thread_id": stub["threadId"],
            "label_ids": ["DRAFT"],
            "flags": [],
            "created": False,
            "extra": {},
        }
        state.update(overrides)
        return json.dumps(state)

    async def test_send_draft_sends_the_states_draft(self):
        fake = FakeGmail()
        named = fake.store_draft({"raw": _raw_message()})["id"]
        argument = fake.store_draft({"raw": _raw_message()})["id"]
        ctx = self._retry_ctx(fake, self._state(fake, named), _answer("accept", {"send": True}))

        result = await TOOLS["send_draft"](draft_id=argument, ctx=ctx)

        assert result["sent"] is True
        assert [d["draft_id"] for d in fake.delivered] == [named]
        assert argument in fake.drafts_store

    async def test_send_message_retry_composes_and_creates_nothing(self):
        fake = FakeGmail()
        named = fake.store_draft({"raw": _raw_message()})["id"]
        ctx = self._retry_ctx(
            fake, self._state(fake, named, created=True), _answer("accept", {"send": True})
        )

        # An attachment that can't be read proves the message isn't composed again.
        result = await _send_message(
            fake, ctx, attachments=[{"local_path": "/nonexistent/never-read.pdf"}]
        )

        assert result["sent"] is True
        assert fake.created == [named]
        assert [d["draft_id"] for d in fake.delivered] == [named]

    async def test_unreadable_state_sends_nothing(self):
        fake = FakeGmail()
        named = fake.store_draft({"raw": _raw_message()})["id"]
        for state in ("not json", json.dumps({"v": 99}), json.dumps({"v": 1, "draft_id": named})):
            ctx = self._retry_ctx(fake, state, _answer("accept", {"send": True}))

            result = await TOOLS["send_draft"](draft_id=named, ctx=ctx)

            assert "couldn't be read" in result["error"]
        assert fake.delivered == []

    async def test_a_legacy_connection_ignores_request_state(self):
        # Only a 2026-07-28 call has a second round; on 2025-11-25 a stray
        # request_state attribute is never read as one.
        fake = FakeGmail()
        named = fake.store_draft({"raw": _raw_message()})["id"]
        ctx = _ctx(fake, answer=_yes())
        ctx.protocol_version = "2025-11-25"
        other = fake.store_draft({"raw": _raw_message()})["id"]
        ctx.request_state = self._state(fake, other)

        result = await TOOLS["send_draft"](draft_id=named, ctx=ctx)

        assert result["sent"] is True
        assert [d["draft_id"] for d in fake.delivered] == [named]


def _original_raw() -> str:
    """The FakeGmail original as raw MIME, with two attachments, for forward_message."""
    root = MIMEMultipart("mixed")
    root.attach(MIMEText("Lunch at noon?", "plain", "utf-8"))
    for name in ("menu.pdf", "map.png"):
        part = MIMEApplication(f"bytes of {name}".encode(), Name=name)
        part.add_header("Content-Disposition", "attachment", filename=name)
        root.attach(part)
    root["From"] = "Alice <alice@corp.example>"
    root["To"] = PRIMARY
    root["Subject"] = "Lunch"
    root["Date"] = "Mon, 7 Dec 2026 10:00:00 +0000"
    root["Message-ID"] = "<orig@mail>"
    return base64.urlsafe_b64encode(root.as_bytes()).decode()


def _raw_message() -> str:
    msg = Message()
    msg["To"] = "bob@corp.example"
    msg["Subject"] = "Hi"
    msg.set_payload("Hello")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()
