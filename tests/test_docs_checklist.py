"""Markdown task lists as native Docs checklists (#1280).

An open bullet task item is a native checkbox. The Docs API can't check a box, or say
whether one is checked, so a checked item is written as a "☑" stand-in and a native
box's state is read from Drive's Markdown export."""

import json
from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.cache import DocContentCache
from mcp_gee_sweet.tools.docs import markdown_export
from mcp_gee_sweet.tools.docs.ast import BulletItem, Paragraph, Run, Table
from mcp_gee_sweet.tools.docs.ast_to_markdown import ast_to_markdown
from mcp_gee_sweet.tools.docs.content import _md_to_html
from mcp_gee_sweet.tools.docs.doc_to_ast import document_to_ast
from mcp_gee_sweet.tools.docs.emitter import ast_to_requests
from mcp_gee_sweet.tools.docs.html_parser import html_to_ast

_CHECKBOX = "BULLET_CHECKBOX"
_DISC = "BULLET_DISC_CIRCLE_SQUARE"
_NUMBERED = "NUMBERED_DECIMAL_ALPHA_ROMAN"


def _requests(markdown_text: str) -> list[dict]:
    return ast_to_requests(html_to_ast(_md_to_html(markdown_text)))[0]


def _text(requests: list[dict]) -> str:
    return requests[0]["insertText"]["text"]


def _presets(requests: list[dict]) -> list[str]:
    """The presets of the bullet calls, in document order (they're sent latest first)."""
    calls = [r["createParagraphBullets"] for r in requests if "createParagraphBullets" in r]
    return [c["bulletPreset"] for c in sorted(calls, key=lambda call: call["range"]["startIndex"])]


def _indents(requests: list[dict]) -> list[tuple[int, int]]:
    styles = [r["updateParagraphStyle"] for r in requests if "updateParagraphStyle" in r]
    return [
        (
            s["paragraphStyle"]["indentFirstLine"]["magnitude"],
            s["paragraphStyle"]["indentStart"]["magnitude"],
        )
        for s in styles
        if "indentStart" in s["paragraphStyle"]
    ]


class TestWrite:
    def test_open_items_are_one_native_checklist_with_no_glyph(self):
        requests = _requests("- [ ] a\n- [ ] b\n")
        assert _text(requests) == "a\nb\n"
        assert _presets(requests) == [_CHECKBOX]

    def test_a_checked_item_is_a_stand_in_at_the_list_indent(self):
        requests = _requests("- [x] done\n")
        assert _text(requests) == "☑\tdone\n"
        assert _presets(requests) == []
        assert _indents(requests) == [(18, 36)]

    def test_a_checked_item_between_open_ones_splits_the_checklist(self):
        requests = _requests("- [ ] a\n- [x] b\n- [ ] c\n")
        assert _text(requests) == "a\n☑\tb\nc\n"
        assert _presets(requests) == [_CHECKBOX, _CHECKBOX]

    def test_plain_items_beside_task_items_keep_their_bullet(self):
        requests = _requests("- [ ] a\n- b\n- [ ] c\n")
        assert _presets(requests) == [_CHECKBOX, _DISC, _CHECKBOX]

    def test_a_nested_task_list_is_taken_out_of_a_plain_list(self):
        requests = _requests("- a\n  - [ ] b\n- c\n")
        assert _text(requests) == "a\n\tb\nc\n"
        assert sorted(_presets(requests)) == [_CHECKBOX, _DISC]

    def test_a_nested_checked_item_keeps_the_numbered_list_counting(self):
        requests = _requests("1. a\n   - [x] b\n2. c\n")
        assert _text(requests) == "a\n☑\tb\nc\n"
        assert _presets(requests) == [_NUMBERED]
        assert _indents(requests) == [(54, 72)]

    def test_a_numbered_task_item_keeps_its_number_and_glyph(self):
        requests = _requests("1. [ ] a\n2. [x] b\n")
        assert _text(requests) == "☐ a\n☑ b\n"
        assert _presets(requests) == [_NUMBERED]

    def test_a_quoted_nested_checked_item_stays_a_disc_item(self):
        # A quoted stand-in's indent doesn't say how much of it is list level.
        requests = _requests("> - [ ] a\n>   - [x] b\n")
        assert _text(requests) == "a\n\t☑ b\n"
        assert sorted(_presets(requests)) == [_CHECKBOX, _DISC]

    def test_a_quoted_top_level_checked_item_is_a_stand_in(self):
        assert _text(_requests("> - [x] a\n")) == "☑\ta\n"

    def test_a_checked_list_still_ends_the_numbered_list_before_it(self):
        # "2." after another list is literal (#1118), whatever the list holds.
        assert _text(_requests("1. a\n\n- [x] b\n\n2. c\n")) == "a\n☑\tb\n2.\tc\n"

    def test_the_callers_nodes_are_left_alone(self):
        nodes = [BulletItem(runs=[Run("a")], checked=True)]
        ast_to_requests(nodes)
        assert nodes == [BulletItem(runs=[Run("a")], checked=True)]


