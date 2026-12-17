"""Tests for tools/sheets/dimensions.py (the *_rows_or_columns tools)."""

from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools.sheets import dimensions as sheets_dimensions_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_dimensions_module.register(_tool)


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
    result = await _tools[name](spreadsheet_id="ss1", ctx=ctx, **kwargs)
    return svc, result


_API_DIMENSION = {"rows": "ROWS", "columns": "COLUMNS"}

# The minimum arguments each new tool needs beyond spreadsheet_id/sheet/dimension.
_ROWS_OR_COLUMNS_TOOLS = {
    "add_rows_or_columns": {"count": 1},
    "delete_rows_or_columns": {"start": 0},
    "hide_rows_or_columns": {"start": 0},
    "resize_rows_or_columns": {"start": 0, "pixel_size": 9},
}


class TestRowsOrColumnsTools:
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
            ("add_rows_or_columns", {"count": -2}, "count"),
            ("delete_rows_or_columns", {"start": -1}, "start must be non-negative"),
            ("delete_rows_or_columns", {"start": 5, "end": 2}, "end"),
            ("hide_rows_or_columns", {"start": -1}, "start must be non-negative"),
            ("hide_rows_or_columns", {"start": 5, "end": 2}, "end"),
            ("hide_rows_or_columns", {"start": -1, "hidden": False}, "start must be non-negative"),
            ("hide_rows_or_columns", {"start": 5, "end": 2, "hidden": False}, "end"),
            ("resize_rows_or_columns", {"start": 0}, "pixel_size or set auto_resize"),
            (
                "resize_rows_or_columns",
                {"start": 0, "pixel_size": 50, "auto_resize": True},
                "only one of pixel_size or auto_resize",
            ),
            (
                "resize_rows_or_columns",
                {"start": -1, "pixel_size": 9},
                "start must be non-negative",
            ),
            ("resize_rows_or_columns", {"start": 5, "end": 2, "pixel_size": 9}, "end"),
            ("resize_rows_or_columns", {"start": 0, "pixel_size": 0}, "pixel_size"),
            ("resize_rows_or_columns", {"start": 0, "pixel_size": -5}, "pixel_size"),
        ],
    )
    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_invalid_arguments_return_error_without_api_call(
        self, name, kwargs, message, dimension
    ):
        svc, result = await _run_dimension_tool(name, dimension=dimension, **kwargs)
        assert message in result["error"]
        assert not svc.spreadsheets.return_value.batchUpdate.called

    @pytest.mark.parametrize("dimension", ["rows", "columns"])
    async def test_delete_defaults_to_one(self, dimension):
        svc, _ = await _run_dimension_tool("delete_rows_or_columns", dimension=dimension, start=3)
        rng = _sent_request(svc)["deleteDimension"]["range"]
        assert (rng["startIndex"], rng["endIndex"]) == (3, 4)

    async def test_resize_reports_a_missing_sheet_before_missing_size(self):
        """The sheet lookup comes before the pixel_size/auto_resize check, matching
        format_cells' sheet-first ordering: a bad sheet name surfaces its own error
        rather than hiding behind a parameter error."""
        _, result = await _run_dimension_tool(
            "resize_rows_or_columns", sheet="Missing", dimension="rows", start=0
        )
        assert "not found" in result["error"]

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
