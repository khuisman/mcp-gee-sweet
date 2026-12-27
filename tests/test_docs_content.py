"""Tests for docs content tools and HTML/Markdown pipeline."""

import asyncio
import inspect
import io
import json
import threading
import time
from functools import partial
from os import sep
from pathlib import Path
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, call, patch

import anyio
import pytest
from googleapiclient.errors import HttpError
from PIL import Image as PILImage

from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools import response_limits
from mcp_gee_sweet.tools.docs import content as content_module
from mcp_gee_sweet.tools.docs import html_parser, regex_search
from mcp_gee_sweet.tools.docs import images as images_module
from mcp_gee_sweet.tools.docs.ast import (
    BulletItem,
    Cell,
    Heading,
    Image,
    Paragraph,
    Row,
    Run,
    Table,
    image_source_kind,
)
from mcp_gee_sweet.tools.docs.content import (
    _failed_insert_image_message,
    _failed_insert_image_request_index,
    _has_pending_anchor_links,
    _local_image_path,
    _md_to_html,
    _positional_insert_tail_start,
    _resolve_heading_anchors,
    _resolve_image_source,
    _to_doc_requests,
)
from mcp_gee_sweet.tools.docs.emitter import (
    _IMAGE_TEXT_STYLE_FIELDS,
    _LINKED_IMAGE_TEXT_STYLE_FIELDS,
    ImageFallbacks,
    ast_to_requests,
    extract_images,
    heading_image_ids,
    image_fallback_requests,
    image_fallback_text,
)
from mcp_gee_sweet.tools.docs.html_parser import html_to_ast
from mcp_gee_sweet.tools.drive import _USER_QUOTA_ERROR

from .fakes import as_service_account, permissions_enforced


def _make_png_bytes(width: int, height: int) -> bytes:
    """A real (but minimal-content) PNG at the given pixel dimensions, for #400's
    inline-image size-limit tests — Pillow needs to actually decode a header to read
    dimensions, so a fake byte string won't do."""
    buf = io.BytesIO()
    PILImage.new("RGB", (width, height), color="red").save(buf, format="PNG")
    return buf.getvalue()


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


_docs_tool, _docs_tools = _make_tool_registry()
docs_module.register(_docs_tool)


def _quota_http_error():
    resp = MagicMock()
    resp.status = 403
    return HttpError(
        resp=resp,
        content=b'{"error": {"errors": [{"reason": "storageQuotaExceeded"}]}}',
    )


def _other_403_error():
    resp = MagicMock()
    resp.status = 403
    return HttpError(resp=resp, content=b'{"error": {"reason": "forbidden"}}')


class TestCreateDoc:
    """Bug: create_doc used _html_to_text (plain text) instead of _html_to_doc_requests."""

    def _make_services(self, doc_id="doc123"):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": doc_id,
            "name": "Test",
            "parents": ["folder1"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id=None,
            drive_folder_cache=MagicMock(),
        )

    def _batchupdate_requests(self, docs_svc):
        return docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]

    async def test_h1_produces_heading_style(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="<h1>Title</h1>", ctx=ctx)
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in self._batchupdate_requests(docs_svc)
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types

    async def test_list_item_produces_bullet(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="<li>Item</li>", ctx=ctx)
        bullets = [r for r in self._batchupdate_requests(docs_svc) if "createParagraphBullets" in r]
        assert len(bullets) == 1

    async def test_no_content_skips_batchupdate(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content=None, ctx=ctx)
        assert not docs_svc.documents.return_value.batchUpdate.called

    async def test_empty_inline_html_skips_batchupdate(self):
        """An inline tag with no text draws nothing, so batchUpdate should not fire."""
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="<span> </span>", ctx=ctx)
        assert not docs_svc.documents.return_value.batchUpdate.called

    async def test_inline_only_html_writes_content(self):
        """#1795: text inside only an inline tag, with no block around it, is
        written, as a browser draws it: it was dropped, leaving an empty doc."""
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="<span>no blocks</span>", ctx=ctx)
        inserts = [
            r["insertText"]["text"]
            for r in self._batchupdate_requests(docs_svc)
            if "insertText" in r
        ]
        assert any("no blocks" in text for text in inserts)

    async def test_bare_text_with_no_wrapping_tag_still_writes_content(self):
        """#343: plain text with no wrapping tag must not silently produce an
        empty doc body — batchUpdate should fire just as it would for the
        equivalent "<p>hello world</p>"."""
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="hello world", ctx=ctx)
        assert docs_svc.documents.return_value.batchUpdate.called

    async def test_quota_exceeded_returns_error_dict(self):
        """create_doc must return {"error": ...} on storageQuotaExceeded, not raise."""
        drive_svc = as_service_account(MagicMock())
        drive_svc.files.return_value.create.return_value.execute.side_effect = _quota_http_error()
        docs_svc = MagicMock()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](title="Test", content="<p>hi</p>", ctx=ctx)
        assert "error" in result
        assert "storageQuotaExceeded" not in result["error"]
        assert "This service account has no My Drive storage" in result["error"]
        assert "server://auth-status" in result["error"]

    async def test_quota_exceeded_for_user_identity_says_storage_is_full(self):
        # A user whose own Drive is full must not be told to switch to OAuth (#1009).
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.side_effect = _quota_http_error()
        ctx = self._ctx(drive_svc, MagicMock())
        result = await _docs_tools["create_doc"](title="Test", content="<p>hi</p>", ctx=ctx)
        assert result == {"error": _USER_QUOTA_ERROR}

    async def test_non_quota_403_still_raises(self):
        """A 403 that is NOT storageQuotaExceeded must propagate — not be swallowed."""
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.side_effect = _other_403_error()
        docs_svc = MagicMock()
        ctx = self._ctx(drive_svc, docs_svc)
        with pytest.raises(HttpError):
            await _docs_tools["create_doc"](title="Test", content="<p>hi</p>", ctx=ctx)


# ---------------------------------------------------------------------------
# Markdown / code block / task list — html_parser
# ---------------------------------------------------------------------------


class TestInlineCode:
    async def test_inline_code_sets_font_family(self):
        nodes = html_to_ast("<p>Use <code>x = 1</code> here</p>")
        assert isinstance(nodes[0], Paragraph)
        code_run = next(r for r in nodes[0].runs if r.font_family)
        assert code_run.font_family == "Courier New"
        assert code_run.text == "x = 1"

    async def test_inline_code_plain_text_no_font_family(self):
        nodes = html_to_ast("<p>plain text</p>")
        for run in nodes[0].runs:
            assert run.font_family is None

    async def test_inline_code_preserves_surrounding_text(self):
        nodes = html_to_ast("<p>before <code>fn()</code> after</p>")
        texts = [r.text for r in nodes[0].runs]
        assert "before " in texts
        assert "fn()" in texts
        assert " after" in texts


class TestPreBlock:
    async def test_pre_code_creates_paragraph(self):
        nodes = html_to_ast("<pre><code>hello</code></pre>")
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)

    async def test_pre_code_sets_font_family_on_runs(self):
        nodes = html_to_ast("<pre><code>def foo(): pass</code></pre>")
        para = nodes[0]
        assert isinstance(para, Paragraph)
        assert all(r.font_family == "Courier New" for r in para.runs)

    async def test_pre_multiline_preserved_in_run_text(self):
        nodes = html_to_ast("<pre><code>line1\nline2</code></pre>")
        para = nodes[0]
        full = "".join(r.text for r in para.runs)
        assert "line1" in full
        assert "line2" in full
        assert "\n" in full

    async def test_pre_trailing_newline_stripped(self):
        # The markdown library appends a trailing \n inside <pre>; we strip it
        # so the emitter doesn't produce a spurious extra empty paragraph.
        nodes = html_to_ast("<pre><code>code\n</code></pre>")
        para = nodes[0]
        full = "".join(r.text for r in para.runs)
        assert not full.endswith("\n")

    async def test_pre_followed_by_paragraph(self):
        nodes = html_to_ast("<pre><code>code</code></pre><p>text</p>")
        assert len(nodes) == 2
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[1], Paragraph)

    async def test_pre_resumed_after_table_drops_whitespace_only_trailing_flush(self):
        # #443: a <pre> interrupted by a nested table, then resumed, whose
        # trailing flush is whitespace-only, is markup-formatting noise (the
        # same fresh-vs-resumed distinction _emit_block_node already draws
        # for <p>/<li>/headings, #401/#402) — not a spurious visible-space
        # paragraph.
        nodes = html_to_ast("<pre>code<table><tr><td>cell</td></tr></table>   </pre>")
        assert len(nodes) == 2
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "code"
        assert isinstance(nodes[1], Table)

    async def test_pre_resumed_after_table_keeps_real_trailing_text(self):
        nodes = html_to_ast("<pre>code<table><tr><td>cell</td></tr></table>more code</pre>")
        assert len(nodes) == 3
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[1], Table)
        assert isinstance(nodes[2], Paragraph)
        assert "".join(r.text for r in nodes[2].runs) == "more code"

    async def test_fresh_pre_whitespace_only_content_is_preserved(self):
        # Unlike the resumed case above, a *fresh* <pre> (never interrupted)
        # keeps its whitespace unconditionally — every character inside
        # <pre> is normally significant.
        nodes = html_to_ast("<pre>   </pre>")
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "   "

    async def test_pre_resumed_after_table_keeps_boundary_when_content_was_dropped(self):
        # QA round 1 (PR #515): a resumed <pre> whose trailing flush is
        # whitespace-only *and* had genuinely dropped unsupported content
        # (e.g. a bare <hr> inside <pre>) must still get a boundary node —
        # the same preserve_if_empty guarantee _emit_block_node gives every
        # other block type — rather than vanishing exactly like the pure-
        # noise case above and leaving no trace that content was dropped.
        nodes = html_to_ast("<pre>code<table><tr><td>cell</td></tr></table> <hr></pre>")
        assert len(nodes) == 3
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[1], Table)
        assert isinstance(nodes[2], Paragraph)
        assert "".join(r.text for r in nodes[2].runs) == " "

    async def test_pre_resumed_after_table_keeps_empty_boundary_when_content_was_dropped(self):
        # Same as above but with zero surviving whitespace at all (nothing
        # between the closing </table> and the dropped <hr>) — the boundary
        # node must still be emitted, with empty runs, matching
        # _emit_block_node's own runs=[] preserve_if_empty path (#401).
        nodes = html_to_ast("<pre>code<table><tr><td>cell</td></tr></table><hr></pre>")
        assert len(nodes) == 3
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[1], Table)
        assert isinstance(nodes[2], Paragraph)
        assert nodes[2].runs == []


class TestTaskList:
    async def test_checked_item_sets_checked_true(self):
        nodes = html_to_ast("<ul><li>[x] Done</li></ul>")
        bullet = next(n for n in nodes if isinstance(n, BulletItem))
        assert bullet.checked is True

    async def test_unchecked_item_sets_checked_false(self):
        nodes = html_to_ast("<ul><li>[ ] Todo</li></ul>")
        bullet = next(n for n in nodes if isinstance(n, BulletItem))
        assert bullet.checked is False

    async def test_checked_prefix_stripped_from_runs(self):
        nodes = html_to_ast("<ul><li>[x] Done</li></ul>")
        bullet = nodes[0]
        full_text = "".join(r.text for r in bullet.runs)
        assert "[x]" not in full_text
        assert "Done" in full_text

    async def test_unchecked_prefix_stripped_from_runs(self):
        nodes = html_to_ast("<ul><li>[ ] Todo</li></ul>")
        bullet = nodes[0]
        full_text = "".join(r.text for r in bullet.runs)
        assert "[ ]" not in full_text
        assert "Todo" in full_text

    async def test_uppercase_X_also_recognised(self):
        nodes = html_to_ast("<ul><li>[X] Done</li></ul>")
        bullet = nodes[0]
        assert bullet.checked is True

    async def test_normal_item_checked_is_none(self):
        nodes = html_to_ast("<ul><li>Regular item</li></ul>")
        bullet = nodes[0]
        assert bullet.checked is None

    async def test_checked_with_bold_text(self):
        nodes = html_to_ast("<ul><li>[x] <b>Important</b></li></ul>")
        bullet = nodes[0]
        assert bullet.checked is True
        # The bold run should survive
        bold_run = next((r for r in bullet.runs if r.bold), None)
        assert bold_run is not None
        assert bold_run.text == "Important"

    async def test_mixed_task_and_normal_items(self):
        nodes = html_to_ast("<ul><li>[x] Done</li><li>[ ] Todo</li><li>Plain</li></ul>")
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        assert bullets[0].checked is True
        assert bullets[1].checked is False
        assert bullets[2].checked is None


class TestNestedLists:
    """A nested <ul>/<ol> inside an <li> that also has its own text (#335, #336)."""

    def _bullets(self, html):
        return [n for n in html_to_ast(html) if isinstance(n, BulletItem)]

    def _texts_depths(self, html):
        return [("".join(r.text for r in b.runs), b.depth) for b in self._bullets(html)]

    async def test_parent_text_survives_alongside_nested_list(self):
        html = "<ul><li>Item text<ul><li>sub a</li><li>sub b</li></ul></li></ul>"
        assert self._texts_depths(html) == [
            ("Item text", 0),
            ("sub a", 1),
            ("sub b", 1),
        ]

    async def test_parent_bullet_precedes_its_children_in_document_order(self):
        # The AST is a flat, ordered list — a parent emitted after its children
        # would render in the wrong position regardless of its depth value.
        html = "<ul><li>Item text<ul><li>sub a</li></ul></li></ul>"
        bullets = self._bullets(html)
        assert [b.depth for b in bullets] == [0, 1]

    async def test_three_level_nesting_preserves_every_parent_text(self):
        html = (
            "<ul><li>Parent A has text"
            "<ul><li>Child A1 has text<ul><li>Grandchild A2a</li></ul></li></ul>"
            "</li></ul>"
        )
        assert self._texts_depths(html) == [
            ("Parent A has text", 0),
            ("Child A1 has text", 1),
            ("Grandchild A2a", 2),
        ]

    async def test_ordered_sibling_after_unordered_parent_text(self):
        html = "<ul><li>Parent B has text<ol><li>Child B1</li><li>Child B2</li></ol></li></ul>"
        bullets = self._bullets(html)
        assert [b.ordered for b in bullets] == [False, True, True]

    async def test_parent_with_no_own_text_is_an_empty_bullet(self):
        # An <li> that is just a wrapper around a nested list, with no text of
        # its own, is an empty bullet with its children one level under it, as a
        # browser shows its marker (#1075).
        html = "<ul><li><ul><li>Child A1</li><li>Child A2</li></ul></li></ul>"
        assert self._texts_depths(html) == [("", 0), ("Child A1", 1), ("Child A2", 1)]

    async def test_bold_run_in_parent_text_survives(self):
        html = "<ul><li>Item <b>text</b><ul><li>sub</li></ul></li></ul>"
        bullets = self._bullets(html)
        parent = bullets[0]
        bold_run = next((r for r in parent.runs if r.bold), None)
        assert bold_run is not None
        assert bold_run.text == "text"

    async def test_nested_list_via_markdown_preserves_parent_text(self):
        md = "- Item text:\n    - sub a\n    - sub b"
        html = _md_to_html(md)
        assert self._texts_depths(html) == [
            ("Item text:", 0),
            ("sub a", 1),
            ("sub b", 1),
        ]


class TestBlockquote:
    """Blockquote representation via a flat blockquote_depth field (#476), mirroring
    how BulletItem.depth encodes list nesting rather than a wrapper node."""

    async def test_simple_blockquote_paragraph_depth_1(self):
        nodes = html_to_ast("<blockquote><p>A quoted line</p></blockquote><p>after</p>")
        assert [n.blockquote_depth for n in nodes] == [1, 0]
        assert "".join(r.text for r in nodes[0].runs) == "A quoted line"

    async def test_non_blockquote_nodes_default_to_depth_0(self):
        nodes = html_to_ast("<p>plain</p>")
        assert nodes[0].blockquote_depth == 0

    async def test_nested_blockquote_increments_depth(self):
        md = "> outer\n> > nested\n\nafter\n"
        html = _md_to_html(md)
        nodes = html_to_ast(html)
        assert [n.blockquote_depth for n in nodes] == [1, 2, 0]

    async def test_blockquote_interrupting_open_li_isolates_depth(self):
        # Text inside the <li> but outside the <blockquote> must stay at depth 0;
        # only the blockquote's own content is tagged — mirroring how a nested
        # <ul> inside an <li> flushes the parent's own text separately (#335).
        html = "<ul><li>Some intro<blockquote><p>quoted</p></blockquote>trailing</li></ul>"
        nodes = html_to_ast(html)
        assert [n.blockquote_depth for n in nodes] == [0, 1, 0]
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "Paragraph", "Paragraph"]
        assert "".join(r.text for r in nodes[0].runs) == "Some intro"
        # Both the quote and the text after it are content of the one item (#1094).
        assert [n.list_depth for n in nodes[1:]] == [0, 0]
        assert "".join(r.text for r in nodes[2].runs) == "trailing"

    async def test_blockquote_wrapping_list_tags_bullet_items(self):
        html = "<blockquote><ul><li>a</li><li>b</li></ul></blockquote>"
        bullets = [n for n in html_to_ast(html) if isinstance(n, BulletItem)]
        assert [b.blockquote_depth for b in bullets] == [1, 1]

    async def test_blockquote_wrapping_heading(self):
        nodes = html_to_ast("<blockquote><h2>Quoted Heading</h2></blockquote>")
        heading = next(n for n in nodes if isinstance(n, Heading))
        assert heading.blockquote_depth == 1

    async def test_markdown_blockquote_via_gt_syntax(self):
        html = _md_to_html("> quoted text\n")
        nodes = html_to_ast(html)
        assert nodes[0].blockquote_depth == 1
        assert "".join(r.text for r in nodes[0].runs) == "quoted text"

    async def test_depth_resets_after_blockquote_closes(self):
        html = (
            "<blockquote><p>in</p></blockquote><p>out</p><blockquote><p>in again</p></blockquote>"
        )
        nodes = html_to_ast(html)
        assert [n.blockquote_depth for n in nodes] == [1, 0, 1]

    # QA round 1 (PR #546): three Paragraph-construction sites other than
    # _emit_block_node's own dispatch — bare <hr>, bare <img>, and <pre>'s own
    # close handler — built their Paragraph node directly without passing
    # blockquote_depth=self._blockquote_depth, so each silently defaulted to 0
    # when it was the sole content of a <blockquote>.

    async def test_bare_hr_inside_blockquote_gets_depth(self):
        nodes = html_to_ast("<blockquote><hr></blockquote>")
        assert nodes[0].blockquote_depth == 1

    async def test_bare_img_inside_blockquote_gets_depth(self):
        nodes = html_to_ast('<blockquote><img src="x.png"></blockquote>')
        assert nodes[0].blockquote_depth == 1

    async def test_pre_inside_blockquote_gets_depth(self):
        nodes = html_to_ast("<blockquote><pre>code here</pre></blockquote>")
        assert nodes[0].blockquote_depth == 1

    # QA round 1 (PR #546): a <blockquote> that opens with nothing outer to
    # interrupt pushes no frame onto _block_stack (see _interrupt_open_block).
    # If its own inner content is malformed (missing its own close tag),
    # _resume_interrupted_block("blockquote") used to bail out before ever
    # flushing that still-open inner block, since its flush-before-resume step
    # was only reachable when a frame existed. The still-open block then
    # absorbed the following sibling text and reported blockquote_depth=0.
    async def test_malformed_blockquote_at_top_level_still_splits_and_tags_depth(self):
        nodes = html_to_ast("<blockquote><p>text</blockquote>after")
        assert [(n.blockquote_depth, "".join(r.text for r in n.runs)) for n in nodes] == [
            (1, "text"),
            (0, "after"),
        ]


class TestLiInterruptedByOtherBlocks:
    """A block tag other than <ul>/<ol> — <pre>, <table>, <p>, <h1-h6> — opening
    inside an open <li> that has its own text (#335 review round). The
    interrupting construct must not drop the <li>'s text, must not lose text
    after it closes but before the real </li>, and must not leak inline
    formatting state (e.g. an unclosed <b>) into everything that follows.
    """

    async def test_pre_inside_li_preserves_parent_text(self):
        nodes = html_to_ast("<ul><li>Note:<pre>code</pre></li></ul>")
        assert isinstance(nodes[0], BulletItem)
        assert "".join(r.text for r in nodes[0].runs) == "Note:"
        assert isinstance(nodes[1], Paragraph)
        assert "".join(r.text for r in nodes[1].runs) == "code"

    async def test_table_inside_li_preserves_parent_text(self):
        nodes = html_to_ast("<ul><li>Before<table><tr><td>cell</td></tr></table></li></ul>")
        assert isinstance(nodes[0], BulletItem)
        assert "".join(r.text for r in nodes[0].runs) == "Before"
        assert isinstance(nodes[1], Table)

    async def test_paragraph_inside_li_preserves_parent_text(self):
        nodes = html_to_ast("<ul><li>Before<p>Middle</p></li></ul>")
        assert isinstance(nodes[0], BulletItem)
        assert "".join(r.text for r in nodes[0].runs) == "Before"
        assert isinstance(nodes[1], Paragraph)
        assert "".join(r.text for r in nodes[1].runs) == "Middle"

    async def test_heading_inside_li_preserves_parent_text(self):
        nodes = html_to_ast("<ul><li>Before<h2>Middle</h2></li></ul>")
        assert isinstance(nodes[0], BulletItem)
        assert "".join(r.text for r in nodes[0].runs) == "Before"
        assert isinstance(nodes[1], Heading)
        assert "".join(r.text for r in nodes[1].runs) == "Middle"

    async def test_trailing_text_after_nested_list_is_not_dropped(self):
        html = "<ul><li>Parent<ul><li>Child</li></ul>trailing text</li></ul>"
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        texts_depths = [("".join(r.text for r in b.runs), b.depth) for b in bullets]
        assert texts_depths == [("Parent", 0), ("Child", 1)]
        # The trailing text is more of Parent's content, not a new item (#1094).
        assert isinstance(nodes[2], Paragraph)
        assert "".join(r.text for r in nodes[2].runs) == "trailing text"
        assert nodes[2].list_depth == 0

    async def test_unclosed_bold_does_not_leak_past_nested_list(self):
        html = "<ul><li>Item <b>bold text<ul><li>sub</li></ul></li></ul><p>After the list</p>"
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        sub_run = next(r for r in bullets[1].runs if r.text == "sub")
        assert sub_run.bold is None
        paragraph = next(n for n in nodes if isinstance(n, Paragraph))
        after_run = next(r for r in paragraph.runs if r.text == "After the list")
        assert after_run.bold is None

    async def test_no_interruption_no_reopen_is_a_no_op(self):
        # Sanity check that ordinary (non-<li>) block boundaries are unaffected
        # by the new reopen bookkeeping.
        nodes = html_to_ast("<p>One</p><pre>two</pre><table><tr><td>three</td></tr></table>")
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[1], Paragraph)
        assert isinstance(nodes[2], Table)


class TestBlockInterruptionGeneralizedBeyondLi:
    """Round 2 of #335's review: any open block — not just <li> — must survive
    a nested construct interrupting it, and malformed HTML must degrade
    locally rather than corrupting unrelated, well-formed content later in
    the document.
    """

    async def test_heading_interrupted_by_table_preserves_heading_text(self):
        nodes = html_to_ast("<h2>Heading text<table><tr><td>cell</td></tr></table></h2>")
        assert isinstance(nodes[0], Heading)
        assert "".join(r.text for r in nodes[0].runs) == "Heading text"
        assert isinstance(nodes[1], Table)

    async def test_paragraph_interrupted_by_table_does_not_splice_into_cell(self):
        # Regression guard for the specific corruption QA found: the outer
        # block's text must not end up concatenated into the nested
        # construct's own content (e.g. a table cell).
        nodes = html_to_ast("<p>Before<table><tr><td>cell</td></tr></table></p>")
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "Before"
        table = nodes[1]
        assert isinstance(table, Table)
        cell_text = "".join(r.text for r in table.rows[0].cells[0].children if hasattr(r, "text"))
        assert cell_text == "cell"

    async def test_unclosed_p_inside_li_does_not_corrupt_later_content(self):
        # Malformed: <p> opened inside <li> is never explicitly closed. The
        # <li>'s own text must still survive, and — critically — a later,
        # well-formed paragraph elsewhere in the document must not be
        # corrupted by the stuck interruption frame this leaves behind.
        html = "<ul><li>text<p>unclosed</li></ul><p>Later unrelated paragraph</p>"
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        assert len(bullets) == 1
        assert "".join(r.text for r in bullets[0].runs) == "text"
        paragraphs = [n for n in nodes if isinstance(n, Paragraph)]
        texts = ["".join(r.text for r in p.runs) for p in paragraphs]
        assert "Later unrelated paragraph" in texts

    async def test_mismatched_ol_closed_by_ul_does_not_corrupt_later_content(self):
        # Malformed: an <ol> is closed with </ul>. Block-node-type correctness
        # (this test's own concern) is handled by the block-interruption stack
        # independently of _list_ordered — #382 (see TestMismatchedListTags
        # below) covers the separate _list_ordered depth-desync this same
        # malformed input used to also cause.
        html = "<ol><li>Parent<ul><li>Child</li></ol></li></ul><p>Later text</p>"
        nodes = html_to_ast(html)
        paragraphs = [n for n in nodes if isinstance(n, Paragraph)]
        texts = ["".join(r.text for r in p.runs) for p in paragraphs]
        assert "Later text" in texts
        # The stray "Later text" must be a plain Paragraph, not spuriously
        # wrapped as a BulletItem by a leaked/misapplied reopen.
        later_node = next(n for n in nodes if "Later text" in "".join(r.text for r in n.runs))
        assert isinstance(later_node, Paragraph)

    async def test_stale_interruption_frame_not_reused_by_later_unrelated_list(self):
        # #450: a block-interruption frame left behind by a mismatched
        # <ol>/<ul> close must not be resumed later by a coincidental tag
        # match from a completely separate, well-formed list. Regression
        # guard distinct from test_mismatched_ol_closed_by_ul_does_not_
        # corrupt_later_content above: that html has no *later* list at all,
        # so it never exercised the stale-frame-reuse path this fix targets.
        html = "<h1>Start<ol><li>Item</li></ul><ol><li>Later item</li></ol>Trailing bare text"
        nodes = html_to_ast(html)
        assert isinstance(nodes[0], Heading)
        assert "".join(r.text for r in nodes[0].runs) == "Start"
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        assert [b.runs[0].text for b in bullets] == ["Item", "Later item"]
        trailing = next(n for n in nodes if "Trailing bare text" in "".join(r.text for r in n.runs))
        assert isinstance(trailing, Paragraph)

    async def test_resuming_a_frame_flushes_an_implicit_paragraph_open_since_the_interrupt(self):
        # PR #478 review round: bare top-level text directly inside a still-
        # open <ol>/<ul> (not wrapped in its own <li>) opens an *implicit*
        # paragraph via handle_data's bare-text path (#343) without going
        # through _interrupt_open_block, so it has no frame of its own on
        # _block_stack. Resuming an outer interrupted block used to
        # unconditionally overwrite self._block_tag and clear self._run_buf,
        # silently destroying that implicit paragraph's text instead of
        # flushing it first — reachable via a mismatched inner list close
        # (the discard path from the test above) immediately followed by an
        # exact-matching outer list close.
        html = "<h1>Start<ol><li>B<ul><li>C</li></ol>D</ol>E"
        nodes = html_to_ast(html)
        texts_by_type = [(type(n).__name__, "".join(r.text for r in n.runs)) for n in nodes]
        assert texts_by_type == [
            ("Heading", "Start"),
            ("BulletItem", "B"),
            ("BulletItem", "C"),
            ("Paragraph", "D"),
            ("Heading", "E"),
        ]

    async def test_frameless_top_level_wrapper_still_flushes_implicit_paragraph(self):
        # #476 QA round 1: the #478 fix above only reached its flush-before-
        # resume step from inside the "a frame exists on _block_stack" branch.
        # A wrapper construct that opens with *nothing* outer to interrupt (so
        # _interrupt_open_block pushes no frame at all) whose own bare
        # top-level text (implicit paragraph, #343) is still open when the
        # wrapper's own close tag arrives fell through the earlier
        # `if not self._block_stack: return` guard without ever flushing —
        # confirmed as a pre-existing gap, not something new to blockquote
        # (the same shape reproduces for <ol>/<table>/<pre> at top level too).
        nodes = html_to_ast("<ul>text</ul>after")
        texts = ["".join(r.text for r in n.runs) for n in nodes]
        assert texts == ["text", "after"]


class TestMismatchedListTags:
    """#382: a mismatched <ol>/<ul> close tag must not permanently desync
    _list_ordered — every subsequent BulletItem.depth is computed from
    len(_list_ordered) - 1, so a stuck extra entry bleeds a bogus depth
    into completely unrelated, later, well-formed lists."""

    async def test_mismatched_close_does_not_leak_depth_into_later_list(self):
        html = (
            "<ol><li>Parent<ul><li>Child</li></ol></li></ul>"
            "<p>Later text</p>"
            "<ol><li>Fresh ordered item</li></ol>"
        )
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        fresh = next(b for b in bullets if b.runs[0].text == "Fresh ordered item")
        assert fresh.depth == 0
        assert fresh.ordered is True

    async def test_mismatched_close_does_not_leak_depth_into_later_ul(self):
        # Same defect, opposite direction: a <ul> closed by a stray </ol>.
        html = "<ul><li>Parent<ol><li>Child</li></ul></li></ol><ul><li>Fresh unordered</li></ul>"
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        fresh = next(b for b in bullets if b.runs[0].text == "Fresh unordered")
        assert fresh.depth == 0
        assert fresh.ordered is False

    async def test_well_formed_nesting_unaffected(self):
        # Regression guard: the fix must not change behavior for correctly
        # matched tags — only mismatched ones should be affected.
        html = "<ul><li>a<ol><li>b</li></ol></li></ul><ul><li>Fresh sibling</li></ul>"
        nodes = html_to_ast(html)
        bullets = [n for n in nodes if isinstance(n, BulletItem)]
        fresh = next(b for b in bullets if b.runs[0].text == "Fresh sibling")
        assert fresh.depth == 0
        assert fresh.ordered is False


class TestBareTopLevelText:
    """#343: text with no wrapping block tag at all must not be silently
    dropped, and neither must text inside only inline tags with no block
    around it (#1795): a browser draws both."""

    async def test_bare_text_gets_implicit_paragraph(self):
        nodes = html_to_ast("hello world")
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "hello world"

    async def test_span_wrapped_text_gets_implicit_paragraph(self):
        nodes = html_to_ast("<span>no blocks</span>")
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "no blocks"

    async def test_empty_or_hidden_inline_tag_draws_nothing(self):
        # The paragraph opens at the text, not at the tag: an inline tag with
        # no visible text has nothing a browser draws.
        assert html_to_ast("<span></span>") == []
        assert html_to_ast("<b>  \n </b>") == []
        assert html_to_ast("<span hidden>x</span>") == []

    async def test_leading_inline_tag_keeps_its_text_and_style(self):
        # #1795's cases: each lost the text inside the leading inline tag.
        def texts(html):
            return [[(r.text, r.bold) for r in n.runs] for n in html_to_ast(html)]

        assert texts("<b>Note:</b> the rest") == [[("Note:", True), (" the rest", None)]]
        assert texts("<b>bold</b>") == [[("bold", True)]]
        assert texts("<b>bold</b> <div>after</div>") == [
            [("bold", True), (" ", None)],
            [("after", None)],
        ]
        assert texts("<span>x</span><p>y</p>") == [[("x", None)], [("y", None)]]
        assert texts("<span><b>x</b></span>") == [[("x", True)]]

    async def test_leading_link_keeps_its_url(self):
        nodes = html_to_ast('<a href="https://x.test">link</a> after')
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [
            ("link", "https://x.test"),
            (" after", None),
        ]

    async def test_text_in_a_leading_inline_tag_reads_as_html(self):
        # PR #1802 QA round 1: text inside a top-level inline tag is HTML, not plain
        # lines, so it opens the anonymous paragraph a container's text opens: a
        # source line break is a space and the formatting whitespace at its edges
        # goes, as a browser draws it. Only text with no tag around it keeps its
        # lines (the implicit paragraph). A list after it still ends it.
        def texts(html):
            return ["".join(r.text for r in n.runs) for n in html_to_ast(html)]

        assert texts("<i>a\nb</i>") == ["a b"]
        assert texts("a\nb") == ["a\nb"]
        assert texts("<b>\n  Note:\n</b>\nthe rest") == ["Note: the rest"]
        assert texts('<a href="https://e.test">\n  Click here\n</a>') == ["Click here"]
        assert texts("<span>Hello\n  world</span>") == ["Hello world"]
        assert texts("<b>a</b><ul><li>i</li></ul>tail") == ["a", "i", "tail"]

    async def test_a_resumed_top_level_segment_takes_its_kind_from_its_own_text(self):
        # PR #1802 QA round 2: the resumed segment kept the kind the paragraph's
        # first segment opened with, so tagless lines after a block collapsed once
        # an inline tag or an image had opened the document's first paragraph.
        def texts(html):
            return ["".join(getattr(r, "text", "") for r in n.runs) for n in html_to_ast(html)]

        tagless = "<p>p</p>\nbare after\nline"
        for opener in ("", "x", "<i>i</i>", '<span><img src="https://e.test/i.png"></span>\n'):
            assert texts(opener + tagless)[-1] == "bare after\nline", opener
        # Tagged text there is HTML, whatever opened the paragraph before it.
        for opener in ("x", "<i>i</i>"):
            assert texts(opener + "<p>p</p><b>\n  a\nb\n</b>")[-1] == "a b", opener
        # A dropped box alone there adds nothing either way, as where no paragraph
        # was open before the block (PR #1802 QA round 3).
        for opener in ("", "x", "<b>x</b>", "<i>i</i>"):
            for box in (
                "<svg></svg>",
                "<canvas></canvas>",
                "<select><option>A</option></select>",
            ):
                assert texts(opener + "<p>p</p>" + box + "<p>q</p>")[-2:] == ["p", "q"], (
                    opener,
                    box,
                )
        assert texts("<svg></svg><p>q</p>") == ["q"]
        assert texts("<b>x</b><svg></svg><p>q</p>") == ["x", "q"]
        # An inline tag still open across the block keeps its style in the resumed text.
        nodes = html_to_ast("<b>a<p>p</p>b\nc</b>")
        assert [(r.text, r.bold) for r in nodes[-1].runs] == [("b c", True)]

    async def test_nbsp_in_a_top_level_inline_tag_is_text(self):
        # PR #1802 QA round 1: an "&nbsp;" is authored content, as a container's
        # own text tests it, where `str.strip()` read it as nothing.
        assert [_node_text(n) for n in html_to_ast("<span>&nbsp;</span>")] == ["\xa0"]
        assert [_node_text(n) for n in html_to_ast("&nbsp;<span>a</span>")] == ["\xa0a"]
        assert html_to_ast("<span> \n </span>") == []

    async def test_a_top_level_br_draws_its_line(self):
        # PR #1802 QA round 1: "<span><br><br>x" is two empty lines, then x, in a
        # browser; the paragraph opened only at text, so the <br>s were dropped.
        assert [_node_text(n) for n in html_to_ast("<span><br><br>x</span>")] == ["\v\vx"]
        nodes = html_to_ast("<p>a</p><br><p>b</p>")
        assert [_node_text(n) for n in nodes] == ["a", "", "b"]

    async def test_text_after_a_top_level_image_joins_its_line(self):
        # PR #1802 QA round 1: "<b><img> caption</b>" is one line in a browser.
        for html, field, value in (
            ('<b><img src="https://e.test/i.png"> caption</b>', "bold", True),
            ('<a href="https://e.test"><img src="https://e.test/i.png"></a> caption', None, None),
        ):
            nodes = html_to_ast(html)
            assert len(nodes) == 1
            image, text = nodes[0].runs
            assert isinstance(image, Image)
            assert text.text == " caption"
            if field:
                assert getattr(image, field) is value and getattr(text, field) is value
        linked = html_to_ast('<a href="https://e.test"><img src="https://e.test/i.png"></a> x')
        assert linked[0].runs[0].link_url == "https://e.test"
        assert linked[0].runs[1].link_url is None

    async def test_bare_text_with_inline_formatting_preserves_it(self):
        nodes = html_to_ast("hello <b>world</b> foo")
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        runs = nodes[0].runs
        assert [(r.text, r.bold) for r in runs] == [
            ("hello ", None),
            ("world", True),
            (" foo", None),
        ]

    async def test_whitespace_only_top_level_text_produces_nothing(self):
        assert html_to_ast("  \n\n  ") == []

    async def test_bare_text_before_and_after_explicit_block_both_survive(self):
        nodes = html_to_ast("plain<p>tagged</p>trailing")
        texts = ["".join(r.text for r in n.runs) for n in nodes]
        assert texts == ["plain", "tagged", "trailing"]

    async def test_implicit_paragraph_open_resets_unsupported_content_flag(self):
        # #417: every other block-open path (pre, _BLOCK_TAGS, resume) resets
        # self._block_had_unsupported_content — the implicit top-level
        # paragraph opened for bare text (#343) didn't, leaving it stale from
        # whatever block closed just before. A dropped <img> (no src) inside
        # the preceding <p> sets the flag True; it must not still read True
        # once the following bare text opens its own implicit paragraph.
        from mcp_gee_sweet.tools.docs.html_parser import _AstParser

        parser = _AstParser()
        parser.feed("<p>Real text<img></p>Bare text")
        assert parser._block_had_unsupported_content is False

    async def test_implicit_paragraph_open_resets_resumed_flag(self):
        # #417 round 2: the same implicit-paragraph open path fixed above
        # also left self._block_resumed stale — a <table> interrupting an
        # open <p> and then closing sets self._block_resumed = True via
        # _resume_interrupted_block; the following </p> close doesn't touch
        # the flag at all, so it's still True by the time bare top-level
        # text opens its own implicit paragraph right after. Confirmed
        # live against the pre-round-2 code that this reproduces (True);
        # the shared _open_block() reset now clears it to False here too.
        from mcp_gee_sweet.tools.docs.html_parser import _AstParser

        parser = _AstParser()
        parser.feed("<p>Before<table><tr><td>cell</td></tr></table>After</p>Bare text")
        assert parser._block_resumed is False

    async def test_bare_text_after_unclosed_void_tag_still_wrapped(self):
        # Regression guard (found in PR #385's own review round): a void
        # element written without a self-closing slash (e.g. "<meta ...>",
        # not "<meta ... />") never gets a matching close tag from
        # HTMLParser. An implementation that excludes only "br" from
        # _tag_depth would leave the counter stuck above 0 here, silently
        # re-dropping the trailing bare text — the exact #343 failure mode.
        # <img> itself no longer exercises this specific path since #333 gave
        # it its own dedicated bare-top-level handling (see the sibling test
        # below) — <meta> stands in as a still-fully-unsupported void tag.
        nodes = html_to_ast('<meta charset="utf-8">hello world')
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        assert "".join(r.text for r in nodes[0].runs) == "hello world"

    async def test_bare_img_before_trailing_text_preserves_boundary(self):
        # #333: a bare top-level <img> (no wrapping <p> — only reachable via
        # raw HTML, since markdown's own "![]()" always renders wrapped in a
        # <p>) is kept, and so is the text after it: an <img> is void, so it
        # never holds _tag_depth up (#343). Since PR #1802 QA round 1 the image
        # opens the paragraph top-level text opens, and the text joins its line,
        # as a browser draws an inline image; it was a node of its own, which
        # split the two onto separate lines.
        nodes = html_to_ast('<img src="x.png">hello world')
        assert len(nodes) == 1
        assert isinstance(nodes[0], Paragraph)
        assert isinstance(nodes[0].runs[0], Image)
        assert nodes[0].runs[0].src == "x.png"
        assert "".join(r.text for r in nodes[0].runs[1:]) == "hello world"

    async def test_bare_hr_before_trailing_text_preserves_boundary_and_tag_depth(self):
        # Same #343 tag_depth regression guard as above, but for bare <hr>: since
        # #401, a bare top-level <hr> now also emits its own empty Paragraph node
        # (preserving the thematic break's block boundary) rather than being a
        # pure no-op — so the trailing text becomes a *second* node, not folded
        # into the same one.
        nodes = html_to_ast("<hr>hello world")
        assert len(nodes) == 2
        assert isinstance(nodes[0], Paragraph)
        assert nodes[0].runs == []
        assert isinstance(nodes[1], Paragraph)
        assert "".join(r.text for r in nodes[1].runs) == "hello world"