_TASK_LISTS = {
    "task": {"listProperties": {"nestingLevels": [{"glyphType": "GLYPH_TYPE_UNSPECIFIED"}] * 3}},
    "disc": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}] * 3}},
}


def _item(text: str, list_id="task", level=0, **bullet) -> dict:
    return {
        "paragraph": {
            "elements": [{"textRun": {"content": text + "\n", "textStyle": {}}}],
            "bullet": {"listId": list_id, "nestingLevel": level, **bullet},
        }
    }


def _block(text: str, first: int, start: int, *, border=False) -> dict:
    pstyle: dict = {
        "indentFirstLine": {"magnitude": first},
        "indentStart": {"magnitude": start},
    }
    if border:
        pstyle["borderLeft"] = {"width": {"magnitude": 3}}
    return {
        "paragraph": {
            "elements": [{"textRun": {"content": text + "\n", "textStyle": {}}}],
            "paragraphStyle": pstyle,
        }
    }


def _table() -> dict:
    cell = {"tableCellStyle": {}, "content": [{"paragraph": {"elements": []}}]}
    return {"table": {"tableRows": [{"tableCells": [cell]}]}}


def _doc(*content: dict) -> dict:
    return {"body": {"content": list(content)}, "lists": _TASK_LISTS}


class TestRead:
    @pytest.mark.parametrize(
        ("bullet", "checked"), [({}, False), ({"checked": False}, False), ({"checked": True}, True)]
    )
    def test_a_native_checkbox_item(self, bullet, checked):
        (node,) = document_to_ast(_doc(_item("a", **bullet)))
        assert node == BulletItem(runs=[Run("a")], checked=checked)

    def test_a_stand_in_reads_as_a_checked_item(self):
        (node,) = document_to_ast(_doc(_block("☑\ta", 54, 72)))
        assert node == BulletItem(runs=[Run("a")], depth=1, checked=True)
        assert node.number is None

    @pytest.mark.parametrize(
        "paragraph",
        [
            _block("☑\ta", 0, 0),  # no indent
            _block("☑\ta", 36, 36),  # no hanging indent
            _block("☑ a", 18, 36),  # no tab
            _block("☐\ta", 18, 36),  # never written
        ],
    )
    def test_any_other_paragraph_stays_one(self, paragraph):
        assert isinstance(document_to_ast(_doc(paragraph))[0], Paragraph)

    def test_a_disc_item_with_the_old_glyph_still_reads_as_a_task(self):
        (node,) = document_to_ast(_doc(_item("☑ a", "disc")))
        assert node == BulletItem(runs=[Run("a")], checked=True)

    def test_a_mixed_list_exports_as_one_list(self):
        document = _doc(
            _item("a"), _block("☑\tb", 18, 36), _item("c", "disc"), _item("d", checked=True)
        )
        assert ast_to_markdown(document_to_ast(document)) == "- [ ] a\n- [x] b\n- c\n- [x] d\n"

    def test_a_quote_before_a_checked_item_is_inside_the_item_above(self):
        # At 72pt it also reads as a two-deep quote at the margin.
        nodes = document_to_ast(
            _doc(_item("a"), _block("q", 72, 72, border=True), _block("☑\tb", 18, 36))
        )
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (0, 1)

    @pytest.mark.parametrize("first", [_item("a"), _block("☑\ta", 18, 36)])
    def test_a_table_before_a_checked_item_is_outside_the_list(self, first):
        nodes = document_to_ast(_doc(first, _table(), _block("☑\tb", 18, 36)))
        assert isinstance(nodes[1], Table)
        assert nodes[1].list_depth is None


