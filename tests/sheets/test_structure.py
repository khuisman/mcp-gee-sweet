"""Tests for tools/sheets/structure.py (add_chart, copy_sheet, and related)."""

from itertools import groupby
from unittest.mock import AsyncMock, MagicMock

import pytest

from mcp_gee_sweet.cache import SheetInfo
from mcp_gee_sweet.deprecation import tool_deprecation
from mcp_gee_sweet.tools.sheets import structure as sheets_structure_module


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


_structure_tool, _structure_tools = _make_tool_registry()
sheets_structure_module.register(_structure_tool)


_MALFORMED_RANGES = [
    "A1:",
    "A:",
    "5:",
    ":5",
    ":B",
    ":B5",
    "1:B",
    "A:5",
    "A:B5",
    "ß1",
    "ﬀ1",
    "\u212a1",  # Kelvin sign, which Unicode case folding maps to "k"
    "A\u0661",
    "AAAA1",
    "A99999999999",
]

# Every tool that builds a GridRange through _resolve_grid_range, with the
# arguments it needs beyond spreadsheet_id/sheet/range to reach the range check.
_GRID_RANGE_TOOLS = {
    "sort_range": {},
    "merge_cells": {},
    "unmerge_cells": {},
    "format_cells": {"bold": True},
    "update_borders": {"top": {"style": "SOLID"}},
    "add_data_validation": {"condition_type": "NUMBER_GREATER", "values": ["0"]},
    "clear_data_validation": {},
}


