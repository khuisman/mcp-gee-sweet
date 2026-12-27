"""Tests for docs table tools and nested table emitter."""

import asyncio
import json
from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools.docs import emitter as emitter_module
from mcp_gee_sweet.tools.docs import tables as tables_module
from mcp_gee_sweet.tools.docs.ast import (
    Cell,
    Image,
    Paragraph,
    RGBColor,
    Row,
    Run,
    Table,
)
from mcp_gee_sweet.tools.docs.content import _html_to_doc_requests, _to_doc_requests
from mcp_gee_sweet.tools.docs.emitter import (
    _LINKED_IMAGE_TEXT_STYLE_FIELDS,
    CellImages,
    _apply_merges,
    _ast_cell_to_doc_cell,
    _build_cell_alignment_requests,
    _build_fill_requests,
    _cell_para_start_for_cursor,
    _fill_nested_cell_content,
    _find_nth_table_in_cell,
    _has_cell_alignment,
    _text_offset_since_last_table,
    ast_to_requests,
    fill_tables,
)
from mcp_gee_sweet.tools.docs.html_parser import TableTooLargeError, _grid_rows, html_to_ast
from mcp_gee_sweet.tools.docs.md_to_html import _md_to_html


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


# ---------------------------------------------------------------------------
# AST construction helpers
# ---------------------------------------------------------------------------


def _cell(text: str, colspan: int = 1, rowspan: int = 1) -> Cell:
    return Cell(children=[Run(text)], colspan=colspan, rowspan=rowspan)


def _row(*cells: Cell) -> Row:
    return Row(cells=list(cells))


def _table(*rows: Row) -> Table:
    return Table(rows=list(rows))


def _tables_in(cell: Cell) -> list[Table]:
    return [child for child in cell.children if isinstance(child, Table)]


def _runs_in(cell: Cell) -> list[Run]:
    return [child for child in cell.children if isinstance(child, Run)]


def _plain_images(svc, doc_id: str = "doc1") -> CellImages:
    """A fill with no cell images, sending each batch through `svc` as-is."""

    async def run_batch(requests: list[dict]) -> None:
        svc.documents().batchUpdate(documentId=doc_id, body={"requests": requests}).execute()

    return CellImages({}, run_batch, lambda _e: None, lambda *_: None)


# ---------------------------------------------------------------------------
# Table structural ops (#146)
# ---------------------------------------------------------------------------


class TestTableRowOrColumnTools:
    """insert/delete_table_row_or_column (#1527)."""

    def _call(self, name, **kwargs):
        docs_svc = MagicMock()
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        result = asyncio.run(_docs_tools[name](doc_id="doc1", ctx=ctx, **kwargs))
        calls = docs_svc.documents.return_value.batchUpdate.call_args_list
        return result, [c.kwargs["body"] for c in calls]

    @pytest.mark.parametrize(
        ("merged", "request_name", "location", "side"),
        [
            ({"dimension": "row", "index": 2, "after": False}, "insertTableRow", (2, 0),
             ("insertBelow", False)),
            ({"dimension": "row", "index": 1}, "insertTableRow", (1, 0), ("insertBelow", True)),
            ({"dimension": "column", "index": 3, "after": False}, "insertTableColumn", (0, 3),
             ("insertRight", False)),
            ({"dimension": "column", "index": 0}, "insertTableColumn", (0, 0),
             ("insertRight", True)),
        ],
    )  # fmt: skip
    def test_insert_sends_the_dimensions_request(self, merged, request_name, location, side):
        result, bodies = self._call("insert_table_row_or_column", table_start_index=5, **merged)
        (body,) = bodies
        (request,) = body["requests"]
        cell = request[request_name]["tableCellLocation"]
        assert cell["tableStartLocation"]["index"] == 5
        assert (cell["rowIndex"], cell["columnIndex"]) == location
        assert request[request_name][side[0]] is side[1]
        assert result == {
            "docId": "doc1",
            "table_start_index": 5,
            "dimension": merged["dimension"],
            "index": merged["index"],
        }

    @pytest.mark.parametrize("dimension", ["row", "column"])
    def test_delete_sends_the_dimensions_request(self, dimension):
        result, bodies = self._call(
            "delete_table_row_or_column", dimension=dimension, table_start_index=5, index=2
        )
        (body,) = bodies
        (request,) = body["requests"]
        name = "deleteTableRow" if dimension == "row" else "deleteTableColumn"
        location = request[name]["tableCellLocation"]
        assert location["tableStartLocation"]["index"] == 5
        assert (location["rowIndex"], location["columnIndex"]) == (
            (2, 0) if dimension == "row" else (0, 2)
        )
        assert result == {
            "docId": "doc1",
            "table_start_index": 5,
            "dimension": dimension,
            "index": 2,
        }

    @pytest.mark.parametrize("name", ["insert_table_row_or_column", "delete_table_row_or_column"])
    def test_unknown_dimension_is_an_error_without_a_call(self, name):
        result, bodies = self._call(name, dimension="cell", table_start_index=5, index=0)
        assert "dimension must be 'row' or 'column'" in result["error"]
        assert bodies == []

    @pytest.mark.parametrize("name", ["insert_table_row_or_column", "delete_table_row_or_column"])
    @pytest.mark.parametrize("dimension", ["row", "column"])
    def test_api_error_returns_error(self, name, dimension):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "API error"
        )
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        result = asyncio.run(
            _docs_tools[name](
                doc_id="doc1", dimension=dimension, table_start_index=5, index=0, ctx=ctx
            )
        )
        assert result == {"error": "API error"}


class TestMergeTableCells:
    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    async def test_sends_correct_request_defaults(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        result = await _docs_tools["merge_table_cells"](
            doc_id="doc1", table_start_index=5, row_index=0, column_index=1, ctx=ctx
        )
        assert result == {
            "docId": "doc1",
            "table_start_index": 5,
            "row_index": 0,
            "column_index": 1,
            "row_span": 1,
            "column_span": 1,
        }
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        tr = body["requests"][0]["mergeTableCells"]["tableRange"]
        assert tr["tableCellLocation"]["tableStartLocation"]["index"] == 5
        assert tr["tableCellLocation"]["rowIndex"] == 0
        assert tr["tableCellLocation"]["columnIndex"] == 1
        assert tr["rowSpan"] == 1
        assert tr["columnSpan"] == 1

    async def test_sends_correct_request_with_spans(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        result = await _docs_tools["merge_table_cells"](
            doc_id="doc1",
            table_start_index=5,
            row_index=1,
            column_index=2,
            row_span=2,
            column_span=3,
            ctx=ctx,
        )
        assert result == {
            "docId": "doc1",
            "table_start_index": 5,
            "row_index": 1,
            "column_index": 2,
            "row_span": 2,
            "column_span": 3,
        }
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        tr = body["requests"][0]["mergeTableCells"]["tableRange"]
        assert tr["rowSpan"] == 2
        assert tr["columnSpan"] == 3

    async def test_marks_doc_cache_dirty(self):
        docs_svc = MagicMock()
        doc_cache = MagicMock()
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=doc_cache)
        await _docs_tools["merge_table_cells"](
            doc_id="doc1", table_start_index=5, row_index=0, column_index=0, ctx=ctx
        )
        doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_api_error_returns_error(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "API error"
        )
        ctx = self._ctx(docs_svc=docs_svc)
        result = await _docs_tools["merge_table_cells"](
            doc_id="doc1", table_start_index=5, row_index=0, column_index=0, ctx=ctx
        )
        assert "error" in result


class TestSetDocTableColumnWidths:
    """set_doc_table_column_widths (#809)."""

    def _call(self, error=None, **kwargs):
        docs_svc = MagicMock()
        batch = docs_svc.documents.return_value.batchUpdate
        batch.return_value.execute.side_effect = error
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        result = asyncio.run(
            _docs_tools["set_doc_table_column_widths"](doc_id="doc1", ctx=ctx, **kwargs)
        )
        bodies = [c.kwargs["body"]["requests"] for c in batch.call_args_list]
        return result, bodies

    @staticmethod
    def _request(start, column, properties):
        return {
            "updateTableColumnProperties": {
                "tableStartLocation": {"index": start},
                "columnIndices": [column],
                "tableColumnProperties": properties,
                "fields": "width,widthType",
            }
        }

    def test_fixed_and_even_columns(self):
        columns = [
            {"column_index": 0, "width_pt": 165},
            {"column_index": 1, "evenly_distributed": True},
        ]
        result, bodies = self._call(table_start_index=5, columns=columns)
        assert result == {"docId": "doc1", "table_start_indices": [5], "columns": columns}
        fixed = {"widthType": "FIXED_WIDTH", "width": {"magnitude": 165, "unit": "PT"}}
        assert bodies == [
            [self._request(5, 0, fixed), self._request(5, 1, {"widthType": "EVENLY_DISTRIBUTED"})]
        ]

    def test_many_tables_go_in_one_batch(self):
        result, bodies = self._call(
            table_start_index=[5, 40], columns=[{"column_index": 0, "width_pt": 72.5}]
        )
        fixed = {"widthType": "FIXED_WIDTH", "width": {"magnitude": 72.5, "unit": "PT"}}
        assert bodies == [[self._request(5, 0, fixed), self._request(40, 0, fixed)]]
        assert result["table_start_indices"] == [5, 40]

    @pytest.mark.parametrize(
        ("column", "message"),
        [
            ({"width_pt": 100}, "column_index must be"),
            ({"column_index": -1, "width_pt": 100}, "column_index must be"),
            ({"column_index": True, "width_pt": 100}, "column_index must be"),
            ({"column_index": 1}, "either width_pt or evenly_distributed"),
            ({"column_index": 1, "evenly_distributed": False}, "either width_pt or"),
            ({"column_index": 1, "width_pt": 9, "evenly_distributed": True}, "not both"),
            ({"column_index": 1, "width_pt": "100"}, "width_pt must be a number"),
            ({"column_index": 1, "evenly_distributed": "yes"}, "must be true or false"),
            ({"column_index": 0, "width_pt": 50}, "already set"),
        ],
    )
    def test_bad_column_is_an_error_without_a_call(self, column, message):
        result, bodies = self._call(
            table_start_index=5, columns=[{"column_index": 0, "width_pt": 100}, column]
        )
        assert result["error"].startswith("columns[1]: ") and message in result["error"]
        assert bodies == []

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"table_start_index": [], "columns": [{"column_index": 0, "width_pt": 100}]},
            {"table_start_index": 5, "columns": []},
        ],
    )
    def test_empty_list_is_an_error_without_a_call(self, kwargs):
        result, bodies = self._call(**kwargs)
        assert "is empty" in result["error"]
        assert bodies == []

    def test_null_for_the_unused_key_counts_as_left_out(self):
        result, bodies = self._call(
            table_start_index=5,
            columns=[{"column_index": 0, "width_pt": 100, "evenly_distributed": None}],
        )
        assert "error" not in result
        assert len(bodies) == 1

    def test_api_error_returns_error(self):
        result, _ = self._call(
            error=Exception("Invalid column index 9."),
            table_start_index=5,
            columns=[{"column_index": 9, "width_pt": 100}],
        )
        assert result == {"error": "Invalid column index 9."}

    def test_widths_read_from_a_table_are_accepted_back(self):
        """get_doc_structure's columnWidths is this tool's `columns`."""
        properties = [
            {"widthType": "FIXED_WIDTH", "width": {"magnitude": 165, "unit": "PT"}},
            {"widthType": "EVENLY_DISTRIBUTED"},
        ]
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 2,
                        "endIndex": 10,
                        "table": {
                            "rows": 0,
                            "columns": 2,
                            "tableStyle": {"tableColumnProperties": properties},
                        },
                    },
                    {"startIndex": 10, "endIndex": 12, "table": {"rows": 0, "columns": 1}},
                ]
            },
        }
        structure = asyncio.run(
            _docs_tools["get_doc_structure"](doc_id="doc1", ctx=_make_ctx(docs_service=docs_svc))
        )
        widths = structure["elements"][0]["columnWidths"]
        assert widths == [
            {"column_index": 0, "width_pt": 165},
            {"column_index": 1, "evenly_distributed": True},
        ]
        assert structure["elements"][1]["columnWidths"] == []
        _, bodies = self._call(table_start_index=5, columns=widths)
        assert bodies == [[self._request(5, i, p) for i, p in enumerate(properties)]]


# ---------------------------------------------------------------------------
# Nested table — parser
# ---------------------------------------------------------------------------


def _nested_html(inner_rows: str = "<tr><td>inner</td></tr>") -> str:
    return f"<table><tr><td><table>{inner_rows}</table></td></tr></table>"


