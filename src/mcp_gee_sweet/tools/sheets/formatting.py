"""Sheets cell formatting tools: format cells, borders, and merging cells."""

from contextlib import nullcontext
from typing import Any

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ...http_transport import invalidating
from ..params import NullableRef
from .helpers import _enum_value_error, _resolve_grid_range

_VALID_BORDER_STYLES = [
    "DOTTED",
    "DASHED",
    "SOLID",
    "SOLID_MEDIUM",
    "SOLID_THICK",
    "DOUBLE",
    "NONE",
]


def _border_spec(border: dict) -> dict[str, Any]:
    """Convert a {"style", "color", "width"} dict into a Sheets API Border object.

    Only "style" is validated locally (by the caller, against
    _VALID_BORDER_STYLES) — "color"/"width" are passed through unchecked, so a
    malformed value surfaces only as a raw Sheets API 400.
    """
    spec: dict[str, Any] = {"style": border["style"].upper()}
    if "color" in border:
        spec["color"] = border["color"]
    if "width" in border:
        spec["width"] = border["width"]
    return spec


def register(tool):
    @tool(annotations=ToolAnnotations(title="Format Cells", destructive_hint=True))
    async def format_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        bold: bool | None = None,
        italic: bool | None = None,
        strikethrough: bool | None = None,
        font_size: int | None = None,
        font_color: dict | None = None,
        background_color: dict | None = None,
        horizontal_alignment: NullableRef = None,
        vertical_alignment: NullableRef = None,
        number_format_type: NullableRef = None,
        number_format_pattern: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply formatting to a cell range (background color, font, alignment, number format).

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to format (e.g. "A1:D5").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            bold: Set bold text
            italic: Set italic text
            strikethrough: Set strikethrough
            font_size: Font size in points
            font_color: RGB color dict, e.g. {"red": 1.0, "green": 0.0, "blue": 0.0}
            background_color: RGB color dict for cell background
            horizontal_alignment: "LEFT", "CENTER", or "RIGHT"
            vertical_alignment: "TOP", "MIDDLE", or "BOTTOM"
            number_format_type: "TEXT", "NUMBER", "PERCENT", "CURRENCY", "DATE",
                                "TIME", "DATE_TIME", "SCIENTIFIC"
            number_format_pattern: Custom number format pattern, e.g. "#,##0.00"

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        cell_format: dict[str, Any] = {}
        fields: list[str] = []

        text_format: dict[str, Any] = {}
        if bold is not None:
            text_format["bold"] = bold
        if italic is not None:
            text_format["italic"] = italic
        if strikethrough is not None:
            text_format["strikethrough"] = strikethrough
        if font_size is not None:
            text_format["fontSize"] = font_size
        if font_color is not None:
            text_format["foregroundColor"] = font_color
        if text_format:
            cell_format["textFormat"] = text_format
            # Name each text property, never the whole textFormat: that mask
            # replaces it, clearing every property the call doesn't set (#1766).
            # Sheets keeps foregroundColor and foregroundColorStyle in sync, so
            # naming foregroundColor alone also replaces a theme color (checked live).
            fields.extend(f"userEnteredFormat.textFormat.{key}" for key in text_format)

        if background_color is not None:
            cell_format["backgroundColor"] = background_color
            fields.append("userEnteredFormat.backgroundColor")

        if horizontal_alignment is not None:
            cell_format["horizontalAlignment"] = horizontal_alignment.upper()
            fields.append("userEnteredFormat.horizontalAlignment")

        if vertical_alignment is not None:
            cell_format["verticalAlignment"] = vertical_alignment.upper()
            fields.append("userEnteredFormat.verticalAlignment")

        if number_format_type is not None or number_format_pattern is not None:
            number_format: dict[str, Any] = {}
            if number_format_type is not None:
                number_format["type"] = number_format_type.upper()
            if number_format_pattern is not None:
                number_format["pattern"] = number_format_pattern
            cell_format["numberFormat"] = number_format
            fields.append("userEnteredFormat.numberFormat")

        if not fields:
            return {"error": "No formatting parameters provided"}

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # A number format changes the FORMATTED_VALUE strings sheet_data_cache holds
        # (get_multiple_spreadsheet_summary reads them); other formatting doesn't.
        invalidation = (
            invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id))
            if "numberFormat" in cell_format
            else nullcontext()
        )
        with invalidation:
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "repeatCell": {
                                    "range": grid_range,
                                    "cell": {"userEnteredFormat": cell_format},
                                    "fields": ",".join(fields),
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

    @tool(annotations=ToolAnnotations(title="Update Borders", destructive_hint=True))
    async def update_borders(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        top: dict | None = None,
        bottom: dict | None = None,
        left: dict | None = None,
        right: dict | None = None,
        inner_horizontal: dict | None = None,
        inner_vertical: dict | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply or clear borders on the edges of a cell range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to border (e.g. "A1:D5").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            top: Border spec for the top edge of the range, e.g.
                 {"style": "SOLID", "color": {"red": 0.0, "green": 0.0, "blue": 0.0}}.
                 "style" is required and must be one of "DOTTED", "DASHED", "SOLID",
                 "SOLID_MEDIUM", "SOLID_THICK", "DOUBLE", or "NONE" (clears the border).
                 "color" is an optional RGB dict. "width" is optional and deprecated
                 by the Sheets API in favor of "style", but still accepted.
            bottom: Border spec for the bottom edge, same shape as top.
            left: Border spec for the left edge, same shape as top.
            right: Border spec for the right edge, same shape as top.
            inner_horizontal: Border spec for the horizontal lines between rows
                               inside the range, same shape as top.
            inner_vertical: Border spec for the vertical lines between columns
                             inside the range, same shape as top.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        edges = {
            "top": top,
            "bottom": bottom,
            "left": left,
            "right": right,
            "innerHorizontal": inner_horizontal,
            "innerVertical": inner_vertical,
        }
        provided = {key: value for key, value in edges.items() if value is not None}
        if not provided:
            return {"error": "No border parameters provided"}

        update_borders_request: dict[str, Any] = {}
        for key, border in provided.items():
            if "style" not in border:
                return {"error": f"Border spec for '{key}' is missing required 'style' key"}
            if not isinstance(border["style"], str):
                return {"error": f"Border spec for '{key}' has a non-string 'style' value"}
            error = _enum_value_error(
                border["style"], _VALID_BORDER_STYLES, "border style", f"for '{key}'"
            )
            if error:
                return error
            update_borders_request[key] = _border_spec(border)

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error
        update_borders_request["range"] = grid_range

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"updateBorders": update_borders_request}]},
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Merge Cells", destructive_hint=True))
    async def merge_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        merge_type: str = "MERGE_ALL",
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Merge a range of cells into one cell.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to merge (e.g. "A1:C3").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            merge_type: "MERGE_ALL" (default), "MERGE_COLUMNS" (merge each column
                        independently), or "MERGE_ROWS" (merge each row independently)

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # A merge clears the value of every merged cell but the top-left one.
        with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "mergeCells": {
                                    "range": grid_range,
                                    "mergeType": merge_type.upper(),
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

    @tool(annotations=ToolAnnotations(title="Unmerge Cells", destructive_hint=True))
    async def unmerge_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Unmerge all merged cells in a range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to unmerge (e.g. "A1:C3").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"unmergeCells": {"range": grid_range}}]},
            )
            .execute,
            sheets_service,
        )