# ---------------------------------------------------------------------------
# Markdown pipeline — _md_to_html and _to_doc_requests
# ---------------------------------------------------------------------------


def _node_text(node) -> str:
    return "".join(r.text for r in node.runs if isinstance(r, Run))


def _para_texts(html: str) -> list[str]:
    return [_node_text(n) for n in html_to_ast(html)]


class TestContainerText:
    """#1391: text directly inside a tag a browser draws as a block, with no <p> of its
    own, was silently dropped, so create_doc reported success on a Doc missing it."""

    def test_issue_example_keeps_every_block(self):
        html = (
            "<div>first in a div</div><section>second in a section</section>"
            "<dl><dt>term</dt><dd>definition</dd></dl><p>only this paragraph</p>"
        )
        nodes = html_to_ast(html)
        assert all(isinstance(n, Paragraph) for n in nodes)
        assert _para_texts(html) == [
            "first in a div",
            "second in a section",
            "term",
            "definition",
            "only this paragraph",
        ]

    @pytest.mark.parametrize("tag", sorted(html_parser._CONTAINER_TAGS))
    def test_every_container_keeps_its_text(self, tag):
        start = "dialog open" if tag == "dialog" else tag
        assert _para_texts(f"<{start}>kept</{tag}>") == ["kept"]

    @pytest.mark.parametrize("tag", ["listing", "xmp"])
    def test_obsolete_preformatted_tags_keep_their_lines(self, tag):
        nodes = html_to_ast(f"<{tag}>a\n  b</{tag}>after")
        assert nodes[0].runs[0].text == "a\n  b"
        assert nodes[0].runs[0].font_family == "Courier New"
        assert nodes[1].runs[0].text == "after"

    def test_plaintext_is_preformatted_to_the_end(self):
        nodes = html_to_ast("<plaintext>a\n  b")
        assert nodes[0].runs[0].text.startswith("a\n  b")
        assert nodes[0].runs[0].font_family == "Courier New"

    @pytest.mark.parametrize(
        "html",
        [
            "<blockquote><b>x</blockquote><p>after</p>",
            "<div><ul><b>x</ul><p>after</p></div>",
        ],
    )
    def test_quote_or_list_end_resets_a_containers_inline_state(self, html):
        # PR #1400 QA round 1: these end tags close the paragraph through
        # _resume_interrupted_block, not the container end tag.
        nodes = html_to_ast(html)
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [("x", True), ("after", None)]

    @pytest.mark.parametrize(
        "html",
        [
            "<blockquote>\n  text\n</blockquote>",
            "<div><ul>text\n</ul></div>",
            "<div><b>text\n</b></div>",
        ],
    )
    def test_trailing_source_line_break_is_trimmed_however_the_paragraph_ends(self, html):
        assert _para_texts(html) == ["text"]

    def test_pretty_printed_link_has_no_trailing_line_break(self):
        nodes = html_to_ast("<div>\n  <a href='https://x.test'>\n    link\n  </a>\n</div>")
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [("link", "https://x.test")]

    def test_image_and_its_caption_share_a_paragraph(self):
        nodes = html_to_ast("<div><img src='a.png'> caption</div>")
        assert len(nodes) == 1
        assert isinstance(nodes[0].runs[0], Image)
        assert nodes[0].runs[1].text == " caption"

    def test_a_quote_holding_only_a_div(self):
        nodes = html_to_ast("<blockquote><div>quoted</div></blockquote>")
        assert len(nodes) == 1
        assert nodes[0].runs[0].text == "quoted"
        assert nodes[0].blockquote_depth == 1

    def test_bold_wrapping_a_container_keeps_the_style(self):
        # #1404: an inline tag opened with no block around it records no style,
        # so <b><div>x</div></b> wrote plain text.
        nodes = html_to_ast("<b><div>x</div></b>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("x", True)]

    def test_a_link_wrapping_a_container_keeps_the_link(self):
        # #1404's <a> twin: the href was pushed as a bare link (see the bare
        # top-level <img>, #977) but a run never read it back.
        nodes = html_to_ast('<a href="https://x.test"><div>card</div></a>')
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [("card", "https://x.test")]

    def test_a_link_wrapping_a_paragraph_keeps_the_link(self):
        nodes = html_to_ast('<a href="https://x.test"><p>para</p></a>')
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [("para", "https://x.test")]

    def test_a_link_wrapping_two_containers_links_both_paragraphs(self):
        nodes = html_to_ast('<a href="https://x.test"><div>l1</div><div>l2</div></a>')
        assert [r.link_url for n in nodes for r in n.runs] == [
            "https://x.test",
            "https://x.test",
        ]

    def test_italic_wrapping_a_list_keeps_the_style_on_items(self):
        nodes = html_to_ast("<i><ul><li>y</li></ul></i>")
        assert [(r.text, r.italic) for r in nodes[0].runs] == [("y", True)]

    def test_a_style_ended_after_the_container_does_not_leak(self):
        # The bare-side close takes its element, and the style it recorded, off the
        # stack (#1404), and a closed link stops at its container.
        nodes = html_to_ast("<b><div>b</div></b><div>plain</div>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("b", True),
            ("plain", None),
        ]

    def test_a_nested_tag_of_the_same_style_keeps_one_run(self):
        # #1714: the end-tag pre-flush split the text at the inner </b> although
        # the outer <b> still held bold, so "x" and "y" came out as two runs.
        nodes = html_to_ast("<div><b><b>x</b>y</b></div>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("xy", True)]
        nodes = html_to_ast("<div><sup><sup>x</sup>y</sup></div>")
        assert [(r.text, r.baseline_offset) for r in nodes[0].runs] == [("xy", "SUPERSCRIPT")]

    def test_a_close_that_changes_the_style_still_splits_the_run(self):
        nodes = html_to_ast("<div><b><i>x</i>y</b></div>")
        assert [(r.text, r.bold, r.italic) for r in nodes[0].runs] == [
            ("x", True, True),
            ("y", True, None),
        ]
        # The innermost baseline wins, so closing it changes the run's baseline.
        nodes = html_to_ast("<div><sub><sup>x</sup>y</sub></div>")
        assert [(r.text, r.baseline_offset) for r in nodes[0].runs] == [
            ("x", "SUPERSCRIPT"),
            ("y", "SUBSCRIPT"),
        ]

    def test_a_closed_link_does_not_reach_a_later_container(self):
        nodes = html_to_ast('<a href="https://x.test"><div>l</div></a><div>y</div>')
        assert [r.link_url for n in nodes for r in n.runs] == ["https://x.test", None]

    def test_bold_wrapping_two_containers_styles_both(self):
        # #1404 review: with the style on the live depth counters, the block boundary
        # at the first </div> reset it, so only l1 came out bold (the <a href> twin
        # above kept both, since a bare link isn't per-segment state).
        nodes = html_to_ast("<b><div>l1</div><div>l2</div></b>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("l1", True),
            ("l2", True),
        ]

    def test_bold_wrapping_a_containers_inner_paragraph_styles_all_segments(self):
        # The same reset, one container: the <p> inside the div is a second boundary,
        # and the resumed trailing segment after it a third.
        nodes = html_to_ast("<b><div>a<p>b</p>c</div></b>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("a", True),
            ("b", True),
            ("c", True),
        ]

    def test_italic_around_a_list_with_a_nested_list_styles_all_items(self):
        # The nested <ul> interrupts the outer <li> mid-segment, another boundary
        # that used to end the style: with the counters, l1 was italic and l2 plain.
        nodes = html_to_ast("<i><ul><li>l1<ul><li>l2</li></ul></li></ul></i>")
        assert [(r.text, r.italic) for n in nodes for r in n.runs] == [
            ("l1", True),
            ("l2", True),
        ]

    def test_intro_text_before_a_bold_wrapped_container_keeps_them_apart(self):
        # #1404's own symptom from the review: the bare text opens the implicit
        # paragraph first, and the container boundary under the tag used to reset
        # the style, so x came out plain. The intro keeps its own plain style: it
        # flushes before the tag records its formatting.
        nodes = html_to_ast("Intro <b><div>x</div></b>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("Intro ", None),
            ("x", True),
        ]

    def test_bold_opened_in_a_table_row_leaves_the_cells_plain(self):
        # The table-cell quirk from the #1404 review: a browser's active formatting
        # stops at the table's structure, so <table><tr><b><td>x</td>... renders
        # both cells plain — verified against develop, which leaves them plain too —
        # and the element-recorded style must not cross a cell boundary either.
        nodes = html_to_ast("<table><tr><b><td>x</td><td>y</td></b></tr></table>")
        assert [[(r.text, r.bold) for r in cell.children] for cell in nodes[0].rows[0].cells] == [
            [("x", None)],
            [("y", None)],
        ]

    def test_link_wrapping_a_container_inside_a_container_keeps_the_link(self):
        # The #1404 review round 2: one level down, the parser opens its anonymous
        # paragraph (_ANONYMOUS_BLOCK) for the <a> before the tag records anything,
        # and bare_side didn't count that paragraph as "no block around it", so the
        # href went on the per-segment _link_url and the inner container's start tag
        # reset it — the #1404 card lost its link whenever it was wrapped.
        nodes = html_to_ast('<div><a href="https://x.test"><div>title</div></a></div>')
        assert [(r.text, r.link_url) for n in nodes for r in n.runs] == [
            ("title", "https://x.test")
        ]
        # The same markup in a full page's <body>, the wrapper the review called
        # out: also the parser's own paragraph, also bare.
        nodes = html_to_ast('<body><a href="https://x.test"><div>title</div></a></body>')
        assert [(r.text, r.link_url) for n in nodes for r in n.runs] == [
            ("title", "https://x.test")
        ]

    def test_bold_wrapping_a_paragraph_inside_a_container_styles_it(self):
        # The <b> twin of the case above: <p> is a real block, but the <b> is
        # inside the container's anonymous paragraph, not inside the <p>.
        nodes = html_to_ast("<div><b><p>x</p></b></div>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [("x", True)]

    def test_bold_wrapping_containers_inside_a_blockquote_styles_both(self):
        # Both segments: the quote's own anonymous paragraph hosts the <b>, and the
        # two container boundaries under it used to end the style at the first.
        nodes = html_to_ast("<blockquote><b><div>a</div><div>b</div></b></blockquote>")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("a", True),
            ("b", True),
        ]

    def test_google_docs_clipboard_wrapper_does_not_bold_its_paragraphs(self):
        # #1404 review: Google Docs wraps its whole clipboard in a <b> whose own
        # style resets the weight, so recording bold on its element made every
        # pasted paragraph bold.
        nodes = html_to_ast(
            '<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-abc">'
            "<p><span>Hello</span></p><p>World</p></b>"
        )
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [
            ("Hello", None),
            ("World", None),
        ]

    def test_hidden_close_inside_bare_bold_keeps_the_interrupt_trim(self):
        # #1404 review: the end-tag pre-flush ran for every end tag while a bare
        # <b> was open, so the hidden <span>'s close moved "Title\n" out of the run
        # buffer before the <ul> interrupt could trim its "\n", leaving an extra
        # empty paragraph. The <b> must change no paragraph.
        def paragraphs(html):
            return [(type(n).__name__, "".join(r.text for r in n.runs)) for n in html_to_ast(html)]

        body = "<div>Title\n<span hidden></span>\n<ul><li>x</li></ul></div>"
        assert paragraphs(f"<b>{body}</b>") == paragraphs(body)

    def test_inline_only_content_in_a_quote(self):
        nodes = html_to_ast("<blockquote><b>quoted</b></blockquote>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("quoted", True)]
        assert nodes[0].blockquote_depth == 1

    def test_inline_tags_directly_in_a_container_keep_their_formatting(self):
        nodes = html_to_ast('<div><b>bold</b> and <a href="https://x.test">link</a></div>')
        assert len(nodes) == 1
        assert [(r.text, r.bold, r.link_url) for r in nodes[0].runs] == [
            ("bold", True, None),
            (" and ", None, None),
            ("link", None, "https://x.test"),
        ]

    def test_a_linked_image_in_a_container_keeps_its_link(self):
        nodes = html_to_ast('<div><a href="https://x.test"><img src="a.png"></a></div>')
        assert isinstance(nodes[0].runs[0], Image)
        assert nodes[0].runs[0].link_url == "https://x.test"

    def test_nested_containers_split_their_text(self):
        assert _para_texts("<div>a<div>b</div>c</div>") == ["a", "b", "c"]

    def test_text_around_blocks_in_a_container(self):
        html = "<div>a<p>b</p>c<ul><li>d</li></ul>e<hr>f</div>after"
        nodes = html_to_ast(html)
        assert [type(n) for n in nodes] == [
            Paragraph,
            Paragraph,
            Paragraph,
            BulletItem,
            Paragraph,
            Paragraph,
            Paragraph,
            Paragraph,
        ]
        assert ["".join(r.text for r in n.runs) for n in nodes] == [
            "a",
            "b",
            "c",
            "d",
            "e",
            "",
            "f",
            "after",
        ]
        assert nodes[5].rule

    def test_table_in_a_container_is_followed_by_its_text(self):
        nodes = html_to_ast("<div><table><tr><td><div>c</div></td></tr></table>t</div>")
        assert isinstance(nodes[0], Table)
        assert nodes[1].runs[0].text == "t"

    def test_source_line_breaks_read_as_html_not_lines(self):
        assert _para_texts("<div>\n  line one\n  line two\n</div>") == ["line one line two"]

    def test_pretty_printed_document_adds_no_empty_paragraphs(self):
        html = (
            "<!doctype html>\n<html>\n<head>\n  <title>T</title>\n</head>\n<body>\n"
            "  <div>\n    <p>a</p>\n    b\n  </div>\n</body>\n</html>\n"
        )
        assert _para_texts(html) == ["a", "b"]

    def test_body_text_of_a_document_with_no_end_tags(self):
        assert _para_texts("<html><head><title>T</title><body>hi") == ["hi"]

    def test_br_alone_is_an_empty_line(self):
        nodes = html_to_ast("<div>a</div><div><br></div><div>b</div>")
        assert [n.runs for n in nodes[1:2]] == [[]]
        assert len(nodes) == 3

    def test_nbsp_alone_is_kept_as_a_spacer(self):
        assert _para_texts("<div>&nbsp;</div>") == ["\xa0"]

    def test_empty_containers_add_nothing(self):
        assert html_to_ast("<div> </div><div></div><div>\n</div><div><span></span></div>") == []

    def test_a_container_left_open_is_flushed_without_its_final_line_break(self):
        assert _para_texts("<div>unclosed\n") == ["unclosed"]

    def test_inline_tag_left_open_in_a_container_doesnt_hide_later_text(self):
        # Its end tag never comes, so its count in _tag_depth must go with the container.
        assert _para_texts("<div><b>a</div>after") == ["a", "after"]

    def test_inline_formatting_left_open_ends_with_the_container(self):
        nodes = html_to_ast("<div><b>a</div>after")
        assert nodes[1].runs[0].bold is None

    def test_stray_container_end_tag_is_ignored(self):
        assert _para_texts("</div>stray") == ["stray"]

    def test_container_inside_an_open_block_breaks_the_blocks_text(self):
        # #1403: the container drew no line of its own there, running the block's
        # text together with its ("xyz"); it breaks the block's text beside its
        # own and stays a part of the block — not a paragraph boundary. A
        # heading keeps that behavior; a <p> now ends outright at the container
        # (#1551, in the next test).
        assert _para_texts("<h2>x<div>y</div>z</h2>") == ["x\vy\vz"]
        nodes = html_to_ast("<div><p>x<div>y</div>z</p>after</div>")
        # A browser's parser closes the <p> at the inner <div>'s start tag, and
        # the stray </p> that follows "z" is an empty <p> there: a block
        # boundary between "z" and "after", so they sit on separate lines, as
        # they do on develop and in a browser (#1551 review, item 7).
        assert ["".join(r.text for r in n.runs) for n in nodes] == ["x", "y", "z", "after"]

    def test_div_wrapping_a_list_items_text_is_still_the_bullet(self):
        nodes = html_to_ast("<ul><li><div>x</div></li></ul>")
        assert len(nodes) == 1
        assert isinstance(nodes[0], BulletItem)
        assert nodes[0].runs[0].text == "x"

    def test_container_in_a_table_cell_stays_cell_text(self):
        table = html_to_ast("<table><tr><td><div>c</div></td></tr></table>")[0]
        assert table.rows[0].cells[0].children[0].text == "c"

    def test_span_with_no_block_around_it_keeps_its_text(self):
        # The containers are an allowlist, but a <span> with no block around it keeps
        # its text too (#1795): the parser's anonymous paragraph, as a <div>'s text
        # gets, where the <span> is still no boundary of its own.
        assert _para_texts("<span>a\nb</span>") == ["a b"]
        assert _para_texts("<div>a\nb</div>") == ["a b"]
        assert _para_texts("<span>a</span><span>b</span>") == ["ab"]
        assert _para_texts("<div>a</div><div>b</div>") == ["a", "b"]

    @pytest.mark.parametrize("tag", sorted(html_parser._HIDDEN_TAGS))
    def test_hidden_text_stays_hidden_in_a_container(self, tag):
        assert _para_texts(f"<div><{tag}>hidden</{tag}>shown</div>") == ["shown"]

    def test_hidden_text_alone_opens_no_paragraph(self):
        assert html_to_ast("<div><style>p { color: red }</style></div>") == []

    def test_hidden_text_stays_out_of_an_open_block(self):
        assert _para_texts("<p>a<style>b</style>c</p>") == ["ac"]

    def test_head_with_no_end_tag_hides_nothing(self):
        assert _para_texts("<head><meta charset='utf-8'><p>a</p>") == ["a"]

    # PR #1400 QA round 1: an end tag closes the element it names and everything
    # opened inside it, through the open-element stack.

    @pytest.mark.parametrize(
        ("html", "texts"),
        [
            ("<div><datalist id='x'></div><p>visible</p><p>more</p>", ["visible", "more"]),
            ("<p><datalist></p><p>visible</p>", ["visible"]),
            ("<p>a<datalist>b</p><p>visible</p>", ["a", "visible"]),
        ],
    )
    def test_unclosed_hidden_element_ends_with_its_parent(self, html, texts):
        assert _para_texts(html) == texts

    def test_unclosed_hidden_element_ends_with_its_cell(self):
        nodes = html_to_ast(
            "<table><tr><td><datalist id=x></td><td>cell</td></tr></table><p>after</p>"
        )
        cells = nodes[0].rows[0].cells
        assert cells[0].children == []
        assert cells[1].children[0].text == "cell"
        assert nodes[1].runs[0].text == "after"

    @pytest.mark.parametrize(
        "html",
        [
            "<h1><script>x</script></h1>",
            "<p><style>x</style></p>",
            "<template><ul><li>x</li></ul></template>",
            "<noscript><table><tr><td>x</td></tr></table></noscript>",
            "<noscript><img src='https://x.test/pixel.gif'></noscript>",
            "<p><img src='https://x.test/pixel.gif' style='display:none'></p>",
            "<div><img hidden src='a.png'></div>",
            "<dialog>closed</dialog>",
            "<div hidden>x</div>",
            "<div style='color: red; display : none !important'>x</div>",
        ],
    )
    def test_hidden_content_adds_nothing(self, html):
        assert html_to_ast(html) == []

    def test_hidden_inline_text_is_left_out_of_its_block(self):
        assert _para_texts("<p>shown<span style='display:none'> preheader</span></p>") == ["shown"]

    def test_open_dialog_and_display_block_are_shown(self):
        assert _para_texts(
            "<dialog open>a</dialog><div style='display:none;display:block'>b</div>"
        ) == [
            "a",
            "b",
        ]

    @pytest.mark.parametrize(
        ("html", "texts"),
        [
            ("<div>a<p>b</div>c", ["a", "b", "c"]),
            ("<div><p>one</div><div>two</div>", ["one", "two"]),
            ("<div>a</section>b</div>", ["ab"]),
        ],
    )
    def test_container_end_closes_what_is_open_inside_it(self, html, texts):
        assert _para_texts(html) == texts

    def test_container_end_closes_an_open_list(self):
        nodes = html_to_ast("<section><ul><li>a</section>b<ul><li>c</li></ul>")
        assert [(type(n), _node_text(n)) for n in nodes] == [
            (BulletItem, "a"),
            (Paragraph, "b"),
            (BulletItem, "c"),
        ]
        assert nodes[2].depth == 0

    def test_block_end_closes_inline_tags_left_open_in_it(self):
        nodes = html_to_ast("<p><b>x</p>after")
        assert [(r.text, r.bold) for n in nodes for r in n.runs] == [("x", True), ("after", None)]

    def test_quote_end_restores_bare_text(self):
        assert _para_texts("<blockquote><b>x</blockquote>after") == ["x", "after"]

    def test_container_start_ends_bare_text_before_it(self):
        assert _para_texts("bare\n<div>boxed</div>") == ["bare", "boxed"]

    # PR #1400 QA round 2.

    def test_unclosed_video_in_markdown_hides_nothing(self):
        html = _md_to_html('# Demo\n\n<video src="demo.mp4" controls>\n\n## Install\n\nRun it.')
        assert _para_texts(html) == ["Demo", "Install", "Run it."]

    @pytest.mark.parametrize("tag", ["video", "audio", "canvas", "object"])
    def test_media_fallback_content_is_shown(self, tag):
        assert _para_texts(f"<p>x<{tag}>fallback</{tag}> y</p>") == ["xfallback y"]

    def test_object_fallback_image_is_embedded(self):
        nodes = html_to_ast('<p><object data="d.svg"><img src="https://x.test/d.png"></object></p>')
        assert isinstance(nodes[0].runs[0], Image)

    def test_linked_image_in_a_container_keeps_its_link(self):
        nodes = html_to_ast(
            '<a href="https://x.test"><div><img src="https://y.test/a.png"></div></a>'
        )
        assert nodes[0].runs[0].link_url == "https://x.test"

    @pytest.mark.parametrize(
        ("html", "cells"),
        [
            ("<table><tr><td>a<td>b</tr></table>", [["a", "b"]]),
            ("<table><tr><td>a</td><tr><td>b</td></table>", [["a"], ["b"]]),
            ("<table><tr><td>a<td>b<tr><td>c<td>d</table>", [["a", "b"], ["c", "d"]]),
            ("<table><thead><tr><th>h<tbody><tr><td>x</table>", [["h"], ["x"]]),
        ],
    )
    def test_omitted_cell_and_row_end_tags(self, html, cells):
        table = html_to_ast(html)[0]
        assert [
            ["".join(c.text for c in cell.children) for cell in row.cells] for row in table.rows
        ] == cells

    def test_cell_start_in_a_nested_table_leaves_the_outer_cell_open(self):
        table = html_to_ast("<table><tr><td><table><tr><td>in<td>in2</table>out<td>o2</table>")[0]
        outer = table.rows[0].cells
        assert isinstance(outer[0].children[0], Table)
        assert [len(r.cells) for r in outer[0].children[0].rows] == [2]
        assert outer[0].children[1].text == "out"
        assert outer[1].children[0].text == "o2"

    @pytest.mark.parametrize(
        ("style", "hidden"),
        [
            ("display:none !important; display:block", True),
            ("display:none; display:bogus", True),
            ("display:none; display:block", False),
            ("display:block !important; display:none", False),
            ("display: inline flex", False),
            ("DISPLAY: NONE", True),
        ],
    )
    def test_display_resolves_as_css_does(self, style, hidden):
        assert (_para_texts(f"<div style='{style}'>x</div>") == []) is hidden

    def test_text_align_important_wins(self):
        assert (
            html_parser._text_align({"style": "text-align:right !important; text-align:left"})
            == "END"
        )

    def test_end_tag_in_a_cell_never_closes_past_the_table(self):
        nodes = html_to_ast("<div>a<table><tr><td>c</div>d</td></tr></table>e</div>")
        assert _node_text(nodes[0]) == "a"
        assert [r.text for r in nodes[1].rows[0].cells[0].children] == ["cd"]
        assert _node_text(nodes[2]) == "e"

    def test_stack_lookups_are_linear(self):
        start = time.perf_counter()
        html_to_ast("<table><tr><td>" + "<p>x" * 20000 + "</div>" * 20000)
        assert time.perf_counter() - start < 5

    async def test_create_doc_writes_container_text(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {"id": "d1"}
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        ctx = MagicMock()
        lc = ctx.request_context.lifespan_context
        lc.drive_service = drive_svc
        lc.docs_service = docs_svc
        lc.folder_id = None
        await _docs_tools["create_doc"](title="Doc", content="<div>kept</div>", ctx=ctx)
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        assert "kept" in json.dumps(body)


class TestContainerInOpenBlockBreaksItsText:
    """#1403: a block container inside an open <p> or <li> ran its text into the
    block's own text — `<li>a<div>b</div>c</li>` read "abc" — where a browser draws
    each on its own line. The container breaks the block's text around its own,
    wherever the block has text beside it, and PR #1400's transparency holds where it
    doesn't: a container holding the block's only text keeps the block whole."""

    def test_issue_example_breaks_the_text_around_the_container(self):
        nodes = html_to_ast("<li>a<div>b</div>c</li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_issue_example_in_a_paragraph(self):
        # #1551: a browser's parser closes a <p> at any block-level start tag, a
        # container included, so the paragraph ends there — its named style with
        # it — and the container's text and what follows read as their own
        # paragraphs instead of breaks inside the <p>.
        nodes = html_to_ast("<p>x<div>y</div>z</p>")
        assert [type(n) for n in nodes] == [Paragraph, Paragraph, Paragraph]
        assert [_node_text(n) for n in nodes] == ["x", "y", "z"]
        nodes = html_to_ast('<p data-style="title">x<div>y</div>z</p>')
        assert [type(n).__name__ for n in nodes] == ["NamedBlock", "Paragraph", "Paragraph"]
        assert nodes[0].style_type == "TITLE"
        assert [_node_text(n) for n in nodes] == ["x", "y", "z"]

    def test_only_text_container_stays_transparent(self):
        assert _node_text(html_to_ast("<li><div>x</div></li>")[0]) == "x"
        assert _node_text(html_to_ast("<h1><div>x</div></h1>")[0]) == "x"

    def test_text_on_one_side_only_breaks_once(self):
        assert _node_text(html_to_ast("<li>a<div>b</div></li>")[0]) == "a\vb"
        assert _node_text(html_to_ast("<li><div>x</div>y</li>")[0]) == "x\vy"

    def test_empty_container_draws_no_line_of_its_own(self):
        assert _node_text(html_to_ast("<li>a<div></div>c</li>")[0]) == "a\vc"
        assert _node_text(html_to_ast("<li><div></div>c</li>")[0]) == "c"
        assert _node_text(html_to_ast("<li>a<div></div></li>")[0]) == "a"

    def test_adjacent_containers_do_not_double_the_break(self):
        assert _node_text(html_to_ast("<li>a<div>b</div><div>c</div>d</li>")[0]) == ("a\vb\vc\vd")
        assert _node_text(html_to_ast("<li>a<div>b<div>c</div>d</div>e</li>")[0]) == (
            "a\vb\vc\vd\ve"
        )

    def test_a_br_at_the_boundary_is_the_boundary(self):
        # A <br> right before or after the container's own boundary draws no line of
        # its own, the same rule a <br> at a block's edge already follows.
        assert _node_text(html_to_ast("<li>a<br><div>b</div></li>")[0]) == "a\vb"
        assert _node_text(html_to_ast("<li>a<div>b<br></div>c</li>")[0]) == "a\vb\vc"

    def test_container_in_a_heading_breaks_like_a_br(self):
        nodes = html_to_ast("<h2>a<div>b</div>c</h2>")
        assert [type(n) for n in nodes] == [Heading]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_a_nested_block_inside_the_container_already_broke_the_line(self):
        # #1551: a <p> inside a container that is itself inside an open block
        # stays local to the container's stretch — the container never became a
        # node of its own, so the block can't become one either. Its boundaries
        # read as the breaks a browser's box draws, and the item keeps all its
        # lines instead of splitting: `<li>a<div>b</div>c</li>` and
        # `<li>a<div><p>b</p></div>c</li>` produce the same structure now.
        nodes = html_to_ast("<li>a<div><p>b</p></div>c</li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc"
        nodes = html_to_ast("<li>a<div><h3>b</h3></div>c</li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_text_after_a_nested_block_inside_the_container_breaks_again(self):
        nodes = html_to_ast("<li>a<div>b<p>c</p>d</div>e</li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc\vd\ve"

    def test_empty_container_after_a_nested_block_adds_no_break(self):
        # The whitespace between </p> and </div> is the container's own content
        # in a fresh segment; whitespace alone doesn't draw a line (#1470
        # review), and the <p> stays local to the container's stretch (#1551).
        nodes = html_to_ast("<li>a<div><p>b</p> </div>c</li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_whitespace_only_container_draws_no_line(self):
        # A container holding only whitespace renders empty, so no break goes in
        # beside it, pretty-printed or not; the item keeps reading just "c" and
        # the leading source whitespace it always kept on develop (#1470 review).
        assert _node_text(html_to_ast("<li><div> </div>c</li>")[0]) == " c"
        text = _node_text(html_to_ast("<li>\n  <div>\n  </div>\n  text\n</li>")[0])
        assert "\v" not in text

    def test_task_list_marker_before_a_container_keeps_the_checkbox_item(self):
        # "- [ ] <div>details</div>": the marker is the item's only text before the
        # container, so no break goes in beside it — _make_bullet_item strips the
        # marker and the checkbox item reads "details", as on develop (#1470 review).
        nodes = html_to_ast("<li>[ ] <div>details</div></li>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert nodes[0].checked is False
        assert _node_text(nodes[0]) == "details"
        nodes = html_to_ast("<li>[x] <div>details</div></li>")
        assert nodes[0].checked is True
        assert _node_text(nodes[0]) == "details"

    def test_unclosed_container_breaks_like_a_closed_one(self):
        # The </li> closes the <div> implicitly, with the block still open.
        assert _node_text(html_to_ast("<li>a<div>b</li>")[0]) == "a\vb"

    def test_container_in_a_cell_stays_cell_text(self):
        table = html_to_ast("<table><tr><td>a<div>b</div>c</td></tr></table>")[0]
        assert "".join(r.text for r in table.rows[0].cells[0].children) == "abc"

    def test_inline_formatting_inside_the_container_keeps_its_style(self):
        nodes = html_to_ast("<li>a<div><b>b</b></div>c</li>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [
            ("a\v", None),
            ("b", True),
            ("\v", None),
            ("c", None),
        ]

    def test_a_marker_with_no_space_breaks_like_text(self):
        # #1551: the guard and _make_bullet_item share one marker definition now:
        # "[x]" with no following space is the item's own text — the checkbox
        # isn't set, and the break beside the container belongs.
        nodes = html_to_ast("<li>[x]<div>t</div></li>")
        assert nodes[0].checked is None
        assert _node_text(nodes[0]) == "[x]\vt"

    def test_a_marker_behind_leading_whitespace_breaks_like_text(self):
        # Same shared definition: leading whitespace means the stripper keeps
        # the marker as text, so the container's break goes in beside it.
        nodes = html_to_ast("<li>  [ ] <div>t</div></li>")
        assert nodes[0].checked is None
        assert _node_text(nodes[0]) == "  [ ]\vt"

    def test_a_marker_in_a_resumed_segment_breaks_like_text(self):
        # A resumed segment is a Paragraph, not a fresh item: nothing strips
        # the marker there, so the break belongs beside it (#1551).
        nodes = html_to_ast("<li>a<ul><li>n</li></ul>[ ] <div>t</div></li>")
        assert _node_text(nodes[-1]) == "[ ]\vt"

    def test_a_br_right_after_the_marker_draws_no_line(self):
        # develop bug from the issue: `<li>[ ] <br>x</li>` read as a checkbox
        # item whose text began with an empty line. The marker goes, and the
        # <br> after it goes with it: the item reads "x" (#1551).
        nodes = html_to_ast("<li>[ ] <br>x</li>")
        assert nodes[0].checked is False
        assert _node_text(nodes[0]) == "x"
        nodes = html_to_ast("<li>[x] <br></li>")
        assert nodes[0].checked is True
        assert _node_text(nodes[0]) == ""

    def test_whitespace_beside_a_break_collapses(self):
        # #1551: a browser collapses the spaces beside a line break, so "a <br> b"
        # reads a / b — the trailing space before the break and the leading one
        # after it are gone, the same for a <br> and a container's boundary.
        assert _para_texts("<p>a <br> b</p>") == ["a\vb"]
        assert _node_text(html_to_ast("<li>a <div> b</div> c</li>")[0]) == "a\vb\vc"
        # An authored "&nbsp;" is not ASCII whitespace and stays (#444).
        assert _para_texts("<p>a&nbsp;<br> b</p>") == ["a\xa0\vb"]

    def test_the_break_beside_a_marker_only_segment_stays_suppressed(self):
        # The plain case keeps its #1470 fix: the marker is the item's only
        # text before the container, so no break goes in beside it.
        nodes = html_to_ast("<li>[ ] <div>details</div></li>")
        assert nodes[0].checked is False
        assert _node_text(nodes[0]) == "details"

    def test_container_boundaries_are_linear_in_one_block(self):
        # #1551: _segment_visible_size is a running count and the marker check
        # is O(1), so a block holding many containers parses in linear time —
        # each container's start and close used to rescan the whole segment.
        import time

        def elapsed(html):
            start = time.perf_counter()
            html_to_ast(html)
            return time.perf_counter() - start

        small = elapsed("<li>" + "<div>x</div>" * 200 + "</li>")
        big = elapsed("<li>" + "<div>x</div>" * 1600 + "</li>")
        # 8x the containers, well under 8x the time (the old rescan was ~64x).
        assert big < small * 20

    def test_running_count_and_marker_state_track_the_segment(self):
        # White-box property check (#1551): at every step of a random walk the
        # running count matches a fresh recomputation of what it summarizes, and
        # the marker state machine matches the guard's own definition — the
        # invariants that keep the O(1) queries exact.
        import random

        from mcp_gee_sweet.tools.docs.ast import Image
        from mcp_gee_sweet.tools.docs.html_parser import (
            _ASCII_FORMATTING_WHITESPACE,
            _AstParser,
            _LineBreak,
            _strips_task_list_marker,
        )

        def naive_visible(parser):
            total = 0
            for r in parser._pending_runs:
                total += (
                    1
                    if isinstance(r, Image)
                    else len(r.text.strip(_ASCII_FORMATTING_WHITESPACE).replace("\v", ""))
                )
            return total + sum(
                len(p.strip(_ASCII_FORMATTING_WHITESPACE).replace("\v", ""))
                for p in parser._run_buf
                if not isinstance(p, _LineBreak)
            )

        def naive_marker(parser):
            if parser._block_tag != "li" or parser._block_resumed:
                return False
            text = "".join(r.text for r in parser._pending_runs) + "".join(
                str(p) for p in parser._run_buf
            )
            marker = _strips_task_list_marker(text)
            return marker is not None and not text[len(marker) :].strip(
                _ASCII_FORMATTING_WHITESPACE
            )

        tokens = [
            "a",
            " ",
            "[",
            "]",
            "x",
            " ",
            "[ ] ",
            "[x] ",
            "[X] ",
            "\n",
            "\v",
            "&nbsp;",
            "<b>",
            "</b>",
            "<br>",
            "<li>",
            "</li>",
            "<div>",
            "</div>",
            "<ul>",
            "</ul>",
        ]
        rng = random.Random(1551)
        for _ in range(300):
            parser = _AstParser()
            for _ in range(rng.randint(1, 30)):
                parser.feed(rng.choice(tokens))
                if parser._block_tag is None:
                    # Between segments the count and the state may hold the last
                    # segment's residue until the next _open_block resets them;
                    # they are only read while a segment is open.
                    continue
                assert parser._segment_visible_size() == naive_visible(parser)
                assert parser._segment_is_only_a_task_list_marker() == naive_marker(parser)

    def test_text_after_the_container_keeps_the_ps_inline_span(self):
        # #1551 review, item 1: the <p> a container closes keeps its inline
        # tags open — their span formats the container's text and what follows
        # it, as a browser reconstructs its formatting elements past the
        # boundary — where the text after the container used to be dropped
        # (the still-open inline tag kept _tag_depth above 0, so no block took
        # it) and the container's text lost the style.
        nodes = html_to_ast("<p><b>a<div>b</div>c</b></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert all(r.bold for n in nodes for r in n.runs)
        # <span> and <a href> lose the text the same way; both keep it too, the
        # link riding on every run as the span does.
        nodes = html_to_ast("<p><span>a<div>b</div>c</span></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        nodes = html_to_ast('<p><a href="u">a<div>b</div>c</a></p>')
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert all(r.link_url == "u" for n in nodes for r in n.runs)

    def test_a_list_inside_the_container_keeps_its_items(self):
        # #1551 review, item 2: a nested list inside the container interrupts
        # the item, so the container's stretch ends there — the nested <li>
        # opens its block and its item appears, as on develop, where
        # _in_block_container() staying true made it vanish.
        nodes = html_to_ast("<ul><li>a<div><ul><li>c</li></ul></div></li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "BulletItem"]
        assert [_node_text(n) for n in nodes] == ["a", "c"]
        assert [n.depth for n in nodes] == [0, 1]

    def test_an_inline_tag_after_the_container_keeps_its_style_or_link(self):
        # #1587 review: the continuation of the split <p> opened only when
        # its text arrived, so an inline tag starting there skipped its own
        # bookkeeping — <strong> lost the bold, <a href> the link, and an
        # <img> landed as its own paragraph. The continuation block now opens
        # at the tag too, and the tag's span covers the text after it, as on
        # develop.
        nodes = html_to_ast("<p>Intro<div>box</div><strong>Note:</strong> rest</p>")
        assert [_node_text(n) for n in nodes] == ["Intro", "box", "Note: rest"]
        assert [r.bold for r in nodes[2].runs] == [True, None]
        nodes = html_to_ast('<p>a<div>b</div><a href="u">c</a></p>')
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert all(r.link_url == "u" for r in nodes[2].runs)
        nodes = html_to_ast('<p>a<div>b</div><img src="x.png"> t</p>')
        assert [_node_text(n) for n in nodes] == ["a", "b", " t"]
        assert [type(r).__name__ for r in nodes[2].runs] == ["Image", "Run"]

    def test_an_inline_end_tag_after_the_container_lowers_its_style(self):
        # #1587 review: the inline tags the split <p> holds stay live across
        # the container, so their end tags must count in the continuation
        # too, where the text-only gate left the depth raised — "c" after
        # the </b> read bold, as no other paragraph's text does. Every inline
        # style lowers the same way, as on develop.
        nodes = html_to_ast("<p><b>a<div>b</div></b>c</p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert all(r.bold for r in nodes[0].runs)
        assert all(r.bold for r in nodes[1].runs)
        assert all(not r.bold for r in nodes[2].runs)
        for html, attr in (
            ("<p><i>a<div>b</div></i>c</p>", "italic"),
            ("<p><u>a<div>b</div></u>c</p>", "underline"),
            ("<p><s>a<div>b</div></s>c</p>", "strikethrough"),
        ):
            nodes = html_to_ast(html)
            assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
            assert all(getattr(r, attr) for r in nodes[1].runs)
            assert all(not getattr(r, attr) for r in nodes[2].runs)
        nodes = html_to_ast("<p><code>a<div>b</div></code>c</p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert all(r.font_family == "Courier New" for r in nodes[1].runs)
        assert all(r.font_family is None for r in nodes[2].runs)

    def test_an_only_content_heading_or_styled_p_in_a_container_keeps_its_own_shape(self):
        # #1587 review: the container's keep-local return ran before the
        # list-item heading and named-style branches, so a heading or a
        # styled <p> that was the item's only content, wrapped in a container,
        # lost its level or style and read as a plain bullet. With no text in
        # the segment yet the local return stands aside, and those branches
        # apply as they did without the container — a bulleted heading keeps
        # its level and a `data-style` paragraph its NamedBlock identity, as
        # on develop.
        nodes = html_to_ast("<ul><li><div><h3>T</h3></div></li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem"]
        assert nodes[0].heading_level == 3
        assert _node_text(nodes[0]) == "T"
        nodes = html_to_ast('<ul><li><div><p data-style="title">S</p></div></li></ul>')
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "NamedBlock"]
        assert _node_text(nodes[0]) == ""
        assert nodes[1].style_type == "TITLE"
        assert _node_text(nodes[1]) == "S"
        # With text before it the container still keeps the block local —
        # the break it draws is the boundary, as the pinned tests above read.
        nodes = html_to_ast("<ul><li>a<div><h3>T</h3></div>c</li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem"]
        assert _node_text(nodes[0]) == "a\vT\vc"

    def test_a_styled_p_whose_only_content_is_a_container_keeps_its_style(self):
        # #1587 review: the <p> closed empty at the container and its text
        # came out a plain paragraph — the same shape as the list-item case
        # above, outside a list. With no text of its own the <p> stays open
        # and the container's text lands in it, as on develop.
        nodes = html_to_ast('<p data-style="title"><div>My Title</div></p>')
        assert [type(n).__name__ for n in nodes] == ["NamedBlock"]
        assert nodes[0].style_type == "TITLE"
        assert _node_text(nodes[0]) == "My Title"
        # Once kept open it stays open: text after the container joins the
        # same styled paragraph, and a second container splits nothing.
        nodes = html_to_ast('<p data-style="title"><div>a</div>x<div>b</div></p>')
        assert [type(n).__name__ for n in nodes] == ["NamedBlock"]
        assert _node_text(nodes[0]) == "a\vx\vb"
        # With text of its own before the container, the <p> still closes at
        # it, as the pinned tests above read.
        nodes = html_to_ast('<p data-style="title">pre<div>T</div>after</p>')
        assert [type(n).__name__ for n in nodes] == ["NamedBlock", "Paragraph", "Paragraph"]
        assert _node_text(nodes[0]) == "pre"

    def test_blocks_inside_a_construct_nested_in_the_container_keep_their_shape(self):
        # #1587 review: the container element outlives the construct that
        # interrupted the outer block, but its keep-local rule died with its
        # stretch — a block opened inside the nested construct sat in a later
        # segment, so a nested item's <h3> lost its heading level, its second
        # <p> joined the first as one bullet, and a quote's <p>s ran together.
        # Tying _in_block_container() to the container's own segment — its
        # stored epoch — leaves those blocks their own shape, as on develop.
        nodes = html_to_ast("<ul><li>a<div><ul><li><h3>T</h3></li></ul></div></li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "BulletItem"]
        assert [_node_text(n) for n in nodes] == ["a", "T"]
        assert [n.depth for n in nodes] == [0, 1]
        assert nodes[1].heading_level == 3
        nodes = html_to_ast("<ul><li>a<div><ul><li><p>b</p><p>c</p></li></ul></div></li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "BulletItem", "Paragraph"]
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        assert [n.depth for n in nodes[:2]] == [0, 1]
        assert nodes[2].list_depth == 1
        nodes = html_to_ast("<ul><li>a<div><blockquote>q<p>r</p></blockquote></div></li></ul>")
        assert [_node_text(n) for n in nodes] == ["a", "q", "r"]
        assert [n.blockquote_depth for n in nodes[1:]] == [1, 1]

    def test_the_ps_text_after_the_container_collapses_its_soft_breaks(self):
        # #1551 review, item 3: the text after the container is the <p>'s
        # continuation — a real paragraph whose source line breaks collapse,
        # as the <p>'s own text's do, where the implicit top-level paragraph
        # kept them and gave "c" and "d" separate paragraphs (and empty ones
        # in pretty-printed HTML).
        nodes = html_to_ast("<p>a<div>b</div>c\nd</p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c d"]

    def test_a_p_that_interrupted_a_list_item_leaves_no_frame_behind(self):
        # #1551 review, item 4: the <p> that interrupted the item ends at the
        # container, and its </p> still resumes the item — the frame doesn't
        # outlive it to be resumed by a later </p>, which made "two" parse as
        # a list-item segment instead of the paragraph it is on develop.
        nodes = html_to_ast("<ul><li>x<p>a<div>b</div></p>y</li></ul><p>one</p>two")
        assert [type(n).__name__ for n in nodes] == ["BulletItem"] + ["Paragraph"] * 5
        assert [_node_text(n) for n in nodes] == ["x", "a", "b", "y", "one", "two"]
        assert [tuple(n.list_path) for n in nodes] == [(1,), (1,), (1,), (1,), (), ()]

    def test_the_close_side_break_stays_out_of_table_cells(self):
        # #1551 review, item 5: the end-tag branch has the same table and <pre>
        # guards the start-tag side has, so a </p> inside a cell draws no
        # line — "x\vy" in the cell reads "xy" again, as on develop.
        nodes = html_to_ast("<li>a<div><table><tr><td><p>x</p>y</td></tr></table></div></li>")
        cell = nodes[1].rows[0].cells[0]
        assert "".join(r.text for r in cell.children if isinstance(r, Run)) == "xy"

    def test_a_task_marker_followed_by_a_line_break(self):
        # #1551 review, item 6: a marker whose following space is a line break
        # is the same marker — the stripper, the container guard and the
        # segment state machine share the definition — so both spellings read
        # as a checkbox item "task", as develop did and as a Markdown "- [ ]"
        # with its text on the next line arrives.
        nodes = html_to_ast("<li>[ ] \n  task</li>")
        assert nodes[0].checked is False
        assert _node_text(nodes[0]) == "task"
        nodes = html_to_ast("<li>[ ]\ntask</li>")
        assert nodes[0].checked is False
        assert _node_text(nodes[0]) == "task"

    def test_the_soft_break_collapse_is_linear_in_breaks(self):
        # #1551 review, item 8: the whitespace pass beside a "\v" no longer
        # scans all of `edits` per stretch (K breaks cost O(K²) there); the
        # spans it builds can never overlap a "\n" stretch, so the check was
        # dead. K <br>s parse in linear time again.
        import time

        def elapsed(html):
            start = time.perf_counter()
            html_to_ast(html)
            return time.perf_counter() - start

        small = elapsed("<p>" + "a <br> b" * 100 + "</p>")
        big = elapsed("<p>" + "a <br> b" * 800 + "</p>")
        # 8x the breaks, well under 8x the time (the old scan was ~64x).
        assert big < small * 20


class TestContainerInBlockRegressions:
    """#1699: inputs PR #1587 broke, each of which develop parsed with every piece of
    text kept, in its own item, before it."""

    def test_a_same_tag_p_in_the_container_keeps_the_text_after_it(self):
        # The inner <p> stays local to the container's stretch, so its </p> does
        # too: the outer <p>'s block used to read it as its own end tag, close,
        # and drop "c".
        nodes = html_to_ast("<p><div>a<p>b</p>c</div></p>")
        assert [type(n) for n in nodes] == [Paragraph]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_a_same_tag_heading_in_the_container_keeps_the_heading(self):
        # "more" read as a plain paragraph once the inner </h2> closed the outer
        # heading.
        nodes = html_to_ast("<h2>Title<div><h2>Sub</h2></div>more</h2>")
        assert [type(n) for n in nodes] == [Heading]
        assert nodes[0].level == 2
        assert _node_text(nodes[0]) == "Title\vSub\vmore"

    def test_a_different_tag_block_in_the_container_still_stays_local(self):
        # #1551's rule, unchanged: the end tag of a local block never closes the
        # item it sits in.
        nodes = html_to_ast("<ul><li>a<div><p>b</p></div>c</li></ul>")
        assert [type(n) for n in nodes] == [BulletItem]
        assert _node_text(nodes[0]) == "a\vb\vc"

    def test_an_li_in_the_items_container_opens_the_next_item(self):
        # A browser's <li> start tag closes the open item through a <div>, and the
        # <div> with it, so the nested <li> is the next item and the stray </div>
        # closes nothing: "c" is text in the list after item "b", as in
        # `<ul><li>a</li><li>b</li>c</ul>`. #1587 joined "b" into the first item.
        nodes = html_to_ast("<ul><li>a<div><li>b</li></div>c</li></ul>")
        assert [type(n) for n in nodes] == [BulletItem, BulletItem, Paragraph]
        assert [_node_text(n) for n in nodes] == ["a", "b", "c"]
        reference = html_to_ast("<ul><li>a</li><li>b</li>c</ul>")
        assert nodes[2].list_depth == reference[2].list_depth

    def test_an_li_in_the_items_container_closes_the_container_too(self):
        # PR #1715 QA round 1: with only the item closed, the container stayed
        # open above the new item, and the text after its end tag resumed the
        # first item's frame as a loose paragraph. A browser shows "cd" as item c.
        nodes = html_to_ast("<ol><li>a<div>b<li>c</div>d</li></ol>")
        assert [type(n) for n in nodes] == [BulletItem, BulletItem]
        assert [_node_text(n) for n in nodes] == ["a\vb", "cd"]
        nodes = html_to_ast("<ul><li>a<section>b<li>c</section>d</li><li>e</li></ul>")
        assert [type(n) for n in nodes] == [BulletItem, BulletItem, BulletItem]
        assert [_node_text(n) for n in nodes] == ["a\vb", "cd", "e"]

    def test_a_local_p_inside_a_kept_open_p_never_takes_the_split(self):
        # PR #1715 QA round 1: the split mark went to the innermost open <p>, a
        # local one inside the kept-open outer <p>'s container. Its end tag never
        # uncounted it, so the split state stayed on for the rest of the input
        # (inline-only "yy" and "zz" became split continuations), and the outer
        # <p>'s </p> missed the split path. The outer <p>, kept open, takes every
        # later container's text, as #1587 keeps it. Since #1795 inline-only text
        # is kept either way, so the signal is tagless text: the implicit paragraph
        # keeps "y\ny"'s line, where a stuck split's continuation collapsed it to
        # "y y". Text in an inline tag is HTML either way ("z z", PR #1802).
        nodes = html_to_ast(
            "<p><div>a<p>b<div>c</div>d</div>e</p><p>x</p>y\ny<h2>h</h2><b>z\nz</b>"
        )
        assert [type(n) for n in nodes] == [Paragraph, Paragraph, Paragraph, Heading, Paragraph]
        assert [_node_text(n) for n in nodes] == ["a\vb\vc\vd\ve", "x", "y\ny", "h", "z z"]

    def test_an_unclosed_div_doesnt_join_two_items(self):
        nodes = html_to_ast("<ul><li>a<div>desc<li>b</ul>")
        assert [type(n) for n in nodes] == [BulletItem, BulletItem]
        assert [_node_text(n) for n in nodes] == ["a\vdesc", "b"]

    def test_nested_split_ps_keep_the_outer_continuation(self):
        # The inner split <p>'s </p> cleared the one split flag while the outer
        # <p> was still split, so "g", its continuation, was dropped.
        nodes = html_to_ast("<p><b>a<div>b<p>c<div>d</div>e</p>f</div>g</b></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "d", "e", "f", "g"]
        assert all(type(n) is Paragraph for n in nodes)

    def test_a_p_in_a_split_ps_container_leaves_the_items_frame_alone(self):
        # The inner <p> opened with no block open, so it pushed no frame, and its
        # </p> resumed the frame the split <p> pushed when it interrupted the
        # item: "y" fell out of the item.
        nodes = html_to_ast("<ul><li>x<p>a<div><p>b</p></div></p>y</li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem"] + ["Paragraph"] * 3
        assert [_node_text(n) for n in nodes] == ["x", "a", "b", "y"]
        assert [tuple(n.list_path) for n in nodes] == [(1,)] * 4
        assert [n.list_depth for n in nodes[1:]] == [0, 0, 0]

    def test_an_inner_split_p_with_its_end_tag_omitted_leaves_the_outer_split(self):
        # The inner split <p> has no </p>: its container's end tag closes it, and
        # that cleared the one split flag the outer <p> still needed, so the outer
        # continuation after the container ("f", "fg") was dropped. Each split <p>
        # is uncounted when it pops, whichever end tag pops it.
        nodes = html_to_ast("<p><b>a<div>b<p>c<div>d</div>e</div>f</b></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "d", "e", "f"]
        nodes = html_to_ast("<p><b>a<section>b<p>c<div>d</div>e</section>f<i>g</i></b></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "d", "e", "fg"]
        nodes = html_to_ast("<p>a<div>b<p>c<div>d</div>e</div><i>f</i></p>")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "d", "e", "f"]

    def test_an_outer_split_p_with_its_end_tag_omitted_keeps_what_follows(self):
        # With no </p> the split <p> stays open to the end, as an unclosed <p>
        # always held the rest of the document: the text after a block that
        # interrupted its continuation is kept, inline-wrapped or not.
        nodes = html_to_ast("<p>a<div>b</div>c<h2>T</h2><span>z</span>")
        assert [type(n) for n in nodes] == [Paragraph, Paragraph, Paragraph, Heading, Paragraph]
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "T", "z"]
        nodes = html_to_ast("<p>a<div>b</div>c<h2>T</h2>d</p>e")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "T", "d", "e"]

    def test_a_block_inside_the_splitting_container_keeps_the_p_open(self):
        # The container that split the <p> is still open, so a <p> inside it opens
        # there and the split <p> waits for its own end tag.
        nodes = html_to_ast("<p>a<div>b<p>c</p>d</div>e</p>f")
        assert [_node_text(n) for n in nodes] == ["a", "b", "c", "d", "e", "f"]

    def test_a_base_marker_with_only_a_line_break_after_it_is_text(self):
        # "[x]" plus its line break reads as the marker only when the item's text
        # follows it; alone it's the literal text, not an empty checked item.
        for html in ("<li>[x]\n</li>", "<li>[ ]\n</li>", "<li>[x]\n<br></li>"):
            node = html_to_ast(html)[0]
            assert node.checked is None, html
            assert _node_text(node).startswith(html[4:7]), html

    def test_a_base_marker_with_text_after_its_line_break_is_still_a_marker(self):
        # #1587's spelling, unchanged, including text that arrives in a later run.
        node = html_to_ast("<li>[x]\n<b>task</b></li>")[0]
        assert node.checked is True
        assert _node_text(node) == "task"
        node = html_to_ast("<li>[ ]\ntask</li>")[0]
        assert node.checked is False
        assert _node_text(node) == "task"


class TestMdToHtml:
    async def test_heading_converts(self):
        html = _md_to_html("# Title")
        assert "<h1>" in html

    async def test_bold_converts(self):
        html = _md_to_html("**bold**")
        assert "<strong>" in html

    async def test_italic_converts(self):
        html = _md_to_html("*italic*")
        assert "<em>" in html

    async def test_unordered_list(self):
        html = _md_to_html("- item one\n- item two\n")
        assert "<ul>" in html
        assert "<li>" in html

    async def test_ordered_list(self):
        html = _md_to_html("1. first\n2. second\n")
        assert "<ol>" in html

    async def test_link(self):
        html = _md_to_html("[click](https://example.com)")
        assert 'href="https://example.com"' in html

    async def test_bare_hyphen_as_first_list_line_is_an_empty_item(self):
        """CommonMark allows an empty list item (#1075). Under Python-Markdown (#692) a
        bare '-' first line turned the whole list into one paragraph of text."""
        html = _md_to_html("-\n- item two\n- item three\n")
        assert html == "<ul>\n<li></li>\n<li>item two</li>\n<li>item three</li>\n</ul>\n"

    async def test_bare_hyphen_mid_list_is_an_empty_item_not_a_setext_heading(self):
        """Python-Markdown read a bare '-' after a list line as a setext H2 underline
        (#692). CommonMark gives a setext underline no power over a list item's text."""
        html = _md_to_html("- item one\n-\n- item three\n")
        assert "<h2>" not in html
        assert html == "<ul>\n<li>item one</li>\n<li></li>\n<li>item three</li>\n</ul>\n"

    async def test_bare_hyphen_workaround_nbsp_produces_empty_list_item(self):
        """The documented workaround (docs/known-limitations.md, #692): replacing
        the offending bare '-' line itself with a '- ' + non-breaking-space marker
        parses as a genuine empty list item in both manifestations above, instead
        of collapsing to a paragraph or heading."""
        nbsp = chr(0xA0)  # non-breaking space; ruff RUF001 flags it if written literally

        # First-line manifestation, fixed:
        html = _md_to_html(f"- {nbsp}\n- item two\n- item three\n")
        assert "<ul>" in html
        assert html.count("<li>") == 3

        # Mid-list / setext-heading manifestation, fixed:
        html = _md_to_html(f"- item one\n- {nbsp}\n- item three\n")
        assert "<h2>" not in html
        assert html.count("<li>") == 3

    async def test_pipe_table(self):
        md = "| A | B |\n|---|---|\n| 1 | 2 |\n"
        html = _md_to_html(md)
        assert "<table>" in html

    async def test_fenced_code_block(self):
        md = "```python\nx = 1\n```\n"
        html = _md_to_html(md)
        assert "<pre>" in html
        assert "<code" in html  # may include class="language-python"

    async def test_escaped_dollar_renders_literal_dollar(self):
        # CommonMark escapes every ASCII punctuation character, $ included. Python-Markdown
        # didn't, and needed its own extension for it (issue #213).
        html = _md_to_html(r"Cost: \$6,000")
        assert "$6,000" in html
        assert r"\$" not in html

    async def test_escaped_dollar_in_table_cell(self):
        md = "| Deductible | \\$6,000 |\n|---|---|\n"
        html = _md_to_html(md)
        assert "$6,000" in html
        assert r"\$" not in html

    async def test_unescaped_dollar_untouched(self):
        html = _md_to_html("Price is $5 not six")
        assert "Price is $5 not six" in html

    async def test_escaped_dollar_inside_fenced_code_stays_literal(self):
        # The escape must respect code protection like every other ESCAPED_CHARS entry —
        # a shell variable escape inside a code block is not the same $ as in prose.
        md = "```\nvar=\\$5\n```\n"
        html = _md_to_html(md)
        assert r"\$5" in html

    async def test_escaped_dollar_inside_inline_code_stays_literal(self):
        html = _md_to_html(r"Use `\$VAR` in shell")
        assert r"\$VAR" in html

    async def test_bare_url_autolinked(self):
        # Python-Markdown's core autolink only fires on <https://...> or [text](url),
        # leaving a bare URL as inert text (issue #248).
        html = _md_to_html("From: https://example.com/some-page")
        assert '<a href="https://example.com/some-page">https://example.com/some-page</a>' in html

    async def test_bare_url_trailing_period_not_swallowed(self):
        html = _md_to_html("Visit https://example.com/page. Thanks.")
        assert '<a href="https://example.com/page">https://example.com/page</a>. Thanks.' in html

    async def test_bare_url_wrapping_parens_not_swallowed(self):
        html = _md_to_html("See (https://example.com/page) for details")
        assert '(<a href="https://example.com/page">https://example.com/page</a>)' in html

    async def test_bare_url_with_internal_paren_preserved(self):
        html = _md_to_html("See https://example.com/wiki/Foo_(bar) here")
        assert 'href="https://example.com/wiki/Foo_(bar)"' in html

    async def test_bare_url_inside_markdown_link_not_double_linked(self):
        html = _md_to_html("[click](https://example.com)")
        assert html.count("<a ") == 1

    async def test_bare_url_inside_inline_code_untouched(self):
        html = _md_to_html("In code: `https://example.com`")
        assert "<code>https://example.com</code>" in html
        assert "<a " not in html

    async def test_bare_url_inside_fenced_code_untouched(self):
        md = "```\nhttps://example.com\n```\n"
        html = _md_to_html(md)
        assert "<a " not in html

    async def test_multiple_bare_urls_each_linked(self):
        html = _md_to_html("Multi https://a.example.com and https://b.example.com here")
        assert html.count("<a ") == 2

    async def test_autolink_urls_false_leaves_bare_url_as_text(self):
        html = _md_to_html("See https://example.com here", autolink_urls=False)
        assert html == "<p>See https://example.com here</p>\n"

    async def test_autolink_urls_false_does_not_affect_markdown_links(self):
        html = _md_to_html("[click](https://example.com)", autolink_urls=False)
        assert 'href="https://example.com"' in html


class TestToDocRequestsMarkdown:
    async def test_h1_in_markdown_produces_heading_1(self):
        requests, _ = _to_doc_requests("# Title", "markdown")
        styles = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in requests
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in styles

    async def test_markdown_matches_html_for_heading(self):
        md_reqs, _ = _to_doc_requests("# Title", "markdown")
        html_reqs, _ = _to_doc_requests("<h1>Title</h1>", "html")
        md_styles = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in md_reqs
            if "updateParagraphStyle" in r
        ]
        html_styles = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in html_reqs
            if "updateParagraphStyle" in r
        ]
        assert md_styles == html_styles

    async def test_markdown_list_produces_bullet(self):
        requests, _ = _to_doc_requests("- item\n", "markdown")
        assert any("createParagraphBullets" in r for r in requests)

    async def test_markdown_ordered_list_produces_numbered_bullet(self):
        requests, _ = _to_doc_requests("1. first\n", "markdown")
        bullet_reqs = [r for r in requests if "createParagraphBullets" in r]
        assert any("NUMBERED" in r["createParagraphBullets"]["bulletPreset"] for r in bullet_reqs)

    async def test_markdown_bare_url_emits_link_text_style(self):
        # End-to-end for issue #248: a bare URL in markdown must produce a real
        # updateTextStyle/link request targeting the URL's own range, not just
        # render as a plain <a> tag in the intermediate HTML.
        requests, _ = _to_doc_requests("From: https://example.com/some-page", "markdown")
        link_reqs = [
            r
            for r in requests
            if "updateTextStyle" in r and "link" in r["updateTextStyle"]["textStyle"]
        ]
        assert len(link_reqs) == 1
        assert (
            link_reqs[0]["updateTextStyle"]["textStyle"]["link"]["url"]
            == "https://example.com/some-page"
        )

    async def test_markdown_bare_url_autolink_urls_false_emits_no_link_text_style(self):
        requests, _ = _to_doc_requests(
            "From: https://example.com/some-page", "markdown", autolink_urls=False
        )
        link_reqs = [
            r
            for r in requests
            if "updateTextStyle" in r and "link" in r["updateTextStyle"]["textStyle"]
        ]
        assert link_reqs == []

    async def test_markdown_bold_emits_text_style(self):
        requests, _ = _to_doc_requests("**bold**\n", "markdown")
        bold_reqs = [
            r
            for r in requests
            if "updateTextStyle" in r and r["updateTextStyle"]["textStyle"].get("bold") is True
        ]
        assert len(bold_reqs) >= 1

    async def test_markdown_task_list_checked(self):
        requests, _ = _to_doc_requests("- [x] Done\n", "markdown")
        insert = next(r for r in requests if "insertText" in r)
        assert "☑" in insert["insertText"]["text"]

    async def test_markdown_task_list_unchecked(self):
        requests, _ = _to_doc_requests("- [ ] Todo\n", "markdown")
        insert = next(r for r in requests if "insertText" in r)
        assert insert["insertText"]["text"] == "Todo\n"
        bullets = next(r for r in requests if "createParagraphBullets" in r)
        assert bullets["createParagraphBullets"]["bulletPreset"] == "BULLET_CHECKBOX"

    async def test_markdown_fenced_code_emits_font_family(self):
        requests, _ = _to_doc_requests("```\nx = 1\n```\n", "markdown")
        font_reqs = [
            r
            for r in requests
            if "updateTextStyle" in r and "weightedFontFamily" in r["updateTextStyle"]["textStyle"]
        ]
        assert len(font_reqs) >= 1

    async def test_markdown_multiline_fenced_code_uses_soft_breaks_not_newlines(self):
        # #719: the Docs API treats every "\n" in inserted text as a new
        # paragraph boundary, so a multi-line fenced code block's *internal*
        # line breaks must be written as "\v" (soft break) instead — this is
        # what keeps the whole block as one Docs paragraph rather than
        # fragmenting it into one NORMAL_TEXT paragraph per line.
        requests, _ = _to_doc_requests("```\nline1\nline2\nline3\n```\n", "markdown")
        insert = next(r for r in requests if "insertText" in r)
        text = insert["insertText"]["text"]
        assert text == "line1\vline2\vline3\n"

    async def test_markdown_single_line_fenced_code_unaffected(self):
        # No embedded newline to substitute — a single-line fenced block's
        # insertText is unchanged by the #719 fix.
        requests, _ = _to_doc_requests("```\nx = 1\n```\n", "markdown")
        insert = next(r for r in requests if "insertText" in r)
        assert insert["insertText"]["text"] == "x = 1\n"

    async def test_markdown_image_and_thematic_break_preserve_paragraph_boundary(self):
        # #401 end-to-end repro: an unsupported image followed by a thematic
        # break, followed by real headings, must not fuse into one run of
        # touching text — each unsupported construct keeps its own blank line.
        md = "![Kindly Human](kh-logo.png)\n\n# Kindly Human\n\n---\n\n## PURPOSE\n"
        requests, _ = _to_doc_requests(md, "markdown")
        insert = next(r for r in requests if "insertText" in r)
        assert insert["insertText"]["text"] == "\nKindly Human\n\nPURPOSE\n"

    async def test_html_format_still_works(self):
        requests, _ = _to_doc_requests("<h2>Sub</h2>", "html")
        styles = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in requests
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_2" in styles


# ---------------------------------------------------------------------------
# create_doc content_format and create_doc_from_file
# ---------------------------------------------------------------------------


class TestCreateDocMarkdown:
    def _make_services(self, doc_id="doc123"):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": doc_id,
            "name": "Test",
            "parents": ["folder1"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id=None,
            drive_folder_cache=MagicMock(),
        )

    def _batchupdate_requests(self, docs_svc):
        return docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]

    async def test_markdown_heading_in_create_doc(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](
            title="Doc", content="# Title", content_format="markdown", ctx=ctx
        )
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in self._batchupdate_requests(docs_svc)
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types

    async def test_html_format_default_unchanged(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc"](title="Doc", content="<h1>Title</h1>", ctx=ctx)
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in self._batchupdate_requests(docs_svc)
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types


class TestResolveImageSource:
    """Unit coverage for _resolve_image_source's three src kinds (#333)."""

    async def test_https_url_used_directly_no_upload_no_share(self):
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, "https://example.com/a.png", "folder1")
        assert result == {"uri": "https://example.com/a.png"}
        drive_svc.files.assert_not_called()
        drive_svc.permissions.assert_not_called()

    async def test_http_url_used_directly(self):
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, "http://example.com/a.png", "folder1")
        assert result == {"uri": "http://example.com/a.png"}

    async def test_drive_reference_shared_and_resolved(self):
        drive_svc = MagicMock()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1"
        }
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert result == {
            "uri": "https://drive.google.com/uc?id=file1",
            "file_id": "file1",
            "permission_id": "perm1",
        }
        drive_svc.permissions.return_value.create.assert_called_once_with(
            fileId="file1",
            body={"type": "anyone", "role": "reader"},
            supportsAllDrives=True,
            fields="id",
        )

    async def test_drive_reference_with_no_file_id_is_error(self):
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, "drive:", "folder1")
        assert "error" in result
        drive_svc.permissions.assert_not_called()

    async def test_local_path_missing_is_error(self, tmp_path):
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, str(tmp_path / "missing.png"), "folder1")
        assert "error" in result
        assert "No file found" in result["error"]

    @permissions_enforced
    async def test_local_path_unreadable_is_clean_read_error_without_upload(self, tmp_path):
        # PR #801 QA round 1: a permission-denied file must fail at the size gate
        # with a clean read error, not reach the upload.
        img = tmp_path / "locked.png"
        img.write_bytes(b"fake")
        img.chmod(0)
        drive_svc = MagicMock()
        try:
            result = await _resolve_image_source(drive_svc, str(img), "folder1")
        finally:
            img.chmod(0o644)
        assert result["error"].startswith("failed to read local file:")
        drive_svc.files.return_value.create.assert_not_called()

    async def test_local_path_with_no_folder_id_is_error(self, tmp_path):
        img = tmp_path / "pic.png"
        img.write_bytes(b"fake")
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, str(img), None)
        assert "error" in result
        assert "folder_id" in result["error"]

    async def test_local_path_uploaded_shared_and_resolved(self, tmp_path):
        img = tmp_path / "pic.png"
        img.write_bytes(b"fake")
        drive_svc = MagicMock()
        drive_svc.files.return_value.list.return_value.execute.return_value = {"files": []}
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "uploaded1",
            "name": "pic.png",
            "webViewLink": "https://drive.google.com/file/d/uploaded1/view",
            "webContentLink": "https://drive.google.com/uc?id=uploaded1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm2"
        }
        result = await _resolve_image_source(drive_svc, str(img), "folder1")
        assert result == {
            "uri": "https://drive.google.com/uc?id=uploaded1",
            "file_id": "uploaded1",
            "permission_id": "perm2",
            "created_in": "folder1",
        }
        # #511: two Drive calls (create, share), no follow-up files().get().
        drive_svc.files.return_value.get.assert_not_called()

    async def test_sharing_failure_is_error(self, tmp_path):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "file1",
            "webContentLink": "https://drive.google.com/uc?id=file1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert "error" in result
        assert "boom" in result["error"]
        # A "drive:" source is the caller's own pre-existing file — this call
        # created no orphan, so file_id must NOT be surfaced in a failed-image
        # outcome (a caller with orphan-reclaim logic could delete it) — PR #652
        # QA round 1, finding 2. Contrast test_local_upload_sharing_failure_*.
        assert "file_id" not in result

    async def test_local_upload_sharing_failure_returns_orphan_file_id(self, tmp_path):
        # Distinct from the drive:-reference case above: here the file was freshly
        # created by this call, so losing file_id on a sharing failure would mean
        # losing all record of a real, newly-created Drive file (#649).
        img = tmp_path / "pic.png"
        img.write_bytes(b"fake")
        drive_svc = MagicMock()
        drive_svc.files.return_value.list.return_value.execute.return_value = {"files": []}
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "uploaded1",
            "name": "pic.png",
            "webViewLink": "https://drive.google.com/file/d/uploaded1/view",
            "webContentLink": "https://drive.google.com/uc?id=uploaded1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        result = await _resolve_image_source(drive_svc, str(img), "folder1")
        assert "error" in result
        assert "boom" in result["error"]
        assert result["file_id"] == "uploaded1"

    async def test_missing_web_content_link_is_error(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {}
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert "error" in result
        assert "webContentLink" in result["error"]
        # "drive:" source — no orphan created by this call, so no file_id (PR #652
        # QA round 1, finding 2).
        assert "file_id" not in result
        # #511: nothing can embed a file with no link, so it's never shared.
        drive_svc.permissions.return_value.create.assert_not_called()

    async def test_local_upload_missing_web_content_link_returns_orphan_file_id(self, tmp_path):
        # The local-upload counterpart to the drive: case above: the file was
        # freshly uploaded, so a missing webContentLink still leaves a real orphan
        # whose id must be surfaced (#649). Since #511 it fails before sharing.
        img = tmp_path / "pic.png"
        img.write_bytes(b"fake")
        drive_svc = MagicMock()
        drive_svc.files.return_value.list.return_value.execute.return_value = {"files": []}
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "uploaded1",
            "name": "pic.png",
            "webViewLink": "https://drive.google.com/file/d/uploaded1/view",
        }
        result = await _resolve_image_source(drive_svc, str(img), "folder1")
        assert "error" in result
        assert "webContentLink" in result["error"]
        assert result["file_id"] == "uploaded1"
        drive_svc.permissions.return_value.create.assert_not_called()

    async def test_oversized_drive_image_fails_fast_without_sharing(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "big.png",
            "imageMediaMetadata": {"width": 14609, "height": 2434},
        }
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert "error" in result
        assert "35.6 megapixels" in result["error"]
        assert "auto_downscale=True" in result["error"]
        drive_svc.permissions.assert_not_called()

    async def test_oversized_by_bytes_drive_image_fails_fast_without_sharing(self):
        # #562: an image under the megapixel limit but over Google's byte-size limit,
        # caught via Drive's own reported "size" — no download needed.
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "big.png",
            "imageMediaMetadata": {"width": 100, "height": 100},
            "size": str(images_module.MAX_INLINE_IMAGE_BYTES + 1),
        }
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert "error" in result
        assert "50MB" in result["error"]
        drive_svc.permissions.assert_not_called()

    async def test_undersized_drive_image_still_shares_normally(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "small.png",
            "imageMediaMetadata": {"width": 100, "height": 100},
            "webContentLink": "https://drive.google.com/uc?id=file1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        result = await _resolve_image_source(drive_svc, "drive:file1", "folder1")
        assert result == {
            "uri": "https://drive.google.com/uc?id=file1",
            "file_id": "file1",
            "permission_id": "perm1",
        }

    async def test_oversized_drive_image_auto_downscale_creates_resized_copy(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "big.png",
            "parents": ["folder1"],
            "imageMediaMetadata": {"width": 6000, "height": 6000},
        }
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "resized1",
            "webContentLink": "https://drive.google.com/uc?id=resized1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm-resized"
        }

        png_bytes = _make_png_bytes(6000, 6000)

        class _FakeDownloader:
            def __init__(self, fh, request):
                fh.write(png_bytes)

            def next_chunk(self):
                return None, True

        with (
            patch("mcp_gee_sweet.tools.docs.images.MediaIoBaseDownload", _FakeDownloader),
            patch("mcp_gee_sweet.tools.docs.images.thread_http"),
        ):
            result = await _resolve_image_source(
                drive_svc, "drive:file1", "folder1", auto_downscale=True
            )

        assert result == {
            "uri": "https://drive.google.com/uc?id=resized1",
            "file_id": "resized1",
            "permission_id": "perm-resized",
            "created_in": "folder1",
            "downscaled": True,
        }
        create_kwargs = drive_svc.files.return_value.create.call_args.kwargs
        assert create_kwargs["body"]["name"] == "big.png (resized)"
        assert create_kwargs["body"]["parents"] == ["folder1"]

    async def test_oversized_local_image_fails_fast_without_upload(self, tmp_path):
        img = tmp_path / "big.png"
        img.write_bytes(_make_png_bytes(14609, 2434))
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, str(img), "folder1")
        assert "error" in result
        assert "35.6 megapixels" in result["error"]
        drive_svc.files.return_value.create.assert_not_called()

    async def test_oversized_by_bytes_local_image_fails_fast_without_upload(
        self, tmp_path, monkeypatch
    ):
        # #562: an image under the megapixel limit but over Google's byte-size limit.
        # A patched threshold stands in for Google's real 50MB ceiling so the fixture
        # can stay a small, ordinary PNG.
        monkeypatch.setattr(images_module, "MAX_INLINE_IMAGE_BYTES", 10)
        img = tmp_path / "big.png"
        img.write_bytes(_make_png_bytes(100, 100))
        drive_svc = MagicMock()
        result = await _resolve_image_source(drive_svc, str(img), "folder1")
        assert "error" in result
        assert "50MB" in result["error"]
        drive_svc.files.return_value.create.assert_not_called()

    async def test_oversized_local_image_auto_downscale_uploads_resized_bytes(self, tmp_path):
        img = tmp_path / "big.png"
        img.write_bytes(_make_png_bytes(6000, 6000))
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "resized2",
            "webContentLink": "https://drive.google.com/uc?id=resized2",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm-resized2"
        }
        result = await _resolve_image_source(drive_svc, str(img), "folder1", auto_downscale=True)
        assert result == {
            "uri": "https://drive.google.com/uc?id=resized2",
            "file_id": "resized2",
            "permission_id": "perm-resized2",
            "created_in": "folder1",
            "downscaled": True,
        }
        create_kwargs = drive_svc.files.return_value.create.call_args.kwargs
        assert create_kwargs["body"]["name"] == "big.png"


class TestCreateDocImages:
    """End-to-end coverage for #333's markdown-image path through create_doc."""

    def _make_services(self, doc_id="doc123"):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": doc_id,
            "name": "Test",
            "parents": ["folder1"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc, folder_id=None):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id=folder_id,
            drive_folder_cache=MagicMock(),
        )

    def _batchupdate_requests(self, docs_svc):
        return docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]

    async def test_https_image_embedded_inline(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](https://example.com/a.png)",
            content_format="markdown",
            ctx=ctx,
        )
        image_reqs = [r for r in self._batchupdate_requests(docs_svc) if "insertInlineImage" in r]
        assert len(image_reqs) == 1
        assert image_reqs[0]["insertInlineImage"]["uri"] == "https://example.com/a.png"
        # No upload/share needed for a public URL — nothing to revoke, so this
        # image contributes only "src" to its outcome entry.
        assert result["images"] == [{"src": "https://example.com/a.png"}]
        drive_svc.permissions.assert_not_called()

    async def test_drive_reference_image_shared_then_revoked_by_default(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1"
        }
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [{"src": "drive:file1", "fileId": "file1", "shared": False}]
        drive_svc.permissions.return_value.delete.assert_called_once_with(
            fileId="file1", permissionId="perm1", supportsAllDrives=True
        )

    async def test_drive_reference_already_link_shared_is_not_revoked(self):
        # PR #842 QA round 1 F1 (reproduced live): share_file had already made the
        # file anyoneWithLink; embedding it must not remove that link.
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "anyoneWithLink"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1",
            "permissionIds": ["owner1", "anyoneWithLink"],
        }
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {"src": "drive:file1", "fileId": "file1", "shared": True, "already_shared": True}
        ]
        drive_svc.permissions.return_value.delete.assert_not_called()

    async def test_auto_downscaled_local_image_reports_downscaled(self, tmp_path):
        # PR #842 QA round 1 F3 (reproduced live): insert_local_images reported
        # downscaled for the same file; create_doc dropped it.
        img = tmp_path / "big.png"
        img.write_bytes(_make_png_bytes(6000, 6000))
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.create.return_value.execute.side_effect = [
            {"id": "doc123", "name": "Test", "parents": ["folder1"], "webViewLink": "x"},
            {"id": "r1", "webContentLink": "https://drive.google.com/uc?id=r1"},
        ]
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        result = await _docs_tools["create_doc"](
            title="Doc",
            content=f"![Big]({img})",
            content_format="markdown",
            auto_downscale=True,
            ctx=ctx,
        )
        assert result["images"] == [
            {"src": str(img), "fileId": "r1", "shared": False, "downscaled": True}
        ]

    async def test_revoke_sharing_false_leaves_image_shared(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1"
        }
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            revoke_sharing=False,
            ctx=ctx,
        )
        assert result["images"] == [{"src": "drive:file1", "fileId": "file1", "shared": True}]
        drive_svc.permissions.return_value.delete.assert_not_called()

    async def test_revoke_failure_reported_without_failing_call(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1"
        }
        drive_svc.permissions.return_value.delete.return_value.execute.side_effect = RuntimeError(
            "revoke boom"
        )
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {
                "src": "drive:file1",
                "fileId": "file1",
                "shared": True,
                "revoke_error": "revoke boom",
            }
        ]

    def _shared_drive_image_services(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1"
        }
        return drive_svc, docs_svc

    def _assert_file1_revoked(self, drive_svc):
        drive_svc.permissions.return_value.delete.assert_called_once_with(
            fileId="file1", permissionId="perm1", supportsAllDrives=True
        )

    async def test_share_revoked_when_content_batch_update_raises(self):
        # #789: a non-image batchUpdate failure used to skip the revoke, leaving
        # the image anyone:reader with nothing reporting it. The failure now
        # comes back as an error result carrying the doc ID and image outcomes.
        drive_svc, docs_svc = self._shared_drive_image_services()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = (
            _other_403_error()
        )
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="Text\n\n![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["error"].startswith("doc edit failed: ")
        assert result["docId"] == "doc123"
        assert result["images"] == [{"src": "drive:file1", "fileId": "file1", "shared": False}]
        self._assert_file1_revoked(drive_svc)

    async def test_share_revoked_when_retry_after_image_drop_raises(self):
        # The first attempt names a bad image (a different, https one) and is
        # retried without it; the retry then fails for a non-image reason.
        drive_svc, docs_svc = self._shared_drive_image_services()
        ctx = self._ctx(drive_svc, docs_svc)
        bad_uri = "https://example.com/bad.png"
        content = f"![Bad]({bad_uri}) ![Alt](drive:file1)"
        fail_bad = self._fail_first_matching({bad_uri})
        calls = []

        def side_effect(documentId, body):
            calls.append(body["requests"])
            if len(calls) == 1:
                return fail_bad(documentId, body)
            m = MagicMock()
            m.execute.side_effect = _other_403_error()
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )
        assert len(calls) == 2
        assert result["error"].startswith("doc edit failed: ")
        outcomes = {o["src"]: o for o in result["images"]}
        # The image dropped before the failure keeps its own error (#789 F4).
        assert "There was a problem retrieving the image" in outcomes[bad_uri]["error"]
        assert outcomes["drive:file1"] == {"src": "drive:file1", "fileId": "file1", "shared": False}
        self._assert_file1_revoked(drive_svc)

    async def test_share_revoked_when_fill_tables_raises(self):
        drive_svc, docs_svc = self._shared_drive_image_services()
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(content_module, "fill_tables", side_effect=RuntimeError("fill boom")):
            result = await _docs_tools["create_doc"](
                title="Doc",
                content="![Alt](drive:file1)\n\n| a | b |\n|---|---|\n| 1 | 2 |",
                content_format="markdown",
                ctx=ctx,
            )
        assert result["error"] == "doc edit failed: fill boom"
        self._assert_file1_revoked(drive_svc)

    async def test_share_revoked_when_anchor_resolution_raises(self):
        drive_svc, docs_svc = self._shared_drive_image_services()
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(
            content_module, "_resolve_heading_anchors", side_effect=RuntimeError("anchor boom")
        ):
            result = await _docs_tools["create_doc"](
                title="Doc",
                content="# Intro\n\n![Alt](drive:file1)\n\n[back](#intro)",
                content_format="markdown",
                ctx=ctx,
            )
        assert result["error"] == "doc edit failed: anchor boom"
        self._assert_file1_revoked(drive_svc)

    async def test_failed_edit_without_images_returns_error_result(self):
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = RuntimeError(
            "edit boom"
        )
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        result = await _docs_tools["create_doc"](title="Doc", content="<p>Text</p>", ctx=ctx)
        assert result == {"error": "doc edit failed: edit boom", "docId": "doc123"}
        # The doc was created, so the folder listing changed either way.
        ctx.request_context.lifespan_context.drive_folder_cache.mark_dirty.assert_called_once_with(
            "folder1"
        )

    async def test_write_doc_content_failed_edit_returns_error_result(self):
        drive_svc, docs_svc = self._shared_drive_image_services()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": 2}]}
        }
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = RuntimeError(
            "edit boom"
        )
        ctx = _make_ctx(drive_service=drive_svc, docs_service=docs_svc, doc_cache=MagicMock())
        result = await _docs_tools["write_doc_content"](
            doc_id="doc9", content="![Alt](drive:file1)", content_format="markdown", ctx=ctx
        )
        assert result == {
            "error": "doc edit failed: edit boom",
            "docId": "doc9",
            "images": [{"src": "drive:file1", "fileId": "file1", "shared": False}],
        }
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_with("doc9")
        self._assert_file1_revoked(drive_svc)

    async def _create_doc_with_failing_edit(self, drive_svc, docs_svc, content, **kwargs):
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = RuntimeError(
            "edit boom"
        )
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        with patch.object(images_module, "logger") as mock_logger:
            result = await _docs_tools["create_doc"](
                title="Doc", content=content, content_format="markdown", ctx=ctx, **kwargs
            )
        assert result["error"] == "doc edit failed: edit boom"
        return mock_logger

    async def test_failed_edit_logs_pre_existing_drive_file_apart_from_created(self):
        # PR #877 QA round 1 F2: a drive: source is the caller's own file, never an
        # orphan this call created.
        drive_svc, docs_svc = self._shared_drive_image_services()
        mock_logger = await self._create_doc_with_failing_edit(
            drive_svc, docs_svc, "![Alt](drive:file1)"
        )
        # (doc, created by this call, pre-existing, still link-shared by this call)
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "none")

    async def test_failed_edit_logs_local_upload_as_created(self, tmp_path):
        img = tmp_path / "pixel.png"
        img.write_bytes(_make_png_bytes(2, 2))
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.create.return_value.execute.side_effect = [
            {"id": "doc123", "name": "Test", "parents": ["folder1"], "webViewLink": "x"},
            {"id": "up1", "webContentLink": "https://drive.google.com/uc?id=up1"},
        ]
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        mock_logger = await self._create_doc_with_failing_edit(
            drive_svc, docs_svc, f"![Pixel]({img})"
        )
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "up1", "none", "none")

    async def test_failed_edit_already_shared_file_not_logged_as_still_shared(self):
        # PR #877 QA round 1 F2: a link that predates the call isn't this call's leak.
        drive_svc, docs_svc = self._make_services()
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "anyoneWithLink"
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webContentLink": "https://drive.google.com/uc?id=file1",
            "permissionIds": ["owner1", "anyoneWithLink"],
        }
        mock_logger = await self._create_doc_with_failing_edit(
            drive_svc, docs_svc, "![Alt](drive:file1)"
        )
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "none")
        drive_svc.permissions.return_value.delete.assert_not_called()

    async def test_failed_edit_with_revoke_sharing_false_keeps_share_and_logs_it(self):
        drive_svc, docs_svc = self._shared_drive_image_services()
        mock_logger = await self._create_doc_with_failing_edit(
            drive_svc, docs_svc, "![Alt](drive:file1)", revoke_sharing=False
        )
        drive_svc.permissions.return_value.delete.assert_not_called()
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "file1")

    async def test_failed_edit_without_shared_images_logs_nothing(self):
        drive_svc, docs_svc = self._make_services()
        mock_logger = await self._create_doc_with_failing_edit(
            drive_svc, docs_svc, "![Alt](https://example.com/a.png)"
        )
        mock_logger.warning.assert_not_called()
        drive_svc.permissions.assert_not_called()

    @staticmethod
    def _blocking(started: threading.Event, release: threading.Event, value):
        def execute(**kwargs):
            started.set()
            release.wait(5)
            return value

        return execute

    async def _cancel_create_doc_once_started(self, ctx, started, release):
        """Run create_doc in an anyio task group (mcp cancels a request through an
        anyio cancel scope), cancel it once `started` fires, then let the blocked
        worker thread finish."""
        async with anyio.create_task_group() as tg:
            tg.start_soon(
                partial(
                    _docs_tools["create_doc"],
                    title="Doc",
                    content="![Alt](drive:file1)",
                    content_format="markdown",
                    ctx=ctx,
                )
            )
            await anyio.to_thread.run_sync(started.wait, 5)
            tg.cancel_scope.cancel()
            release.set()

    async def test_share_revoked_when_cancelled_mid_edit(self):
        # PR #877 QA round 1 F1: the revoke is shielded, so a cancellation doesn't
        # also cancel the revoke it's waiting on, and the warning still fires.
        drive_svc, docs_svc = self._shared_drive_image_services()
        started, release = threading.Event(), threading.Event()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = (
            self._blocking(started, release, {})
        )
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(images_module, "logger") as mock_logger:
            await self._cancel_create_doc_once_started(ctx, started, release)
        self._assert_file1_revoked(drive_svc)
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "none")

    async def test_share_revoked_when_cancelled_mid_share(self):
        # PR #877 QA round 1 F1: cancelled while the share is being granted, the
        # resolution still finishes (shielded) so the new permission is recorded
        # and revoked instead of being lost with the cancelled gather.
        drive_svc, docs_svc = self._shared_drive_image_services()
        started, release = threading.Event(), threading.Event()
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = self._blocking(
            started, release, {"id": "perm1"}
        )
        ctx = self._ctx(drive_svc, docs_svc)
        await self._cancel_create_doc_once_started(ctx, started, release)
        self._assert_file1_revoked(drive_svc)
        # #904: the cancellation lands before the content batchUpdate is handed to
        # a worker thread that could no longer be stopped.
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_cancelled_mid_edit_marks_doc_dirty_after_edit_lands(self):
        # #907: the cancelled edit's worker thread still commits after the
        # cancellation unwinds, so the doc is marked dirty again once it does,
        # not only on the cancel path before it.
        drive_svc, docs_svc = self._shared_drive_image_services()
        started, release, landed = threading.Event(), threading.Event(), []

        def execute(**kwargs):
            started.set()
            release.wait(5)
            landed.append(True)
            return {}

        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = execute
        ctx = self._ctx(drive_svc, docs_svc)
        doc_cache = ctx.request_context.lifespan_context.doc_cache
        dirty_after_landing = []
        doc_cache.mark_dirty.side_effect = lambda doc_id: dirty_after_landing.append(
            (doc_id, bool(landed))
        )
        async with anyio.create_task_group() as tg:
            tg.start_soon(
                partial(
                    _docs_tools["create_doc"],
                    title="Doc",
                    content="![Alt](drive:file1)",
                    content_format="markdown",
                    ctx=ctx,
                )
            )
            await anyio.to_thread.run_sync(started.wait, 5)
            tg.cancel_scope.cancel()
        assert dirty_after_landing == [("doc123", False)]
        release.set()
        with anyio.fail_after(2):
            while ("doc123", True) not in dirty_after_landing:
                await anyio.sleep(0.01)

    async def test_cancelled_create_doc_still_marks_target_folder_dirty(self):
        # PR #1029 QA round 1: the doc exists in the folder from the create on, so
        # a cancellation out of the content step still changes its listing.
        drive_svc, docs_svc = self._shared_drive_image_services()
        started, release = threading.Event(), threading.Event()
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = self._blocking(
            started, release, {"id": "perm1"}
        )
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        await self._cancel_create_doc_once_started(ctx, started, release)
        ctx.request_context.lifespan_context.drive_folder_cache.mark_dirty.assert_called_with(
            "folder1"
        )

    @pytest.mark.parametrize("tool_name", ["create_doc", "create_doc_from_file"])
    async def test_cancelled_mid_create_marks_folder_dirty_after_create_lands(
        self, tmp_path, tool_name
    ):
        # PR #1029 QA round 2: the create's worker thread can't be stopped, so the
        # Doc lands in the folder after the cancellation unwinds, past the
        # post-create mark_dirty. The folder is marked dirty once it lands.
        drive_svc, docs_svc = self._make_services()
        started, release, landed = threading.Event(), threading.Event(), []

        def create(**kwargs):
            started.set()
            release.wait(5)
            landed.append(True)
            return {"id": "doc123", "name": "Doc", "parents": ["folder1"], "webViewLink": "x"}

        drive_svc.files.return_value.create.return_value.execute.side_effect = create
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        dirty_after_landing = []
        ctx.request_context.lifespan_context.drive_folder_cache.mark_dirty.side_effect = (
            lambda folder_id: dirty_after_landing.append((folder_id, bool(landed)))
        )
        if tool_name == "create_doc":
            call = partial(_docs_tools["create_doc"], title="Doc", content="Text", ctx=ctx)
        else:
            source = tmp_path / "doc.md"
            source.write_text("Text\n")
            call = partial(_docs_tools["create_doc_from_file"], local_path=str(source), ctx=ctx)
        async with anyio.create_task_group() as tg:
            tg.start_soon(call)
            await anyio.to_thread.run_sync(started.wait, 5)
            tg.cancel_scope.cancel()
        # #1030: the cancel path marks it too, before the create lands.
        assert dirty_after_landing == [("folder1", False)]
        release.set()
        with anyio.fail_after(2):
            while ("folder1", True) not in dirty_after_landing:
                await anyio.sleep(0.01)

    async def test_cancelled_mid_revoke_after_successful_edit_is_logged(self):
        # #908: a cancellation that arrives during the success path's shielded
        # revoke used to be absorbed by the shield with nothing logged.
        drive_svc, docs_svc = self._shared_drive_image_services()
        started, release = threading.Event(), threading.Event()
        drive_svc.permissions.return_value.delete.return_value.execute.side_effect = self._blocking(
            started, release, {}
        )
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(images_module, "logger") as mock_logger:
            await self._cancel_create_doc_once_started(ctx, started, release)
        self._assert_file1_revoked(drive_svc)
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "none")

    async def test_resized_drive_copy_marks_its_own_folder_dirty(self):
        # #666: a drive: source's resized copy lands next to the original, not in
        # the doc's folder, so that folder's listing changed too.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "big.png",
            "parents": ["origfolder"],
            "imageMediaMetadata": {"width": 6000, "height": 6000},
        }
        drive_svc.files.return_value.create.return_value.execute.side_effect = [
            {"id": "doc123", "name": "Test", "parents": ["folder1"], "webViewLink": "x"},
            {"id": "resized1", "webContentLink": "https://drive.google.com/uc?id=resized1"},
        ]
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        png_bytes = _make_png_bytes(6000, 6000)

        class _FakeDownloader:
            def __init__(self, fh, request):
                fh.write(png_bytes)

            def next_chunk(self):
                return None, True

        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        with (
            patch("mcp_gee_sweet.tools.docs.images.MediaIoBaseDownload", _FakeDownloader),
            patch("mcp_gee_sweet.tools.docs.images.thread_http"),
        ):
            result = await _docs_tools["create_doc"](
                title="Doc",
                content="![Big](drive:orig1)",
                content_format="markdown",
                auto_downscale=True,
                ctx=ctx,
            )
        assert result["images"][0]["fileId"] == "resized1"
        folder_cache = ctx.request_context.lifespan_context.drive_folder_cache
        dirtied = {c.args[0] for c in folder_cache.mark_dirty.call_args_list}
        assert dirtied == {"origfolder", "folder1"}

    async def test_unresolvable_image_reported_as_error_doc_still_created(self, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        missing = str(tmp_path / "missing.png")
        result = await _docs_tools["create_doc"](
            title="Doc",
            content=f"Before\n\n![Alt]({missing})\n\nAfter",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {"src": missing, "error": f'No file found at "{missing}"', "fallback_text": "Alt"}
        ]
        # The image itself never made it into the doc — no insertInlineImage request —
        # but the surrounding text still went through, and its alt text stands in for
        # it (#1099).
        image_reqs = [r for r in self._batchupdate_requests(docs_svc) if "insertInlineImage" in r]
        assert image_reqs == []
        texts = [
            r["insertText"]["text"]
            for r in self._batchupdate_requests(docs_svc)
            if "insertText" in r
        ]
        assert "Before" in texts[0]
        assert "After" in texts[0]
        assert texts[1:] == ["Alt"]

    async def test_sharing_failure_image_outcome_still_carries_file_id(self, tmp_path):
        # A local-upload source: the file was freshly created by this call, so
        # _resolve_image_source surfaces file_id alongside its sharing-step error
        # (#649) and the outcome-list assembly loop must not drop it (it
        # previously only copied result["error"], discarding any other key).
        # A "drive:" source is deliberately NOT used here — that path no longer
        # carries file_id on failure (PR #652 QA round 1, finding 2); see
        # test_drive_source_sharing_failure_omits_file_id below.
        img = tmp_path / "pic.png"
        img.write_bytes(b"fake")
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.list.return_value.execute.return_value = {"files": []}
        drive_svc.files.return_value.create.return_value.execute.side_effect = [
            {"id": "doc123", "name": "Test", "parents": ["folder1"], "webViewLink": "x"},
            {
                "id": "uploaded1",
                "name": "pic.png",
                "webViewLink": "y",
                "webContentLink": "https://drive.google.com/uc?id=uploaded1",
            },
        ]
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        ctx = self._ctx(drive_svc, docs_svc, folder_id="folder1")
        result = await _docs_tools["create_doc"](
            title="Doc",
            content=f"![Alt]({img})",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {
                "src": str(img),
                "fileId": "uploaded1",
                "error": "sharing failed for Drive file 'uploaded1': boom",
                "fallback_text": "Alt",
            }
        ]
        image_reqs = [r for r in self._batchupdate_requests(docs_svc) if "insertInlineImage" in r]
        assert image_reqs == []

    async def test_drive_source_viewer_of_public_file_is_already_shared(self):
        # #1680 (PR #1889 QA round 1, checked live): a viewer's files.get returns no
        # permissionIds and canShare false, and Drive accepts its create of the
        # file's existing anyone grant as a no-op returning "anyoneWithLink". The
        # entry used to read shared with a revoke_error, from trying to revoke the
        # owner's link; it's already_shared, and nothing is revoked.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "file1",
            "webContentLink": "https://drive.google.com/uc?id=file1",
            "capabilities": {"canShare": False},
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "anyoneWithLink"
        }
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {"src": "drive:file1", "fileId": "file1", "shared": True, "already_shared": True}
        ]
        drive_svc.permissions.return_value.delete.assert_not_called()
        get_kwargs = drive_svc.files.return_value.get.call_args.kwargs
        assert "capabilities/canShare" in get_kwargs["fields"]

    async def test_drive_source_sharing_failure_omits_file_id(self):
        # Counterpart to the local-upload case above: a "drive:" source's sharing
        # failure must NOT surface file_id in the image outcome — that file is
        # the caller's own pre-existing artifact, and a caller with orphan-reclaim
        # logic keyed on "fileId in a failed outcome" could delete it (PR #652 QA
        # round 1, finding 2).
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "name": "file1",
            "webContentLink": "https://drive.google.com/uc?id=file1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc",
            content="![Alt](drive:file1)",
            content_format="markdown",
            ctx=ctx,
        )
        assert result["images"] == [
            {
                "src": "drive:file1",
                "error": "sharing failed for Drive file 'file1': boom",
                "fallback_text": "Alt",
            }
        ]
        image_reqs = [r for r in self._batchupdate_requests(docs_svc) if "insertInlineImage" in r]
        assert image_reqs == []

    async def test_no_images_omits_images_key(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](title="Doc", content="<p>plain</p>", ctx=ctx)
        assert "images" not in result

    # #1073: a one-row, two-cell table after a "x" paragraph, as documents().get()
    # returns it once phase 1 has inserted the table shell.
    _CELL_IMAGE_HTML = (
        '<p>x</p><table><tr><td>Logo</td><td><img src="{uri}"> after</td></tr></table>'
    )
    _CELL_IMAGE_LIVE_DOC: ClassVar[dict] = {
        "body": {
            "content": [
                {
                    "startIndex": 1,
                    "endIndex": 3,
                    "paragraph": {"elements": [{"textRun": {"content": "x\n"}}]},
                },
                {
                    "startIndex": 3,
                    "table": {
                        "tableRows": [
                            {
                                "tableCells": [
                                    {"startIndex": 5, "content": [{"startIndex": 6}]},
                                    {"startIndex": 8, "content": [{"startIndex": 9}]},
                                ]
                            }
                        ]
                    },
                },
            ]
        }
    }

    def _fill_batches(self, docs_svc) -> list[list[dict]]:
        return [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
            if any(
                r.get("insertText", {}).get("text") == "Logo" for r in c.kwargs["body"]["requests"]
            )
        ]

    async def test_table_cell_image_embedded_in_its_cell(self):
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            self._CELL_IMAGE_LIVE_DOC
        )
        uri = "https://example.com/cell.png"
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc", content=self._CELL_IMAGE_HTML.format(uri=uri), ctx=ctx
        )
        assert result["images"] == [{"src": uri}]
        [fill] = self._fill_batches(docs_svc)
        inserts = [r["insertInlineImage"] for r in fill if "insertInlineImage" in r]
        # The second cell's paragraph starts at 9; the image goes before " after".
        assert inserts == [{"uri": uri, "location": {"index": 9}}]
        assert {"insertText": {"location": {"index": 9}, "text": " after"}} in fill

    async def test_unfetchable_table_cell_image_dropped_and_reported(self):
        # One bad cell image must not lose the whole table fill: the batch is
        # retried without it, and the image's own entry says why.
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            self._CELL_IMAGE_LIVE_DOC
        )
        bad_uri = "https://example.com/bad.png"
        docs_svc.documents.return_value.batchUpdate.side_effect = self._fail_first_matching(
            {bad_uri}
        )
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc", content=self._CELL_IMAGE_HTML.format(uri=bad_uri), ctx=ctx
        )
        assert "error" not in result
        [entry] = result["images"]
        assert "doc edit failed" in entry["error"]
        assert "There was a problem retrieving the image" in entry["error"]
        failed, retry = self._fill_batches(docs_svc)
        assert retry == [r for r in failed if "insertInlineImage" not in r]
        assert any("insertText" in r for r in retry)

    async def test_partial_split_then_other_failure_reports_unplaced_cell_images(self):
        # PR #1215 QA round 2: after a split, the head of the fill batch has landed; if
        # the rest then fails for a non-image reason, an image in it must not read as
        # embedded in the DocEditError's outcome list.
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            self._CELL_IMAGE_LIVE_DOC
        )
        good, bad_b, bad_c = (f"https://example.com/{n}.png" for n in ("a", "b", "c"))
        html = (
            f'<p>x</p><table><tr><td><img src="{good}">Logo<img src="{bad_b}"></td>'
            f'<td><img src="{bad_c}"> after</td></tr></table>'
        )

        def batchupdate_side_effect(documentId, body):
            m = MagicMock()
            uris = [r.get("insertInlineImage", {}).get("uri") for r in body["requests"]]
            bad_index = next((i for i, u in enumerate(uris) if u in (bad_b, bad_c)), None)
            if bad_index is not None:
                m.execute.side_effect = self._insert_image_http_error(bad_index)
            elif [u for u in uris if u] == [good]:
                # The tail left after the split (bad_b's fallback text, then the good
                # image): a server error, not an image one.
                resp = MagicMock()
                resp.status = 500
                m.execute.side_effect = HttpError(resp=resp, content=b"{}", uri="x")
            else:
                m.execute.return_value = {}
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = batchupdate_side_effect
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](title="Doc", content=html, ctx=ctx)

        assert "error" in result
        outcomes = {o["src"]: o for o in result["images"]}
        assert outcomes[good]["error"] == ("not embedded: the doc edit failed before it was placed")
        assert outcomes[bad_b]["error"].startswith("doc edit failed:")
        assert outcomes[bad_c]["error"].startswith("doc edit failed:")
        # #1099: bad_c's fallback text went out in the head, which landed; bad_b's
        # was in the failed tail, so it isn't reported as shown.
        assert outcomes[bad_c]["fallback_text"] == "c.png"
        assert "fallback_text" not in outcomes[bad_b]

    async def test_body_batch_failure_reports_cell_images_as_unplaced(self):
        # PR #1215 QA round 3: a failure before the fill (here the phase-1 batch, which
        # inserts the table shell) must not leave cell images reading as embedded.
        drive_svc, docs_svc = self._make_services()
        uri = "https://example.com/cell.png"

        def batchupdate_side_effect(documentId, body):
            m = MagicMock()
            if any("insertTable" in r for r in body["requests"]):
                resp = MagicMock()
                resp.status = 500
                m.execute.side_effect = HttpError(resp=resp, content=b"{}", uri="x")
            else:
                m.execute.return_value = {}
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = batchupdate_side_effect
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc", content=self._CELL_IMAGE_HTML.format(uri=uri), ctx=ctx
        )
        assert "error" in result
        assert result["images"] == [
            {"src": uri, "error": "not embedded: the doc edit failed before it was placed"}
        ]

    async def test_cell_image_the_fill_never_placed_is_reported(self):
        # PR #1215 QA round 1: a resolved cell image whose cell the fill can't locate
        # gets no insert, and must not read as embedded.
        drive_svc, docs_svc = self._make_services()
        live_doc = json.loads(json.dumps(self._CELL_IMAGE_LIVE_DOC))
        live_doc["body"]["content"][1]["table"]["tableRows"][0]["tableCells"][1]["content"] = []
        docs_svc.documents.return_value.get.return_value.execute.return_value = live_doc
        uri = "https://example.com/cell.png"
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc"](
            title="Doc", content=self._CELL_IMAGE_HTML.format(uri=uri), ctx=ctx
        )
        assert result["images"] == [
            {"src": uri, "error": "not embedded: its table cell wasn't found in the document"}
        ]

    def _insert_image_http_error(self, index: int) -> HttpError:
        resp = MagicMock()
        resp.status = 400
        message = (
            f"Invalid requests[{index}].insertInlineImage: There was a problem "
            "retrieving the image. The provided image should be publicly "
            "accessible, within size limit, and in supported formats."
        )
        content = json.dumps({"error": {"code": 400, "message": message}}).encode()
        return HttpError(
            resp=resp, content=content, uri="https://docs.googleapis.com/v1/documents/x:batchUpdate"
        )

    async def test_one_bad_image_url_does_not_fail_the_whole_document(self):
        # #333 live regression (TC-DOC102 Case 8, confirmed against the real Docs
        # API): a single unfetchable image URI made the Docs API reject the
        # *entire* batchUpdate — text, tables, and every other image in the same
        # call — since a rejected batch executes nothing. Google's own error
        # names the failing request's index directly, so the fix retries with
        # that exact request stripped rather than needing to recompute anything.
        drive_svc, docs_svc = self._make_services()
        good_uri = "https://example.com/good.png"
        bad_uri = "https://example.com/bad.png"
        content = f"Before\n\n![Good]({good_uri})\n\n![Bad]({bad_uri})\n\nAfter"
        # Two insertInlineImage requests are queued (good first in doc order —
        # see the fixture text — so the bad one is request index 1 among them,
        # but its actual index within the full combined request list is
        # whatever ast_to_requests produced; find it dynamically below instead
        # of hand-computing it, since that's exactly the kind of position
        # bookkeeping this fix is designed not to need).
        first_call_requests = []

        def batchupdate_side_effect(documentId, body):
            nonlocal first_call_requests
            m = MagicMock()
            if not first_call_requests:
                first_call_requests = body["requests"]
                bad_index = next(
                    i
                    for i, r in enumerate(body["requests"])
                    if r.get("insertInlineImage", {}).get("uri") == bad_uri
                )
                m.execute.side_effect = self._insert_image_http_error(bad_index)
            else:
                m.execute.return_value = {}
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = batchupdate_side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )

        outcomes = {o["src"]: o for o in result["images"]}
        assert "error" not in outcomes[good_uri]
        assert "error" in outcomes[bad_uri]
        assert "doc edit failed" in outcomes[bad_uri]["error"]

        # #510: the caller-facing error comes from the API's own message, minus
        # the internal "Invalid requests[N]." lead-in and HttpError's display
        # wrapper.
        assert "requests[" not in outcomes[bad_uri]["error"]
        assert "<HttpError" not in outcomes[bad_uri]["error"]
        assert "There was a problem retrieving the image" in outcomes[bad_uri]["error"]

        # #510 QA round 1: K=1 stays two atomic calls — the retry is the whole
        # remaining list with only the bad image removed, never a split.
        calls = [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]
        assert len(calls) == 2
        full, retry = calls
        assert retry == [r for r in full if r.get("insertInlineImage", {}).get("uri") != bad_uri]

    def _fail_first_matching(self, bad_uris: set[str]):
        """batchUpdate side effect: fail on the first request (in list order) whose
        image uri is in bad_uris, mirroring the live API naming only one per
        error; succeed otherwise."""

        def side_effect(documentId, body):
            m = MagicMock()
            bad_index = next(
                (
                    i
                    for i, r in enumerate(body["requests"])
                    if r.get("insertInlineImage", {}).get("uri") in bad_uris
                ),
                None,
            )
            if bad_index is None:
                m.execute.return_value = {}
            else:
                m.execute.side_effect = self._insert_image_http_error(bad_index)
            return m

        return side_effect

    async def test_multiple_bad_images_retry_only_the_insert_tail(self):
        # #510: Google names only the first failing image per error (confirmed
        # live), so K bad images need K retries. The first retry is still one
        # atomic whole-list call; from the second bad image on, the text/style
        # prefix is committed once and only the positional-insert tail is retried.
        drive_svc, docs_svc = self._make_services()
        good_uri = "https://example.com/good.png"
        bad_uris = {
            "https://example.com/bad1.png",
            "https://example.com/bad2.png",
            "https://example.com/bad3.png",
        }
        content = (
            "Before\n\n![Bad1](https://example.com/bad1.png)\n\n![Good](https://example.com/good.png)"
            "\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n![Bad2](https://example.com/bad2.png)"
            "\n\nMiddle\n\n![Bad3](https://example.com/bad3.png)\n\nAfter"
        )
        docs_svc.documents.return_value.batchUpdate.side_effect = self._fail_first_matching(
            bad_uris
        )
        ctx = self._ctx(drive_svc, docs_svc)

        # fill_tables (the table's cell-fill pass) isn't under test here.
        with patch.object(content_module, "fill_tables"):
            result = await _docs_tools["create_doc"](
                title="Doc", content=content, content_format="markdown", ctx=ctx
            )

        outcomes = {o["src"]: o for o in result["images"]}
        assert "error" not in outcomes[good_uri]
        assert all("doc edit failed" in outcomes[uri]["error"] for uri in bad_uris)
        # #1099: each bad image's alt text stands in for it.
        assert {outcomes[uri]["fallback_text"] for uri in bad_uris} == {"Bad1", "Bad2", "Bad3"}

        # Snapshots: the retry loop edits the list it sent in place.
        calls = [
            list(c.kwargs["body"]["requests"])
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]
        # full (fails bad #1), whole-list retry (fails bad #2), prefix commit,
        # tail (fails bad #3), tail (succeeds).
        _full, retry, prefix, *tail_attempts = calls
        assert len(tail_attempts) == 2
        assert any("insertText" in r for r in retry)
        assert not any("insertInlineImage" in r or "insertTable" in r for r in prefix)
        fallback_texts = {"Bad1", "Bad2", "Bad3"}
        for attempt in tail_attempts:
            # Each insertTable is followed by its placeholder's delete (#1097), and
            # each fallback text by its link request.
            assert all(
                "insertInlineImage" in r
                or "insertTable" in r
                or ("deleteContentRange" in r and "insertTable" in attempt[i - 1])
                or r.get("insertText", {}).get("text") in fallback_texts
                or (r.get("updateTextStyle") is not None and "insertInlineImage" in attempt[i - 1])
                or (
                    r.get("updateTextStyle") is not None
                    and attempt[i - 1].get("insertText", {}).get("text") in fallback_texts
                )
                for i, r in enumerate(attempt)
            )
        final_tail = tail_attempts[-1]
        assert [r["insertInlineImage"]["uri"] for r in final_tail if "insertInlineImage" in r] == [
            good_uri
        ]
        assert any("insertTable" in r for r in final_tail)
        assert sorted(
            r["insertText"]["text"]
            for r in final_tail
            if r.get("insertText", {}).get("text") in fallback_texts
        ) == ["Bad1", "Bad2", "Bad3"]

    @staticmethod
    def _image_link_ranges(requests: list[dict]) -> list[dict]:
        return [
            r["updateTextStyle"]["range"]
            for r in requests
            if r.get("updateTextStyle", {})
            .get("textStyle", {})
            .get("link", {})
            .get("url", "")
            .startswith("https://link/")
        ]

    async def test_bad_linked_image_link_moves_to_its_fallback_text(self):
        # #977: left behind, a dropped image's link request would link whatever
        # character now sits at the image's position. #1099: the image's alt text
        # takes its place, carrying the link over the text's whole range.
        drive_svc, docs_svc = self._make_services()
        bad_uri = "https://example.com/bad.png"
        content = (
            f"Before [![Bad]({bad_uri})](https://link/bad) and "
            "[![Good](https://example.com/good.png)](https://link/good) after"
        )
        # The retry pops from the same list it sent, so snapshot each call.
        sent: list[list[dict]] = []
        fail = self._fail_first_matching({bad_uri})

        def side_effect(documentId, body):
            sent.append(list(body["requests"]))
            return fail(documentId, body)

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )

        bad_entry = {o["src"]: o for o in result["images"]}[bad_uri]
        assert "error" in bad_entry
        assert bad_entry["fallback_text"] == "Bad"
        full, retry = sent
        assert len(self._image_link_ranges(full)) == 2
        bad_index = next(
            i for i, r in enumerate(full) if r.get("insertInlineImage", {}).get("uri") == bad_uri
        )
        bad_position = full[bad_index]["insertInlineImage"]["location"]["index"]
        fallback = [
            {"insertText": {"location": {"index": bad_position}, "text": "Bad"}},
            {
                "updateTextStyle": {
                    "range": {"startIndex": bad_position, "endIndex": bad_position + 3},
                    "textStyle": {"link": {"url": "https://link/bad"}},
                    "fields": _LINKED_IMAGE_TEXT_STYLE_FIELDS,
                }
            },
        ]
        assert retry == full[:bad_index] + fallback + full[bad_index + 2 :]
        good = next(r for r in retry if "insertInlineImage" in r)
        index = good["insertInlineImage"]["location"]["index"]
        assert sorted(self._image_link_ranges(retry), key=lambda r: r["startIndex"]) == sorted(
            [
                {"startIndex": index, "endIndex": index + 1},
                {"startIndex": bad_position, "endIndex": bad_position + 3},
            ],
            key=lambda r: r["startIndex"],
        )

    async def test_bad_bold_list_item_image_moves_its_guarded_style_to_the_fallback(self):
        # #1475: a bold image that is a list item's whole text is styled behind a
        # marker guard. When Google can't fetch it, the guard and the style request go
        # with the insert, and the fallback text brings its own guarded style request.
        drive_svc, docs_svc = self._make_services()
        bad_uri = "https://example.com/bad.png"
        content = f"- **![Bad]({bad_uri})**\n- two"
        sent: list[list[dict]] = []
        fail = self._fail_first_matching({bad_uri})

        def side_effect(documentId, body):
            sent.append(list(body["requests"]))
            return fail(documentId, body)

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )

        assert result["images"][0]["fallback_text"] == "Bad"
        full, retry = sent
        bad_index = next(i for i, r in enumerate(full) if "insertInlineImage" in r)
        p = full[bad_index]["insertInlineImage"]["location"]["index"]
        assert full[bad_index + 1] == {"insertText": {"location": {"index": p + 1}, "text": "​"}}
        fallback = [
            {"insertText": {"location": {"index": p}, "text": "Bad"}},
            {"insertText": {"location": {"index": p + 3}, "text": "​"}},
            {
                "updateTextStyle": {
                    "range": {"startIndex": p, "endIndex": p + 3},
                    "textStyle": {"bold": True},
                    "fields": _IMAGE_TEXT_STYLE_FIELDS,
                }
            },
            {"deleteContentRange": {"range": {"startIndex": p + 3, "endIndex": p + 4}}},
        ]
        assert retry == full[:bad_index] + fallback + full[bad_index + 4 :]

    async def test_multiple_bad_linked_images_still_retry_only_the_insert_tail(self):
        # #977 + #510: link requests ride inside the positional-insert tail, so
        # the K>=2 split still finds every image there instead of falling back
        # to whole-list retries.
        drive_svc, docs_svc = self._make_services()
        bad_uris = {"https://example.com/bad1.png", "https://example.com/bad2.png"}
        content = (
            "Before\n\n[![Bad1](https://example.com/bad1.png)](https://link/1)\n\n"
            "[![Good](https://example.com/good.png)](https://link/good)\n\n"
            "[![Bad2](https://example.com/bad2.png)](https://link/2)\n\nAfter"
        )
        docs_svc.documents.return_value.batchUpdate.side_effect = self._fail_first_matching(
            bad_uris
        )
        ctx = self._ctx(drive_svc, docs_svc)

        await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )

        _full, _retry, prefix, tail = [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]
        assert not any("insertInlineImage" in r for r in prefix)
        assert self._image_link_ranges(prefix) == []
        assert [r["insertInlineImage"]["uri"] for r in tail if "insertInlineImage" in r] == [
            "https://example.com/good.png"
        ]
        # Descending positions: Bad2's fallback text, the good image, Bad1's fallback
        # text (#1099), each followed by its own link request.
        assert [
            r.get("insertText", {}).get("text") or r.get("insertInlineImage", {}).get("uri")
            for r in tail[::2]
        ] == ["Bad2", "https://example.com/good.png", "Bad1"]
        assert [r["updateTextStyle"]["textStyle"]["link"]["url"] for r in tail[1::2]] == [
            "https://link/2",
            "https://link/good",
            "https://link/1",
        ]
        index = tail[2]["insertInlineImage"]["location"]["index"]
        assert tail[3]["updateTextStyle"]["range"] == {"startIndex": index, "endIndex": index + 1}

    @staticmethod
    def _server_error() -> HttpError:
        return HttpError(resp=MagicMock(status=500), content=b'{"error": {"message": "x"}}')

    async def test_non_image_error_on_single_retry_propagates_with_nothing_committed(self):
        # #510 QA round 1: with one bad image the retry is atomic, so a
        # non-image failure there raises before anything reaches the doc.
        drive_svc, docs_svc = self._make_services()
        bad_uri = "https://example.com/bad.png"
        content = f"Before\n\n![Bad]({bad_uri})\n\nAfter"
        fail_bad = self._fail_first_matching({bad_uri})
        calls = []

        def side_effect(documentId, body):
            calls.append(body["requests"])
            if len(calls) == 1:
                return fail_bad(documentId, body)
            m = MagicMock()
            m.execute.side_effect = self._server_error()
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )
        assert result["error"].startswith("doc edit failed: ")
        assert len(calls) == 2
        # The failed retry still carried the text: no call ever sent it alone.
        assert any("insertText" in r for r in calls[1])

    async def test_non_image_error_after_prefix_commit_propagates(self):
        # The documented K>=2 partial-write window: once the prefix is committed,
        # a non-image tail failure must still surface, not loop or be swallowed.
        # PR #877 QA round 1 F5: the shared drive: image's share is still revoked
        # and the warning still fires on this path.
        drive_svc, docs_svc = self._shared_drive_image_services()
        bad_uris = {"https://example.com/bad1.png", "https://example.com/bad2.png"}
        content = (
            "Before\n\n![Bad1](https://example.com/bad1.png)\n\n"
            "![Good](drive:file1)\n\n![Bad2](https://example.com/bad2.png)"
        )
        fail_bad = self._fail_first_matching(bad_uris)
        calls = []

        def side_effect(documentId, body):
            calls.append(body["requests"])
            if len(calls) <= 3:  # full, whole-list retry, prefix commit
                return fail_bad(documentId, body)
            m = MagicMock()
            m.execute.side_effect = self._server_error()
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        with patch.object(images_module, "logger") as mock_logger:
            result = await _docs_tools["create_doc"](
                title="Doc", content=content, content_format="markdown", ctx=ctx
            )
        assert result["error"].startswith("doc edit failed: ")
        assert len(calls) == 4
        assert not any("insertInlineImage" in r for r in calls[2])
        outcomes = {o["src"]: o for o in result["images"]}
        assert all("doc edit failed" in outcomes[uri]["error"] for uri in bad_uris)
        assert outcomes["drive:file1"] == {"src": "drive:file1", "fileId": "file1", "shared": False}
        self._assert_file1_revoked(drive_svc)
        assert mock_logger.warning.call_args.args[1:] == ("doc123", "none", "file1", "none")

    async def test_image_outside_insert_tail_falls_back_to_whole_list_retries(self):
        # #510 QA round 1: the tail boundary is inferred from request kinds. If
        # ast_to_requests ever emitted something after its positional-insert pass,
        # the scan would find no tail — the retry must degrade to the old
        # whole-list behavior instead of committing an image-bearing prefix.
        drive_svc, docs_svc = self._make_services()
        bad_uris = {"https://example.com/bad1.png", "https://example.com/bad2.png"}
        good_uri = "https://example.com/good.png"
        content = (
            f"Before\n\n![Bad1](https://example.com/bad1.png)\n\n![Good]({good_uri})"
            "\n\n![Bad2](https://example.com/bad2.png)"
        )
        trailing = {"updateDocumentStyle": {"documentStyle": {}, "fields": "marginTop"}}
        real_ast_to_requests = content_module.ast_to_requests

        def with_trailing_request(*args, **kwargs):
            requests, tables = real_ast_to_requests(*args, **kwargs)
            return [*requests, trailing], tables

        docs_svc.documents.return_value.batchUpdate.side_effect = self._fail_first_matching(
            bad_uris
        )
        ctx = self._ctx(drive_svc, docs_svc)

        with patch.object(content_module, "ast_to_requests", with_trailing_request):
            result = await _docs_tools["create_doc"](
                title="Doc", content=content, content_format="markdown", ctx=ctx
            )

        outcomes = {o["src"]: o for o in result["images"]}
        assert "error" not in outcomes[good_uri]
        calls = [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]
        # full, retry (fails bad #2), retry (succeeds) — every call is the whole list.
        assert len(calls) == 3
        assert all(any("insertText" in r for r in call) for call in calls)
        assert calls[-1][-1] == trailing

    async def test_oversized_uri_image_error_is_rewritten(self):
        # A bare http(s) image source can't be pre-validated (#400's scope boundary
        # — see docs/decisions/decision-pillow-image-dependency.md): this is its only
        # chance to learn the size-limit cause, via the same retry-and-rewrite path
        # test_one_bad_image_url_does_not_fail_the_whole_document exercises above.
        drive_svc, docs_svc = self._make_services()
        uri = "https://example.com/huge.png"

        def batchupdate_side_effect(documentId, body):
            m = MagicMock()
            bad_index = next(
                (
                    i
                    for i, r in enumerate(body["requests"])
                    if r.get("insertInlineImage", {}).get("uri") == uri
                ),
                None,
            )
            if bad_index is None:
                # A batchUpdate call unrelated to the image request (e.g. bullet
                # handling for an unrelated part of the content pipeline) —
                # succeed normally, same as the real API would.
                m.execute.return_value = {}
                return m
            resp = MagicMock()
            resp.status = 400
            message = (
                f"Invalid requests[{bad_index}].insertInlineImage: The provided image is too large."
            )
            content = json.dumps({"error": {"code": 400, "message": message}}).encode()
            if not batchupdate_side_effect.called:
                batchupdate_side_effect.called = True
                m.execute.side_effect = HttpError(
                    resp=resp,
                    content=content,
                    uri="https://docs.googleapis.com/v1/documents/x:batchUpdate",
                )
            else:
                m.execute.return_value = {}
            return m

        batchupdate_side_effect.called = False
        docs_svc.documents.return_value.batchUpdate.side_effect = batchupdate_side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=f"![Huge]({uri})", content_format="markdown", ctx=ctx
        )

        error = result["images"][0]["error"]
        assert "25 megapixels" in error
        assert "50MB" in error
        assert "auto_downscale" not in error  # uri source can't use it
        assert docs_svc.documents.return_value.batchUpdate.call_count == 2

    async def test_duplicate_image_uri_retry_failure_attributed_to_correct_image(self):
        # PR #502 review round 1, finding #2: two images resolving to the
        # *identical* URI (the same picture referenced twice) used to
        # misattribute a retry failure via a uri-keyed lookup (last
        # registration wins) — a failure on the first (lowest-position)
        # occurrence's request could get reported against the second
        # (successfully embedded) image's outcome entry instead. Fixed via
        # id(img)-keyed tracking that survives the placeholder-uri swap
        # ast_to_requests needs internally.
        drive_svc, docs_svc = self._make_services()
        same_uri = "https://example.com/same.png"
        content = f"![First]({same_uri})\n\n![Second]({same_uri})"
        first_call_requests = []

        def batchupdate_side_effect(documentId, body):
            nonlocal first_call_requests
            m = MagicMock()
            if not first_call_requests:
                first_call_requests = body["requests"]
                image_reqs = [r for r in body["requests"] if "insertInlineImage" in r]
                assert len(image_reqs) == 2
                # Fail the lowest-position (first-in-document) image request.
                first_image_req = min(
                    image_reqs, key=lambda r: r["insertInlineImage"]["location"]["index"]
                )
                bad_index = body["requests"].index(first_image_req)
                m.execute.side_effect = self._insert_image_http_error(bad_index)
            else:
                m.execute.return_value = {}
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = batchupdate_side_effect
        ctx = self._ctx(drive_svc, docs_svc)

        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )

        outcomes = result["images"]
        assert len(outcomes) == 2
        # The first (document-order) entry is the one whose request was failed
        # above — it must carry the error, and the second (genuinely
        # successful) entry must not, despite sharing the identical src/uri.
        assert "error" in outcomes[0]
        assert "error" not in outcomes[1]


class TestCreateDocFromFile:
    def _make_services(self, doc_id="doc123"):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": doc_id,
            "name": "myfile",
            "parents": ["root"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id=None,
            drive_folder_cache=MagicMock(),
        )

    def _batchupdate_requests(self, docs_svc):
        return docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]

    async def test_md_file_creates_doc(self, tmp_path):
        md_file = tmp_path / "notes.md"
        md_file.write_text("# Hello\n\nParagraph text.\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc_from_file"](local_path=str(md_file), ctx=ctx)
        assert "docId" in result
        assert "error" not in result

    async def test_md_file_title_defaults_to_stem(self, tmp_path):
        md_file = tmp_path / "my-notes.md"
        md_file.write_text("# Content\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc_from_file"](local_path=str(md_file), ctx=ctx)
        create_body = drive_svc.files.return_value.create.call_args.kwargs["body"]
        assert create_body["name"] == "my-notes"

    async def test_md_file_explicit_title_used(self, tmp_path):
        md_file = tmp_path / "notes.md"
        md_file.write_text("# Content\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc_from_file"](local_path=str(md_file), title="My Doc", ctx=ctx)
        create_body = drive_svc.files.return_value.create.call_args.kwargs["body"]
        assert create_body["name"] == "My Doc"

    async def test_md_file_heading_emitted(self, tmp_path):
        md_file = tmp_path / "doc.md"
        md_file.write_text("# Section\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc_from_file"](local_path=str(md_file), ctx=ctx)
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in self._batchupdate_requests(docs_svc)
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types

    async def test_html_file_accepted(self, tmp_path):
        html_file = tmp_path / "page.html"
        html_file.write_text("<h2>Hello</h2>")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc_from_file"](local_path=str(html_file), ctx=ctx)
        assert "docId" in result
        assert "error" not in result

    async def test_file_not_found_returns_error(self, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc_from_file"](
            local_path=str(tmp_path / "missing.md"), ctx=ctx
        )
        assert "error" in result
        assert "not found" in result["error"].lower()

    async def test_unsupported_extension_returns_error(self, tmp_path):
        txt_file = tmp_path / "notes.txt"
        txt_file.write_text("plain text")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc_from_file"](local_path=str(txt_file), ctx=ctx)
        assert "error" in result
        assert ".txt" in result["error"]
        # create_doc_from_file has no content_format parameter to suggest (#567).
        assert "content_format" not in result["error"]

    @pytest.mark.parametrize("kind", ["directory", "latin1"])
    async def test_unreadable_source_returns_error(self, tmp_path, kind):
        # PR #961 QA round 1: a path that exists but isn't a readable UTF-8 file
        # returns {"error": ...} instead of raising, and creates nothing.
        if kind == "directory":
            src = tmp_path / "dir.md"
            src.mkdir()
        else:
            src = tmp_path / "latin1.html"
            src.write_bytes("<p>caf\xe9</p>".encode("latin-1"))
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["create_doc_from_file"](local_path=str(src), ctx=ctx)
        assert "error" in result
        assert str(src) in result["error"]
        drive_svc.files.return_value.create.assert_not_called()


