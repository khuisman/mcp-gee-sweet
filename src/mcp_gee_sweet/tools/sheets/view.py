"""Sheets view tools: freeze rows and columns, sheet display properties, and sorting a range."""

from typing import Any

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ...http_transport import invalidating
from .helpers import _enum_value_error, _get_sheet_id, _resolve_grid_range

_VALID_SORT_ORDERS = ["ASCENDING", "DESCENDING"]


def register(tool):
    @tool(annotations=ToolAnnotations(title="Freeze Rows/Columns"))
    async def freeze(
        spreadsheet_id: str,
        sheet: str,
        rows: int = 0,
        columns: int = 0,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Freeze rows and/or columns in a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            rows: Number of rows to freeze (0 to unfreeze all rows)
            columns: Number of columns to freeze (0 to unfreeze all columns)

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "updateSheetProperties": {
                                "properties": {
                                    "sheetId": sheet_id,
                                    "gridProperties": {
                                        "frozenRowCount": rows,
                                        "frozenColumnCount": columns,
                                    },
                                },
                                "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Update Sheet Properties"))
    async def update_sheet_properties(
        spreadsheet_id: str,
        sheet: str,
        tab_color: dict | None = None,
        show_gridlines: bool | None = None,
        right_to_left: bool | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Update sheet-level display properties: tab color, gridline visibility,
        right-to-left layout.

        Note: the Sheets API does not expose row/column header visibility as a
        settable sheet property, so it isn't included here. Frozen row/column
        counts are handled separately by the freeze tool.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            tab_color: RGB color dict for the sheet tab, e.g.
                       {"red": 1.0, "green": 0.0, "blue": 0.0}. Pass {} to
                       clear the tab color back to the default.
            show_gridlines: Whether gridlines are shown in the UI. False hides them.
            right_to_left: Whether the sheet uses right-to-left layout.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        properties: dict[str, Any] = {"sheetId": sheet_id}
        fields: list[str] = []

        if tab_color is not None:
            if tab_color == {}:
                # tabColor has no explicit-presence tracking on the wire, so an
                # empty dict is indistinguishable from black (0,0,0). The newer
                # tabColorStyle field does support clearing back to the default.
                properties["tabColorStyle"] = {}
                fields.append("tabColorStyle")
            else:
                properties["tabColor"] = tab_color
                fields.append("tabColor")

        if show_gridlines is not None:
            properties["gridProperties"] = {"hideGridlines": not show_gridlines}
            fields.append("gridProperties.hideGridlines")

        if right_to_left is not None:
            properties["rightToLeft"] = right_to_left
            fields.append("rightToLeft")

        if not fields:
            return {"error": "No properties provided to update"}

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "updateSheetProperties": {
                                "properties": properties,
                                "fields": ",".join(fields),
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Sort Range"))
    async def sort_range(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        sort_order: list[dict] | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Sort a range by one or more columns.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to sort (e.g. "A2:D100").
                Every row in the range is sorted, a header row included: there
                is no header option, so start the range below any header.
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            sort_order: List of sort specs, each with:
                        - "column_index": 0-based column index within the range
                        - "order": "ASCENDING" (default) or "DESCENDING"
                        If omitted, sorts by the first column ascending.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        if sort_order is None:
            sort_order = [{"column_index": 0, "order": "ASCENDING"}]

        # Validated before _resolve_grid_range so a bad spec costs no sheet
        # lookup; dimensionIndex needs the range's start column, so the specs
        # themselves are built after it.
        validated_orders: list[tuple[int, str]] = []
        for i, s in enumerate(sort_order):
            if "column_index" not in s:
                return {"error": f"Sort spec at index {i} is missing required 'column_index' key"}
            if not isinstance(s["column_index"], int) or isinstance(s["column_index"], bool):
                return {"error": f"Sort spec at index {i} has a non-integer 'column_index' value"}

            order = s.get("order", "ASCENDING")
            if not isinstance(order, str):
                return {
                    "error": f"Sort spec for column_index {s['column_index']} "
                    "has a non-string 'order' value"
                }
            error = _enum_value_error(
                order, _VALID_SORT_ORDERS, "sort order", f"for column_index {s['column_index']}"
            )
            if error:
                return error

            validated_orders.append((s["column_index"], order.upper()))

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # No error means the range resolved.
        col_start = grid_range["startColumnIndex"]  # pyright: ignore[reportOptionalSubscript]
        sort_specs = [
            {"dimensionIndex": col_start + column_index, "sortOrder": order}
            for column_index, order in validated_orders
        ]

        with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "sortRange": {
                                    "range": grid_range,
                                    "sortSpecs": sort_specs,
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )
