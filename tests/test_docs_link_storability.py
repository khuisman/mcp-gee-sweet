"""#1238: one rule for which link targets a Doc may hold, at every entry point.

- #1189: javascript:, vbscript: and data: targets aren't stored, with the scheme
  read the way a browser reads it.
- #1179: style_doc_range / insert_softbreak_paragraph refuse a target the converter
  would drop, instead of storing "http://./x".
- #1191: a drive letter ("C:/x") or a host:port ("localhost:3000/x") isn't a scheme.
- #1237: get_doc_as_markdown renders a stored script link as its plain text.
- #1290: a Markdown link markdown-it's validateLink refused reaches the link helper
  instead of landing as literal "[text](target)" source.
"""

from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools.docs.ast import Image, Paragraph, Run
from mcp_gee_sweet.tools.docs.ast_to_markdown import ast_to_markdown
from mcp_gee_sweet.tools.docs.doc_to_ast import document_to_ast
from mcp_gee_sweet.tools.docs.emitter import ast_to_requests, unstorable_links
from mcp_gee_sweet.tools.docs.html_parser import html_to_ast
from mcp_gee_sweet.tools.docs.links import (
    REASON_NO_SCHEME,
    REASON_UNSAFE_SCHEME,
    browser_scheme,
    is_script_link,
    link_refusal,
    storable_link_url,
)
from mcp_gee_sweet.tools.docs.md_to_html import _md_to_html
from mcp_gee_sweet.tools.docs.style import _link_url_error, _text_style_and_fields

SCRIPT_TARGETS = [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "JAVASCRIPT:alert(1)",
    "vbscript:msgbox(1)",
    "VBScript:msgbox(1)",
    "data:text/html;base64,PHNjcmlwdD4=",
    "data:image/png;base64,iVBORw0KGgo=",
    "Data:text/plain,x",
    # As the WHATWG URL parser reads them: C0 controls and spaces stripped from
    # the ends, ASCII tab and newline removed anywhere.
    " javascript:alert(1)",
    "javascript:alert(1) ",
    "\x01javascript:alert(1)",
    "\x00 \x1fjavascript:alert(1)",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "java\rscript:alert(1)",
    "\tjav\na\rscript:alert(1)",
    "v\tbscript:x",
    "da\nta:text/html,x",
    # Unicode whitespace that str.strip() removes, so the stored target, and
    # whatever trims our Markdown, reads the scheme (PR #1692 QA round 1).
    "\u00a0javascript:alert(1)",
    "\u3000javascript:alert(1)",
    "\u2028vbscript:x",
    "\u0085data:text/html,x",
    "\u00a0 \x01\u2003javascript:x",
    "javascript:alert(1)\u00a0",
]

# Working links every entry point still stores as written.
STORED_TARGETS = [
    "https://example.com/x",
    "HTTPS://Example.com/X",
    "http://example.com",
    "mailto:someone@example.com",
    "tel:+905350000000",
    "tel:911",
    "sms:5551234",
    "ftps://example.com/f",
    "file:///tmp/report.pdf",
    "vscode://file/tmp/x",
    "com.example.app:/callback",
    "#setup",
    # A scheme that only contains a script scheme's name isn't one.
    "javascripts:x",
    "xdata:x",
    "https://example.com/?u=javascript:alert(1)",
]

# Look like a scheme to RFC 3986's syntax but aren't one (#1191).
NOT_A_SCHEME = [
    "C:/docs/report.pdf",
    "c:/docs/report.pdf",
    "C:\\docs\\guide.md",
    "C:report.pdf",
    "localhost:3000/x",
    "localhost:3000",
    "LOCALHOST:8080/?q=1",
    "localhost:80#top",
    "example.com:8080",
    "example.com:8080/path",
    "app.internal:443?x",
    # A port is anything starting with a digit, or nothing (PR #1692 QA round 1).
    "localhost:",
    "example.com:",
    "example.com:123456",
    "localhost:3000abc",
]


class TestBrowserScheme:
    @pytest.mark.parametrize(
        "target, scheme",
        [
            ("https://x", "https"),
            ("JavaScript:x", "javascript"),
            ("  \x02java\tscript:x", "javascript"),
            ("./x.md", None),
            ("#a", None),
            ("", None),
            # Not a C0 control, but str.strip() removes it, as storing does.
            ("\u00a0javascript:x", "javascript"),
            ("\u200bjavascript:x", None),  # a zero-width space isn't whitespace
        ],
    )
    def test_scheme_as_a_browser_reads_it(self, target, scheme):
        assert browser_scheme(target) == scheme

    def test_is_script_link(self):
        for target in SCRIPT_TARGETS:
            assert is_script_link(target), target
        for target in STORED_TARGETS:
            assert not is_script_link(target), target
        assert not is_script_link(None)