class TestUpdateDocFromFile:
    """update_doc_from_file (#341) combines create_doc_from_file's server-side file
    reading (extension inference, error handling) with write_doc_content's in-place
    clear+replace mechanism, via the shared _replace_doc_content helper — so it never
    mints a duplicate Doc the way re-running create_doc_from_file would."""

    def _make_services(self, end_index=50):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webViewLink": "https://example.com"
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": end_index}]}
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            folder_id=None,
        )

    def _batchupdate_calls(self, docs_svc):
        return [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]

    async def test_md_file_replaces_content_in_place(self, tmp_path):
        md_file = tmp_path / "notes.md"
        md_file.write_text("# Hello\n\nParagraph text.\n")
        drive_svc, docs_svc = self._make_services(end_index=50)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(md_file), ctx=ctx
        )
        assert result["docId"] == "doc1"
        assert "error" not in result
        # No new Doc created — only the existing one's content was touched.
        drive_svc.files.return_value.create.assert_not_called()
        # Read before the backup copy, and again after it (#878).
        assert docs_svc.documents.return_value.get.call_args_list == [
            call(documentId="doc1"),
            call(documentId="doc1"),
        ]

    async def test_md_file_heading_emitted(self, tmp_path):
        md_file = tmp_path / "doc.md"
        md_file.write_text("# Section\n")
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["update_doc_from_file"](doc_id="doc1", local_path=str(md_file), ctx=ctx)
        calls = self._batchupdate_calls(docs_svc)
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in calls[-1]
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types

    async def test_html_file_accepted(self, tmp_path):
        html_file = tmp_path / "page.html"
        html_file.write_text("<h2>Hello</h2>")
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(html_file), ctx=ctx
        )
        assert "docId" in result
        assert "error" not in result

    async def test_content_format_override_wins_over_extension(self, tmp_path):
        # A .txt file has no inferred format, but an explicit content_format still works.
        txt_file = tmp_path / "notes.txt"
        txt_file.write_text("# Heading\n")
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(txt_file), content_format="markdown", ctx=ctx
        )
        assert "error" not in result
        calls = self._batchupdate_calls(docs_svc)
        heading_types = [
            r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]
            for r in calls[-1]
            if "updateParagraphStyle" in r
        ]
        assert "HEADING_1" in heading_types

    async def test_file_not_found_returns_error(self, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(tmp_path / "missing.md"), ctx=ctx
        )
        assert "error" in result
        assert "not found" in result["error"].lower()
        docs_svc.documents.return_value.get.assert_not_called()

    async def test_unsupported_extension_returns_error(self, tmp_path):
        txt_file = tmp_path / "notes.txt"
        txt_file.write_text("plain text")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(txt_file), ctx=ctx
        )
        assert "error" in result
        assert ".txt" in result["error"]
        assert "pass content_format explicitly" in result["error"]
        docs_svc.documents.return_value.get.assert_not_called()

    @pytest.mark.parametrize("kind", ["directory", "latin1"])
    async def test_unreadable_source_returns_error(self, tmp_path, kind):
        # PR #961 QA round 1: same as create_doc_from_file; the doc is never touched.
        if kind == "directory":
            src = tmp_path / "dir.md"
            src.mkdir()
        else:
            src = tmp_path / "latin1.html"
            src.write_bytes("<p>caf\xe9</p>".encode("latin-1"))
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(src), ctx=ctx
        )
        assert "error" in result
        assert str(src) in result["error"]
        docs_svc.documents.return_value.get.assert_not_called()

    def test_doc_content_flags_are_keyword_only(self):
        # #567 / PR #961 QA round 1: positional bools could be swapped at a call site
        # and still type-check, in both shared helpers.
        for fn, names in (
            (
                content_module._replace_doc_content,
                ("autolink_urls", "revoke_sharing", "auto_downscale", "allow_no_backup"),
            ),
            (
                content_module._apply_doc_content,
                ("target_folder_id", "revoke_sharing", "auto_downscale"),
            ),
        ):
            params = inspect.signature(fn).parameters
            for name in names:
                assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, (fn.__name__, name)

    @pytest.mark.parametrize(
        "flags",
        [
            {"autolink_urls": False, "revoke_sharing": True, "auto_downscale": True},
            {"autolink_urls": True, "revoke_sharing": False, "auto_downscale": False},
        ],
    )
    async def test_flags_reach_apply_doc_content_unswapped(self, tmp_path, flags):
        # #567: _replace_doc_content's three bools are keyword-only, so each tool
        # flag must land in its own slot: autolink_urls in the conversion (#1240),
        # the other two in _apply_doc_content.
        md_file = tmp_path / "notes.md"
        md_file.write_text("text\n")
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        real_apply = content_module._apply_doc_content
        real_convert = content_module._convert_doc_content
        with (
            patch.object(
                content_module, "_apply_doc_content", return_value=content_module.AppliedContent()
            ) as apply,
            patch.object(content_module, "_convert_doc_content", wraps=real_convert) as convert,
        ):
            await _docs_tools["update_doc_from_file"](
                doc_id="doc1", local_path=str(md_file), ctx=ctx, **flags
            )
        # Bind against the real signatures so the assertion holds however the call
        # site passes them, and fails if the call wouldn't bind at all.
        bound = inspect.signature(real_apply).bind(*apply.call_args.args, **apply.call_args.kwargs)
        bound_convert = inspect.signature(real_convert).bind(
            *convert.call_args.args, **convert.call_args.kwargs
        )
        assert bound_convert.arguments["autolink_urls"] == flags["autolink_urls"]
        assert {k: bound.arguments[k] for k in ("revoke_sharing", "auto_downscale")} == {
            k: flags[k] for k in ("revoke_sharing", "auto_downscale")
        }

    async def test_clears_trailing_mark_style_before_deleting_in_its_own_batch(self, tmp_path):
        # Same clear-then-insert mechanism as write_doc_content (#255) — verified here
        # too since it's now shared via _replace_doc_content.
        md_file = tmp_path / "notes.md"
        md_file.write_text("New content\n")
        drive_svc, docs_svc = self._make_services(end_index=50)
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["update_doc_from_file"](doc_id="doc1", local_path=str(md_file), ctx=ctx)
        calls = self._batchupdate_calls(docs_svc)

        clear_requests = calls[0]
        final_mark = {"startIndex": 49, "endIndex": 50}
        assert clear_requests == [
            {"updateTextStyle": {"range": final_mark, "textStyle": {}, "fields": "*"}},
            # The final mark's paragraph style survives the clear too: a doc ending in a
            # heading made every new paragraph that heading (PR #1201 QA round 1).
            {"deleteParagraphBullets": {"range": final_mark}},
            {
                "updateParagraphStyle": {
                    "range": final_mark,
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                    "fields": "*",
                }
            },
            {"deleteContentRange": {"range": {"startIndex": 1, "endIndex": 49}}},
        ]
        content_requests = calls[1]
        assert any("insertText" in r for r in content_requests)

    @pytest.mark.parametrize(
        "normal_text, gaps",
        [({}, 1), ({"spaceBelow": {"magnitude": 6, "unit": "PT"}}, 0)],
    )
    async def test_doc_with_its_own_spacing_gets_no_paragraph_gap(
        self, tmp_path, normal_text, gaps
    ):
        """#1382: a gap set on a paragraph would override the doc's theme."""
        md_file = tmp_path / "notes.md"
        md_file.write_text("One\n\nTwo\n")
        drive_svc, docs_svc = self._make_services(end_index=50)
        doc = docs_svc.documents().get().execute.return_value
        doc["namedStyles"] = {
            "styles": [{"namedStyleType": "NORMAL_TEXT", "paragraphStyle": normal_text}]
        }
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["update_doc_from_file"](doc_id="doc1", local_path=str(md_file), ctx=ctx)
        content_requests = self._batchupdate_calls(docs_svc)[1]
        assert gaps == sum(
            r.get("updateParagraphStyle", {}).get("paragraphStyle", {}).get("spaceBelow")
            == {"magnitude": 10, "unit": "PT"}
            for r in content_requests
        )

    @pytest.mark.parametrize(
        "normal_text, kept",
        [
            # PR #1434 QA round 1: a doc spaced only below keeps the gap after the
            # table, or "Hotel" would sit on it.
            ({"spaceBelow": {"magnitude": 20, "unit": "PT"}}, [("spaceAbove", 10)]),
            ({"spaceAbove": {"magnitude": 20, "unit": "PT"}}, [("spaceBelow", 10)]),
        ],
        ids=["below", "above"],
    )
    async def test_doc_with_its_own_spacing_keeps_a_table_gap_it_does_not_set(
        self, tmp_path, normal_text, kept
    ):
        """#1427: a table takes no spacing, so a gap beside it goes only when the doc's
        NORMAL_TEXT sets that same field. "Intro" before the table, "Hotel" after."""
        md_file = tmp_path / "notes.md"
        md_file.write_text("Intro\n\n| A |\n|---|\n| 1 |\n\nHotel\n")
        drive_svc, docs_svc = self._make_services(end_index=50)
        doc = docs_svc.documents().get().execute.return_value
        doc["namedStyles"] = {
            "styles": [{"namedStyleType": "NORMAL_TEXT", "paragraphStyle": normal_text}]
        }
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["update_doc_from_file"](doc_id="doc1", local_path=str(md_file), ctx=ctx)
        content_requests = self._batchupdate_calls(docs_svc)[1]
        spacing = [
            (field, value["magnitude"])
            for r in content_requests
            for field, value in r.get("updateParagraphStyle", {}).get("paragraphStyle", {}).items()
            if field in ("spaceAbove", "spaceBelow") and value.get("magnitude") == 10
        ]
        assert spacing == kept

    async def test_empty_doc_skips_clear_requests(self, tmp_path):
        md_file = tmp_path / "notes.md"
        md_file.write_text("New content\n")
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["update_doc_from_file"](doc_id="doc1", local_path=str(md_file), ctx=ctx)
        calls = self._batchupdate_calls(docs_svc)
        assert len(calls) == 1
        assert not any("deleteContentRange" in r for r in calls[0])


