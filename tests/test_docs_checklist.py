"""Markdown task lists as native Docs checklists (#1280).

An open bullet task item is a native checkbox. The Docs API can't check a box, or say
whether one is checked, so a checked item is written as a "☑" stand-in and a native
box's state is read from Drive's Markdown export."""

import json
from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.cache import DocContentCache
from mcp_gee_sweet.tools.docs import markdown_export, style
from mcp_gee_sweet.tools.docs.ast import BulletItem, Image, Paragraph, Run, Table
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

    def test_the_sides_between_a_checked_item_and_its_neighbours_have_no_space(self):
        # PR #1945 QA round 1: Docs closes up real list items only, so a doc whose
        # normal text has spacing showed gaps around each checked item.
        def spacing(markdown_text: str) -> dict[int, set[str]]:
            found: dict[int, set[str]] = {}
            for request in _requests(markdown_text):
                style = request.get("updateParagraphStyle", {})
                for field, value in style.get("paragraphStyle", {}).items():
                    if field.startswith("space") and value["magnitude"] == 0:
                        rng = style["range"]
                        # a 2, b 4 and c 2 units long: the paragraph the range is in.
                        line = sum(rng["startIndex"] >= edge for edge in (3, 7))
                        found.setdefault(line, set()).add(field)
            return found

        assert spacing("- [ ] a\n- [x] b\n- [ ] c\n") == {
            0: {"spaceBelow"},
            1: {"spaceAbove", "spaceBelow"},
            2: {"spaceAbove"},
        }
        assert spacing("- [ ] a\n- [ ] b\n") == {}
        assert spacing("> - [x] a\n\n- b\n") == {}

    def test_the_callers_nodes_are_left_alone(self):
        nodes = [BulletItem(runs=[Run("a")], checked=True)]
        ast_to_requests(nodes)
        assert nodes == [BulletItem(runs=[Run("a")], checked=True)]


