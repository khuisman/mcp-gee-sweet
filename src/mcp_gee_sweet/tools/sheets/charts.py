"""Sheets chart tool: `add_chart`, and the checks on the range it charts."""

from typing import Any

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..params import NullableText
from .helpers import _enum_value_error, _get_sheet_id, _parse_a1_notation_or_error

_VALID_CHART_TYPES = ["COLUMN", "BAR", "LINE", "AREA", "PIE", "SCATTER", "COMBO", "HISTOGRAM"]


def _per_column_ranges(sheet_id: int, indices: dict) -> list[dict]:
    """Split a parsed A1 range into one source-range dict per column.

    The Sheets addChart API requires each entry in a ChartSourceRange.sources
    list to span exactly one row or one column.  Passing a multi-column
    rectangle as a single source produces a 400 error.

    The caller must ensure `indices` has an explicit `endColumnIndex`
    (`_chart_range_error`); there's no safe default for a range
    with an open column end (#954).
    """
    row_start = indices.get("startRowIndex", 0)
    row_end = indices.get("endRowIndex")
    col_start = indices.get("startColumnIndex", 0)
    col_end = indices["endColumnIndex"]

    base = {"sheetId": sheet_id, "startRowIndex": row_start}
    if row_end is not None:
        base["endRowIndex"] = row_end

    return [
        {**base, "startColumnIndex": col, "endColumnIndex": col + 1}
        for col in range(col_start, col_end)
    ]


