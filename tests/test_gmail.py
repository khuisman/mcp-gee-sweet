"""Tests for tools/gmail.py (list_messages, send_message, modify_labels, etc.)."""

import base64
import binascii
import codecs
import contextlib
import email.policy
import encodings.aliases
import inspect
import json
import random
import threading
import time
from email import encoders, message_from_bytes
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import getaddresses
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import MagicMock, patch

import pytest

from mcp_gee_sweet import auth as auth_module
from mcp_gee_sweet.local_files import LocalFileAccessError
from mcp_gee_sweet.tools import gmail as gmail_module


def _make_tool_registry():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    return tool, captured


def _make_ctx(**services):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


def _raw_payload_from_send_call(gmail_svc) -> bytes:
    body = gmail_svc.users.return_value.messages.return_value.send.call_args.kwargs["body"]
    return base64.urlsafe_b64decode(body["raw"].encode("utf-8"))


_gmail_tool, _gmail_tools = _make_tool_registry()
gmail_module.register(_gmail_tool)


@pytest.fixture(autouse=True)
def _direct_send(monkeypatch):
    """Most tests here check what a send composes, so they run under GMAIL_SEND=direct.
    The default confirm mode (#1081) is covered in tests/test_gmail_send_confirm.py,
    which sets it explicitly."""
    monkeypatch.setattr(gmail_module, "GMAIL_SEND", "direct")


# Every header a shaped message surfaces, which a body-less fetch requests via
# metadataHeaders (#793). Spelled out rather than imported from gmail.py, so a
# change to the filter has to be made here too.
_SHAPED_HEADER_NAMES = [
    "From",
    "Reply-To",
    "To",
    "Cc",
    "Bcc",
    "Subject",
    "Date",
    "Message-ID",
    "In-Reply-To",
    "References",
]


class TestGmailNotAuthorized:
    """#790 / PR #807 QA round 1: when the OAuth token lacks only the Gmail scope,
    the server still starts and every Gmail tool returns the re-authorize message
    as its error (a tool result the user can see) without touching the API."""

    @pytest.mark.parametrize("name", sorted(_gmail_tools))
    async def test_every_gmail_tool_returns_message_without_api_call(self, monkeypatch, name):
        monkeypatch.setattr(auth_module, "_gmail_unauthorized_message", "re-authorize please")
        fn = _gmail_tools[name]
        kwargs = {
            p.name: "x"
            for p in inspect.signature(fn).parameters.values()
            if p.default is inspect.Parameter.empty and p.name != "ctx"
        }
        gmail_svc = MagicMock()
        result = await fn(**kwargs, ctx=_make_ctx(gmail_service=gmail_svc))
        assert result == {"error": "re-authorize please"}
        gmail_svc.users.assert_not_called()

    async def test_unflagged_gmail_tool_calls_api(self, monkeypatch):
        monkeypatch.setattr(auth_module, "_gmail_unauthorized_message", None)
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.labels.return_value.list.return_value.execute.return_value = {
            "labels": []
        }
        await _gmail_tools["list_labels"](ctx=_make_ctx(gmail_service=gmail_svc))
        gmail_svc.users.assert_called()


class TestListMessages:
    async def test_passes_query_labels_and_maps_results(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.list.return_value.execute.return_value = {
            "messages": [{"id": "m1", "threadId": "t1"}, {"id": "m2", "threadId": "t1"}],
            "nextPageToken": "page-2",
            "resultSizeEstimate": 42,
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_messages"](
            query="is:unread",
            label_ids=["INBOX"],
            max_results=10,
            page_token="page-1",
            ctx=ctx,
        )

        kwargs = gmail_svc.users.return_value.messages.return_value.list.call_args.kwargs
        assert kwargs["userId"] == "me"
        assert kwargs["q"] == "is:unread"
        assert kwargs["labelIds"] == ["INBOX"]
        assert kwargs["maxResults"] == 10
        assert kwargs["pageToken"] == "page-1"
        assert result["messages"] == [
            {"id": "m1", "thread_id": "t1"},
            {"id": "m2", "thread_id": "t1"},
        ]
        assert result["next_page_token"] == "page-2"
        assert result["result_size_estimate"] == 42

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.list.return_value.execute.side_effect = (
            Exception("forbidden")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_messages"](ctx=ctx)

        assert "error" in result
        assert "forbidden" in result["error"]


class TestGetMessage:
    async def test_shapes_headers_body_and_attachments(self):
        plain_b64 = base64.urlsafe_b64encode(b"Hello plain").decode()
        html_b64 = base64.urlsafe_b64encode(b"<p>Hello</p>").decode()
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "snippet": "Hello",
            "labelIds": ["INBOX"],
            "internalDate": "1700000000000",
            "sizeEstimate": 123,
            "payload": {
                "headers": [
                    {"name": "From", "value": "a@example.com"},
                    {"name": "Reply-To", "value": "r@example.com"},
                    {"name": "To", "value": "b@example.com"},
                    {"name": "Subject", "value": "Hi"},
                    {"name": "Message-ID", "value": "<mid@example.com>"},
                ],
                "mimeType": "multipart/mixed",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {"data": plain_b64},
                    },
                    {
                        "mimeType": "text/html",
                        "body": {"data": html_b64},
                    },
                    {
                        "filename": "note.txt",
                        "mimeType": "text/plain",
                        "body": {"attachmentId": "att-1", "size": 4},
                    },
                ],
            },
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["id"] == "m1"
        assert result["thread_id"] == "t1"
        assert result["headers"]["from"] == "a@example.com"
        assert result["headers"]["reply_to"] == "r@example.com"
        assert result["headers"]["subject"] == "Hi"
        assert result["body_plain"] == "Hello plain"
        assert result["body_html"] == "<p>Hello</p>"
        assert result["attachments"][0]["filename"] == "note.txt"
        assert result["attachments"][0]["attachment_id"] == "att-1"
        gmail_svc.users.return_value.messages.return_value.get.assert_called_once_with(
            userId="me", id="m1", format="full"
        )

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.side_effect = (
            Exception("notFound")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="missing", ctx=ctx)

        assert "error" in result

    async def test_include_body_false_fetches_metadata_only(self):
        """#793: metadata format has no payload parts, so no body keys and no fetches."""
        gmail_svc = MagicMock()
        messages = gmail_svc.users.return_value.messages.return_value
        messages.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "snippet": "Hello",
            "labelIds": ["INBOX"],
            "internalDate": "1700000000000",
            "sizeEstimate": 162270,
            "payload": {
                "mimeType": "multipart/mixed",
                "headers": [
                    {"name": "From", "value": "a@example.com"},
                    {"name": "Subject", "value": "Hi"},
                ],
            },
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", include_body=False, ctx=ctx)

        messages.get.assert_called_once_with(
            userId="me", id="m1", format="metadata", metadataHeaders=_SHAPED_HEADER_NAMES
        )
        assert result["id"] == "m1"
        assert result["thread_id"] == "t1"
        assert result["snippet"] == "Hello"
        assert result["size_estimate"] == 162270
        assert result["headers"]["from"] == "a@example.com"
        assert result["headers"]["subject"] == "Hi"
        for key in ("body_plain", "body_html", "attachments"):
            assert key not in result
        messages.attachments.return_value.get.assert_not_called()


def _b64(raw: bytes, *, pad: bool = True) -> str:
    encoded = base64.urlsafe_b64encode(raw).decode()
    return encoded if pad else encoded.rstrip("=")


def _text_part(
    mime_type: str, data: str, *, charset: str | None = None, part_id: str = "0"
) -> dict:
    headers = []
    if charset is not None:
        headers.append({"name": "Content-Type", "value": f"{mime_type}; charset={charset}"})
    return {"partId": part_id, "mimeType": mime_type, "headers": headers, "body": {"data": data}}


def _message(msg_id: str, *parts: dict) -> dict:
    return {
        "id": msg_id,
        "threadId": "t1",
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [{"name": "Subject", "value": f"subject {msg_id}"}],
            "parts": list(parts),
        },
    }


# 5 base64 characters: no amount of padding makes this valid.
_CORRUPT_B64 = "abcde"


