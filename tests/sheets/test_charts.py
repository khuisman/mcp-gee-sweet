"""Tests for tools/sheets/charts.py (add_chart)."""

from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools.sheets import charts as sheets_charts_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_charts_module.register(_tool)


class TestAddChart:
    """BUG-1: multi-column ranges must be split per-column; BUG-2: HISTOGRAM uses histogramChart spec."""

    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sales", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [{"addChart": {"chart": {"chartId": 1}}}]
        }
        return mock

    def _chart_spec(self, sheets_svc):
        body = sheets_svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["addChart"]["chart"]["spec"]

    async def _call(self, sheets_svc, chart_type="COLUMN", data_range="A1:D5"):
        ctx = _make_ctx(sheets_service=sheets_svc, cache=None)
        return await _tools["add_chart"](
            spreadsheet_id="ss1",
            sheet="Sales",
            chart_type=chart_type,
            data_range=data_range,
            ctx=ctx,
        )

    # BUG-1 — per-column source ranges

    async def test_domain_is_single_column(self):
        """BUG-1: domain source must span exactly one column, not the full range rectangle."""
        svc = self._sheets_service()
        await self._call(svc, "COLUMN", "A1:D5")
        spec = self._chart_spec(svc)
        domain_src = spec["basicChart"]["domains"][0]["domain"]["sourceRange"]["sources"][0]
        assert domain_src["endColumnIndex"] - domain_src["startColumnIndex"] == 1

    async def test_domain_is_first_column(self):
        svc = self._sheets_service()
        await self._call(svc, "LINE", "A1:C10")
        spec = self._chart_spec(svc)
        domain_src = spec["basicChart"]["domains"][0]["domain"]["sourceRange"]["sources"][0]
        assert domain_src["startColumnIndex"] == 0
        assert domain_src["endColumnIndex"] == 1

    async def test_series_count_matches_remaining_columns(self):
        """A1:D5 has 4 columns → 1 domain + 3 series."""
        svc = self._sheets_service()
        await self._call(svc, "COLUMN", "A1:D5")
        spec = self._chart_spec(svc)
        assert len(spec["basicChart"]["series"]) == 3

    async def test_each_series_is_single_column(self):
        svc = self._sheets_service()
        await self._call(svc, "BAR", "A1:C5")
        spec = self._chart_spec(svc)
        for s in spec["basicChart"]["series"]:
            src = s["series"]["sourceRange"]["sources"][0]
            assert src["endColumnIndex"] - src["startColumnIndex"] == 1

    async def test_series_columns_are_sequential(self):
        svc = self._sheets_service()
        await self._call(svc, "AREA", "A1:C5")
        spec = self._chart_spec(svc)
        col_starts = [
            s["series"]["sourceRange"]["sources"][0]["startColumnIndex"]
            for s in spec["basicChart"]["series"]
        ]
        assert col_starts == [1, 2]

    @pytest.mark.parametrize("chart_type", ["COLUMN", "BAR", "LINE", "AREA", "SCATTER", "COMBO"])
    async def test_single_column_range_returns_error(self, chart_type):
        """PR #983 QA round 1: one column used to chart the column against itself."""
        svc = self._sheets_service()
        result = await self._call(svc, chart_type, "B1:B10")
        assert "error" in result
        assert "at least 2" in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called
        assert not svc.spreadsheets.return_value.get.called

    async def test_two_column_range_has_one_series(self):
        svc = self._sheets_service()
        result = await self._call(svc, "COMBO", "A1:B5")
        assert "error" not in result
        series = self._chart_spec(svc)["basicChart"]["series"]
        assert len(series) == 1
        assert series[0]["series"]["sourceRange"]["sources"][0]["startColumnIndex"] == 1

    async def test_histogram_single_column_succeeds(self):
        svc = self._sheets_service()
        result = await self._call(svc, "HISTOGRAM", "B2:B5")
        assert "error" not in result

    async def test_source_ranges_carry_only_their_own_column(self):
        svc = self._sheets_service()
        await self._call(svc, "COLUMN", "B2:D5")
        spec = self._chart_spec(svc)
        domain = spec["basicChart"]["domains"][0]["domain"]["sourceRange"]["sources"][0]
        assert domain == {
            "sheetId": 0,
            "startRowIndex": 1,
            "endRowIndex": 5,
            "startColumnIndex": 1,
            "endColumnIndex": 2,
        }

    # #954 — a range with no end column must error, not chart one column

    @pytest.mark.parametrize("data_range", ["B2:5", "1:5", "2:2"])
    async def test_range_without_end_column_returns_error_without_api_call(self, data_range):
        svc = self._sheets_service()
        result = await self._call(svc, "COLUMN", data_range)
        assert "error" in result
        assert data_range in result["error"]
        assert "end column" in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called
        # Cheap param check runs before the sheet-name lookup (#330 convention).
        assert not svc.spreadsheets.return_value.get.called

    async def test_column_only_range_succeeds(self):
        """'A:C' names its end column, so it isn't caught by the #954 check."""
        svc = self._sheets_service()
        result = await self._call(svc, "COLUMN", "A:C")
        assert "error" not in result
        spec = self._chart_spec(svc)
        assert len(spec["basicChart"]["series"]) == 2

    async def test_open_ended_row_range_succeeds(self):
        """'B2:D' has no end row but does name its end column."""
        svc = self._sheets_service()
        result = await self._call(svc, "LINE", "B2:D")
        assert "error" not in result
        spec = self._chart_spec(svc)
        assert len(spec["basicChart"]["series"]) == 2

    # BUG-2 — HISTOGRAM spec

    async def test_histogram_uses_histogram_chart_spec(self):
        """BUG-2: HISTOGRAM must emit histogramChart, not basicChart."""
        svc = self._sheets_service()
        await self._call(svc, "HISTOGRAM", "A1:A10")
        spec = self._chart_spec(svc)
        assert "histogramChart" in spec
        assert "basicChart" not in spec

    async def test_histogram_series_one_per_column(self):
        svc = self._sheets_service()
        await self._call(svc, "HISTOGRAM", "A1:B10")
        spec = self._chart_spec(svc)
        assert len(spec["histogramChart"]["series"]) == 2

    # PIE chart column splitting

    async def test_pie_domain_is_first_column(self):
        svc = self._sheets_service()
        await self._call(svc, "PIE", "A1:B5")
        spec = self._chart_spec(svc)
        src = spec["pieChart"]["domain"]["sourceRange"]["sources"][0]
        assert src["startColumnIndex"] == 0
        assert src["endColumnIndex"] == 1

    async def test_pie_series_is_second_column(self):
        svc = self._sheets_service()
        await self._call(svc, "PIE", "A1:B5")
        spec = self._chart_spec(svc)
        src = spec["pieChart"]["series"]["sourceRange"]["sources"][0]
        assert src["startColumnIndex"] == 1
        assert src["endColumnIndex"] == 2

    @pytest.mark.parametrize("data_range,num_cols", [("A1:D5", 4), ("A1:C5", 3), ("B1:B5", 1)])
    async def test_pie_without_exactly_two_columns_returns_error(self, data_range, num_cols):
        """PR #983 QA round 1: PIE used to chart column B and drop the rest silently."""
        svc = self._sheets_service()
        result = await self._call(svc, "PIE", data_range)
        assert "error" in result
        assert f"spans {num_cols} column(s)" in result["error"]
        assert "exactly 2" in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called

    # BUG-3 — BAR targetAxis

    async def test_bar_series_target_bottom_axis(self):
        """BUG-3: BAR charts have a horizontal value axis — series must target BOTTOM_AXIS."""
        svc = self._sheets_service()
        await self._call(svc, "BAR", "A1:C5")
        spec = self._chart_spec(svc)
        axes = [s["targetAxis"] for s in spec["basicChart"]["series"]]
        assert all(a == "BOTTOM_AXIS" for a in axes)

    async def test_non_bar_series_target_left_axis(self):
        svc = self._sheets_service()
        await self._call(svc, "COLUMN", "A1:C5")
        spec = self._chart_spec(svc)
        axes = [s["targetAxis"] for s in spec["basicChart"]["series"]]
        assert all(a == "LEFT_AXIS" for a in axes)

    # BUG-4 — COMBO per-series type

    async def test_combo_series_have_explicit_type(self):
        """BUG-4: COMBO requires a type on each series or the API returns 'No basic chart type specified'."""
        svc = self._sheets_service()
        await self._call(svc, "COMBO", "A1:D5")
        spec = self._chart_spec(svc)
        for s in spec["basicChart"]["series"]:
            assert "type" in s

    async def test_combo_last_series_is_line(self):
        svc = self._sheets_service()
        await self._call(svc, "COMBO", "A1:D5")
        spec = self._chart_spec(svc)
        series = spec["basicChart"]["series"]
        assert series[-1]["type"] == "LINE"
        assert all(s["type"] == "COLUMN" for s in series[:-1])

    # Enum validation (issue #330 — shared with update_borders via _enum_value_error)

    async def test_invalid_chart_type_returns_error_without_api_call(self):
        svc = self._sheets_service()
        result = await self._call(svc, "DONUT", "A1:D5")
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_lowercase_chart_type_is_normalized(self):
        svc = self._sheets_service()
        result = await self._call(svc, "column", "A1:D5")
        assert "error" not in result
        spec = self._chart_spec(svc)
        assert spec["basicChart"]["chartType"] == "COLUMN"