class TestExportedStates:
    @pytest.mark.parametrize(
        ("markdown", "states"),
        [
            ("- [ ] a  \n- [x] b  \n  - [X] c\n", [False, True, True]),
            ("> - [x] quoted\n", [True]),
            ("- [ ]   \n- [x]\n", [False, True]),
            ("\\- \\[x\\] text\n- \\[ \\]\n* plain\n", []),
            ("```\n- [x] code\n```\n- [ ] a\n", [False]),
            ("````\n```\n- [x] code\n````\n- [x] a\n", [True]),
        ],
    )
    def test_reads_each_item_in_order(self, markdown, states):
        assert markdown_export._exported_checkbox_states(markdown) == states


def _tab(tab_id: str, *content: dict) -> dict:
    return {"tabProperties": {"tabId": tab_id, "title": tab_id}, "documentTab": _doc(*content)}


class TestGetDocAsMarkdown:
    """The tool, against a fake document and Drive export."""

    def _setup(self, monkeypatch, *tabs, export):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", False)
        # A fresh copy per read, as the API returns: the states are recorded in place.
        source = json.dumps({"documentId": "d", "title": "T", "tabs": list(tabs)})
        self.docs, self.drive, ctx = MagicMock(), MagicMock(), MagicMock()
        self.read = self.docs.documents.return_value.get.return_value.execute
        self.read.side_effect = lambda **_: json.loads(source)
        self.export = self.drive.files.return_value.export.return_value.execute
        self.export.side_effect = export if isinstance(export, list) else [export]
        lc = ctx.request_context.lifespan_context
        lc.docs_service, lc.drive_service = self.docs, self.drive
        lc.doc_cache = DocContentCache(db_path=":memory:", ttl=60, principal="test")
        captured = {}

        def tool(**_):
            return lambda func: captured.setdefault(func.__name__, func)

        markdown_export.register(tool)

        async def call(**kwargs):
            return await captured["get_doc_as_markdown"](doc_id="d", ctx=ctx, **kwargs)

        return call

    async def test_states_come_from_drives_export_and_are_cached(self, monkeypatch):
        call = self._setup(
            monkeypatch, _tab("t.0", _item("a"), _item("b")), export=b"- [ ] a\n- [x] b\n"
        )
        first = await call()
        assert first["markdown"] == "- [ ] a\n- [x] b\n"
        assert "checkbox_note" not in first
        assert await call() == first
        assert self.export.call_count == self.read.call_count == 1
        assert self.drive.files.return_value.export.call_args.kwargs == {
            "fileId": "d",
            "mimeType": "text/markdown",
        }

    async def test_a_second_tabs_states_follow_the_first_tabs(self, monkeypatch):
        call = self._setup(
            monkeypatch,
            _tab("t.0", _item("a")),
            _tab("t.1", _item("b")),
            export=b"- [ ] a\n\n- [x] b\n",
        )
        assert (await call(tab_id="t.1"))["markdown"] == "- [x] b\n"

    async def test_a_doc_without_a_checklist_costs_no_export(self, monkeypatch):
        call = self._setup(monkeypatch, _tab("t.0", _item("☑ a", "disc")), export=b"")
        assert (await call())["markdown"] == "- [x] a\n"
        self.export.assert_not_called()

    @pytest.mark.parametrize("bad", [RuntimeError("cannotDownloadFile"), b"- [x] a\n- [x] b\n"])
    async def test_unread_states_say_so_and_are_not_cached(self, monkeypatch, bad):
        call = self._setup(monkeypatch, _tab("t.0", _item("a")), export=[bad, b"- [x] a\n"])
        first = await call()
        assert first["markdown"] == "- [ ] a\n"
        assert first["checkbox_note"] == markdown_export._CHECKBOX_NOTE
        second = await call()
        assert second["markdown"] == "- [x] a\n"
        assert "checkbox_note" not in second

    async def test_the_note_is_only_for_a_tab_with_a_checklist(self, monkeypatch):
        call = self._setup(
            monkeypatch,
            _tab("t.0", _item("a", "disc")),
            _tab("t.1", _item("b")),
            export=RuntimeError("boom"),
        )
        assert "checkbox_note" not in await call(tab_id="t.0")
