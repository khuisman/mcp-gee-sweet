import json
import logging
from typing import Any, Literal

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..response_limits import MAX_TOOL_RESPONSE_CHARS
from .emitter import _column_width_request
from .invalidation import doc_invalidating
from .tabs import OptionalTabId, tab_scoped_context

logger = logging.getLogger(__name__)

_DIMENSIONS = ("row", "column")


def _dimension_error(dimension: str) -> dict[str, Any] | None:
    """An {"error": ...} dict unless `dimension` is `row` or `column`. The tool
    schema already restricts it; this covers direct calls."""
    if dimension not in _DIMENSIONS:
        return {"error": f"dimension must be 'row' or 'column', got {dimension!r}"}
    return None


def _cell_location(table_start_index: int, dimension: str, index: int) -> dict[str, Any]:
    """The tableCellLocation naming row `index` (column 0) or column `index` (row 0)."""
    return {
        "tableStartLocation": {"index": table_start_index},
        "rowIndex": index if dimension == "row" else 0,
        "columnIndex": index if dimension == "column" else 0,
    }


async def _send_table_requests(
    lc, doc_id: str, requests: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Send table edit requests as one batch, which Docs applies whole or not at all.
    Returns an {"error": ...} dict, or None once sent."""
    try:
        with doc_invalidating(lc.doc_cache, doc_id):
            await execute_in_thread(
                lc.docs_service.documents()
                .batchUpdate(documentId=doc_id, body={"requests": requests})
                .execute,
                lc.docs_service,
            )
    except Exception as e:
        return {"error": str(e)}
    return None


async def _insert_table_dimension(
    lc, doc_id: str, dimension: str, table_start_index: int, index: int, after: bool
) -> dict[str, Any] | None:
    """The body of insert_table_row_or_column. Returns an {"error": ...} dict, or
    None once the row or column is inserted."""
    error = _dimension_error(dimension)
    if error:
        return error
    location = _cell_location(table_start_index, dimension, index)
    if dimension == "row":
        request = {"insertTableRow": {"tableCellLocation": location, "insertBelow": after}}
    else:
        request = {"insertTableColumn": {"tableCellLocation": location, "insertRight": after}}
    error = await _send_table_requests(lc, doc_id, [request])
    if error:
        return error
    logger.debug(
        "insert table %s %d (after=%s) in table at %d in doc %s",
        dimension,
        index,
        after,
        table_start_index,
        doc_id,
    )
    return None


async def _delete_table_dimension(
    lc, doc_id: str, dimension: str, table_start_index: int, index: int
) -> dict[str, Any] | None:
    """The body of delete_table_row_or_column. Returns an {"error": ...} dict, or
    None once the row or column is deleted."""
    error = _dimension_error(dimension)
    if error:
        return error
    name = "deleteTableRow" if dimension == "row" else "deleteTableColumn"
    request = {name: {"tableCellLocation": _cell_location(table_start_index, dimension, index)}}
    error = await _send_table_requests(lc, doc_id, [request])
    if error:
        return error
    logger.debug(
        "delete table %s %d from table at %d in doc %s",
        dimension,
        index,
        table_start_index,
        doc_id,
    )
    return None


def _parse_column_widths(columns: list[dict]) -> dict[int, float | None] | str:
    """Each column index in `columns` with its width in points, None for evenly
    distributed. Returns an error message for an entry that doesn't say exactly one."""
    widths: dict[int, float | None] = {}
    for position, column in enumerate(columns):
        where = f"columns[{position}]"
        index = column.get("column_index")
        if not isinstance(index, int) or isinstance(index, bool) or index < 0:
            return f"{where}: column_index must be a whole number, 0 or more, got {index!r}"
        if index in widths:
            return f"{where}: column_index {index} is already set by an earlier entry"
        width = column.get("width_pt")
        even = column.get("evenly_distributed")
        if even is not None and not isinstance(even, bool):
            return f"{where}: evenly_distributed must be true or false, got {even!r}"
        if (width is not None) == bool(even):
            return f"{where}: give either width_pt or evenly_distributed: true, and not both"
        if width is not None and (not isinstance(width, (int, float)) or isinstance(width, bool)):
            return f"{where}: width_pt must be a number of points, got {width!r}"
        widths[index] = width
    return widths


def register(tool):
    @tool(annotations=ToolAnnotations(title="Insert Document Table", destructive_hint=True))
    async def insert_doc_table(
        doc_id: str,
        index: int,
        rows: int,
        columns: int,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Insert an empty table at a specific position in a Google Doc.

        The table is inserted at the given index. The document is re-fetched
        immediately to return the actual cell indices. Use those indices with
        insert_doc_text (targeting each cell's paragraphStartIndex) to fill cells,
        or with style_doc_table_cells to apply formatting.

        Also useful for form-style column alignment (labels/values lined up without
        a visible table), since the Docs API can't set tab stops: insert a one-row
        table with a column per field, fill each cell with insert_doc_text, then
        call style_doc_table_cells on every cell with border_width 0, a
        border_color, and padding_top, padding_right, padding_bottom and
        padding_left all 0. The Docs API refuses border_width 0 without a
        border_color.

        Args:
            doc_id: The Google Doc file ID.
            index: Document body index where the table should be inserted.
                Use get_doc_structure to find a suitable position (e.g. the
                endIndex of the paragraph before the intended location).
            rows: Number of table rows.
            columns: Number of table columns.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            precedingParagraphIndex (= index), tableStartIndex (= index + 1),
            tableEndIndex, rows, columns, and a cells list (each cell has row,
            col, startIndex, endIndex, paragraphStartIndex).
            To fully delete the table later, delete the range
            [precedingParagraphIndex, tableEndIndex] in one call.
            When the cells list alone would exceed the server's response-size
            safety cap (MAX_TOOL_RESPONSE_CHARS), the cells are left out and a
            note says where to read them instead: the table itself is already
            inserted, so the answer isn't an error a retry would duplicate.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(
                        documentId=doc_id,
                        body={
                            "requests": [
                                {
                                    "insertTable": {
                                        "rows": rows,
                                        "columns": columns,
                                        "location": {"index": index},
                                    }
                                }
                            ]
                        },
                    )
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        try:
            doc = await execute_in_thread(
                lc.docs_service.documents().get(documentId=doc_id).execute,
                lc.docs_service,
            )
        except Exception as e:
            return {"error": f"table inserted but re-fetch failed: {e}"}

        table_elems = [
            elem
            for elem in doc.get("body", {}).get("content", [])
            if "table" in elem and elem.get("startIndex", 0) >= index - 1
        ]
        table_elems.sort(key=lambda e: e.get("startIndex", 0))

        for elem in table_elems:
            table = elem["table"]
            cells = []
            for r, row in enumerate(table.get("tableRows", [])):
                for c, cell in enumerate(row.get("tableCells", [])):
                    content = cell.get("content", [])
                    para_start = content[0].get("startIndex") if content else None
                    cells.append(
                        {
                            "row": r,
                            "col": c,
                            "startIndex": cell.get("startIndex"),
                            "endIndex": cell.get("endIndex"),
                            "paragraphStartIndex": para_start,
                        }
                    )
            logger.debug(
                "insert_doc_table: %dx%d at index %d in doc %s", rows, columns, index, doc_id
            )
            table_start = elem.get("startIndex")
            result = {
                "docId": doc_id,
                "precedingParagraphIndex": table_start - 1,
                "tableStartIndex": table_start,
                "tableEndIndex": elem.get("endIndex"),
                "rows": rows,
                "columns": columns,
                "cells": cells,
            }
            size = len(json.dumps(result))
            if size > MAX_TOOL_RESPONSE_CHARS:
                # The table is in the Doc, so raising the cap error would read as
                # a failed call whose retry adds a second table. Answer with the
                # indices the caller needs to work on it, and say where the full
                # cell list can be read.
                return {
                    **{k: v for k, v in result.items() if k != "cells"},
                    "note": (
                        f"cells omitted: the full list for this {rows}x{columns} table "
                        f"would be {size} characters, over the server's "
                        f"{MAX_TOOL_RESPONSE_CHARS}-character safety cap. The table is "
                        "inserted; read its cells from get_doc_structure (its "
                        "local_path writes the full map to disk), or set "
                        "MAX_TOOL_RESPONSE_CHARS higher."
                    ),
                }
            return result

        return {"error": "table inserted but could not locate it in re-fetched doc"}

    @tool(annotations=ToolAnnotations(title="Insert Table Row or Column", destructive_hint=True))
    async def insert_table_row_or_column(
        doc_id: str,
        dimension: Literal["row", "column"],
        table_start_index: int,
        index: int,
        after: bool = True,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Insert a row or a column into an existing table in a Google Doc.

        Use get_doc_structure to find the table's startIndex and the row or
        column to insert next to.

        Args:
            doc_id: The Google Doc file ID.
            dimension: "row" to insert a row, "column" to insert a column.
            table_start_index: The startIndex of the table (from get_doc_structure).
            index: Zero-based index of the row or column to insert next to.
            after: If True (default), insert below the row or to the right of the
                column. If False, insert above the row or to the left of the column.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, table_start_index, dimension, and the index used.
        """
        error = await _insert_table_dimension(
            tab_scoped_context(ctx.request_context.lifespan_context, tab_id),
            doc_id,
            dimension,
            table_start_index,
            index,
            after,
        )
        if error:
            return error
        return {
            "docId": doc_id,
            "table_start_index": table_start_index,
            "dimension": dimension,
            "index": index,
        }

    @tool(annotations=ToolAnnotations(title="Delete Table Row or Column", destructive_hint=True))
    async def delete_table_row_or_column(
        doc_id: str,
        dimension: Literal["row", "column"],
        table_start_index: int,
        index: int,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete a row or a column from an existing table in a Google Doc.

        Use get_doc_structure to find the table's startIndex and the row or
        column to delete.

        Args:
            doc_id: The Google Doc file ID.
            dimension: "row" to delete a row, "column" to delete a column.
            table_start_index: The startIndex of the table (from get_doc_structure).
            index: Zero-based index of the row or column to delete.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, table_start_index, dimension, and the deleted index.
        """
        error = await _delete_table_dimension(
            tab_scoped_context(ctx.request_context.lifespan_context, tab_id),
            doc_id,
            dimension,
            table_start_index,
            index,
        )
        if error:
            return error
        return {
            "docId": doc_id,
            "table_start_index": table_start_index,
            "dimension": dimension,
            "index": index,
        }

    @tool(annotations=ToolAnnotations(title="Merge Table Cells", destructive_hint=True))
    async def merge_table_cells(
        doc_id: str,
        table_start_index: int,
        row_index: int,
        column_index: int,
        row_span: int = 1,
        column_span: int = 1,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Merge a rectangular range of cells in an existing table into one cell.

        Use get_doc_structure to find the table's startIndex and the row/column
        of the merge range's top-left (anchor) cell. Merging doesn't delete
        content or shift character indices: cells covered by the merge remain
        physical entries in the doc, they're just no longer independently
        addressable in the rendered table.

        Args:
            doc_id: The Google Doc file ID.
            table_start_index: The startIndex of the table (from get_doc_structure).
            row_index: Zero-based row of the merge range's top-left cell.
            column_index: Zero-based column of the merge range's top-left cell.
            row_span: Number of rows the merged cell should span (default 1).
            column_span: Number of columns the merged cell should span (default 1).
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, table_start_index, row_index, column_index,
            row_span, and column_span.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(
                        documentId=doc_id,
                        body={
                            "requests": [
                                {
                                    "mergeTableCells": {
                                        "tableRange": {
                                            "tableCellLocation": {
                                                "tableStartLocation": {"index": table_start_index},
                                                "rowIndex": row_index,
                                                "columnIndex": column_index,
                                            },
                                            "rowSpan": row_span,
                                            "columnSpan": column_span,
                                        }
                                    }
                                }
                            ]
                        },
                    )
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug(
            "merge_table_cells: (%d,%d) span %dx%d in table at %d in doc %s",
            row_index,
            column_index,
            row_span,
            column_span,
            table_start_index,
            doc_id,
        )
        return {
            "docId": doc_id,
            "table_start_index": table_start_index,
            "row_index": row_index,
            "column_index": column_index,
            "row_span": row_span,
            "column_span": column_span,
        }

    @tool(annotations=ToolAnnotations(title="Set Table Column Widths", destructive_hint=True))
    async def set_doc_table_column_widths(
        doc_id: str,
        table_start_index: int | list[int],
        columns: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Set column widths on one or more existing tables in a Google Doc.

        Give each column a fixed width in points, or make it evenly distributed:
        an equal share of the width the fixed columns leave. Columns not listed
        keep their width. To copy one table's widths to others, pass its
        columnWidths from get_doc_structure as columns. Setting widths doesn't
        shift document indices.

        Args:
            doc_id: The Google Doc file ID.
            table_start_index: The startIndex of the table (from get_doc_structure),
                or a list of them to give several tables the same widths in one
                call.
            columns: List of column dicts. Each has column_index (zero-based) and
                exactly one of:

                width_pt (float): fixed width in points (72 per inch), at least 5
                evenly_distributed (bool): true for an evenly distributed column
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, table_start_indices (every table set) and
            columns (the widths applied). Returns {"error"} if any table or column
            can't be set, e.g. a column_index past the last column of one of the
            tables; then no table is changed.

        Example (a narrow label column, with the value column taking the rest):
            columns: [{"column_index": 0, "width_pt": 120},
                      {"column_index": 1, "evenly_distributed": true}]
        """
        starts = table_start_index if isinstance(table_start_index, list) else [table_start_index]
        if not starts:
            return {"error": "table_start_index list is empty"}
        if not columns:
            return {"error": "columns list is empty"}
        widths = _parse_column_widths(columns)
        if isinstance(widths, str):
            return {"error": widths}

        error = await _send_table_requests(
            tab_scoped_context(ctx.request_context.lifespan_context, tab_id),
            doc_id,
            [
                _column_width_request(start, index, width)
                for start in starts
                for index, width in widths.items()
            ],
        )
        if error:
            return error
        logger.debug(
            "set_doc_table_column_widths: %d columns in %d tables in doc %s",
            len(widths),
            len(starts),
            doc_id,
        )
        return {"docId": doc_id, "table_start_indices": starts, "columns": columns}