def _chart_range_error(chart_type: str, data_range: str, indices: dict) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if a chart range can't build the chart it names.

    Each rejected shape used to succeed and silently chart the wrong data:
    - No end column: `_parse_a1_notation` accepts a cell-to-row range
      (`B2:5`) and a row-only range (`1:5`). Expanding to the sheet's full
      width would chart every empty trailing column as a series, and
      assuming one column builds a domain with no real series (#954).
    - Fewer than 2 columns for a domain-based type: the first column is the
      domain, so a single column leaves nothing to chart against it.
      HISTOGRAM has no domain and takes one column.
    - More than 2 columns for PIE: a pie chart has exactly one series, so
      every column past the second would be dropped.

    `chart_type` must already be upper-cased.
    """
    if "endColumnIndex" not in indices:
        return {
            "error": (
                f"data_range '{data_range}' has no end column; add_chart needs explicit "
                "column bounds (e.g. 'A1:C10' or 'A:C')"
            )
        }
    num_cols = indices["endColumnIndex"] - indices.get("startColumnIndex", 0)
    if chart_type == "PIE" and num_cols != 2:
        return {
            "error": (
                f"data_range '{data_range}' spans {num_cols} column(s); a PIE chart needs "
                "exactly 2 (labels, then values)"
            )
        }
    if chart_type != "HISTOGRAM" and num_cols < 2:
        return {
            "error": (
                f"data_range '{data_range}' spans 1 column; a {chart_type} chart needs at "
                "least 2 (the first column is the domain, the rest are series)"
            )
        }
    return None


def register(tool):
    @tool(annotations=ToolAnnotations(title="Add Chart", destructive_hint=True))
    async def add_chart(
        spreadsheet_id: str,
        sheet: str,
        chart_type: str,
        data_range: str,
        title: NullableText = None,
        x_axis_label: NullableText = None,
        y_axis_label: NullableText = None,
        position_x: int = 0,
        position_y: int = 0,
        width: int = 600,
        height: int = 400,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add a chart to a Google Spreadsheet.

        Creates a chart from the specified data range with customizable type, title, and positioning.
        The chart is added as a floating element on the sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet containing the data
            chart_type: Type of chart to create. Supported types:
                       - COLUMN: Vertical bar chart
                       - BAR: Horizontal bar chart
                       - LINE: Line chart
                       - AREA: Area chart
                       - PIE: Pie chart
                       - SCATTER: Scatter plot
                       - COMBO: Combination chart: the last series is drawn
                         as a line and every other series as columns
                       - HISTOGRAM: Histogram
            data_range: A1 notation range for chart data (e.g., 'A1:C10').
                       The first row is typically treated as headers.
                       The first column is the domain (x-axis labels) and each
                       remaining column is a series. Must name an end column:
                       a cell-to-row ('B2:5') or row-only ('1:5') range returns
                       an error. PIE needs exactly 2 columns, HISTOGRAM at
                       least 1 (no domain; every column is a series), and
                       every other type at least 2. Refuses "A:B5", which Sheets
                       would read as A5:B (row 5 onward); write "A1:B5" for
                       rows 1-5.
            title: Optional title for the chart
            x_axis_label: Optional label for the X axis (bottom axis).
                For BAR the bottom axis holds the values, so this titles the
                value axis, not the categories. Ignored for PIE and HISTOGRAM.
            y_axis_label: Optional label for the Y axis (left axis).
                For BAR the left axis holds the categories (the first column),
                so this titles them. Ignored for PIE and HISTOGRAM.
            position_x: Horizontal position offset in pixels from the top-left corner (default: 0)
            position_y: Vertical position offset in pixels from the top-left corner (default: 0)
            width: Width of the chart in pixels (default: 600)
            height: Height of the chart in pixels (default: 400)

        Returns:
            Result of the chart creation operation

        Examples:
            Create a column chart showing sales data:
            add_chart(
                spreadsheet_id="abc123",
                sheet="Sales",
                chart_type="COLUMN",
                data_range="A1:B13",
                title="Monthly Sales",
                x_axis_label="Month",
                y_axis_label="Revenue ($)"
            )

            Create a pie chart for market share:
            add_chart(
                spreadsheet_id="abc123",
                sheet="Market",
                chart_type="PIE",
                data_range="A1:B5",
                title="Market Share by Product"
            )
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error = _enum_value_error(chart_type, _VALID_CHART_TYPES, "chart type")
        if error:
            return error
        chart_type = chart_type.upper()

        error, range_indices = _parse_a1_notation_or_error(data_range)
        if error:
            return error
        # No error means the range parsed.
        error = _chart_range_error(chart_type, data_range, range_indices)  # pyright: ignore[reportArgumentType]
        if error:
            return error

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found in spreadsheet"}

        col_ranges = _per_column_ranges(sheet_id, range_indices)  # pyright: ignore[reportArgumentType]
        domain_col = col_ranges[0]
        series_cols = col_ranges[1:]

        if chart_type == "PIE":
            chart_spec: dict[str, Any] = {
                "pieChart": {
                    "legendPosition": "RIGHT_LEGEND",
                    "domain": {"sourceRange": {"sources": [domain_col]}},
                    "series": {"sourceRange": {"sources": [series_cols[0]]}},
                }
            }
            if title:
                chart_spec["title"] = title

        elif chart_type == "HISTOGRAM":
            chart_spec = {
                "histogramChart": {
                    "legendPosition": "RIGHT_LEGEND",
                    "series": [{"data": {"sourceRange": {"sources": [col]}}} for col in col_ranges],
                }
            }
            if title:
                chart_spec["title"] = title

        else:
            # BAR charts use a horizontal value axis; all other basic types use LEFT_AXIS.
            series_axis = "BOTTOM_AXIS" if chart_type == "BAR" else "LEFT_AXIS"

            def _series_entry(col, idx, total):
                entry = {
                    "series": {"sourceRange": {"sources": [col]}},
                    "targetAxis": series_axis,
                }
                # COMBO requires an explicit per-series type; default to COLUMN + LINE overlay.
                if chart_type == "COMBO":
                    entry["type"] = "LINE" if idx == total - 1 else "COLUMN"
                return entry

            chart_spec = {
                "basicChart": {
                    "chartType": chart_type,
                    "legendPosition": "RIGHT_LEGEND",
                    "axis": [],
                    "domains": [{"domain": {"sourceRange": {"sources": [domain_col]}}}],
                    "series": [
                        _series_entry(col, i, len(series_cols)) for i, col in enumerate(series_cols)
                    ],
                    "headerCount": 1,
                }
            }
            if title:
                chart_spec["title"] = title

            chart_spec["basicChart"]["axis"].append(
                {"position": "BOTTOM_AXIS", "title": x_axis_label}
                if x_axis_label
                else {"position": "BOTTOM_AXIS"}
            )
            chart_spec["basicChart"]["axis"].append(
                {"position": "LEFT_AXIS", "title": y_axis_label}
                if y_axis_label
                else {"position": "LEFT_AXIS"}
            )

        try:
            result = await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "addChart": {
                                    "chart": {
                                        "spec": chart_spec,
                                        "position": {
                                            "overlayPosition": {
                                                "anchorCell": {
                                                    "sheetId": sheet_id,
                                                    "rowIndex": 0,
                                                    "columnIndex": 0,
                                                },
                                                "offsetXPixels": position_x,
                                                "offsetYPixels": position_y,
                                                "widthPixels": width,
                                                "heightPixels": height,
                                            }
                                        },
                                    }
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

            return {
                "success": True,
                "message": f"Chart '{title or chart_type}' added successfully",
                "chartId": result.get("replies", [{}])[0]
                .get("addChart", {})
                .get("chart", {})
                .get("chartId"),
                "result": result,
            }
        except Exception as e:
            return {"error": f"Failed to add chart: {e!s}"}