class TestDecodeBody:
    """#792 / PR #816: always UTF-8 (Gmail pre-transcodes), tolerant of missing padding."""

    @pytest.mark.parametrize("charset", ["iso-8859-1", "windows-1252", "shift_jis", "koi8-r"])
    async def test_declared_non_utf8_charset_is_ignored(self, charset):
        # The Gmail API transcodes body.data to UTF-8 but keeps the original charset
        # label, so the label must not drive decoding (confirmed live, PR #816 QA).
        text = "Café “quotes” こんにちは Привет"
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = (
            _message("m1", _text_part("text/plain", _b64(text.encode("utf-8")), charset=charset))
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == text
        assert "body_decode_errors" not in result

    def test_invalid_utf8_uses_replacement_chars(self):
        assert gmail_module._decode_body_data(_b64(b"a\xffb")) == "a�b"

    @pytest.mark.parametrize("raw", [b"a", b"ab", b"abc", b"abcd", b"Hello plain"])
    def test_unpadded_input_decodes(self, raw):
        assert gmail_module._decode_body_data(_b64(raw, pad=False)) == raw.decode()

    @pytest.mark.parametrize("data", ["YWJj\nZA", "YWJj\r\nZA", " YWJjZA ", "YWJj ZA=="])
    def test_whitespace_does_not_skew_padding(self, data):
        assert gmail_module._decode_body_data(data) == "abcd"

    def test_irreparable_data_raises_binascii_error(self):
        with pytest.raises(binascii.Error):
            gmail_module._decode_body_data(_CORRUPT_B64)

    async def test_get_message_corrupt_part_keeps_rest_of_message(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = (
            _message(
                "m1",
                _text_part("text/plain", _CORRUPT_B64, part_id="0"),
                _text_part("text/html", _b64(b"<p>ok</p>"), part_id="1"),
                {
                    "partId": "2",
                    "filename": "note.txt",
                    "mimeType": "text/plain",
                    "body": {"attachmentId": "att-1", "size": 4},
                },
            )
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert "error" not in result
        assert result["headers"]["subject"] == "subject m1"
        assert result["body_plain"] is None
        assert result["body_html"] == "<p>ok</p>"
        assert result["attachments"][0]["attachment_id"] == "att-1"
        assert len(result["body_decode_errors"]) == 1
        assert result["body_decode_errors"][0]["part_id"] == "0"
        assert result["body_decode_errors"][0]["mime_type"] == "text/plain"

    async def test_later_part_of_same_type_fills_body_after_corrupt_one(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = (
            _message(
                "m1",
                _text_part("text/plain", _CORRUPT_B64, part_id="0"),
                _text_part("text/plain", _b64(b"second"), part_id="1"),
            )
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "second"
        assert [e["part_id"] for e in result["body_decode_errors"]] == ["0"]

    async def test_get_thread_corrupt_message_does_not_fail_thread(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [
                _message("m1", _text_part("text/plain", _CORRUPT_B64)),
                _message("m2", _text_part("text/plain", _b64(b"ab", pad=False))),
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

        assert "error" not in result
        first, second = result["messages"]
        assert first["body_plain"] is None
        assert first["body_decode_errors"][0]["mime_type"] == "text/plain"
        assert second["body_plain"] == "ab"
        assert "body_decode_errors" not in second


def _deferred_part(
    mime_type: str,
    attachment_id: str,
    *,
    part_id: str = "0",
    charset: str | None = "UTF-8",
    disposition: str | None = None,
    filename: str = "",
    size: int = 1000,
) -> dict:
    """A text part as Gmail delivers a large body: attachmentId, no data (#825)."""
    headers = []
    if charset is not None:
        headers.append({"name": "Content-Type", "value": f'{mime_type}; charset="{charset}"'})
    if disposition is not None:
        headers.append({"name": "Content-Disposition", "value": disposition})
    return {
        "partId": part_id,
        "mimeType": mime_type,
        "filename": filename,
        "headers": headers,
        "body": {"attachmentId": attachment_id, "size": size},
    }


def _gmail_with_attachments(
    message: dict | None = None, data_by_id: dict[str, str | Exception] | None = None
) -> MagicMock:
    """A gmail service whose attachments.get returns data_by_id[id]; an Exception
    value is raised instead."""
    data_by_id = data_by_id or {}
    gmail_svc = MagicMock()
    messages = gmail_svc.users.return_value.messages.return_value
    if message is not None:
        messages.get.return_value.execute.return_value = message

    def get(userId, messageId, id):
        req = MagicMock()
        value = data_by_id[id]
        if isinstance(value, Exception):
            req.execute.side_effect = value
        else:
            req.execute.return_value = {"size": len(value), "data": value}
        return req

    messages.attachments.return_value.get.side_effect = get
    return gmail_svc


class TestDeferredBody:
    """#825: Gmail delivers a large text body by attachmentId, with no inline data."""

    async def test_plain_and_html_are_fetched_and_not_listed_as_attachments(self):
        msg = _message(
            "m1",
            _deferred_part("text/plain", "att-plain", part_id="0"),
            _deferred_part("text/html", "att-html", part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(
            msg, {"att-plain": _b64(b"big plain"), "att-html": _b64(b"<p>big</p>")}
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "big plain"
        assert result["body_html"] == "<p>big</p>"
        assert result["attachments"] == []
        assert "body_fetch_errors" not in result
        get = gmail_svc.users.return_value.messages.return_value.attachments.return_value.get
        assert sorted(c.kwargs["id"] for c in get.call_args_list) == ["att-html", "att-plain"]
        assert {c.kwargs["messageId"] for c in get.call_args_list} == {"m1"}

    async def test_single_part_message_body_is_fetched(self):
        msg = {
            "id": "m1",
            "threadId": "t1",
            "payload": {
                **_deferred_part("text/plain", "att-1", part_id=""),
                "headers": [
                    {"name": "Subject", "value": "big"},
                    {"name": "Content-Type", "value": "text/plain; charset=UTF-8"},
                ],
            },
        }
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64(b"whole body")})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "whole body"
        assert result["headers"]["subject"] == "big"
        assert result["attachments"] == []

    @pytest.mark.parametrize("charset", ["iso-8859-1", "windows-1252", "shift_jis", "koi8-r"])
    async def test_fetched_body_decodes_with_declared_charset(self, charset):
        # Unlike inline body.data, attachments.get returns the part's raw bytes
        # untranscoded (confirmed live on #825: latin-1 "Café" arrives as Caf\xe9).
        text = {"shift_jis": "こんにちは", "koi8-r": "Привет"}.get(charset, "Café crème")
        msg = _message("m1", _deferred_part("text/plain", "att-1", charset=charset))
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64(text.encode(charset))})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == text

    @pytest.mark.parametrize("charset", [None, "x-no-such-charset"])
    async def test_missing_or_unknown_charset_falls_back_to_utf8(self, charset):
        msg = _message("m1", _deferred_part("text/plain", "att-1", charset=charset))
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64("Café".encode())})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "Café"

    @pytest.mark.parametrize(
        "part",
        [
            _deferred_part("text/plain", "att-1", disposition="attachment"),
            _deferred_part("text/plain", "att-1", filename="notes.txt"),
            _deferred_part("text/csv", "att-1"),
        ],
        ids=["disposition-attachment", "named", "not-a-body-type"],
    )
    async def test_real_attachments_are_not_fetched(self, part):
        gmail_svc = _gmail_with_attachments(_message("m1", part))
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] is None
        assert [a["attachment_id"] for a in result["attachments"]] == ["att-1"]
        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.assert_not_called()

    async def test_inline_body_first_wins_over_later_deferred_part(self):
        msg = _message(
            "m1",
            _text_part("text/plain", _b64(b"inline"), part_id="0"),
            _deferred_part("text/plain", "att-1", part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(msg)
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "inline"
        assert [a["attachment_id"] for a in result["attachments"]] == ["att-1"]
        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.assert_not_called()

    async def test_deferred_body_first_wins_over_later_inline_part(self):
        msg = _message(
            "m1",
            _deferred_part("text/plain", "att-1", part_id="0"),
            _text_part("text/plain", _b64(b"inline"), part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64(b"deferred")})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "deferred"

    async def test_fetch_failure_keeps_rest_of_message(self):
        msg = _message(
            "m1",
            _deferred_part("text/plain", "att-plain", part_id="0"),
            _deferred_part("text/html", "att-html", part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(
            msg, {"att-plain": Exception("backendError"), "att-html": _b64(b"<p>ok</p>")}
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert "error" not in result
        assert result["body_plain"] is None
        assert result["body_html"] == "<p>ok</p>"
        assert result["body_fetch_errors"] == [
            {
                "part_id": "0",
                "mime_type": "text/plain",
                "attachment_id": "att-plain",
                "error": "backendError",
            }
        ]
        assert "body_decode_errors" not in result

    async def test_corrupt_fetched_data_is_a_decode_error(self):
        msg = _message("m1", _deferred_part("text/plain", "att-1", part_id="0"))
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _CORRUPT_B64})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] is None
        assert result["body_decode_errors"][0]["part_id"] == "0"
        assert "body_fetch_errors" not in result

    async def test_fetch_failure_falls_back_to_later_inline_part(self):
        msg = _message(
            "m1",
            _deferred_part("text/plain", "att-1", part_id="0"),
            _text_part("text/plain", _b64(b"inline fallback"), part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(msg, {"att-1": Exception("backendError")})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "inline fallback"
        assert result["body_fetch_errors"][0]["attachment_id"] == "att-1"

    async def test_unused_fallback_part_is_not_decoded(self):
        # A later corrupt inline part only matters if the fetch fails.
        msg = _message(
            "m1",
            _deferred_part("text/plain", "att-1", part_id="0"),
            _text_part("text/plain", _CORRUPT_B64, part_id="1"),
        )
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64(b"fetched")})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "fetched"
        assert "body_decode_errors" not in result

    @pytest.mark.parametrize("response", [{}, {"size": 10}, {"size": 10, "data": ""}, None])
    async def test_missing_data_is_a_fetch_error(self, response):
        msg = _message("m1", _deferred_part("text/plain", "att-1", part_id="0"))
        gmail_svc = _gmail_with_attachments(msg)
        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.side_effect = None
        attachments.return_value.get.return_value.execute.return_value = response
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] is None
        assert result["body_fetch_errors"] == [
            {
                "part_id": "0",
                "mime_type": "text/plain",
                "attachment_id": "att-1",
                "error": "attachments.get returned no data",
            }
        ]

    async def test_part_inside_attached_rfc822_is_not_a_body(self):
        forwarded = {
            "partId": "1",
            "mimeType": "message/rfc822",
            "filename": "",
            "body": {"size": 0},
            "parts": [
                {
                    "partId": "1.0",
                    "mimeType": "multipart/alternative",
                    "parts": [_deferred_part("text/html", "att-inner", part_id="1.0.1")],
                }
            ],
        }
        msg = _message("m1", _text_part("text/plain", _b64(b"outer"), part_id="0"), forwarded)
        gmail_svc = _gmail_with_attachments(msg)
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == "outer"
        assert result["body_html"] is None
        assert [a["attachment_id"] for a in result["attachments"]] == ["att-inner"]
        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.assert_not_called()

    @pytest.mark.parametrize(
        ("label", "raw", "expected"),
        [
            ("us-ascii", "Café “quoted”".encode(), "Café “quoted”"),
            ("iso-8859-1", "“Smart” \u2013 quotes".encode("cp1252"), "“Smart” \u2013 quotes"),
            ("latin1", "Café\u2019s".encode("cp1252"), "Café\u2019s"),
        ],
    )
    async def test_common_charset_mislabels_are_remapped(self, label, raw, expected):
        msg = _message("m1", _deferred_part("text/plain", "att-1", charset=label))
        gmail_svc = _gmail_with_attachments(msg, {"att-1": _b64(raw)})
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        assert result["body_plain"] == expected

    @pytest.mark.parametrize("charset", ["idna", "base64", "rot13"])
    def test_non_text_codecs_fall_back_to_utf8(self, charset):
        assert gmail_module._decode_body_data(_b64("Café".encode()), charset) == "Café"

    async def test_thread_fetches_are_bounded(self, monkeypatch):
        monkeypatch.setattr(gmail_module, "_BODY_FETCH_CONCURRENCY", 3)
        lock = threading.Lock()
        in_flight = 0
        peak = 0

        def slow_execute(**_kwargs):
            nonlocal in_flight, peak
            with lock:
                in_flight += 1
                peak = max(peak, in_flight)
            time.sleep(0.02)
            with lock:
                in_flight -= 1
            return {"size": 1, "data": _b64(b"x")}

        gmail_svc = MagicMock()
        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.return_value.execute.side_effect = slow_execute
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [
                _message(
                    f"m{i}",
                    _deferred_part("text/plain", f"p{i}", part_id="0"),
                    _deferred_part("text/html", f"h{i}", part_id="1"),
                )
                for i in range(6)
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

        assert [m["body_plain"] for m in result["messages"]] == ["x"] * 6
        assert attachments.return_value.get.return_value.execute.call_count == 12
        assert peak == 3

    async def test_get_thread_fetches_each_messages_deferred_body(self):
        gmail_svc = _gmail_with_attachments(
            None, {"att-a": _b64(b"body a"), "att-b": _b64(b"body b")}
        )
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [
                _message("m1", _deferred_part("text/plain", "att-a")),
                _message("m2", _deferred_part("text/plain", "att-b")),
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

        assert [m["body_plain"] for m in result["messages"]] == ["body a", "body b"]
        get = gmail_svc.users.return_value.messages.return_value.attachments.return_value.get
        assert sorted((c.kwargs["messageId"], c.kwargs["id"]) for c in get.call_args_list) == [
            ("m1", "att-a"),
            ("m2", "att-b"),
        ]


class TestMessageSizeCap:
    """#825: a fetched large body goes through the normal cap, with a local_path bypass."""

    @pytest.fixture
    def small_cap(self, monkeypatch):
        from mcp_gee_sweet.tools import response_limits

        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 200)

    def _large(self) -> MagicMock:
        return _gmail_with_attachments(
            _message("m1", _deferred_part("text/plain", "att-1")), {"att-1": _b64(b"x" * 500)}
        )

    async def test_get_message_over_cap_raises_and_names_local_path(self, small_cap):
        ctx = _make_ctx(gmail_service=self._large())

        with pytest.raises(ValueError, match=r"get_message.*Pass local_path"):
            await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

    async def test_get_message_local_path_writes_full_message(self, small_cap, tmp_path):
        ctx = _make_ctx(gmail_service=self._large())

        result = await _gmail_tools["get_message"](
            message_id="m1", local_path=str(tmp_path), ctx=ctx
        )

        dest = tmp_path / "message_m1.json"
        assert result == {
            "local_path": str(dest),
            "bytes_written": dest.stat().st_size,
            "message_id": "m1",
        }
        assert json.loads(dest.read_text())["body_plain"] == "x" * 500

    async def test_over_cap_deferred_bodies_are_not_downloaded(self, small_cap):
        gmail_svc = self._large()
        ctx = _make_ctx(gmail_service=gmail_svc)

        with pytest.raises(ValueError, match=r"would be at least 1000 characters"):
            await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

        attachments = gmail_svc.users.return_value.messages.return_value.attachments
        attachments.return_value.get.assert_not_called()

    @pytest.mark.parametrize(
        ("charset", "text"),
        [
            ("utf-16", "plain ascii body " * 60),
            ("utf-32", "plain ascii body " * 60),
            # Alternating scripts force an escape sequence around every character.
            ("iso-2022-jp", "a\u6f22" * 600),
        ],
        ids=["utf-16", "utf-32", "iso-2022-jp"],
    )
    async def test_floor_ignores_codecs_whose_bytes_overstate_size(
        self, monkeypatch, charset, text
    ):
        # PR #829 QA round 2: body.size counts bytes in the part's own charset, which
        # for these codecs exceeds the serialized size, so the floor must not use it.
        from mcp_gee_sweet.tools import response_limits

        raw = text.encode(charset)

        def service():
            return _gmail_with_attachments(
                _message(
                    "m1", _deferred_part("text/plain", "att-1", charset=charset, size=len(raw))
                ),
                {"att-1": _b64(raw)},
            )

        full = await _gmail_tools["get_message"](
            message_id="m1", ctx=_make_ctx(gmail_service=service())
        )
        assert full["body_plain"] == text
        serialized = len(json.dumps(full))
        assert len(raw) > serialized  # the regression's precondition
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", serialized)

        result = await _gmail_tools["get_message"](
            message_id="m1", ctx=_make_ctx(gmail_service=service())
        )

        assert result["body_plain"] == text

    async def test_post_fetch_cap_still_applies_when_size_underreported(self, small_cap):
        gmail_svc = _gmail_with_attachments(
            _message("m1", _deferred_part("text/plain", "att-1", size=10)),
            {"att-1": _b64(b"x" * 500)},
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        with pytest.raises(ValueError, match=r"get_message: the response is \d+ characters"):
            await _gmail_tools["get_message"](message_id="m1", ctx=ctx)

    async def test_get_message_manifest_surfaces_body_errors(self, tmp_path):
        gmail_svc = _gmail_with_attachments(
            _message("m1", _deferred_part("text/plain", "att-1", part_id="0")),
            {"att-1": Exception("backendError")},
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_message"](
            message_id="m1", local_path=str(tmp_path), ctx=ctx
        )

        assert result["body_fetch_errors"] == [
            {
                "message_id": "m1",
                "part_id": "0",
                "mime_type": "text/plain",
                "attachment_id": "att-1",
                "error": "backendError",
            }
        ]
        assert "body_decode_errors" not in result

    async def test_get_thread_manifest_surfaces_each_messages_errors(self, tmp_path):
        gmail_svc = _gmail_with_attachments(
            None, {"att-a": Exception("backendError"), "att-b": _CORRUPT_B64}
        )
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [
                _message("m1", _deferred_part("text/plain", "att-a")),
                _message("m2", _deferred_part("text/plain", "att-b")),
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", local_path=str(tmp_path), ctx=ctx)

        assert [(e["message_id"], e["attachment_id"]) for e in result["body_fetch_errors"]] == [
            ("m1", "att-a")
        ]
        assert [(e["message_id"], e["attachment_id"]) for e in result["body_decode_errors"]] == [
            ("m2", "att-b")
        ]

    async def test_manifest_has_no_error_keys_on_success(self, small_cap, tmp_path):
        ctx = _make_ctx(gmail_service=self._large())

        result = await _gmail_tools["get_message"](
            message_id="m1", local_path=str(tmp_path), ctx=ctx
        )

        assert set(result) == {"local_path", "bytes_written", "message_id"}

    async def test_get_thread_over_cap_raises_and_names_local_path(self, small_cap):
        gmail_svc = self._large()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [_message("m1", _deferred_part("text/plain", "att-1"))],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        with pytest.raises(ValueError, match=r"get_thread.*include_body=False.*Pass local_path"):
            await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

    async def test_get_message_body_less_over_cap_blames_headers_not_body(self, small_cap):
        """#793 QA: no body is fetched with include_body=False, so the hint can't
        call the body large."""
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "payload": {"headers": [{"name": "References", "value": "<r@x> " * 100}]},
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        with pytest.raises(ValueError, match=r"get_message.*headers are large") as exc:
            await _gmail_tools["get_message"](message_id="m1", include_body=False, ctx=ctx)
        assert "body" not in str(exc.value)

    async def test_get_thread_body_less_over_cap_drops_include_body_hint(self, small_cap):
        """#793: suggesting include_body=False to a call already using it is useless."""
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [
                {"id": f"m{i}", "threadId": "t1", "snippet": "s" * 50, "payload": {}}
                for i in range(5)
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        with pytest.raises(ValueError, match=r"get_thread.*Pass local_path") as exc:
            await _gmail_tools["get_thread"](thread_id="t1", include_body=False, ctx=ctx)
        assert "include_body" not in str(exc.value)

    async def test_get_thread_local_path_writes_full_thread(self, small_cap, tmp_path):
        gmail_svc = self._large()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "messages": [_message("m1", _deferred_part("text/plain", "att-1"))],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)
        dest = tmp_path / "out" / "thread.json"

        result = await _gmail_tools["get_thread"](thread_id="t1", local_path=str(dest), ctx=ctx)

        assert result["local_path"] == str(dest)
        assert result["thread_id"] == "t1"
        assert result["message_count"] == 1
        assert json.loads(dest.read_text())["messages"][0]["body_plain"] == "x" * 500


class TestSizeFloorCodecs:
    """PR #829 QA round 2: _deferred_body_bytes may count a part's byte size only
    when its codec guarantees at least one serialized JSON character per byte."""

    @staticmethod
    def _counted_codecs() -> list[str]:
        names = set()
        for alias in set(encodings.aliases.aliases.values()):
            try:
                names.add(codecs.lookup(alias).name)
            except LookupError:
                continue
        return sorted(n for n in names if gmail_module._bytes_bound_serialized_size(n))

    def test_every_counted_codec_serializes_at_least_one_char_per_byte(self):
        rng = random.Random(825)
        blobs = [bytes(rng.randrange(256) for _ in range(2000)) for _ in range(5)]
        blobs.append(bytes(range(256)) * 4)
        texts = [
            "Hello, world\n",
            "Caf\u00e9 \u201cq\u201d \u20ac",
            "\u3053\u3093\u306b\u3061\u306f",
            "\u041f\u0440\u0438",
        ]
        counted = self._counted_codecs()
        assert "utf-8" in counted and "cp1252" in counted and "shift_jis" in counted
        for codec in counted:
            samples = list(blobs)
            for text in texts:
                with contextlib.suppress(UnicodeEncodeError):
                    samples.append(text.encode(codec) * 20)
            for raw in samples:
                decoded = raw.decode(codec, errors="replace")
                assert len(json.dumps(decoded)) - 2 >= len(raw), codec

    @pytest.mark.parametrize(
        "charset",
        ["utf-16", "utf-16-le", "utf-32", "utf-7", "iso-2022-jp", "iso-2022-kr", "hz", "idna"],
    )
    def test_wide_and_stateful_codecs_are_not_counted(self, charset):
        codec = gmail_module._codec_for(charset)
        assert not gmail_module._bytes_bound_serialized_size(codec)


class TestListThreads:
    async def test_maps_threads_and_pagination(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.list.return_value.execute.return_value = {
            "threads": [{"id": "t1", "snippet": "hi", "historyId": "99"}],
            "resultSizeEstimate": 1,
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_threads"](query="from:me", ctx=ctx)

        kwargs = gmail_svc.users.return_value.threads.return_value.list.call_args.kwargs
        assert kwargs["q"] == "from:me"
        assert result["threads"] == [{"id": "t1", "snippet": "hi", "history_id": "99"}]
        assert "next_page_token" not in result

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.list.return_value.execute.side_effect = (
            Exception("boom")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_threads"](ctx=ctx)

        assert "error" in result


class TestGetThread:
    async def test_shapes_all_messages(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.return_value = {
            "id": "t1",
            "snippet": "thread",
            "historyId": "5",
            "messages": [
                {
                    "id": "m1",
                    "threadId": "t1",
                    "snippet": "one",
                    "labelIds": ["INBOX"],
                    "payload": {
                        "headers": [{"name": "Subject", "value": "One"}],
                        "mimeType": "text/plain",
                        "body": {"data": base64.urlsafe_b64encode(b"one").decode()},
                    },
                }
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

        assert result["id"] == "t1"
        assert len(result["messages"]) == 1
        assert result["messages"][0]["body_plain"] == "one"
        assert result["messages"][0]["headers"]["subject"] == "One"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.get.return_value.execute.side_effect = (
            Exception("notFound")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="missing", ctx=ctx)

        assert "error" in result

    async def test_default_fetches_full_format(self):
        gmail_svc = MagicMock()
        threads = gmail_svc.users.return_value.threads.return_value
        threads.get.return_value.execute.return_value = {"id": "t1", "messages": []}
        ctx = _make_ctx(gmail_service=gmail_svc)

        await _gmail_tools["get_thread"](thread_id="t1", ctx=ctx)

        threads.get.assert_called_once_with(userId="me", id="t1", format="full")

    async def test_include_body_false_lists_ids_and_headers_only(self):
        """#793: a thread too large to read whole can still be listed by message ID."""
        gmail_svc = MagicMock()
        threads = gmail_svc.users.return_value.threads.return_value
        threads.get.return_value.execute.return_value = {
            "id": "t1",
            "historyId": "5",
            "messages": [
                {
                    "id": f"m{i}",
                    "threadId": "t1",
                    "snippet": f"snippet {i}",
                    "payload": {
                        "mimeType": "multipart/mixed",
                        "headers": [{"name": "Subject", "value": f"Re: {i}"}],
                    },
                }
                for i in (1, 2)
            ],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["get_thread"](thread_id="t1", include_body=False, ctx=ctx)

        threads.get.assert_called_once_with(
            userId="me", id="t1", format="metadata", metadataHeaders=_SHAPED_HEADER_NAMES
        )
        assert [m["id"] for m in result["messages"]] == ["m1", "m2"]
        assert result["messages"][1]["headers"]["subject"] == "Re: 2"
        for message in result["messages"]:
            for key in ("body_plain", "body_html", "attachments"):
                assert key not in message
        gmail_svc.users.return_value.messages.return_value.attachments.assert_not_called()


class TestListLabels:
    async def test_maps_system_and_user_labels(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.labels.return_value.list.return_value.execute.return_value = {
            "labels": [
                {"id": "INBOX", "name": "INBOX", "type": "system"},
                {
                    "id": "Label_1",
                    "name": "Work",
                    "type": "user",
                    "messageListVisibility": "show",
                    "labelListVisibility": "labelShow",
                },
            ]
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_labels"](ctx=ctx)

        assert result[0]["id"] == "INBOX"
        assert result[1]["name"] == "Work"
        assert result[1]["type"] == "user"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.labels.return_value.list.return_value.execute.side_effect = (
            Exception("denied")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_labels"](ctx=ctx)

        assert "error" in result


class TestSendMessage:
    async def test_builds_raw_mime_and_maps_response(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "sent-1",
            "threadId": "t-new",
            "labelIds": ["SENT"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["send_message"](
            to="bob@example.com",
            subject="Hello",
            body="Hi Bob",
            cc="cc@example.com",
            ctx=ctx,
        )

        raw = _raw_payload_from_send_call(gmail_svc)
        parsed = message_from_bytes(raw)
        assert parsed["To"] == "bob@example.com"
        assert parsed["Subject"] == "Hello"
        assert parsed["Cc"] == "cc@example.com"
        assert result == {
            "id": "sent-1",
            "thread_id": "t-new",
            "label_ids": ["SENT"],
            "sent": True,
        }

    async def test_encodes_non_ascii_display_names_without_mangling_address(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "sent-2",
            "threadId": "t-new",
            "labelIds": ["SENT"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["send_message"](
            to="José García <jose@example.com>",
            subject="Hola",
            body="Hi",
            ctx=ctx,
        )

        raw = _raw_payload_from_send_call(gmail_svc)
        # Address must remain cleartext ASCII even when the display name is encoded.
        assert b"jose@example.com" in raw
        assert b"=?utf-8?" in raw.lower() or b"=?UTF-8?" in raw
        parsed = message_from_bytes(raw)
        assert "jose@example.com" in parsed["To"]
        assert result["id"] == "sent-2"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.side_effect = (
            Exception("quotaExceeded")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["send_message"](
            to="bob@example.com", subject="Hi", body="x", ctx=ctx
        )

        assert "error" in result


class TestCreateDraft:
    async def test_creates_draft_with_message_wrapper(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.drafts.return_value.create.return_value.execute.return_value = {
            "id": "d1",
            "message": {"id": "m-draft", "threadId": "t1", "labelIds": ["DRAFT"]},
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["create_draft"](
            to="bob@example.com", subject="Draft", body="later", ctx=ctx
        )

        body = gmail_svc.users.return_value.drafts.return_value.create.call_args.kwargs["body"]
        assert "raw" in body["message"]
        assert result["id"] == "d1"
        assert result["message"]["id"] == "m-draft"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.drafts.return_value.create.return_value.execute.side_effect = (
            Exception("fail")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["create_draft"](
            to="bob@example.com", subject="Draft", body="later", ctx=ctx
        )

        assert "error" in result


class TestSendDraft:
    async def test_sends_by_draft_id(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.drafts.return_value.send.return_value.execute.return_value = {
            "id": "sent-d",
            "threadId": "t1",
            "labelIds": ["SENT"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["send_draft"](draft_id="d1", ctx=ctx)

        kwargs = gmail_svc.users.return_value.drafts.return_value.send.call_args.kwargs
        assert kwargs["body"] == {"id": "d1"}
        assert result["id"] == "sent-d"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.drafts.return_value.send.return_value.execute.side_effect = (
            Exception("notFound")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["send_draft"](draft_id="missing", ctx=ctx)

        assert "error" in result


def _drafts_api(gmail_svc):
    return gmail_svc.users.return_value.drafts.return_value


def _metadata_draft(draft_id: str, *, thread_id: str = "t1", headers: dict | None = None) -> dict:
    return {
        "id": draft_id,
        "message": {
            "id": f"m-{draft_id}",
            "threadId": thread_id,
            "snippet": f"snippet {draft_id}",
            "labelIds": ["DRAFT"],
            "payload": {
                "headers": [{"name": k, "value": v} for k, v in (headers or {}).items()],
            },
        },
    }


def _messages_api(gmail_svc):
    return gmail_svc.users.return_value.messages.return_value


def _get_by_id(answers: dict[str, dict | Exception]):
    """A .get side_effect answering per id."""

    def get(**kwargs):
        answer = answers[kwargs["id"]]
        call = MagicMock()
        if isinstance(answer, Exception):
            call.execute.side_effect = answer
        else:
            call.execute.return_value = answer
        return call

    return get


def _draft_stub(draft_id: str, thread_id: str = "t1") -> dict:
    """A drafts.list entry."""
    return {"id": draft_id, "message": {"id": f"m-{draft_id}", "threadId": thread_id}}


class TestListDrafts:
    async def test_lists_drafts_with_get_message_metadata_shape(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {
            "drafts": [_draft_stub("d1"), _draft_stub("d2", "t2")],
            "nextPageToken": "next",
            "resultSizeEstimate": 2,
        }
        _messages_api(gmail_svc).get.side_effect = _get_by_id(
            {
                "m-d1": _metadata_draft(
                    "d1",
                    headers={
                        "To": "a@example.com",
                        "Cc": "c@example.com",
                        "Subject": "First",
                        "Date": "Sun, 25 Oct 2026 10:00:00 +0000",
                    },
                )["message"],
                "m-d2": _metadata_draft("d2", thread_id="t2", headers={"Subject": "Second"})[
                    "message"
                ],
            }
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["list_drafts"](query="subject:First", page_token="tok", ctx=ctx)

        first, second = result["drafts"]
        assert first["id"] == "d1"
        # The same shape get_draft(include_body=False) returns, built by the same code.
        expected = await _gmail_tools["get_message"](message_id="m-d1", include_body=False, ctx=ctx)
        assert first["message"] == expected
        assert first["message"]["headers"]["to"] == "a@example.com"
        assert first["message"]["headers"]["cc"] == "c@example.com"
        assert first["message"]["headers"]["subject"] == "First"
        assert first["message"]["snippet"] == "snippet d1"
        assert second["id"] == "d2"
        assert second["message"]["thread_id"] == "t2"
        assert result["next_page_token"] == "next"
        assert result["result_size_estimate"] == 2
        _drafts_api(gmail_svc).list.assert_called_once_with(
            userId="me", maxResults=50, includeSpamTrash=False, q="subject:First", pageToken="tok"
        )
        _drafts_api(gmail_svc).get.assert_not_called()

    async def test_fetches_only_the_shaped_headers(self):
        # drafts.get has no metadataHeaders filter, so each draft's headers come
        # from messages.get with the same #793 trim get_message uses.
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {
            "drafts": [_draft_stub("d1")]
        }
        _messages_api(gmail_svc).get.return_value.execute.return_value = _metadata_draft("d1")[
            "message"
        ]

        await _gmail_tools["list_drafts"](ctx=_make_ctx(gmail_service=gmail_svc))

        _messages_api(gmail_svc).get.assert_called_once_with(
            userId="me", id="m-d1", format="metadata", metadataHeaders=_SHAPED_HEADER_NAMES
        )

    async def test_max_results_is_clamped(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {}

        result = await _gmail_tools["list_drafts"](
            max_results=10_000, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["drafts"] == []
        assert _drafts_api(gmail_svc).list.call_args.kwargs["maxResults"] == 500

    async def test_unreadable_draft_keeps_ids_and_reports_error(self):
        # A draft sent or updated between drafts.list and messages.get.
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {
            "drafts": [_draft_stub("gone", "t-gone"), _draft_stub("d1"), {"id": "no-msg"}],
        }
        _messages_api(gmail_svc).get.side_effect = _get_by_id(
            {"m-gone": Exception("notFound"), "m-d1": _metadata_draft("d1")["message"]}
        )

        result = await _gmail_tools["list_drafts"](ctx=_make_ctx(gmail_service=gmail_svc))

        gone, ok, no_msg = result["drafts"]
        assert gone == {
            "id": "gone",
            "message": {"id": "m-gone", "thread_id": "t-gone"},
            "error": "notFound",
        }
        assert ok["id"] == "d1"
        assert "error" not in ok
        assert no_msg == {
            "id": "no-msg",
            "message": {"id": None, "thread_id": None},
            "error": "drafts.list returned no message id",
        }

    async def test_list_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.side_effect = Exception("fail")

        result = await _gmail_tools["list_drafts"](ctx=_make_ctx(gmail_service=gmail_svc))

        assert result == {"error": "fail"}
        _messages_api(gmail_svc).get.assert_not_called()

    async def test_header_fetches_are_capped(self, monkeypatch):
        # Real cross-thread concurrency: the barrier is inside execute().
        monkeypatch.setattr(gmail_module, "_BODY_FETCH_CONCURRENCY", 2)
        lock = threading.Lock()
        in_flight = 0
        peak = 0

        def get(**kwargs):
            def execute(**_):
                nonlocal in_flight, peak
                with lock:
                    in_flight += 1
                    peak = max(peak, in_flight)
                time.sleep(0.02)
                with lock:
                    in_flight -= 1
                return {"id": kwargs["id"]}

            return SimpleNamespace(execute=execute)

        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {
            "drafts": [_draft_stub(f"d{i}") for i in range(8)]
        }
        _messages_api(gmail_svc).get.side_effect = get

        result = await _gmail_tools["list_drafts"](ctx=_make_ctx(gmail_service=gmail_svc))

        assert [d["id"] for d in result["drafts"]] == [f"d{i}" for i in range(8)]
        assert peak == 2


class TestGetDraft:
    def _full_draft(self) -> dict:
        message = _message(
            "m-d1",
            _text_part("text/plain", _b64(b"Hello draft")),
            {
                "partId": "1",
                "filename": "note.txt",
                "mimeType": "text/plain",
                "body": {"attachmentId": "att-1", "size": 4},
            },
        )
        message["labelIds"] = ["DRAFT"]
        return {"id": "d1", "message": message}

    async def test_shapes_message_like_get_message(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.return_value = self._full_draft()

        result = await _gmail_tools["get_draft"](
            draft_id="d1", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["id"] == "d1"
        message = result["message"]
        assert message["id"] == "m-d1"
        assert message["thread_id"] == "t1"
        assert message["label_ids"] == ["DRAFT"]
        assert message["headers"]["subject"] == "subject m-d1"
        assert message["body_plain"] == "Hello draft"
        assert message["attachments"] == [
            {
                "filename": "note.txt",
                "mime_type": "text/plain",
                "size": 4,
                "attachment_id": "att-1",
            }
        ]
        _drafts_api(gmail_svc).get.assert_called_once_with(userId="me", id="d1", format="full")

    async def test_include_body_false_fetches_metadata_only(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.return_value = _metadata_draft(
            "d1", headers={"Subject": "S"}
        )

        result = await _gmail_tools["get_draft"](
            draft_id="d1", include_body=False, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["message"]["headers"]["subject"] == "S"
        assert "body_plain" not in result["message"]
        _drafts_api(gmail_svc).get.assert_called_once_with(userId="me", id="d1", format="metadata")

    async def test_local_path_writes_json_with_draft_manifest(self, tmp_path):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.return_value = self._full_draft()

        result = await _gmail_tools["get_draft"](
            draft_id="d1", local_path=f"{tmp_path}/", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["draft_id"] == "d1"
        written = json.loads((tmp_path / "draft_d1.json").read_text())
        assert written["id"] == "d1"
        assert written["message"]["body_plain"] == "Hello draft"

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.side_effect = Exception("notFound")

        result = await _gmail_tools["get_draft"](
            draft_id="missing", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result == {"error": "notFound"}


def _updated_raw(gmail_svc):
    return _parse_raw(_drafts_api(gmail_svc).update.call_args.kwargs["body"]["message"]["raw"])


class TestUpdateDraft:
    @staticmethod
    def _svc(current: dict) -> MagicMock:
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.return_value = current
        _drafts_api(gmail_svc).update.return_value.execute.return_value = {
            "id": current["id"],
            "message": {"id": "m-new", "threadId": "t1", "labelIds": ["DRAFT"]},
        }
        return gmail_svc

    async def test_replaces_content_and_keeps_id(self):
        gmail_svc = self._svc(_metadata_draft("d1", headers={"Subject": "old", "Cc": "x@e.com"}))

        result = await _gmail_tools["update_draft"](
            draft_id="d1",
            to=["new@example.com"],
            subject="new subject",
            body="new body",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert result == {
            "id": "d1",
            "message": {"id": "m-new", "thread_id": "t1", "label_ids": ["DRAFT"]},
        }
        kwargs = _drafts_api(gmail_svc).update.call_args.kwargs
        assert kwargs["id"] == "d1"
        assert kwargs["body"]["id"] == "d1"
        msg = _updated_raw(gmail_svc)
        assert msg["To"] == "new@example.com"
        assert msg["Subject"] == "new subject"
        assert msg["Cc"] is None
        assert msg.get_payload(decode=True) == b"new body"
        _drafts_api(gmail_svc).get.assert_called_once_with(userId="me", id="d1", format="metadata")

    async def test_reply_draft_stays_in_its_thread(self):
        gmail_svc = self._svc(
            _metadata_draft(
                "d1",
                thread_id="t-reply",
                headers={
                    "From": "Me <alias@example.com>",
                    "Subject": "Re: plans",
                    "In-Reply-To": "<orig@example.com>",
                    "References": "<root@example.com> <orig@example.com>",
                },
            )
        )

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="them@example.com",
            subject="Re: plans",
            body="revised",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        message = _drafts_api(gmail_svc).update.call_args.kwargs["body"]["message"]
        assert message["threadId"] == "t-reply"
        msg = _updated_raw(gmail_svc)
        assert msg["In-Reply-To"] == "<orig@example.com>"
        assert msg["References"] == "<root@example.com> <orig@example.com>"
        assert msg["From"] == "Me <alias@example.com>"

    async def test_draft_without_thread_sends_no_thread_id(self):
        current = _metadata_draft("d1")
        current["message"].pop("threadId")
        gmail_svc = self._svc(current)

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        message = _drafts_api(gmail_svc).update.call_args.kwargs["body"]["message"]
        assert "threadId" not in message
        msg = _updated_raw(gmail_svc)
        assert msg["In-Reply-To"] is None
        assert msg["From"] is None

    async def test_keep_attachments_carries_old_ones_before_new_ones(self):
        old_raw = gmail_module._build_raw_message(
            to="a@example.com",
            subject="Re: s",
            body="old body",
            body_html="<p>old</p>",
            attachments=[
                {"content_base64": _b64(b"old one"), "filename": "old.txt"},
                {"content_base64": _b64(b"\x89PNG"), "filename": "pic.png"},
            ],
            in_reply_to="<orig@example.com>",
            references="<orig@example.com>",
            from_="alias@example.com",
        )
        gmail_svc = self._svc(
            {"id": "d1", "message": {"id": "m-d1", "threadId": "t1", "raw": old_raw}}
        )

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="Re: s",
            body="new body",
            attachments=[{"content_base64": _b64(b"new one"), "filename": "new.txt"}],
            keep_attachments=True,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        _drafts_api(gmail_svc).get.assert_called_once_with(userId="me", id="d1", format="raw")
        msg = _updated_raw(gmail_svc)
        body, *atts = msg.get_payload()
        assert body.get_content_type() == "text/plain"
        assert body.get_payload(decode=True) == b"new body"
        assert [(a.get_filename(), a.get_payload(decode=True)) for a in atts] == [
            ("old.txt", b"old one"),
            ("pic.png", b"\x89PNG"),
            ("new.txt", b"new one"),
        ]
        assert msg["In-Reply-To"] == "<orig@example.com>"
        assert msg["From"] == "alias@example.com"
        message = _drafts_api(gmail_svc).update.call_args.kwargs["body"]["message"]
        assert message["threadId"] == "t1"

    async def test_keep_attachments_on_draft_without_any(self):
        old_raw = gmail_module._build_raw_message(to="a@example.com", subject="s", body="old")
        gmail_svc = self._svc({"id": "d1", "message": {"id": "m-d1", "raw": old_raw}})

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="new",
            keep_attachments=True,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        msg = _updated_raw(gmail_svc)
        assert msg.get_content_type() == "text/plain"
        assert msg.get_payload(decode=True) == b"new"

    async def test_without_keep_attachments_old_ones_are_dropped(self):
        # format='metadata' carries no attachment bytes, so nothing old can be attached.
        gmail_svc = self._svc(_metadata_draft("d1"))

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert _updated_raw(gmail_svc).get_content_type() == "text/plain"

    async def test_get_error_skips_update(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).get.return_value.execute.side_effect = Exception("notFound")

        result = await _gmail_tools["update_draft"](
            draft_id="missing",
            to="a@example.com",
            subject="s",
            body="b",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert result == {"error": "notFound"}
        _drafts_api(gmail_svc).update.assert_not_called()

    async def test_update_error_returns_error_dict(self):
        gmail_svc = self._svc(_metadata_draft("d1"))
        _drafts_api(gmail_svc).update.return_value.execute.side_effect = Exception("fail")

        result = await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert result == {"error": "fail"}


class TestExistingDraftFromRaw:
    def test_folded_headers_are_unfolded(self):
        raw = (
            b"From: alias@example.com\r\n"
            b"To: a@example.com\r\n"
            b"References: <one@example.com>\r\n <two@example.com>\r\n"
            b"In-Reply-To:\r\n <two@example.com>\r\n"
            b"\r\n"
            b"body\r\n"
        )
        existing = gmail_module._existing_draft_from_raw(
            {"threadId": "t1", "raw": _b64(raw, pad=False)}
        )
        assert existing.references == "<one@example.com> <two@example.com>"
        assert existing.in_reply_to == "<two@example.com>"
        assert existing.from_ == "alias@example.com"
        assert existing.thread_id == "t1"
        assert existing.attachments == []

    def test_multipart_without_boundary_carries_no_parts(self):
        # With no boundary the parser can't split the body, so the payload is one
        # string; walking it crashed on its characters (PR #1813 QA round 1).
        raw = b"From: a@example.com\r\nContent-Type: multipart/mixed\r\n\r\nhello\r\n"
        existing = gmail_module._existing_draft_from_raw({"raw": _b64(raw)})
        assert existing.attachments == []
        assert existing.inline == []

    def test_nested_multipart_without_boundary_keeps_its_siblings(self):
        raw = (
            b"From: a@example.com\r\n"
            b'Content-Type: multipart/mixed; boundary="outer"\r\n'
            b"\r\n"
            b"--outer\r\n"
            b"Content-Type: multipart/alternative\r\n"
            b"\r\n"
            b"unsplittable\r\n"
            b"--outer\r\n"
            b"Content-Type: text/plain\r\n"
            b'Content-Disposition: attachment; filename="a.txt"\r\n'
            b"\r\n"
            b"attached\r\n"
            b"--outer--\r\n"
        )
        existing = gmail_module._existing_draft_from_raw({"raw": _b64(raw)})
        assert [a.get_filename() for a in existing.attachments] == ["a.txt"]

    def test_attachment_inside_attached_message_stays_with_it(self):
        inner = gmail_module._build_raw_message(
            to="x@example.com",
            subject="inner",
            body="inner body",
            attachments=[{"content_base64": _b64(b"inner att"), "filename": "inner.txt"}],
        )
        outer = gmail_module._build_raw_message(
            to="a@example.com",
            subject="fwd",
            body="see attached",
            attachments=[
                {
                    "content_base64": base64.b64encode(base64.urlsafe_b64decode(inner)).decode(),
                    "filename": "fwd.eml",
                    "mime_type": "message/rfc822",
                }
            ],
        )
        existing = gmail_module._existing_draft_from_raw({"raw": outer})
        assert [a.get_filename() for a in existing.attachments] == ["fwd.eml"]

    def test_8bit_headers_decode_instead_of_crashing(self):
        # compat32 returns an email.header.Header for raw 8-bit UTF-8, which has no
        # splitlines() (PR #1227 QA).
        raw = (
            "From: José Pérez <qa@example.com>\r\n"
            "References: <a@example.com>\r\n"
            "In-Reply-To: <a@example.com>\r\n"
            "\r\n"
            "body\r\n"
        ).encode()
        existing = gmail_module._existing_draft_from_raw({"raw": _b64(raw)})
        assert existing.from_ == "José Pérez <qa@example.com>"
        assert existing.references == "<a@example.com>"
        assert existing.in_reply_to == "<a@example.com>"

    def test_rfc2047_from_decodes_to_the_same_text(self):
        raw = b"From: =?utf-8?b?Sm9zw6kgUMOpcmV6?= <qa@example.com>\r\n\r\nbody\r\n"
        existing = gmail_module._existing_draft_from_raw({"raw": _b64(raw)})
        assert existing.from_ == "José Pérez <qa@example.com>"


def _inline_image(cid: str = "<img1@example.com>") -> MIMEBase:
    part = MIMEBase("image", "png")
    part.set_payload(b"\x89PNG-inline")
    encoders.encode_base64(part)
    part["Content-ID"] = cid
    part.add_header("Content-Disposition", "inline")
    return part


def _draft_with_inline_and_nameless_parts() -> str:
    """mixed[alternative[plain, related[html, cid image]], nameless attachment,
    nameless text/calendar]: parts get_draft lists without a filename."""
    related = MIMEMultipart("related")
    related.attach(MIMEText('<p>old <img src="cid:img1@example.com"></p>', "html", "utf-8"))
    related.attach(_inline_image())
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText("old body", "plain", "utf-8"))
    alt.attach(related)
    root = MIMEMultipart("mixed")
    root.attach(alt)
    nameless = MIMEBase("application", "octet-stream")
    nameless.set_payload(b"nameless bytes")
    encoders.encode_base64(nameless)
    nameless.add_header("Content-Disposition", "attachment")
    root.attach(nameless)
    root.attach(MIMEText("BEGIN:VCALENDAR", "calendar", "utf-8"))
    root["To"] = "a@example.com"
    root["Subject"] = "s"
    return base64.urlsafe_b64encode(root.as_bytes()).decode()


class TestCarriedParts:
    def test_keeps_every_non_body_part(self):
        existing = gmail_module._existing_draft_from_raw(
            {"raw": _draft_with_inline_and_nameless_parts()}
        )
        assert [a.get_content_type() for a in existing.attachments] == [
            "application/octet-stream",
            "text/calendar",
        ]
        assert [p["Content-ID"] for p in existing.inline] == ["<img1@example.com>"]

    def test_named_text_part_is_an_attachment_not_a_body(self):
        raw = gmail_module._build_raw_message(
            to="a@example.com",
            subject="s",
            body="the body",
            attachments=[{"content_base64": _b64(b"notes"), "filename": "notes.txt"}],
        )
        existing = gmail_module._existing_draft_from_raw({"raw": raw})
        assert [a.get_filename() for a in existing.attachments] == ["notes.txt"]

    def test_a_later_nameless_text_part_still_carries_as_an_attachment(self):
        # Only forward_message joins a split body (join_bodies); update_draft keeps
        # carrying a draft's later text part as it did.
        data = base64.urlsafe_b64encode(_split_body_original("plain").as_bytes()).decode()

        existing = gmail_module._existing_draft_from_raw({"raw": data})

        assert [a.get_content_type() for a in existing.attachments] == ["text/plain"]
        assert [p["Content-ID"] for p in existing.inline] == ["<img1@example.com>"]

    def test_single_part_text_draft_carries_nothing(self):
        raw = gmail_module._build_raw_message(to="a@example.com", subject="s", body="the body")
        existing = gmail_module._existing_draft_from_raw({"raw": raw})
        assert existing.attachments == []
        assert existing.inline == []

    def test_single_part_attachment_draft_keeps_its_attachment(self):
        # get_draft lists the lone part as an attachment, so keep_attachments keeps
        # it, without the draft's own To/Subject headers (#1206).
        msg = MIMEBase("application", "pdf")
        msg.set_payload(b"%PDF")
        encoders.encode_base64(msg)
        msg.add_header("Content-Disposition", "attachment", filename="a.pdf")
        msg["To"] = "a@example.com"
        msg["Subject"] = "s"
        data = base64.urlsafe_b64encode(msg.as_bytes()).decode()

        existing = gmail_module._existing_draft_from_raw({"raw": data})

        [part] = existing.attachments
        assert part.get_filename() == "a.pdf"
        assert part.get_payload(decode=True) == b"%PDF"
        assert part["To"] is None
        assert part["Subject"] is None


class TestUpdateDraftFixes:
    """PR #1227 QA round 1."""

    _svc = staticmethod(TestUpdateDraft._svc)

    @pytest.mark.parametrize("keep_attachments", [False, True])
    async def test_non_ascii_from_survives_both_paths(self, keep_attachments):
        # The metadata path gets Gmail's decoded From; the raw path gets the
        # RFC 2047 word. Either way only the display name is encoded on the way out.
        raw = b"From: =?utf-8?b?Sm9zw6kgUMOpcmV6?= <qa@example.com>\r\nTo: a@example.com\r\n\r\nb"
        current = _metadata_draft("d1", headers={"From": '"José Pérez" <qa@example.com>'})
        current["message"]["raw"] = _b64(raw)
        gmail_svc = self._svc(current)

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            keep_attachments=keep_attachments,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        update_raw = _drafts_api(gmail_svc).update.call_args.kwargs["body"]["message"]["raw"]
        raw_bytes = base64.urlsafe_b64decode(update_raw)
        from_line = next(ln for ln in raw_bytes.split(b"\n") if ln.startswith(b"From:"))
        assert from_line.rstrip().endswith(b" <qa@example.com>"), from_line
        parsed = message_from_bytes(raw_bytes, policy=email.policy.default)
        assert str(parsed["From"]) == "José Pérez <qa@example.com>"

    async def test_missing_attachment_fails_before_any_api_call(self, tmp_path):
        gmail_svc = MagicMock()

        result = await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            attachments=[{"local_path": str(tmp_path / "missing.txt")}],
            keep_attachments=True,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert "error" in result
        gmail_svc.users.assert_not_called()

    async def test_refused_attachment_fails_before_any_api_call(self, monkeypatch):
        def refuse(path):
            raise LocalFileAccessError(f"refused: {path}")

        monkeypatch.setattr(gmail_module, "check_read", refuse)
        gmail_svc = MagicMock()

        result = await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="b",
            attachments=[{"local_path": "/etc/hosts"}],
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert result == {"error": "refused: /etc/hosts"}
        gmail_svc.users.assert_not_called()

    async def test_inline_image_stays_related_to_new_html(self):
        gmail_svc = self._svc(
            {"id": "d1", "message": {"id": "m-d1", "raw": _draft_with_inline_and_nameless_parts()}}
        )

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="new body",
            body_html='<p>new <img src="cid:img1@example.com"></p>',
            keep_attachments=True,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        msg = _updated_raw(gmail_svc)
        alt, *atts = msg.get_payload()
        plain, related = alt.get_payload()
        assert plain.get_payload(decode=True) == b"new body"
        html, image = related.get_payload()
        assert related.get_content_type() == "multipart/related"
        assert b"new" in html.get_payload(decode=True)
        assert image["Content-ID"] == "<img1@example.com>"
        assert image.get_payload(decode=True) == b"\x89PNG-inline"
        assert [a.get_content_type() for a in atts] == ["application/octet-stream", "text/calendar"]

    async def test_inline_image_becomes_attachment_without_html(self):
        gmail_svc = self._svc(
            {"id": "d1", "message": {"id": "m-d1", "raw": _draft_with_inline_and_nameless_parts()}}
        )

        await _gmail_tools["update_draft"](
            draft_id="d1",
            to="a@example.com",
            subject="s",
            body="new body",
            keep_attachments=True,
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        msg = _updated_raw(gmail_svc)
        plain, *atts = msg.get_payload()
        assert plain.get_payload(decode=True) == b"new body"
        assert [a.get_content_type() for a in atts] == [
            "application/octet-stream",
            "text/calendar",
            "image/png",
        ]


class TestDeleteDraft:
    async def test_deletes_by_id(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).delete.return_value.execute.return_value = ""

        result = await _gmail_tools["delete_draft"](
            draft_id="d1", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result == {"id": "d1", "action": "deleted"}
        _drafts_api(gmail_svc).delete.assert_called_once_with(userId="me", id="d1")

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        _drafts_api(gmail_svc).delete.return_value.execute.side_effect = Exception("notFound")

        result = await _gmail_tools["delete_draft"](
            draft_id="missing", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result == {"error": "notFound"}


class TestDraftToolsNeverSend:
    """#1205: none of the draft-management tools may deliver mail. send_draft stays
    the only way a draft goes out."""

    _CALLS: ClassVar[list[tuple[str, dict]]] = [
        ("list_drafts", {}),
        ("get_draft", {"draft_id": "d1"}),
        ("get_draft", {"draft_id": "d1", "include_body": False}),
        ("update_draft", {"draft_id": "d1", "to": "a@example.com", "subject": "s", "body": "b"}),
        (
            "update_draft",
            {
                "draft_id": "d1",
                "to": "a@example.com",
                "subject": "s",
                "body": "b",
                "keep_attachments": True,
            },
        ),
        ("delete_draft", {"draft_id": "d1"}),
    ]

    def test_covers_every_draft_management_tool(self):
        assert {name for name, _ in self._CALLS} == {
            "list_drafts",
            "get_draft",
            "update_draft",
            "delete_draft",
        }

    @pytest.mark.parametrize(("name", "kwargs"), _CALLS)
    async def test_never_calls_a_send_method(self, name, kwargs):
        gmail_svc = MagicMock()
        draft = _metadata_draft("d1")
        draft["message"]["raw"] = gmail_module._build_raw_message(
            to="a@example.com", subject="s", body="b"
        )
        _drafts_api(gmail_svc).list.return_value.execute.return_value = {
            "drafts": [_draft_stub("d1")]
        }
        _messages_api(gmail_svc).get.return_value.execute.return_value = draft["message"]
        _drafts_api(gmail_svc).get.return_value.execute.return_value = draft
        _drafts_api(gmail_svc).update.return_value.execute.return_value = draft

        result = await _gmail_tools[name](**kwargs, ctx=_make_ctx(gmail_service=gmail_svc))

        assert "error" not in result
        called = [c[0] for c in gmail_svc.mock_calls]
        assert called, "the tool made no API call at all"
        assert not [c for c in called if "send" in c or "insert" in c or "import_" in c]


class TestReplyToMessage:
    async def test_sets_reply_headers_and_thread_id(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "payload": {
                "headers": [
                    {"name": "From", "value": "alice@example.com"},
                    {"name": "To", "value": "me@example.com"},
                    {"name": "Cc", "value": "cc@example.com"},
                    {"name": "Subject", "value": "Hello"},
                    {"name": "Message-ID", "value": "<orig@example.com>"},
                    {"name": "References", "value": "<earlier@example.com>"},
                ]
            },
        }
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "reply-1",
            "threadId": "t1",
            "labelIds": ["SENT"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["reply_to_message"](message_id="m1", body="Thanks", ctx=ctx)

        send_body = gmail_svc.users.return_value.messages.return_value.send.call_args.kwargs["body"]
        assert send_body["threadId"] == "t1"
        parsed = message_from_bytes(base64.urlsafe_b64decode(send_body["raw"].encode("utf-8")))
        assert parsed["To"] == "alice@example.com"
        assert parsed["Subject"] == "Re: Hello"
        assert parsed["In-Reply-To"] == "<orig@example.com>"
        assert "<earlier@example.com>" in parsed["References"]
        assert "<orig@example.com>" in parsed["References"]
        assert result["id"] == "reply-1"

    async def test_reply_all_excludes_authenticated_mailbox(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.getProfile.return_value.execute.return_value = {
            "emailAddress": "me@example.com",
        }
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Alice <alice@example.com>"},
                    {"name": "To", "value": "Me <me@example.com>, Bob <bob@example.com>"},
                    {"name": "Cc", "value": "Carol <carol@example.com>, me@example.com"},
                    {"name": "Subject", "value": "Hello"},
                    {"name": "Message-ID", "value": "<orig@example.com>"},
                ]
            },
        }
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "reply-all-1",
            "threadId": "t1",
            "labelIds": ["SENT"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="Thanks all", reply_all=True, ctx=ctx
        )

        gmail_svc.users.return_value.getProfile.assert_called_once_with(userId="me")
        send_body = gmail_svc.users.return_value.messages.return_value.send.call_args.kwargs["body"]
        parsed = message_from_bytes(base64.urlsafe_b64decode(send_body["raw"].encode("utf-8")))
        to_addrs = {addr.lower() for _, addr in getaddresses([parsed["To"] or ""]) if addr}
        cc_addrs = {addr.lower() for _, addr in getaddresses([parsed["Cc"] or ""]) if addr}
        assert "me@example.com" not in to_addrs
        assert "me@example.com" not in cc_addrs
        assert "alice@example.com" in to_addrs
        assert "bob@example.com" in to_addrs
        assert "carol@example.com" in cc_addrs
        assert result["id"] == "reply-all-1"

    async def test_api_error_on_fetch_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.side_effect = (
            Exception("notFound")
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["reply_to_message"](
            message_id="missing", body="Thanks", ctx=ctx
        )

        assert "error" in result


def _reply_recipients_for(
    headers, *, label_ids=None, reply_all=False, mailbox="me@example.com", aliases=()
):
    """Run reply_to_message against a stubbed original; return (To, Cc) address sets."""
    gmail_svc = MagicMock()
    gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list.return_value.execute.return_value = {
        "sendAs": [{"sendAsEmail": a} for a in (mailbox, *aliases)],
    }
    gmail_svc.users.return_value.getProfile.return_value.execute.return_value = {
        "emailAddress": mailbox,
    }
    gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "labelIds": label_ids or ["INBOX"],
        "payload": {
            "headers": [{"name": k, "value": v} for k, v in headers.items()]
            + [{"name": "Subject", "value": "Hi"}, {"name": "Message-ID", "value": "<o@x>"}]
        },
    }
    gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
        "id": "r1",
        "threadId": "t1",
    }
    ctx = _make_ctx(gmail_service=gmail_svc)

    async def run():
        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", reply_all=reply_all, ctx=ctx
        )
        assert "error" not in result, result
        parsed = message_from_bytes(_raw_payload_from_send_call(gmail_svc))
        to = {a.lower() for _, a in getaddresses([parsed["To"] or ""]) if a}
        cc = {a.lower() for _, a in getaddresses([parsed["Cc"] or ""]) if a}
        return to, cc, gmail_svc

    return run()


class TestReplyRecipients:
    """#791: resolve reply recipients like a standard mail client."""

    async def test_reply_to_header_wins_over_from(self):
        to, cc, _ = await _reply_recipients_for(
            {
                "From": "No Reply <noreply@vendor.example>",
                "Reply-To": "Support <support@vendor.example>",
                "To": "me@example.com",
            }
        )
        assert to == {"support@vendor.example"}
        assert cc == set()

    async def test_plain_reply_without_reply_to_uses_from(self):
        to, _, gmail_svc = await _reply_recipients_for(
            {"From": "alice@example.com", "To": "me@example.com"}
        )
        assert to == {"alice@example.com"}
        # sendAs.list includes the primary address, so no getProfile fallback.
        gmail_svc.users.return_value.getProfile.assert_not_called()

    async def test_plain_reply_drops_own_address(self):
        # QA round 1 finding 1 (reproduced live): own message To: me, me+x.
        to, _, _ = await _reply_recipients_for(
            {"From": "me@example.com", "To": "me@example.com, bob@example.com"},
            label_ids=["SENT"],
        )
        assert to == {"bob@example.com"}

    async def test_plain_reply_drops_own_address_from_reply_to(self):
        to, _, _ = await _reply_recipients_for(
            {
                "From": "alice@example.com",
                "Reply-To": "me@example.com, team@example.com",
                "To": "me@example.com",
            }
        )
        assert to == {"team@example.com"}

    async def test_plain_reply_detects_own_message_by_address_without_sent_label(self):
        # Finding 3: a message the mailbox sent from another client, without SENT.
        to, _, _ = await _reply_recipients_for(
            {"From": "Me <ME@example.com>", "To": "bob@example.com"},
        )
        assert to == {"bob@example.com"}

    async def test_own_cc_only_message_plain_reply_goes_to_cc(self):
        # Finding 2 (reproduced live): own message with only a Cc, no To.
        to, cc, _ = await _reply_recipients_for(
            {"From": "me@example.com", "Cc": "carol@example.com"},
            label_ids=["SENT"],
        )
        assert to == {"carol@example.com"}
        assert cc == set()

    async def test_own_cc_only_message_reply_all_promotes_cc_and_excludes_self(self):
        to, cc, _ = await _reply_recipients_for(
            {"From": "me@example.com", "Cc": "carol@example.com"},
            label_ids=["SENT"],
            reply_all=True,
        )
        assert to == {"carol@example.com"}
        assert cc == set()

    async def test_reply_to_self_falls_back_to_reply_to_not_noreply_from(self):
        # Finding 4: plain reply and reply_all must agree, and never pick the
        # no-reply From that Reply-To exists to avoid.
        headers = {
            "From": "noreply@tool.example",
            "Reply-To": "me@example.com",
            "To": "me@example.com",
        }
        plain_to, _, _ = await _reply_recipients_for(headers)
        all_to, all_cc, _ = await _reply_recipients_for(headers, reply_all=True)
        assert plain_to == all_to == {"me@example.com"}
        assert all_cc == set()

    async def test_send_as_aliases_are_excluded_and_mark_own_mail(self):
        # Finding 5: aliases from sendAs.list count as the mailbox.
        to, cc, _ = await _reply_recipients_for(
            {
                "From": "Work Me <me@work.example>",
                "To": "bob@example.com, me@example.com",
                "Cc": "me@work.example, carol@example.com",
            },
            reply_all=True,
            aliases=("me@work.example",),
        )
        assert to == {"bob@example.com"}
        assert cc == {"carol@example.com"}

    async def test_send_as_failure_falls_back_to_profile_with_warning(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list.return_value.execute.side_effect = Exception(
            "forbidden"
        )
        gmail_svc.users.return_value.getProfile.return_value.execute.return_value = {
            "emailAddress": "Me@Example.com",
        }
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)

        own, warning = await gmail_module._own_addresses(lc)

        assert own == {"me@example.com"}
        assert warning == gmail_module._ALIASES_UNRESOLVED
        # An incomplete answer isn't cached, so the next call retries sendAs.list.
        assert lc.gmail_own_addresses is None

    async def test_reply_to_with_multiple_addresses_keeps_all(self):
        to, _, _ = await _reply_recipients_for(
            {
                "From": "alice@example.com",
                "Reply-To": "a@example.com, b@example.com",
                "To": "me@example.com",
            }
        )
        assert to == {"a@example.com", "b@example.com"}

    async def test_reply_all_uses_reply_to_instead_of_from(self):
        # Mailing-list shape: From is the poster, Reply-To and To are the list.
        to, cc, _ = await _reply_recipients_for(
            {
                "From": "poster@example.com",
                "Reply-To": "list@lists.example",
                "To": "list@lists.example",
                "Cc": "me@example.com, carol@example.com",
            },
            reply_all=True,
        )
        assert to == {"list@lists.example"}
        assert cc == {"carol@example.com"}

    async def test_reply_to_own_sent_message_goes_to_original_to(self):
        to, _, _ = await _reply_recipients_for(
            {"From": "Me <me@example.com>", "To": "Bob <bob@example.com>"},
            label_ids=["SENT"],
        )
        assert to == {"bob@example.com"}

    async def test_own_sent_message_ignores_its_own_reply_to(self):
        to, _, _ = await _reply_recipients_for(
            {
                "From": "me@example.com",
                "Reply-To": "team@example.com",
                "To": "bob@example.com",
            },
            label_ids=["SENT"],
        )
        assert to == {"bob@example.com"}

    async def test_reply_all_to_own_sent_message(self):
        to, cc, _ = await _reply_recipients_for(
            {
                "From": "me@example.com",
                "To": "bob@example.com, dan@example.com",
                "Cc": "carol@example.com, me@example.com",
            },
            label_ids=["SENT"],
            reply_all=True,
        )
        assert to == {"bob@example.com", "dan@example.com"}
        assert cc == {"carol@example.com"}

    async def test_reply_all_detects_own_message_by_address_without_sent_label(self):
        # e.g. a message the mailbox sent from another client, filed without SENT.
        to, _, _ = await _reply_recipients_for(
            {"From": "Me <ME@example.com>", "To": "bob@example.com"},
            reply_all=True,
        )
        assert to == {"bob@example.com"}

    async def test_message_sent_only_to_self_falls_back_to_self(self):
        to, _, _ = await _reply_recipients_for(
            {"From": "me@example.com", "To": "me@example.com"},
            label_ids=["SENT", "INBOX"],
            reply_all=True,
        )
        assert to == {"me@example.com"}

    async def test_message_to_self_with_cc_goes_to_cc_not_self(self):
        # Companion to the above: the self fallback applies only when nobody else
        # is on the message, so it never swallows a Cc'd person.
        for reply_all in (False, True):
            to, cc, _ = await _reply_recipients_for(
                {"From": "me@example.com", "To": "me@example.com", "Cc": "carol@example.com"},
                label_ids=["SENT", "INBOX"],
                reply_all=reply_all,
            )
            assert to == {"carol@example.com"}, reply_all
            assert cc == set()


class TestModifyLabels:
    async def test_modifies_message_labels(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.modify.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "labelIds": ["INBOX"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["modify_labels"](
            message_id="m1", remove_label_ids=["UNREAD"], ctx=ctx
        )

        kwargs = gmail_svc.users.return_value.messages.return_value.modify.call_args.kwargs
        assert kwargs["id"] == "m1"
        assert kwargs["body"] == {"removeLabelIds": ["UNREAD"]}
        assert result["label_ids"] == ["INBOX"]

    async def test_modifies_thread_labels(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.threads.return_value.modify.return_value.execute.return_value = {
            "id": "t1",
            "messages": [{"id": "m1", "labelIds": ["STARRED"]}],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["modify_labels"](
            thread_id="t1", add_label_ids=["STARRED"], ctx=ctx
        )

        assert result["id"] == "t1"
        assert result["messages"][0]["label_ids"] == ["STARRED"]

    async def test_rejects_missing_target(self):
        ctx = _make_ctx(gmail_service=MagicMock())

        result = await _gmail_tools["modify_labels"](add_label_ids=["STARRED"], ctx=ctx)

        assert "error" in result
        assert "exactly one" in result["error"]

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.modify.return_value.execute.side_effect = Exception(
            "invalid"
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["modify_labels"](
            message_id="m1", add_label_ids=["STARRED"], ctx=ctx
        )

        assert "error" in result


class TestTrashMessage:
    async def test_trashes_and_maps_response(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.trash.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "labelIds": ["TRASH"],
        }
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["trash_message"](message_id="m1", ctx=ctx)

        assert result == {
            "id": "m1",
            "thread_id": "t1",
            "label_ids": ["TRASH"],
            "action": "trashed",
        }

    async def test_api_error_returns_error_dict(self):
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.messages.return_value.trash.return_value.execute.side_effect = Exception(
            "notFound"
        )
        ctx = _make_ctx(gmail_service=gmail_svc)

        result = await _gmail_tools["trash_message"](message_id="missing", ctx=ctx)

        assert "error" in result


def _parse_raw(raw: str):
    return message_from_bytes(base64.urlsafe_b64decode(raw.encode("utf-8")))


class TestBuildRawMessageAttachments:
    """#823 P4: attachment branches of _build_raw_message, plus #802's MIME guess."""

    def _attachment(self, **att):
        msg = _parse_raw(
            gmail_module._build_raw_message(
                to="a@example.com", subject="s", body="b", attachments=[att]
            )
        )
        assert msg.get_content_type() == "multipart/mixed"
        body, part = msg.get_payload()
        assert body.get_content_type() == "text/plain"
        return part

    def test_local_path_uses_file_name_bytes_and_guessed_type(self, tmp_path):
        path = tmp_path / "report.csv"
        path.write_bytes(b"a,b\n1,2\n")

        part = self._attachment(local_path=str(path))

        assert part.get_filename() == "report.csv"
        assert part.get_content_type() == "text/csv"
        assert part.get_payload(decode=True) == b"a,b\n1,2\n"

    def test_explicit_filename_overrides_local_path_name(self, tmp_path):
        path = tmp_path / "tmp123"
        path.write_bytes(b"%PDF")

        part = self._attachment(local_path=str(path), filename="invoice.pdf")

        assert part.get_filename() == "invoice.pdf"
        assert part.get_content_type() == "application/pdf"

    def test_content_base64_with_explicit_non_application_type(self):
        part = self._attachment(
            content_base64=base64.b64encode(b"\x89PNG").decode(),
            filename="pic.dat",
            mime_type="image/png",
        )

        assert part.get_filename() == "pic.dat"
        assert part.get_content_type() == "image/png"
        assert part.get_payload(decode=True) == b"\x89PNG"

    def test_explicit_application_type_is_kept(self):
        part = self._attachment(
            content_base64=base64.b64encode(b"{}").decode(),
            filename="data.bin",
            mime_type="application/json",
        )

        assert part.get_content_type() == "application/json"

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("notes.txt", "text/plain"),
            ("photo.JPG", "image/jpeg"),
            ("archive.csv.gz", "application/gzip"),
            ("attachment", "application/octet-stream"),
            ("weird.zzzunknown", "application/octet-stream"),
        ],
    )
    def test_missing_mime_type_is_guessed_from_filename(self, filename, expected):
        part = self._attachment(content_base64=base64.b64encode(b"x").decode(), filename=filename)

        assert part.get_content_type() == expected

    @pytest.mark.parametrize("filename", ["fwd.eml", "page.mht", "page.mhtml"])
    def test_guessed_message_types_fall_back_to_octet_stream(self, filename):
        # PR #928 QA: message/rfc822 forbids base64 (RFC 2046 §5.2.1), so a guessed
        # one went out unreadable; the bytes must round-trip unchanged.
        raw = b"From: a@example.com\r\nSubject: inner\r\n\r\nhi\r\n"
        part = self._attachment(content_base64=base64.b64encode(raw).decode(), filename=filename)

        assert part.get_content_type() == "application/octet-stream"
        assert part.get_payload(decode=True) == raw

    def test_explicit_message_rfc822_is_attached_as_message_part(self):
        raw = b"From: a@example.com\r\nSubject: inner\r\n\r\nhi\r\n"
        part = self._attachment(
            content_base64=base64.b64encode(raw).decode(),
            filename="fwd.eml",
            mime_type="message/rfc822",
        )

        assert part.get_content_type() == "message/rfc822"
        assert part["Content-Transfer-Encoding"] is None
        [inner] = part.get_payload()
        assert inner["Subject"] == "inner"

    @pytest.mark.parametrize("mime_type", ["multipart/mixed", "message/partial"])
    def test_explicit_other_message_or_multipart_type_raises(self, mime_type):
        with pytest.raises(ValueError, match="can't be sent as an attachment"):
            self._attachment(
                content_base64=base64.b64encode(b"x").decode(), filename="a", mime_type=mime_type
            )

    @pytest.mark.parametrize(
        "mime_type", ["pdf", "a/b/c", "", "application/", "/pdf", "text/", "text /plain"]
    )
    def test_malformed_explicit_type_raises_or_guesses(self, mime_type):
        if not mime_type:
            # Empty means "not given": guessed from the filename.
            part = self._attachment(
                content_base64=base64.b64encode(b"x").decode(),
                filename="a.pdf",
                mime_type=mime_type,
            )
            assert part.get_content_type() == "application/pdf"
            return
        with pytest.raises(ValueError, match="type/subtype"):
            self._attachment(
                content_base64=base64.b64encode(b"x").decode(), filename="a", mime_type=mime_type
            )

    def test_guessed_text_with_utf8_bytes_gets_utf8_charset(self):
        # PR #928 QA: a text part with no charset reads as US-ASCII.
        raw = "héllo ✓\n".encode()
        part = self._attachment(content_base64=base64.b64encode(raw).decode(), filename="notes.txt")

        assert part.get_content_type() == "text/plain"
        assert part.get_content_charset() == "utf-8"
        assert part.get_payload(decode=True) == raw

    def test_guessed_text_with_non_utf8_bytes_is_octet_stream(self):
        raw = "héllo".encode("latin-1")
        part = self._attachment(content_base64=base64.b64encode(raw).decode(), filename="notes.txt")

        assert part.get_content_type() == "application/octet-stream"
        assert part.get_payload(decode=True) == raw

    def test_explicit_text_charset_is_kept(self):
        raw = "héllo".encode("latin-1")
        part = self._attachment(
            content_base64=base64.b64encode(raw).decode(),
            filename="notes.txt",
            mime_type="text/plain; charset=iso-8859-1",
        )

        assert part.get_content_type() == "text/plain"
        assert part.get_content_charset() == "iso-8859-1"
        assert part.get_payload(decode=True) == raw

    def test_explicit_text_without_charset_and_non_utf8_bytes_is_left_alone(self):
        raw = "héllo".encode("latin-1")
        part = self._attachment(
            content_base64=base64.b64encode(raw).decode(),
            filename="notes.txt",
            mime_type="text/plain",
        )

        assert part.get_content_type() == "text/plain"
        assert part.get_content_charset() is None

    def test_guess_ignores_host_mimetypes_database(self, monkeypatch):
        # PR #928 QA: e.g. a Windows host with Excel maps .csv to vnd.ms-excel.
        import mimetypes

        monkeypatch.setattr(
            mimetypes, "guess_type", lambda *a, **k: ("application/vnd.ms-excel", None)
        )

        assert gmail_module._guess_attachment_mime_type("data.csv") == "text/csv"

    def test_content_base64_without_filename_is_named_attachment(self):
        part = self._attachment(content_base64=base64.b64encode(b"x").decode())

        assert part.get_filename() == "attachment"
        assert part.get_content_type() == "application/octet-stream"

    def test_neither_source_raises_value_error(self):
        with pytest.raises(ValueError, match="local_path or content_base64"):
            gmail_module._build_raw_message(
                to="a@example.com", subject="s", body="b", attachments=[{"filename": "x.txt"}]
            )

    async def test_missing_source_surfaces_as_tool_error(self):
        gmail_svc = MagicMock()

        result = await _gmail_tools["send_message"](
            to="a@example.com",
            subject="s",
            body="b",
            attachments=[{"filename": "x.txt"}],
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert "local_path or content_base64" in result["error"]
        gmail_svc.users.return_value.messages.return_value.send.assert_not_called()


class TestBuildRawMessageHtml:
    """#823 P5: the multipart/alternative paths."""

    def test_body_html_alone_is_alternative_of_plain_and_html(self):
        msg = _parse_raw(
            gmail_module._build_raw_message(
                to="a@example.com", subject="s", body="plain", body_html="<b>html</b>"
            )
        )

        assert msg.get_content_type() == "multipart/alternative"
        plain, html = msg.get_payload()
        assert plain.get_content_type() == "text/plain"
        assert plain.get_payload(decode=True).decode() == "plain"
        assert html.get_content_type() == "text/html"
        assert html.get_payload(decode=True).decode() == "<b>html</b>"

    def test_body_html_with_attachments_nests_alternative_in_mixed(self):
        msg = _parse_raw(
            gmail_module._build_raw_message(
                to="a@example.com",
                subject="s",
                body="plain",
                body_html="<b>html</b>",
                attachments=[
                    {"content_base64": base64.b64encode(b"x").decode(), "filename": "a.txt"}
                ],
            )
        )

        assert msg.get_content_type() == "multipart/mixed"
        alt, att = msg.get_payload()
        assert alt.get_content_type() == "multipart/alternative"
        assert [p.get_content_type() for p in alt.get_payload()] == ["text/plain", "text/html"]
        assert att.get_filename() == "a.txt"


class TestComposeOffEventLoop:
    """#802: building the message (attachment reads included) runs off the event loop."""

    @pytest.mark.parametrize("tool", ["send_message", "create_draft"])
    async def test_compose_runs_in_worker_thread(self, monkeypatch, tool):
        threads = []
        real = gmail_module._build_raw_message

        def recording(**kwargs):
            threads.append(threading.current_thread())
            return real(**kwargs)

        monkeypatch.setattr(gmail_module, "_build_raw_message", recording)

        await _gmail_tools[tool](
            to="a@example.com", subject="s", body="b", ctx=_make_ctx(gmail_service=MagicMock())
        )

        assert len(threads) == 1
        assert threads[0] is not threading.main_thread()


class TestSubjectHeaderInjection:
    """#823 P6: a newline in subject is refused, not sent as an extra header."""

    @pytest.mark.parametrize("subject", ["Hi\nBcc: evil@example.com", "Hi\nthere"])
    @pytest.mark.parametrize("tool", ["send_message", "create_draft"])
    async def test_newline_in_subject_returns_error_and_sends_nothing(self, tool, subject):
        gmail_svc = MagicMock()

        result = await _gmail_tools[tool](
            to="a@example.com", subject=subject, body="b", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert "error" in result
        gmail_svc.users.return_value.messages.return_value.send.assert_not_called()
        gmail_svc.users.return_value.drafts.return_value.create.assert_not_called()


class TestModifyLabelsValidation:
    """#823 P7: the validation branches return before any API call."""

    async def test_rejects_both_targets(self):
        gmail_svc = MagicMock()

        result = await _gmail_tools["modify_labels"](
            message_id="m1",
            thread_id="t1",
            add_label_ids=["STARRED"],
            ctx=_make_ctx(gmail_service=gmail_svc),
        )

        assert "exactly one" in result["error"]
        gmail_svc.users.assert_not_called()

    @pytest.mark.parametrize("labels", [{}, {"add_label_ids": [], "remove_label_ids": []}])
    async def test_rejects_no_labels(self, labels):
        gmail_svc = MagicMock()

        result = await _gmail_tools["modify_labels"](
            message_id="m1", **labels, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert "at least one" in result["error"]
        gmail_svc.users.assert_not_called()


class TestReplySubject:
    """#823 P8: reply subject normalization."""

    @pytest.mark.parametrize(
        ("original", "expected"),
        [
            (None, "Re:"),
            ("", "Re:"),
            ("Hello", "Re: Hello"),
            ("Re: Hello", "Re: Hello"),
            ("RE: Hello", "RE: Hello"),
            ("re:Hello", "re:Hello"),
            ("Fwd: Hello", "Re: Fwd: Hello"),
        ],
    )
    async def test_subject(self, original, expected):
        headers = {"From": "alice@example.com", "To": "me@example.com"}
        if original is not None:
            headers["Subject"] = original
        gmail_svc = MagicMock()
        gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list.return_value.execute.return_value = {
            "sendAs": [{"sendAsEmail": "me@example.com"}],
        }
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "payload": {"headers": [{"name": k, "value": v} for k, v in headers.items()]},
        }
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "r1"
        }

        await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert message_from_bytes(_raw_payload_from_send_call(gmail_svc))["Subject"] == expected


class TestListClampingAndKwargs:
    """#823 P9 (list side; the get_* cap is covered by TestMessageSizeCap) and #795."""

    _RESOURCES: ClassVar[dict[str, str]] = {"list_messages": "messages", "list_threads": "threads"}

    def _list_mock(self, gmail_svc, tool):
        return getattr(gmail_svc.users.return_value, self._RESOURCES[tool]).return_value.list

    @pytest.mark.parametrize("tool", ["list_messages", "list_threads"])
    @pytest.mark.parametrize(("requested", "sent"), [(0, 1), (-5, 1), (500, 500), (10_000, 500)])
    async def test_max_results_is_clamped(self, tool, requested, sent):
        gmail_svc = MagicMock()
        self._list_mock(gmail_svc, tool).return_value.execute.return_value = {}

        await _gmail_tools[tool](max_results=requested, ctx=_make_ctx(gmail_service=gmail_svc))

        assert self._list_mock(gmail_svc, tool).call_args.kwargs["maxResults"] == sent

    @pytest.mark.parametrize("tool", ["list_messages", "list_threads"])
    async def test_unset_filters_are_omitted(self, tool):
        gmail_svc = MagicMock()
        self._list_mock(gmail_svc, tool).return_value.execute.return_value = {}

        result = await _gmail_tools[tool](ctx=_make_ctx(gmail_service=gmail_svc))

        assert self._list_mock(gmail_svc, tool).call_args.kwargs == {
            "userId": "me",
            "maxResults": 50,
            "includeSpamTrash": False,
        }
        assert result == {self._RESOURCES[tool]: [], "result_size_estimate": None}

    @pytest.mark.parametrize("tool", ["list_messages", "list_threads"])
    async def test_over_cap_raises_naming_pagination(self, monkeypatch, tool):
        from mcp_gee_sweet.tools import response_limits

        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 200)
        gmail_svc = MagicMock()
        self._list_mock(gmail_svc, tool).return_value.execute.return_value = {
            self._RESOURCES[tool]: [{"id": f"id-{i}", "threadId": "t"} for i in range(50)],
        }

        with pytest.raises(ValueError, match=rf"{tool}.*next_page_token"):
            await _gmail_tools[tool](ctx=_make_ctx(gmail_service=gmail_svc))


class TestOwnAddressResolution:
    """#802: own-address lookup failures are surfaced, and a full answer is cached."""

    def _gmail(self, *, send_as=None, send_as_error=None, profile=None, profile_error=None):
        gmail_svc = MagicMock()
        send_as_exec = gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list.return_value.execute
        if send_as_error:
            send_as_exec.side_effect = send_as_error
        else:
            send_as_exec.return_value = {"sendAs": [{"sendAsEmail": a} for a in send_as or []]}
        profile_exec = gmail_svc.users.return_value.getProfile.return_value.execute
        if profile_error:
            profile_exec.side_effect = profile_error
        else:
            profile_exec.return_value = {"emailAddress": profile} if profile else {}
        gmail_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "m1",
            "threadId": "t1",
            "payload": {
                "headers": [
                    {"name": "From", "value": "alice@example.com"},
                    {"name": "To", "value": "me@example.com, bob@example.com"},
                ]
            },
        }
        gmail_svc.users.return_value.messages.return_value.send.return_value.execute.return_value = {
            "id": "r1"
        }
        return gmail_svc

    async def test_full_answer_is_cached_on_lifespan_context(self):
        gmail_svc = self._gmail(send_as=["me@example.com", "me@work.example"])
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)

        first = await gmail_module._own_addresses(lc)
        second = await gmail_module._own_addresses(lc)

        assert first == second == ({"me@example.com", "me@work.example"}, None)
        assert lc.gmail_own_addresses[0] == frozenset({"me@example.com", "me@work.example"})
        send_as_list = gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list
        assert send_as_list.call_count == 1

    async def test_cache_expires_after_ttl(self, monkeypatch):
        # PR #928 QA: aliases can change mid-process, so the cache can't be forever.
        gmail_svc = self._gmail(send_as=["me@example.com"])
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)
        now = [1000.0]
        monkeypatch.setattr(gmail_module.time, "monotonic", lambda: now[0])

        await gmail_module._own_addresses(lc)
        now[0] += gmail_module._OWN_ADDRESSES_TTL_SECONDS - 1
        await gmail_module._own_addresses(lc)
        send_as_list = gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list
        assert send_as_list.call_count == 1

        now[0] += 2
        await gmail_module._own_addresses(lc)
        assert send_as_list.call_count == 2

    async def test_refresh_cache_clears_own_addresses(self):
        from mcp_gee_sweet.tools import cache as cache_tools

        cache_tool, cache_registry = _make_tool_registry()
        cache_tools.register(cache_tool)
        ctx = _make_ctx(gmail_own_addresses=(frozenset({"me@example.com"}), 0.0))

        await cache_registry["refresh_cache"](ctx=ctx)

        assert ctx.request_context.lifespan_context.gmail_own_addresses is None

    async def test_empty_send_as_list_logs_and_warns_accurately(self, caplog):
        # PR #928 QA: a successful but empty sendAs.list isn't "couldn't list".
        gmail_svc = self._gmail(send_as=[], profile="me@example.com")
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)

        with caplog.at_level("WARNING", logger=gmail_module.logger.name):
            own, warning = await gmail_module._own_addresses(lc)

        assert own == {"me@example.com"}
        assert warning == gmail_module._ALIASES_EMPTY
        assert any("no send-as addresses" in r.getMessage() for r in caplog.records)

    async def test_plain_reply_to_someone_else_omits_warning(self):
        # PR #928 QA: the recipient is their From either way, so a warning misleads.
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile_error=Exception("boom"))

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["id"] == "r1"
        assert "warning" not in result

    async def test_plain_reply_to_own_sent_message_keeps_warning(self):
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile_error=Exception("boom"))
        get_exec = gmail_svc.users.return_value.messages.return_value.get.return_value.execute
        get_exec.return_value = {**get_exec.return_value, "labelIds": ["SENT"]}

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["warning"] == gmail_module._OWN_ADDRESSES_UNRESOLVED

    async def test_cache_is_per_context(self):
        # Under SSE each connection has its own lifespan context (CLAUDE.md).
        a = SimpleNamespace(
            gmail_service=self._gmail(send_as=["a@example.com"]), gmail_own_addresses=None
        )
        b = SimpleNamespace(
            gmail_service=self._gmail(send_as=["b@example.com"]), gmail_own_addresses=None
        )

        assert (await gmail_module._own_addresses(a))[0] == {"a@example.com"}
        assert (await gmail_module._own_addresses(b))[0] == {"b@example.com"}

    async def test_both_lookups_failing_returns_warning_and_is_not_cached(self):
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile_error=Exception("boom"))
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)

        own, warning = await gmail_module._own_addresses(lc)

        assert own == set()
        assert warning == gmail_module._OWN_ADDRESSES_UNRESOLVED
        assert lc.gmail_own_addresses is None

    async def test_failure_is_logged_at_warning(self, caplog):
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile_error=Exception("boom"))
        lc = SimpleNamespace(gmail_service=gmail_svc, gmail_own_addresses=None)

        with caplog.at_level("WARNING", logger=gmail_module.logger.name):
            await gmail_module._own_addresses(lc)

        assert any("getProfile" in r.getMessage() for r in caplog.records)

    async def test_reply_all_surfaces_warning_when_lookup_fails(self):
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile_error=Exception("boom"))

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", reply_all=True, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        # Still sent, but the caller is told it may have included the mailbox.
        assert result["id"] == "r1"
        assert result["warning"] == gmail_module._OWN_ADDRESSES_UNRESOLVED

    async def test_alias_failure_surfaces_alias_warning(self):
        gmail_svc = self._gmail(send_as_error=Exception("boom"), profile="me@example.com")

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", reply_all=True, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result["warning"] == gmail_module._ALIASES_UNRESOLVED
        parsed = message_from_bytes(_raw_payload_from_send_call(gmail_svc))
        to = {a.lower() for _, a in getaddresses([parsed["To"] or ""]) if a}
        assert to == {"alice@example.com", "bob@example.com"}

    async def test_successful_lookup_adds_no_warning(self):
        gmail_svc = self._gmail(send_as=["me@example.com"])

        result = await _gmail_tools["reply_to_message"](
            message_id="m1", body="ok", reply_all=True, ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert "warning" not in result

    async def test_second_reply_reuses_cached_addresses(self):
        gmail_svc = self._gmail(send_as=["me@example.com"])
        ctx = _make_ctx(gmail_service=gmail_svc, gmail_own_addresses=None)

        await _gmail_tools["reply_to_message"](message_id="m1", body="ok", ctx=ctx)
        await _gmail_tools["reply_to_message"](message_id="m1", body="ok", ctx=ctx)

        send_as_list = gmail_svc.users.return_value.settings.return_value.sendAs.return_value.list
        assert send_as_list.call_count == 1


def _forward_original(
    *,
    subject: str = "Quarterly report",
    plain: str | None = "See attached.",
    html: str
    | None = "<html><head><title>T</title></head><body><p>See attached.</p></body></html>",
    attachment_names: tuple[str, ...] = ("report.pdf", "data.csv"),
    inline_cid: str | None = None,
    cc: str | None = None,
) -> MIMEMultipart:
    """An original message for forward_message: bodies, attachments, and optionally
    an inline image the HTML shows by cid:."""
    root = MIMEMultipart("mixed")
    bodies: list = []
    if plain is not None:
        bodies.append(MIMEText(plain, "plain", "utf-8"))
    if html is not None:
        html_part = MIMEText(html, "html", "utf-8")
        if inline_cid:
            related = MIMEMultipart("related")
            related.attach(html_part)
            related.attach(_inline_image(inline_cid))
            html_part = related
        bodies.append(html_part)
    if len(bodies) == 2:
        alt = MIMEMultipart("alternative")
        for b in bodies:
            alt.attach(b)
        root.attach(alt)
    else:
        for b in bodies:
            root.attach(b)
    for name in attachment_names:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(b"\x00\xffbytes of " + name.encode())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=name)
        root.attach(part)
    root["From"] = "=?utf-8?q?Ren=C3=A9?= <rene@example.com>"
    root["To"] = "me@example.com"
    if cc:
        root["Cc"] = cc
    root["Subject"] = subject
    root["Date"] = "Mon, 7 Dec 2026 10:00:00 +0000"
    root["Message-ID"] = "<orig@example.com>"
    return root


def _forward_service(original) -> MagicMock:
    raw = original if isinstance(original, bytes) else original.as_bytes()
    gmail_svc = MagicMock()
    messages = gmail_svc.users.return_value.messages.return_value
    messages.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
    }
    messages.send.return_value.execute.return_value = {
        "id": "fwd-1",
        "threadId": "t-new",
        "labelIds": ["SENT"],
    }
    return gmail_svc


async def _forward(original, **kwargs):
    gmail_svc = _forward_service(original)
    kwargs.setdefault("to", "sam@example.com")
    result = await _gmail_tools["forward_message"](
        message_id="m1", ctx=_make_ctx(gmail_service=gmail_svc), **kwargs
    )
    send_body = gmail_svc.users.return_value.messages.return_value.send.call_args.kwargs["body"]
    parsed = message_from_bytes(
        base64.urlsafe_b64decode(send_body["raw"].encode()), policy=email.policy.default
    )
    return result, send_body, parsed, gmail_svc


def _split_body_original(kind: str) -> MIMEMultipart:
    """A message whose client split its `kind` body around an inline image: text,
    image, text, all in one multipart/mixed (PR #1873 QA round 1)."""
    root = MIMEMultipart("mixed")
    if kind == "html":
        root.attach(MIMEText('<p>Before</p><img src="cid:img1@example.com">', "html", "utf-8"))
    else:
        root.attach(MIMEText("Before the image.", "plain", "utf-8"))
    root.attach(_inline_image())
    root.attach(MIMEText("<p>After</p>" if kind == "html" else "After the image.", kind, "utf-8"))
    root["From"] = "a@example.com"
    root["Subject"] = "Split"
    return root


def _apple_inline_pdf_original() -> MIMEMultipart:
    """Plain text plus a PDF sent inline with a filename and a Content-ID, as Apple
    Mail sends one (PR #1873 QA round 1)."""
    root = MIMEMultipart("mixed")
    root.attach(MIMEText("Here it is.", "plain", "utf-8"))
    pdf = MIMEBase("application", "pdf")
    pdf.set_payload(b"%PDF-inline")
    encoders.encode_base64(pdf)
    pdf["Content-ID"] = "<pdf1@example.com>"
    pdf.add_header("Content-Disposition", "inline", filename="x.pdf")
    root.attach(pdf)
    root["From"] = "a@example.com"
    root["Subject"] = "A PDF"
    return root


def _bodies(parsed) -> tuple[str | None, str | None]:
    plain = parsed.get_body(("plain",))
    html = parsed.get_body(("html",))
    return (
        plain.get_content() if plain is not None else None,
        html.get_content() if html is not None else None,
    )


def _attachments(parsed) -> dict[str, bytes]:
    return {p.get_filename(): p.get_content() for p in parsed.iter_attachments()}


class TestForwardMessage:
    """#1206."""

    async def test_forwards_bodies_header_block_and_both_attachments(self):
        result, _, parsed, gmail_svc = await _forward(
            _forward_original(cc="Carol <carol@example.com>"),
            cc="dana@example.com",
            bcc="eve@example.com",
        )

        assert result == {"id": "fwd-1", "thread_id": "t-new", "label_ids": ["SENT"], "sent": True}
        gmail_svc.users.return_value.messages.return_value.get.assert_called_once_with(
            userId="me", id="m1", format="raw"
        )
        assert parsed["Subject"] == "Fwd: Quarterly report"
        assert parsed["To"] == "sam@example.com"
        assert parsed["Cc"] == "dana@example.com"
        assert parsed["Bcc"] == "eve@example.com"
        plain, html = _bodies(parsed)
        assert plain.splitlines()[:7] == [
            "---------- Forwarded message ---------",
            "From: René <rene@example.com>",
            "Date: Mon, 07 Dec 2026 10:00:00 +0000",
            "Subject: Quarterly report",
            "To: me@example.com",
            "Cc: Carol <carol@example.com>",
            "",
        ]
        assert plain.rstrip().endswith("See attached.")
        assert "From: René &lt;rene@example.com&gt;" in html
        assert "<p>See attached.</p>" in html
        # The original's <title> isn't carried into the forward's body.
        assert "<title>" not in html
        assert _attachments(parsed) == {
            "report.pdf": b"\x00\xffbytes of report.pdf",
            "data.csv": b"\x00\xffbytes of data.csv",
        }

    async def test_is_a_new_thread_and_leaves_the_original_alone(self):
        _, send_body, parsed, gmail_svc = await _forward(_forward_original())

        assert "threadId" not in send_body
        assert parsed["In-Reply-To"] is None
        assert parsed["References"] is None
        messages = gmail_svc.users.return_value.messages.return_value
        messages.modify.assert_not_called()
        messages.trash.assert_not_called()

    async def test_without_attachments(self):
        _, _, parsed, _ = await _forward(_forward_original(), include_attachments=False)

        assert _attachments(parsed) == {}
        plain, html = _bodies(parsed)
        assert "See attached." in plain
        assert "<p>See attached.</p>" in html

    async def test_inline_image_stays_inline_without_attachments(self):
        original = _forward_original(
            html='<p>Chart: <img src="cid:img1@example.com"></p>',
            inline_cid="<img1@example.com>",
        )

        _, _, parsed, _ = await _forward(original, include_attachments=False)

        related = next(p for p in parsed.walk() if p.get_content_type() == "multipart/related")
        kinds = [p.get_content_type() for p in related.iter_parts()]
        assert kinds == ["text/html", "image/png"]
        assert related.get_payload()[1]["Content-ID"] == "<img1@example.com>"
        assert _attachments(parsed) == {}

    @pytest.mark.parametrize(
        ("subject", "expected"),
        [
            ("Fwd: Quarterly report", "Fwd: Quarterly report"),
            ("FWD: shouting", "FWD: shouting"),
            ("FW: from Outlook", "FW: from Outlook"),
            ("Re: a reply", "Fwd: Re: a reply"),
            ("Fwdx", "Fwd: Fwdx"),
            ("", "Fwd:"),
        ],
    )
    async def test_subject_prefix_is_not_doubled(self, subject, expected):
        _, _, parsed, _ = await _forward(_forward_original(subject=subject))

        assert parsed["Subject"] == expected

    async def test_note_goes_above_the_forward_and_is_escaped_in_html(self):
        _, _, parsed, _ = await _forward(_forward_original(), note="FYI <Sam>\nsecond line")

        plain, html = _bodies(parsed)
        assert plain.startswith("FYI <Sam>\nsecond line\n\n---------- Forwarded message")
        assert html.startswith('<div dir="ltr">FYI &lt;Sam&gt;<br>second line</div><br>')

    async def test_plain_only_original_forwards_plain_only(self):
        _, _, parsed, _ = await _forward(_forward_original(html=None))

        plain, html = _bodies(parsed)
        assert html is None
        assert plain.rstrip().endswith("See attached.")

    async def test_html_only_original_gets_a_plain_body_from_its_text(self):
        _, _, parsed, _ = await _forward(
            _forward_original(plain=None, html="<div>First</div><div>Second</div>")
        )

        plain, html = _bodies(parsed)
        assert plain.rstrip().endswith("First\nSecond")
        assert "<div>First</div><div>Second</div>" in html

    async def test_body_decodes_by_its_declared_charset(self):
        original = MIMEText("Caf\xe9", "plain", "iso-8859-1")
        original["From"] = "a@example.com"
        original["Subject"] = "Latin-1"

        _, _, parsed, _ = await _forward(original)

        plain, _ = _bodies(parsed)
        assert plain.rstrip().endswith("Café")

    async def test_single_part_attachment_is_carried_without_the_originals_headers(self):
        original = MIMEBase("application", "pdf")
        original.set_payload(b"%PDF-1.4")
        encoders.encode_base64(original)
        original.add_header("Content-Disposition", "attachment", filename="only.pdf")
        original["From"] = "a@example.com"
        original["Subject"] = "Just a file"

        _, _, parsed, _ = await _forward(original)

        [part] = list(parsed.iter_attachments())
        assert part.get_filename() == "only.pdf"
        assert part.get_content() == b"%PDF-1.4"
        assert part["From"] is None
        assert part["Subject"] is None

    async def test_fetch_failure_returns_error_and_sends_nothing(self):
        gmail_svc = MagicMock()
        messages = gmail_svc.users.return_value.messages.return_value
        messages.get.return_value.execute.side_effect = Exception("Requested entity was not found")

        result = await _gmail_tools["forward_message"](
            message_id="missing", to="sam@example.com", ctx=_make_ctx(gmail_service=gmail_svc)
        )

        assert result == {"error": "Requested entity was not found"}
        messages.send.assert_not_called()

    async def test_inline_part_nothing_shows_follows_include_attachments(self):
        # A Content-ID alone doesn't make a part body content: with no HTML body to
        # show it, the PDF is an attachment and stays out without attachments.
        _, _, without, _ = await _forward(_apple_inline_pdf_original(), include_attachments=False)
        _, _, with_, _ = await _forward(_apple_inline_pdf_original())

        assert [p.get_content_type() for p in without.walk()] == ["text/plain"]
        assert _attachments(with_) == {"x.pdf": b"%PDF-inline"}

    @pytest.mark.parametrize(
        "src",
        [
            "cid:img10@example.com",  # another Content-ID that starts with this one
            "https://example.com/cid:img1@example.com.png",
        ],
    )
    async def test_inline_image_the_html_does_not_show_follows_include_attachments(self, src):
        original = _forward_original(
            html=f'<p><img src="{src}"></p>', inline_cid="<img1@example.com>"
        )

        _, _, parsed, _ = await _forward(original, include_attachments=False)

        assert "image/png" not in [p.get_content_type() for p in parsed.walk()]

    async def test_inline_image_shown_by_its_url_encoded_cid_is_kept(self):
        original = _forward_original(
            html="<img src='CID:a%20b@example.com'>", inline_cid="<a b@example.com>"
        )

        _, _, parsed, _ = await _forward(original, include_attachments=False)

        [image] = [p for p in parsed.walk() if p.get_content_type() == "image/png"]
        assert image["Content-ID"] == "<a b@example.com>"

    @pytest.mark.parametrize("include_attachments", [True, False])
    async def test_a_plain_body_split_around_an_image_is_forwarded_whole(self, include_attachments):
        _, _, parsed, _ = await _forward(
            _split_body_original("plain"), include_attachments=include_attachments
        )

        plain, html = _bodies(parsed)
        assert html is None
        assert plain.rstrip().endswith("Before the image.\nAfter the image.")
        # Neither text chunk becomes an attachment; the image isn't shown by any
        # HTML, so it follows include_attachments.
        types = [p.get_content_type() for p in parsed.iter_attachments()]
        assert types == (["image/png"] if include_attachments else [])

    async def test_an_html_body_split_around_an_image_is_forwarded_whole(self):
        _, _, parsed, _ = await _forward(_split_body_original("html"), include_attachments=False)

        _, html = _bodies(parsed)
        assert '<p>Before</p><img src="cid:img1@example.com"><p>After</p>' in html
        related = next(p for p in parsed.walk() if p.get_content_type() == "multipart/related")
        assert [p.get_content_type() for p in related.iter_parts()] == ["text/html", "image/png"]
        assert list(parsed.iter_attachments()) == []

    async def test_an_html_body_split_into_whole_documents_is_forwarded_whole(self):
        # Apple Mail sends each chunk of a split body as a whole document, so the
        # chunks go through _html_body_content one at a time (PR #1873 QA round 2).
        root = MIMEMultipart("mixed")
        root.attach(
            MIMEText("<html><head></head><body><div>FIRST CHUNK</div></body></html>", "html")
        )
        root.attach(_inline_image("<img1@x>"))
        root.attach(
            MIMEText(
                "<html><head><style>b{}</style></head><body><div>SECOND CHUNK</div>"
                '<img src="cid:img1@x"></body></html>',
                "html",
            )
        )
        root["From"] = "a@example.com"
        root["Subject"] = "Split documents"

        _, _, parsed, _ = await _forward(root, include_attachments=False)

        plain, html = _bodies(parsed)
        assert (
            "<div>FIRST CHUNK</div><style>b{}</style><div>SECOND CHUNK</div>"
            '<img src="cid:img1@x"></div>'
        ) in html
        assert "</body>" not in html
        assert "FIRST CHUNK\nSECOND CHUNK" in plain
        related = next(p for p in parsed.walk() if p.get_content_type() == "multipart/related")
        assert [p.get_content_type() for p in related.iter_parts()] == ["text/html", "image/png"]

    @pytest.mark.parametrize(
        "html",
        [
            '<html><head><link href="cid:img1@example.com"></head><body>x</body></html>',
            '<body>x</body><img src="cid:img1@example.com">',
        ],
    )
    async def test_a_cid_only_in_what_the_forward_drops_is_not_shown(self, html):
        original = _forward_original(html=html, inline_cid="<img1@example.com>")

        _, _, parsed, _ = await _forward(original, include_attachments=False)

        assert "image/png" not in [p.get_content_type() for p in parsed.walk()]

    async def test_the_html_is_scanned_for_cids_once_whatever_the_part_count(self):
        root = MIMEMultipart("related")
        root.attach(MIMEText('<img src="cid:i0@x"><img src="cid:i2@x">', "html"))
        for i in range(5):
            root.attach(_inline_image(f"<i{i}@x>"))
        root["From"] = "a@example.com"
        root["Subject"] = "Many inline parts"

        with patch.object(gmail_module, "_shown_cids", wraps=gmail_module._shown_cids) as spy:
            _, _, parsed, _ = await _forward(root, include_attachments=False)

        assert spy.call_count == 1
        kept = [p["Content-ID"] for p in parsed.walk() if p.get_content_type() == "image/png"]
        assert kept == ["<i0@x>", "<i2@x>"]


class TestShownCids:
    def test_collects_each_value_as_written_and_decoded_lowercased(self):
        html = "<img src='CID:A%20B@x'><img src=cid:c@x>url(cid:d@x)"

        assert gmail_module._shown_cids(html) == {"a%20b@x", "a b@x", "c@x", "d@x"}

    @pytest.mark.parametrize("html", ["cid:" * 500_000, "cid:a" * 400_000, "cid:a " * 300_000])
    def test_hostile_html_takes_linear_time(self, html):
        start = time.perf_counter()
        gmail_module._shown_cids(html)
        assert time.perf_counter() - start < 1.0


class TestHtmlBodyContent:
    def test_takes_the_body_and_the_head_styles(self):
        html = (
            "<!doctype html><html><head><style>p{color:red}</style><title>T</title>"
            '</head><body class="x"><p>Hi</p></body></html>'
        )

        assert gmail_module._html_body_content(html) == "<style>p{color:red}</style><p>Hi</p>"

    def test_an_unclosed_body_runs_to_the_end(self):
        assert gmail_module._html_body_content("<body><p>Hi</p>") == "<p>Hi</p>"

    def test_a_fragment_is_kept_whole(self):
        assert gmail_module._html_body_content("<p>Hi</p>") == "<p>Hi</p>"

    def test_tag_names_match_whole_and_ignore_case(self):
        html = "<STYLE>a{}</STYLE><styles>x</styles><bodyx>no</bodyx><BODY dir=ltr>yes</Body >"

        assert gmail_module._html_body_content(html) == "<STYLE>a{}</STYLE>yes"

    def test_a_style_after_the_body_opens_is_body_content(self):
        html = "<body><style>a{}</style><p>Hi</p></body>"

        assert gmail_module._html_body_content(html) == "<style>a{}</style><p>Hi</p>"

    def test_a_character_that_lowers_longer_keeps_the_indices(self):
        # "İ".lower() is two characters, which would shift every index into html.
        html = "<p>\u0130</p><style>a{}</style><body>x</body>"

        assert gmail_module._html_body_content(html) == "<style>a{}</style>x"

    @pytest.mark.parametrize(
        "html",
        [
            "<style>" * 200_000 + "<body>x</body>",
            "<body " * 200_000,
            "<style></style" * 100_000 + "<body>x",
        ],
    )
    def test_hostile_html_takes_linear_time(self, html):
        # The regexes this replaced took 3.7 s at 10,000 repeats and 4x that per
        # doubling (PR #1873 QA round 1); a linear scan does 200,000 in milliseconds.
        start = time.perf_counter()
        gmail_module._html_body_content(html)
        assert time.perf_counter() - start < 1.0