class TestNestedTableParser:
    async def test_simple_nested_table_parsed(self):
        nodes = html_to_ast(_nested_html())
        assert len(nodes) == 1
        outer = nodes[0]
        assert isinstance(outer, Table)
        cell = outer.rows[0].cells[0]
        tables = _tables_in(cell)
        assert len(tables) == 1

    async def test_nested_cell_text_correct(self):
        nodes = html_to_ast(_nested_html())
        inner = _tables_in(nodes[0].rows[0].cells[0])[0]
        assert _runs_in(inner.rows[0].cells[0])[0].text == "inner"

    async def test_outer_cell_has_only_the_nested_table_when_no_surrounding_text(self):
        nodes = html_to_ast(_nested_html())
        cell = nodes[0].rows[0].cells[0]
        assert _runs_in(cell) == []
        assert len(cell.children) == 1

    async def test_nested_table_multiple_rows(self):
        nodes = html_to_ast(_nested_html("<tr><td>R0</td></tr><tr><td>R1</td></tr>"))
        inner = _tables_in(nodes[0].rows[0].cells[0])[0]
        assert len(inner.rows) == 2
        assert _runs_in(inner.rows[0].cells[0])[0].text == "R0"
        assert _runs_in(inner.rows[1].cells[0])[0].text == "R1"

    async def test_nested_table_multiple_cols(self):
        nodes = html_to_ast(_nested_html("<tr><td>A</td><td>B</td></tr>"))
        inner = _tables_in(nodes[0].rows[0].cells[0])[0]
        assert len(inner.rows[0].cells) == 2
        assert _runs_in(inner.rows[0].cells[1])[0].text == "B"

    async def test_non_nested_cell_has_no_table_child(self):
        nodes = html_to_ast("<table><tr><td>plain</td></tr></table>")
        assert _tables_in(nodes[0].rows[0].cells[0]) == []

    async def test_sibling_cell_text_preserved(self):
        # Col 0 has nested table; col 1 has plain text
        nodes = html_to_ast(
            "<table><tr><td><table><tr><td>inner</td></tr></table></td><td>plain</td></tr></table>"
        )
        outer = nodes[0]
        assert _tables_in(outer.rows[0].cells[0]) != []
        assert _runs_in(outer.rows[0].cells[1])[0].text == "plain"

    async def test_table_depth_resets_to_zero(self):
        from mcp_gee_sweet.tools.docs.html_parser import _AstParser

        parser = _AstParser()
        parser.feed(_nested_html())
        assert parser._table_depth == 0
        assert parser._table_stack == []

    # -- issue #108/#275: text sharing a cell with a nested table must not be
    # dropped, and must stay in true source order relative to the table(s) --

    async def test_leading_text_stays_with_outer_cell(self):
        # Exact reproduction from #108: text before the nested <table> used to
        # bleed into the nested table's own first cell instead of staying put.
        nodes = html_to_ast(
            "<table><tr><td>Some label <table><tr><td>inner</td></tr></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert outer.children[0].text == "Some label "
        assert isinstance(outer.children[1], Table)
        assert _runs_in(outer.children[1].rows[0].cells[0])[0].text == "inner"

    async def test_trailing_text_stays_with_outer_cell(self):
        # Text after the nested table already worked before the fix — guard
        # against a regression while touching this code path.
        nodes = html_to_ast(
            "<table><tr><td><table><tr><td>inner</td></tr></table>After</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert isinstance(outer.children[0], Table)
        assert outer.children[1].text == "After"

    async def test_leading_text_formatting_preserved(self):
        nodes = html_to_ast(
            "<table><tr><td>Some <b>bold</b> label "
            "<table><tr><td>inner</td></tr></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        leading_runs = _runs_in(outer)
        texts_and_bold = [(r.text, r.bold) for r in leading_runs]
        assert texts_and_bold == [("Some ", None), ("bold", True), (" label ", None)]

    async def test_leading_and_trailing_text_in_true_order(self):
        # Issue #275: text before AND after a nested table, in the same cell,
        # must preserve true source order — not collapse into one block. The
        # text after the table starts on the line that follows it, so its
        # leading source space is gone (#1418); the order is what this guards.
        nodes = html_to_ast(
            "<table><tr><td>Before <table><tr><td>inner</td></tr></table> After</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        kinds = [type(c).__name__ for c in outer.children]
        assert kinds == ["Run", "Table", "Run"]
        assert outer.children[0].text == "Before "
        assert outer.children[2].text == "After"

    async def test_space_after_a_nested_table_collapses(self):
        # #1418: a nested table is a block, so the text resuming after it starts
        # a new line and the source spacing between </table> and that text
        # collapses at that line's start — " After" used to keep its space and
        # show indented by one character.
        nodes = html_to_ast(
            "<table><tr><td>Before <table><tr><td>inner</td></tr></table> After</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [repr(getattr(c, "text", type(c).__name__)) for c in outer.children] == [
            "'Before '",
            "'Table'",
            "'After'",
        ]

    async def test_space_after_a_nested_table_collapses_before_a_tag_too(self):
        # A tag between the table and its text doesn't restore the spacing: the
        # line still starts at the table's end. Only an authored "&nbsp;"
        # survives, as it does everywhere (#444).
        nodes = html_to_ast(
            "<table><tr><td><table><tr><td>x</td></tr></table> <b> After</b></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert _runs_in(outer)[0].text == "After"
        nodes = html_to_ast(
            "<table><tr><td><table><tr><td>x</td></tr></table>\xa0 After</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert outer.children[1].text == "\xa0 After"

    async def test_an_empty_nested_table_collapses_nothing(self):
        # #1418 QA: an empty <table> builds no node, so nothing was appended to
        # the cell and the flag stays down — the source space between it and the
        # text stays, as on develop: "Before After", not "BeforeAfter".
        nodes = html_to_ast("<table><tr><td>Before<table></table> After</td></tr></table>")
        outer = nodes[0].rows[0].cells[0]
        texts = [getattr(c, "text", None) for c in outer.children]
        assert "".join(t for t in texts if t is not None) == "Before After"

    async def test_space_at_a_cells_start_stays(self):
        # #1418 trims only the line after a nested table; a cell's own first
        # line keeps its leading space, which is #1221's open question, not
        # this fix's.
        nodes = html_to_ast("<table><tr><td> spaced</td></tr></table>")
        assert _runs_in(nodes[0].rows[0].cells[0])[0].text == " spaced"

    async def test_multiple_nested_tables_with_text_between(self):
        # A cell may contain more than one nested table, with text interleaved
        # between them, in true order (not supported before #275).
        nodes = html_to_ast(
            "<table><tr><td>A<table><tr><td>1</td></tr></table>B"
            "<table><tr><td>2</td></tr></table>C</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        kinds = [type(c).__name__ for c in outer.children]
        assert kinds == ["Run", "Table", "Run", "Table", "Run"]
        assert outer.children[0].text == "A"
        assert _runs_in(outer.children[1].rows[0].cells[0])[0].text == "1"
        assert outer.children[2].text == "B"
        assert _runs_in(outer.children[3].rows[0].cells[0])[0].text == "2"
        assert outer.children[4].text == "C"


# ---------------------------------------------------------------------------
# Nested table — emitter phase-1 (ast_to_requests)
# ---------------------------------------------------------------------------


class TestTableCaption:
    """#1402: a <caption>'s text used to be silently dropped with all other
    table-scope text. It now reads above the table, and inside a cell ahead of a
    nested table."""

    async def test_caption_reads_above_the_table(self):
        nodes = html_to_ast("<table><caption>Sales 2026</caption><tr><td>c</td></tr></table>")
        assert isinstance(nodes[0], Paragraph)
        assert [r.text for r in nodes[0].runs] == ["Sales 2026"]
        assert isinstance(nodes[1], Table)

    async def test_caption_keeps_its_inline_styles(self):
        nodes = html_to_ast("<table><caption><b>Q</b> report</caption><tr><td>c</td></tr></table>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("Q", True), (" report", None)]

    async def test_caption_keeps_its_links(self):
        # #1714: a caption isn't bare side (#1404), so a link inside it goes on the
        # block-side stack and keeps its text linked; a bare link around the whole
        # table stops at the table, as bare formatting does.
        nodes = html_to_ast(
            '<table><caption><a href="https://x.test">Q</a> report</caption>'
            "<tr><td>c</td></tr></table>"
        )
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [
            ("Q", "https://x.test"),
            (" report", None),
        ]
        nodes = html_to_ast(
            '<a href="https://x.test"><table><caption>Q</caption><tr><td>c</td></tr></table></a>'
        )
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [("Q", None)]

    async def test_pretty_printed_caption_is_trimmed(self):
        # A browser collapses a caption's leading/trailing formatting whitespace
        # away; an authored "&nbsp;" would stay (#444).
        nodes = html_to_ast(
            "<table>\n  <caption>\n    Sales\n  </caption>\n  <tr><td>c</td></tr>\n</table>"
        )
        assert [r.text for r in nodes[0].runs] == ["Sales"]

    async def test_a_table_with_no_rows_keeps_its_caption(self):
        # The table itself never emits a node; its caption's text is still not
        # dropped.
        nodes = html_to_ast("<table><caption>cap</caption></table><p>x</p>")
        assert [(type(n).__name__, [r.text for r in n.runs]) for n in nodes] == [
            ("Paragraph", ["cap"]),
            ("Paragraph", ["x"]),
        ]

    async def test_a_nested_tables_caption_stays_in_the_cell_before_it(self):
        nodes = html_to_ast(
            "<table><tr><td>a"
            "<table><caption>inner</caption><tr><td>i</td></tr></table>"
            "b</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        # The caption reads on the line after the cell's own text, as a browser
        # draws it above the nested table — not joined onto "a" (PR #1459
        # review, finding 3).
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
            "Table",
            "b",
        ]

    async def test_an_unclosed_caption_closes_at_the_first_row(self):
        # A browser's parser implies </caption> at <tr>: the caption keeps its
        # own text and never swallows the table's content.
        nodes = html_to_ast("<table><caption>cap<tr><td>c</td></tr></table>")
        assert [r.text for r in nodes[0].runs] == ["cap"]
        assert [r.text for r in _runs_in(nodes[1].rows[0].cells[0])] == ["c"]

    async def test_a_table_nested_in_a_caption_keeps_the_outer_tables_own_row(self):
        # PR #1459 review: the caption's capture state lives on the table
        # builder, as in_cell does, so the implied </caption> before a <tr>
        # fires only for the innermost table's own caption. The nested
        # table's <tr> used to close the outer caption through the end-tag
        # path, popping the nested table's element with it: the nested row
        # became the outer table's row and the outer table's own row was
        # lost. What a nested table inside a caption renders as stays with
        # #1402; the caption's own text still reads above the outer table.
        nodes = html_to_ast(
            "<table><caption>Title<table><tr><td>x</td></tr></table><tr><td>y</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["Title"]
        assert len(nodes[1].rows) == 1
        assert [r.text for r in _runs_in(nodes[1].rows[0].cells[0])] == ["y"]

    async def test_text_after_a_caption_still_needs_a_cell(self):
        # Table-scope text outside the caption is still dropped, as before.
        nodes = html_to_ast("<table><caption>cap</caption>lost<tr><td>c</td></tr></table>")
        assert [r.text for r in nodes[0].runs] == ["cap"]
        assert "".join(r.text for r in _runs_in(nodes[1].rows[0].cells[0])) == "c"

    async def test_caption_in_a_cell_is_ignored(self):
        # A <caption> typed inside a cell never captures; its text is cell
        # text, exactly as before #1402.
        nodes = html_to_ast("<table><tr><td><caption>c</caption>x</td></tr></table>")
        assert "".join(r.text for r in _runs_in(nodes[0].rows[0].cells[0])) == "cx"

    async def test_a_quoted_tables_caption_is_quoted_too(self):
        nodes = html_to_ast(
            "<blockquote><table><caption>cap</caption>"
            "<tr><td>c</td></tr></table></blockquote><p>after</p>"
        )
        assert nodes[0].blockquote_depth == 1
        assert nodes[1].blockquote_depth == 1
        assert nodes[2].blockquote_depth == 0

    async def test_an_unclosed_bold_in_a_caption_does_not_leak_into_the_table(self):
        # PR #1459 review, finding 1: the implied </caption> at <tr> closes
        # through the end-tag path, so the <b> opened inside the caption
        # closes with it — the cell's text, and whatever follows the table,
        # keeps its own style instead of the caption's.
        nodes = html_to_ast("<table><caption><b>cap<tr><td>c</td></tr></table><p>after</p>")
        assert [r.bold for r in nodes[0].runs] == [True]
        assert [r.bold for r in _runs_in(nodes[1].rows[0].cells[0])] == [None]
        assert [r.bold for r in nodes[2].runs] == [None]

    async def test_a_caption_that_wraps_across_source_lines_is_one_paragraph(self):
        # PR #1459 review, finding 2: a caption's source line breaks are soft
        # breaks, as any block's are — one space, not a paragraph break.
        nodes = html_to_ast(
            "<table><caption>Quarterly\n  sales</caption><tr><td>c</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["Quarterly sales"]

    async def test_a_trailing_br_in_a_caption_draws_no_empty_line(self):
        # PR #1459 review, finding 2: a <br> that ends the caption's text draws
        # no line, as at any block's end — the caption is not followed by an
        # empty line.
        nodes = html_to_ast("<table><caption>Sales<br></caption><tr><td>c</td></tr></table>")
        assert [r.text for r in nodes[0].runs] == ["Sales"]

    async def test_a_no_rows_nested_caption_starts_on_its_own_line_after_cell_text(self):
        # PR #1459 review, finding 3: the table built no node, but its caption
        # still gets the line after the cell's own text, as it does above a
        # nested table with rows — and the cell's text after it starts on the
        # line after the caption, never joined onto it (#1550).
        nodes = html_to_ast(
            "<table><tr><td>a<table><caption>inner</caption></table>b</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
            "\v",
            "b",
        ]

    async def test_a_no_rows_nested_caption_at_a_cells_end_draws_no_trailing_blank_line(self):
        # PR #1586 review: the break after the caption is drawn only when
        # something follows it in the cell. A cell ending on the caption ends
        # on its text, with no trailing "\v" Docs would draw as a blank line —
        # as develop reads it: a / inner.
        nodes = html_to_ast(
            "<table><tr><td>a<table><caption>inner</caption></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
        ]

    async def test_a_fenced_code_block_in_a_caption_reads_without_an_empty_line(self):
        # PR #1586 review: the <pre>'s own final "\n" — the one markdown-it
        # writes before </pre> — had become "\v", which the caption's edge
        # trim doesn't strip, so the usual fenced-code caption read `x` plus
        # an empty line under it. The </pre> now drops it, as the body </pre>
        # does.
        nodes = html_to_ast(
            "<table><caption><pre><code>x\n</code></pre></caption><tr><td>c</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["x"]

    async def test_a_caption_pre_drops_the_newline_after_its_start_tag(self):
        # The leading mirror: a browser's parser ignores one line break right
        # after <pre>, where the caption read an empty line above the code
        # (PR #1586 review).
        nodes = html_to_ast("<table><caption><pre>\nx</pre></caption><tr><td>c</td></tr></table>")
        assert [r.text for r in nodes[0].runs] == ["x"]

    async def test_caption_pre_code_keeps_each_lines_indentation(self):
        # #1587 review: the "\v"-adjacent whitespace pass in
        # _collapse_soft_breaks read a caption <pre>'s code breaks as a
        # <br>'s and stripped each code line's leading indentation. The
        # caption path now leaves that pass off, so the code keeps its
        # indentation, as on develop — and a caption's own <br> keeps the
        # spaces beside it too, as it always did.
        nodes = html_to_ast(
            "<table><caption><pre>def f():\n    return 1</pre></caption><tr><td>x</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["def f():\v    return 1"]
        nodes = html_to_ast("<table><caption>a <br> b</caption><tr><td>c</td></tr></table>")
        assert "".join(r.text for r in nodes[0].runs) == "a \v b"

    async def test_whitespace_after_a_no_rows_nested_caption_draws_no_break(self):
        # PR #1586 review: a lone space after </table> drew the caption's
        # pending break and ended the cell on a line holding that space.
        # The break now waits for runs a reader sees, and the spacing after a
        # no-rows table collapses as #1418's does after one with rows — as
        # develop reads it: a / inner.
        nodes = html_to_ast(
            "<table><tr><td>a<table><caption>inner</caption></table> </td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
        ]

    async def test_text_after_a_no_rows_nested_caption_starts_its_line_clean(self):
        # The same spacing collapse on the path with text: `</table> b` starts
        # its new line with no leading space (PR #1586 review).
        nodes = html_to_ast(
            "<table><tr><td>a<table><caption>inner</caption></table> b</td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
            "\v",
            "b",
        ]

    async def test_a_pending_caption_break_draws_before_a_nested_table_after_it(self):
        # PR #1586 review: the same pending break draws before a later nested
        # table too, keeping the table's block off the caption's line.
        nodes = html_to_ast(
            "<table><tr><td>a<table><caption>inner</caption></table>"
            "<table><tr><td>x</td></tr></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
            "\v",
            "Table",
        ]

    async def test_text_after_a_nested_table_in_a_caption_reads_on_its_own_line(self):
        # #1550: the nested table inside a caption is dropped (as on develop,
        # deferred with #1402), but the caption's text on either side of it
        # reads separated, as a browser's caption box draws it — not joined
        # onto one run-together line.
        nodes = html_to_ast(
            "<table><caption>Title<table><tr><td>x</td></tr></table>Sub</caption>"
            "<tr><td>y</td></tr></table>"
        )
        assert [[r.text for r in n.runs] for n in nodes[:2]] == [["Title"], ["Sub"]]
        assert isinstance(nodes[2], Table)

    async def test_two_captions_read_as_separate_paragraphs(self):
        # #1550: a browser's parser implies </caption> at a second <caption>,
        # and draws both caption boxes stacked; reading them as one run joined
        # the two.
        nodes = html_to_ast(
            "<table><caption>A</caption><caption>B</caption><tr><td>c</td></tr></table>"
        )
        assert [[r.text for r in n.runs] for n in nodes[:2]] == [["A"], ["B"]]
        assert isinstance(nodes[2], Table)

    async def test_a_caption_reopened_after_a_row_reads_as_its_own_paragraph(self):
        # #1550: same implied close and same stacking for a caption reopened
        # later in the same table.
        nodes = html_to_ast(
            "<table><caption>A</caption><tr><td>x</td></tr><caption>B</caption>"
            "<tr><td>y</td></tr></table>"
        )
        assert [[r.text for r in n.runs] for n in nodes[:2]] == [["A"], ["B"]]
        assert len(nodes[2].rows) == 2

    async def test_a_nested_caption_after_a_br_draws_no_empty_line(self):
        # #1550: the <br> already broke the line, so the caption of the table
        # after it starts right there — no second break, no empty line.
        nodes = html_to_ast(
            "<table><tr><td>a<br><table><caption>inner</caption>"
            "<tr><td>i</td></tr></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "a",
            "\v",
            "inner",
            "Table",
        ]

    async def test_a_nested_caption_after_a_nested_table_draws_no_empty_line(self):
        # #1550: a nested table is a block, so the caption of the table after
        # it starts on the line the block already ended — not on an empty
        # line of its own.
        nodes = html_to_ast(
            "<table><tr><td><table><tr><td>x</td></tr></table>"
            "<table><caption>inner</caption><tr><td>i</td></tr></table></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "Table",
            "inner",
            "Table",
        ]

    async def test_a_pre_in_a_caption_keeps_its_lines(self):
        # #1550: a <pre> inside a caption is code, as a <pre> block anywhere is
        # — its line breaks are the code's, not soft breaks a browser would
        # show as one space.
        nodes = html_to_ast(
            "<table><caption><pre>line1\nline2</pre></caption><tr><td>c</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["line1\vline2"]

    async def test_a_pre_in_a_caption_hardens_only_its_own_line_breaks(self):
        # PR #1586 review: one <pre> used to make every line break in the
        # caption a hard break. Only the text inside the <pre> keeps its "\n"s;
        # the caption's own source line break outside it collapses to one
        # space, as a browser (and develop) shows it.
        nodes = html_to_ast(
            "<table><caption>Quarterly\nresults <pre>x\ny</pre></caption>"
            "<tr><td>c</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["Quarterly results ", "x\vy"]

    async def test_an_open_cell_pre_does_not_leak_into_a_nested_caption(self):
        # #1550: the outer cell's <pre> count is saved when the nested table
        # opens and restored when it closes, so a <br> inside the nested
        # table's caption is the caption's own line break, not the pre's
        # literal "\n" collapsed to a space.
        nodes = html_to_ast(
            "<table><tr><td><pre>p<table><caption>cap<br>after</caption>"
            "<tr><td>i</td></tr></table></pre></td></tr></table>"
        )
        outer = nodes[0].rows[0].cells[0]
        assert [ch.text if hasattr(ch, "text") else type(ch).__name__ for ch in outer.children] == [
            "p",
            "\v",
            "cap",
            "\vafter",
            "Table",
        ]

    async def test_a_table_at_table_scope_restores_no_stale_pre_depth(self):
        # PR #1586 review: saved_cell_pre_depth was saved only when a nested
        # table opened in a cell or a caption, but every nested </table>
        # restored it — so a table opened at table scope brought back an
        # earlier table's count, and the caption after it read its <br> as the
        # closed <pre>'s "\n" collapsed to a space. The save is consumed at
        # the restore now, so the caption breaks at its <br> as develop does.
        nodes = html_to_ast(
            "<table><tr><td><pre>p<table><tr><td>i</td></tr></table></pre></td></tr>"
            "<tr><table><tr><td>z</td></tr></table><caption>a<br>b</caption></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["a", "\vb"]
        assert isinstance(nodes[1], Table)

    async def test_a_p_in_a_caption_breaks_the_line(self):
        # #1550: a <p> inside a caption can't open a block at table scope, but
        # a browser draws it as its own line in the caption box, so the caption
        # reads One / Two — not OneTwo.
        nodes = html_to_ast(
            "<table><caption><p>One</p><p>Two</p></caption><tr><td>c</td></tr></table>"
        )
        assert [r.text for r in nodes[0].runs] == ["One", "\v", "Two"]

    async def test_an_hr_in_a_caption_breaks_the_line(self):
        # #1550: same line for an <hr>: the rule itself stays dropped with the
        # unrecognized tag, but the text on either side reads separated.
        nodes = html_to_ast("<table><caption>One<hr>Two</caption><tr><td>c</td></tr></table>")
        assert [r.text for r in nodes[0].runs] == ["One", "\v", "Two"]

    async def test_a_caption_holding_only_a_br_is_one_empty_line(self):
        # #1550: a caption that held only a <br> is one empty line above the
        # table, as any block's `<p><br></p>` is — it isn't dropped, and the
        # segment flags it left behind don't leak into what follows.
        nodes = html_to_ast("<table><caption><br></caption><tr><td>c</td></tr></table>")
        assert isinstance(nodes[0], Paragraph)
        assert nodes[0].runs == []
        assert isinstance(nodes[1], Table)

    async def test_an_empty_caption_picks_up_no_blank_line_from_an_earlier_br(self):
        # PR #1586 review: a <br> in an earlier paragraph used to leak into an
        # empty caption through the parser's segment flag, reading as one blank
        # line above the table. The flag lives on the table builder now,
        # cleared when the capture starts, so only the caption's own <br>
        # counts.
        nodes = html_to_ast("<p>a<br>b</p><table><caption></caption><tr><td>c</td></tr></table>")
        assert [type(n).__name__ for n in nodes] == ["Paragraph", "Table"]
        assert [r.text for r in nodes[0].runs] == ["a", "\vb"]

    async def test_a_br_in_a_table_nested_in_a_caption_sets_no_caption_blank_line(self):
        # PR #1586 review, same leak from the other side: a <br> in a cell of a
        # table nested inside the caption isn't the caption's, so the resumed
        # stretch after it reads as nothing, not as one blank line.
        nodes = html_to_ast(
            "<table><caption>Title<table><tr><td>a<br>b</td></tr></table>"
            "</caption><tr><td>y</td></tr></table>"
        )
        assert [[r.text for r in n.runs] for n in nodes[:1]] == [["Title"]]
        assert isinstance(nodes[1], Table)

    async def test_an_unclosed_table_at_end_of_input_keeps_its_caption(self):
        # #1550: an unclosed <table> closes as its </table> would: its caption
        # still reads above it, instead of the whole table — caption included —
        # vanishing at end of input.
        nodes = html_to_ast("<p>x</p><table><caption>cap</caption>")
        assert [[r.text for r in n.runs] for n in nodes] == [["x"], ["cap"]]

    async def test_an_unclosed_table_with_rows_still_builds(self):
        # #1550: same unwind with rows and an open cell.
        nodes = html_to_ast("<p>x</p><table><caption>cap</caption><tr><td>c</td></tr>")
        assert [r.text for r in nodes[1].runs] == ["cap"]
        assert [r.text for r in _runs_in(nodes[2].rows[0].cells[0])] == ["c"]


class TestNestedTableEmitter:
    async def test_outer_table_emits_insert_table(self):
        requests, _tables = _html_to_doc_requests(
            "<table><tr><td><table><tr><td>x</td></tr></table></td></tr></table>"
        )
        table_inserts = [r for r in requests if "insertTable" in r]
        # Only the OUTER table is inserted in phase 1; nested table is handled by fill_tables
        assert len(table_inserts) == 1
        assert table_inserts[0]["insertTable"]["rows"] == 1
        assert table_inserts[0]["insertTable"]["columns"] == 1

    async def test_tables_list_contains_outer_with_nested_cell(self):
        _, tables = _html_to_doc_requests(
            "<table><tr><td><table><tr><td>x</td></tr></table></td></tr></table>"
        )
        assert len(tables) == 1
        assert _tables_in(tables[0].rows[0].cells[0]) != []


# ---------------------------------------------------------------------------
# Nested table — pure helpers (_ast_cell_to_doc_cell, _cell_para_start_for_cursor,
# _text_offset_since_last_table, _find_nth_table_in_cell)
# ---------------------------------------------------------------------------


def _para_elem(start_index: int, end_index: int | None = None) -> dict:
    return {"paragraph": {}, "startIndex": start_index, "endIndex": end_index or start_index + 1}


def _table_content_elem(inner_doc_table: dict) -> dict:
    return {"table": inner_doc_table}


class TestAstCellToDocCell:
    async def test_single_cell_matches(self):
        ast_table = _table(_row(_cell("x")))
        doc_cell = {"startIndex": 9, "content": [_para_elem(10)]}
        doc_table = {"tableRows": [{"tableCells": [doc_cell]}]}
        assert _ast_cell_to_doc_cell(doc_table, ast_table, r=0, ast_col=0) is doc_cell

    async def test_second_column_matches_by_position(self):
        ast_table = _table(_row(_cell("a"), _cell("b")))
        doc_cell_a = {"startIndex": 9, "content": [_para_elem(10)]}
        doc_cell_b = {"startIndex": 19, "content": [_para_elem(20)]}
        doc_table = {"tableRows": [{"tableCells": [doc_cell_a, doc_cell_b]}]}
        assert _ast_cell_to_doc_cell(doc_table, ast_table, r=0, ast_col=1) is doc_cell_b

    async def test_row_out_of_range_returns_none(self):
        ast_table = _table(_row(_cell("x")))
        doc_table = {"tableRows": []}
        assert _ast_cell_to_doc_cell(doc_table, ast_table, r=0, ast_col=0) is None


class TestCellParaStartForCursor:
    async def test_cursor_zero_returns_first_paragraph(self):
        ast_cell = Cell(children=[Run("x")])
        doc_cell = {"content": [_para_elem(10)]}
        assert _cell_para_start_for_cursor(doc_cell, ast_cell, cursor=0) == 10

    async def test_after_one_table_returns_second_paragraph(self):
        inner = _table(_row(_cell("x")))
        ast_cell = Cell(children=[inner, Run("After")])
        doc_cell = {
            "content": [_para_elem(10), _table_content_elem({"tableRows": []}), _para_elem(20)]
        }
        assert _cell_para_start_for_cursor(doc_cell, ast_cell, cursor=1) == 20

    async def test_missing_paragraph_returns_none(self):
        inner = _table(_row(_cell("x")))
        ast_cell = Cell(children=[inner, Run("After")])
        doc_cell = {"content": [_para_elem(10)]}  # no paragraph after the table yet
        assert _cell_para_start_for_cursor(doc_cell, ast_cell, cursor=1) is None

    async def test_after_a_table_past_split_text_returns_the_paragraph_after_it(self):
        # Text holding a "\n" before the table is two paragraphs, so the paragraph
        # after the table is the third, not the second (PR #1664 QA round 1).
        inner = _table(_row(_cell("x")))
        ast_cell = Cell(children=[Run("l1\nl2"), inner, Run("b")])
        doc_cell = {
            "content": [
                _para_elem(10),
                _para_elem(13),
                _table_content_elem({"tableRows": []}),
                _para_elem(30),
            ]
        }
        assert _cell_para_start_for_cursor(doc_cell, ast_cell, cursor=2) == 30

    async def test_after_the_second_table_skips_split_text_between(self):
        t1, t2 = _table(_row(_cell("1"))), _table(_row(_cell("2")))
        ast_cell = Cell(children=[t1, Run("m1\nm2"), t2, Run("c")])
        doc_cell = {
            "content": [
                _para_elem(10),
                _table_content_elem({"tableRows": []}),
                _para_elem(20),
                _para_elem(23),
                _table_content_elem({"tableRows": []}),
                _para_elem(40),
            ]
        }
        assert _cell_para_start_for_cursor(doc_cell, ast_cell, cursor=3) == 40


class TestTextOffsetSinceLastTable:
    async def test_no_preceding_children_is_zero(self):
        assert _text_offset_since_last_table([Run("x")], cursor=0) == 0

    async def test_sums_runs_since_start(self):
        children = [Run("AB"), Run("CDE")]
        assert _text_offset_since_last_table(children, cursor=2) == 5

    async def test_stops_at_nearest_preceding_table(self):
        inner = _table(_row(_cell("x")))
        children = [Run("AB"), inner, Run("CDE")]
        assert _text_offset_since_last_table(children, cursor=3) == 3

    async def test_zero_for_a_table_immediately_after_another_table(self):
        t1 = _table(_row(_cell("x")))
        t2 = _table(_row(_cell("y")))
        children = [t1, t2]
        assert _text_offset_since_last_table(children, cursor=1) == 0


class TestFindNthTableInCell:
    async def test_finds_only_table(self):
        ast_table = _table(_row(_cell("x")))
        nested_doc_table = {"tableRows": [{"tableCells": [{"content": [_para_elem(30)]}]}]}
        doc_cell = {
            "startIndex": 9,
            "content": [_para_elem(10), _table_content_elem(nested_doc_table)],
        }
        doc_table = {"tableRows": [{"tableCells": [doc_cell]}]}
        result = _find_nth_table_in_cell(doc_table, ast_table, r=0, c=0, occurrence=0)
        assert result is nested_doc_table

    async def test_second_occurrence_found(self):
        ast_table = _table(_row(_cell("x")))
        first_nested = {"tableRows": [{"tableCells": [{"content": [_para_elem(30)]}]}]}
        second_nested = {"tableRows": [{"tableCells": [{"content": [_para_elem(50)]}]}]}
        doc_cell = {
            "startIndex": 9,
            "content": [
                _para_elem(10),
                _table_content_elem(first_nested),
                _para_elem(40),
                _table_content_elem(second_nested),
            ],
        }
        doc_table = {"tableRows": [{"tableCells": [doc_cell]}]}
        result = _find_nth_table_in_cell(doc_table, ast_table, r=0, c=0, occurrence=1)
        assert result is second_nested

    async def test_occurrence_not_found_returns_none(self):
        ast_table = _table(_row(_cell("x")))
        doc_cell = {"startIndex": 9, "content": [_para_elem(10)]}
        doc_table = {"tableRows": [{"tableCells": [doc_cell]}]}
        assert _find_nth_table_in_cell(doc_table, ast_table, r=0, c=0, occurrence=0) is None


# ---------------------------------------------------------------------------
# Nested table — _fill_nested_cell_content (end-to-end round/re-fetch behavior)
#
# FakeDoc/Para/TableNode are a minimal Google-Docs-like simulator: they
# actually apply insertText/insertTable mutations and re-derive indices on
# every get(), instead of relying on hand-computed index fixtures — this
# nested re-fetch/recursion logic is easy to get subtly wrong, and a hand-
# computed fixture can't catch that the way an executable model can.
# ---------------------------------------------------------------------------


IMG = "▣"  # how FakeDoc shows an inline image in a paragraph's text


class Para:
    def __init__(self, text: str = ""):
        self.text = text
        self.alignment: str | None = None  # set by updateParagraphStyle (#1095)

    def size(self) -> int:
        return len(self.text) + 1  # implicit trailing newline

    def to_elem(self, start: int) -> dict:
        return {"paragraph": {}, "startIndex": start, "endIndex": start + self.size()}


class FakeCell:
    def __init__(self):
        self.content: list = [Para("")]

    def size(self) -> int:
        # A cell's start index, then its content: a cell has no end index of its own
        # (confirmed live; _inserted_table_length counts the same way, #1321).
        return 1 + sum(c.size() for c in self.content)

    def to_elem(self, start: int) -> dict:
        idx = start + 1
        elems = []
        for c in self.content:
            elems.append(c.to_elem(idx))
            idx += c.size()
        return {"startIndex": start, "endIndex": start + self.size(), "content": elems}


class TableNode:
    def __init__(self, rows: int, cols: int):
        self.rows: list[list[FakeCell]] = [[FakeCell() for _ in range(cols)] for _ in range(rows)]

    def size(self) -> int:
        return 1 + sum(1 + sum(c.size() for c in row) for row in self.rows) + 1

    def to_elem(self, start: int) -> dict:
        idx = start + 1
        row_dicts = []
        for row in self.rows:
            row_start = idx
            idx += 1
            cell_dicts = []
            for cell in row:
                cell_dicts.append(cell.to_elem(idx))
                idx += cell.size()
            row_dicts.append({"tableCells": cell_dicts, "startIndex": row_start})
        return {
            "table": {"tableRows": row_dicts},
            "startIndex": start,
            "endIndex": start + self.size(),
        }


class FakeDoc:
    """A tiny in-memory stand-in for the Docs API's document tree — only
    supports what the nested-table fill path needs: insertText and
    insertTable, applied against a mutable tree, with indices re-derived
    fresh on every get()."""

    def __init__(self):
        self.content: list = [Para("")]
        # Each updateTextStyle(fields="*") clear, as the objects it covered when it
        # was sent: every TableNode wholly inside its range, and every Para whose
        # mark (its last index) is inside it (#1321).
        self.style_clears: list[list] = []

    def _find_para(self, index: int):
        # Walk the object tree and the freshly computed get() dict in lockstep,
        # so index math is never duplicated — only to_elem() computes indices.
        doc_dict = self.get()

        def walk(objs, dict_elems):
            for i, (obj, dict_elem) in enumerate(zip(objs, dict_elems, strict=True)):
                if isinstance(obj, Para):
                    if dict_elem["startIndex"] <= index <= dict_elem["endIndex"]:
                        return obj, dict_elem["startIndex"], objs, i
                else:
                    for row_obj, row_elem in zip(
                        obj.rows, dict_elem["table"]["tableRows"], strict=True
                    ):
                        for cell_obj, cell_elem in zip(
                            row_obj, row_elem["tableCells"], strict=True
                        ):
                            result = walk(cell_obj.content, cell_elem["content"])
                            if result:
                                return result
            return None

        result = walk(self.content, doc_dict["body"]["content"])
        if result is None:
            raise ValueError(f"no paragraph found for index {index}")
        return result

    def insert_text(self, index: int, text: str):
        # A "\n" in inserted text ends a paragraph, as in Docs: the text up to it stays
        # in this one and the rest goes in new paragraphs after it (PR #1664 QA round 1).
        para, start, elems, pos = self._find_para(index)
        offset = index - start
        lines = (para.text[:offset] + text + para.text[offset:]).split("\n")
        para.text = lines[0]
        for i, line in enumerate(lines[1:], start=1):
            elems.insert(pos + i, Para(line))

    def insert_table(self, index: int, rows: int, cols: int):
        para, start, elems, pos = self._find_para(index)
        offset = index - start
        before, after = para.text[:offset], para.text[offset:]
        para.text = before
        elems.insert(pos + 1, TableNode(rows, cols))
        elems.insert(pos + 2, Para(after))

    def batch_update(self, requests: list[dict]):
        for req in requests:
            if "insertText" in req:
                self.insert_text(req["insertText"]["location"]["index"], req["insertText"]["text"])
            elif "insertInlineImage" in req:
                # An inline object takes one index, like a character (#1073).
                self.insert_text(req["insertInlineImage"]["location"]["index"], IMG)
            elif "insertTable" in req:
                it = req["insertTable"]
                self.insert_table(it["location"]["index"], it["rows"], it["columns"])
            elif "mergeTableCells" in req:
                # Real mergeTableCells doesn't delete content or shift indices —
                # covered cells remain physical entries (see _physical_to_ast_indices) —
                # so this simulator has nothing to mutate; the fill step already knows
                # to skip covered cells based on the AST's own colspan/rowspan.
                pass
            elif "updateTableColumnProperties" in req:
                utcp = req["updateTableColumnProperties"]
                table = self._check_table_start(utcp["tableStartLocation"])
                # Mirrors the real API's 400 "Invalid column index N."
                for col_idx in utcp["columnIndices"]:
                    if col_idx >= len(table.rows[0]):
                        raise ValueError(f"invalid column index {col_idx}")
            elif "updateTableCellStyle" in req:
                loc = req["updateTableCellStyle"]["tableRange"]["tableCellLocation"]
                self._check_table_start(loc["tableStartLocation"])
            elif "updateParagraphStyle" in req:
                self.update_paragraph_style(req["updateParagraphStyle"])
            elif "updateTextStyle" in req and req["updateTextStyle"]["fields"] == "*":
                self.record_style_clear(req["updateTextStyle"]["range"])

    def _walk_elements(self):
        """Yield (object, startIndex, endIndex) for every Para and TableNode, at any
        depth, from a fresh get()."""

        def walk(objs, dict_elems):
            for obj, elem in zip(objs, dict_elems, strict=True):
                yield obj, elem["startIndex"], elem["endIndex"]
                if isinstance(obj, TableNode):
                    for row_obj, row_elem in zip(obj.rows, elem["table"]["tableRows"], strict=True):
                        for cell_obj, cell_elem in zip(
                            row_obj, row_elem["tableCells"], strict=True
                        ):
                            yield from walk(cell_obj.content, cell_elem["content"])

        yield from walk(self.content, self.get()["body"]["content"])

    def record_style_clear(self, rng: dict):
        start, end = rng["startIndex"], rng["endIndex"]

        def inside(obj, s: int, e: int) -> bool:
            if isinstance(obj, TableNode):
                return start <= s and e <= end
            return start <= e - 1 < end  # a Para's mark is its last index

        self.style_clears.append([obj for obj, s, e in self._walk_elements() if inside(obj, s, e)])

    def update_paragraph_style(self, ups: dict):
        # Only the alignment field is modelled. A range taking in a whole table would
        # restyle that table's own cells too, so it's rejected here (#1095).
        start, end = ups["range"]["startIndex"], ups["range"]["endIndex"]
        assert ups["fields"] == "alignment"
        elements = list(self._walk_elements())
        for obj, s, e in elements:
            if isinstance(obj, TableNode) and start <= s and e <= end:
                raise ValueError(f"paragraph style range {start}-{end} spans a table")
        for obj, s, e in elements:
            if isinstance(obj, Para) and s < end and e > start:
                obj.alignment = ups["paragraphStyle"]["alignment"]

    def _check_table_start(self, location: dict) -> "TableNode":
        # Mirrors the real API's 400 "The provided table start location is
        # invalid." for an index that isn't a top-level table's current start (#1053).
        for obj, elem in zip(self.content, self.get()["body"]["content"], strict=True):
            if isinstance(obj, TableNode) and elem["startIndex"] == location["index"]:
                return obj
        raise ValueError(f"invalid table start location {location['index']}")

    def get(self) -> dict:
        idx = 0
        out = []
        for e in self.content:
            out.append(e.to_elem(idx))
            idx += e.size()
        return {"body": {"content": out}}

    def describe_cell(self, table_index: int, row: int, col: int) -> list[str]:
        cell = self.content[table_index].rows[row][col]
        out = []
        for c in cell.content:
            if isinstance(c, Para):
                if c.text:
                    out.append(f"Para:{c.text}")
            else:
                out.append("Table")
        return out


class TestFillNestedCellContent:
    """Drive the real multi-round fill algorithm against the FakeDoc simulator
    above — far more trustworthy
    than hand-computed index fixtures for this much re-fetch/recursion logic
    (issues #108, #275)."""

    async def _run(self, outer_cell: Cell) -> FakeDoc:
        doc = FakeDoc()
        doc.content = [TableNode(1, 1)]
        ast_table = Table(rows=[Row(cells=[outer_cell])])

        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )

        def do_batch(documentId, body):
            doc.batch_update(body["requests"])
            m = MagicMock()
            m.execute.return_value = {}
            return m

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        await _fill_nested_cell_content(svc, "doc1", [ast_table], _plain_images(svc))
        return doc

    async def test_leading_text_only(self):
        # children = [Run("Some label "), Table(inner)] — issue #108's exact repro.
        inner = _table(_row(_cell("inner")))
        doc = await self._run(Cell(children=[Run("Some label "), inner]))
        assert doc.describe_cell(0, 0, 0) == ["Para:Some label ", "Table"]

    async def test_trailing_text_only_regression_guard(self):
        inner = _table(_row(_cell("inner")))
        doc = await self._run(Cell(children=[inner, Run("After")]))
        assert doc.describe_cell(0, 0, 0) == ["Table", "Para:After"]

    async def test_leading_and_trailing_text_around_one_table(self):
        # Issue #275's exact repro: text before AND after one nested table must
        # land on the correct side of it, not both merge before the table.
        inner = _table(_row(_cell("Inner")))
        doc = await self._run(Cell(children=[Run("Before "), inner, Run(" After")]))
        assert doc.describe_cell(0, 0, 0) == ["Para:Before ", "Table", "Para: After"]

    async def test_two_nested_tables_with_text_between(self):
        # General case: multiple nested tables in one cell, with text
        # interleaved — validates the fully general children ordering.
        t1 = _table(_row(_cell("1")))
        t2 = _table(_row(_cell("2")))
        doc = await self._run(Cell(children=[Run("A"), t1, Run("B"), t2, Run("C")]))
        assert doc.describe_cell(0, 0, 0) == [
            "Para:A",
            "Table",
            "Para:B",
            "Table",
            "Para:C",
        ]

    async def test_nested_tables_own_text_is_filled(self):
        # A nested table's own plain cells must be filled too — not just its
        # shell inserted (a regression this exact test class caught once).
        inner = _table(_row(_cell("Inner")))
        doc = await self._run(Cell(children=[Run("Before "), inner, Run(" After")]))
        outer_table = doc.content[0]
        outer_cell = outer_table.rows[0][0]
        nested_table = next(c for c in outer_cell.content if isinstance(c, TableNode))
        nested_cell = nested_table.rows[0][0]
        assert [
            f"Para:{c.text}" if isinstance(c, Para) else "Table" for c in nested_cell.content
        ] == ["Para:Inner"]

    async def test_deeply_nested_mixed_content_at_every_level(self):
        # A nested table's own cell may itself contain a further nested table,
        # with text on both sides, at any depth.
        deep = _table(_row(_cell("deep")))
        mid = _table(_row(Cell(children=[Run("mid-before "), deep, Run(" mid-after")])))
        doc = await self._run(Cell(children=[Run("outer-before "), mid, Run(" outer-after")]))
        assert doc.describe_cell(0, 0, 0) == [
            "Para:outer-before ",
            "Table",
            "Para: outer-after",
        ]

        outer_cell = doc.content[0].rows[0][0]
        mid_table = next(c for c in outer_cell.content if isinstance(c, TableNode))
        mid_cell = mid_table.rows[0][0]
        assert [f"Para:{c.text}" if isinstance(c, Para) else "Table" for c in mid_cell.content] == [
            "Para:mid-before ",
            "Table",
            "Para: mid-after",
        ]

        deep_table = next(c for c in mid_cell.content if isinstance(c, TableNode))
        deep_cell = deep_table.rows[0][0]
        assert [c.text for c in deep_cell.content if isinstance(c, Para) and c.text] == ["deep"]

    @staticmethod
    def _cell_items(cell: FakeCell) -> tuple[Para, TableNode, Para]:
        tables = [c for c in cell.content if isinstance(c, TableNode)]
        assert len(tables) == 1
        pos = cell.content.index(tables[0])
        return cell.content[pos - 1], tables[0], cell.content[pos + 1]

    async def test_nested_table_and_the_paragraph_after_it_are_cleared(self):
        # #1321: insertTable gives a nested table's empty cells, and the paragraph
        # after it, the style of the text before it (bold "a" made "x" and "b" bold).
        # Right after its insertTable, one `*` clear covers the table and the next
        # paragraph's mark, and not the mark of the text before it.
        inner = _table(_row(_cell("x"), Cell(children=[])))
        doc = await self._run(Cell(children=[Run("a", bold=True), inner, Run("b")]))
        before, table, after = self._cell_items(doc.content[0].rows[0][0])
        assert (before.text, after.text) == ("a", "b")
        table_clears = [c for c in doc.style_clears if table in c]
        assert len(table_clears) == 1
        assert after in table_clears[0]
        assert before not in table_clears[0]

    async def test_nested_table_cleared_with_no_text_after_it(self):
        # The paragraph after the table is cleared even when nothing is written in
        # it, so text typed there later doesn't take the style before the table.
        inner = _table(_row(Cell(children=[])))
        doc = await self._run(Cell(children=[Run("c", italic=True), inner]))
        before, table, after = self._cell_items(doc.content[0].rows[0][0])
        assert after.text == ""
        clear = next(c for c in doc.style_clears if table in c)
        assert after in clear
        assert before not in clear

    async def test_every_nested_table_at_every_depth_is_cleared(self):
        # A 2x3 table (a size the length formula was confirmed live for) and a
        # further table nested in its cell: each gets its own clear, covering it
        # and the paragraph after it.
        deep = _table(_row(_cell("deep")))
        mid = Table(
            rows=[
                Row(cells=[Cell(children=[Run("m", bold=True), deep]), _cell("2"), _cell("3")]),
                Row(cells=[_cell("4"), _cell("5"), _cell("6")]),
            ]
        )
        doc = await self._run(Cell(children=[Run("o", bold=True), mid, Run("after")]))
        _, mid_table, mid_after = self._cell_items(doc.content[0].rows[0][0])
        deep_before, deep_table, deep_after = self._cell_items(mid_table.rows[0][0])
        mid_clear = next(c for c in doc.style_clears if mid_table in c)
        assert mid_after in mid_clear
        deep_clear = next(c for c in doc.style_clears if deep_table in c and mid_table not in c)
        assert deep_after in deep_clear
        assert deep_before not in deep_clear

    async def test_text_after_a_table_past_multi_line_text_lands_after_it(self):
        # PR #1664 QA round 1: a cell <pre>'s "\n" splits its text into several
        # paragraphs, and the text after the nested table went in front of the
        # pre's last line instead of after the table.
        inner = _table(_row(_cell("n")))
        t2 = _table(_row(_cell("m")))
        doc = await self._run(Cell(children=[Run("l1\nl2"), inner, Run("b1\nb2"), t2, Run("c")]))
        assert doc.describe_cell(0, 0, 0) == [
            "Para:l1",
            "Para:l2",
            "Table",
            "Para:b1",
            "Para:b2",
            "Table",
            "Para:c",
        ]

    async def test_plain_cells_produce_no_calls(self):
        ast_table = _table(_row(_cell("plain")))
        svc = MagicMock()
        await _fill_nested_cell_content(svc, "doc1", [ast_table], _plain_images(svc))
        svc.documents.return_value.get.assert_not_called()
        svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_degenerate_zero_column_table_does_not_abandon_trailing_content(self):
        # A table with a row but no cells has num_cols == 0, so the
        # `num_rows > 0 and num_cols > 0` guard skips its insertTable request —
        # that round then has no requests at all. The loop must not treat an
        # empty round as "done": trailing content after the skipped table still
        # needs to be processed, not silently abandoned.
        degenerate = Table(rows=[Row(cells=[])])
        doc = await self._run(Cell(children=[degenerate, Run("After")]))
        assert doc.describe_cell(0, 0, 0) == ["Para:After"]

    async def test_image_child_is_skipped_not_looped_on(self):
        # #509: a cell with a nested table and an Image used to stay pending
        # forever, since the run-group loop stopped at the Image without advancing.
        # The Image never resolved here, so it's written as its fallback text (#1099),
        # as _build_fill_requests writes it in a plain cell: "image", since a drive:
        # source with no alt has no name to show.
        inner = _table(_row(_cell("inner")))
        img = Image(src="drive:abc")
        doc = await asyncio.wait_for(
            self._run(Cell(children=[img, Run("A"), img, Run("B"), inner, img])), timeout=5
        )
        assert doc.describe_cell(0, 0, 0) == ["Para:imageAimageB", "Table", "Para:image"]


# ---------------------------------------------------------------------------
# #109 — colspan/rowspan on cells inside a nested table
# ---------------------------------------------------------------------------


class TestNestedTableMerges:
    """A nested table's own cells may have colspan/rowspan > 1 — _fill_table_fully
    must emit mergeTableCells for them, mirroring the outer-table merge phase in
    fill_tables(), instead of silently leaving an unmerged shell (#109)."""

    async def _run(self, outer_cell: Cell) -> tuple[FakeDoc, list[list[dict]]]:
        doc = FakeDoc()
        doc.content = [TableNode(1, 1)]
        ast_table = Table(rows=[Row(cells=[outer_cell])])

        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )

        batches: list[list[dict]] = []

        def do_batch(documentId, body):
            batches.append(body["requests"])
            doc.batch_update(body["requests"])
            m = MagicMock()
            m.execute.return_value = {}
            return m

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        await _fill_nested_cell_content(svc, "doc1", [ast_table], _plain_images(svc))
        return doc, batches

    async def test_colspan_merge_emitted_and_only_anchor_cell_filled(self):
        inner = _table(_row(_cell("Header", colspan=2)))
        doc, batches = await self._run(Cell(children=[inner]))

        merge_reqs = [r for batch in batches for r in batch if "mergeTableCells" in r]
        assert len(merge_reqs) == 1
        tr = merge_reqs[0]["mergeTableCells"]["tableRange"]
        assert tr["rowSpan"] == 1
        assert tr["columnSpan"] == 2

        nested_table = next(
            c for c in doc.content[0].rows[0][0].content if isinstance(c, TableNode)
        )
        assert nested_table.rows[0][0].content[0].text == "Header"
        assert nested_table.rows[0][1].content[0].text == ""  # colspan phantom — untouched

    async def test_rowspan_merge_emitted_and_only_anchor_cell_filled(self):
        inner = _table(_row(_cell("A", rowspan=2), _cell("B")), _row(_cell("C")))
        doc, batches = await self._run(Cell(children=[inner]))

        merge_reqs = [r for batch in batches for r in batch if "mergeTableCells" in r]
        assert len(merge_reqs) == 1
        tr = merge_reqs[0]["mergeTableCells"]["tableRange"]
        assert tr["rowSpan"] == 2
        assert tr["columnSpan"] == 1

        nested_table = next(
            c for c in doc.content[0].rows[0][0].content if isinstance(c, TableNode)
        )
        assert nested_table.rows[0][0].content[0].text == "A"
        assert nested_table.rows[0][1].content[0].text == "B"
        assert nested_table.rows[1][0].content[0].text == ""  # rowspan phantom — untouched
        assert nested_table.rows[1][1].content[0].text == "C"

    async def test_no_merge_call_when_nested_table_has_no_spans(self):
        inner = _table(_row(_cell("A"), _cell("B")))
        _doc, batches = await self._run(Cell(children=[inner]))
        assert not any("mergeTableCells" in r for batch in batches for r in batch)

    async def test_merge_precedes_fill_in_batch_order(self):
        # Pin the documented phase order in _fill_table_fully — merge runs (and
        # is re-fetched) before the bulk text fill, mirroring fill_tables()'s own
        # outer-table phase order. (The batch preceding both is the round
        # algorithm's own insertTable for the nested table's shell.)
        inner = _table(_row(_cell("Header", colspan=2)))
        _doc, batches = await self._run(Cell(children=[inner]))

        merge_idx = next(
            i for i, batch in enumerate(batches) if any("mergeTableCells" in r for r in batch)
        )
        fill_idx = next(
            i for i, batch in enumerate(batches) if any("insertText" in r for r in batch)
        )
        assert merge_idx < fill_idx

    async def test_raises_when_table_vanishes_from_resolve_after_merge(self):
        # mergeTableCells doesn't shift indices or delete content, so a resolve
        # failure right after one is an anomaly, not a normal "not there yet"
        # case — it must surface loudly rather than silently drop the fill and
        # leave the just-merged table empty with no operator-visible signal.
        ast_table = _table(_row(_cell("Header", colspan=2)))
        doc_table = {
            "tableRows": [
                {
                    "tableCells": [
                        {"startIndex": 3, "content": [{"startIndex": 4}]},
                        {"startIndex": 6, "content": [{"startIndex": 7}]},
                    ]
                }
            ]
        }

        svc = MagicMock()
        svc.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        svc.documents.return_value.get.return_value.execute.return_value = {"body": {"content": []}}

        with pytest.raises(RuntimeError, match="vanished"):
            await _apply_merges(svc, "doc1", [doc_table], [ast_table], lambda _live_doc: [])


# ---------------------------------------------------------------------------
# #1053 — column widths on a table after the first must use post-fill indices
# ---------------------------------------------------------------------------


class TestFillTablesColumnWidths:
    """Drive the real fill_tables() against FakeDoc, which rejects a
    tableStartLocation that isn't a table's current start index, and a
    column index past the table's last column."""

    async def _run(self, ast_tables: list[Table]) -> tuple[FakeDoc, list[list[dict]], int]:
        doc = FakeDoc()
        content: list = [Para("")]
        for t in ast_tables:
            content += [TableNode(len(t.rows), len(t.rows[0].cells)), Para("sep")]
        doc.content = content

        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )
        batches: list[list[dict]] = []

        def do_batch(documentId, body):
            batches.append(body["requests"])
            doc.batch_update(body["requests"])
            m = MagicMock()
            m.execute.return_value = {}
            return m

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        await fill_tables(svc, "doc1", ast_tables, _plain_images(svc))
        fetches = svc.documents.return_value.get.return_value.execute.call_count
        return doc, batches, fetches

    async def _baseline_fetches(self) -> int:
        _doc, _batches, fetches = await self._run([_table(_row(_cell("A")), _row(_cell("B")))])
        return fetches

    @staticmethod
    def _width_starts(batches: list[list[dict]]) -> list[int]:
        return [
            r["updateTableColumnProperties"]["tableStartLocation"]["index"]
            for batch in batches
            for r in batch
            if "updateTableColumnProperties" in r
        ]

    async def test_widths_on_second_table_use_post_fill_start(self):
        first = _table(_row(_cell("A")))
        second = _table(_row(_cell("Narrow"), _cell("Wide")))
        second.col_widths = [108.0, 216.0]
        doc, batches, _fetches = await self._run([first, second])

        table_starts = [e["startIndex"] for e in doc.get()["body"]["content"] if "table" in e]
        assert self._width_starts(batches) == [table_starts[1], table_starts[1]]

    async def test_widths_on_every_table_after_text_filled_tables(self):
        tables = [_table(_row(_cell(f"cell {i}"), _cell("x"))) for i in range(3)]
        for t in tables:
            t.col_widths = [72.0, None]
        doc, batches, _fetches = await self._run(tables)

        table_starts = [e["startIndex"] for e in doc.get()["body"]["content"] if "table" in e]
        assert self._width_starts(batches) == table_starts

    async def test_more_col_widths_than_columns_are_skipped(self):
        # <col> x3 over a 2-cell row: a columnIndices entry of 2 is a 400 that
        # clears the doc and keeps the backup.
        table = _table(_row(_cell("a"), _cell("b")))
        table.col_widths = [75.0, 75.0, 75.0]
        _doc, batches, _fetches = await self._run([table])

        indices = [
            r["updateTableColumnProperties"]["columnIndices"]
            for batch in batches
            for r in batch
            if "updateTableColumnProperties" in r
        ]
        assert indices == [[0], [1]]

    async def test_cell_styles_after_widths_share_one_post_fill_fetch(self):
        baseline = await self._baseline_fetches()
        first = _table(_row(_cell("A")))
        second = _table(_row(_cell("B")))
        second.col_widths = [144.0]
        second.rows[0].cells[0].background_color = RGBColor(1.0, 0.0, 0.0)
        # FakeDoc raises on a stale start
        _doc, batches, fetches = await self._run([first, second])

        assert any("updateTableCellStyle" in r for batch in batches for r in batch)
        assert fetches == baseline + 1

    async def test_cell_styles_alone_fetch_after_fill(self):
        baseline = await self._baseline_fetches()
        first = _table(_row(_cell("A")))
        second = _table(_row(_cell("B")))
        second.rows[0].cells[0].background_color = RGBColor(1.0, 0.0, 0.0)
        _doc, batches, fetches = await self._run([first, second])

        assert any("updateTableCellStyle" in r for batch in batches for r in batch)
        assert fetches == baseline + 1

    async def test_no_extra_fetch_without_col_widths(self):
        baseline = await self._baseline_fetches()
        first = _table(_row(_cell("A")))
        second = _table(_row(_cell("B")))
        _doc, batches, fetches = await self._run([first, second])
        assert self._width_starts(batches) == []
        assert fetches == baseline

    async def test_no_extra_fetch_when_every_col_width_is_none(self):
        # <col> with a percentage or no width parses to None
        baseline = await self._baseline_fetches()
        first = _table(_row(_cell("A")))
        second = _table(_row(_cell("B"), _cell("C")))
        second.col_widths = [None, None]
        _doc, batches, fetches = await self._run([first, second])
        assert self._width_starts(batches) == []
        assert fetches == baseline


class TestFillTablesCollapsesTrailingParagraph:
    """#1100: fill_tables' first batch collapses the empty paragraph after a final
    table, alongside the blank paragraph before it."""

    @staticmethod
    def _para(start: int, text: str) -> dict:
        return {
            "startIndex": start,
            "endIndex": start + len(text),
            "paragraph": {"elements": [{"textRun": {"content": text}}]},
        }

    async def _first_batch(self, last_text: str) -> list[dict]:
        # One 1x1 table at 2..8 whose cell paragraph is 4..5.
        table = {
            "startIndex": 2,
            "endIndex": 8,
            "table": {
                "tableRows": [
                    {
                        "startIndex": 3,
                        "tableCells": [
                            {"startIndex": 3, "endIndex": 5, "content": [self._para(4, "\n")]}
                        ],
                    }
                ]
            },
        }
        doc = {"body": {"content": [self._para(1, "\n"), table, self._para(8, last_text)]}}
        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.return_value = doc
        batches: list[list[dict]] = []

        def do_batch(documentId, body):
            batches.append(body["requests"])
            return MagicMock(execute=MagicMock(return_value={}))

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        await fill_tables(svc, "doc1", [_table(_row(_cell("")))], _plain_images(svc))
        return batches[0]

    async def test_trailing_paragraph_collapsed_in_first_batch(self):
        batch = await self._first_batch("\n")
        trailing = [
            r["updateParagraphStyle"]
            for r in batch
            if r.get("updateParagraphStyle", {}).get("range") == {"startIndex": 8, "endIndex": 9}
        ]
        assert trailing == [
            {
                "range": {"startIndex": 8, "endIndex": 9},
                "paragraphStyle": {
                    "spaceAbove": {"magnitude": 0, "unit": "PT"},
                    "spaceBelow": {"magnitude": 0, "unit": "PT"},
                    "lineSpacing": 1,
                },
                "fields": "spaceAbove,spaceBelow,lineSpacing",
            }
        ]
        # The blank paragraph before the table is still collapsed in the same batch.
        assert any(
            r.get("updateTextStyle", {}).get("range") == {"startIndex": 1, "endIndex": 2}
            for r in batch
        )

    async def test_text_after_table_untouched(self):
        batch = await self._first_batch("Done\n")
        assert not any(
            r.get("updateParagraphStyle", {}).get("range", {}).get("startIndex") == 8 for r in batch
        )


# ---------------------------------------------------------------------------
# #277 — a skipped degenerate table must not desync doc_tables/ast_tables
# ---------------------------------------------------------------------------


class TestSkippedTableDoesNotDesyncTablePairing:
    async def test_empty_row_table_excluded_from_ast_to_requests_tables(self):
        # A top-level <table><tr></tr></table> has a row but zero cells, so num_cols == 0
        # and no insertTable request is emitted for it. It must not appear in the returned
        # `tables` list either, or the table after it desyncs from doc_tables in fill_tables().
        empty_table = _table(_row())
        normal_table = _table(_row(_cell("hello")))
        requests, tables = ast_to_requests([empty_table, normal_table])

        table_inserts = [r for r in requests if "insertTable" in r]
        assert len(table_inserts) == 1
        assert tables == [normal_table]

    async def test_fill_requests_land_on_correct_table_after_a_skip(self):
        # Simulates fill_tables(): doc_tables comes from the live doc, which only ever
        # contains tables that actually got an insertTable request — i.e. never the
        # skipped empty-row table. ast_tables must be the same (already-filtered) list
        # returned by ast_to_requests, so the zip() stays 1:1.
        empty_table = _table(_row())
        normal_table = _table(_row(_cell("hello")))
        _, tables = ast_to_requests([empty_table, normal_table])

        doc_table = {
            "tableRows": [{"tableCells": [{"startIndex": 9, "content": [{"startIndex": 10}]}]}]
        }
        fill_requests = _build_fill_requests([doc_table], tables, _plain_images(MagicMock()))

        insert_texts = [r["insertText"] for r in fill_requests if "insertText" in r]
        assert len(insert_texts) == 1
        assert insert_texts[0]["text"] == "hello"
        assert insert_texts[0]["location"]["index"] == 10


# ---------------------------------------------------------------------------
# #1073 — images inside table cells
# ---------------------------------------------------------------------------


class TestCellImageParser:
    async def test_img_in_cell_becomes_image_child(self):
        nodes = html_to_ast(
            '<table><tr><td>Before</td><td><img src="https://a/b.png" width="40"></td>'
            "<td>After</td></tr></table>"
        )
        cells = nodes[0].rows[0].cells
        assert cells[1].children == [Image(src="https://a/b.png", width=30.0)]
        assert _runs_in(cells[0])[0].text == "Before"
        assert _runs_in(cells[2])[0].text == "After"

    async def test_image_keeps_source_order_and_link(self):
        nodes = html_to_ast(
            '<table><tr><td>A <a href="https://x.com"><img src="https://a/b.png"></a> B'
            "</td></tr></table>"
        )
        children = nodes[0].rows[0].cells[0].children
        assert [type(c).__name__ for c in children] == ["Run", "Image", "Run"]
        assert children[1].link_url == "https://x.com"

    async def test_markdown_table_cell_image(self):
        _, tables = _to_doc_requests(
            "| a | b |\n|---|---|\n| Logo | ![cell logo](https://a/b.png) |\n", "markdown"
        )
        assert tables[0].rows[1].cells[1].children == [
            Image(src="https://a/b.png", alt="cell logo")
        ]

    async def test_image_in_nested_table_cell(self):
        nodes = html_to_ast(
            '<table><tr><td>outer<table><tr><td><img src="https://a/b.png"></td></tr></table>'
            "</td></tr></table>"
        )
        inner = _tables_in(nodes[0].rows[0].cells[0])[0]
        assert inner.rows[0].cells[0].children == [Image(src="https://a/b.png")]

    async def test_img_without_src_in_cell_is_dropped(self):
        nodes = html_to_ast("<table><tr><td>x<img></td></tr></table>")
        assert [type(c).__name__ for c in nodes[0].rows[0].cells[0].children] == ["Run"]

    @staticmethod
    def _shape(cell: Cell) -> list:
        return [c.text if isinstance(c, Run) else type(c).__name__ for c in cell.children]

    async def test_indentation_around_a_nested_table_is_dropped(self):
        # PR #1215 QA round 1: TC-DOC102 Case 7's indented fixture gave the cell a
        # Run("\n      ") before the nested table, written as empty paragraphs.
        nodes = html_to_ast(
            "<table><tr><td>\n      <table><tr><td>x</td></tr></table>\n    </td></tr></table>"
        )
        assert self._shape(nodes[0].rows[0].cells[0]) == ["Table"]

    @staticmethod
    def _linked_text(cell: Cell) -> list[tuple[str, str | None]]:
        """A cell's text as (text, link) spans, adjacent same-link runs joined: they
        render alike, and where runs split depends only on where tags flushed."""
        spans: list[tuple[str, str | None]] = []
        for child in cell.children:
            if isinstance(child, Run) and spans and spans[-1][1] == child.link_url:
                spans[-1] = (spans[-1][0] + child.text, child.link_url)
            elif isinstance(child, Run):
                spans.append((child.text, child.link_url))
            else:
                spans.append((type(child).__name__, "-"))  # never joins a run
        return spans

    async def test_line_break_edges_are_trimmed(self):
        # Whitespace holding a line break goes at a segment's edges, mixed text
        # included; the whitespace between two pieces of content parses as before.
        nodes = html_to_ast('<table><tr><td>\n  A\n  <img src="u">\n  <b>B</b>\n</td></tr></table>')
        assert self._linked_text(nodes[0].rows[0].cells[0]) == [
            ("A\n  ", None),
            ("Image", "-"),
            ("\n  B", None),
        ]

    async def test_text_before_a_nested_table_loses_its_indentation_edges(self):
        # PR #1215 QA round 3: a mixed chunk's newline-led edges, next to a nested
        # table, still became empty paragraphs.
        nodes = html_to_ast(
            "<table><tr><td>\n  Intro text\n  <table><tr><td>i</td></tr></table>\n"
            "</td></tr></table>"
        )
        assert self._shape(nodes[0].rows[0].cells[0]) == ["Intro text", "Table"]

    async def test_cell_block_content_and_pre_keep_their_line_breaks(self):
        # PR #1215 QA round 2: collapsing every line break merged these. A <pre>'s
        # whitespace is never trimmed, even at an edge, except the one line break a
        # browser's parser ignores right after its start tag (PR #1799 QA round 1).
        nodes = html_to_ast(
            "<table><tr><td><p>a</p>\n<p>b</p></td><td><pre>x\n  y</pre></td>"
            "<td><a href='http://u'>x\n</a>y</td><td><pre>\n  code\n</pre></td></tr></table>"
        )
        cells = nodes[0].rows[0].cells
        assert self._linked_text(cells[0]) == [("a\nb", None)]
        assert self._linked_text(cells[1]) == [("x\n  y", None)]
        assert self._linked_text(cells[2]) == [("x\n", "http://u"), ("y", None)]
        assert self._linked_text(cells[3]) == [("  code\n", None)]

    async def test_pre_in_a_cell_is_styled_as_code(self):
        # #1417: a <pre> inside a cell kept its line breaks (#1215) but read as
        # plain text — the cell path never gave its runs the body <pre>'s font.
        nodes = html_to_ast("<table><tr><td><pre>x\n  y</pre></td><td>plain</td></tr></table>")
        cells = nodes[0].rows[0].cells
        assert [(r.text, r.font_family) for r in _runs_in(cells[0])] == [("x\n  y", "Courier New")]
        assert [(r.text, r.font_family) for r in _runs_in(cells[1])] == [("plain", None)]

    async def test_pre_style_in_a_cell_ends_at_its_close(self):
        # Text after the </pre> in the same cell stays plain, and a <br> inside
        # the <pre> keeps the "\n" of #1215 with the code font.
        nodes = html_to_ast("<table><tr><td><pre>a<br>b</pre>tail</td></tr></table>")
        assert [(r.text, r.font_family) for r in _runs_in(nodes[0].rows[0].cells[0])] == [
            ("a", "Courier New"),
            ("\nb", "Courier New"),
            ("tail", None),
        ]

    async def test_unclosed_pre_at_the_tables_end_does_not_leak_its_font(self):
        # </table> closes the <pre> still open in the cell through the element
        # stack, so the cell's text is code-styled but nothing after the table
        # stays code-styled.
        nodes = html_to_ast("<table><tr><td><pre>code</table><p>after</p>")
        assert [(r.text, r.font_family) for r in _runs_in(nodes[0].rows[0].cells[0])] == [
            ("code", "Courier New")
        ]
        assert [(r.text, r.font_family) for r in nodes[1].runs] == [("after", None)]

    async def test_held_whitespace_keeps_its_link_and_style(self):
        # PR #1215 QA round 3: released held whitespace had lost the link it was
        # typed in.
        nodes = html_to_ast(
            '<table><tr><td><a href="u"><b>X</b>\n  </a><a href="v">Y</a></td></tr></table>'
        )
        runs = _runs_in(nodes[0].rows[0].cells[0])
        assert [(r.text, r.link_url, r.bold) for r in runs] == [
            ("X", "u", True),
            ("\n  ", "u", None),
            ("Y", "v", None),
        ]

    async def test_held_whitespace_does_not_leak_past_an_unclosed_cell(self):
        # The row never closes, so the table has no rows and emits no node.
        nodes = html_to_ast("<table><tr><td>a\n</table><p>x<b>y</b></p>")
        assert [r.text for r in nodes[-1].runs] == ["x", "y"]

    async def test_br_and_plain_spaces_in_a_cell_are_kept(self):
        nodes = html_to_ast(
            "<table><tr><td>a<br>b</td><td>Some label <table><tr><td>i</td></tr></table>"
            "</td></tr></table>"
        )
        cells = nodes[0].rows[0].cells
        assert "".join(r.text for r in _runs_in(cells[0])) == "a\vb"
        assert self._shape(cells[1]) == ["Some label ", "Table"]


class _ImageFetchError(Exception):
    """Stands in for the Docs API's 400 naming requests[index].insertInlineImage."""

    def __init__(self, index: int):
        super().__init__(f"requests[{index}].insertInlineImage")
        self.index = index


class TestCellImageFill:
    """Drive fill_tables against FakeDoc, which shows an inserted image as IMG. Each
    batch's first insertInlineImage whose uri is in `bad` fails it, as the live API
    names only one failing image per error."""

    async def _run(
        self,
        ast_tables: list[Table],
        uris: dict[int, str],
        bad: frozenset[str] = frozenset(),
        doc: FakeDoc | None = None,
    ) -> tuple[FakeDoc, list[list[dict]], CellImages, list[Image]]:
        if doc is None:
            doc = FakeDoc()
            content: list = [Para("")]
            for t in ast_tables:
                content += [TableNode(len(t.rows), len(t.rows[0].cells)), Para("")]
            doc.content = content

        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )

        def do_batch(documentId, body):
            doc.batch_update(body["requests"])
            m = MagicMock()
            m.execute.return_value = {}
            return m

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        batches: list[list[dict]] = []
        dropped: list[Image] = []

        async def run_batch(requests: list[dict]) -> None:
            batches.append(list(requests))
            for i, r in enumerate(requests):
                if r.get("insertInlineImage", {}).get("uri") in bad:
                    raise _ImageFetchError(i)
            doc.batch_update(requests)

        images = CellImages(
            uris,
            run_batch,
            lambda e: e.index if isinstance(e, _ImageFetchError) else None,
            lambda image, _e: dropped.append(image),
        )
        await asyncio.wait_for(fill_tables(svc, "doc1", ast_tables, images), timeout=5)
        return doc, batches, images, dropped

    @staticmethod
    def _cell_texts(doc: FakeDoc, table_index: int, row: int, col: int) -> list[str]:
        cell = doc.content[table_index].rows[row][col]
        return [c.text if isinstance(c, Para) else "Table" for c in cell.content]

    async def test_image_only_cell_is_filled(self):
        img = Image(src="https://a/b.png")
        table = _table(_row(_cell("Before"), Cell(children=[img]), _cell("After")))
        doc, _batches, images, _ = await self._run([table], {id(img): "https://a/b.png"})
        assert self._cell_texts(doc, 1, 0, 0) == ["Before"]
        assert self._cell_texts(doc, 1, 0, 1) == [IMG]
        assert self._cell_texts(doc, 1, 0, 2) == ["After"]
        assert images.embedded == {id(img)}

    async def test_image_between_text_and_adjacent_images_keep_order(self):
        a, b, c = Image(src="a"), Image(src="b"), Image(src="c")
        cell = Cell(children=[Run("x"), a, Run("yy"), b, c, Run("z")])
        doc, batches, images, _ = await self._run(
            [_table(_row(cell))], {id(a): "uri-a", id(b): "uri-b", id(c): "uri-c"}
        )
        assert self._cell_texts(doc, 1, 0, 0) == [f"x{IMG}yy{IMG}{IMG}z"]
        inserts = [r for batch in batches for r in batch if "insertInlineImage" in r]
        # Latest first: c and b share an offset, so c goes in before b.
        assert [r["insertInlineImage"]["uri"] for r in inserts] == ["uri-c", "uri-b", "uri-a"]
        assert images.embedded == {id(a), id(b), id(c)}

    async def test_unresolved_image_written_as_fallback_text(self):
        # #1099: an image that never resolved shows its alt text (here, with no alt,
        # its source's name) instead of leaving no trace.
        img = Image(src="a")
        doc, batches, images, _ = await self._run(
            [_table(_row(Cell(children=[Run("t"), img])))], {}
        )
        assert self._cell_texts(doc, 1, 0, 0) == ["ta"]
        assert not any("insertInlineImage" in r for batch in batches for r in batch)
        assert images.embedded == set()
        assert images.fallbacks.shown == {id(img)}

    async def test_linked_image_link_follows_its_insert(self):
        img = Image(src="a", link_url="https://x.com")
        _doc, batches, _, _ = await self._run(
            [_table(_row(Cell(children=[img])))], {id(img): "uri-a"}
        )
        [batch] = batches
        i = next(i for i, r in enumerate(batch) if "insertInlineImage" in r)
        position = batch[i]["insertInlineImage"]["location"]["index"]
        assert batch[i + 1]["updateTextStyle"] == {
            "range": {"startIndex": position, "endIndex": position + 1},
            "textStyle": {"link": {"url": "https://x.com"}},
            "fields": _LINKED_IMAGE_TEXT_STYLE_FIELDS,
        }

    async def test_unfetchable_linked_image_replaced_by_linked_fallback_text(self):
        # #1099: the image's insert and its one-character link go; its fallback text
        # takes its place, linked over the text's whole range.
        good, bad = Image(src="g"), Image(src="b", link_url="https://x.com")
        cell = Cell(children=[Run("t"), bad, good])
        doc, batches, images, dropped = await self._run(
            [_table(_row(cell))],
            {id(good): "uri-g", id(bad): "uri-bad"},
            bad=frozenset({"uri-bad"}),
        )
        assert self._cell_texts(doc, 1, 0, 0) == [f"tb{IMG}"]
        assert dropped == [bad]
        assert images.embedded == {id(good)}
        assert images.fallbacks.shown == {id(bad)}
        assert id(bad) not in images.uris
        retry = batches[-1]
        i = next(i for i, r in enumerate(retry) if r.get("insertText", {}).get("text") == "b")
        position = retry[i]["insertText"]["location"]["index"]
        assert retry[i + 1]["updateTextStyle"] == {
            "range": {"startIndex": position, "endIndex": position + 1},
            "textStyle": {"link": {"url": "https://x.com"}},
            "fields": _LINKED_IMAGE_TEXT_STYLE_FIELDS,
        }
        assert not any("insertInlineImage" in r and "uri-bad" in str(r) for r in retry)
        links = [r for r in retry if "link" in r.get("updateTextStyle", {}).get("textStyle", {})]
        assert links == [retry[i + 1]]

    async def test_second_bad_image_splits_the_batch_at_that_image(self):
        # #510's split, for the cell batch: from the second failure on, the requests
        # ahead of the failed image go on their own and only the rest is retried. The
        # batch runs latest cell first, so the split keeps each cell's text ahead of
        # every earlier cell's.
        a, b, c = Image(src="a"), Image(src="b"), Image(src="c")
        table = _table(
            _row(Cell(children=[Run("one"), a]), Cell(children=[Run("two"), b])),
            _row(Cell(children=[Run("three"), c]), _cell("four")),
        )
        doc, batches, images, dropped = await self._run(
            [table],
            {id(a): "uri-a", id(b): "uri-b", id(c): "uri-c"},
            bad=frozenset({"uri-b", "uri-c"}),
        )
        full, retry, head, tail = batches

        def fallback_at(batch: list[dict], text: str) -> int:
            return next(
                i for i, r in enumerate(batch) if r.get("insertText", {}).get("text") == text
            )

        # Each failed image's insert is replaced in place by its fallback text and
        # that text's style request; the image's own style request (#1334) goes
        # with its insert (#1099).
        c_index = next(
            i for i, r in enumerate(full) if r.get("insertInlineImage", {}).get("uri") == "uri-c"
        )
        assert fallback_at(retry, "c") == c_index
        assert retry[:c_index] + retry[c_index + 2 :] == full[:c_index] + full[c_index + 2 :]
        b_index = next(
            i for i, r in enumerate(retry) if r.get("insertInlineImage", {}).get("uri") == "uri-b"
        )
        # The split is at b, the second failure: its fallback text heads the tail.
        assert head == retry[:b_index]
        assert tail[0] == {
            "insertText": {"location": retry[b_index]["insertInlineImage"]["location"], "text": "b"}
        }
        assert tail[2:] == retry[b_index + 2 :]
        assert not any("insertInlineImage" in r for r in head)
        assert dropped == [c, b]
        assert images.embedded == {id(a)}
        assert images.fallbacks.shown == {id(b), id(c)}
        assert self._cell_texts(doc, 1, 0, 0) == [f"one{IMG}"]
        assert self._cell_texts(doc, 1, 0, 1) == ["twob"]
        assert self._cell_texts(doc, 1, 1, 0) == ["threec"]
        assert self._cell_texts(doc, 1, 1, 1) == ["four"]

    async def test_error_naming_a_non_image_request_raises(self):
        img = Image(src="a")
        table = _table(_row(Cell(children=[Run("t"), img])))
        doc = FakeDoc()
        doc.content = [Para(""), TableNode(1, 1), Para("")]

        async def run_batch(requests: list[dict]) -> None:
            raise _ImageFetchError(0)  # requests[0] is the insertText

        images = CellImages({id(img): "uri-a"}, run_batch, lambda e: e.index, lambda *_: None)
        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )
        with pytest.raises(_ImageFetchError):
            await fill_tables(svc, "doc1", [table], images)

    async def test_retry_bookkeeping_is_per_batch(self):
        # PR #1215 QA round 1: an insert dict freed after its batch could have its id()
        # reused by a later batch's insert, so a stale map entry (a link from the
        # earlier batch) was found for it. The maps now hold their requests and are
        # cleared once each batch settles.
        linked, later = Image(src="l", link_url="https://x.com"), Image(src="u")
        inner = _table(_row(Cell(children=[later])))
        cell = Cell(children=[linked, inner])
        _doc, _batches, images, dropped = await self._run(
            [_table(_row(cell))],
            {id(linked): "uri-l", id(later): "uri-bad"},
            bad=frozenset({"uri-bad"}),
        )
        assert images._pending == {}
        assert dropped == [later]
        assert images.embedded == {id(linked)}

    async def test_image_before_nested_table_shifts_the_table(self):
        # The nested table lands after the text *and* the image in its paragraph.
        img = Image(src="a")
        img2 = Image(src="a")
        inner = _table(_row(_cell("inner")))
        cell = Cell(children=[Run("Lead "), img, inner, Run("tail"), img2])
        doc, _batches, _, _ = await self._run(
            [_table(_row(cell))], {id(img): "uri-a", id(img2): "uri-a"}
        )
        assert self._cell_texts(doc, 1, 0, 0) == [f"Lead {IMG}", "Table", f"tail{IMG}"]

    async def test_dropped_image_counted_as_its_fallback_text_before_nested_table(self):
        # A dropped image isn't in the doc, but its fallback text is (#1099), so the
        # nested table after it lands past that text, not one index past "Lead".
        img = Image(src="a", alt="alt text")
        inner = _table(_row(_cell("inner")))
        cell = Cell(children=[Run("Lead"), img, inner])
        doc, _batches, _images, dropped = await self._run(
            [_table(_row(cell))], {id(img): "uri-bad"}, bad=frozenset({"uri-bad"})
        )
        assert dropped == [img]
        assert self._cell_texts(doc, 1, 0, 0) == ["Leadalt text", "Table", ""]
        nested = doc.content[1].rows[0][0].content[1]
        assert nested.rows[0][0].content[0].text == "inner"

    async def test_image_in_nested_table_cell(self):
        img = Image(src="a")
        inner = _table(_row(Cell(children=[img, Run(" logo")])))
        doc, _batches, images, _ = await self._run(
            [_table(_row(Cell(children=[inner])))], {id(img): "uri-a"}
        )
        outer_cell = doc.content[1].rows[0][0]
        nested = next(c for c in outer_cell.content if isinstance(c, TableNode))
        assert nested.rows[0][0].content[0].text == f"{IMG} logo"
        assert images.embedded == {id(img)}

    async def test_image_in_a_cell_the_fill_skips_is_not_embedded(self):
        # A cell missing from the live doc gets no insert; the caller reports it.
        img = Image(src="a")
        table = _table(_row(Cell(children=[img])))
        doc = FakeDoc()
        doc.content = [Para(""), TableNode(1, 1), Para("")]
        doc.content[1].rows[0][0].content = []
        _doc, batches, images, _ = await self._run([table], {id(img): "uri-a"}, doc=doc)
        assert batches == []
        assert images.embedded == set()


# ---------------------------------------------------------------------------
# #1095 — horizontal cell alignment (GFM :--/:-:/--: columns)
# ---------------------------------------------------------------------------


def _alignments(table: Table) -> list[list[str | None]]:
    return [[cell.alignment for cell in row.cells] for row in table.rows]


class TestCellAlignmentParser:
    def _only_table(self, html: str) -> Table:
        tables = [n for n in html_to_ast(html) if isinstance(n, Table)]
        assert len(tables) == 1
        return tables[0]

    def test_gfm_delimiter_row_sets_each_column(self):
        md = "| a | b | c | d |\n|:--|:-:|--:|---|\n| 1 | 2 | 3 | 4 |\n"
        table = self._only_table(_md_to_html(md))
        expected = ["START", "CENTER", "END", None]
        assert _alignments(table) == [expected, expected]

    def test_style_text_align_values(self):
        table = self._only_table(
            "<table><tr>"
            '<td style="text-align: left">a</td>'
            '<td style="color: red; TEXT-ALIGN : Center !important">b</td>'
            '<td style="text-align:right;">c</td>'
            '<td style="text-align:justify">d</td>'
            '<td style="text-align:start">e</td>'
            '<td style="text-align:end">f</td>'
            "</tr></table>"
        )
        assert _alignments(table) == [["START", "CENTER", "END", "JUSTIFIED", "START", "END"]]

    def test_align_attribute_and_css_precedence(self):
        table = self._only_table(
            "<table><tr>"
            '<th align="right">a</th>'
            '<td align="center" style="text-align:left">b</td>'
            '<td style="text-align:left; text-align:right">c</td>'
            "</tr></table>"
        )
        assert _alignments(table) == [["END", "START", "END"]]

    def test_unrecognized_or_absent_value_sets_nothing(self):
        table = self._only_table(
            "<table><tr>"
            "<td>a</td>"
            '<td style="text-align: inherit">b</td>'
            '<td align="middle">c</td>'
            '<td style="text-align:">d</td>'
            "</tr></table>"
        )
        assert _alignments(table) == [[None, None, None, None]]

    def test_nested_table_cells_keep_their_own_alignment(self):
        table = self._only_table(
            '<table><tr><td style="text-align:right">outer'
            '<table><tr><td style="text-align:center">inner</td><td>plain</td></tr></table>'
            "</td></tr></table>"
        )
        outer = table.rows[0].cells[0]
        assert outer.alignment == "END"
        assert _alignments(_tables_in(outer)[0]) == [["CENTER", None]]


class TestCellAlignmentFill:
    """fill_tables against FakeDoc, which applies each updateParagraphStyle's alignment
    to every paragraph its range touches and rejects a range taking in a whole table."""

    async def _run(
        self, ast_tables: list[Table], cols: list[int] | None = None
    ) -> tuple[FakeDoc, list[list[dict]], int]:
        doc = FakeDoc()
        content: list = [Para("")]
        for i, t in enumerate(ast_tables):
            ncols = cols[i] if cols else max(sum(c.colspan for c in r.cells) for r in t.rows)
            content += [TableNode(len(t.rows), ncols), Para("sep")]
        doc.content = content

        svc = MagicMock()
        svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: (
            doc.get()
        )
        batches: list[list[dict]] = []

        def do_batch(documentId, body):
            batches.append(body["requests"])
            doc.batch_update(body["requests"])
            m = MagicMock()
            m.execute.return_value = {}
            return m

        svc.documents.return_value.batchUpdate.side_effect = do_batch
        await fill_tables(svc, "doc1", ast_tables, _plain_images(svc))
        fetches = svc.documents.return_value.get.return_value.execute.call_count
        return doc, batches, fetches

    @staticmethod
    def _aligned(cell: Cell, alignment: str | None) -> Cell:
        cell.alignment = alignment
        return cell

    @staticmethod
    def _grid(doc: FakeDoc, table_index: int) -> list[list[list[str | None]]]:
        return [
            [[p.alignment for p in cell.content if isinstance(p, Para)] for cell in row]
            for row in doc.content[table_index].rows
        ]

    async def test_every_row_of_each_column_gets_its_alignment(self):
        a = self._aligned
        table = _table(
            _row(a(_cell("L"), "START"), a(_cell("C"), "CENTER"), a(_cell("R"), "END")),
            _row(a(_cell("1"), "START"), a(_cell("2"), "CENTER"), a(_cell("3"), "END")),
        )
        doc, _batches, _fetches = await self._run([table])
        assert self._grid(doc, 1) == [
            [["START"], ["CENTER"], ["END"]],
            [["START"], ["CENTER"], ["END"]],
        ]
        assert doc.content[1].rows[1][2].content[0].text == "3"

    async def test_empty_cell_is_aligned_and_unaligned_cell_untouched(self):
        table = _table(
            _row(self._aligned(Cell(children=[]), "END"), _cell("plain")),
        )
        doc, _batches, _fetches = await self._run([table])
        assert self._grid(doc, 1) == [[["END"], [None]]]

    async def test_second_table_uses_post_fill_indices(self):
        # Filling the first table shifts the second; a stale index would align the
        # wrong paragraphs.
        first = _table(_row(_cell("a much longer first-table cell text")))
        second = _table(_row(_cell("x"), self._aligned(_cell("y"), "CENTER")))
        doc, _batches, _fetches = await self._run([first, second])
        assert self._grid(doc, 1) == [[[None]]]
        assert self._grid(doc, 3) == [[[None], ["CENTER"]]]

    async def test_merged_cell_aligns_its_head_cell_only(self):
        a = self._aligned
        table = _table(
            _row(a(_cell("wide", colspan=2), "CENTER"), a(_cell("r"), "END")),
            _row(_cell("1"), _cell("2"), a(_cell("3"), "END")),
        )
        doc, _batches, _fetches = await self._run([table])
        # FakeDoc leaves the covered cell physical, as the real API does.
        assert self._grid(doc, 1) == [
            [["CENTER"], [None], ["END"]],
            [[None], [None], ["END"]],
        ]

    async def test_nested_tables_aligned_by_their_own_cells(self):
        inner = _table(_row(self._aligned(_cell("in"), "CENTER"), _cell("plain")))
        outer_cell = self._aligned(Cell(children=[Run("Before"), inner, Run("After")]), "END")
        doc, _batches, _fetches = await self._run([_table(_row(outer_cell))])

        outer = doc.content[1].rows[0][0]
        assert [p.alignment for p in outer.content if isinstance(p, Para)] == ["END", "END"]
        nested = next(c for c in outer.content if isinstance(c, TableNode))
        assert [[p.alignment for p in c.content] for c in nested.rows[0]] == [
            ["CENTER"],
            [None],
        ]

    async def test_only_nested_cell_aligned(self):
        inner = _table(_row(self._aligned(_cell("in"), "END")))
        doc, _batches, _fetches = await self._run([_table(_row(Cell(children=[inner])))])
        outer = doc.content[1].rows[0][0]
        assert [p.alignment for p in outer.content if isinstance(p, Para)] == [None, None]
        nested = next(c for c in outer.content if isinstance(c, TableNode))
        assert nested.rows[0][0].content[0].alignment == "END"

    async def test_no_alignment_sends_no_request_and_no_extra_fetch(self, monkeypatch):
        # Baseline: the same unaligned input with the step forced on, so an always-true
        # gate (an extra fetch on every write) fails this test.
        monkeypatch.setattr(emitter_module, "_has_cell_alignment", lambda _tables: True)
        _doc, _batches, forced = await self._run([_table(_row(_cell("A")))])
        monkeypatch.undo()

        _doc, batches, fetches = await self._run([_table(_row(_cell("A")))])
        assert fetches == forced - 1
        assert not any("updateParagraphStyle" in r for b in batches for r in b)

    def test_gate_ignores_a_degenerate_nested_table(self):
        # A nested table spanning no columns (a hand-built colspan=0 cell; the parser
        # clamps to 1) is never inserted, so its alignment can't be applied and mustn't
        # cost a fetch.
        degenerate = _table(_row(self._aligned(Cell(children=[Run("in")], colspan=0), "END")))
        aligned = _table(_row(self._aligned(_cell("in"), "END")))
        assert not _has_cell_alignment([_table(_row(Cell(children=[Run("A"), degenerate])))])
        assert _has_cell_alignment([_table(_row(Cell(children=[Run("A"), aligned])))])

    async def test_alignment_adds_one_fetch_shared_with_widths_and_styles(self):
        _doc, _batches, baseline = await self._run([_table(_row(_cell("A")))])

        aligned = _table(_row(self._aligned(_cell("A"), "CENTER")))
        _doc, _batches, fetches = await self._run([aligned])
        assert fetches == baseline + 1

        everything = _table(_row(self._aligned(_cell("A"), "CENTER")))
        everything.col_widths = [72.0]
        everything.rows[0].cells[0].background_color = RGBColor(1.0, 0.0, 0.0)
        _doc, _batches, fetches = await self._run([everything])
        assert fetches == baseline + 1

    async def test_alignment_rides_in_the_cell_style_batch(self):
        cell = self._aligned(_cell("A"), "CENTER")
        cell.background_color = RGBColor(1.0, 0.0, 0.0)
        doc, batches, _fetches = await self._run([_table(_row(cell))])
        [batch] = [b for b in batches if any("updateParagraphStyle" in r for r in b)]
        assert any("updateTableCellStyle" in r for r in batch)
        assert self._grid(doc, 1) == [[["CENTER"]]]

    async def test_alignment_alone_adds_one_batch(self):
        _doc, base_batches, _ = await self._run([_table(_row(_cell("A")))])
        _doc, batches, _ = await self._run([_table(_row(self._aligned(_cell("A"), "END")))])
        assert len(batches) == len(base_batches) + 1

    async def test_markdown_end_to_end(self):
        md = "| Item | Est. (€) |\n|------|---------:|\n| Hotel | 540 |\n"
        tables = [n for n in html_to_ast(_md_to_html(md)) if isinstance(n, Table)]
        doc, _batches, _fetches = await self._run(tables)
        assert self._grid(doc, 1) == [[[None], ["END"]], [[None], ["END"]]]


class TestCellAlignmentNestedMismatch:
    def test_a_skipped_nested_table_is_left_unaligned_not_raised(self):
        # The fill can skip a nested table it can't place, leaving the live cell with
        # no table for an insertable AST one (PR #1336 QA round 1).
        inner = _table(_row(_cell("in")))
        inner.rows[0].cells[0].alignment = "CENTER"
        outer = Cell(children=[Run("A"), inner], alignment="END")
        doc_table = {
            "tableRows": [
                {"tableCells": [{"startIndex": 4, "content": [_para_elem(5, 7)]}]},
            ]
        }
        requests = _build_cell_alignment_requests([doc_table], [_table(_row(outer))])
        assert requests == [
            {
                "updateParagraphStyle": {
                    "range": {"startIndex": 5, "endIndex": 7},
                    "paragraphStyle": {"alignment": "END"},
                    "fields": "alignment",
                }
            }
        ]


class TestCellAlignmentParserRound2:
    """PR #1336 QA round 1: invalid declarations, vendor values, and inheritance."""

    def _only_table(self, html: str) -> Table:
        tables = [n for n in html_to_ast(html) if isinstance(n, Table)]
        assert len(tables) == 1
        return tables[0]

    def test_invalid_last_declaration_falls_back(self):
        table = self._only_table(
            "<table><tr>"
            '<td style="text-align:right; text-align:bogus">a</td>'
            '<td align="center" style="text-align:-webkit-match-parent">b</td>'
            '<td style="text-align:">c</td>'
            "</tr></table>"
        )
        assert _alignments(table) == [["END", "CENTER", None]]

    def test_vendor_values_and_spaced_important(self):
        table = self._only_table(
            "<table><tr>"
            '<td style="text-align:-webkit-center">a</td>'
            '<td style="text-align: -webkit-right">b</td>'
            '<td style="text-align:-moz-left">c</td>'
            '<td style="text-align: center ! important">d</td>'
            '<td style="text-align: right !IMPORTANT">e</td>'
            "</tr></table>"
        )
        assert _alignments(table) == [["CENTER", "END", "START", "CENTER", "END"]]

    def test_row_alignment_is_inherited_and_cell_wins(self):
        table = self._only_table(
            '<table><tr align="right"><td>a</td><td align="center">b</td></tr>'
            '<tr style="text-align:center"><td>c</td><td style="text-align:left">d</td></tr>'
            "<tr><td>e</td><td>f</td></tr></table>"
        )
        assert _alignments(table) == [["END", "CENTER"], ["CENTER", "START"], [None, None]]

    def test_section_and_table_alignment_are_inherited_nearest_first(self):
        table = self._only_table(
            '<table style="text-align:right">'
            '<thead align="center"><tr><th>h</th><th align="left">h2</th></tr></thead>'
            "<tbody><tr><td>a</td><td>b</td></tr>"
            '<tr align="center"><td>c</td><td>d</td></tr></tbody>'
            "</table>"
        )
        assert _alignments(table) == [
            ["CENTER", "START"],
            ["END", "END"],
            ["CENTER", "CENTER"],
        ]

    def test_section_alignment_ends_with_its_section(self):
        table = self._only_table(
            '<table><thead style="text-align:center"><tr><th>h</th></tr></thead>'
            "<tbody><tr><td>a</td></tr></tbody></table>"
        )
        assert _alignments(table) == [["CENTER"], [None]]

    def test_table_align_attribute_positions_the_table_not_its_text(self):
        table = self._only_table('<table align="center"><tr><td>a</td></tr></table>')
        assert _alignments(table) == [[None]]

    def test_nested_table_does_not_inherit_its_outer_row(self):
        table = self._only_table(
            '<table><tr align="right"><td>outer<table><tr><td>inner</td></tr></table>'
            "</td></tr></table>"
        )
        outer = table.rows[0].cells[0]
        assert outer.alignment == "END"
        assert _alignments(_tables_in(outer)[0]) == [[None]]

    def test_section_tags_still_parse_as_before(self):
        plain = self._only_table("<table><tr><td>a</td></tr></table>")
        wrapped = self._only_table(
            '<table><tbody align="center"><tr><td>a</td></tr></tbody></table>'
        )
        assert wrapped.rows[0].cells[0].children == plain.rows[0].cells[0].children


# ---------------------------------------------------------------------------
# Malformed spans and short rows through the fill (#1858)
# ---------------------------------------------------------------------------


def _fake_doc_service(doc: FakeDoc) -> tuple[MagicMock, list[list[dict]]]:
    svc = MagicMock()
    svc.documents.return_value.get.return_value.execute.side_effect = lambda **_kwargs: doc.get()
    batches: list[list[dict]] = []

    def do_batch(documentId, body):
        batches.append(body["requests"])
        doc.batch_update(body["requests"])
        m = MagicMock()
        m.execute.return_value = {}
        return m

    svc.documents.return_value.batchUpdate.side_effect = do_batch
    return svc, batches


def _cell_texts(node: TableNode) -> list[list[str]]:
    return [
        ["".join(c.text for c in cell.content if isinstance(c, Para)) for cell in row]
        for row in node.rows
    ]


class TestMalformedSpansFill:
    """A table parsed from HTML, then filled against FakeDoc at the size the emitter's
    insertTable gives it: every cell's text lands, and every merge stays inside the
    table and off the other merges (#1858)."""

    @staticmethod
    def _only_table(html: str) -> Table:
        tables = [n for n in html_to_ast(html) if isinstance(n, Table)]
        assert len(tables) == 1
        return tables[0]

    async def _fill(self, html: str) -> tuple[list[list[str]], list[dict]]:
        table = self._only_table(html)
        ncols = max(sum(c.colspan for c in r.cells) for r in table.rows)
        doc = FakeDoc()
        doc.content = [Para(""), TableNode(len(table.rows), ncols), Para("sep")]
        svc, batches = _fake_doc_service(doc)
        await fill_tables(svc, "doc1", [table], _plain_images(svc))
        merges = [
            req["mergeTableCells"]["tableRange"]
            for batch in batches
            for req in batch
            if "mergeTableCells" in req
        ]
        return _cell_texts(doc.content[1]), merges

    @staticmethod
    def _merge(row: int, col: int, rows: int, cols: int) -> dict:
        return {
            "tableCellLocation": {
                "tableStartLocation": {"index": 1},
                "rowIndex": row,
                "columnIndex": col,
            },
            "rowSpan": rows,
            "columnSpan": cols,
        }

    @pytest.mark.parametrize(
        "html",
        [
            # The issue's own: a row with fewer cells than the table has columns.
            "<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>",
            # rowspan="0" and an unparseable colspan both read as 1 (#1853), leaving
            # the row short.
            '<table><tr><td rowspan="0">a</td><td>b</td></tr><tr><td>c</td></tr></table>',
            '<table><tr><td>a</td><td>b</td></tr><tr><td colspan="x">c</td></tr></table>',
        ],
    )
    async def test_short_row_is_padded(self, html):
        texts, merges = await self._fill(html)
        assert texts == [["a", "b"], ["c", ""]]
        assert merges == []

    async def test_rowspan_stops_at_the_last_row(self):
        texts, merges = await self._fill(
            '<table><tr><td rowspan="1000">a</td><td>b</td></tr><tr><td>c</td></tr></table>'
        )
        assert texts == [["a", "b"], ["", "c"]]
        assert merges == [self._merge(0, 0, 2, 1)]

    async def test_row_a_rowspan_widens_keeps_its_last_cell(self):
        # Row 1 starts after row 0's rowspan, so it reaches a third column; the
        # table's width used to come from row 0 alone, and "d" was never written.
        texts, merges = await self._fill(
            '<table><tr><td rowspan="2">a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>'
        )
        assert texts == [["a", "b", ""], ["", "c", "d"]]
        assert merges == [self._merge(0, 0, 2, 1)]

    async def test_colspan_stops_at_a_rowspan_it_would_overlap(self):
        # A browser overlaps the two cells; Docs can't merge across another merge.
        texts, merges = await self._fill(
            '<table><tr><td>a</td><td rowspan="2">b</td></tr>'
            '<tr><td colspan="2">c</td></tr></table>'
        )
        assert texts == [["a", "b"], ["c", ""]]
        assert merges == [self._merge(0, 1, 2, 1)]

    async def test_short_row_in_a_nested_table(self):
        table = self._only_table(
            "<table><tr><td>x<table><tr><td>a</td><td>b</td></tr>"
            "<tr><td>c</td></tr></table></td></tr></table>"
        )
        doc = FakeDoc()
        doc.content = [Para(""), TableNode(1, 1), Para("sep")]
        svc, _batches = _fake_doc_service(doc)
        await fill_tables(svc, "doc1", [table], _plain_images(svc))
        nested = [c for c in doc.content[1].rows[0][0].content if isinstance(c, TableNode)]
        assert len(nested) == 1
        assert _cell_texts(nested[0]) == [["a", "b"], ["c", ""]]

    async def test_each_table_grid_is_built_once_per_fill(self, monkeypatch):
        # The grid used to be rebuilt by every step and every cell lookup, at the cost
        # of the whole table each time (#1858).
        table = self._only_table(
            '<table><tr><td rowspan="2">a<table><tr><td>n</td></tr></table></td>'
            "<td>b<table><tr><td>m</td></tr></table></td></tr>"
            '<tr><td style="background-color:#ff0000">c</td></tr></table>'
        )
        built: list[int] = []
        real = emitter_module._compute_phantom_set

        def counting(ast_table):
            built.append(id(ast_table))
            return real(ast_table)

        monkeypatch.setattr(emitter_module, "_compute_phantom_set", counting)
        doc = FakeDoc()
        doc.content = [Para(""), TableNode(2, 2), Para("sep")]
        svc, _batches = _fake_doc_service(doc)
        await fill_tables(svc, "doc1", [table], _plain_images(svc))
        # The outer table and its two nested ones, once each.
        assert len(built) == 3
        assert len(set(built)) == 3
        assert _cell_texts(doc.content[1])[1] == ["", "c"]


class TestGridRows:
    """html_parser._grid_rows: the parser's table placed on a grid (#1858)."""

    def test_a_well_formed_table_keeps_its_rows(self):
        rows = [_row(_cell("a", rowspan=2), _cell("b")), _row(_cell("c"))]
        out = _grid_rows(rows)
        assert out[0] is rows[0]
        assert out[1] is rows[1]

    def test_padding_cells_are_plain_and_empty(self):
        rows = [_row(_cell("a"), _cell("b"), _cell("c")), _row(_cell("d"))]
        out = _grid_rows(rows)
        assert out[0] is rows[0]
        assert out[1].cells[0] is rows[1].cells[0]
        assert out[1].cells[1:] == [Cell(children=[]), Cell(children=[])]
        assert rows[1].cells == [rows[1].cells[0]]  # the builder's own row is left as it was

    def test_padding_fills_the_gap_before_a_rowspan(self):
        # Row 1's free slot sits between its own cell and the rowspan from above.
        rows = [_row(_cell("a"), _cell("b"), _cell("c", rowspan=2)), _row(_cell("d"))]
        out = _grid_rows(rows)
        assert [c.children for c in out[1].cells] == [[Run(text="d")], []]

    def test_grid_over_the_limit_is_refused(self):
        rows = [_row(_cell("a", colspan=1000))] + [_row(_cell("b")) for _ in range(50)]
        with pytest.raises(TableTooLargeError, match="51 rows by 1000 columns"):
            _grid_rows(rows)

    def test_grid_at_the_limit_is_kept(self):
        rows = [_row(_cell("a", colspan=1000))] + [_row(_cell("b")) for _ in range(49)]
        out = _grid_rows(rows)
        assert all(sum(c.colspan for c in row.cells) == 1000 for row in out)

    def test_spans_are_refused_before_the_grid_is_built(self):
        # The issue's shape: 51 KB of rowspan="1000" cells used to build a 2M-entry
        # phantom set. Clipped to the table's 100 rows, it's still past the limit,
        # and is refused while placing the first row.
        rows = [_row(*[_cell("x", rowspan=1000) for _ in range(20)]) for _ in range(100)]
        with pytest.raises(TableTooLargeError):
            _grid_rows(rows)


class TestDocumentGridLimit:
    """The grid limit counts every table in one conversion together, nested ones
    included (#1858, PR #1876 QA round 1)."""

    _DOC_MESSAGE = "are over the limit of 50,000 cells for one document together"

    @staticmethod
    def _table(rows: int, cols: int) -> str:
        # One wide cell per row: the slots of a rows x cols grid, cheaply.
        row = f'<tr><td colspan="{cols}">x</td></tr>'
        return "<table>" + row * rows + "</table>"

    def test_tables_under_the_limit_together_are_kept(self):
        nodes = html_to_ast(self._table(10, 1000) * 5)  # 50,000 slots together
        assert sum(isinstance(n, Table) for n in nodes) == 5

    def test_tables_over_the_limit_together_are_refused(self):
        with pytest.raises(TableTooLargeError, match=self._DOC_MESSAGE):
            html_to_ast(self._table(10, 1000) * 5 + self._table(1, 1))

    def test_nested_tables_count_toward_the_limit(self):
        nested = self._table(10, 1000)
        outer = "<table><tr>" + f"<td>{nested}</td>" * 5 + "</tr></table>"
        # Five nested 10,000-slot tables, then the outer one's 5 slots.
        with pytest.raises(TableTooLargeError, match=self._DOC_MESSAGE):
            html_to_ast(outer)

    def test_qa_round_1_document_is_refused(self):
        # Sky's measured case: 50 tables of 48,951 slots each, 47 KB of HTML,
        # took 4.2 s to parse and 10.5 s to map on the first round's head.
        table = (
            '<table><tr><td colspan="998" rowspan="49">a</td><td>b</td></tr>'
            + "<tr><td>c</td></tr>" * 48
            + "</table>"
        )
        with pytest.raises(TableTooLargeError, match=self._DOC_MESSAGE):
            html_to_ast(table * 50)

    def test_a_table_alone_over_the_limit_keeps_its_own_message(self):
        with pytest.raises(TableTooLargeError, match="for one table"):
            html_to_ast(self._table(51, 1000))

    def test_each_conversion_has_its_own_count(self):
        html_to_ast(self._table(10, 1000) * 5)
        html_to_ast(self._table(10, 1000) * 5)  # not refused by the first call's count


def _fetched_doc_with_table(rows, cols, start=2, span=3):
    """The document insert_doc_table re-fetches: the table it just inserted,
    each empty cell with a paragraph."""
    table_rows = []
    for r in range(rows):
        row_cells = []
        for c in range(cols):
            cell_start = start + 1 + (r * cols + c) * span
            row_cells.append(
                {
                    "startIndex": cell_start,
                    "endIndex": cell_start + span,
                    "content": [{"startIndex": cell_start + 1}],
                }
            )
        table_rows.append({"tableCells": row_cells})
    return {
        "documentId": "doc1",
        "body": {
            "content": [
                {
                    "startIndex": start,
                    "endIndex": start + 1 + rows * cols * span,
                    "table": {"rows": rows, "columns": cols, "tableRows": table_rows},
                }
            ]
        },
    }


class TestInsertDocTableResponseCap:
    """The response-size cap on insert_doc_table: over it the cells are left
    out rather than the whole call reading as failed, since the table is
    already in the Doc and a retry would add a second one."""

    def _svc(self, doc):
        svc = MagicMock()
        svc.documents.return_value.batchUpdate.return_value.execute.return_value = {"replies": [{}]}
        svc.documents.return_value.get.return_value.execute.return_value = doc
        return svc

    def _ctx(self, svc):
        return _make_ctx(docs_service=svc, doc_cache=MagicMock())

    async def test_under_cap_returns_the_cells(self):
        svc = self._svc(_fetched_doc_with_table(2, 3))
        result = await _docs_tools["insert_doc_table"](
            doc_id="doc1", index=1, rows=2, columns=3, ctx=self._ctx(svc)
        )
        assert len(result["cells"]) == 6
        assert result["cells"][0] == {
            "row": 0,
            "col": 0,
            "startIndex": 3,
            "endIndex": 6,
            "paragraphStartIndex": 4,
        }
        assert "note" not in result

    async def test_over_cap_leaves_out_the_cells_and_keeps_the_indices(self, monkeypatch):
        monkeypatch.setattr(tables_module, "MAX_TOOL_RESPONSE_CHARS", 300)
        svc = self._svc(_fetched_doc_with_table(4, 5))
        result = await _docs_tools["insert_doc_table"](
            doc_id="doc1", index=1, rows=4, columns=5, ctx=self._ctx(svc)
        )
        assert "cells" not in result
        assert result["rows"] == 4
        assert result["columns"] == 5
        assert result["tableStartIndex"] == 2
        assert "safety cap" in result["note"]
        assert "get_doc_structure" in result["note"]
        # One insert was sent: the table is in the Doc, and the answer says so.
        assert svc.documents.return_value.batchUpdate.call_count == 1

    async def test_over_cap_answer_is_itself_small_and_names_the_dropped_size(self, monkeypatch):
        cap = 2000
        monkeypatch.setattr(tables_module, "MAX_TOOL_RESPONSE_CHARS", cap)
        svc = self._svc(_fetched_doc_with_table(20, 10))
        result = await _docs_tools["insert_doc_table"](
            doc_id="doc1", index=1, rows=20, columns=10, ctx=self._ctx(svc)
        )
        # the answer without the cells fits the cap it just enforced
        assert len(json.dumps(result)) <= cap
        # and its note names the size the full answer would have had, past the cap
        named = int(result["note"].split("would be ")[1].split(" characters")[0])
        assert named > cap