class TestStorableLinkUrl:
    @pytest.mark.parametrize("target", SCRIPT_TARGETS)
    def test_script_targets_are_refused_as_unsafe(self, target):
        assert storable_link_url(target) is None
        assert link_refusal(target) == REASON_UNSAFE_SCHEME

    @pytest.mark.parametrize("target", STORED_TARGETS)
    def test_working_targets_are_stored(self, target):
        assert storable_link_url(target) == target
        assert link_refusal(target) is None

    @pytest.mark.parametrize("target", NOT_A_SCHEME)
    def test_drive_letters_and_host_ports_have_no_scheme(self, target):
        assert storable_link_url(target) is None
        assert link_refusal(target) == REASON_NO_SCHEME

    def test_www_host_with_a_port_is_still_linked_over_https(self):
        # The www rule runs first, so its port doesn't make it a host:port refusal.
        assert storable_link_url("www.example.com:8443/x") == "https://www.example.com:8443/x"

    def test_a_dotless_host_other_than_localhost_keeps_its_scheme_reading(self):
        # "myhost:8080" can't be told from "tel:911"-style schemes, so it's left as
        # the scheme it parses as (_names_a_scheme's docstring).
        assert storable_link_url("myhost:8080") == "myhost:8080"


def _link_urls(requests):
    return [
        r["updateTextStyle"]["textStyle"]["link"]["url"]
        for r in requests
        if "link" in r.get("updateTextStyle", {}).get("textStyle", {})
    ]


def _converted_links(html: str) -> list[str]:
    nodes = html_to_ast(html)
    requests, _ = ast_to_requests(
        nodes, start_index=1, image_uris={id(n): "https://x/i.png" for n in _images(nodes)}
    )
    return _link_urls(requests)


def _images(nodes):
    return [r for n in nodes for r in getattr(n, "runs", []) if isinstance(r, Image)]


def _text(nodes) -> str:
    return "".join(r.text for n in nodes for r in n.runs if isinstance(r, Run))


class TestConverter:
    @pytest.mark.parametrize("target", SCRIPT_TARGETS)
    def test_html_script_link_is_plain_text(self, target):
        href = target.replace("\x00", "&#0;")
        html = f'<p><a href="{href}">click</a> and <a href="https://ok.com">ok</a></p>'
        assert _converted_links(html) == ["https://ok.com"]

    @pytest.mark.parametrize(
        "md",
        [
            "[click](javascript:alert(1))",
            "[click](JavaScript:alert(1))",
            "[click](vbscript:msgbox(1))",
            "[click](data:text/html;base64,PHNjcmlwdD4=)",
            "[click](< javascript:alert(1)>)",
            "[click](javascript:alert(1) 'title')",
        ],
    )
    def test_markdown_script_link_is_plain_text_not_source(self, md):
        # #1290: the text is the link text, never the "[click](...)" source.
        nodes = html_to_ast(_md_to_html(md))
        assert _text(nodes) == "click"
        requests, _ = ast_to_requests(nodes, start_index=1, image_uris={})
        assert _link_urls(requests) == []

    def test_markdown_autolink_and_reference_with_script_scheme(self):
        nodes = html_to_ast(_md_to_html("<javascript:alert(1)>"))
        assert _text(nodes) == "javascript:alert(1)"
        nodes = html_to_ast(_md_to_html("[go][r]\n\n[r]: javascript:alert(1)\n"))
        assert _text(nodes) == "go"
        for md in ("<javascript:alert(1)>", "[go][r]\n\n[r]: javascript:alert(1)\n"):
            requests, _ = ast_to_requests(
                html_to_ast(_md_to_html(md)), start_index=1, image_uris={}
            )
            assert _link_urls(requests) == []

    def test_markdown_file_link_is_a_link_again(self):
        # #1290: file: was stored as written before PR #1228, and is a working
        # (local) target, so it's linked, not refused and not literal source.
        nodes = html_to_ast(_md_to_html("[file](file:///tmp/qa.txt)"))
        assert _text(nodes) == "file"
        requests, _ = ast_to_requests(nodes, start_index=1, image_uris={})
        assert _link_urls(requests) == ["file:///tmp/qa.txt"]

    def test_markdown_image_with_a_refused_scheme_is_an_image_not_source(self):
        # Its src goes to _resolve_image_source, which can't load it, so the
        # image is written as its alt text there; the Doc never gets "![a](...)".
        (para,) = html_to_ast(_md_to_html("![alt](javascript:alert(1))"))
        assert [type(r) for r in para.runs] == [Image]
        assert para.runs[0].src == "javascript:alert(1)"

    @pytest.mark.parametrize("target", ["javascript:alert(1)", "data:text/html,x"])
    def test_image_link_with_script_scheme_is_dropped(self, target):
        html = f'<p><a href="{target}"><img src="https://x/i.png" alt="a"></a></p>'
        assert _converted_links(html) == []

    def test_drive_letter_and_host_port_are_plain_text(self):
        html = (
            '<p><a href="C:\\docs\\guide.md">a</a><a href="localhost:3000/x">b</a>'
            '<a href="tel:911">c</a></p>'
        )
        assert _converted_links(html) == ["tel:911"]

    def test_unstorable_links_carry_their_reason(self):
        nodes = [
            Paragraph(
                runs=[
                    Run(text="a", link_url="./guide.md"),
                    Run(text="b", link_url=" javascript:alert(1)"),
                    Run(text="c", link_url="C:/x.pdf"),
                    Run(text="d", link_url="https://ok.com"),
                    Image(src="https://x/i.png", link_url="data:text/html,x"),
                ]
            )
        ]
        assert unstorable_links(nodes) == [
            ("./guide.md", REASON_NO_SCHEME),
            ("javascript:alert(1)", REASON_UNSAFE_SCHEME),
            ("C:/x.pdf", REASON_NO_SCHEME),
            ("data:text/html,x", REASON_UNSAFE_SCHEME),
        ]


