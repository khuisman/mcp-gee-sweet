"""Tests for tools/sheets/view.py (freeze, update_sheet_properties, sort_range)."""

from unittest.mock import MagicMock

from mcp_gee_sweet.tools.sheets import view as sheets_view_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_view_module.register(_tool)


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
        await _tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", rows=1, ctx=ctx)
        props = self._update_props_request(svc)
        assert props["properties"]["gridProperties"]["frozenRowCount"] == 1

    async def test_freeze_columns_sets_frozen_column_count(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", columns=2, ctx=ctx)
        props = self._update_props_request(svc)
        assert props["properties"]["gridProperties"]["frozenColumnCount"] == 2

    async def test_freeze_both_rows_and_columns(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", rows=1, columns=1, ctx=ctx)
        grid = self._update_props_request(svc)["properties"]["gridProperties"]
        assert grid["frozenRowCount"] == 1
        assert grid["frozenColumnCount"] == 1

    async def test_fields_mask_covers_both_frozen_counts(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["freeze"](spreadsheet_id="ss1", sheet="Sheet1", rows=1, ctx=ctx)
        fields = self._update_props_request(svc)["fields"]
        assert "frozenRowCount" in fields
        assert "frozenColumnCount" in fields

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["freeze"](spreadsheet_id="ss1", sheet="Missing", ctx=ctx)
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
        await _tools["update_sheet_properties"](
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
        await _tools["update_sheet_properties"](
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
        await _tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", show_gridlines=False, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["gridProperties"]["hideGridlines"] is True
        assert "gridProperties.hideGridlines" in req["fields"]

    async def test_show_gridlines_true_sets_hide_gridlines_false(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", show_gridlines=True, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["gridProperties"]["hideGridlines"] is False

    async def test_right_to_left_sets_property_and_field(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", right_to_left=True, ctx=ctx
        )
        req = self._update_props_request(svc)
        assert req["properties"]["rightToLeft"] is True
        assert "rightToLeft" in req["fields"]

    async def test_multiple_properties_produce_multiple_fields(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        color = {"red": 0.2, "green": 0.4, "blue": 0.6}
        await _tools["update_sheet_properties"](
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
        result = await _tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_sheet_properties"](
            spreadsheet_id="ss1", sheet="Missing", right_to_left=True, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_sheet_id_included_in_properties(self):
        svc = self._sheets_service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["update_sheet_properties"](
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
        await _tools["sort_range"](spreadsheet_id="ss1", sheet="Sheet1", range="A1:D10", ctx=ctx)
        specs = self._sort_request(svc)["sortSpecs"]
        assert len(specs) == 1
        assert specs[0]["sortOrder"] == "ASCENDING"
        assert specs[0]["dimensionIndex"] == 0  # column A

    async def test_sort_order_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["sort_range"](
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
        await _tools["sort_range"](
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
        await _tools["sort_range"](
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
        result = await _tools["sort_range"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:D10", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["sort_range"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_for_non_string_order_instead_of_crashing(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["sort_range"](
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
        result = await _tools["sort_range"](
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
        result = await _tools["sort_range"](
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
        result = await _tools["sort_range"](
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
        result = await _tools["sort_range"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:D10",
            sort_order=[{"column_index": 0, "order": "banana"}],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()