# ---------------------------------------------------------------------------
# get_doc_structure headingId (#409)
# ---------------------------------------------------------------------------


class TestGetDocStructureHeadingId:
    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc)

    def _doc(self, named_style, heading_id=None):
        pstyle = {"namedStyleType": named_style}
        if heading_id is not None:
            pstyle["headingId"] = heading_id
        return {
            "documentId": "doc1",
            "title": "Doc",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 10,
                        "paragraph": {
                            "paragraphStyle": pstyle,
                            "elements": [{"textRun": {"content": "Text\n", "textStyle": {}}}],
                        },
                    }
                ]
            },
        }

    async def test_heading_paragraph_includes_heading_id(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc(
            "HEADING_1", heading_id="h.abc123"
        )
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))
        assert result["elements"][0]["headingId"] == "h.abc123"

    async def test_normal_paragraph_has_null_heading_id(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc(
            "NORMAL_TEXT"
        )
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))
        assert result["elements"][0]["headingId"] is None


class TestGetDocStructureBullet:
    """#334: get_doc_structure surfaces each paragraph's list membership/nesting."""

    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc)

    def _doc(self, bullet=None):
        para = {
            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            "elements": [{"textRun": {"content": "Item\n", "textStyle": {}}}],
        }
        if bullet is not None:
            para["bullet"] = bullet
        return {
            "documentId": "doc1",
            "title": "Doc",
            "body": {"content": [{"startIndex": 1, "endIndex": 10, "paragraph": para}]},
        }

    async def test_non_list_paragraph_has_null_bullet(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc()
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))
        assert result["elements"][0]["bullet"] is None

    async def test_list_paragraph_reports_bullet_and_nesting_level(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc(
            bullet={"listId": "list1", "nestingLevel": 2}
        )
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))
        assert result["elements"][0]["bullet"] == {"listId": "list1", "nestingLevel": 2}

    async def test_top_level_bullet_normalizes_missing_nesting_level_to_zero(self):
        # The Docs API omits nestingLevel entirely for a top-level (depth 0)
        # list item rather than sending an explicit 0 — get_doc_structure
        # normalizes so every list paragraph reports a level.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc(
            bullet={"listId": "list1"}
        )
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))
        assert result["elements"][0]["bullet"] == {"listId": "list1", "nestingLevel": 0}


class TestGetDocStructureCodeBlockSoftBreak:
    """#731 (found in QA on #719's own PR): get_doc_structure built its text
    straight off the raw Docs API response with no reversal for emitter.py's
    "\\n" -> "\\v" substitution on a code-styled paragraph, leaking a literal
    "\\v" (U+000B) instead of restoring the original newline."""

    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc)

    async def test_courier_new_paragraph_soft_breaks_restored_to_newlines(self):
        style = {"weightedFontFamily": {"fontFamily": "Courier New"}}
        para = {
            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            "elements": [{"textRun": {"content": "line1\vline2\vline3\n", "textStyle": style}}],
        }
        doc = {
            "documentId": "doc1",
            "title": "Doc",
            "body": {"content": [{"startIndex": 1, "endIndex": 20, "paragraph": para}]},
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = doc

        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))

        elem = result["elements"][0]
        assert "\v" not in elem["text"]
        assert elem["text"] == "line1\nline2\nline3\n"
        assert elem["runs"][0]["text"] == "line1\nline2\nline3\n"

    async def test_table_cell_courier_new_soft_breaks_restored_to_newlines(self):
        style = {"weightedFontFamily": {"fontFamily": "Courier New"}}
        cell = {
            "startIndex": 5,
            "endIndex": 20,
            "content": [
                {
                    "paragraph": {
                        "elements": [
                            {"textRun": {"content": "a\vb\n", "textStyle": style}},
                        ]
                    }
                }
            ],
        }
        doc = {
            "documentId": "doc1",
            "title": "Doc",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 30,
                        "table": {"tableRows": [{"tableCells": [cell]}]},
                    }
                ]
            },
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = doc

        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(docs_svc))

        cell_result = result["elements"][0]["cells"][0]
        assert "\v" not in cell_result["text"]
        assert cell_result["text"] == "a\nb"


class TestGetDocStructureResponseCap:
    """The response-size cap, and local_path as the way out for a map too big
    to return inline."""

    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc)

    def _doc(self):
        return {
            "documentId": "doc1",
            "title": "Doc",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 10,
                        "paragraph": {
                            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                            "elements": [{"textRun": {"content": "Text\n", "textStyle": {}}}],
                        },
                    }
                ]
            },
        }

    def _svc(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = self._doc()
        return docs_svc

    async def test_under_cap_returns_the_map_inline(self):
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(self._svc()))
        assert result["docId"] == "doc1"
        assert result["elements"][0]["text"] == "Text\n"

    async def test_over_cap_without_local_path_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 50)
        with pytest.raises(ValueError, match="get_doc_structure"):
            await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=self._ctx(self._svc()))

    async def test_local_path_writes_the_map_and_returns_a_manifest(self, monkeypatch, tmp_path):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 50)
        dest = tmp_path / "structure.json"
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", local_path=str(dest), ctx=self._ctx(self._svc())
        )
        assert result == {
            "local_path": str(dest),
            "bytes_written": dest.stat().st_size,
            "doc_id": "doc1",
        }
        on_disk = json.loads(dest.read_text())
        assert on_disk["docId"] == "doc1"
        assert on_disk["elements"][0]["text"] == "Text\n"

    async def test_directory_local_path_gets_the_default_filename(self, tmp_path):
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", local_path=str(tmp_path), ctx=self._ctx(self._svc())
        )
        written = tmp_path / "doc1_structure.json"
        assert result["local_path"] == str(written)
        assert json.loads(written.read_text())["title"] == "Doc"

    async def test_local_path_refused_before_any_fetch(self, monkeypatch, tmp_path):
        # A refused destination costs no API call: the check runs before the fetch.
        monkeypatch.setattr(content_module, "check_write", MagicMock(side_effect=ValueError("no")))
        docs_svc = self._svc()
        with pytest.raises(ValueError, match="no"):
            await _docs_tools["get_doc_structure"](
                doc_id="doc1", local_path=str(tmp_path / "out.json"), ctx=self._ctx(docs_svc)
            )
        docs_svc.documents.return_value.get.assert_not_called()


class TestGetDocStructureInlineObject:
    """#1070: an inline image is reported as a run with its own index."""

    async def test_inline_image_reported_as_run_with_own_index(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "Doc",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 4,
                        "paragraph": {
                            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 2,
                                    "textRun": {"content": "\t", "textStyle": {}},
                                },
                                {
                                    "startIndex": 2,
                                    "endIndex": 3,
                                    "inlineObjectElement": {"inlineObjectId": "kix.img1"},
                                },
                                {
                                    "startIndex": 3,
                                    "endIndex": 4,
                                    "textRun": {"content": "\n", "textStyle": {}},
                                },
                            ],
                        },
                    }
                ]
            },
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        image_runs = [r for r in result["elements"][0]["runs"] if r.get("type") == "inlineObject"]
        assert image_runs == [
            {
                "type": "inlineObject",
                "inlineObjectId": "kix.img1",
                "startIndex": 2,
                "endIndex": 3,
                "text": "",
                "bold": None,
                "italic": None,
                "underline": None,
                "strikethrough": None,
                "font_size": None,
                "link_url": None,
            }
        ]


_ELEMENT_STYLE = {
    "bold": True,
    "italic": True,
    "underline": True,
    "strikethrough": True,
    "fontSize": {"magnitude": 14, "unit": "PT"},
    "link": {"url": "https://example.com/x"},
}
_READ_ELEMENT_STYLE = {
    "bold": True,
    "italic": True,
    "underline": True,
    "strikethrough": True,
    "font_size": 14,
    "link_url": "https://example.com/x",
}