_TASK_LISTS = {
    "task": {
        "listProperties": {
            "nestingLevels": [{"glyphType": "GLYPH_TYPE_UNSPECIFIED", "glyphFormat": "%0"}] * 3
        }
    },
    # Any list from Drive's HTML import, a plain one included (read live).
    "html": {"listProperties": {"nestingLevels": [{"glyphType": "GLYPH_TYPE_UNSPECIFIED"}] * 3}},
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


def _styled_apart(marker: str, rest: str, first: int, start: int) -> dict:
    """A paragraph whose `marker` is a run of its own, as coloring it makes it."""
    block = _block(rest, first, start)
    green = {"foregroundColor": {"color": {"rgbColor": {"green": 1}}}}
    block["paragraph"]["elements"].insert(0, {"textRun": {"content": marker, "textStyle": green}})
    return block


def _with_image(document: dict) -> dict:
    """`document` with an inline image opening its first paragraph."""
    document["inlineObjects"] = {
        "img": {
            "inlineObjectProperties": {
                "embeddedObject": {"imageProperties": {"contentUri": "https://x.test/i.png"}}
            }
        }
    }
    elements = document["body"]["content"][0]["paragraph"]["elements"]
    elements.insert(0, {"inlineObjectElement": {"inlineObjectId": "img"}})
    return document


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

    # PR #1945 QA round 1, findings 1, 3 and 4.
    def test_a_list_from_drives_html_import_is_not_a_checklist(self):
        (node,) = document_to_ast(_doc(_item("a", "html")))
        assert isinstance(node, BulletItem)
        assert node.checked is None

    @pytest.mark.parametrize("parent", ["disc", "task"])
    @pytest.mark.parametrize("first", [_item("b", "disc", 1), _block("☑\tb", 54, 72)])
    def test_a_table_in_a_nested_item_before_a_checked_one_stays_in_it(self, parent, first):
        nodes = document_to_ast(
            _doc(_item("a", parent), first, _table(), _block("☑\tc", 54, 72), _item("d", parent))
        )
        assert [getattr(n, "list_depth", None) for n in nodes if isinstance(n, Table)] == [1]
        assert [n.depth for n in nodes if isinstance(n, BulletItem)] == [0, 1, 1, 0]

    @pytest.mark.parametrize("after", [_block("☑\tc", 18, 36), _item("c")])
    def test_a_quote_in_a_plain_item_before_a_task_stays_in_it(self, after):
        nodes = document_to_ast(_doc(_item("b", "disc"), _block("q", 72, 72, border=True), after))
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (0, 1)

    # PR #1945 QA round 2, findings 4 to 6.
    @pytest.mark.parametrize("ids", [("disc", "disc2"), ("disc", None), ("task", "disc")])
    def test_a_table_in_the_parent_between_two_nested_lists_stays_in_it(self, ids):
        before, after = (
            _block("☑\tx", 54, 72) if list_id is None else _item("x", list_id, 1) for list_id in ids
        )
        document = _doc(
            _item("a", "disc"), before, _block("p", 36, 36), _table(), after, _item("d", "disc")
        )
        document["lists"] = {**_TASK_LISTS, "disc2": _TASK_LISTS["disc"]}
        nodes = document_to_ast(document)
        assert [n.list_depth for n in nodes if isinstance(n, Table)] == [0]
        assert [n.depth for n in nodes if isinstance(n, BulletItem)] == [0, 1, 1, 0]

    def test_a_removed_quote_border_isnt_a_quote(self):
        # Docs keeps the key, at width 0.
        paragraph = _block("☑\ta", 54, 72)
        paragraph["paragraph"]["paragraphStyle"]["borderLeft"] = {"width": {"unit": "PT"}}
        (node,) = document_to_ast(_doc(paragraph))
        assert node == BulletItem(runs=[Run("a")], depth=1, checked=True)

    @pytest.mark.parametrize(("text", "is_item"), [("☑\ta", True), ("1.\ta", False)])
    def test_an_image_before_a_checked_items_marker(self, text, is_item):
        (node,) = document_to_ast(_with_image(_doc(_block(text, 18, 36))))
        assert isinstance(node, BulletItem) is is_item
        assert isinstance(node.runs[0], Image)
        assert node.runs[1].text == ("a" if is_item else text)

    def test_an_image_before_a_numbered_items_glyph(self):
        (node,) = document_to_ast(_with_image(_doc(_item("☑ a", "disc"))))
        assert isinstance(node, BulletItem)
        assert (node.checked, node.runs[1]) == (True, Run("a"))

    # PR #1945 QA round 3, finding 2: only the glyph was colored.
    @pytest.mark.parametrize("image", [False, True])
    def test_a_marker_styled_apart_from_its_text(self, image):
        document = _doc(_styled_apart("☑", "\tdone", 18, 36))
        (node,) = document_to_ast(_with_image(document) if image else document)
        assert isinstance(node, BulletItem)
        assert node.checked is True
        assert node.runs[-1] == Run("done")
        assert len(node.runs) == 1 + image

    def test_a_task_glyph_styled_apart_from_its_text(self):
        item = _item("", "disc")
        item["paragraph"]["elements"] = _styled_apart("☑", " done", 0, 0)["paragraph"]["elements"]
        (node,) = document_to_ast(_doc(item))
        assert node == BulletItem(runs=[Run("done")], checked=True)

    def test_a_number_styled_apart_from_its_text_stays_a_paragraph(self):
        (node,) = document_to_ast(_doc(_styled_apart("1.", "\tclause", 18, 36)))
        assert isinstance(node, Paragraph)

    def test_an_image_inside_the_marker_ends_it(self):
        document = _with_image(_doc(_styled_apart("☑", "\tdone", 18, 36)))
        elements = document["body"]["content"][0]["paragraph"]["elements"]
        elements[0], elements[1] = elements[1], elements[0]
        assert isinstance(document_to_ast(document)[0], Paragraph)

    def test_a_quote_between_two_plain_lists_stays_at_the_margin(self):
        document = _doc(_item("b", "disc"), _block("q", 72, 72, border=True), _item("c", "disc2"))
        document["lists"] = {**_TASK_LISTS, "disc2": _TASK_LISTS["disc"]}
        assert document_to_ast(document)[1].blockquote_depth == 2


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
        source = json.dumps(
            {"documentId": "d", "title": "T", "revisionId": "r1", "tabs": list(tabs)}
        )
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
        # The document, then its revisionId once the export is in.
        assert (self.export.call_count, self.read.call_count) == (1, 2)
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

    @pytest.mark.parametrize("can_edit", [True, False])
    @pytest.mark.parametrize("settles", [True, False])
    async def test_an_edit_during_the_read_never_pairs_old_items_with_new_states(
        self, monkeypatch, can_edit, settles
    ):
        # PR #1945 QA round 1: the two items swapped between the reads, so the counts
        # still matched. Someone who can't edit the Doc gets no revisionId.
        call = self._setup(monkeypatch, export=[b"- [ ] b\n- [x] a\n"] * 3)

        def version(n: int) -> dict:
            items = [_item("a"), _item("b")][:: 1 if n % 2 else -1]
            revision = {"revisionId": f"r{n}"} if can_edit else {}
            return {"documentId": "d", "title": "T", **revision, "tabs": [_tab("t.0", *items)]}

        versions = [1, 2, 2, 2] if settles else [1, 2, 3, 4]
        self.read.side_effect = [version(n) for n in versions]
        result = await call()
        if settles:
            assert result["markdown"] == "- [ ] b\n- [x] a\n"
            assert "checkbox_note" not in result
        else:
            assert result["markdown"] == "- [ ] a\n- [ ] b\n"
            assert result["checkbox_note"] == markdown_export._CHECKBOX_NOTE

    async def test_the_note_is_only_for_a_tab_with_a_checklist(self, monkeypatch):
        call = self._setup(
            monkeypatch,
            _tab("t.0", _item("a", "disc")),
            _tab("t.1", _item("b")),
            export=RuntimeError("boom"),
        )
        assert "checkbox_note" not in await call(tab_id="t.0")


def _laid_out(*content: dict) -> dict:
    """A document whose body elements have their indices."""
    at = 1
    for elem in content:
        runs = elem["paragraph"]["elements"]
        length = sum(len(r["textRun"]["content"]) for r in runs)
        elem.update(startIndex=at, endIndex=at + length)
        at += length
    return _doc(*content)


class TestRebulletCheckedItems:
    """create_paragraph_bullets around a checked item's stand-in (PR #1945 QA round 1)."""

    async def _call(self, document, *ranges, **fields):
        docs, ctx, captured = MagicMock(), MagicMock(), {}
        docs.documents.return_value.get.return_value.execute.return_value = document
        ctx.request_context.lifespan_context.docs_service = docs
        ctx.request_context.lifespan_context.doc_cache = DocContentCache(
            db_path=":memory:", ttl=60, principal="test"
        )

        def tool(**_):
            return lambda func: captured.setdefault(func.__name__, func)

        style.register(tool)
        result = await captured["create_paragraph_bullets"](
            doc_id="d",
            ranges=[{"start_index": lo, "end_index": hi, **fields} for lo, hi in ranges],
            ctx=ctx,
        )
        update = docs.documents.return_value.batchUpdate
        return result, update.call_args.kwargs["body"]["requests"] if update.called else []

    def _mixed(self):
        return _laid_out(_item("a"), _block("☑\tb", 18, 36), _item("c"))

    async def test_a_checked_item_stays_checked_in_a_checklist(self):
        _, requests = await self._call(self._mixed(), (1, 9))
        assert _presets(requests) == [_CHECKBOX, _CHECKBOX]
        bulleted = [r["createParagraphBullets"]["range"] for r in requests if _presets([r])]
        assert bulleted == [{"startIndex": 7, "endIndex": 9}, {"startIndex": 1, "endIndex": 3}]
        assert not any("deleteContentRange" in r or "insertText" in r for r in requests)

    @pytest.mark.parametrize("preset", [_NUMBERED, _DISC])
    async def test_another_preset_keeps_the_state_as_text(self, preset):
        _, requests = await self._call(self._mixed(), (1, 9), bullet_preset=preset)
        assert _presets(requests) == [preset]
        # The tab after the glyph becomes a space: "☑ b".
        assert requests[:2] == [
            {"insertText": {"location": {"index": 5}, "text": " "}},
            {"deleteContentRange": {"range": {"startIndex": 4, "endIndex": 5}}},
        ]

    async def test_an_image_before_the_marker_moves_no_request_off_it(self):
        # PR #1945 QA round 2: the "☑" itself was deleted.
        document = _with_image(_laid_out(_block("☑\tb", 18, 36)))
        (elem,) = document["body"]["content"]
        elem["endIndex"] += 1
        _, requests = await self._call(document, (1, 6), bullet_preset=_NUMBERED)
        assert requests[:2] == [
            {"insertText": {"location": {"index": 4}, "text": " "}},
            {"deleteContentRange": {"range": {"startIndex": 3, "endIndex": 4}}},
        ]

    @pytest.mark.parametrize("preset", [None, _NUMBERED])
    async def test_a_marker_styled_apart_is_still_a_checked_items(self, preset):
        document = _laid_out(_item("a"), _styled_apart("☑", "\tb", 18, 36), _item("c"))
        fields = {"bullet_preset": preset} if preset else {}
        _, requests = await self._call(document, (1, 9), **fields)
        if preset:
            assert requests[0] == {"insertText": {"location": {"index": 5}, "text": " "}}
        else:
            assert _presets(requests) == [_CHECKBOX, _CHECKBOX]
            assert all(
                r["createParagraphBullets"]["range"]["startIndex"] in (1, 7)
                for r in requests
                if "createParagraphBullets" in r
            )

    async def test_a_checked_item_moves_to_the_level_asked_for(self):
        _, requests = await self._call(self._mixed(), (3, 7), nesting_level=1)
        assert _indents(requests) == [(54, 72)]
        assert _presets(requests) == []

    async def test_a_checked_item_already_there_sends_nothing(self):
        result, requests = await self._call(self._mixed(), (3, 7))
        assert result == {"docId": "d", "requests": 0}
        assert requests == []

    async def test_a_quoted_checked_item_cant_be_nested_in_a_checklist(self):
        document = _laid_out(_block("☑\tb", 54, 72, border=True))
        result, requests = await self._call(document, (1, 5), nesting_level=1)
        assert "in a quote" in result["error"]
        assert requests == []

    @pytest.mark.parametrize("first", [_block("☑\ta", 18, 36), _item("a"), _item("a", "disc")])
    @pytest.mark.parametrize("after", [_block("☑\tb", 18, 36), _item("b")])
    async def test_a_quote_inside_an_item_gets_that_items_indent(self, first, after):
        document = _laid_out(
            json.loads(json.dumps(first)), _block("q", 72, 72, border=True), dict(after)
        )
        lo = document["body"]["content"][1]["startIndex"]
        _, requests = await self._call(document, (lo, lo + 2), bullet_preset=_DISC)
        assert _indents(requests)[-1] == (54, 72)


class TestThemeSpacing:
    """The 0 spacing that holds a list together at a checked item isn't the doc's."""

    def _document(self):
        normal = {"namedStyleType": "NORMAL_TEXT"}
        document = _laid_out(_item("a"), _block("☑\tb", 18, 36), _block("text", 0, 0))
        first, second, last = (e["paragraph"] for e in document["body"]["content"])
        first["paragraphStyle"] = {**normal, "spaceBelow": {"magnitude": 0}}
        second["paragraphStyle"].update(normal, spaceAbove={"magnitude": 0})
        last["paragraphStyle"].update(normal)
        return document

    def test_a_theme_read_leaves_it_out(self):
        assert style._read_body_styles(self._document()).get("NORMAL_TEXT", {}) == {}

    def test_only_the_facing_sides_are_held(self):
        content = self._document()["body"]["content"]
        assert style._tight_list_fields(content) == {1: {"spaceBelow"}, 3: {"spaceAbove"}}

    def test_only_the_zeros_this_server_wrote_are_held(self):
        # PR #1945 QA round 2: hand-numbered paragraphs lost their spacing, and a quote's
        # edge, which the writer leaves at 8pt, closed up.
        numbered = [_block(f"{n}.\tclause", 18, 36) for n in (1, 2, 3)]
        for paragraph in numbered:
            paragraph["paragraph"]["paragraphStyle"]["spaceBelow"] = {"unit": "PT"}
        assert style._tight_list_fields(_laid_out(*numbered)["body"]["content"]) == {}
        quoted = _block("☑\ta", 54, 72, border=True)
        quoted["paragraph"]["paragraphStyle"]["spaceBelow"] = {"magnitude": 8}
        document = _laid_out(quoted, _item("b", "disc"))
        assert style._tight_list_fields(document["body"]["content"]) == {}

    def test_a_theme_read_takes_the_spacing_of_the_text_after_the_list(self):
        document = self._document()
        for elem in document["body"]["content"]:
            elem["paragraph"]["paragraphStyle"].setdefault("spaceBelow", {"magnitude": 12})
            elem["paragraph"]["paragraphStyle"].setdefault("spaceAbove", {"magnitude": 3})
        assert style._read_body_styles(document)["NORMAL_TEXT"] == {
            "space_above": 3,
            "space_below": 12,
        }

    @pytest.mark.parametrize("styled_apart", [False, True])
    def test_a_code_blocks_font_isnt_the_normal_text_of_a_list(self, styled_apart):
        # PR #1945 QA round 3: with no plain paragraph, the code block decided.
        code = _block("code", 0, 0)
        code["paragraph"]["elements"][0]["textRun"]["textStyle"] = {
            "weightedFontFamily": {"fontFamily": "Courier New"}
        }
        code["paragraph"]["paragraphStyle"].update(
            spaceAbove={"magnitude": 8}, spaceBelow={"magnitude": 8}
        )
        first = _styled_apart("☑", "\ta", 18, 36) if styled_apart else _block("☑\ta", 18, 36)
        first["paragraph"]["paragraphStyle"]["spaceBelow"] = {"unit": "PT"}
        second = _block("☑\tb", 18, 36)
        second["paragraph"]["paragraphStyle"]["spaceAbove"] = {"unit": "PT"}
        document = _laid_out(code, first, second)
        for elem in document["body"]["content"]:
            elem["paragraph"]["paragraphStyle"]["namedStyleType"] = "NORMAL_TEXT"
        assert style._is_block_paragraph(code["paragraph"])
        assert style._read_body_styles(document) == {}
