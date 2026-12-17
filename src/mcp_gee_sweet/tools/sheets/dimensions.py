"""Sheets row and column tools: add, delete, hide or unhide, and resize rows or columns."""

from typing import Any, Literal

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ...http_transport import invalidating
from .helpers import (
    _get_sheet_id,
    _non_negative_value_error,
    _positive_value_error,
    _resolve_end_index_or_error,
)


async def _update_dimension_properties(
    sheets_service,
    spreadsheet_id: str,
    sheet_id: int,
    dimension: str,
    start_index: int,
    end_index: int,
    properties: dict[str, Any],
    fields: str,
) -> dict[str, Any]:
    return await execute_in_thread(
        sheets_service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "requests": [
                    {
                        "updateDimensionProperties": {
                            "range": {
                                "sheetId": sheet_id,
                                "dimension": dimension,
                                "startIndex": start_index,
                                "endIndex": end_index,
                            },
                            "properties": properties,
                            "fields": fields,
                        }
                    }
                ]
            },
        )
        .execute,
        sheets_service,
    )


async def _auto_resize_dimension(
    sheets_service,
    spreadsheet_id: str,
    sheet_id: int,
    dimension: str,
    start_index: int,
    end_index: int,
) -> dict[str, Any]:
    return await execute_in_thread(
        sheets_service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "requests": [
                    {
                        "autoResizeDimensions": {
                            "dimensions": {
                                "sheetId": sheet_id,
                                "dimension": dimension,
                                "startIndex": start_index,
                                "endIndex": end_index,
                            }
                        }
                    }
                ]
            },
        )
        .execute,
        sheets_service,
    )


def _validate_resize_params(
    start_index: int,
    end_index_inclusive: int | None,
    pixel_size: int | None,
    auto_resize: bool,
    start_label: str,
    end_label: str,
) -> tuple[dict[str, Any] | None, int | None]:
    """Pure parameter validation for resize_rows_or_columns — no I/O, so it
    can be unit-tested without a mock service.

    Returns (error, None) on failure, or (None, end_index) on success.
    """
    if pixel_size is None and not auto_resize:
        return {"error": "Specify pixel_size or set auto_resize=True"}, None
    if pixel_size is not None and auto_resize:
        return {"error": "Specify only one of pixel_size or auto_resize"}, None

    error = _non_negative_value_error(start_label, start_index)
    if error:
        return error, None

    error, end_index = _resolve_end_index_or_error(
        start_index, end_index_inclusive, start_label, end_label
    )
    if error:
        return error, None

    if pixel_size is not None:
        error = _positive_value_error("pixel_size", pixel_size)
        if error:
            return error, None

    return None, end_index


# The `dimension` values the row/column helpers take, mapped to the Sheets API's
# Dimension enum.
_DIMENSIONS = {"rows": "ROWS", "columns": "COLUMNS"}


def _dimension_error(dimension: str) -> dict[str, Any] | None:
    """An {"error": ...} dict unless `dimension` is `rows` or `columns`. The tool
    schema already restricts it; this covers direct calls."""
    if dimension not in _DIMENSIONS:
        return {"error": f"dimension must be 'rows' or 'columns', got {dimension!r}"}
    return None


async def _resize_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start_index: int,
    end_index_inclusive: int | None,
    pixel_size: int | None,
    auto_resize: bool,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """The body of resize_rows_or_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error, end_index = _validate_resize_params(
        start_index, end_index_inclusive, pixel_size, auto_resize, start_label, end_label
    )
    if error:
        return error
    assert end_index is not None  # guaranteed whenever error is None

    if auto_resize:
        return await _auto_resize_dimension(
            sheets_service, spreadsheet_id, sheet_id, _DIMENSIONS[dimension], start_index, end_index
        )

    return await _update_dimension_properties(
        sheets_service,
        spreadsheet_id,
        sheet_id,
        _DIMENSIONS[dimension],
        start_index,
        end_index,
        {"pixelSize": pixel_size},
        "pixelSize",
    )


async def _add_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    count: int,
    start: int | None,
    start_label: str,
) -> dict[str, Any]:
    """The body of add_rows_or_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    if start is not None:
        error = _non_negative_value_error(start_label, start)
        if error:
            return error

    error = _positive_value_error("count", count)
    if error:
        return error

    start_index = start if start is not None else 0
    with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "insertDimension": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "dimension": _DIMENSIONS[dimension],
                                    "startIndex": start_index,
                                    "endIndex": start_index + count,
                                },
                                "inheritFromBefore": start is not None and start > 0,
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )


async def _delete_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start: int,
    end_inclusive: int | None,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """The body of delete_rows_or_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error = _non_negative_value_error(start_label, start)
    if error:
        return error

    error, end_index = _resolve_end_index_or_error(start, end_inclusive, start_label, end_label)
    if error:
        return error

    with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "deleteDimension": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "dimension": _DIMENSIONS[dimension],
                                    "startIndex": start,
                                    "endIndex": end_index,
                                }
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )


async def _hide_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start: int,
    end_inclusive: int | None,
    hidden: bool,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """The body of hide_rows_or_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error = _non_negative_value_error(start_label, start)
    if error:
        return error

    error, end_index = _resolve_end_index_or_error(start, end_inclusive, start_label, end_label)
    if error:
        return error
    assert end_index is not None  # guaranteed whenever error is None

    return await _update_dimension_properties(
        sheets_service,
        spreadsheet_id,
        sheet_id,
        _DIMENSIONS[dimension],
        start,
        end_index,
        {"hiddenByUser": hidden},
        "hiddenByUser",
    )


def register(tool):
    @tool(annotations=ToolAnnotations(title="Add Rows or Columns", destructive_hint=True))
    async def add_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        count: int,
        start: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add (insert) rows or columns to a sheet in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to add rows, "columns" to add columns
            count: Number of rows or columns to add
            start: 0-based index of the row or column to insert at (column 0 =
                column A). Existing rows or columns from there on shift down or
                right. If omitted, adds at the beginning.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start is negative or count isn't positive.
        """
        return await _add_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            count,
            start,
            "start",
        )

    @tool(annotations=ToolAnnotations(title="Delete Rows or Columns", destructive_hint=True))
    async def delete_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete rows or columns from a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to delete rows, "columns" to delete columns
            start: 0-based index of the first row or column to delete (column 0 = column A)
            end: 0-based index of the last row or column to delete (inclusive).
                If omitted, deletes only start.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start is negative or end precedes start.
        """
        return await _delete_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            "start",
            "end",
        )

    @tool(
        annotations=ToolAnnotations(title="Hide or Unhide Rows or Columns", destructive_hint=True)
    )
    async def hide_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        hidden: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Hide rows or columns in a sheet from view, or unhide (show) them again.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" for rows, "columns" for columns
            start: 0-based index of the first row or column (column 0 = column A)
            end: 0-based index of the last row or column (inclusive).
                If omitted, only start.
            hidden: True (the default) hides them; False unhides previously
                hidden rows or columns.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start is negative or end precedes start.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            hidden,
            "start",
            "end",
        )

    @tool(annotations=ToolAnnotations(title="Resize Rows or Columns", destructive_hint=True))
    async def resize_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        pixel_size: int | None = None,
        auto_resize: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Set an explicit pixel height for rows or width for columns, or auto-fit
        them to their content.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to resize rows (height), "columns" to resize
                columns (width)
            start: 0-based index of the first row or column to resize (column 0 = column A)
            end: 0-based index of the last row or column to resize (inclusive).
                If omitted, resizes only start.
            pixel_size: Explicit row height or column width in pixels. Mutually
                exclusive with auto_resize.
            auto_resize: If True, auto-fit to content instead of setting an
                explicit pixel_size.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start is negative, end precedes start,
            pixel_size isn't positive, or neither or both of pixel_size and
            auto_resize are given.
        """
        return await _resize_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            pixel_size,
            auto_resize,
            "start",
            "end",
        )