class TestGetDocStructureStyledElements:
    """#1657: every non-text element is a typed run carrying its own textStyle."""

    @staticmethod
    async def _runs(elements, para_start=1):
        docs_svc = MagicMock()
        paragraph = {
            "paragraph": {
                "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                "elements": elements,
            }
        }
        if para_start is not None:
            paragraph["startIndex"] = para_start
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "Doc",
            "body": {"content": [paragraph]},
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        return result["elements"][0]["runs"]

    async def test_inline_image_reads_its_own_style_and_link(self):
        runs = await self._runs(
            [
                {
                    "startIndex": 1,
                    "endIndex": 2,
                    "inlineObjectElement": {
                        "inlineObjectId": "kix.img1",
                        "textStyle": _ELEMENT_STYLE,
                    },
                },
                {"startIndex": 2, "endIndex": 3, "textRun": {"content": "\n", "textStyle": {}}},
            ]
        )
        assert runs[0] == {
            "type": "inlineObject",
            "inlineObjectId": "kix.img1",
            "startIndex": 1,
            "endIndex": 2,
            "text": "",
            **_READ_ELEMENT_STYLE,
        }

    async def test_bold_only_image_matches_the_live_report(self):
        # The issue's live case: raw textStyle {"bold": true} read back as null.
        runs = await self._runs(
            [
                {
                    "startIndex": 1,
                    "endIndex": 2,
                    "inlineObjectElement": {"inlineObjectId": "kix.1", "textStyle": {"bold": True}},
                },
            ]
        )
        assert runs[0]["bold"] is True
        assert runs[0]["italic"] is None

    @pytest.mark.parametrize(
        ("kind", "payload", "details"),
        [
            (
                "person",
                {"personId": "p1", "personProperties": {"name": "A", "email": "a@example.com"}},
                {"personId": "p1", "name": "A", "email": "a@example.com"},
            ),
            (
                "richLink",
                {
                    "richLinkId": "r1",
                    "richLinkProperties": {
                        "title": "T",
                        "uri": "https://example.com/doc",
                        "mimeType": "application/vnd.google-apps.document",
                    },
                },
                {
                    "richLinkId": "r1",
                    "title": "T",
                    "uri": "https://example.com/doc",
                    "mimeType": "application/vnd.google-apps.document",
                },
            ),
            (
                "dateElement",
                {"dateId": "d1", "dateElementProperties": {"displayText": "Dec 12, 2026"}},
                {"dateId": "d1", "displayText": "Dec 12, 2026"},
            ),
            (
                "dropdown",
                {"dropdownId": "dd1", "dropdownProperties": {"displayValue": "Done"}},
                {"dropdownId": "dd1", "displayValue": "Done"},
            ),
            (
                "footnoteReference",
                {"footnoteId": "kix.fn1", "footnoteNumber": "1"},
                {"footnoteId": "kix.fn1", "footnoteNumber": "1"},
            ),
            ("autoText", {"type": "PAGE_NUMBER"}, {"autoTextType": "PAGE_NUMBER"}),
            ("pageBreak", {}, {}),
            ("columnBreak", {}, {}),
            ("horizontalRule", {}, {}),
        ],
    )
    async def test_styled_element_is_a_typed_run(self, kind, payload, details):
        runs = await self._runs(
            [
                {"startIndex": 1, "endIndex": 3, "textRun": {"content": "ab", "textStyle": {}}},
                {"startIndex": 3, "endIndex": 4, kind: {**payload, "textStyle": _ELEMENT_STYLE}},
                {"startIndex": 4, "endIndex": 5, "textRun": {"content": "\n", "textStyle": {}}},
            ]
        )
        assert [r["type"] for r in runs] == ["textRun", kind, "textRun"]
        assert runs[1] == {
            "type": kind,
            **details,
            "startIndex": 3,
            "endIndex": 4,
            "text": "",
            **_READ_ELEMENT_STYLE,
        }

    async def test_every_styled_kind_gets_a_run(self):
        # Pinned against the discovery document through _STYLED_ELEMENT_KINDS
        # (test_docs_style.py), so a kind Google adds is reported too.
        from mcp_gee_sweet.tools.docs.style import _STYLED_ELEMENT_KINDS

        kinds = [k for k in _STYLED_ELEMENT_KINDS if k != "textRun"]
        runs = await self._runs(
            [
                {"startIndex": 1 + i, "endIndex": 2 + i, k: {"textStyle": {"bold": True}}}
                for i, k in enumerate(kinds)
            ]
        )
        assert len(runs) == len(kinds)
        assert all(r["bold"] is True for r in runs)

    async def test_equation_has_no_style_but_is_reported(self):
        runs = await self._runs([{"startIndex": 1, "endIndex": 4, "equation": {}}])
        assert runs == [
            {
                "type": "equation",
                "startIndex": 1,
                "endIndex": 4,
                "text": "",
                "bold": None,
                "italic": None,
                "underline": None,
                "strikethrough": None,
                "font_size": None,
                "link_url": None,
            }
        ]

    async def test_unknown_kind_is_reported_by_its_key(self):
        runs = await self._runs(
            [{"startIndex": 1, "endIndex": 2, "futureChip": {"textStyle": {"italic": True}}}]
        )
        assert runs[0]["type"] == "futureChip"
        assert runs[0]["italic"] is True

    async def test_missing_indices_are_worked_out(self):
        # The first element often comes back with no startIndex.
        runs = await self._runs(
            [
                {"textRun": {"content": "ab", "textStyle": {}}},
                {"person": {"personId": "p1", "personProperties": {"email": "a@example.com"}}},
                {"textRun": {"content": "\n", "textStyle": {}}},
            ],
            para_start=5,
        )
        assert (runs[1]["startIndex"], runs[1]["endIndex"]) == (7, 8)

    async def test_whole_runs_list_with_a_linked_image(self):
        # #1154: every run has a type and its own indices, so text after an
        # image is found at its real index, not one short.
        runs = await self._runs(
            [
                {"startIndex": 1, "endIndex": 4, "textRun": {"content": "abc", "textStyle": {}}},
                {
                    "startIndex": 4,
                    "endIndex": 5,
                    "inlineObjectElement": {
                        "inlineObjectId": "kix.1",
                        "textStyle": {"link": {"url": "https://example.com/i"}},
                    },
                },
                {
                    "startIndex": 5,
                    "endIndex": 9,
                    "textRun": {"content": "def\n", "textStyle": {"bold": True}},
                },
            ]
        )
        none_style = {
            "bold": None,
            "italic": None,
            "underline": None,
            "strikethrough": None,
            "font_size": None,
            "link_url": None,
        }
        assert runs == [
            {"type": "textRun", "startIndex": 1, "endIndex": 4, "text": "abc", **none_style},
            {
                "type": "inlineObject",
                "inlineObjectId": "kix.1",
                "startIndex": 4,
                "endIndex": 5,
                "text": "",
                **none_style,
                "link_url": "https://example.com/i",
            },
            {
                "type": "textRun",
                "startIndex": 5,
                "endIndex": 9,
                "text": "def\n",
                **none_style,
                "bold": True,
            },
        ]

    async def test_image_in_a_table_cell_has_a_run(self):
        # #1154 item 3: a cell's image was invisible; its runs now carry it.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 12,
                        "table": {
                            "rows": 1,
                            "columns": 1,
                            "tableRows": [
                                {
                                    "startIndex": 2,
                                    "tableCells": [
                                        {
                                            "startIndex": 3,
                                            "endIndex": 11,
                                            "content": [
                                                {
                                                    "startIndex": 4,
                                                    "endIndex": 7,
                                                    "paragraph": {
                                                        "elements": [
                                                            {
                                                                "startIndex": 4,
                                                                "endIndex": 5,
                                                                "textRun": {"content": "a"},
                                                            },
                                                            {
                                                                "startIndex": 5,
                                                                "endIndex": 6,
                                                                "inlineObjectElement": {
                                                                    "inlineObjectId": "kix.c",
                                                                    "textStyle": {"bold": True},
                                                                },
                                                            },
                                                            {
                                                                "startIndex": 6,
                                                                "endIndex": 7,
                                                                "textRun": {"content": "\n"},
                                                            },
                                                        ]
                                                    },
                                                },
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {"textRun": {"content": "b\n"}}
                                                        ]
                                                    },
                                                },
                                            ],
                                        }
                                    ],
                                }
                            ],
                        },
                    }
                ]
            },
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        cell = result["elements"][0]["cells"][0]
        assert cell["text"] == "a\nb"
        assert [(r["type"], r["startIndex"], r["endIndex"]) for r in cell["runs"]] == [
            ("textRun", 4, 5),
            ("inlineObject", 5, 6),
            ("textRun", 6, 7),
            # No startIndex: starts where the paragraph before it ended.
            ("textRun", 7, 9),
        ]
        assert cell["runs"][1]["inlineObjectId"] == "kix.c"
        assert cell["runs"][1]["bold"] is True

    async def test_index_less_paragraph_after_the_section_break_starts_at_1(self):
        # PR #1872 QA round 1: a body paragraph with no startIndex started its
        # runs at 0, one before where find_in_doc places the same text.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {"endIndex": 1, "sectionBreak": {}},
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "abc"}},
                                {"textRun": {"content": "\n"}},
                            ]
                        }
                    },
                    {
                        "paragraph": {
                            "elements": [{"pageBreak": {}}, {"textRun": {"content": "d\n"}}]
                        }
                    },
                ]
            },
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        elements = result["elements"]
        assert [(e["type"], e["startIndex"], e["endIndex"]) for e in elements] == [
            ("sectionBreak", 0, 1),
            ("paragraph", 1, 5),
            ("paragraph", 5, 8),
        ]
        assert [(r["type"], r["startIndex"], r["endIndex"]) for r in elements[1]["runs"]] == [
            ("textRun", 1, 4),
            ("textRun", 4, 5),
        ]
        assert [(r["type"], r["startIndex"], r["endIndex"]) for r in elements[2]["runs"]] == [
            ("pageBreak", 5, 6),
            ("textRun", 6, 8),
        ]

    async def test_index_less_paragraph_after_a_table_starts_past_it(self):
        # A table with no endIndex: the walk carries its cells' span forward.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {"endIndex": 1, "sectionBreak": {}},
                    {
                        "startIndex": 1,
                        "table": {
                            "rows": 1,
                            "columns": 1,
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "content": [
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {"textRun": {"content": "x\n"}}
                                                        ]
                                                    }
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ],
                        },
                    },
                    {"paragraph": {"elements": [{"textRun": {"content": "y\n"}}]}},
                ]
            },
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        _section, table, para = result["elements"]
        # Table marker 1, row 2, cell 3, cell text 4-6, table close 6.
        assert [(r["startIndex"], r["endIndex"]) for r in table["cells"][0]["runs"]] == [(4, 6)]
        assert (table["startIndex"], table["endIndex"]) == (1, 7)
        assert (para["startIndex"], para["runs"][0]["startIndex"]) == (7, 7)

    async def test_paragraph_text_is_still_its_text_runs(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "paragraph": {
                            "elements": [
                                {"startIndex": 1, "textRun": {"content": "a"}},
                                {"startIndex": 2, "pageBreak": {}},
                                {"startIndex": 3, "textRun": {"content": "b\n"}},
                            ]
                        },
                    }
                ]
            },
        }
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc)
        )
        assert result["elements"][0]["text"] == "ab\n"


# ---------------------------------------------------------------------------
# Heading-anchor resolution (#409): _has_pending_anchor_links,
# _resolve_heading_anchors, and end-to-end via create_doc_from_file.
# ---------------------------------------------------------------------------


class TestHasPendingAnchorLinks:
    def test_true_for_hash_link(self):
        requests = [{"updateTextStyle": {"textStyle": {"link": {"url": "#some-slug"}}}}]
        assert _has_pending_anchor_links(requests, []) is True

    def test_false_for_ordinary_https_link(self):
        requests = [{"updateTextStyle": {"textStyle": {"link": {"url": "https://example.com"}}}}]
        assert _has_pending_anchor_links(requests, []) is False

    def test_false_when_no_link_requests(self):
        assert _has_pending_anchor_links([{"insertText": {"text": "hi"}}], []) is False

    def test_false_for_empty_requests(self):
        assert _has_pending_anchor_links([], []) is False

    def _table_with_link(self, link_url):
        return Table(
            rows=[
                Row(
                    cells=[
                        Cell(children=[Run(text="link text", link_url=link_url)]),
                    ]
                )
            ]
        )

    def test_true_for_table_cell_anchor_link_with_no_top_level_link(self):
        # Regression: a table-only anchor link (no top-level paragraph link at
        # all) must still be detected — fill_tables() builds and executes its
        # own requests separately, invisible to `requests` alone.
        table = self._table_with_link("#some-slug")
        assert _has_pending_anchor_links([], [table]) is True

    def test_false_for_table_cell_ordinary_link(self):
        table = self._table_with_link("https://example.com")
        assert _has_pending_anchor_links([], [table]) is False

    def test_true_for_anchor_link_in_nested_table(self):
        inner = self._table_with_link("#nested-slug")
        outer = Table(rows=[Row(cells=[Cell(children=[inner])])])
        assert _has_pending_anchor_links([], [outer]) is True

    def test_true_for_table_cell_image_anchor_link(self):
        # #1073: a cell image's link goes in through the fill too.
        table = Table(rows=[Row(cells=[Cell(children=[Image(src="a", link_url="#slug")])])])
        assert _has_pending_anchor_links([], [table]) is True


class TestResolveHeadingAnchorsHelper:
    def _paragraph_elem(self, start, text, *, heading_id=None, link_url=None):
        """Build one body-content element: a heading paragraph (heading_id
        given) or a plain paragraph, optionally carrying a same-document
        '#slug' link on its one run. Shared by every fixture in this class
        (issue #454 QA finding — was previously duplicated between this
        helper and _doc_with_anchor below, two independent builders for the
        same JSON shape)."""
        end = start + len(text) + 1
        style = (
            {"namedStyleType": "HEADING_1", "headingId": heading_id}
            if heading_id
            else {"namedStyleType": "NORMAL_TEXT"}
        )
        text_style = {"link": {"url": link_url}} if link_url else {}
        return {
            "startIndex": start,
            "endIndex": end,
            "paragraph": {
                "paragraphStyle": style,
                "elements": [
                    {
                        "startIndex": start,
                        "endIndex": end,
                        "textRun": {"content": text + "\n", "textStyle": text_style},
                    }
                ],
            },
        }

    def _doc_with_anchor(self, anchor_url, heading_text="Overview", heading_id="h.xyz"):
        return {
            "documentId": "doc1",
            "body": {
                "content": [
                    self._paragraph_elem(1, heading_text, heading_id=heading_id),
                    self._paragraph_elem(20, "Link", link_url=anchor_url),
                ]
            },
        }

    async def test_matched_anchor_rewritten_to_heading_url(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            self._doc_with_anchor("#overview", heading_text="Overview", heading_id="h.xyz")
        )
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary["resolved"] == [{"anchor": "#overview", "heading": "Overview"}]
        assert summary["stripped"] == []

        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        assert len(requests) == 1
        style = requests[0]["updateTextStyle"]
        # "Link\n" is 5 UTF-16 units; the range is computed by advancing from
        # the run's own startIndex (20) through its content, matching
        # _collect_doc_paragraphs's convention — not read from the mock's
        # own (unused) endIndex field.
        assert style["range"] == {"startIndex": 20, "endIndex": 25}
        assert style["fields"] == "link"
        assert style["textStyle"]["link"]["url"] == (
            "https://docs.google.com/document/d/doc1/edit?tab=t.0#heading=h.xyz"
        )

    async def test_unmatched_anchor_stripped_not_guessed(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            self._doc_with_anchor("#nonexistent", heading_text="Overview", heading_id="h.xyz")
        )
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary["resolved"] == []
        assert summary["stripped"] == ["#nonexistent"]

        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        assert len(requests) == 1
        style = requests[0]["updateTextStyle"]
        # Omit the "link" key entirely (while still naming it in the field mask) —
        # setting textStyle.link = {} is rejected by the Docs API outright (#408).
        assert style["fields"] == "link"
        assert style["textStyle"] == {}

    async def test_no_anchor_links_skips_batchupdate(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {"content": []},
        }
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary == {"resolved": [], "stripped": []}
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_linked_image_anchor_is_resolved(self):
        # #977: a linked image's link lives on its inlineObjectElement's own
        # textStyle, not a textRun, so "[![alt](src)](#overview)" needs the
        # walker to look there too.
        image_para = {
            "startIndex": 20,
            "endIndex": 23,
            "paragraph": {
                "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                "elements": [
                    {
                        "startIndex": 20,
                        "endIndex": 21,
                        "textRun": {"content": "x", "textStyle": {}},
                    },
                    {
                        "startIndex": 21,
                        "endIndex": 22,
                        "inlineObjectElement": {
                            "inlineObjectId": "kix.1",
                            "textStyle": {"link": {"url": "#overview"}},
                        },
                    },
                    {
                        "startIndex": 22,
                        "endIndex": 23,
                        "textRun": {"content": "\n", "textStyle": {}},
                    },
                ],
            },
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    self._paragraph_elem(1, "Overview", heading_id="h.xyz"),
                    image_para,
                ]
            },
        }
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary["resolved"] == [{"anchor": "#overview", "heading": "Overview"}]
        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        assert [r["updateTextStyle"]["range"] for r in requests] == [
            {"startIndex": 21, "endIndex": 22}
        ]

    async def test_anchor_link_inside_table_cell_is_resolved(self):
        # Regression: the body walk used to only look at top-level
        # elem.get("paragraph") and never descended into elem.get("table"),
        # so a #slug link inside a table cell was invisible.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 10,
                        "paragraph": {
                            "paragraphStyle": {
                                "namedStyleType": "HEADING_1",
                                "headingId": "h.xyz",
                            },
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 10,
                                    "textRun": {"content": "Overview\n", "textStyle": {}},
                                }
                            ],
                        },
                    },
                    {
                        "startIndex": 20,
                        "endIndex": 40,
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "startIndex": 22,
                                            "endIndex": 35,
                                            "content": [
                                                {
                                                    "startIndex": 23,
                                                    "endIndex": 30,
                                                    "paragraph": {
                                                        "paragraphStyle": {
                                                            "namedStyleType": "NORMAL_TEXT"
                                                        },
                                                        "elements": [
                                                            {
                                                                "startIndex": 23,
                                                                "endIndex": 28,
                                                                "textRun": {
                                                                    "content": "Link\n",
                                                                    "textStyle": {
                                                                        "link": {"url": "#overview"}
                                                                    },
                                                                },
                                                            }
                                                        ],
                                                    },
                                                }
                                            ],
                                        }
                                    ]
                                }
                            ]
                        },
                    },
                ]
            },
        }
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary["resolved"] == [{"anchor": "#overview", "heading": "Overview"}]

        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        style = requests[0]["updateTextStyle"]
        assert style["range"] == {"startIndex": 23, "endIndex": 28}
        assert style["textStyle"]["link"]["url"] == (
            "https://docs.google.com/document/d/doc1/edit?tab=t.0#heading=h.xyz"
        )

    async def test_anchor_on_doc_first_element_with_no_start_index_is_resolved(self):
        # Regression: the Docs API omits startIndex on a document's very
        # first element. The old code required both startIndex and endIndex
        # on the run itself and silently dropped the anchor when absent.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        # No startIndex on this element at all (first element).
                        "endIndex": 6,
                        "paragraph": {
                            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                            "elements": [
                                {
                                    # No startIndex on the run either.
                                    "endIndex": 6,
                                    "textRun": {
                                        "content": "Link\n",
                                        "textStyle": {"link": {"url": "#overview"}},
                                    },
                                }
                            ],
                        },
                    },
                    {
                        "startIndex": 6,
                        "endIndex": 16,
                        "paragraph": {
                            "paragraphStyle": {
                                "namedStyleType": "HEADING_1",
                                "headingId": "h.xyz",
                            },
                            "elements": [
                                {
                                    "startIndex": 6,
                                    "endIndex": 15,
                                    "textRun": {"content": "Overview\n", "textStyle": {}},
                                }
                            ],
                        },
                    },
                ]
            },
        }
        summary = await _resolve_heading_anchors(docs_svc, "doc1")
        assert summary["resolved"] == [{"anchor": "#overview", "heading": "Overview"}]

        requests = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        style = requests[0]["updateTextStyle"]
        # Runs from offset 1 (the implicit start of the doc's first element,
        # same convention as _collect_doc_paragraphs) through the run's own
        # 5-UTF-16-unit content "Link\n".
        assert style["range"] == {"startIndex": 1, "endIndex": 6}

    async def test_multiple_anchors_slugify_heading_list_once_per_scheme(self):
        # Regression (#454): resolving N anchors against the same heading
        # list must slugify that list once per known scheme, not once per
        # scheme per anchor — the whole point of precomputing scheme_slugs
        # once in _resolve_heading_anchors and threading it through every
        # resolve_heading_anchor call in the loop.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    self._paragraph_elem(1, "Overview", heading_id="h.one"),
                    self._paragraph_elem(20, "Notes", heading_id="h.two"),
                    self._paragraph_elem(40, "Link A", link_url="#overview"),
                    self._paragraph_elem(60, "Link B", link_url="#notes"),
                    self._paragraph_elem(80, "Link C", link_url="#totally-unrelated"),
                ]
            },
        }

        from mcp_gee_sweet.tools.docs import anchors as anchors_module

        with patch(
            "mcp_gee_sweet.tools.docs.anchors._slugs_with_dedup",
            wraps=anchors_module._slugs_with_dedup,
        ) as spy:
            summary = await _resolve_heading_anchors(docs_svc, "doc1")

        assert {r["anchor"] for r in summary["resolved"]} == {"#overview", "#notes"}
        assert summary["stripped"] == ["#totally-unrelated"]
        # 3 anchors x 2 known schemes would be 6 calls without caching;
        # precomputing scheme_slugs once means exactly 2 (one per scheme).
        assert spy.call_count == 2


class TestCreateDocFromFileAnchorResolution:
    def _make_services(self, doc_id="doc123"):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": doc_id,
            "name": "myfile",
            "parents": ["root"],
            "webViewLink": "https://example.com",
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": doc_id,
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 10,
                        "paragraph": {
                            "paragraphStyle": {
                                "namedStyleType": "HEADING_1",
                                "headingId": "h.section",
                            },
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 10,
                                    "textRun": {"content": "Section\n", "textStyle": {}},
                                }
                            ],
                        },
                    },
                    {
                        "startIndex": 20,
                        "endIndex": 25,
                        "paragraph": {
                            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                            "elements": [
                                {
                                    "startIndex": 20,
                                    "endIndex": 25,
                                    "textRun": {
                                        "content": "link\n",
                                        "textStyle": {"link": {"url": "#section"}},
                                    },
                                }
                            ],
                        },
                    },
                ]
            },
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id=None,
            drive_folder_cache=MagicMock(),
        )

    async def test_anchor_link_triggers_resolution_pass(self, tmp_path):
        md_file = tmp_path / "doc.md"
        md_file.write_text("# Section\n\n[jump](#section)\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc_from_file"](local_path=str(md_file), ctx=ctx)

        calls = docs_svc.documents.return_value.batchUpdate.call_args_list
        assert len(calls) == 2  # content insert, then anchor resolution
        resolution_requests = calls[1].kwargs["body"]["requests"]
        assert resolution_requests[0]["updateTextStyle"]["textStyle"]["link"]["url"] == (
            "https://docs.google.com/document/d/doc123/edit?tab=t.0#heading=h.section"
        )

    async def test_no_anchor_link_skips_resolution_pass(self, tmp_path):
        md_file = tmp_path / "doc.md"
        md_file.write_text("# Section\n\nJust text, no links.\n")
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["create_doc_from_file"](local_path=str(md_file), ctx=ctx)

        calls = docs_svc.documents.return_value.batchUpdate.call_args_list
        assert len(calls) == 1  # only the content insert
        docs_svc.documents.return_value.get.assert_not_called()


class TestWriteDocContent:
    """Bug (#255): clear+reinsert left a stale textStyle override on the document's
    trailing paragraph mark (which the Docs API won't let deleteContentRange remove),
    letting it leak into newly-inserted content on the next write_doc_content call.

    The clear (updateTextStyle + deleteContentRange) and the new content's insertText
    must be sent as two SEPARATE batchUpdate calls, not combined into one: live testing
    against the real Docs API showed a same-batch insertText resolves its inherited
    formatting from a pre-batch snapshot, so contamination survived even after the
    clear request ran earlier in that same batch. See content.py's write_doc_content
    for the full account.
    """

    def _make_services(self, end_index=50):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webViewLink": "https://example.com"
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": end_index}]}
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
        )

    def _batchupdate_calls(self, docs_svc):
        return [
            c.kwargs["body"]["requests"]
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]

    async def test_clears_trailing_mark_style_before_deleting_in_its_own_batch(self):
        drive_svc, docs_svc = self._make_services(end_index=50)
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["write_doc_content"](doc_id="doc1", content="<p>New content</p>", ctx=ctx)
        calls = self._batchupdate_calls(docs_svc)

        # First batchUpdate call: the final mark's text and paragraph style reset, then
        # the delete, nothing else.
        clear_requests = calls[0]
        assert len(clear_requests) == 4
        clear_style = clear_requests[0]["updateTextStyle"]
        assert clear_style["range"] == {"startIndex": 49, "endIndex": 50}
        assert clear_style["textStyle"] == {}
        assert clear_style["fields"] == "*"
        assert "deleteParagraphBullets" in clear_requests[1]
        assert clear_requests[2]["updateParagraphStyle"]["fields"] == "*"
        assert clear_requests[3]["deleteContentRange"]["range"] == {
            "startIndex": 1,
            "endIndex": 49,
        }

        # Second batchUpdate call: the new content, sent separately.
        content_requests = calls[1]
        assert not any(
            "updateTextStyle" in r and r["updateTextStyle"].get("fields") == "*"
            for r in content_requests
        )
        assert not any("deleteContentRange" in r for r in content_requests)
        assert any("insertText" in r for r in content_requests)

    async def test_empty_doc_skips_clear_requests(self):
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        await _docs_tools["write_doc_content"](doc_id="doc1", content="<p>New content</p>", ctx=ctx)
        calls = self._batchupdate_calls(docs_svc)
        # Only one batchUpdate call (the content) — no separate clear/delete call.
        assert len(calls) == 1
        assert not any(
            "updateTextStyle" in r and r["updateTextStyle"].get("fields") == "*" for r in calls[0]
        )
        assert not any("deleteContentRange" in r for r in calls[0])

    async def test_https_image_embedded_and_reported(self):
        # write_doc_content shares _apply_doc_content with create_doc (#333) —
        # this is a thin wiring check, not a re-test of resolution logic
        # already covered by TestResolveImageSource/TestCreateDocImages.
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="![Alt](https://example.com/a.png)",
            content_format="markdown",
            ctx=ctx,
        )
        calls = self._batchupdate_calls(docs_svc)
        image_reqs = [r for r in calls[-1] if "insertInlineImage" in r]
        assert len(image_reqs) == 1
        assert image_reqs[0]["insertInlineImage"]["uri"] == "https://example.com/a.png"
        assert result["images"] == [{"src": "https://example.com/a.png"}]