class TestGridRangeToolsRejectMalformedRange:
    """A malformed range is rejected before any API call: no write, and no
    spreadsheets().get() for the sheet ID on a cold cache (#955)."""

    @pytest.mark.parametrize("tool_name", sorted(_GRID_RANGE_TOOLS))
    @pytest.mark.parametrize("range_str", _MALFORMED_RANGES)
    async def test_malformed_range_makes_no_api_call(self, tool_name, range_str):
        svc = MagicMock()
        result = await _structure_tools[tool_name](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range=range_str,
            ctx=_make_ctx(sheets_service=svc, cache=None),
            **_GRID_RANGE_TOOLS[tool_name],
        )
        assert "Invalid A1 notation" in result["error"]
        svc.spreadsheets.return_value.get.assert_not_called()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    @pytest.mark.parametrize("tool_name", sorted(_GRID_RANGE_TOOLS))
    async def test_valid_range_sends_grid_range_with_resolved_sheet_id(self, tool_name):
        # The range is parsed before the sheet lookup, so sheetId is filled in
        # afterward; this pins that every tool still sends it.
        svc = MagicMock()
        svc.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": 42}}]
        }
        svc.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        await _structure_tools[tool_name](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="B2:D5",
            ctx=_make_ctx(sheets_service=svc, cache=None),
            **_GRID_RANGE_TOOLS[tool_name],
        )
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        (request,) = body["requests"]
        (params,) = request.values()
        assert params["range"] == {
            "sheetId": 42,
            "startRowIndex": 1,
            "endRowIndex": 5,
            "startColumnIndex": 1,
            "endColumnIndex": 4,
        }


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
        return await _structure_tools["add_chart"](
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


class TestCopySheet:
    """copy_sheet into another spreadsheet: copyTo, then one updateSheetProperties
    when new_name or insert_index asks for something copyTo didn't give (#1526)."""

    def _mock_sheets(self, copy_result):
        mock = MagicMock()
        (
            mock.spreadsheets.return_value.sheets.return_value.copyTo.return_value.execute.return_value
        ) = copy_result
        return mock

    def _cache_with_sheet(self, title="Sheet1", sheet_id=0):
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title=title, sheet_id=sheet_id)]
        return cache

    def _update(self, mock_sheets):
        call = mock_sheets.spreadsheets.return_value.batchUpdate.call_args
        (request,) = call.kwargs["body"]["requests"]
        return call.kwargs["spreadsheetId"], request["updateSheetProperties"]

    async def _copy(self, mock_sheets, cache=None, **kwargs):
        ctx = _make_ctx(sheets_service=mock_sheets, cache=cache or self._cache_with_sheet())
        args = {"spreadsheet_id": "src", "sheet": "Sheet1", "destination_spreadsheet_id": "dst"}
        return await _structure_tools["copy_sheet"](ctx=ctx, **{**args, **kwargs})

    async def test_copies_into_destination_with_copy_to(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        await self._copy(mock_sheets, cache=self._cache_with_sheet(sheet_id=7))
        copy_to = mock_sheets.spreadsheets.return_value.sheets.return_value.copyTo
        assert copy_to.call_args.kwargs == {
            "spreadsheetId": "src",
            "sheetId": 7,
            "body": {"destinationSpreadsheetId": "dst"},
        }
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called

    async def test_rename_triggered_when_title_absent_from_response(self):
        """The old guard `if 'title' in copy_result` would silently skip this case."""
        mock_sheets = self._mock_sheets({"sheetId": 42})  # no "title" key
        await self._copy(mock_sheets, new_name="My Sheet")
        spreadsheet_id, update = self._update(mock_sheets)
        assert spreadsheet_id == "dst"
        assert update == {"properties": {"sheetId": 42, "title": "My Sheet"}, "fields": "title"}

    async def test_rename_triggered_when_title_differs(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1"})
        await self._copy(mock_sheets, new_name="Renamed")
        assert self._update(mock_sheets)[1]["properties"]["title"] == "Renamed"

    async def test_rename_skipped_when_title_already_matches(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Target Name"})
        await self._copy(mock_sheets, new_name="Target Name")
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called

    async def test_no_new_name_keeps_googles_name(self):
        """dst_sheet was required; with new_name optional, a call naming neither
        keeps copyTo's "Copy of" name instead of failing validation."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets)
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called
        assert result == {
            "sheetId": 42,
            "title": "Copy of Sheet1",
            "index": 3,
            "spreadsheetId": "dst",
        }

    async def test_insert_index_moves_the_copy(self):
        """copyTo always appends, so a position takes an updateSheetProperties."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets, insert_index=0)
        assert self._update(mock_sheets)[1] == {
            "properties": {"sheetId": 42, "index": 0},
            "fields": "index",
        }
        assert result["index"] == 0

    async def test_insert_index_already_matching_sends_no_update(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        await self._copy(mock_sheets, insert_index=3)
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called

    async def test_rename_and_move_share_one_request(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets, new_name="Q3", insert_index=1)
        assert self._update(mock_sheets)[1] == {
            "properties": {"sheetId": 42, "title": "Q3", "index": 1},
            "fields": "title,index",
        }
        assert result == {"sheetId": 42, "title": "Q3", "index": 1, "spreadsheetId": "dst"}

    async def test_negative_insert_index_copies_nothing(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets, insert_index=-1)
        assert result == {"error": "insert_index must be non-negative, got -1"}
        copy_to = mock_sheets.spreadsheets.return_value.sheets.return_value.copyTo
        assert not copy_to.called
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_source_sheet_not_found(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1"})
        result = await self._copy(
            mock_sheets, cache=self._cache_with_sheet(title="Other"), sheet="Missing"
        )
        assert result == {"error": "Sheet 'Missing' not found"}
        copy_to = mock_sheets.spreadsheets.return_value.sheets.return_value.copyTo
        assert not copy_to.called

    async def test_marks_destination_dirty(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1"})
        cache = self._cache_with_sheet()
        await self._copy(mock_sheets, cache=cache)
        cache.mark_dirty.assert_called_with("dst")

    @pytest.mark.parametrize("insert_index", [3, 4, 9])
    async def test_insert_index_at_or_past_the_end_keeps_the_copy_last(self, insert_index):
        """copyTo appends, and a move past the end gets "The new sheet index is too
        high" after the copy has landed (PR #1544 QA round 1), so the copy stays
        last, as duplicateSheet clamps one past its end, and the result says so."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets, insert_index=insert_index)
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called
        assert result["index"] == 3

    async def test_insert_index_past_the_end_still_renames(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        result = await self._copy(mock_sheets, new_name="Q3", insert_index=9)
        assert self._update(mock_sheets)[1] == {
            "properties": {"sheetId": 42, "title": "Q3"},
            "fields": "title",
        }
        assert result == {"sheetId": 42, "title": "Q3", "index": 3, "spreadsheetId": "dst"}

    @pytest.mark.parametrize("new_name", ["Sales Q", "sales q", "SALES Q"])
    async def test_new_name_taken_in_destination_copies_nothing(self, new_name):
        """Sheets refuses a tab name another tab has, ignoring case (checked live),
        and the refusal would come after the copy landed (PR #1544 QA round 1)."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        cache = MagicMock()
        cache.get_sheets.side_effect = lambda spreadsheet_id, **_: {
            "src": [SheetInfo(title="Sheet1", sheet_id=0)],
            "dst": [SheetInfo(title="Sales Q", sheet_id=5)],
        }[spreadsheet_id]
        result = await self._copy(mock_sheets, cache=cache, new_name=new_name)
        assert result == {
            "error": f"The destination spreadsheet already has a sheet named '{new_name}' "
            "(names are compared ignoring case)"
        }
        copy_to = mock_sheets.spreadsheets.return_value.sheets.return_value.copyTo
        assert not copy_to.called
        assert not mock_sheets.spreadsheets.return_value.batchUpdate.called

    async def test_new_name_differing_only_in_surrounding_spaces_is_free(self):
        """A trailing space makes a different tab name to Sheets (checked live)."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title="Sales Q", sheet_id=5)]
        result = await self._copy(mock_sheets, cache=cache, sheet="Sales Q", new_name="Sales Q ")
        assert result["title"] == "Sales Q "

    async def test_failed_update_deletes_the_copy_and_raises(self):
        """A rename or move refused anyway (a tab added since the check) leaves no
        orphan copy behind (PR #1544 QA round 1)."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        batch = mock_sheets.spreadsheets.return_value.batchUpdate
        calls = []

        def execute(**_):
            body = batch.call_args.kwargs["body"]
            calls.append(body["requests"][0])
            if "updateSheetProperties" in body["requests"][0]:
                raise RuntimeError("A sheet with the name already exists")
            return {}

        batch.return_value.execute.side_effect = execute
        with pytest.raises(RuntimeError, match="already exists"):
            await self._copy(mock_sheets, new_name="Q3")
        assert calls[1] == {"deleteSheet": {"sheetId": 42}}
        assert batch.call_args.kwargs["spreadsheetId"] == "dst"

    async def test_failed_delete_still_raises_the_update_error(self):
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1", "index": 3})
        batch = mock_sheets.spreadsheets.return_value.batchUpdate
        errors = iter([RuntimeError("rename refused"), RuntimeError("delete refused")])

        def execute(**_):
            raise next(errors)

        batch.return_value.execute.side_effect = execute
        with pytest.raises(RuntimeError, match="rename refused"):
            await self._copy(mock_sheets, new_name="Q3")

    async def test_source_as_destination_copies_in_place(self):
        """The source's own ID as destination is a copy in place: duplicateSheet,
        right after the source, not copyTo's append (PR #1544 QA round 1)."""
        mock_sheets = self._mock_sheets({"sheetId": 42, "title": "Copy of Sheet1"})
        mock_sheets.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": 0, "index": 2}}]
        }
        mock_sheets.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [
                {"duplicateSheet": {"properties": {"sheetId": 9, "title": "Copy", "index": 3}}}
            ]
        }
        result = await self._copy(mock_sheets, destination_spreadsheet_id="src")
        copy_to = mock_sheets.spreadsheets.return_value.sheets.return_value.copyTo
        assert not copy_to.called
        body = mock_sheets.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        assert body["requests"][0]["duplicateSheet"]["insertSheetIndex"] == 3
        assert result == {"sheetId": 9, "title": "Copy", "index": 3, "spreadsheetId": "src"}


class TestCopySheetRenamedParams:
    """copy_sheet's src_/dst_ parameters keep working for one release (#1526)."""

    def _ctx(self):
        mock = MagicMock()
        (
            mock.spreadsheets.return_value.sheets.return_value.copyTo.return_value.execute.return_value
        ) = {"sheetId": 42, "title": "Copy of Sheet1", "index": 3}
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title="Sheet1", sheet_id=0)]
        return _make_ctx(sheets_service=mock, cache=cache), mock

    async def test_old_names_copy_and_rename_with_a_warning(self):
        ctx, mock = self._ctx()
        result = await _structure_tools["copy_sheet"](
            src_spreadsheet="src",
            src_sheet="Sheet1",
            dst_spreadsheet="dst",
            dst_sheet="Renamed",
            ctx=ctx,
        )
        copy_to = mock.spreadsheets.return_value.sheets.return_value.copyTo
        assert copy_to.call_args.kwargs["body"] == {"destinationSpreadsheetId": "dst"}
        assert result["title"] == "Renamed"
        assert result["spreadsheetId"] == "dst"
        assert result["deprecation_warnings"] == [
            f"`{old}` is deprecated: use `{new}`. `{old}` is removed in the next feature release."
            for old, new in (
                ("src_spreadsheet", "spreadsheet_id"),
                ("src_sheet", "sheet"),
                ("dst_spreadsheet", "destination_spreadsheet_id"),
                ("dst_sheet", "new_name"),
            )
        ]

    async def test_new_names_carry_no_warning(self):
        ctx, _ = self._ctx()
        result = await _structure_tools["copy_sheet"](
            spreadsheet_id="src", sheet="Sheet1", destination_spreadsheet_id="dst", ctx=ctx
        )
        assert "deprecation_warnings" not in result

    def test_signature_publishes_old_names_as_optional(self):
        import inspect

        params = inspect.signature(_structure_tools["copy_sheet"]).parameters
        for old in ("src_spreadsheet", "src_sheet", "dst_spreadsheet", "dst_sheet"):
            assert params[old].default is None


class TestCopySheetInPlace:
    """copy_sheet with no destination is duplicateSheet, the request the deprecated
    duplicate_sheet sends; both tools run every test here (#1526)."""

    _TOOLS = ("copy_sheet", "duplicate_sheet")

    def _sheets_service(self, sheet_id=0, source_index=0, reply_props=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [
                {"properties": {"title": "Sheet1", "sheetId": sheet_id, "index": source_index}}
            ]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [
                {
                    "duplicateSheet": {
                        "properties": reply_props
                        or {"sheetId": 99, "title": "Copy of Sheet1", "index": 1}
                    }
                }
            ]
        }
        return mock

    def _cache_with_sheet(self, title="Sheet1", sheet_id=0):
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title=title, sheet_id=sheet_id)]
        return cache

    def _request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["duplicateSheet"]

    async def _call(self, name, svc, cache=None, **kwargs):
        ctx = _make_ctx(sheets_service=svc, cache=cache or self._cache_with_sheet(sheet_id=7))
        args = {"spreadsheet_id": "ss1", "sheet": "Sheet1"}
        return await _structure_tools[name](ctx=ctx, **{**args, **kwargs})

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_sends_duplicate_sheet_request_with_source_id(self, name):
        svc = self._sheets_service(sheet_id=7, source_index=0)
        await self._call(name, svc)
        assert self._request(svc)["sourceSheetId"] == 7
        assert not svc.spreadsheets.return_value.sheets.return_value.copyTo.called

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_new_name_included_when_given(self, name):
        svc = self._sheets_service(sheet_id=7)
        await self._call(name, svc, new_name="My Copy")
        assert self._request(svc)["newSheetName"] == "My Copy"

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_insert_index_included_when_given(self, name):
        svc = self._sheets_service(sheet_id=7)
        await self._call(name, svc, insert_index=3)
        assert self._request(svc)["insertSheetIndex"] == 3

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_explicit_insert_index_skips_source_index_lookup(self, name):
        """When the caller supplies insert_index, no extra API call is needed to
        compute a default — the direct spreadsheets().get() (used only for that
        lookup) must not be invoked."""
        svc = self._sheets_service(sheet_id=7)
        await self._call(name, svc, insert_index=3)
        assert not svc.spreadsheets.return_value.get.called

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_negative_insert_index_copies_nothing(self, name):
        svc = self._sheets_service(sheet_id=7)
        result = await self._call(name, svc, insert_index=-2)
        assert result == {"error": "insert_index must be non-negative, got -2"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_new_name_omitted_when_not_given(self, name):
        svc = self._sheets_service(sheet_id=7)
        await self._call(name, svc)
        assert "newSheetName" not in self._request(svc)

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_insert_index_defaults_to_immediately_after_source(self, name):
        """Matches Sheets' native UI 'Duplicate' behavior: the copy lands right
        after the source tab. The Sheets API's own default (observed via live
        QA) is index 0 regardless of source position, so this must be computed
        and passed explicitly rather than relying on the API's default."""
        svc = self._sheets_service(sheet_id=7, source_index=2)
        await self._call(name, svc)
        assert self._request(svc)["insertSheetIndex"] == 3

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_insert_index_omitted_when_source_index_lookup_fails(self, name):
        svc = self._sheets_service(sheet_id=7)
        svc.spreadsheets.return_value.get.return_value.execute.return_value = {"sheets": []}
        await self._call(name, svc)
        assert "insertSheetIndex" not in self._request(svc)

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_returns_new_sheet_info(self, name):
        svc = self._sheets_service(
            sheet_id=7, reply_props={"sheetId": 99, "title": "Copy of Sheet1", "index": 2}
        )
        result = await self._call(name, svc)
        assert result == {
            "sheetId": 99,
            "title": "Copy of Sheet1",
            "index": 2,
            "spreadsheetId": "ss1",
        }

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_returns_error_when_source_sheet_not_found(self, name):
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(title="Other", sheet_id=7)
        result = await self._call(name, svc, cache=cache, sheet="Missing")
        assert result == {"error": "Sheet 'Missing' not found"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_marks_cache_dirty_on_success(self, name):
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(sheet_id=7)
        await self._call(name, svc, cache=cache)
        cache.mark_dirty.assert_called_with("ss1")

    @pytest.mark.parametrize("name", _TOOLS)
    async def test_forwards_drive_service_to_get_sheet_id(self, name, monkeypatch):
        """Regression: this call site omitted drive_service, reintroducing the
        cache-poisoning bug fixed in #284 (modified_time silently disabled for
        all subsequent readers of the spreadsheet)."""
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(sheet_id=7)
        drive_svc = MagicMock()
        ctx = _make_ctx(sheets_service=svc, cache=cache, drive_service=drive_svc)
        mock_get_sheet_id = AsyncMock(return_value=7)
        monkeypatch.setattr(sheets_structure_module, "_get_sheet_id", mock_get_sheet_id)
        await _structure_tools[name](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        mock_get_sheet_id.assert_called_once_with(svc, "ss1", "Sheet1", cache, drive_svc)

    def test_duplicate_sheet_is_deprecated_for_copy_sheet(self):
        deprecation = tool_deprecation(_structure_tools["duplicate_sheet"])
        assert deprecation is not None
        assert deprecation.use == "`copy_sheet` with no `destination_spreadsheet_id`"
        assert _structure_tools["duplicate_sheet"].__doc__.startswith(
            "Deprecated: use `copy_sheet`"
        )

    def test_copy_sheet_is_not_deprecated(self):
        assert tool_deprecation(_structure_tools["copy_sheet"]) is None


class TestRenameSheet:
    def _mock_sheets(self):
        return MagicMock()

    def _cache_with_sheet(self, title="Sheet1", sheet_id=0):
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title=title, sheet_id=sheet_id)]
        return cache

    def _request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateSheetProperties"]

    async def test_sends_rename_request_with_resolved_sheet_id(self):
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(sheet_id=7)
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        await _structure_tools["rename_sheet"](
            spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx
        )
        req = self._request(svc)
        assert req["properties"] == {"sheetId": 7, "title": "Renamed"}
        assert req["fields"] == "title"

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(title="Other")
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        result = await _structure_tools["rename_sheet"](
            spreadsheet="ss1", sheet="Missing", new_name="Renamed", ctx=ctx
        )
        assert result == {"error": "Sheet 'Missing' not found"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_marks_cache_dirty_on_success(self):
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(sheet_id=7)
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        await _structure_tools["rename_sheet"](
            spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx
        )
        cache.mark_dirty.assert_called_with("ss1")

    async def test_forwards_drive_service_to_get_sheet_id(self, monkeypatch):
        """Regression: a call site omitting drive_service reintroduces the
        cache-poisoning bug fixed in #284 (modified_time silently disabled for
        all subsequent readers of the spreadsheet) — see the sibling test on
        TestCopySheetInPlace and TestGetSheetIdCallSitesForwardDriveService's
        static guard below."""
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(sheet_id=7)
        drive_svc = MagicMock()
        ctx = _make_ctx(sheets_service=svc, cache=cache, drive_service=drive_svc)
        mock_get_sheet_id = AsyncMock(return_value=7)
        monkeypatch.setattr(sheets_structure_module, "_get_sheet_id", mock_get_sheet_id)
        await _structure_tools["rename_sheet"](
            spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx
        )
        mock_get_sheet_id.assert_called_once_with(svc, "ss1", "Sheet1", cache, drive_svc)


class TestGetSheetIdCallSitesForwardDriveService:
    """Static regression guard: every _get_sheet_id() call in structure.py must
    forward drive_service as its 5th argument.

    PR #284 fixed cache poisoning caused by a missing drive_service (it silently
    disables modifiedTime staleness checks for all readers of that spreadsheet).
    duplicate_sheet reintroduced the bug by omitting the argument (caught in
    review of PR #286) — this scans all call sites so a future tool can't drop
    it again without a test failing.
    """

    async def test_all_call_sites_pass_drive_service(self):
        import inspect
        import re

        source = inspect.getsource(sheets_structure_module)
        calls = re.findall(r"_get_sheet_id\(([^)]*)\)", source)
        assert len(calls) >= 12, (
            f"expected at least 12 _get_sheet_id call sites, found {len(calls)}"
        )
        for call_args in calls:
            assert "drive_service" in call_args, (
                f"_get_sheet_id call missing drive_service: {call_args}"
            )


class TestAddRows:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_range(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["insertDimension"]["range"]

    async def test_default_start_is_zero(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_rows"](spreadsheet_id="ss1", sheet="Sheet1", count=3, ctx=ctx)
        r = self._dimension_range(svc)
        assert r["startIndex"] == 0
        assert r["endIndex"] == 3
        assert r["dimension"] == "ROWS"

    async def test_explicit_start_row_used(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", count=2, start_row=5, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 5
        assert r["endIndex"] == 7

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_rows"](
            spreadsheet_id="ss1", sheet="Missing", count=1, ctx=ctx
        )
        assert "error" in result

    async def test_zero_count_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", count=0, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_count_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", count=-2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", count=1, start_row=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestAddColumns:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_range(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["insertDimension"]["range"]

    async def test_default_start_is_zero(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", count=3, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 0
        assert r["endIndex"] == 3
        assert r["dimension"] == "COLUMNS"

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_columns"](
            spreadsheet_id="ss1", sheet="Missing", count=1, ctx=ctx
        )
        assert "error" in result

    async def test_zero_count_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", count=0, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_count_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", count=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", count=1, start_column=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestDeleteSheet:
    def _sheets_service(self, sheet_id=7):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _cache_with_sheet(self, title="Sheet1", sheet_id=7):
        cache = MagicMock()
        cache.get_sheets.return_value = [SheetInfo(title=title, sheet_id=sheet_id)]
        return cache

    async def test_sends_delete_sheet_request(self):
        svc = self._sheets_service(sheet_id=7)
        ctx = _make_ctx(sheets_service=svc, cache=self._cache_with_sheet(sheet_id=7))
        await _structure_tools["delete_sheet"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        assert body["requests"][0] == {"deleteSheet": {"sheetId": 7}}

    async def test_marks_cache_dirty_on_success(self):
        svc = self._sheets_service()
        cache = self._cache_with_sheet()
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        await _structure_tools["delete_sheet"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        cache.mark_dirty.assert_called_with("ss1")

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_sheet"](
            spreadsheet_id="ss1", sheet="Missing", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestDeleteRows:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_range(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["deleteDimension"]["range"]

    async def test_single_row_end_index_is_start_plus_one(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["delete_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=3, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 3
        assert r["endIndex"] == 4
        assert r["dimension"] == "ROWS"

    async def test_range_of_rows_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["delete_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=2, end_row=5, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 2
        assert r["endIndex"] == 6  # end_row=5 inclusive → exclusive index 6

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_rows"](
            spreadsheet_id="ss1", sheet="Missing", start_row=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_row_before_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=5, end_row=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestDeleteColumns:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_range(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["deleteDimension"]["range"]

    async def test_single_column_end_index_is_start_plus_one(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["delete_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 0
        assert r["endIndex"] == 1
        assert r["dimension"] == "COLUMNS"

    async def test_range_of_columns_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["delete_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=1, end_column=3, ctx=ctx
        )
        r = self._dimension_range(svc)
        assert r["startIndex"] == 1
        assert r["endIndex"] == 4  # end_column=3 inclusive → exclusive index 4

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_columns"](
            spreadsheet_id="ss1", sheet="Missing", start_column=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_column_before_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=5, end_column=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["delete_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestHideRows:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateDimensionProperties"]

    async def test_single_row_end_index_is_start_plus_one(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["hide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=3, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 3
        assert req["range"]["endIndex"] == 4
        assert req["range"]["dimension"] == "ROWS"
        assert req["properties"] == {"hiddenByUser": True}
        assert req["fields"] == "hiddenByUser"

    async def test_range_of_rows_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["hide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=2, end_row=5, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 2
        assert req["range"]["endIndex"] == 6  # end_row=5 inclusive → exclusive index 6

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_rows"](
            spreadsheet_id="ss1", sheet="Missing", start_row=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_row_before_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=5, end_row=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestUnhideRows:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateDimensionProperties"]

    async def test_single_row_sets_hidden_false(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["unhide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=3, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 3
        assert req["range"]["endIndex"] == 4
        assert req["range"]["dimension"] == "ROWS"
        assert req["properties"] == {"hiddenByUser": False}

    async def test_range_of_rows_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["unhide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=2, end_row=5, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 2
        assert req["range"]["endIndex"] == 6

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_rows"](
            spreadsheet_id="ss1", sheet="Missing", start_row=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_row_before_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=5, end_row=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestHideColumns:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateDimensionProperties"]

    async def test_single_column_end_index_is_start_plus_one(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["hide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 0
        assert req["range"]["endIndex"] == 1
        assert req["range"]["dimension"] == "COLUMNS"
        assert req["properties"] == {"hiddenByUser": True}

    async def test_range_of_columns_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["hide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=1, end_column=3, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 1
        assert req["range"]["endIndex"] == 4  # end_column=3 inclusive → exclusive index 4

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_columns"](
            spreadsheet_id="ss1", sheet="Missing", start_column=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_column_before_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=5, end_column=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["hide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestUnhideColumns:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _dimension_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateDimensionProperties"]

    async def test_single_column_sets_hidden_false(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["unhide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 0
        assert req["range"]["endIndex"] == 1
        assert req["range"]["dimension"] == "COLUMNS"
        assert req["properties"] == {"hiddenByUser": False}

    async def test_range_of_columns_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["unhide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=1, end_column=3, ctx=ctx
        )
        req = self._dimension_request(svc)
        assert req["range"]["startIndex"] == 1
        assert req["range"]["endIndex"] == 4

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_columns"](
            spreadsheet_id="ss1", sheet="Missing", start_column=0, ctx=ctx
        )
        assert "error" in result

    async def test_end_column_before_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=5, end_column=2, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unhide_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=-1, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestResizeRows:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]

    async def test_pixel_size_sets_updateDimensionProperties(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=3, pixel_size=50, ctx=ctx
        )
        req = self._request(svc)["updateDimensionProperties"]
        assert req["range"]["startIndex"] == 3
        assert req["range"]["endIndex"] == 4
        assert req["range"]["dimension"] == "ROWS"
        assert req["properties"] == {"pixelSize": 50}
        assert req["fields"] == "pixelSize"

    async def test_range_of_rows_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=2, end_row=5, pixel_size=30, ctx=ctx
        )
        req = self._request(svc)["updateDimensionProperties"]
        assert req["range"]["startIndex"] == 2
        assert req["range"]["endIndex"] == 6  # end_row=5 inclusive → exclusive index 6

    async def test_auto_resize_sets_autoResizeDimensions(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=3, auto_resize=True, ctx=ctx
        )
        req = self._request(svc)["autoResizeDimensions"]
        assert req["dimensions"]["startIndex"] == 3
        assert req["dimensions"]["endIndex"] == 4
        assert req["dimensions"]["dimension"] == "ROWS"

    async def test_returns_error_when_neither_option_given(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=0, ctx=ctx
        )
        assert "error" in result

    async def test_returns_error_when_both_options_given(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            start_row=0,
            pixel_size=50,
            auto_resize=True,
            ctx=ctx,
        )
        assert "error" in result

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Missing", start_row=0, pixel_size=50, ctx=ctx
        )
        assert "error" in result

    async def test_bad_sheet_name_reported_before_missing_params(self):
        # Sheet lookup must be checked before the pixel_size/auto_resize mutual
        # exclusivity check, matching format_cells' sheet-first ordering — a bad
        # sheet name should surface its own error, not mask it behind a params error.
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Missing", start_row=0, ctx=ctx
        )
        assert "not found" in result["error"]

    async def test_non_positive_pixel_size_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=0, pixel_size=0, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_end_row_before_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=5, end_row=2, pixel_size=50, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_row_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_rows"](
            spreadsheet_id="ss1", sheet="Sheet1", start_row=-1, pixel_size=50, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestResizeColumns:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]

    async def test_pixel_size_sets_updateDimensionProperties(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, pixel_size=120, ctx=ctx
        )
        req = self._request(svc)["updateDimensionProperties"]
        assert req["range"]["startIndex"] == 0
        assert req["range"]["endIndex"] == 1
        assert req["range"]["dimension"] == "COLUMNS"
        assert req["properties"] == {"pixelSize": 120}
        assert req["fields"] == "pixelSize"

    async def test_range_of_columns_end_index_is_inclusive(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_columns"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            start_column=1,
            end_column=3,
            pixel_size=80,
            ctx=ctx,
        )
        req = self._request(svc)["updateDimensionProperties"]
        assert req["range"]["startIndex"] == 1
        assert req["range"]["endIndex"] == 4  # end_column=3 inclusive → exclusive index 4

    async def test_auto_resize_sets_autoResizeDimensions(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, auto_resize=True, ctx=ctx
        )
        req = self._request(svc)["autoResizeDimensions"]
        assert req["dimensions"]["startIndex"] == 0
        assert req["dimensions"]["endIndex"] == 1
        assert req["dimensions"]["dimension"] == "COLUMNS"

    async def test_returns_error_when_neither_option_given(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, ctx=ctx
        )
        assert "error" in result

    async def test_returns_error_when_both_options_given(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            start_column=0,
            pixel_size=80,
            auto_resize=True,
            ctx=ctx,
        )
        assert "error" in result

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Missing", start_column=0, pixel_size=80, ctx=ctx
        )
        assert "error" in result

    async def test_bad_sheet_name_reported_before_missing_params(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Missing", start_column=0, ctx=ctx
        )
        assert "not found" in result["error"]

    async def test_non_positive_pixel_size_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=0, pixel_size=-5, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_end_column_before_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            start_column=5,
            end_column=2,
            pixel_size=80,
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_negative_start_column_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["resize_columns"](
            spreadsheet_id="ss1", sheet="Sheet1", start_column=-1, pixel_size=80, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestFormatCells:
    @pytest.mark.parametrize("range_str", [":", "A1\n"])
    async def test_malformed_range_does_not_format_any_cells(self, range_str):
        svc = self._sheets_service()
        result = await _structure_tools["format_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range=range_str,
            bold=True,
            ctx=_make_ctx(sheets_service=svc, cache=None),
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _repeat_cell_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["repeatCell"]

    async def test_bold_sets_text_format_and_field(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:B2", bold=True, ctx=ctx
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["textFormat"]["bold"] is True
        assert rc["fields"] == "userEnteredFormat.textFormat.bold"

    @pytest.mark.parametrize(
        ("param", "value", "key"),
        [
            ("bold", False, "bold"),
            ("italic", True, "italic"),
            ("strikethrough", True, "strikethrough"),
            ("font_size", 14, "fontSize"),
            ("font_color", {"red": 1.0}, "foregroundColor"),
        ],
    )
    async def test_text_option_names_only_its_own_property(self, param, value, key):
        # A mask of the whole textFormat replaced it, clearing every text
        # property the call didn't set (#1766).
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx, **{param: value}
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["textFormat"] == {key: value}
        assert rc["fields"] == f"userEnteredFormat.textFormat.{key}"

    async def test_several_text_options_name_each_property(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            italic=True,
            font_size=14,
            font_color={"red": 1.0},
            ctx=ctx,
        )
        rc = self._repeat_cell_request(svc)
        assert rc["fields"].split(",") == [
            "userEnteredFormat.textFormat.italic",
            "userEnteredFormat.textFormat.fontSize",
            "userEnteredFormat.textFormat.foregroundColor",
        ]

    async def test_background_color_sets_field(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        color = {"red": 1.0, "green": 0.0, "blue": 0.0}
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", background_color=color, ctx=ctx
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["backgroundColor"] == color
        assert "userEnteredFormat.backgroundColor" in rc["fields"]

    async def test_horizontal_alignment_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", horizontal_alignment="center", ctx=ctx
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["horizontalAlignment"] == "CENTER"

    async def test_number_format_type_and_pattern(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:A10",
            number_format_type="number",
            number_format_pattern="#,##0.00",
            ctx=ctx,
        )
        rc = self._repeat_cell_request(svc)
        nf = rc["cell"]["userEnteredFormat"]["numberFormat"]
        assert nf["type"] == "NUMBER"
        assert nf["pattern"] == "#,##0.00"

    async def test_no_params_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", bold=True, ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", bold=True, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_multiple_format_params_produce_multiple_fields(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["format_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            bold=True,
            background_color={"red": 0.5},
            horizontal_alignment="LEFT",
            ctx=ctx,
        )
        rc = self._repeat_cell_request(svc)
        assert rc["fields"].split(",") == [
            "userEnteredFormat.textFormat.bold",
            "userEnteredFormat.backgroundColor",
            "userEnteredFormat.horizontalAlignment",
        ]


class TestUpdateBorders:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _update_borders_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateBorders"]

    async def test_top_border_sets_style_and_range(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_borders"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D5",
            top={"style": "SOLID"},
            ctx=ctx,
        )
        req = self._update_borders_request(svc)
        assert req["top"]["style"] == "SOLID"
        assert req["range"] == {
            "sheetId": 0,
            "startRowIndex": 0,
            "startColumnIndex": 0,
            "endRowIndex": 5,
            "endColumnIndex": 4,
        }

    async def test_color_and_width_included_when_present(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        color = {"red": 1.0, "green": 0.0, "blue": 0.0}
        await _structure_tools["update_borders"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            bottom={"style": "DASHED", "color": color, "width": 2},
            ctx=ctx,
        )
        req = self._update_borders_request(svc)
        assert req["bottom"] == {"style": "DASHED", "color": color, "width": 2}

    async def test_style_is_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", left={"style": "solid"}, ctx=ctx
        )
        req = self._update_borders_request(svc)
        assert req["left"]["style"] == "SOLID"

    async def test_multiple_edges_produce_multiple_keys(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_borders"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:C3",
            top={"style": "SOLID"},
            bottom={"style": "SOLID"},
            inner_horizontal={"style": "DOTTED"},
            inner_vertical={"style": "DOTTED"},
            ctx=ctx,
        )
        req = self._update_borders_request(svc)
        assert "top" in req
        assert "bottom" in req
        assert "innerHorizontal" in req
        assert "innerVertical" in req
        assert "left" not in req
        assert "right" not in req

    async def test_none_style_clears_border(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", right={"style": "NONE"}, ctx=ctx
        )
        req = self._update_borders_request(svc)
        assert req["right"]["style"] == "NONE"

    async def test_no_params_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_missing_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"color": {"red": 1.0}}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_invalid_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"style": "SQUIGGLY"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_non_string_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        for bad_style in (5, None):
            result = await _structure_tools["update_borders"](
                spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"style": bad_style}, ctx=ctx
            )
            assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", top={"style": "SOLID"}, ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", top={"style": "SOLID"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_validation_runs_before_sheet_lookup(self):
        # A bad style paired with a bad sheet name should surface the (cheap,
        # local) validation error without ever paying for the sheet-name
        # lookup — matching add_chart/resize_rows/resize_columns' own
        # cheap-params-first ordering (issue #330).
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_borders"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", top={"style": "SQUIGGLY"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.get.called
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestAddDataValidation:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _set_data_validation_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["setDataValidation"]

    async def test_one_of_list_sets_condition_and_values(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A2:A100",
            condition_type="one_of_list",
            values=["Yes", "No", "Maybe"],
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        rule = req["rule"]
        assert rule["condition"]["type"] == "ONE_OF_LIST"
        assert rule["condition"]["values"] == [
            {"userEnteredValue": "Yes"},
            {"userEnteredValue": "No"},
            {"userEnteredValue": "Maybe"},
        ]
        assert rule["strict"] is True
        assert rule["showCustomUi"] is True

    async def test_boolean_without_values_omits_condition_values(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="B2:B10",
            condition_type="boolean",
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["condition"] == {"type": "BOOLEAN"}

    async def test_custom_formula_passes_formula_string_through(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="C2:C10",
            condition_type="custom_formula",
            values=["=C2>0"],
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["condition"]["values"] == [{"userEnteredValue": "=C2>0"}]

    async def test_one_of_range_auto_prepends_equals_when_missing(self):
        """PR #361 review (TC-S99): the real Sheets API rejects ONE_OF_RANGE's
        userEnteredValue without a leading '=' (400 error, live-confirmed) — a
        bare range reference like "Sheet2!A:A" must be auto-corrected rather
        than passed through as documented, which always failed."""
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A2:A100",
            condition_type="one_of_range",
            values=["Sheet2!A:A"],
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["condition"]["values"] == [{"userEnteredValue": "=Sheet2!A:A"}]

    async def test_one_of_range_does_not_double_prepend_equals(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A2:A100",
            condition_type="one_of_range",
            values=["=Sheet2!A:A"],
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["condition"]["values"] == [{"userEnteredValue": "=Sheet2!A:A"}]

    async def test_strict_false_and_show_custom_ui_false_pass_through(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="NUMBER_GREATER",
            values=["0"],
            strict=False,
            show_custom_ui=False,
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["strict"] is False
        assert req["rule"]["showCustomUi"] is False

    async def test_input_message_included_when_provided(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="DATE_IS_VALID",
            input_message="This field is required",
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["rule"]["inputMessage"] == "This field is required"

    async def test_range_maps_to_grid_range_indices(self):
        svc = self._sheets_service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="B2:C5",
            condition_type="DATE_IS_VALID",
            ctx=ctx,
        )
        req = self._set_data_validation_request(svc)
        assert req["range"] == {
            "sheetId": 42,
            "startRowIndex": 1,
            "startColumnIndex": 1,
            "endRowIndex": 5,
            "endColumnIndex": 3,
        }

    async def test_invalid_condition_type_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="NOT_A_REAL_TYPE",
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize(
        "condition_type", ["BLANK", "NOT_BLANK", "TEXT_STARTS_WITH", "TEXT_ENDS_WITH"]
    )
    async def test_condition_type_unsupported_by_data_validation_rejected_locally(
        self, condition_type
    ):
        """Conditional-formatting/filter-only BooleanCondition types: the API
        rejects each with "not supported in data validation" (live-confirmed,
        PR #986 QA round 2), so they never reach it."""
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type=condition_type,
            values=["ab"] if condition_type.startswith("TEXT_") else None,
            ctx=ctx,
        )
        assert result["error"].startswith(f"Invalid condition_type '{condition_type}'")
        assert condition_type not in sheets_structure_module._CONDITION_SPECS
        svc.spreadsheets.return_value.get.assert_not_called()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_value_count_mismatch_returns_error_without_api_call(self):
        """Issue #366 — the exact case from the issue body: NUMBER_BETWEEN
        with only 1 value used to reach the real Sheets API and get a 400
        back; now caught locally before any API call."""
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="NUMBER_BETWEEN",
            values=["1"],
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_boolean_accepts_two_custom_label_values(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="BOOLEAN",
            values=["Checked", "Unchecked"],
            ctx=ctx,
        )
        assert "error" not in result
        req = self._set_data_validation_request(svc)
        assert len(req["rule"]["condition"]["values"]) == 2

    async def test_boolean_rejects_exactly_one_value(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="BOOLEAN",
            values=["OnlyOne"],
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_zero_value_condition_type_rejects_a_value(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="DATE_IS_VALID",
            values=["unexpected"],
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_one_of_list_requires_at_least_one_value(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type="ONE_OF_LIST",
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_exactly_one_value_types_reject_zero_or_two(self):
        for condition_type in ("NUMBER_GREATER", "CUSTOM_FORMULA", "ONE_OF_RANGE"):
            svc = self._sheets_service()
            ctx = _make_ctx(sheets_service=svc, cache=None)
            for bad_values in (None, ["a", "b"]):
                result = await _structure_tools["add_data_validation"](
                    spreadsheet_id="ss1",
                    sheet="Sheet1",
                    range="A1",
                    condition_type=condition_type,
                    values=bad_values,
                    ctx=ctx,
                )
                assert "error" in result, f"{condition_type} with {bad_values} should error"
            assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_exactly_two_value_types_reject_one_or_three(self):
        for condition_type in ("NUMBER_BETWEEN", "DATE_BETWEEN"):
            svc = self._sheets_service()
            ctx = _make_ctx(sheets_service=svc, cache=None)
            for bad_values in (["1"], ["1", "2", "3"]):
                result = await _structure_tools["add_data_validation"](
                    spreadsheet_id="ss1",
                    sheet="Sheet1",
                    range="A1",
                    condition_type=condition_type,
                    values=bad_values,
                    ctx=ctx,
                )
                assert "error" in result, f"{condition_type} with {bad_values} should error"
            assert not svc.spreadsheets.return_value.batchUpdate.called

    def test_condition_specs_covers_every_valid_condition_type(self):
        """Originally PR #750's guard on _CONDITION_VALUE_COUNTS (indexed by
        _condition_value_count_error with no .get()/fallback); issue #751
        made _CONDITION_SPECS the actual single source of truth and
        _condition_value_count_error now reads it directly, so this test
        moved to guard _CONDITION_SPECS's own key set instead — a future
        condition_type added to _VALID_CONDITION_TYPES without a matching
        _CONDITION_SPECS entry fails this test instead of silently skipping
        the local check (or raising a KeyError) in prod."""
        assert set(sheets_structure_module._CONDITION_SPECS) == set(
            sheets_structure_module._VALID_CONDITION_TYPES
        )

    def test_add_data_validation_docstring_matches_condition_specs(self):
        """Issue #751: add_data_validation's docstring is generated from
        _CONDITION_SPECS rather than hand-written prose kept in sync by hand.
        For every group of condition_types (grouped by their own explicit
        `group` tag — the source of truth for what belongs together, already
        covered separately by
        test_condition_type_doc_block_never_merges_different_groups), checks
        that group's canonical rendered text — names plus its own spec.doc,
        the exact thing add_data_validation's docstring is supposed to say —
        actually appears in the generated docstring, not just that each
        type's name appears somewhere in it (PR #759 review: a
        name-presence-only check passed even while a grouping bug silently
        merged four semantically distinct condition_types onto one line).
        Both sides are whitespace-normalized so word-wrapping inside a long
        group's line(s) can't cause a false failure."""
        normalized_doc = " ".join(sheets_structure_module._ADD_DATA_VALIDATION_DOCSTRING.split())
        specs = sheets_structure_module._CONDITION_SPECS
        for _, entries_iter in groupby(specs.items(), key=lambda kv: kv[1].group):
            entries = list(entries_iter)
            types = [condition_type for condition_type, _ in entries]
            spec = entries[0][1]
            expected = sheets_structure_module._render_condition_group(
                types, spec, indent="", width=10_000
            )
            normalized_expected = " ".join(expected.split())
            assert normalized_expected in normalized_doc, (
                f"expected group text not found in generated docstring: {normalized_expected!r}"
            )

    def test_condition_type_doc_block_never_merges_different_groups(self):
        """PR #759 review, live-confirmed regression: TEXT_IS_EMAIL,
        TEXT_IS_URL, BLANK, and NOT_BLANK (the last two since removed as
        unsupported by data validation, PR #986) all shared the identical
        (counts=(0,), doc="no values") spec and sit adjacent in
        _CONDITION_SPECS, so grouping on spec equality alone silently
        collapsed two semantically unrelated condition_type families (text
        format validity vs. blank-cell checks) onto a single generated line
        — diverging from the original hand-written docstring's two separate
        lines. _ConditionSpec's `group` field is the fix: grouping now keys
        on that explicit tag instead of incidental (counts, doc) equality,
        so two families can never merge just because their rendered text
        happens to coincide. This asserts that invariant directly rather
        than re-testing today's specific four type names."""
        doc = sheets_structure_module._ADD_DATA_VALIDATION_DOCSTRING
        for line in doc.splitlines():
            types_on_line = [
                condition_type
                for condition_type in sheets_structure_module._CONDITION_SPECS
                if f'"{condition_type}"' in line
            ]
            groups_on_line = {
                sheets_structure_module._CONDITION_SPECS[condition_type].group
                for condition_type in types_on_line
            }
            assert len(groups_on_line) <= 1, f"line merges multiple groups: {line!r}"

    def test_add_data_validation_registered_docstring_survives_timed_wrapping(self):
        """PR #759 review: add_data_validation sets __doc__ explicitly and
        then applies tool() manually (rather than via @tool(...) sugar),
        because the generated docstring can't be a literal — see
        docs/decisions/decision-condition-type-docstring-generation.md. That
        ordering has no direct test: if the two lines were ever swapped,
        mcp.tool() would register the function with no docstring, silently,
        since _timed's functools.wraps(func) copies __doc__ at wrap time.
        The fake tool registry this test module uses (_make_tool_registry)
        never wraps at all, so it can't catch that — this wraps the captured
        function with the real _timed and confirms the docstring, already
        set at capture time, survives the same wrapping the live server
        applies."""
        from mcp_gee_sweet.server import _timed

        wrapped = _timed(_structure_tools["add_data_validation"])
        assert wrapped.__doc__ == sheets_structure_module._ADD_DATA_VALIDATION_DOCSTRING

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Missing",
            range="A1",
            condition_type="DATE_IS_VALID",
            ctx=ctx,
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="Sheet1!A1",
            condition_type="DATE_IS_VALID",
            ctx=ctx,
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestGetDataValidation:
    def _sheets_service(self, grid_data, sheet_id=0, sheet_exists=True):
        # get_data_validation now makes two distinct spreadsheets().get() calls —
        # one for the sheet-existence check (fields includes "properties"), one
        # for the actual grid-data fetch (fields includes "data") — so the mock
        # must distinguish them by the fields kwarg rather than returning one
        # canned response for both (PR #361 review, TC-S100).
        mock = MagicMock()

        def _get(**kwargs):
            resp = MagicMock()
            if "properties" in kwargs.get("fields", ""):
                sheets = (
                    [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
                    if sheet_exists
                    else []
                )
                resp.execute.return_value = {"sheets": sheets}
            else:
                resp.execute.return_value = {"sheets": [{"data": [grid_data]}]}
            return resp

        mock.spreadsheets.return_value.get.side_effect = _get
        return mock

    async def test_returns_cells_that_have_a_rule_skips_ones_that_dont(self):
        rule = {"condition": {"type": "BOOLEAN"}, "strict": True, "showCustomUi": True}
        grid_data = {
            "startRow": 0,
            "startColumn": 0,
            "rowData": [
                {"values": [{"dataValidation": rule}, {}]},
                {"values": [{}, {"dataValidation": rule}]},
            ],
        }
        svc = self._sheets_service(grid_data)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:B2", ctx=ctx
        )
        assert result == [
            {"cell": "A1", "rule": rule},
            {"cell": "B2", "rule": rule},
        ]

    async def test_offsets_use_start_row_and_start_column(self):
        rule = {"condition": {"type": "DATE_IS_VALID"}, "strict": True, "showCustomUi": True}
        grid_data = {
            "startRow": 4,
            "startColumn": 2,
            "rowData": [{"values": [{"dataValidation": rule}]}],
        }
        svc = self._sheets_service(grid_data)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="C5", ctx=ctx
        )
        assert result == [{"cell": "C5", "rule": rule}]

    async def test_no_validation_in_range_returns_empty_list(self):
        grid_data = {
            "startRow": 0,
            "startColumn": 0,
            "rowData": [{"values": [{}, {}]}],
        }
        svc = self._sheets_service(grid_data)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:B1", ctx=ctx
        )
        assert result == []

    async def test_no_sheets_in_data_response_returns_empty_list(self):
        """Sheet exists, but the grid-data fetch itself comes back with no
        'sheets' entry — defensive branch, not expected with the real API for
        an existing sheet, but guarded against regardless."""
        svc = MagicMock()

        def _get(**kwargs):
            resp = MagicMock()
            if "properties" in kwargs.get("fields", ""):
                resp.execute.return_value = {
                    "sheets": [{"properties": {"title": "Sheet1", "sheetId": 0}}]
                }
            else:
                resp.execute.return_value = {"sheets": []}
            return resp

        svc.spreadsheets.return_value.get.side_effect = _get
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert result == []

    async def test_sheet_not_found_returns_error_not_raw_http_error(self):
        """PR #361 review (TC-S100): a nonexistent sheet used to raise a raw
        HttpError straight through to the client instead of the clean
        {"error": ...} every sibling tool in this file already returns."""
        svc = self._sheets_service(grid_data=None, sheet_exists=False)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", ctx=ctx
        )
        assert result == {"error": "Sheet 'Missing' not found"}


class TestClearDataValidation:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _set_data_validation_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["setDataValidation"]

    async def test_sends_setDataValidation_with_no_rule(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A2:A100", ctx=ctx
        )
        req = self._set_data_validation_request(svc)
        assert "rule" not in req

    async def test_range_maps_to_grid_range_indices(self):
        svc = self._sheets_service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="B2:C5", ctx=ctx
        )
        req = self._set_data_validation_request(svc)
        assert req["range"] == {
            "sheetId": 42,
            "startRowIndex": 1,
            "startColumnIndex": 1,
            "endRowIndex": 5,
            "endColumnIndex": 3,
        }

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", ctx=ctx
        )
        assert result == {"error": "Sheet 'Missing' not found"}

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestMergeCells:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _merge_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["mergeCells"]

    async def test_default_merge_type_is_merge_all(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", ctx=ctx
        )
        assert self._merge_request(svc)["mergeType"] == "MERGE_ALL"

    async def test_merge_type_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", merge_type="merge_rows", ctx=ctx
        )
        assert self._merge_request(svc)["mergeType"] == "MERGE_ROWS"

    async def test_range_translated_to_grid_range(self):
        svc = self._sheets_service(sheet_id=5)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="B2:D4", ctx=ctx
        )
        r = self._merge_request(svc)["range"]
        assert r["sheetId"] == 5
        assert r["startRowIndex"] == 1
        assert r["startColumnIndex"] == 1

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:B2", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestUnmergeCells:
    def _sheets_service(self):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": 0}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    async def test_sends_unmerge_request(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["unmerge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", ctx=ctx
        )
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        assert "unmergeCells" in body["requests"][0]

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unmerge_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:B2", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["unmerge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called


class TestFreeze:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _update_props_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateSheetProperties"]

    async def test_freeze_rows_sets_frozen_row_count(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", rows=1, ctx=ctx)
        props = self._update_props_request(svc)
        assert props["properties"]["gridProperties"]["frozenRowCount"] == 1

    async def test_freeze_columns_sets_frozen_column_count(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", columns=2, ctx=ctx)
        props = self._update_props_request(svc)
        assert props["properties"]["gridProperties"]["frozenColumnCount"] == 2

    async def test_freeze_both_rows_and_columns(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["freeze"](
            spreadsheet_id="ss1", sheet="Sheet1", rows=1, columns=1, ctx=ctx
        )
        grid = self._update_props_request(svc)["properties"]["gridProperties"]
        assert grid["frozenRowCount"] == 1
        assert grid["frozenColumnCount"] == 1

    async def test_fields_mask_covers_both_frozen_counts(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", rows=1, ctx=ctx)
        fields = self._update_props_request(svc)["fields"]
        assert "frozenRowCount" in fields
        assert "frozenColumnCount" in fields

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["freeze"](spreadsheet_id="ss1", sheet="Missing", ctx=ctx)
        assert "error" in result


class TestUpdateSheetProperties:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _update_props_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["updateSheetProperties"]

    async def test_tab_color_sets_property_and_field(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        color = {"red": 1.0, "green": 0.0, "blue": 0.0}
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", tab_color=color, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["tabColor"] == color
        assert req["properties"]["sheetId"] == 0
        assert "tabColor" in req["fields"]

    async def test_empty_tab_color_dict_clears_color(self):
        """Passing {} should be treated as 'clear tab_color to default' via
        tabColorStyle, not tabColor — tabColor has no explicit-presence
        tracking on the wire, so an empty dict there is indistinguishable
        from black rather than "unset" (see docs/qa/tests/sheets_mgmt.md
        TC-S57b)."""
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", tab_color={}, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["tabColorStyle"] == {}
        assert "tabColor" not in req["properties"]
        field_list = req["fields"].split(",")
        assert "tabColorStyle" in field_list
        assert "tabColor" not in field_list

    async def test_show_gridlines_false_sets_hide_gridlines_true(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", show_gridlines=False, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["gridProperties"]["hideGridlines"] is True
        assert "gridProperties.hideGridlines" in req["fields"]

    async def test_show_gridlines_true_sets_hide_gridlines_false(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", show_gridlines=True, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["gridProperties"]["hideGridlines"] is False

    async def test_right_to_left_sets_property_and_field(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", right_to_left=True, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["rightToLeft"] is True
        assert "rightToLeft" in req["fields"]

    async def test_multiple_properties_produce_multiple_fields(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        color = {"red": 0.2, "green": 0.4, "blue": 0.6}
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            tab_color=color,
            show_gridlines=False,
            right_to_left=True,
            ctx=ctx,
        )
        req = self._update_props_request(svc)
        assert "tabColor" in req["fields"]
        assert "gridProperties.hideGridlines" in req["fields"]
        assert "rightToLeft" in req["fields"]
        assert req["properties"]["tabColor"] == color
        assert req["properties"]["gridProperties"]["hideGridlines"] is True
        assert req["properties"]["rightToLeft"] is True

    async def test_no_params_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Missing", right_to_left=True, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_sheet_id_included_in_properties(self):
        svc = self._sheets_service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", show_gridlines=False, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["sheetId"] == 42


class TestSortRange:
    def _sheets_service(self, sheet_id=0):
        mock = MagicMock()
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
        return mock

    def _sort_request(self, svc):
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"][0]["sortRange"]

    async def test_default_sort_is_first_column_ascending(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["sort_range"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:D10", ctx=ctx
        )
        specs = self._sort_request(svc)["sortSpecs"]
        assert len(specs) == 1
        assert specs[0]["sortOrder"] == "ASCENDING"
        assert specs[0]["dimensionIndex"] == 0  # column A

    async def test_sort_order_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": 1, "order": "descending"}],
            ctx=ctx,
        )
        specs = self._sort_request(svc)["sortSpecs"]
        assert specs[0]["sortOrder"] == "DESCENDING"

    async def test_column_index_offset_by_range_start(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        # range starts at column B (index 1); sort_order column_index 0 → dimensionIndex 1
        await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="B1:D10",
            sort_order=[{"column_index": 0, "order": "ASCENDING"}],
            ctx=ctx,
        )
        specs = self._sort_request(svc)["sortSpecs"]
        assert specs[0]["dimensionIndex"] == 1

    async def test_multiple_sort_specs(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:C10",
            sort_order=[
                {"column_index": 0, "order": "ASCENDING"},
                {"column_index": 2, "order": "DESCENDING"},
            ],
            ctx=ctx,
        )
        specs = self._sort_request(svc)["sortSpecs"]
        assert len(specs) == 2
        assert specs[1]["dimensionIndex"] == 2
        assert specs[1]["sortOrder"] == "DESCENDING"

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:D10", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_for_non_string_order_instead_of_crashing(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": 0, "order": 5}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_returns_error_for_missing_column_index_instead_of_crashing(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"order": "ASCENDING"}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_returns_error_for_non_int_column_index_instead_of_crashing(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": "0", "order": "ASCENDING"}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_returns_error_for_bool_column_index(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": True, "order": "ASCENDING"}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_returns_error_for_invalid_order_enum_value(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _structure_tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": 0, "order": "banana"}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()


# --- The *_rows_or_columns tools (#1525) ------------------------------------------


def _dimension_service():
    mock = MagicMock()
    mock.spreadsheets.return_value.get.return_value.execute.return_value = {
        "sheets": [{"properties": {"title": "Sheet1", "sheetId": 0}}]
    }
    mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}
    return mock


def _sent_request(svc):
    body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
    (request,) = body["requests"]
    return request


async def _run_dimension_tool(name, **kwargs):
    svc = _dimension_service()
    ctx = _make_ctx(sheets_service=svc, cache=None)
    kwargs.setdefault("sheet", "Sheet1")
    result = await _structure_tools[name](spreadsheet_id="ss1", ctx=ctx, **kwargs)
    return svc, result


_API_DIMENSION = {"rows": "ROWS", "columns": "COLUMNS"}

# Each deprecated tool with a call in its own parameters, and its replacement with
# the same call in the new parameters. Both must send the same request.
_REPLACED_CALLS = [
    ("add_rows", {"count": 2, "start_row": 4}, "add_rows_or_columns",
     {"dimension": "rows", "count": 2, "start": 4}),
    ("add_columns", {"count": 2, "start_column": 4}, "add_rows_or_columns",
     {"dimension": "columns", "count": 2, "start": 4}),
    ("add_rows", {"count": 1}, "add_rows_or_columns", {"dimension": "rows", "count": 1}),
    ("delete_rows", {"start_row": 1, "end_row": 3}, "delete_rows_or_columns",
     {"dimension": "rows", "start": 1, "end": 3}),
    ("delete_columns", {"start_column": 1}, "delete_rows_or_columns",
     {"dimension": "columns", "start": 1}),
    ("hide_rows", {"start_row": 2, "end_row": 5}, "hide_rows_or_columns",
     {"dimension": "rows", "start": 2, "end": 5}),
    ("unhide_rows", {"start_row": 2}, "hide_rows_or_columns",
     {"dimension": "rows", "start": 2, "hidden": False}),
    ("hide_columns", {"start_column": 0, "end_column": 1}, "hide_rows_or_columns",
     {"dimension": "columns", "start": 0, "end": 1, "hidden": True}),
    ("unhide_columns", {"start_column": 3}, "hide_rows_or_columns",
     {"dimension": "columns", "start": 3, "hidden": False}),
    ("resize_rows", {"start_row": 3, "pixel_size": 40}, "resize_rows_or_columns",
     {"dimension": "rows", "start": 3, "pixel_size": 40}),
    ("resize_columns", {"start_column": 0, "end_column": 2, "auto_resize": True},
     "resize_rows_or_columns",
     {"dimension": "columns", "start": 0, "end": 2, "auto_resize": True}),
]  # fmt: skip

# The minimum arguments each new tool needs beyond spreadsheet_id/sheet/dimension.
_ROWS_OR_COLUMNS_TOOLS = {
    "add_rows_or_columns": {"count": 1},
    "delete_rows_or_columns": {"start": 0},
    "hide_rows_or_columns": {"start": 0},
    "resize_rows_or_columns": {"start": 0, "pixel_size": 9},
}


class TestRowsOrColumnsTools:
    @pytest.mark.parametrize(("old", "old_kwargs", "new", "new_kwargs"), _REPLACED_CALLS)
    async def test_sends_the_same_request_as_the_tool_it_replaces(
        self, old, old_kwargs, new, new_kwargs
    ):
        old_svc, _ = await _run_dimension_tool(old, **old_kwargs)
        new_svc, _ = await _run_dimension_tool(new, **new_kwargs)
        assert _sent_request(new_svc) == _sent_request(old_svc)

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_add_inserts_count_at_start(self, dimension):
        svc, _ = await _run_dimension_tool(
            "add_rows_or_columns", dimension=dimension, count=3, start=2
        )
        insert = _sent_request(svc)["insertDimension"]
        assert insert["range"] == {
            "sheetId": 0,
            "dimension": _API_DIMENSION[dimension],
            "startIndex": 2,
            "endIndex": 5,
        }
        assert insert["inheritFromBefore"] is True

    async def test_add_defaults_to_the_beginning_without_inheriting(self):
        svc, _ = await _run_dimension_tool("add_rows_or_columns", dimension="rows", count=1)
        insert = _sent_request(svc)["insertDimension"]
        assert (insert["range"]["startIndex"], insert["range"]["endIndex"]) == (0, 1)
        assert insert["inheritFromBefore"] is False

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_delete_end_is_inclusive(self, dimension):
        svc, _ = await _run_dimension_tool(
            "delete_rows_or_columns", dimension=dimension, start=1, end=3
        )
        assert _sent_request(svc)["deleteDimension"]["range"] == {
            "sheetId": 0,
            "dimension": _API_DIMENSION[dimension],
            "startIndex": 1,
            "endIndex": 4,
        }

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    @pytest.mark.parametrize("hidden", [True, False])
    async def test_hide_sets_hidden_by_user(self, dimension, hidden):
        svc, _ = await _run_dimension_tool(
            "hide_rows_or_columns", dimension=dimension, start=4, hidden=hidden
        )
        update = _sent_request(svc)["updateDimensionProperties"]
        assert update["range"]["dimension"] == _API_DIMENSION[dimension]
        assert (update["range"]["startIndex"], update["range"]["endIndex"]) == (4, 5)
        assert update["properties"] == {"hiddenByUser": hidden}
        assert update["fields"] == "hiddenByUser"

    async def test_hide_hides_by_default(self):
        svc, _ = await _run_dimension_tool("hide_rows_or_columns", dimension="columns", start=0)
        update = _sent_request(svc)["updateDimensionProperties"]
        assert update["properties"] == {"hiddenByUser": True}

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_resize_pixel_size(self, dimension):
        svc, _ = await _run_dimension_tool(
            "resize_rows_or_columns", dimension=dimension, start=2, end=4, pixel_size=30
        )
        update = _sent_request(svc)["updateDimensionProperties"]
        assert update["range"]["dimension"] == _API_DIMENSION[dimension]
        assert (update["range"]["startIndex"], update["range"]["endIndex"]) == (2, 5)
        assert update["properties"] == {"pixelSize": 30}

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_resize_auto_resize(self, dimension):
        svc, _ = await _run_dimension_tool(
            "resize_rows_or_columns", dimension=dimension, start=0, auto_resize=True
        )
        dims = _sent_request(svc)["autoResizeDimensions"]["dimensions"]
        assert dims["dimension"] == _API_DIMENSION[dimension]
        assert (dims["startIndex"], dims["endIndex"]) == (0, 1)

    @pytest.mark.parametrize(
        ("name", "kwargs", "message"),
        [
            ("add_rows_or_columns", {"count": 1, "start": -1}, "start must be non-negative"),
            ("add_rows_or_columns", {"count": 0}, "count"),
            ("delete_rows_or_columns", {"start": -1}, "start must be non-negative"),
            ("delete_rows_or_columns", {"start": 5, "end": 2}, "end"),
            ("hide_rows_or_columns", {"start": -1}, "start must be non-negative"),
            ("hide_rows_or_columns", {"start": 5, "end": 2}, "end"),
            ("resize_rows_or_columns", {"start": 0}, "pixel_size or set auto_resize"),
            ("resize_rows_or_columns", {"start": 5, "end": 2, "pixel_size": 9}, "end"),
            ("resize_rows_or_columns", {"start": 0, "pixel_size": 0}, "pixel_size"),
        ],
    )
    async def test_invalid_arguments_return_error_without_api_call(self, name, kwargs, message):
        svc, result = await _run_dimension_tool(name, dimension="rows", **kwargs)
        assert message in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("name", sorted(_ROWS_OR_COLUMNS_TOOLS))
    async def test_unknown_dimension_returns_error_before_any_api_call(self, name):
        svc, result = await _run_dimension_tool(
            name, dimension="ROWS", **_ROWS_OR_COLUMNS_TOOLS[name]
        )
        assert "dimension must be 'rows' or 'columns'" in result["error"]
        # Checked before the sheet lookup: it never reaches the API at all.
        assert not svc.spreadsheets.return_value.get.called
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("name", sorted(_ROWS_OR_COLUMNS_TOOLS))
    async def test_missing_sheet_returns_error_without_api_call(self, name):
        svc, result = await _run_dimension_tool(
            name, sheet="Missing", dimension="rows", **_ROWS_OR_COLUMNS_TOOLS[name]
        )
        assert "not found" in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("old", sorted({call[0] for call in _REPLACED_CALLS}))
    def test_replaced_tool_is_deprecated_naming_its_replacement(self, old):
        deprecation = tool_deprecation(_structure_tools[old])
        replacement = next(new for o, _, new, _ in _REPLACED_CALLS if o == old)
        assert deprecation is not None
        assert deprecation.use.startswith(f"`{replacement}` with `dimension=")
        assert _structure_tools[old].__doc__.startswith(f"Deprecated: use `{replacement}`")

    @pytest.mark.parametrize("name", sorted(_ROWS_OR_COLUMNS_TOOLS))
    def test_new_tool_is_not_deprecated(self, name):
        assert tool_deprecation(_structure_tools[name]) is None