def _make_tool_registry():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    return tool, captured


_docs_tool, _docs_tools = _make_tool_registry()
docs_module.register(_docs_tool)


def _ctx(docs_svc, drive_svc=None):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    lc.docs_service = docs_svc
    lc.drive_service = drive_svc or MagicMock()
    lc.folder_id = None
    lc.drive_folder_cache = MagicMock()
    lc.doc_cache = MagicMock()
    return ctx


class TestCreateDocReportsUnsafeLinks:
    async def test_dropped_links_name_the_reason(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc123",
            "name": "Doc",
            "parents": ["root"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc123",
            "body": {"content": [{"endIndex": 2}]},
        }
        result = await _docs_tools["create_doc"](
            title="Doc",
            content=(
                "[a](javascript:alert(1)) [b](./x.md) [c](localhost:3000) "
                "[d](https://ok.com) [e](file:///tmp/x)"
            ),
            content_format="markdown",
            ctx=_ctx(docs_svc, drive_svc),
        )
        assert result["dropped_links"] == [
            {"url": "javascript:alert(1)", "reason": "unsafe_scheme"},
            {"url": "./x.md", "reason": "no_scheme"},
            {"url": "localhost:3000", "reason": "no_scheme"},
        ]
        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        assert _link_urls(requests) == ["https://ok.com", "file:///tmp/x"]
        inserted = "".join(r["insertText"]["text"] for r in requests if "insertText" in r)
        assert "[" not in inserted


class TestEditingToolsRefuse:
    @pytest.mark.parametrize(
        "target",
        [*SCRIPT_TARGETS, *NOT_A_SCHEME, "./guide.md", "/guide.md", "guide.md", "  ", "C:"],
    )
    def test_link_url_error(self, target):
        assert _link_url_error(target) is not None

    @pytest.mark.parametrize(
        "target",
        [None, "", *(t for t in STORED_TARGETS if t[0] != "#"), "//host/x", "www.example.com"],
    )
    def test_link_url_accepted(self, target):
        assert _link_url_error(target) is None

    @pytest.mark.parametrize("target", ["#setup", " #intro", "#"])
    def test_heading_anchor_is_refused(self, target):
        # The converter's anchor pass resolves "#slug"; these tools have none, and
        # Docs stores it as a link to nowhere (PR #1692 QA round 1).
        assert "#heading anchor" in _link_url_error(target)

    def test_wording_names_the_kind_of_refusal(self):
        assert "javascript:, vbscript: or data:" in _link_url_error("javascript:x")
        assert "no URL scheme" in _link_url_error("./x.md")
        assert "string or null" in _link_url_error(5)

    def test_host_targets_are_stored_over_https(self):
        # The converter's own rule (#1180), not Docs' http:// prefix.
        style, fields = _text_style_and_fields({"link_url": "www.example.com/x"})
        assert style == {"link": {"url": "https://www.example.com/x"}}
        assert fields == ["link"]
        style, _ = _text_style_and_fields({"link_url": " https://example.com "})
        assert style == {"link": {"url": "https://example.com"}}

    def test_null_and_empty_still_clear(self):
        for value in (None, ""):
            assert _text_style_and_fields({"link_url": value}) == ({}, ["link"])

    @pytest.mark.parametrize(
        "target",
        ["javascript:alert(1)", "\u00a0javascript:alert(1)", "./guide.md", "C:/x.pdf", "#intro"],
    )
    async def test_style_doc_range_refuses_before_any_call(self, target):
        docs_svc = MagicMock()
        result = await _docs_tools["style_doc_range"](
            doc_id="doc1",
            ranges=[
                {"start_index": 1, "end_index": 3, "bold": True},
                {"start_index": 3, "end_index": 5, "link_url": target},
            ],
            ctx=_ctx(docs_svc),
        )
        assert result["error"].startswith("ranges[1]: link_url ")
        docs_svc.documents.return_value.batchUpdate.assert_not_called()
        docs_svc.documents.return_value.get.assert_not_called()

    async def test_style_doc_range_still_sets_a_working_link(self):
        docs_svc = MagicMock()
        result = await _docs_tools["style_doc_range"](
            doc_id="doc1",
            ranges=[{"start_index": 1, "end_index": 3, "link_url": "tel:911"}],
            ctx=_ctx(docs_svc),
        )
        assert "error" not in result
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        assert _link_urls(body["requests"]) == ["tel:911"]

    @pytest.mark.parametrize("target", [" javascript:alert(1)", "localhost:3000/x", "./x.md"])
    async def test_insert_softbreak_paragraph_refuses_before_any_call(self, target):
        docs_svc = MagicMock()
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=5,
            lines=[{"text": "a"}, {"text": "b", "link_url": target}],
            ctx=_ctx(docs_svc),
        )
        assert result["error"].startswith("lines[1]: link_url ")
        docs_svc.documents.return_value.batchUpdate.assert_not_called()