class TestReplaceDocBackup:
    """#878: write_doc_content / update_doc_from_file copy a doc with content before
    clearing it, delete the copy once the new content is in, and keep it (named as
    backupId) when the replacement fails. Drive's revision history can't serve: the
    revision current before the clear is merged away by it (measured live)."""

    @staticmethod
    def _backup(can_delete=True):
        return {
            "id": "backup1",
            "name": "My Doc (backup before replace)",
            "capabilities": {"canDelete": can_delete},
        }

    def _make_services(self, end_index=50, backup=None):
        drive_svc = MagicMock()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webViewLink": "https://example.com"
        }
        drive_svc.files.return_value.copy.return_value.execute.return_value = (
            backup if backup is not None else self._backup()
        )
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "title": "My Doc",
            "body": {"content": [{"endIndex": end_index}]},
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(drive_service=drive_svc, docs_service=docs_svc, doc_cache=MagicMock())

    @staticmethod
    def _batch_update_execute(docs_svc):
        return docs_svc.documents.return_value.batchUpdate.return_value.execute

    @staticmethod
    def _fail_content_write(docs_svc, exc):
        """The clear succeeds; the content batchUpdate after it raises `exc`."""
        calls = []

        def execute(**kwargs):
            calls.append(kwargs)
            if len(calls) > 1:
                raise exc
            return {}

        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = execute

    async def _write(self, ctx, content="<p>New</p>"):
        return await _docs_tools["write_doc_content"](doc_id="doc1", content=content, ctx=ctx)

    async def test_backup_made_before_clear_and_deleted_after_success(self):
        drive_svc, docs_svc = self._make_services()
        order = []
        drive_svc.files.return_value.copy.return_value.execute.side_effect = lambda **kw: (
            order.append("copy") or self._backup()
        )
        self._batch_update_execute(docs_svc).side_effect = lambda **kw: order.append("edit") or {}
        result = await self._write(self._ctx(drive_svc, docs_svc))

        assert order[0] == "copy"
        drive_svc.files.return_value.copy.assert_called_once_with(
            fileId="doc1",
            body={"name": "My Doc (backup before replace)"},
            fields="id,name,parents,capabilities(canDelete)",
            supportsAllDrives=True,
        )
        drive_svc.files.return_value.delete.assert_called_once_with(
            fileId="backup1", supportsAllDrives=True
        )
        assert result == {"docId": "doc1", "web_link": "https://example.com"}

    async def test_backup_folder_marked_dirty_after_the_copy_and_after_its_removal(self):
        # #1030: the copy lands next to the doc and is then removed, so a listing of
        # that folder read in between would still show the removed copy.
        drive_svc, docs_svc = self._make_services(backup={**self._backup(), "parents": ["parent1"]})
        order = []
        drive_svc.files.return_value.copy.return_value.execute.side_effect = lambda **kw: (
            order.append("copy") or {**self._backup(), "parents": ["parent1"]}
        )
        drive_svc.files.return_value.delete.return_value.execute.side_effect = lambda **kw: (
            order.append("delete") or {}
        )
        ctx = self._ctx(drive_svc, docs_svc)
        folder_cache = ctx.request_context.lifespan_context.drive_folder_cache
        folder_cache.mark_dirty.side_effect = lambda folder_id: order.append(f"dirty {folder_id}")

        await self._write(ctx)

        assert order == ["copy", "dirty parent1", "delete", "dirty parent1"]
        folder_cache.mark_all_dirty.assert_not_called()

    async def test_failed_backup_copy_marks_every_folder_dirty(self):
        # The copy may have been made with its response lost, and only that
        # response names its folder.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = TimeoutError(
            "timed out"
        )
        ctx = self._ctx(drive_svc, docs_svc)
        await self._write(ctx)
        ctx.request_context.lifespan_context.drive_folder_cache.mark_all_dirty.assert_called()

    @pytest.mark.parametrize("error", [_quota_http_error, _other_403_error])
    async def test_rejected_backup_copy_invalidates_nothing(self, error):
        # A 4xx copy made nothing, so there's no listing to invalidate (PR #1264
        # QA round 1): a quota or permission refusal mustn't clear every folder.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = error()
        ctx = self._ctx(drive_svc, docs_svc)
        await self._write(ctx)
        folder_cache = ctx.request_context.lifespan_context.drive_folder_cache
        folder_cache.mark_all_dirty.assert_not_called()
        folder_cache.mark_dirty.assert_not_called()

    async def test_backup_trashed_when_it_cannot_be_deleted(self):
        # A Content manager on a Shared Drive can trash but not delete (#876).
        backup = self._backup(can_delete=False)
        drive_svc, docs_svc = self._make_services(backup=backup)
        await self._write(self._ctx(drive_svc, docs_svc))
        drive_svc.files.return_value.delete.assert_not_called()
        drive_svc.files.return_value.update.assert_called_once_with(
            fileId="backup1", body={"trashed": True}, fields="id", supportsAllDrives=True
        )

    async def test_backup_removal_failure_is_a_warning_not_an_error(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.delete.return_value.execute.side_effect = RuntimeError("gone")
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert "error" not in result
        assert result["warning"] == (
            "Couldn't remove the backup copy backup1 made before replacing the content; "
            "delete it manually (gone)."
        )

    async def test_empty_doc_is_not_backed_up(self):
        drive_svc, docs_svc = self._make_services(end_index=2)
        result = await self._write(self._ctx(drive_svc, docs_svc))
        drive_svc.files.return_value.copy.assert_not_called()
        assert "error" not in result

    async def test_failed_copy_leaves_doc_unchanged(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = _other_403_error()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await self._write(ctx)
        assert result["docId"] == "doc1"
        assert result["error"].startswith(
            "Couldn't back up the document before replacing its content, so it was left unchanged"
        )
        self._batch_update_execute(docs_svc).assert_not_called()
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_not_called()

    async def test_quota_error_on_copy_replaces_without_backup(self):
        # A service account writing into a user-owned doc can't own the copy, and
        # write_doc_content is the documented way to write such a doc.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = _quota_http_error()
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {
            "docId": "doc1",
            "web_link": "https://example.com",
            "warning": (
                "The document's previous content was replaced without a backup copy "
                "(there's no Drive storage quota left for the copy)."
            ),
        }
        drive_svc.files.return_value.delete.assert_not_called()

    async def test_quota_error_on_copy_then_failed_write_says_no_backup(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = _quota_http_error()
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {
            "error": (
                "doc edit failed: edit boom. The document's previous content was cleared "
                "first and couldn't be backed up (there's no Drive storage quota left "
                "for the copy), so the document may be empty or partly written."
            ),
            "docId": "doc1",
        }

    @staticmethod
    def _reason_error(status, reason):
        return HttpError(
            resp=MagicMock(status=status),
            content=json.dumps({"error": {"errors": [{"reason": reason}]}}).encode(),
        )

    # #1018: the reason string for the folder case was measured live (2026-10-14):
    # files.copy by a caller who can edit the doc but only read or comment on its
    # folder (My Drive or Shared Drive) returns 403 insufficientFilePermissions.
    _FALLBACK_REASONS = (
        (
            "insufficientFilePermissions",
            "this account can't add a file to the document's folder",
        ),
        ("teamDriveFileLimitExceeded", "the document's Shared Drive is at its item limit"),
        ("numChildrenInNonRootLimitExceeded", "the document's folder is at its item limit"),
    )

    @pytest.mark.parametrize(("reason", "why"), _FALLBACK_REASONS)
    async def test_permission_or_limit_error_on_copy_replaces_with_warning(self, reason, why):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {
            "docId": "doc1",
            "web_link": "https://example.com",
            "warning": (
                f"The document's previous content was replaced without a backup copy ({why})."
            ),
        }
        # The clear and the content write both went out.
        assert self._batch_update_execute(docs_svc).call_count == 2
        drive_svc.files.return_value.delete.assert_not_called()

    @pytest.mark.parametrize(("reason", "why"), _FALLBACK_REASONS)
    async def test_permission_or_limit_error_on_copy_then_failed_write_says_no_backup(
        self, reason, why
    ):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {
            "error": (
                f"doc edit failed: edit boom. The document's previous content was cleared "
                f"first and couldn't be backed up ({why}), so the document may be empty "
                f"or partly written."
            ),
            "docId": "doc1",
        }

    @pytest.mark.parametrize("reason", ["rateLimitExceeded", "userRateLimitExceeded"])
    async def test_rate_limit_403_on_copy_still_refuses(self, reason):
        # Drive returns these as 403s too; they mean "try again", not "can't copy here".
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["error"].startswith(
            "Couldn't back up the document before replacing its content, so it was left unchanged"
        )
        self._batch_update_execute(docs_svc).assert_not_called()

    async def test_fallback_reason_with_other_status_still_refuses(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            400, "insufficientFilePermissions"
        )
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert "left unchanged" in result["error"]
        self._batch_update_execute(docs_svc).assert_not_called()

    async def test_no_backup_and_doc_emptied_during_copy_has_no_warning(self):
        # Nothing was cleared, so nothing was lost without a backup.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "insufficientFilePermissions"
        )
        docs_svc.documents.return_value.get.return_value.execute.side_effect = [
            {"title": "My Doc", "body": {"content": [{"endIndex": 50}]}},
            {"title": "My Doc", "body": {"content": [{"endIndex": 2}]}},
        ]
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {"docId": "doc1", "web_link": "https://example.com"}

    async def test_update_doc_from_file_no_backup_warning(self, tmp_path):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "insufficientFilePermissions"
        )
        src = tmp_path / "doc.md"
        src.write_text("# New\n", encoding="utf-8")
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(src), ctx=self._ctx(drive_svc, docs_svc)
        )
        assert result["warning"] == (
            "The document's previous content was replaced without a backup copy "
            "(this account can't add a file to the document's folder)."
        )

    # #1035: cannotCopyFile was measured live (2026-10-14): a writer on a doc whose
    # owner set downloadRestrictions' restrictedForWriters. These replace without a
    # backup only with allow_no_backup=True.
    _OPT_IN_REASONS = (
        ("cannotCopyFile", "the document's sharing settings don't allow this account to copy it"),
        (
            "activeItemCreationLimitExceeded",
            "this account is at its limit for creating Drive items",
        ),
    )

    @pytest.mark.parametrize(("reason", "why"), _OPT_IN_REASONS)
    async def test_opt_in_reason_refuses_by_default_and_names_the_flag(self, reason, why):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        ctx = self._ctx(drive_svc, docs_svc)
        result = await self._write(ctx)
        assert result == {
            "error": (
                f"Couldn't back up the document before replacing its content ({why}), so "
                f"it was left unchanged. To replace it without a backup, retry with "
                f"allow_no_backup=True. Its previous content then can't be recovered with "
                f"export_revision: Docs merges the revision from before the replace into "
                f"the replace's own."
            ),
            "docId": "doc1",
        }
        self._batch_update_execute(docs_svc).assert_not_called()
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_not_called()
        # Never backed up another way (export or download).
        drive_svc.files.return_value.export.assert_not_called()
        drive_svc.files.return_value.export_media.assert_not_called()
        drive_svc.files.return_value.get_media.assert_not_called()

    @staticmethod
    def _capabilities(drive_svc, can_edit=None, error=None):
        """files.get answers a capabilities read with `can_edit` (or raises
        `error`), and the webViewLink lookup as usual."""

        def get(**kwargs):
            request = MagicMock()
            if "capabilities" in kwargs.get("fields", ""):
                if error is not None:
                    request.execute.side_effect = error
                else:
                    request.execute.return_value = {"capabilities": {"canEdit": can_edit}}
            else:
                request.execute.return_value = {"webViewLink": "https://example.com"}
            return request

        drive_svc.files.return_value.get.side_effect = get

    @pytest.mark.parametrize("allow_no_backup", [False, True])
    @pytest.mark.parametrize(("reason", "why"), _OPT_IN_REASONS)
    async def test_opt_in_reason_for_non_editor_says_it_cannot_edit(
        self, reason, why, allow_no_backup
    ):
        # PR #1042 QA round 1: a reader gets cannotCopyFile under
        # copyRequiresWriterPermission, and the flag can't help it.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        self._capabilities(drive_svc, can_edit=False)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1", content="<p>New</p>", allow_no_backup=allow_no_backup, ctx=ctx
        )
        assert result == {
            "error": (
                f"This account can't edit the document, so it was left unchanged "
                f"(Drive also refused the backup copy: {why})."
            ),
            "docId": "doc1",
        }
        self._batch_update_execute(docs_svc).assert_not_called()
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_not_called()

    @pytest.mark.parametrize("allow_no_backup", [False, True])
    async def test_opt_in_reason_for_editor_follows_the_flag(self, allow_no_backup):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "cannotCopyFile"
        )
        self._capabilities(drive_svc, can_edit=True)
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=allow_no_backup,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        if allow_no_backup:
            assert "warning" in result and "error" not in result
        else:
            assert "retry with allow_no_backup=True" in result["error"]

    async def test_unreadable_capabilities_fall_back_to_the_flag(self):
        # The clear's own 4xx would still leave the doc unchanged for a non-editor.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "cannotCopyFile"
        )
        self._capabilities(drive_svc, error=self._reason_error(500, "backendError"))
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert "retry with allow_no_backup=True" in result["error"]

    async def test_capabilities_not_read_for_automatic_or_successful_backup(self):
        for side_effect in (None, self._reason_error(403, "insufficientFilePermissions")):
            drive_svc, docs_svc = self._make_services()
            if side_effect is not None:
                drive_svc.files.return_value.copy.return_value.execute.side_effect = side_effect
            await self._write(self._ctx(drive_svc, docs_svc))
            fields = [
                c.kwargs.get("fields") for c in drive_svc.files.return_value.get.call_args_list
            ]
            assert fields == ["webViewLink"]

    @pytest.mark.parametrize(("reason", "why"), _OPT_IN_REASONS)
    async def test_opt_in_reason_with_flag_replaces_with_warning(self, reason, why):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=True,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert result == {
            "docId": "doc1",
            "web_link": "https://example.com",
            "warning": (
                f"The document's previous content was replaced without a backup copy ({why})."
            ),
        }
        assert self._batch_update_execute(docs_svc).call_count == 2
        drive_svc.files.return_value.copy.return_value.execute.assert_called_once()
        drive_svc.files.return_value.delete.assert_not_called()

    @pytest.mark.parametrize(("reason", "why"), _OPT_IN_REASONS)
    async def test_opt_in_reason_with_flag_then_failed_write_says_no_backup(self, reason, why):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=True,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert result == {
            "error": (
                f"doc edit failed: edit boom. The document's previous content was cleared "
                f"first and couldn't be backed up ({why}), so the document may be empty "
                f"or partly written."
            ),
            "docId": "doc1",
        }

    async def test_opt_in_reason_with_other_status_still_refuses_with_flag(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            400, "cannotCopyFile"
        )
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=True,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert result["error"].startswith(
            "Couldn't back up the document before replacing its content, so it was left unchanged"
        )
        self._batch_update_execute(docs_svc).assert_not_called()

    @pytest.mark.parametrize("reason", ["rateLimitExceeded", "userRateLimitExceeded"])
    async def test_flag_does_not_widen_to_other_copy_failures(self, reason):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, reason
        )
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=True,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert "allow_no_backup" not in result["error"]
        assert result["error"].startswith(
            "Couldn't back up the document before replacing its content, so it was left unchanged"
        )
        self._batch_update_execute(docs_svc).assert_not_called()

    @pytest.mark.parametrize("allow_no_backup", [False, True])
    async def test_flag_does_not_change_automatic_fallback(self, allow_no_backup):
        # #1018's reasons replace without a backup whatever the flag says.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "insufficientFilePermissions"
        )
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=allow_no_backup,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert result["warning"] == (
            "The document's previous content was replaced without a backup copy "
            "(this account can't add a file to the document's folder)."
        )

    async def test_flag_does_not_skip_a_backup_that_succeeds(self):
        drive_svc, docs_svc = self._make_services()
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="<p>New</p>",
            allow_no_backup=True,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        assert "warning" not in result
        drive_svc.files.return_value.copy.return_value.execute.assert_called_once()
        drive_svc.files.return_value.delete.return_value.execute.assert_called_once()

    @pytest.mark.parametrize("allow_no_backup", [False, True])
    async def test_update_doc_from_file_passes_allow_no_backup(self, tmp_path, allow_no_backup):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "cannotCopyFile"
        )
        src = tmp_path / "doc.md"
        src.write_text("# New\n", encoding="utf-8")
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1",
            local_path=str(src),
            allow_no_backup=allow_no_backup,
            ctx=self._ctx(drive_svc, docs_svc),
        )
        if allow_no_backup:
            assert result["warning"] == (
                "The document's previous content was replaced without a backup copy "
                "(the document's sharing settings don't allow this account to copy it)."
            )
        else:
            assert "retry with allow_no_backup=True" in result["error"]
            self._batch_update_execute(docs_svc).assert_not_called()

    async def test_failed_write_after_clear_keeps_backup_and_names_it(self):
        drive_svc, docs_svc = self._make_services()
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        ctx = self._ctx(drive_svc, docs_svc)
        result = await self._write(ctx)
        assert result == {
            "error": (
                "doc edit failed: edit boom. The document's previous content was cleared "
                "first; a full copy of it is kept as 'My Doc (backup before replace)' "
                "(backupId)."
            ),
            "docId": "doc1",
            "backupId": "backup1",
        }
        drive_svc.files.return_value.delete.assert_not_called()
        drive_svc.files.return_value.update.assert_not_called()
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_with("doc1")

    async def test_failed_write_with_images_keeps_image_outcomes_and_backup(self):
        drive_svc, docs_svc = self._make_services()
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        result = await self._write(
            self._ctx(drive_svc, docs_svc), content='<img src="https://example.com/a.png">'
        )
        assert result["backupId"] == "backup1"
        assert result["images"] == [{"src": "https://example.com/a.png"}]

    async def test_rejected_clear_discards_backup_and_reports_unchanged(self):
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = _other_403_error()
        ctx = self._ctx(drive_svc, docs_svc)
        result = await self._write(ctx)
        assert result["docId"] == "doc1"
        assert result["error"].startswith("Couldn't clear the document, so it was left unchanged")
        assert "backupId" not in result
        drive_svc.files.return_value.delete.assert_called_once_with(
            fileId="backup1", supportsAllDrives=True
        )
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_not_called()

    async def test_rejected_clear_reports_backup_removal_failure(self):
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = _other_403_error()
        drive_svc.files.return_value.delete.return_value.execute.side_effect = RuntimeError("gone")
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["error"].startswith("Couldn't clear the document")
        assert result["warning"] == (
            "Couldn't remove the backup copy backup1 made before replacing the content; "
            "delete it manually (gone)."
        )

    async def test_non_http_clear_failure_keeps_backup(self):
        # A transport error doesn't say whether the clear landed, so the backup stays.
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = TimeoutError("timed out")
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["backupId"] == "backup1"
        drive_svc.files.return_value.delete.assert_not_called()

    async def test_cancelled_after_clear_keeps_backup_and_logs_it(self):
        drive_svc, docs_svc = self._make_services()
        started, release = threading.Event(), threading.Event()
        calls = []

        def execute(**kwargs):
            calls.append(kwargs)
            if len(calls) > 1:  # the content write, after the clear
                started.set()
                release.wait(5)
            return {}

        self._batch_update_execute(docs_svc).side_effect = execute
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(content_module, "logger") as mock_logger:
            async with anyio.create_task_group() as tg:
                tg.start_soon(partial(self._write, ctx))
                await anyio.to_thread.run_sync(started.wait, 5)
                tg.cancel_scope.cancel()
                release.set()
        drive_svc.files.return_value.delete.assert_not_called()
        mock_logger.warning.assert_called_once_with(
            "Replacing doc %s was cancelled; kept its backup copy %s", "doc1", "backup1"
        )

    async def test_cancelled_during_revoke_after_full_replace_discards_backup(self):
        # PR #1029 QA round 1 (reproduced live): a cancellation held off by the
        # image-share revoke lands after the new content fully landed. The doc was
        # replaced, so the backup is removed, not kept as if the write were partial.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webViewLink": "https://example.com",
            "webContentLink": "https://drive.google.com/uc?id=file1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        started, release = threading.Event(), threading.Event()

        def revoke(**kwargs):
            started.set()
            release.wait(5)
            return {}

        drive_svc.permissions.return_value.delete.return_value.execute.side_effect = revoke
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(content_module, "logger") as mock_logger:
            async with anyio.create_task_group() as tg:
                tg.start_soon(partial(self._write, ctx, '<img src="drive:file1">'))
                await anyio.to_thread.run_sync(started.wait, 5)
                tg.cancel_scope.cancel()
                release.set()
        drive_svc.files.return_value.delete.assert_called_once_with(
            fileId="backup1", supportsAllDrives=True
        )
        kept = [c for c in mock_logger.warning.call_args_list if "kept its backup" in c.args[0]]
        assert kept == []

    async def test_cancelled_mid_clear_marks_doc_dirty_after_clear_lands(self):
        # #907: the clear's worker thread still commits after the cancellation
        # unwinds, so the doc is marked dirty again once it does.
        drive_svc, docs_svc = self._make_services()
        started, release, landed = threading.Event(), threading.Event(), []

        def execute(**kwargs):
            started.set()
            release.wait(5)
            landed.append(True)
            return {}

        self._batch_update_execute(docs_svc).side_effect = execute
        ctx = self._ctx(drive_svc, docs_svc)
        dirty_after_landing = []
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.side_effect = lambda doc_id: (
            dirty_after_landing.append((doc_id, bool(landed)))
        )
        async with anyio.create_task_group() as tg:
            tg.start_soon(partial(self._write, ctx))
            await anyio.to_thread.run_sync(started.wait, 5)
            tg.cancel_scope.cancel()
        assert ("doc1", True) not in dirty_after_landing
        release.set()
        with anyio.fail_after(2):
            while ("doc1", True) not in dirty_after_landing:
                await anyio.sleep(0.01)

    async def test_local_image_upload_marks_folder_dirty(self, tmp_path):
        # #666: the image is uploaded into the server's default folder, whose
        # listing then changed.
        img = tmp_path / "pixel.png"
        img.write_bytes(_make_png_bytes(2, 2))
        drive_svc, docs_svc = self._make_services(end_index=2)
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "up1",
            "webContentLink": "https://drive.google.com/uc?id=up1",
        }
        drive_svc.permissions.return_value.create.return_value.execute.return_value = {
            "id": "perm1"
        }
        ctx = _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            drive_folder_cache=MagicMock(),
            folder_id="folder1",
        )
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1", content=f"![Pixel]({img})", content_format="markdown", ctx=ctx
        )
        assert result["images"] == [{"src": str(img), "fileId": "up1", "shared": False}]
        ctx.request_context.lifespan_context.drive_folder_cache.mark_dirty.assert_called_once_with(
            "folder1"
        )

    async def test_update_doc_from_file_failed_write_names_backup(self, tmp_path):
        source = tmp_path / "doc.md"
        source.write_text("# New\n")
        drive_svc, docs_svc = self._make_services()
        self._fail_content_write(docs_svc, RuntimeError("edit boom"))
        result = await _docs_tools["update_doc_from_file"](
            doc_id="doc1", local_path=str(source), ctx=self._ctx(drive_svc, docs_svc)
        )
        assert result["backupId"] == "backup1"
        assert result["error"].startswith("doc edit failed: edit boom. ")

    # PR #1017 QA round 1.

    @staticmethod
    def _http_error(status):
        return HttpError(resp=MagicMock(status=status), content=b'{"error": {"message": "x"}}')

    async def test_5xx_on_clear_keeps_backup_and_says_may_have_cleared(self):
        # A 5xx doesn't say whether the clear ran; Sky reproduced one that had.
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = self._http_error(503)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await self._write(ctx)
        assert result["backupId"] == "backup1"
        assert "may have been cleared" in result["error"]
        drive_svc.files.return_value.delete.assert_not_called()
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_429_on_clear_is_rejected(self):
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = self._http_error(429)
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["error"].startswith("Couldn't clear the document, so it was left unchanged")
        drive_svc.files.return_value.delete.assert_called_once()

    async def test_non_http_clear_failure_says_may_have_cleared(self):
        drive_svc, docs_svc = self._make_services()
        self._batch_update_execute(docs_svc).side_effect = ConnectionRefusedError()
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["error"] == (
            "doc edit failed: ConnectionRefusedError. The document's previous content may "
            "have been cleared; a full copy of it is kept as "
            "'My Doc (backup before replace)' (backupId)."
        )

    async def test_clear_uses_end_index_read_after_the_copy(self):
        # The doc grew while the copy ran: the clear must cover the new text too.
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.side_effect = [
            {"title": "My Doc", "body": {"content": [{"endIndex": 50}]}},
            {"title": "My Doc", "body": {"content": [{"endIndex": 80}]}},
        ]
        await self._write(self._ctx(drive_svc, docs_svc))
        clear = docs_svc.documents.return_value.batchUpdate.call_args_list[0].kwargs["body"]
        assert clear["requests"][-1]["deleteContentRange"]["range"] == {
            "startIndex": 1,
            "endIndex": 79,
        }

    async def test_doc_emptied_during_copy_is_not_cleared_but_backup_still_named(self):
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.side_effect = [
            {"title": "My Doc", "body": {"content": [{"endIndex": 50}]}},
            {"title": "My Doc", "body": {"content": [{"endIndex": 2}]}},
        ]
        self._batch_update_execute(docs_svc).side_effect = RuntimeError("edit boom")
        result = await self._write(self._ctx(drive_svc, docs_svc))
        # Only the content write was sent, no clear.
        assert self._batch_update_execute(docs_svc).call_count == 1
        assert result["error"] == (
            "doc edit failed: edit boom. A full copy of the document from before this call "
            "is kept as 'My Doc (backup before replace)' (backupId)."
        )

    async def test_reread_failure_discards_backup_and_leaves_doc_unchanged(self):
        drive_svc, docs_svc = self._make_services()
        docs_svc.documents.return_value.get.return_value.execute.side_effect = [
            {"title": "My Doc", "body": {"content": [{"endIndex": 50}]}},
            RuntimeError("read boom"),
        ]
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result["error"] == (
            "Couldn't clear the document, so it was left unchanged: read boom"
        )
        self._batch_update_execute(docs_svc).assert_not_called()
        drive_svc.files.return_value.delete.assert_called_once()

    async def test_copy_retried_on_429(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = [
            self._http_error(429),
            self._backup(),
        ]
        with patch.object(content_module.anyio, "sleep", new_callable=AsyncMock) as mock_sleep:
            result = await self._write(self._ctx(drive_svc, docs_svc))
        assert "error" not in result
        assert drive_svc.files.return_value.copy.return_value.execute.call_count == 2
        mock_sleep.assert_called_once_with(1)

    async def test_copy_5xx_not_retried_and_names_possible_copy(self):
        # The copy may exist despite the 5xx; a retry would make a second one.
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._http_error(503)
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert drive_svc.files.return_value.copy.return_value.execute.call_count == 1
        assert result["error"].endswith(
            ". A copy named 'My Doc (backup before replace)' may still have been created "
            "next to the document; check for it and delete it"
        )
        self._batch_update_execute(docs_svc).assert_not_called()

    async def test_copy_4xx_does_not_mention_possible_copy(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = _other_403_error()
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert "may still have been created" not in result["error"]

    async def test_copy_timeout_is_bounded_and_names_possible_copy(self):
        drive_svc, docs_svc = self._make_services()
        release = threading.Event()

        def stalled(**kwargs):
            release.wait(5)
            return self._backup()

        drive_svc.files.return_value.copy.return_value.execute.side_effect = stalled
        try:
            with patch.object(content_module, "_BACKUP_COPY_TIMEOUT", 0.2):
                result = await self._write(self._ctx(drive_svc, docs_svc))
        finally:
            release.set()
        assert result["error"].startswith(
            "Couldn't back up the document before replacing its content, so it was left "
            "unchanged: TimeoutError. A copy named"
        )
        self._batch_update_execute(docs_svc).assert_not_called()

    async def test_link_lookup_failure_still_removes_backup_and_dirties_cache(self):
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.get.return_value.execute.side_effect = RuntimeError("get boom")
        ctx = self._ctx(drive_svc, docs_svc)
        with pytest.raises(RuntimeError, match="get boom"):
            await self._write(ctx)
        drive_svc.files.return_value.delete.assert_called_once_with(
            fileId="backup1", supportsAllDrives=True
        )
        # The doc was already replaced (PR #1017 QA round 2).
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_link_lookup_failure_after_no_backup_replace_still_reports_it(self):
        # The content was replaced with no backup; a lookup error alone wouldn't
        # tell the caller the old content is gone (PR #1034 QA round 1).
        drive_svc, docs_svc = self._make_services()
        drive_svc.files.return_value.copy.return_value.execute.side_effect = self._reason_error(
            403, "insufficientFilePermissions"
        )
        lookup_error = RuntimeError("get boom")
        drive_svc.files.return_value.get.return_value.execute.side_effect = lookup_error
        ctx = self._ctx(drive_svc, docs_svc)
        with pytest.raises(RuntimeError) as excinfo:
            await self._write(ctx)
        assert str(excinfo.value) == (
            "The document's previous content was replaced without a backup copy "
            "(this account can't add a file to the document's folder). The new content "
            "was written, but looking up the document's link failed: get boom"
        )
        assert excinfo.value.__cause__ is lookup_error
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_backup_removal_and_link_lookup_run_together(self):
        drive_svc, docs_svc = self._make_services()
        both = threading.Barrier(2, timeout=5)

        def delete_execute(**kwargs):
            both.wait()
            return {}

        def get_execute(**kwargs):
            both.wait()
            return {"webViewLink": "https://example.com"}

        drive_svc.files.return_value.delete.return_value.execute.side_effect = delete_execute
        drive_svc.files.return_value.get.return_value.execute.side_effect = get_execute
        result = await self._write(self._ctx(drive_svc, docs_svc))
        assert result == {"docId": "doc1", "web_link": "https://example.com"}


class TestConvertBeforeTouchingDoc:
    """#1240: the content is converted (Markdown → HTML → AST → requests) off the
    event loop before a doc is created, read, copied, or cleared, so a conversion
    that raises or is cancelled leaves the doc as it was."""

    def _make_services(self, end_index=50):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc123",
            "name": "Doc",
            "parents": ["folder1"],
            "webViewLink": "https://example.com",
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {
            "webViewLink": "https://example.com"
        }
        drive_svc.files.return_value.copy.return_value.execute.return_value = {
            "id": "backup1",
            "name": "My Doc (backup before replace)",
            "capabilities": {"canDelete": True},
        }
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "title": "My Doc",
            "body": {"content": [{"endIndex": end_index}]},
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            drive_folder_cache=MagicMock(),
            folder_id=None,
        )

    @staticmethod
    def _assert_untouched(drive_svc, docs_svc):
        docs_svc.documents.return_value.get.return_value.execute.assert_not_called()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.assert_not_called()
        drive_svc.files.return_value.copy.return_value.execute.assert_not_called()
        drive_svc.files.return_value.create.return_value.execute.assert_not_called()

    @staticmethod
    async def _replace(tool, ctx, tmp_path, content="# New\n\ntext\n", **kwargs):
        if tool == "write_doc_content":
            return await _docs_tools[tool](
                doc_id="doc1", content=content, content_format="markdown", ctx=ctx, **kwargs
            )
        src = tmp_path / "notes.md"
        src.write_text(content)
        return await _docs_tools[tool](doc_id="doc1", local_path=str(src), ctx=ctx, **kwargs)

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    @pytest.mark.parametrize("allow_no_backup", [False, True])
    async def test_conversion_error_leaves_doc_unchanged(self, tool, allow_no_backup, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        boom = RuntimeError("parser broke")
        with (
            patch.object(content_module, "_convert_doc_content", side_effect=boom),
            patch.object(content_module, "logger") as mock_logger,
        ):
            result = await self._replace(tool, ctx, tmp_path, allow_no_backup=allow_no_backup)
        # Returned, not raised, so the traceback is logged instead (PR #1296 QA round 1).
        assert mock_logger.error.call_args.kwargs["exc_info"] is boom
        assert result == {
            "error": (
                "Couldn't convert the content, so the document was left unchanged: "
                "RuntimeError: parser broke"
            ),
            "docId": "doc1",
        }
        self._assert_untouched(drive_svc, docs_svc)

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    async def test_cancelled_conversion_leaves_doc_unchanged(self, tool, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        started, release = threading.Event(), threading.Event()
        real_convert = content_module._convert_doc_content

        def blocking_convert(*args):
            started.set()
            release.wait(5)
            return real_convert(*args)

        with patch.object(content_module, "_convert_doc_content", side_effect=blocking_convert):
            async with anyio.create_task_group() as tg:
                tg.start_soon(partial(self._replace, tool, ctx, tmp_path))
                await anyio.to_thread.run_sync(started.wait, 5)
                tg.cancel_scope.cancel()
                release.set()
        self._assert_untouched(drive_svc, docs_svc)

    @pytest.mark.parametrize("tool", ["create_doc", "create_doc_from_file"])
    async def test_conversion_error_creates_no_doc(self, tool, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        boom = RuntimeError("parser broke")
        with (
            patch.object(content_module, "_convert_doc_content", side_effect=boom),
            patch.object(content_module, "logger") as mock_logger,
        ):
            if tool == "create_doc":
                result = await _docs_tools[tool](
                    title="Doc", content="# Hi\n", content_format="markdown", ctx=ctx
                )
            else:
                src = tmp_path / "notes.md"
                src.write_text("# Hi\n")
                result = await _docs_tools[tool](local_path=str(src), ctx=ctx)
        assert result == {
            "error": (
                "Couldn't convert the content, so no document was created: "
                "RuntimeError: parser broke"
            )
        }
        assert mock_logger.error.call_args.kwargs["exc_info"] is boom
        self._assert_untouched(drive_svc, docs_svc)

    # 51 rows by 1000 columns: one colspan widens every row the padding fills (#1858).
    _TOO_LARGE_TABLE = (
        '<table><tr><td colspan="1000">a</td></tr>' + "<tr><td>b</td></tr>" * 50 + "</table>"
    )
    _TOO_LARGE_MESSAGE = (
        "A table of 51 rows by 1000 columns, counting the cells its colspan and rowspan "
        "attributes cover, is over the limit of 50,000 cells for one table. The content "
        "wasn't converted, so "
    )

    async def test_too_large_table_leaves_doc_unchanged(self, tmp_path):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(content_module, "logger") as mock_logger:
            result = await _docs_tools["write_doc_content"](
                doc_id="doc1", content=self._TOO_LARGE_TABLE, content_format="html", ctx=ctx
            )
        # The caller's content, not a bug: no traceback logged as one.
        mock_logger.error.assert_not_called()
        assert result == {
            "error": self._TOO_LARGE_MESSAGE + "the document was left unchanged.",
            "docId": "doc1",
        }
        self._assert_untouched(drive_svc, docs_svc)

    async def test_too_large_table_creates_no_doc(self):
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        with patch.object(content_module, "logger") as mock_logger:
            result = await _docs_tools["create_doc"](
                title="Doc", content=self._TOO_LARGE_TABLE, content_format="html", ctx=ctx
            )
        mock_logger.error.assert_not_called()
        assert result == {"error": self._TOO_LARGE_MESSAGE + "no document was created."}
        self._assert_untouched(drive_svc, docs_svc)

    @pytest.mark.parametrize("content_format", ["markdown", "html"])
    async def test_whole_conversion_runs_off_the_event_loop(self, content_format, tmp_path):
        # Kit's #1240 comment: html_to_ast and the request walk ran on the loop too.
        drive_svc, docs_svc = self._make_services(end_index=2)
        ctx = self._ctx(drive_svc, docs_svc)
        loop_thread = threading.get_ident()
        threads = []
        real = {
            name: getattr(content_module, name)
            for name in ("_md_to_html", "html_to_ast", "ast_to_requests")
        }

        def recording(name):
            def call(*args, **kwargs):
                threads.append((name, threading.get_ident()))
                return real[name](*args, **kwargs)

            return call

        content = "# Hi\n\ntext\n" if content_format == "markdown" else "<h1>Hi</h1><p>text</p>"
        with (
            patch.object(content_module, "_md_to_html", recording("_md_to_html")),
            patch.object(content_module, "html_to_ast", recording("html_to_ast")),
            patch.object(content_module, "ast_to_requests", recording("ast_to_requests")),
        ):
            result = await _docs_tools["write_doc_content"](
                doc_id="doc1", content=content, content_format=content_format, ctx=ctx
            )
        assert "error" not in result
        expected = {"html_to_ast", "ast_to_requests"}
        if content_format == "markdown":
            expected.add("_md_to_html")
        assert {name for name, _ in threads} == expected
        assert all(ident != loop_thread for _, ident in threads)

    async def test_unresolved_images_requests_match_their_fallback_text(self, tmp_path):
        # Requests are built before the images resolve, with a placeholder for every
        # image; an unresolved one's request is replaced by its fallback text, which
        # carries its own style request, and the image's style request is dropped
        # (#1099). The result must be what ast_to_requests builds with every image,
        # with exactly that swap made at each unresolved image's position.
        drive_svc, docs_svc = self._make_services()
        ctx = self._ctx(drive_svc, docs_svc)
        missing = str(tmp_path / "missing.png")
        good = "https://example.com/good.png"
        content = (
            f"Before\n\n[![Bad]({missing})](https://example.com/bad-link)\n\n"
            f"[![Good]({good})](https://example.com/good-link)\n\n![Bad2]({missing})\n\nAfter"
        )
        result = await _docs_tools["create_doc"](
            title="Doc", content=content, content_format="markdown", ctx=ctx
        )
        assert [("error" in o) for o in result["images"]] == [True, False, True]
        assert [o.get("fallback_text") for o in result["images"]] == ["Bad", None, "Bad2"]

        nodes = html_to_ast(_md_to_html(content))
        images = extract_images(nodes)
        uris = {id(img): f"urn:test:{i}" for i, img in enumerate(images)}
        styles: dict[int, list[dict]] = {}
        built, _ = ast_to_requests(nodes, 1, uris, image_styles=styles)
        bad = {uris[id(images[0])]: images[0], uris[id(images[2])]: images[2]}
        bad_links = {
            id(style)
            for r in built
            if r.get("insertInlineImage", {}).get("uri") in bad
            for style in styles[id(r)]
        }
        expected = []
        for r in built:
            uri = r.get("insertInlineImage", {}).get("uri")
            if id(r) in bad_links:
                continue
            if uri in bad:
                position = r["insertInlineImage"]["location"]["index"]
                expected.extend(image_fallback_requests(bad[uri], position))
            elif uri is not None:
                expected.append({"insertInlineImage": {**r["insertInlineImage"], "uri": good}})
            else:
                expected.append(r)
        sent = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]["requests"]
        assert sent == expected
        links_sent = [
            r["updateTextStyle"]["textStyle"]["link"]["url"]
            for r in sent
            if "link" in r.get("updateTextStyle", {}).get("textStyle", {})
        ]
        # The bad image's link now sits on its fallback text, once.
        assert links_sent.count("https://example.com/bad-link") == 1
        assert "https://example.com/good-link" in links_sent


def _build_doc_body(paragraph_runs: list[list[str]]) -> tuple[dict, list[tuple[int, str]]]:
    """Build a synthetic Docs API body from a list of paragraphs, each a list of
    textRun content strings (the last run of a paragraph should end in "\\n",
    matching how the real API terminates a paragraph). Returns (doc, paragraphs)
    where paragraphs is [(start_index, concatenated_text), ...] for computing
    expected offsets in tests without hand-counting characters."""
    idx = 1
    content = []
    paragraphs = []
    for runs in paragraph_runs:
        para_start = idx
        elements = []
        for text in runs:
            elements.append(
                {"startIndex": idx, "endIndex": idx + len(text), "textRun": {"content": text}}
            )
            idx += len(text)
        content.append(
            {"startIndex": para_start, "endIndex": idx, "paragraph": {"elements": elements}}
        )
        paragraphs.append((para_start, "".join(runs)))
    return {"body": {"content": content}}, paragraphs


class TestFindInDoc:
    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc)

    def _docs_svc(self, doc):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = doc
        return docs_svc

    async def test_docs_api_error_returns_error_dict(self):
        # Regression: documents().get() had no try/except, unlike every sibling
        # tool in this file — an invalid doc_id raised instead of returning
        # {"error": ...}.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.side_effect = HttpError(
            resp=MagicMock(status=404), content=b'{"error": {"message": "not found"}}'
        )
        ctx = self._ctx(docs_svc)

        result = await _docs_tools["find_in_doc"](doc_id="missing", query="x", ctx=ctx)

        assert "error" in result

    async def test_courier_new_paragraph_soft_breaks_restored_to_newlines(self):
        # #731 (found in QA on #719's own PR): _collect_doc_paragraphs (which
        # find_in_doc uses) yielded a Courier-New run's content unmodified —
        # a multi-line code block written by #719's fix leaked a literal "\v"
        # (U+000B) into matched_text/context instead of the original "\n".
        style = {"weightedFontFamily": {"fontFamily": "Courier New"}}
        para = {
            "elements": [
                {
                    "startIndex": 1,
                    "textRun": {"content": "line1\vneedle\vline3\n", "textStyle": style},
                }
            ]
        }
        doc = {"body": {"content": [{"startIndex": 1, "endIndex": 19, "paragraph": para}]}}
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

        assert len(results) == 1
        assert "\v" not in results[0]["context"]
        assert results[0]["context"] == "line1\nneedle\nline3"

    async def test_match_offset_after_astral_character_is_utf16_correct(self):
        # Regression: offsets used to be computed via enumerate() over Python
        # characters (code points). "😀" is 1 Python character but 2 UTF-16
        # units — a match after it must land 1 unit further than naive
        # code-point counting would put it.
        doc, _ = _build_doc_body([["hi 😀 needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

        assert len(results) == 1
        # "hi 😀 " is 5 Python chars before "needle" starts, so naive
        # code-point math (the old, buggy behavior) would put start_index at
        # 1 + 5 = 6. "😀" actually costs 2 UTF-16 units instead of 1, so the
        # correct start_index is one further, at 7.
        assert results[0]["start_index"] == 7

    async def test_literal_case_insensitive_by_default(self):
        doc, paragraphs = _build_doc_body([["Hello World\n"], ["another hello here\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="hello", ctx=ctx)

        assert len(results) == 2
        p0_start, _p0_text = paragraphs[0]
        p1_start, p1_text = paragraphs[1]
        assert results[0]["start_index"] == p0_start
        assert results[0]["end_index"] == p0_start + len("Hello")
        assert results[0]["matched_text"] == "Hello"
        assert results[0]["context"] == "Hello World"
        assert results[1]["start_index"] == p1_start + p1_text.index("hello")
        assert results[1]["matched_text"] == "hello"

    async def test_case_sensitive_excludes_different_case(self):
        doc, _ = _build_doc_body([["Hello World\n"], ["another hello here\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="hello", case_sensitive=True, ctx=ctx
        )

        assert len(results) == 1
        assert results[0]["matched_text"] == "hello"

    async def test_no_match_returns_empty_list(self):
        doc, _ = _build_doc_body([["Hello World\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="missing", ctx=ctx)

        assert results == []

    async def test_regex_query(self):
        doc, paragraphs = _build_doc_body(
            [["Contact: ", "test@example.com", " or admin@example.com\n"]]
        )
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](
            doc_id="doc1", query=r"[\w.]+@[\w.]+", regex=True, ctx=ctx
        )

        assert [r["matched_text"] for r in results] == ["test@example.com", "admin@example.com"]
        para_start, para_text = paragraphs[0]
        assert results[0]["start_index"] == para_start + para_text.index("test@example.com")

    async def test_invalid_regex_returns_error(self):
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="(unclosed", regex=True, ctx=ctx
        )

        assert result["error"].startswith("Invalid regex: missing )")

    @pytest.mark.parametrize("query", ["a{99999999999999999999}", "(" * 5000 + ")" * 5000])
    async def test_regex_re_cannot_compile_returns_error(self, query):
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        result = await _docs_tools["find_in_doc"](doc_id="doc1", query=query, regex=True, ctx=ctx)

        assert result["error"].startswith("Invalid regex:")

    async def test_pathological_regex_times_out_without_blocking_the_loop(self, monkeypatch):
        # #1847: (a+)+b on a long run of a's takes exponential time.
        monkeypatch.setattr(regex_search, "REGEX_TIMEOUT_SECONDS", 1.0)
        doc, _ = _build_doc_body([["a" * 60 + "\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        search = asyncio.create_task(
            _docs_tools["find_in_doc"](doc_id="doc1", query="(a+)+b", regex=True, ctx=ctx)
        )
        ticks = 0
        while not search.done():
            await asyncio.sleep(0.01)
            ticks += 1

        result = await search
        assert "regex search took longer than 1 seconds" in result["error"]
        assert ticks > 20

    async def test_regex_offsets_after_astral_and_unpaired_characters(self):
        # The second emoji is split across two runs, so its halves stay two characters.
        doc, _ = _build_doc_body([["hi \U0001f600 \ud83d", "\ude00 \ud83d needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        literal = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)
        results = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="ne+dle", regex=True, ctx=ctx
        )

        assert results == literal
        assert len(results) == 1

    async def test_regex_case_sensitivity_and_max_results(self):
        doc, _ = _build_doc_body([["Aa\n"], ["aa\n"]])
        ctx = self._ctx(self._docs_svc(doc))
        find = _docs_tools["find_in_doc"]

        insensitive = await find(doc_id="doc1", query="[a]", regex=True, max_results=3, ctx=ctx)
        sensitive = await find(doc_id="doc1", query="[a]", regex=True, case_sensitive=True, ctx=ctx)

        assert [r["matched_text"] for r in insensitive] == ["A", "a", "a"]
        assert [r["matched_text"] for r in sensitive] == ["a", "a", "a"]

    async def test_regex_search_that_cannot_start_returns_error(self, monkeypatch):
        monkeypatch.setattr(regex_search.sys, "executable", "/nonexistent/python")
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        result = await _docs_tools["find_in_doc"](doc_id="doc1", query="t", regex=True, ctx=ctx)

        assert "could not start" in result["error"]

    async def test_regex_searches_at_once_are_capped(self, monkeypatch):
        lock = threading.Lock()
        running = peak = 0

        def search(*args):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1
            return []

        monkeypatch.setattr(content_module, "search_regex", search)
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))
        find = _docs_tools["find_in_doc"]

        await asyncio.gather(
            *(find(doc_id="doc1", query="t", regex=True, ctx=ctx) for _ in range(6))
        )

        assert peak == content_module._MAX_REGEX_SEARCHES

    async def test_a_search_waiting_for_a_busy_slot_errors_once_the_wait_is_over(self, monkeypatch):
        # #1907: waiting for one of the _MAX_REGEX_SEARCHES slots had no time
        # limit, so two searches that keep hitting the 5-second stop over and
        # over could park every other search for as long as they kept coming —
        # before #1886 a large literal search ran in process, in milliseconds.
        monkeypatch.setattr(content_module, "_SEARCH_SLOT_WAIT_SECONDS", 0.05, raising=False)
        limiter = content_module._regex_limiter()
        held = []
        both_slots_held = asyncio.Event()

        async def hold_a_slot():
            await limiter.acquire()
            held.append(1)
            if len(held) == content_module._MAX_REGEX_SEARCHES:
                both_slots_held.set()
            try:
                await asyncio.sleep(1)
            finally:
                limiter.release()

        holders = [asyncio.ensure_future(hold_a_slot()) for _ in range(2)]
        await both_slots_held.wait()
        try:
            doc, _ = _build_doc_body([["text\n"]])
            ctx = self._ctx(self._docs_svc(doc))
            started = time.monotonic()
            result = await _docs_tools["find_in_doc"](
                doc_id="doc1", query="text", regex=True, ctx=ctx
            )
            waited = time.monotonic() - started
        finally:
            for holder in holders:
                holder.cancel()
            await asyncio.gather(*holders, return_exceptions=True)

        assert isinstance(result, dict), "the search ran instead of giving up on the busy slots"
        assert "could not start" in result["error"]
        assert "busy" in result["error"]
        assert waited < 1, f"the wait limit wasn't enforced ({waited:.2f} s)"

    async def test_a_search_that_waits_and_gets_a_slot_still_runs(self):
        # #1907: the wait limit must not eat searches that get a slot — here
        # both slots are held for a moment, then freed, and the queued search
        # proceeds with its results intact.
        limiter = content_module._regex_limiter()

        async def hold_a_slot():
            await limiter.acquire()
            try:
                await asyncio.sleep(0.1)
            finally:
                limiter.release()

        holders = [asyncio.ensure_future(hold_a_slot()) for _ in range(2)]
        doc, _ = _build_doc_body([["needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", regex=True, ctx=ctx
        )

        await asyncio.gather(*holders)
        assert [r["matched_text"] for r in results] == ["needle"]

    async def test_a_search_queued_behind_two_that_hit_the_time_limit_still_runs(self, monkeypatch):
        # #1941: a search stopped at its limit holds its slot a little longer, while
        # the child is killed, so a wait equal to the limit gave up just too soon.
        # The limit is shortened here; the wait keeps its real margin over it.
        margin = content_module._SEARCH_SLOT_WAIT_SECONDS - regex_search.REGEX_TIMEOUT_SECONDS
        monkeypatch.setattr(regex_search, "REGEX_TIMEOUT_SECONDS", 1.0)
        monkeypatch.setattr(content_module, "_SEARCH_SLOT_WAIT_SECONDS", 1.0 + margin)
        real_search = regex_search.search_regex

        def search(query, *args):
            # The queued search isn't run for real: a slow child start on a loaded
            # machine could pass the shortened limit.
            return [(0, 0, 1)] if query == "queued" else real_search(query, *args)

        monkeypatch.setattr(content_module, "search_regex", search)
        doc, _ = _build_doc_body([["a" * 60 + "\n"]])
        ctx = self._ctx(self._docs_svc(doc))
        find = _docs_tools["find_in_doc"]
        limiter = content_module._regex_limiter()

        holders = [
            asyncio.create_task(find(doc_id="doc1", query="(a+)+b", regex=True, ctx=ctx))
            for _ in range(content_module._MAX_REGEX_SEARCHES)
        ]
        while limiter.available_tokens:
            await asyncio.sleep(0)
        results = await find(doc_id="doc1", query="queued", regex=True, ctx=ctx)
        stopped = await asyncio.gather(*holders)

        assert all("took longer than 1 seconds" in r["error"] for r in stopped)
        assert isinstance(results, list), results
        assert [r["matched_text"] for r in results] == ["a"]

    async def test_literal_search_stops_reading_at_max_results(self, monkeypatch):
        read = []

        def paragraphs(content):
            for i in range(5):
                read.append(i)
                yield "a\n", [1, 2]

        monkeypatch.setattr(content_module, "_collect_doc_paragraphs", paragraphs)
        ctx = self._ctx(self._docs_svc({}))

        await _docs_tools["find_in_doc"](doc_id="doc1", query="a", max_results=1, ctx=ctx)

        assert read == [0, 1]

    async def test_a_long_literal_search_runs_in_the_child_process(self, monkeypatch):
        # #1867: past the work limit a literal search joins the regex search in
        # the child process, with the query read as text to match, not a pattern.
        import re

        calls = []

        def search(*args):
            calls.append(args)
            return [(0, 0, 3)]

        monkeypatch.setattr(content_module, "_LITERAL_SEARCH_WORK_LIMIT", 0)
        monkeypatch.setattr(content_module, "search_regex", search)
        doc, _ = _build_doc_body([["needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

        assert [r["matched_text"] for r in results] == ["nee"]
        assert calls == [("needle", re.IGNORECASE, ["needle\n"], 50, True)]

    async def test_a_short_literal_search_never_starts_a_child(self, monkeypatch):
        monkeypatch.setattr(regex_search.sys, "executable", "/nonexistent/python")
        doc, _ = _build_doc_body([["needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

        assert [r["matched_text"] for r in results] == ["needle"]

    async def test_a_long_literal_search_times_out_without_blocking_the_loop(self, monkeypatch):
        # #1867: "a" * 5000 + "b" over 10,000,000 a's. The 100,000-character
        # version completed inside the 1-second timeout on fast CI runners, so
        # the search never reached the error path; 10 million characters times
        # the 5,001-character literal is ~50 billion byte comparisons, which
        # cannot finish within a second on any machine.
        monkeypatch.setattr(regex_search, "REGEX_TIMEOUT_SECONDS", 1.0)
        monkeypatch.setattr(content_module, "_LITERAL_SEARCH_WORK_LIMIT", 0)
        doc, _ = _build_doc_body([["a" * 10000000 + "\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        search = asyncio.create_task(
            _docs_tools["find_in_doc"](doc_id="doc1", query="a" * 5000 + "b", ctx=ctx)
        )
        ticks = 0
        while not search.done():
            await asyncio.sleep(0.01)
            ticks += 1

        result = await search
        assert "text search took longer than 1 seconds" in result["error"]
        assert ticks > 20

    async def test_the_child_literal_search_offsets_after_astral_and_unpaired_characters(
        self, monkeypatch
    ):
        # The child reads the text through JSON with surrogatepass, so the emoji
        # split across two runs comes back with the same offsets (#1867).
        monkeypatch.setattr(content_module, "_LITERAL_SEARCH_WORK_LIMIT", 0)
        doc, _ = _build_doc_body([["hi \U0001f600 \ud83d", "\ude00 \ud83d needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))
        find = _docs_tools["find_in_doc"]

        child = await find(doc_id="doc1", query="needle", ctx=ctx)
        monkeypatch.setattr(content_module, "_LITERAL_SEARCH_WORK_LIMIT", 10_000_000)
        in_process = await find(doc_id="doc1", query="needle", ctx=ctx)

        assert child == in_process
        assert len(child) == 1

    async def test_regex_search_that_dies_returns_error(self, monkeypatch, caplog):
        monkeypatch.setattr(regex_search, "__file__", "/nonexistent/regex_search.py")
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        result = await _docs_tools["find_in_doc"](doc_id="doc1", query="t", regex=True, ctx=ctx)

        assert "The regex search failed (exit code" in result["error"]
        assert "can't open file" in caplog.text

    async def test_a_literal_search_that_dies_says_text_not_regex(self, monkeypatch, caplog):
        # #1908: a long literal search's failure path kept the regex wording;
        # its timeout and cannot-start messages already said "text".
        monkeypatch.setattr(content_module, "_LITERAL_SEARCH_WORK_LIMIT", 0)
        monkeypatch.setattr(regex_search, "__file__", "/nonexistent/regex_search.py")
        doc, _ = _build_doc_body([["text\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        result = await _docs_tools["find_in_doc"](doc_id="doc1", query="text", ctx=ctx)

        assert "The text search failed (exit code" in result["error"]
        assert "regex" not in result["error"]
        assert "find_in_doc's text search process failed" in caplog.text

    async def test_zero_length_regex_match_is_skipped(self):
        doc, _ = _build_doc_body([["hello\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="z*", regex=True, ctx=ctx)

        assert results == []

    async def test_max_results_truncates(self):
        doc, _ = _build_doc_body([["aaaa\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="a", max_results=2, ctx=ctx)

        assert len(results) == 2

    async def test_searches_table_cell_text(self):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "content": [
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {
                                                                "startIndex": 5,
                                                                "endIndex": 21,
                                                                "textRun": {
                                                                    "content": "needle in cell\n"
                                                                },
                                                            }
                                                        ]
                                                    }
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        ctx = self._ctx(self._docs_svc(doc))

        results = await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

        assert len(results) == 1
        assert results[0]["start_index"] == 5
        assert results[0]["matched_text"] == "needle"

    async def test_oversized_result_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        doc, _ = _build_doc_body([["needle needle needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))

        with pytest.raises(ValueError, match="safety cap"):
            await _docs_tools["find_in_doc"](doc_id="doc1", query="needle", ctx=ctx)

    async def test_local_path_bypasses_cap_and_writes_results(self, tmp_path, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        doc, _ = _build_doc_body([["needle needle needle\n"]])
        ctx = self._ctx(self._docs_svc(doc))
        dest = tmp_path / "out.json"

        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", local_path=str(dest), ctx=ctx
        )

        assert result["local_path"] == str(dest)
        assert result["match_count"] == 3
        written = json.loads(dest.read_text())
        assert len(written) == 3


class TestFailedInsertImageRequestIndex:
    """#510: matched against the structured response (status + JSON body's
    error.message), not HttpError's own display formatting."""

    @staticmethod
    def _error(status: int, content: bytes) -> HttpError:
        resp = MagicMock()
        resp.status = status
        resp.reason = "Bad Request"
        return HttpError(resp=resp, content=content)

    def test_extracts_index_from_json_body(self):
        # Body shape as captured live against the real Docs API.
        body = {
            "error": {
                "code": 400,
                "message": "Invalid requests[28].insertInlineImage: There was a problem "
                "retrieving the image.",
                "status": "INVALID_ARGUMENT",
            }
        }
        assert _failed_insert_image_request_index(self._error(400, json.dumps(body).encode())) == 28

    def test_independent_of_httperror_display_format(self):
        body = {"error": {"message": "Invalid requests[3].insertInlineImage: nope"}}
        error = self._error(400, json.dumps(body).encode())
        with patch.object(HttpError, "__str__", lambda self: "reformatted"):
            assert _failed_insert_image_request_index(error) == 3

    def test_non_400_status_is_none(self):
        body = {"error": {"message": "Invalid requests[3].insertInlineImage: nope"}}
        error = self._error(500, json.dumps(body).encode())
        assert _failed_insert_image_request_index(error) is None

    def test_other_request_kind_is_none(self):
        body = {"error": {"message": "Invalid requests[3].insertText: bad index"}}
        error = self._error(400, json.dumps(body).encode())
        assert _failed_insert_image_request_index(error) is None

    @pytest.mark.parametrize(
        "content",
        [b"not json", b"[]", b'{"error": "flat"}', b"{}"],
    )
    def test_malformed_body_is_none(self, content):
        assert _failed_insert_image_request_index(self._error(400, content)) is None

    def test_caller_message_drops_internal_index_and_wrapper(self):
        body = {
            "error": {
                "message": "Invalid requests[2].insertInlineImage: There was a problem "
                "retrieving the image."
            }
        }
        message = _failed_insert_image_message(self._error(400, json.dumps(body).encode()))
        assert message == "insertInlineImage: There was a problem retrieving the image."

    def test_caller_message_still_rewrites_too_large(self):
        body = {
            "error": {
                "message": "Invalid requests[0].insertInlineImage: The provided image is too large."
            }
        }
        message = _failed_insert_image_message(self._error(400, json.dumps(body).encode()))
        assert message.startswith("insertInlineImage: The provided image is too large.")
        assert "25 megapixels" in message


class TestPositionalInsertTailStart:
    def test_ast_to_requests_puts_every_positional_insert_in_the_tail(self):
        # The invariant _apply_doc_content's split relies on (#510 QA round 1):
        # ast_to_requests emits nothing after its insertTable/insertInlineImage
        # pass, so the kind-based scan finds every such request. (The retry also
        # fails safe if this ever breaks — see
        # test_image_outside_insert_tail_falls_back_to_whole_list_retries.)
        md = (
            "# H\n\n![A](https://example.com/a.png)\n\n- one\n    - two\n\n"
            "| a | b |\n|---|---|\n| 1 | 2 |\n\n> quote ![B](https://example.com/b.png)\n\nEnd"
        )
        nodes = html_to_ast(_md_to_html(md))
        uris = {id(img): img.src for img in extract_images(nodes)}
        image_styles: dict[int, list[dict]] = {}
        requests, _ = ast_to_requests(
            nodes, start_index=1, image_uris=uris, image_styles=image_styles
        )
        tail_start = _positional_insert_tail_start(requests, image_styles)
        positional = [
            i for i, r in enumerate(requests) if "insertTable" in r or "insertInlineImage" in r
        ]
        assert len(positional) == 3
        assert all(i >= tail_start for i in positional)

    def test_tail_of_tables_and_images(self):
        requests = [
            {"insertText": {}},
            {"updateTextStyle": {}},
            {"insertInlineImage": {}},
            {"insertTable": {}},
            {"insertInlineImage": {}},
        ]
        assert _positional_insert_tail_start(requests) == 2

    @staticmethod
    def _link(start: int) -> dict:
        return {
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": start + 1},
                "textStyle": {"link": {"url": "https://t"}},
                "fields": "link",
            }
        }

    def test_image_link_request_stays_in_the_tail(self):
        # #977: a linked image's own style request, recorded in image_styles,
        # counts as part of the tail.
        insert = {"insertInlineImage": {"location": {"index": 5}}}
        link = self._link(5)
        requests = [
            {"insertText": {}},
            {"updateTextStyle": {}},
            {"insertTable": {"location": {"index": 9}}},
            insert,
            link,
            {"insertInlineImage": {"location": {"index": 2}}},
        ]
        assert _positional_insert_tail_start(requests, {id(insert): [link]}) == 2

    def test_unrecorded_link_request_ends_the_tail(self):
        # Matched by identity, not shape: an identical-looking link request
        # that ast_to_requests didn't record ends the scan.
        insert = {"insertInlineImage": {"location": {"index": 5}}}
        recorded = self._link(5)
        requests = [{"insertText": {}}, insert, self._link(5)]
        assert _positional_insert_tail_start(requests, {id(insert): [recorded]}) == 3
        assert _positional_insert_tail_start(requests) == 3

    def test_ast_to_requests_records_each_image_link(self):
        md = "[![A](https://x/a.png)](https://t) ![B](https://x/b.png)"
        nodes = html_to_ast(_md_to_html(md))
        uris = {id(img): img.src for img in extract_images(nodes)}
        image_styles: dict[int, list[dict]] = {}
        requests, _ = ast_to_requests(nodes, image_uris=uris, image_styles=image_styles)
        inserts = {r["insertInlineImage"]["uri"]: r for r in requests if "insertInlineImage" in r}
        # Both images' style requests are recorded (#1334): each one must be dropped
        # with its insert when Google can't fetch the image.
        assert list(image_styles) == [
            id(inserts["https://x/a.png"]),
            id(inserts["https://x/b.png"]),
        ]
        for insert in inserts.values():
            [style] = image_styles[id(insert)]
            assert requests[requests.index(insert) + 1] is style
        assert _positional_insert_tail_start(requests, image_styles) == requests.index(
            min(inserts.values(), key=requests.index)
        )

    def test_list_item_marker_guard_stays_in_the_tail(self):
        # #1475: a styled image in a list item is styled behind a marker guard, whose
        # insert and delete are recorded with its style request, so they count as
        # part of the tail and go with the image when Google can't fetch it.
        md = "- **![A](https://x/a.png)**\n- two"
        nodes = html_to_ast(_md_to_html(md))
        uris = {id(img): img.src for img in extract_images(nodes)}
        image_styles: dict[int, list[dict]] = {}
        requests, _ = ast_to_requests(nodes, image_uris=uris, image_styles=image_styles)
        [insert] = [r for r in requests if "insertInlineImage" in r]
        guard_in, style, guard_out = image_styles[id(insert)]
        at = requests.index(insert)
        assert requests[at + 1 : at + 4] == [guard_in, style, guard_out]
        assert "insertText" in guard_in and "deleteContentRange" in guard_out
        assert _positional_insert_tail_start(requests, image_styles) == at

    def test_table_placeholder_delete_stays_in_the_tail(self):
        # #1097: the delete right after an insertTable removes that table's
        # placeholder paragraph, and is part of the positional pass.
        requests = [
            {"insertText": {}},
            {"deleteContentRange": {}},
            {"insertInlineImage": {}},
            {"insertTable": {}},
            {"deleteContentRange": {}},
            {"insertInlineImage": {}},
        ]
        assert _positional_insert_tail_start(requests) == 2

    def test_delete_not_after_a_table_ends_the_tail(self):
        # An isolated bullet run's anchor delete precedes the pass; it's not a
        # placeholder delete.
        requests = [
            {"insertText": {}},
            {"createParagraphBullets": {}},
            {"deleteContentRange": {}},
            {"insertTable": {}},
            {"deleteContentRange": {}},
        ]
        assert _positional_insert_tail_start(requests) == 3

    def test_no_tail(self):
        assert _positional_insert_tail_start([{"insertText": {}}]) == 1

    def test_all_tail(self):
        assert _positional_insert_tail_start([{"insertInlineImage": {}}]) == 0

    def test_empty(self):
        assert _positional_insert_tail_start([]) == 0

    def test_fallback_text_requests_count_as_tail(self):
        # #1099: an image's fallback text takes its place in the tail, so the K>=2
        # split still finds the tail's start.
        fallback = [{"insertText": {}}, {"updateTextStyle": {}}]
        requests = [{"insertText": {}}, *fallback, {"insertInlineImage": {}}]
        assert _positional_insert_tail_start(requests) == 3
        ids = {id(r) for r in fallback}
        assert _positional_insert_tail_start(requests, fallback_ids=ids) == 1


def _uploaded(path: str, folder_id: str, **_kwargs) -> dict:
    """upload_and_share_local_image's result for a local image that uploaded fine."""
    return {
        "uri": f"https://drive.example/{Path(path).name}",
        "file_id": f"file-{Path(path).name}",
        "permission_id": "perm1",
        "created_in": folder_id,
    }


class TestRelativeImagePaths:
    """#1121: a relative image path in a file is relative to that file's folder."""

    def test_relative_path_joined_to_source_dir(self, tmp_path):
        assert _local_image_path("../img/a.png", tmp_path / "docs") == str(
            tmp_path / "docs" / "../img/a.png"
        )

    def test_absolute_path_unchanged(self, tmp_path):
        absolute = str(tmp_path / "a.png")
        assert _local_image_path(absolute, Path("/elsewhere")) == absolute

    def test_no_source_dir_leaves_path_as_written(self):
        assert _local_image_path("img/a.png", None) == "img/a.png"

    async def test_missing_relative_file_names_where_it_looked(self, tmp_path):
        result = await _resolve_image_source(
            MagicMock(), "../a.png", "folder1", source_dir=tmp_path / "docs"
        )
        looked = str(tmp_path / "docs" / "../a.png")
        assert result == {"error": f'No file found at "../a.png" (looked for "{looked}")'}

    @pytest.mark.parametrize(
        ("src", "shown"), [(r'b\a".png', r"b\a\".png"), ("a\nb.png", r"a\nb.png")]
    )
    async def test_ambiguous_character_escaped(self, tmp_path, src, shown):
        # #1815: a quote or a line break in the src would read as part of the message.
        result = await _resolve_image_source(MagicMock(), src, "folder1", source_dir=tmp_path)
        looked = f"{tmp_path}{sep}{shown}"
        assert result == {"error": f'No file found at "{shown}" (looked for "{looked}")'}

    async def test_relative_path_goes_through_the_read_check(self, tmp_path):
        # #796: the joined path is what's checked, so a policy refusal reads the same
        # whether or not the file exists.
        refused = content_module.LocalFileAccessError("refused by policy")
        with patch.object(content_module, "check_read", side_effect=refused) as check:
            result = await _resolve_image_source(
                MagicMock(), "a.png", "folder1", source_dir=tmp_path
            )
        assert result == {"error": "refused by policy"}
        check.assert_called_once_with(str(tmp_path / "a.png"))

    @pytest.mark.parametrize("tool", ["create_doc_from_file", "update_doc_from_file"])
    async def test_file_tools_resolve_against_the_file(self, tmp_path, tool, monkeypatch):
        (tmp_path / "img").mkdir()
        (tmp_path / "img" / "pixel.png").write_bytes(b"png")
        (tmp_path / "docs").mkdir()
        md = tmp_path / "docs" / "README.md"
        md.write_text("Text\n\n![Pixel](../img/pixel.png)\n")
        # The server's working directory is somewhere else entirely.
        monkeypatch.chdir("/")

        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc1",
            "name": "README",
            "parents": ["folder1"],
        }
        drive_svc.files.return_value.get.return_value.execute.return_value = {"parents": ["p1"]}
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": 2}]}
        }
        ctx = _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            drive_folder_cache=MagicMock(),
            folder_id="folder1",
        )
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            kwargs = {"doc_id": "doc1"} if tool == "update_doc_from_file" else {}
            result = await _docs_tools[tool](local_path=str(md), ctx=ctx, **kwargs)

        assert "error" not in result
        [entry] = result["images"]
        assert entry["src"] == "../img/pixel.png"
        assert "error" not in entry
        uploaded_path = upload.call_args.args[1]
        assert Path(uploaded_path).resolve() == (tmp_path / "img" / "pixel.png").resolve()


class TestReplaceImageFolder:
    """#1139: write_doc_content/update_doc_from_file upload a local image to folder_id,
    else the server's default folder, else the doc's own folder, and refuse before
    touching the doc when none is known."""

    def _services(self, parents=None):
        drive_svc = MagicMock()
        metadata = {"webViewLink": "https://example.com"}
        if parents is not None:
            metadata["parents"] = parents
        drive_svc.files.return_value.get.return_value.execute.return_value = metadata
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": 50}]}
        }
        return drive_svc, docs_svc

    def _ctx(self, drive_svc, docs_svc, folder_id=None):
        return _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            drive_folder_cache=MagicMock(),
            folder_id=folder_id,
        )

    def _parents_lookups(self, drive_svc) -> list:
        return [
            c
            for c in drive_svc.files.return_value.get.call_args_list
            if c.kwargs.get("fields") == "parents"
        ]

    async def _replace(self, tool, tmp_path, ctx, **kwargs):
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        md = tmp_path / "doc.md"
        md.write_text("![Pic](pic.png)\n")
        if tool == "update_doc_from_file":
            return await _docs_tools[tool](doc_id="doc1", local_path=str(md), ctx=ctx, **kwargs)
        return await _docs_tools[tool](
            doc_id="doc1", content=f"![Pic]({img})", content_format="markdown", ctx=ctx, **kwargs
        )

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    async def test_folder_id_wins(self, tmp_path, tool):
        drive_svc, docs_svc = self._services(parents=["docfolder"])
        ctx = self._ctx(drive_svc, docs_svc, folder_id="default")
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            result = await self._replace(tool, tmp_path, ctx, folder_id="mine")
        assert "error" not in result["images"][0]
        assert upload.call_args.args[2] == "mine"
        assert self._parents_lookups(drive_svc) == []

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    async def test_server_default_before_doc_folder(self, tmp_path, tool):
        drive_svc, docs_svc = self._services(parents=["docfolder"])
        ctx = self._ctx(drive_svc, docs_svc, folder_id="default")
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            await self._replace(tool, tmp_path, ctx)
        assert upload.call_args.args[2] == "default"
        assert self._parents_lookups(drive_svc) == []

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    async def test_doc_folder_when_nothing_else(self, tmp_path, tool):
        drive_svc, docs_svc = self._services(parents=["docfolder"])
        ctx = self._ctx(drive_svc, docs_svc)
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            result = await self._replace(tool, tmp_path, ctx)
        assert "error" not in result
        assert "error" not in result["images"][0]
        assert upload.call_args.args[2] == "docfolder"
        assert len(self._parents_lookups(drive_svc)) == 1

    @pytest.mark.parametrize("tool", ["write_doc_content", "update_doc_from_file"])
    async def test_no_folder_known_refuses_before_touching_the_doc(self, tmp_path, tool):
        # A doc shared from a folder this account can't see has no parents.
        drive_svc, docs_svc = self._services(parents=None)
        ctx = self._ctx(drive_svc, docs_svc)
        upload = AsyncMock()
        with patch.object(content_module, "upload_and_share_local_image", upload):
            result = await self._replace(tool, tmp_path, ctx)
        assert result["docId"] == "doc1"
        assert "Pass folder_id" in result["error"]
        assert "left unchanged" in result["error"]
        upload.assert_not_called()
        drive_svc.files.return_value.copy.assert_not_called()
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_no_lookup_without_local_images(self):
        drive_svc, docs_svc = self._services(parents=None)
        ctx = self._ctx(drive_svc, docs_svc)
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="![Pic](https://example.com/a.png)",
            content_format="markdown",
            ctx=ctx,
        )
        assert "error" not in result
        assert self._parents_lookups(drive_svc) == []

    async def test_create_doc_without_a_folder_uploads_next_to_the_new_doc(self, tmp_path):
        # The create tools get the same last fallback: the new doc's own folder,
        # here My Drive's root, which Drive reports as the created file's parent.
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc1",
            "name": "Doc",
            "parents": ["rootid"],
        }
        ctx = self._ctx(drive_svc, MagicMock())
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            result = await _docs_tools["create_doc"](
                title="Doc", content=f"![Pic]({img})", content_format="markdown", ctx=ctx
            )
        assert "error" not in result["images"][0]
        assert upload.call_args.args[2] == "rootid"


class TestImageFallbackText:
    """#1099: the text written in place of an image Docs can't embed."""

    @pytest.mark.parametrize(
        ("image", "expected"),
        [
            (Image(src="https://x/a.svg", alt="Build"), "Build"),
            (Image(src="https://x/a.svg", alt="  two\n words "), "two words"),
            (
                Image(src="https://img.shields.io/badge/build-passing-brightgreen", alt=""),
                "build-passing-brightgreen",
            ),
            (Image(src="https://x/my%20pic.svg?raw=true#frag"), "my pic.svg"),
            (Image(src="https://x/"), "image"),
            (Image(src="/home/someone/secret/dir/pic.png"), "pic.png"),
            (Image(src="drive:abc123"), "image"),
        ],
    )
    def test_text(self, image, expected):
        assert image_fallback_text(image) == expected

    def test_linked_fallback_carries_the_link(self):
        [insert, style] = image_fallback_requests(
            Image(src="https://x/a.svg", alt="Build", link_url="https://ci"), 5
        )
        assert insert == {"insertText": {"location": {"index": 5}, "text": "Build"}}
        assert style["updateTextStyle"] == {
            "range": {"startIndex": 5, "endIndex": 10},
            "textStyle": {"link": {"url": "https://ci"}},
            "fields": _LINKED_IMAGE_TEXT_STYLE_FIELDS,
        }

    def test_unlinked_fallback_clears_an_inherited_link(self):
        # Inserted text takes the style of the character before it, a link included.
        [_insert, style] = image_fallback_requests(Image(src="https://x/a.svg", alt="A"), 5)
        assert style["updateTextStyle"]["textStyle"] == {}
        assert style["updateTextStyle"]["fields"] == _IMAGE_TEXT_STYLE_FIELDS

    def test_unstorable_link_is_cleared_not_stored(self):
        # The same rule as a text link (#1120): a relative target goes nowhere.
        [_insert, style] = image_fallback_requests(
            Image(src="https://x/a.svg", alt="A", link_url="./guide.md"), 5
        )
        assert style["updateTextStyle"]["textStyle"] == {}

    async def test_unfetchable_badge_shows_linked_alt_text(self):
        # TC-MD004's badge: an SVG Docs can't embed keeps its alt text and link.
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc1",
            "name": "Doc",
            "parents": ["folder1"],
        }
        docs_svc = MagicMock()
        badge = "https://img.shields.io/badge/build-passing-brightgreen"
        sent: list[list[dict]] = []

        def side_effect(documentId, body):
            sent.append(list(body["requests"]))
            m = MagicMock()
            bad = [
                i
                for i, r in enumerate(body["requests"])
                if r.get("insertInlineImage", {}).get("uri") == badge
            ]
            if bad:
                message = (
                    f"Invalid requests[{bad[0]}].insertInlineImage: There was a problem "
                    "retrieving the image."
                )
                m.execute.side_effect = HttpError(
                    resp=MagicMock(status=400),
                    content=json.dumps({"error": {"code": 400, "message": message}}).encode(),
                )
            else:
                m.execute.return_value = {}
            return m

        docs_svc.documents.return_value.batchUpdate.side_effect = side_effect
        ctx = _make_ctx(drive_service=drive_svc, docs_service=docs_svc, folder_id="folder1")
        result = await _docs_tools["create_doc"](
            title="Doc",
            content=f"[![Build]({badge})](https://example.com/ci)",
            content_format="markdown",
            ctx=ctx,
        )
        [entry] = result["images"]
        assert entry["fallback_text"] == "Build"
        assert "There was a problem retrieving the image" in entry["error"]
        final = sent[-1]
        i = next(i for i, r in enumerate(final) if r.get("insertText", {}).get("text") == "Build")
        assert final[i + 1]["updateTextStyle"]["textStyle"] == {
            "link": {"url": "https://example.com/ci"}
        }


class TestImageSourcesQaRound1:
    """#1232 QA round 1: headings, data: URIs, when a replace refuses, and the shared
    fallback tracker."""

    _BADGE = "https://img.shields.io/badge/build-passing-brightgreen"

    def _create_ctx(self):
        drive_svc = MagicMock()
        drive_svc.files.return_value.create.return_value.execute.return_value = {
            "id": "doc1",
            "name": "Doc",
            "parents": ["folder1"],
        }
        docs_svc = MagicMock()
        ctx = _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            folder_id="folder1",
            drive_folder_cache=MagicMock(),
        )
        return ctx, docs_svc

    @staticmethod
    def _all_requests(docs_svc) -> list[dict]:
        return [
            r
            for c in docs_svc.documents.return_value.batchUpdate.call_args_list
            for r in c.kwargs["body"]["requests"]
        ]

    def _fail_badge(self, sent: list[list[dict]]):
        def side_effect(documentId, body):
            sent.append(list(body["requests"]))
            m = MagicMock()
            bad = [
                i
                for i, r in enumerate(body["requests"])
                if r.get("insertInlineImage", {}).get("uri") == self._BADGE
            ]
            if bad:
                message = (
                    f"Invalid requests[{bad[0]}].insertInlineImage: There was a problem "
                    "retrieving the image."
                )
                m.execute.side_effect = HttpError(
                    resp=MagicMock(status=400),
                    content=json.dumps({"error": {"code": 400, "message": message}}).encode(),
                )
            else:
                m.execute.return_value = {}
            return m

        return side_effect

    # -- headings ------------------------------------------------------------

    def test_heading_image_ids_cover_every_heading_kind(self):
        nodes = html_to_ast(
            '<h1>A <img src="h"></h1><ul><li><h2>B <img src="li"></h2></li></ul>'
            '<p>C <img src="p"></p>'
        )
        srcs = {img.src for img in extract_images(nodes) if id(img) in heading_image_ids(nodes)}
        assert srcs == {"h", "li"}

    @pytest.mark.parametrize("line", ["# MyProj {img}", "- # MyProj {img}"])
    async def test_unresolved_image_in_heading_gets_no_fallback_text(self, tmp_path, line):
        # Its alt text would join the heading's own and change the slug, so a TOC
        # link to the heading would be stripped.
        ctx, docs_svc = self._create_ctx()
        img = f"![build]({tmp_path / 'missing.png'})"
        content = line.format(img=img) + "\n\n[Go to MyProj](#myproj)\n"
        with patch.object(content_module, "_resolve_heading_anchors", AsyncMock()):
            result = await _docs_tools["create_doc"](
                title="Doc", content=content, content_format="markdown", ctx=ctx
            )
        [entry] = result["images"]
        assert "No file found" in entry["error"]
        assert "fallback_text" not in entry
        texts = [r["insertText"]["text"] for r in self._all_requests(docs_svc) if "insertText" in r]
        assert not any("build" in t for t in texts)

    async def test_unfetchable_image_in_heading_dropped_not_written_as_text(self):
        ctx, docs_svc = self._create_ctx()
        sent: list[list[dict]] = []
        docs_svc.documents.return_value.batchUpdate.side_effect = self._fail_badge(sent)
        with patch.object(content_module, "_resolve_heading_anchors", AsyncMock()):
            result = await _docs_tools["create_doc"](
                title="Doc",
                content=f"# MyProj [![build]({self._BADGE})](https://ci)\n\n[Go](#myproj)\n",
                content_format="markdown",
                ctx=ctx,
            )
        [entry] = result["images"]
        assert "There was a problem retrieving the image" in entry["error"]
        assert "fallback_text" not in entry
        retry = sent[-1]
        assert not any("insertInlineImage" in r for r in retry)
        assert not any(r.get("insertText", {}).get("text") == "build" for r in retry)
        # The image's link request went with it.
        assert not any(
            r.get("updateTextStyle", {}).get("textStyle", {}).get("link", {}).get("url")
            == "https://ci"
            for r in retry
        )

    # -- data: URIs ----------------------------------------------------------

    @pytest.mark.parametrize(
        ("src", "kind"),
        [
            ("https://x/a.png", "url"),
            ("HTTP://x/a.png", "url"),
            ("drive:abc", "drive"),
            ("data:image/png;base64,iVBORw0KGgo/AAAANSUhEUg==", "data"),
            ("DATA:image/png;base64,AAAA", "data"),
            ("img/a.png", "local"),
            ("/abs/a.png", "local"),
        ],
    )
    def test_image_source_kind(self, src, kind):
        assert image_source_kind(src) == kind

    @pytest.mark.parametrize(
        "src", ["data:image/png;base64,iVBORw0KGgo/AAAANSUhEUg==", "data:image/png;base64,AAAA"]
    )
    def test_data_uri_fallback_text_is_not_its_bytes(self, src):
        assert image_fallback_text(Image(src=src, alt="")) == "image"

    async def test_data_uri_is_an_error_and_never_read_as_a_path(self):
        with patch.object(content_module, "check_read") as check:
            result = await _resolve_image_source(
                MagicMock(), "data:image/png;base64,AAAA", "folder1"
            )
        assert result == {
            "error": "a data: URI image can't be embedded: Docs takes an image only by URL"
        }
        check.assert_not_called()

    # -- when a replace refuses ----------------------------------------------

    def _replace_services(self, parents_error: Exception | None = None):
        drive_svc = MagicMock()

        def get(**kwargs):
            m = MagicMock()
            if kwargs.get("fields") == "parents":
                if parents_error is not None:
                    m.execute.side_effect = parents_error
                else:
                    m.execute.return_value = {}
            else:
                m.execute.return_value = {"webViewLink": "https://example.com"}
            return m

        drive_svc.files.return_value.get.side_effect = get
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "body": {"content": [{"endIndex": 2}]}
        }
        ctx = _make_ctx(
            drive_service=drive_svc,
            docs_service=docs_svc,
            doc_cache=MagicMock(),
            drive_folder_cache=MagicMock(),
            folder_id=None,
        )
        return ctx, drive_svc, docs_svc

    @staticmethod
    def _parents_lookups(drive_svc) -> list:
        return [
            c
            for c in drive_svc.files.return_value.get.call_args_list
            if c.kwargs.get("fields") == "parents"
        ]

    async def test_data_uri_needs_no_folder(self):
        ctx, drive_svc, _docs = self._replace_services()
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content='<p><img src="data:image/png;base64,AAAA" alt="Inline"></p>',
            ctx=ctx,
        )
        assert "error" not in result
        assert result["images"][0]["fallback_text"] == "Inline"
        assert self._parents_lookups(drive_svc) == []

    async def test_missing_local_image_does_not_refuse(self, tmp_path):
        # A folder wouldn't help a file that isn't there: the replace goes ahead and
        # the image is written as its alt text.
        ctx, drive_svc, _docs = self._replace_services()
        missing = tmp_path / "missing.png"
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1", content=f"![Gone]({missing})", content_format="markdown", ctx=ctx
        )
        assert "error" not in result
        [entry] = result["images"]
        assert "No file found" in entry["error"]
        assert entry["fallback_text"] == "Gone"
        assert self._parents_lookups(drive_svc) == []

    async def test_policy_refused_local_image_does_not_refuse(self, tmp_path):
        # As under LOCAL_FILE_ACCESS=off: the image can't be read whatever the folder.
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        ctx, drive_svc, _docs = self._replace_services()
        refused = content_module.LocalFileAccessError("local file access is off")
        with patch.object(content_module, "check_read", side_effect=refused):
            result = await _docs_tools["write_doc_content"](
                doc_id="doc1", content=f"![Pic]({img})", content_format="markdown", ctx=ctx
            )
        assert "error" not in result
        assert result["images"][0] == {
            "src": str(img),
            "error": "local file access is off",
            "fallback_text": "Pic",
        }
        assert self._parents_lookups(drive_svc) == []

    @pytest.mark.parametrize(
        ("status", "content"),
        [
            (500, b'{"error": {"message": "x"}}'),
            (429, b'{"error": {"message": "x"}}'),
            (403, b'{"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}'),
        ],
    )
    async def test_failed_parents_lookup_refuses_without_raising(self, tmp_path, status, content):
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        error = HttpError(resp=MagicMock(status=status), content=content)
        ctx, drive_svc, docs_svc = self._replace_services(parents_error=error)
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1", content=f"![Pic]({img})", content_format="markdown", ctx=ctx
        )
        assert result["docId"] == "doc1"
        assert "looking up the document's own folder failed" in result["error"]
        assert "Pass folder_id. The document was left unchanged." in result["error"]
        drive_svc.files.return_value.copy.assert_not_called()
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_no_folder_error_names_the_real_cause(self, tmp_path):
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        result = await _resolve_image_source(MagicMock(), str(img), None)
        assert "pass folder_id" in result["error"]
        assert "doc's own folder isn't known" in result["error"]
        assert "folder_id is required" not in result["error"]

    # -- the shared tracker --------------------------------------------------

    def test_fallback_tracker_reports_only_what_landed(self):
        fallbacks = ImageFallbacks()
        img = Image(src="https://x/a.svg", alt="Alt")
        requests = fallbacks.requests(img, 5)
        assert fallbacks.request_ids == {id(r) for r in requests}
        assert fallbacks.written_length(img) == 3
        assert fallbacks.written_length(Image(src="b")) == 0
        fallbacks.applied([{"insertText": {"location": {"index": 5}, "text": "Alt"}}])
        assert fallbacks.shown == set()  # an equal dict isn't the request it built
        fallbacks.applied(requests)
        assert fallbacks.shown_texts() == {id(img): "Alt"}


class TestImageSourcesQaRound2:
    """PR #1310 QA round 2: an unreachable doc, padded and protocol-relative sources,
    percent-encoded relative paths."""

    @pytest.mark.parametrize(
        ("status", "content"),
        [
            (404, b'{"error": {"message": "File not found: bogus."}}'),
            (403, b'{"error": {"errors": [{"reason": "insufficientFilePermissions"}]}}'),
        ],
    )
    async def test_unreachable_doc_is_reported_as_the_doc_not_the_folder(
        self, tmp_path, status, content
    ):
        img = tmp_path / "pic.png"
        img.write_bytes(b"png")
        error = HttpError(resp=MagicMock(status=status), content=content)
        ctx, drive_svc, docs_svc = TestImageSourcesQaRound1()._replace_services(parents_error=error)
        result = await _docs_tools["write_doc_content"](
            doc_id="bogus", content=f"![Pic]({img})", content_format="markdown", ctx=ctx
        )
        assert result["docId"] == "bogus"
        assert result["error"].startswith(
            "Couldn't read the document (it doesn't exist, or this account can't open it), "
            "so it was left unchanged:"
        )
        assert "folder_id" not in result["error"]
        drive_svc.files.return_value.copy.assert_not_called()
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    def test_padded_src_is_stripped_when_the_node_is_built(self):
        nodes = html_to_ast('<p><img src="  https://img.shields.io/badge/x.svg \n"></p>')
        [img] = extract_images(nodes)
        assert img.src == "https://img.shields.io/badge/x.svg"
        assert image_source_kind(img.src) == "url"

    def test_whitespace_only_src_makes_no_image(self):
        assert extract_images(html_to_ast('<p>a <img src="   "> b</p>')) == []

    @pytest.mark.parametrize(
        ("src", "kind"),
        [
            ("//cdn.example.com/logo.png", "url"),
            ("//img.shields.io/badge/x-y-blue", "url"),
            ("//", "local"),
            ("///x.png", "local"),
            ("//-x/a.png", "local"),
        ],
    )
    def test_protocol_relative_kind(self, src, kind):
        assert image_source_kind(src) == kind

    async def test_protocol_relative_image_fetched_over_https(self):
        result = await _resolve_image_source(MagicMock(), "//cdn.example.com/logo.png", None)
        assert result == {"uri": "https://cdn.example.com/logo.png"}
        assert image_fallback_text(Image(src="//cdn.example.com/logo.png")) == "logo.png"

    async def test_percent_encoded_relative_path_is_decoded(self, tmp_path):
        (tmp_path / "images").mkdir()
        (tmp_path / "images" / "my diagram.png").write_bytes(b"png")
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            result = await _resolve_image_source(
                MagicMock(), "images/my%20diagram.png", "folder1", source_dir=tmp_path
            )
        assert "error" not in result
        assert upload.call_args.args[1] == str(tmp_path / "images" / "my diagram.png")

    async def test_a_file_named_with_a_percent_wins_over_its_decoded_twin(self, tmp_path):
        (tmp_path / "100%25.png").write_bytes(b"literal")
        (tmp_path / "100%.png").write_bytes(b"decoded")
        upload = AsyncMock(side_effect=lambda _svc, path, folder, **kw: _uploaded(path, folder))
        with patch.object(content_module, "upload_and_share_local_image", upload):
            await _resolve_image_source(MagicMock(), "100%25.png", "folder1", source_dir=tmp_path)
        assert upload.call_args.args[1] == str(tmp_path / "100%25.png")

    async def test_missing_percent_encoded_file_names_the_path_as_written(self, tmp_path):
        result = await _resolve_image_source(
            MagicMock(), "my%20pic.png", "folder1", source_dir=tmp_path
        )
        looked = str(tmp_path / "my%20pic.png")
        assert result == {"error": f'No file found at "my%20pic.png" (looked for "{looked}")'}

    def test_fallback_tracker_keeps_every_request_it_built(self):
        fallbacks = ImageFallbacks()
        img = Image(src="https://x/a.svg", alt="Alt")
        first = fallbacks.requests(img, 5)
        second = fallbacks.requests(img, 9)
        # Every dict whose id is in request_ids is still alive, so no id is reused.
        alive = {id(r) for r in fallbacks._requests}
        assert fallbacks.request_ids == {id(r) for r in first + second} <= alive
        assert fallbacks.written_length(img) == 3
