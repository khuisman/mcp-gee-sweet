"""Tests for tools/sheets/formatting.py (format_cells, update_borders, merge and unmerge)."""

from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools.sheets import formatting as sheets_formatting_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_formatting_module.register(_tool)


class TestFormatCells:
    @pytest.mark.parametrize("range_str", [":", "A1\n"])
    async def test_malformed_range_does_not_format_any_cells(self, range_str):
        svc = self._sheets_service()
        result = await _tools["format_cells"](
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
        await _tools["format_cells"](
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
        await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx, **{param: value}
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["textFormat"] == {key: value}
        assert rc["fields"] == f"userEnteredFormat.textFormat.{key}"

    async def test_several_text_options_name_each_property(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["format_cells"](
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
        await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", background_color=color, ctx=ctx
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["backgroundColor"] == color
        assert "userEnteredFormat.backgroundColor" in rc["fields"]

    async def test_horizontal_alignment_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", horizontal_alignment="center", ctx=ctx
        )
        rc = self._repeat_cell_request(svc)
        assert rc["cell"]["userEnteredFormat"]["horizontalAlignment"] == "CENTER"

    async def test_number_format_type_and_pattern(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["format_cells"](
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
        result = await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", bold=True, ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["format_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", bold=True, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_multiple_format_params_produce_multiple_fields(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["format_cells"](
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
        await _tools["update_borders"](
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
        await _tools["update_borders"](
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
        await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", left={"style": "solid"}, ctx=ctx
        )
        req = self._update_borders_request(svc)
        assert req["left"]["style"] == "SOLID"

    async def test_multiple_edges_produce_multiple_keys(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["update_borders"](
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
        await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", right={"style": "NONE"}, ctx=ctx
        )
        req = self._update_borders_request(svc)
        assert req["right"]["style"] == "NONE"

    async def test_no_params_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_missing_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"color": {"red": 1.0}}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_invalid_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"style": "SQUIGGLY"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_non_string_style_returns_error(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        for bad_style in (5, None):
            result = await _tools["update_borders"](
                spreadsheet_id="ss1", sheet="Sheet1", range="A1", top={"style": bad_style}, ctx=ctx
            )
            assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", top={"style": "SOLID"}, ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", top={"style": "SOLID"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_validation_runs_before_sheet_lookup(self):
        # A bad style paired with a bad sheet name should surface the (cheap,
        # local) validation error without ever paying for the sheet-name
        # lookup — matching add_chart's own
        # cheap-params-first ordering (issue #330).
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["update_borders"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", top={"style": "SQUIGGLY"}, ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.get.called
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
        await _tools["merge_cells"](spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", ctx=ctx)
        assert self._merge_request(svc)["mergeType"] == "MERGE_ALL"

    async def test_merge_type_uppercased(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", merge_type="merge_rows", ctx=ctx
        )
        assert self._merge_request(svc)["mergeType"] == "MERGE_ROWS"

    async def test_range_translated_to_grid_range(self):
        svc = self._sheets_service(sheet_id=5)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["merge_cells"](spreadsheet_id="ss1", sheet="Sheet1", range="B2:D4", ctx=ctx)
        r = self._merge_request(svc)["range"]
        assert r["sheetId"] == 5
        assert r["startRowIndex"] == 1
        assert r["startColumnIndex"] == 1

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["merge_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:B2", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["merge_cells"](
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
        await _tools["unmerge_cells"](spreadsheet_id="ss1", sheet="Sheet1", range="A1:C3", ctx=ctx)
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        assert "unmergeCells" in body["requests"][0]

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["unmerge_cells"](
            spreadsheet_id="ss1", sheet="Missing", range="A1:B2", ctx=ctx
        )
        assert "error" in result

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["unmerge_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called