def _doc_para(text, url=None, inline_object_id=None):
    style = {"link": {"url": url}} if url else {}
    element = (
        {"inlineObjectElement": {"inlineObjectId": inline_object_id, "textStyle": style}}
        if inline_object_id
        else {"textRun": {"content": text, "textStyle": style}}
    )
    return {"paragraph": {"elements": [element, {"textRun": {"content": "\n"}}]}}


def _markdown(*paragraphs, inline_objects=None):
    document = {
        "documentId": "d1",
        "body": {"content": list(paragraphs)},
        "inlineObjects": inline_objects or {},
    }
    return ast_to_markdown(document_to_ast(document))


class TestMarkdownExport:
    @pytest.mark.parametrize("target", SCRIPT_TARGETS)
    def test_stored_script_link_renders_as_its_text(self, target):
        md = _markdown(_doc_para("click", target))
        assert md.strip() == "click"

    @pytest.mark.parametrize(
        "target", ["https://example.com/x", "tel:+15551234", "mailto:a@example.com"]
    )
    def test_working_link_renders_unchanged(self, target):
        assert _markdown(_doc_para("click", target)).strip() == f"[click]({target})"

    def test_heading_link_renders_unchanged(self):
        para = {
            "paragraph": {
                "elements": [
                    {"textRun": {"content": "jump", "textStyle": {"link": {"headingId": "h.1"}}}},
                    {"textRun": {"content": "\n"}},
                ]
            }
        }
        assert _markdown(para).strip() == (
            "[jump](https://docs.google.com/document/d/d1/edit?tab=t.0#heading=h.1)"
        )

    def test_linked_image_with_script_scheme_renders_bare(self):
        objects = {
            "img1": {
                "inlineObjectProperties": {
                    "embeddedObject": {
                        "imageProperties": {"contentUri": "https://x/i.png"},
                        "description": "pic",
                        "size": {},
                    }
                }
            }
        }
        md = _markdown(
            _doc_para("", "javascript:alert(1)", inline_object_id="img1"), inline_objects=objects
        )
        assert "javascript" not in md
        assert "![" in md and "](https://x/i.png)" in md
        assert not md.strip().startswith("[![")
