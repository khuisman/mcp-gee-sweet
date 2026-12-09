"""Tests for tools/sheets/data.py."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from googleapiclient.errors import HttpError

from mcp_gee_sweet.cache import SheetDataCache, SheetInfo, SheetStructureCache
from mcp_gee_sweet.deprecation import tool_deprecation
from mcp_gee_sweet.tools import response_limits
from mcp_gee_sweet.tools.sheets import data as sheets_data_module


def _bad_range_http_error():
    """A raw 400 the Sheets API returns for a malformed range string, e.g. an
    out-of-bounds or syntactically invalid A1 range (issue #757)."""
    resp = MagicMock()
    resp.status = 400
    return HttpError(
        resp=resp,
        content=b'{"error": {"message": "Unable to parse range: Sheet1!ZZZZ9999999999999", '
        b'"status": "INVALID_ARGUMENT"}}',
    )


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


_data_tool, _data_tools = _make_tool_registry()
sheets_data_module.register(_data_tool)


class TestGetSheetData:
    """include_grid_data=True without a range auto-detects the used range instead of
    fetching formatting for the sheet's full padded grid (issue #235)."""

    def _service(self, values=None, grid_result=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": values or []
        }
        mock.spreadsheets.return_value.get.return_value.execute.return_value = grid_result or {}
        return mock

    async def test_include_grid_data_without_range_auto_detects_used_range(self):
        svc = self._service(values=[["a", "b", "c"], ["1", "2", "3"]])
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", include_grid_data=True, ctx=ctx
        )
        probe_kwargs = svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs
        assert probe_kwargs["range"] == "'Sheet1'"
        grid_kwargs = svc.spreadsheets.return_value.get.call_args.kwargs
        assert grid_kwargs["ranges"] == ["'Sheet1'!A1:C2"]
        assert grid_kwargs["includeGridData"] is True

    async def test_ragged_rows_use_max_column_count(self):
        svc = self._service(values=[["a"], ["1", "2", "3"]])
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", include_grid_data=True, ctx=ctx
        )
        grid_kwargs = svc.spreadsheets.return_value.get.call_args.kwargs
        assert grid_kwargs["ranges"] == ["'Sheet1'!A1:C2"]

    async def test_empty_sheet_falls_back_to_a1(self):
        svc = self._service(values=[])
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", include_grid_data=True, ctx=ctx
        )
        grid_kwargs = svc.spreadsheets.return_value.get.call_args.kwargs
        assert grid_kwargs["ranges"] == ["'Sheet1'!A1"]

    async def test_oversized_grid_result_raises_after_fetch(self):
        # Cell count doesn't predict size (issue #235) — a live test found a 26,000-cell
        # blank range costs almost nothing, while a 1,300-cell formatted one hit ~984K
        # chars. So the check has to run on the real serialized result, which means the
        # fetch itself already happened by the time we raise.
        big_grid_result = {"filler": "x" * 1_200_000}
        svc = self._service(grid_result=big_grid_result)
        ctx = _make_ctx(sheets_service=svc)
        with pytest.raises(ValueError, match="safety cap"):
            await _data_tools["get_sheet_data"](
                spreadsheet_id="ss1",
                sheet="Sheet1",
                range="A1:C10",
                include_grid_data=True,
                ctx=ctx,
            )
        svc.spreadsheets.return_value.get.assert_called_once()

    async def test_small_grid_result_under_cap_succeeds(self):
        grid_result = {"sheets": [{"data": [{"rowData": []}]}]}
        svc = self._service(grid_result=grid_result)
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:C10",
            include_grid_data=True,
            ctx=ctx,
        )
        assert result == grid_result

    async def test_cap_is_configurable(self, monkeypatch):
        # A result that fits under the default cap should be rejected once the cap is
        # lowered below its size — the config knob has to actually change the behavior.
        grid_result = {"filler": "x" * 1000}
        svc = self._service(grid_result=grid_result)
        ctx = _make_ctx(sheets_service=svc)
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 500)
        with pytest.raises(ValueError, match="safety cap"):
            await _data_tools["get_sheet_data"](
                spreadsheet_id="ss1",
                sheet="Sheet1",
                range="A1:C10",
                include_grid_data=True,
                ctx=ctx,
            )

    async def test_explicit_range_skips_auto_detection(self):
        grid_result = {"sheets": [{"data": [{"rowData": []}]}]}
        svc = self._service(grid_result=grid_result)
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:C10",
            include_grid_data=True,
            ctx=ctx,
        )
        svc.spreadsheets.return_value.values.return_value.get.assert_not_called()
        grid_kwargs = svc.spreadsheets.return_value.get.call_args.kwargs
        assert grid_kwargs["ranges"] == ["'Sheet1'!A1:C10"]
        assert grid_kwargs["includeGridData"] is True
        assert result == grid_result

    async def test_local_path_bypasses_cap_and_writes_grid_result(self, tmp_path):
        # Actually over the size cap — local_path should bypass the check entirely,
        # not just happen to be under it.
        grid_result = {"filler": "x" * 1_200_000}
        svc = self._service(grid_result=grid_result)
        ctx = _make_ctx(sheets_service=svc)
        dest = tmp_path / "out.json"
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:C10",
            include_grid_data=True,
            local_path=str(dest),
            ctx=ctx,
        )
        assert result["local_path"] == str(dest)
        assert result["bytes_written"] == dest.stat().st_size
        assert json.loads(dest.read_text()) == grid_result

    async def test_local_path_as_directory_synthesizes_filename(self, tmp_path):
        svc = self._service(grid_result={"ok": True})
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:B2",
            include_grid_data=True,
            local_path=str(tmp_path),
            ctx=ctx,
        )
        dest = tmp_path / "Sheet1_data.json"
        assert result["local_path"] == str(dest)
        assert json.loads(dest.read_text()) == {"ok": True}

    async def test_local_path_creates_missing_parent_dirs(self, tmp_path):
        svc = self._service(grid_result={"ok": True})
        ctx = _make_ctx(sheets_service=svc)
        dest = tmp_path / "nested" / "sub" / "out.json"
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:B2",
            include_grid_data=True,
            local_path=str(dest),
            ctx=ctx,
        )
        assert result["local_path"] == str(dest)
        assert dest.exists()

    async def test_local_path_without_grid_data_writes_values_result(self, tmp_path):
        svc = self._service(values=[["a", "b"]])
        ctx = _make_ctx(sheets_service=svc)
        dest = tmp_path / "values.json"
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", local_path=str(dest), ctx=ctx
        )
        assert result["local_path"] == str(dest)
        written = json.loads(dest.read_text())
        assert written["valueRanges"][0]["values"] == [["a", "b"]]

    @pytest.mark.parametrize(
        ("value_render", "filename"),
        [
            ("formatted", "Sheet1_data.json"),
            ("unformatted", "Sheet1_unformatted_data.json"),
            ("formula", "Sheet1_formula_data.json"),
        ],
    )
    async def test_local_path_names_and_records_value_render(
        self, tmp_path, value_render, filename
    ):
        """A formula dump and a values dump of one sheet don't share a file, and the
        manifest says which one a file holds (PR #1544 QA round 1)."""
        svc = self._service(values=[["=1+1"]])
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            value_render=value_render,
            local_path=str(tmp_path),
            ctx=ctx,
        )
        assert result["local_path"] == str(tmp_path / filename)
        assert result["value_render"] == value_render

    async def test_local_path_with_grid_data_records_no_value_render(self, tmp_path):
        """The grid ignores value_render, so its manifest doesn't claim one."""
        svc = self._service(grid_result={"ok": True})
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            include_grid_data=True,
            value_render="formula",
            local_path=str(tmp_path),
            ctx=ctx,
        )
        assert result["local_path"] == str(tmp_path / "Sheet1_data.json")
        assert "value_render" not in result

    async def test_without_grid_data_and_without_range_uses_sheet_name_only(self):
        svc = self._service(values=[["a"]])
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        call_kwargs = svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs
        assert call_kwargs["range"] == "'Sheet1'"
        assert result["valueRanges"][0]["values"] == [["a"]]

    async def test_cell_reference_shaped_sheet_name_reads_the_tab(self):
        # A bare "S28" read cell S28 of the first sheet, not the S28 tab (#1792).
        svc = self._service(values=[["a"]])
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](spreadsheet_id="ss1", sheet="S28", ctx=ctx)
        call_kwargs = svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs
        assert call_kwargs["range"] == "'S28'"

    @pytest.mark.parametrize(
        ("sheet", "sheets_range"),
        [("Sheet1", "Sheet1!A1:Z1000"), ("Q1", "'Q1'!A1:Z1000")],
    )
    async def test_range_echoed_is_the_one_sheets_reports(self, sheet, sheets_range, tmp_path):
        # Every tab goes out quoted (#1792); the result reports the range as Sheets
        # writes it, a plain name bare, like update_cells and clear_values do.
        svc = self._service(values=[["a"]])
        get = svc.spreadsheets.return_value.values.return_value.get.return_value
        get.execute.return_value = {"range": sheets_range, "values": [["a"]]}
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](spreadsheet_id="ss1", sheet=sheet, ctx=ctx)
        assert result["valueRanges"][0]["range"] == sheets_range
        manifest = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet=sheet, local_path=str(tmp_path) + "/", ctx=ctx
        )
        assert manifest["range"] == sheets_range

    async def test_without_grid_data_range_is_optional_and_scoped_when_given(self):
        svc = self._service(values=[["a", "b"]])
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:B1", ctx=ctx
        )
        call_kwargs = svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs
        assert call_kwargs["range"] == "'Sheet1'!A1:B1"

    async def test_malformed_range_returns_error_without_grid_data(self):
        # No local range validation on this raw caller-supplied string (issue #757) —
        # the Sheets API rejects it and the raw HttpError must not leak uncaught.
        svc = self._service()
        svc.spreadsheets.return_value.values.return_value.get.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", range="ZZZZ9999999999999", ctx=ctx
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]

    async def test_malformed_range_returns_error_with_grid_data(self):
        svc = self._service()
        svc.spreadsheets.return_value.get.return_value.execute.side_effect = _bad_range_http_error()
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="ZZZZ9999999999999",
            include_grid_data=True,
            ctx=ctx,
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]

    async def test_malformed_sheet_name_returns_error_during_auto_detect(self):
        # The auto-detect-used-range probe (include_grid_data=True, no range) makes
        # its own values().get() call before either of the two branches above ever
        # run — a bad `sheet` name still reaches the Sheets API raw through this call
        # (issue #757 QA round 1: missed on the first pass of this fix).
        svc = self._service()
        svc.spreadsheets.return_value.values.return_value.get.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="DoesNotExist", include_grid_data=True, ctx=ctx
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]
        svc.spreadsheets.return_value.get.assert_not_called()


class TestGetSheetDataValueRender:
    """get_sheet_data(value_render=) picks the values request's valueRenderOption,
    which makes get_sheet_formulas redundant (#1526)."""

    def _service(self, values=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "range": "Sheet1!A1",
            "values": values or [],
        }
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {}
        return mock

    def _values_kwargs(self, svc):
        return svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs

    async def test_default_sends_the_request_it_always_has(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert self._values_kwargs(svc) == {"spreadsheetId": "ss1", "range": "'Sheet1'!A1"}

    @pytest.mark.parametrize(
        ("value_render", "option"),
        [("unformatted", "UNFORMATTED_VALUE"), ("formula", "FORMULA")],
    )
    async def test_value_render_sets_value_render_option(self, value_render, option):
        svc = self._service(values=[["=SUM(A1:A2)"]])
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            value_render=value_render,
            ctx=ctx,
        )
        assert self._values_kwargs(svc)["valueRenderOption"] == option
        assert result == {
            "spreadsheetId": "ss1",
            "valueRanges": [{"range": "Sheet1!A1", "values": [["=SUM(A1:A2)"]]}],
        }

    async def test_formula_sends_get_sheet_formulas_request(self):
        """The replacement for get_sheet_formulas sends exactly its request."""
        requests = []
        for name, extra in (
            ("get_sheet_formulas", {}),
            ("get_sheet_data", {"value_render": "formula"}),
        ):
            svc = self._service()
            ctx = _make_ctx(sheets_service=svc)
            await _data_tools[name](
                spreadsheet_id="ss1", sheet="My Sheet", range="A1:B2", ctx=ctx, **extra
            )
            requests.append(self._values_kwargs(svc))
        assert requests[0] == requests[1]

    async def test_ignored_with_include_grid_data(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["get_sheet_data"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            include_grid_data=True,
            value_render="formula",
            ctx=ctx,
        )
        assert not svc.spreadsheets.return_value.values.return_value.get.called
        assert svc.spreadsheets.return_value.get.call_args.kwargs == {
            "spreadsheetId": "ss1",
            "ranges": ["'Sheet1'!A1"],
            "includeGridData": True,
        }


class TestGetSheetFormulas:
    def test_deprecated_for_get_sheet_data(self):
        deprecation = tool_deprecation(_data_tools["get_sheet_formulas"])
        assert deprecation is not None
        assert deprecation.use.startswith("`get_sheet_data` with `value_render='formula'`")
        # #1760: the note says where the bare list this tool returned now lives.
        assert "`valueRanges[0].values`" in deprecation.use
        assert _data_tools["get_sheet_formulas"].__doc__.startswith(
            "Deprecated: use `get_sheet_data`"
        )
        assert tool_deprecation(_data_tools["get_sheet_data"]) is None

    def _service(self, values=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": values or []
        }
        return mock

    async def test_returns_values_from_formula_render_option(self):
        svc = self._service(values=[["=SUM(A1:A2)"]])
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_formulas"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert result == [["=SUM(A1:A2)"]]
        call_kwargs = svc.spreadsheets.return_value.values.return_value.get.call_args.kwargs
        assert call_kwargs["valueRenderOption"] == "FORMULA"
        assert call_kwargs["range"] == "'Sheet1'!A1"

    async def test_malformed_range_returns_error_not_raw_exception(self):
        # No local range validation on this raw caller-supplied string (issue #757).
        svc = self._service()
        svc.spreadsheets.return_value.values.return_value.get.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["get_sheet_formulas"](
            spreadsheet_id="ss1", sheet="Sheet1", range="ZZZZ9999999999999", ctx=ctx
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]


class TestGetMultipleSheetData:
    """range is optional — omitting it fetches the full sheet (issue #75)."""

    def _mock_sheets(self, values):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": values
        }
        return mock

    def _ctx(self, values):
        return _make_ctx(sheets_service=self._mock_sheets(values))

    async def test_range_optional_fetches_full_sheet(self):
        ctx = self._ctx([["A", "B"], ["1", "2"]])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1"}],
            ctx=ctx,
        )
        assert len(result) == 1
        assert "error" not in result[0]
        assert result[0]["data"] == [["A", "B"], ["1", "2"]]
        # Confirm no range appended — call arg should be just the quoted sheet name
        call_kwargs = ctx.request_context.lifespan_context.sheets_service.spreadsheets.return_value.values.return_value.get.call_args
        assert "!" not in call_kwargs.kwargs.get(
            "range", call_kwargs.args[1] if len(call_kwargs.args) > 1 else ""
        )

    async def test_range_provided_appended_to_sheet(self):
        ctx = self._ctx([["A"]])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1", "range": "A1:B5"}],
            ctx=ctx,
        )
        assert "error" not in result[0]

    async def test_missing_spreadsheet_id_returns_error(self):
        ctx = self._ctx([])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"sheet": "Sheet1"}],
            ctx=ctx,
        )
        assert result[0]["error"] == "Missing required keys (spreadsheet_id, sheet)"

    async def test_missing_sheet_returns_error(self):
        ctx = self._ctx([])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc"}],
            ctx=ctx,
        )
        assert result[0]["error"] == "Missing required keys (spreadsheet_id, sheet)"

    async def test_valid_query_not_blocked_by_invalid_sibling(self):
        ctx = self._ctx([["ok"]])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[
                {"spreadsheet_id": "abc", "sheet": "Sheet1"},
                {"sheet": "NoId"},
            ],
            ctx=ctx,
        )
        assert "error" not in result[0]
        assert "error" in result[1]

    async def test_empty_queries_returns_empty_list(self):
        ctx = self._ctx([])
        result = await _data_tools["get_multiple_sheet_data"](queries=[], ctx=ctx)
        assert result == []

    async def test_malformed_non_dict_query_does_not_crash_the_whole_call(self):
        """QA review, PR #758, finding #1: a non-dict entry in `queries` used to
        raise uncaught from `query.get(...)` (before the validation-failure branch
        could even run), and the gather fallback's `{**q, ...}` then also raised on
        the same non-dict `q` — crashing the entire call instead of degrading to a
        per-item error the way share_spreadsheet/share_file already do."""
        ctx = self._ctx([["ok"]])
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[
                {"spreadsheet_id": "abc", "sheet": "Sheet1"},
                "not-a-dict",
            ],
            ctx=ctx,
        )
        assert "error" not in result[0]
        assert result[1]["entry"] == "not-a-dict"
        assert "error" in result[1]

    async def test_outcome_reported_via_had_error_not_stray_error_key(self):
        """QA review, PR #758, finding #4: a successful item_result is
        `{**query, "data": ...}` — if the caller's own query dict already carried a
        stray "error" key (e.g. a resubmitted prior-failure entry), the old
        `"error" in item_result` check misreported a genuinely successful fetch as
        outcome="error". Covered here via report_progress's own message text, since
        the returned result itself doesn't carry the outcome label directly."""
        ctx = self._ctx([["A"]])
        ctx.report_progress = AsyncMock()
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1", "error": "stale"}],
            ctx=ctx,
        )
        assert result[0]["data"] == [["A"]]
        assert ": ok" in ctx.report_progress.await_args_list[0].args[2]

    async def test_oversized_result_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx([["x" * 1000]])
        with pytest.raises(ValueError, match="safety cap"):
            await _data_tools["get_multiple_sheet_data"](
                queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1"}], ctx=ctx
            )

    async def test_local_path_bypasses_cap_and_writes_results(self, tmp_path, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx([["x" * 1000]])
        dest = tmp_path / "out.json"
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1"}],
            local_path=str(dest),
            ctx=ctx,
        )
        assert result["local_path"] == str(dest)
        assert result["query_count"] == 1
        written = json.loads(dest.read_text())
        assert written[0]["data"] == [["x" * 1000]]

    async def test_reports_progress_per_query(self):
        """#355: extends #316/#319's per-item ctx.report_progress pattern to
        get_multiple_sheet_data's concurrent fetches."""
        ctx = self._ctx([["A"]])
        ctx.report_progress = AsyncMock()
        await _data_tools["get_multiple_sheet_data"](
            queries=[
                {"spreadsheet_id": "abc", "sheet": "Sheet1"},
                {"spreadsheet_id": "xyz", "sheet": "Sheet2"},
            ],
            ctx=ctx,
        )
        assert ctx.report_progress.await_count == 2
        completed_values = sorted(c.args[0] for c in ctx.report_progress.await_args_list)
        assert completed_values == [1, 2]
        for c in ctx.report_progress.await_args_list:
            assert c.args[1] == 2  # total queries
            assert ": ok" in c.args[2]

    async def test_report_progress_failure_does_not_demote_a_successful_fetch(self):
        """PR #351's review established this guard for download_folder/sync_folder:
        a broken notification channel must not turn an already-successful item into
        a failure. #355 extends the same pattern here."""
        ctx = self._ctx([["A"]])
        ctx.report_progress = AsyncMock(side_effect=RuntimeError("connection dropped"))
        result = await _data_tools["get_multiple_sheet_data"](
            queries=[{"spreadsheet_id": "abc", "sheet": "Sheet1"}],
            ctx=ctx,
        )
        assert "error" not in result[0]
        assert result[0]["data"] == [["A"]]


class TestGetMultipleSpreadsheetSummary:
    """Response-size cap and local_path parity with get_multiple_sheet_data (QA finding, #183)."""

    def _ctx(self, spreadsheet_meta, values):
        sheets_service = MagicMock()
        sheets_service.spreadsheets.return_value.get.return_value.execute.return_value = (
            spreadsheet_meta
        )
        sheets_service.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": values
        }
        ctx = _make_ctx(sheets_service=sheets_service, drive_service=MagicMock())
        lc = ctx.request_context.lifespan_context
        lc.cache.get_sheets.return_value = None
        lc.cache.get_title.return_value = None
        lc.sheet_data_cache.get.return_value = None
        return ctx

    def _spreadsheet_meta(self, title="Big"):
        return {
            "properties": {"title": title},
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": 0}}],
        }

    async def test_oversized_result_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx(self._spreadsheet_meta(), [["x" * 1000]])
        with pytest.raises(ValueError, match="safety cap"):
            await _data_tools["get_multiple_spreadsheet_summary"](spreadsheet_ids=["abc"], ctx=ctx)

    async def test_local_path_bypasses_cap_and_writes_results(self, tmp_path, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx(self._spreadsheet_meta(), [["x" * 1000]])
        dest = tmp_path / "out.json"
        result = await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc"], local_path=str(dest), ctx=ctx
        )
        assert result["local_path"] == str(dest)
        assert result["spreadsheet_count"] == 1
        written = json.loads(dest.read_text())
        assert written[0]["title"] == "Big"

    async def test_short_result_does_not_hide_rows_below_a_gap(self, tmp_path):
        """PR #788 QA round 1 (live-confirmed): a values().get on A1:5 that comes back
        short only means rows up to 5 are trailing-empty — data past a gap of empty
        rows can still exist. A later rows_to_fetch=20 must refetch, not be served
        the short cached result."""
        ctx = self._ctx(self._spreadsheet_meta(), [])
        lc = ctx.request_context.lifespan_context
        lc.sheet_data_cache = SheetDataCache(
            db_path=str(tmp_path / "c.db"), ttl=60, principal="test"
        )
        values_get = lc.sheets_service.spreadsheets.return_value.values.return_value.get
        values_get.return_value.execute.side_effect = [
            {"values": [["H"], ["r2"]]},  # A1:5 — rows 3-5 empty
            {"values": [["H"], ["r2"]] + [[]] * 7 + [["row10"]]},  # A1:20
        ]
        await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc"], rows_to_fetch=5, ctx=ctx
        )
        result = await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc"], rows_to_fetch=20, ctx=ctx
        )
        assert values_get.return_value.execute.call_count == 2
        assert result[0]["sheets"][0]["first_rows"][-1] == ["row10"]

    def _ctx_with_real_caches(self, tmp_path, sheet_count, head):
        """Real structure and data caches; Drive's head revision answers `head`
        (a dict), or raises it (an exception)."""
        meta = {
            "properties": {"title": "Big"},
            "sheets": [
                {"properties": {"title": f"S{i}", "sheetId": i}} for i in range(sheet_count)
            ],
        }
        ctx = self._ctx(meta, [["H"], ["r"]])
        lc = ctx.request_context.lifespan_context
        db = str(tmp_path / "c.db")
        lc.cache = SheetStructureCache(db_path=db, ttl=60, principal="test")
        lc.sheet_data_cache = SheetDataCache(db_path=db, ttl=60, principal="test")
        head_get = lc.drive_service.revisions.return_value.get
        if isinstance(head, Exception):
            head_get.return_value.execute.side_effect = head
        else:
            head_get.return_value.execute.return_value = head
        return ctx, lc, head_get

    async def test_current_entries_served_after_one_head_read(self, tmp_path):
        """#1790: one head-revision read covers the structure and every sheet's
        data; an unchanged head serves them all without a Sheets call."""
        ctx, lc, head_get = self._ctx_with_real_caches(
            tmp_path, 3, {"id": "4", "modifiedTime": "t"}
        )
        summary = _data_tools["get_multiple_spreadsheet_summary"]
        await summary(spreadsheet_ids=["abc"], ctx=ctx)
        spreadsheets = lc.sheets_service.spreadsheets.return_value
        assert spreadsheets.values.return_value.get.return_value.execute.call_count == 3
        result = await summary(spreadsheet_ids=["abc"], ctx=ctx)
        assert head_get.return_value.execute.call_count == 2  # one per call
        assert spreadsheets.get.return_value.execute.call_count == 1
        assert spreadsheets.values.return_value.get.return_value.execute.call_count == 3
        assert [s["headers"] for s in result[0]["sheets"]] == [["H"]] * 3

    async def test_moved_head_refetches_structure_and_data(self, tmp_path):
        ctx, lc, head_get = self._ctx_with_real_caches(
            tmp_path, 2, {"id": "4", "modifiedTime": "t"}
        )
        summary = _data_tools["get_multiple_spreadsheet_summary"]
        await summary(spreadsheet_ids=["abc"], ctx=ctx)
        head_get.return_value.execute.return_value = {"id": "5", "modifiedTime": "t2"}
        await summary(spreadsheet_ids=["abc"], ctx=ctx)
        spreadsheets = lc.sheets_service.spreadsheets.return_value
        assert spreadsheets.get.return_value.execute.call_count == 2
        assert spreadsheets.values.return_value.get.return_value.execute.call_count == 4

    @staticmethod
    def _http_404():
        resp = MagicMock()
        resp.status = 404
        return HttpError(resp=resp, content=b"{}")

    async def test_viewer_is_served_by_modified_time(self, tmp_path):
        """PR #1820 QA round 1: a viewer can't read the head revision (Drive
        answers 404), so its lookups fall back to modifiedTime and keep the cache:
        the second call makes no Sheets request."""
        ctx, lc, _ = self._ctx_with_real_caches(tmp_path, 2, self._http_404())
        files_get = lc.drive_service.files.return_value.get
        files_get.return_value.execute.return_value = {"modifiedTime": "m1"}
        summary = _data_tools["get_multiple_spreadsheet_summary"]
        await summary(spreadsheet_ids=["abc"], ctx=ctx)
        result = await summary(spreadsheet_ids=["abc"], ctx=ctx)
        spreadsheets = lc.sheets_service.spreadsheets.return_value
        assert spreadsheets.get.return_value.execute.call_count == 1
        assert spreadsheets.values.return_value.get.return_value.execute.call_count == 2
        assert files_get.return_value.execute.call_count == 2  # one per call
        assert [s["headers"] for s in result[0]["sheets"]] == [["H"], ["H"]]

    async def test_refused_check_reads_everything_live_and_stores_nothing(self, tmp_path):
        """Both reads refused (no access, or the file is gone): every call reads the
        structure and each sheet live, and none of it is stored (PR #1820 QA
        round 1), so earlier entries are left as they were."""
        ctx, lc, _ = self._ctx_with_real_caches(tmp_path, 2, self._http_404())
        lc.drive_service.files.return_value.get.return_value.execute.side_effect = self._http_404()
        lc.cache.store("abc", [SheetInfo("Old", 0)], title="Old", source_version="rev:1@t")
        lc.sheet_data_cache.store("abc", 0, ["Old"], [], 5, source_version="rev:1@t")
        summary = _data_tools["get_multiple_spreadsheet_summary"]
        await summary(spreadsheet_ids=["abc"], ctx=ctx)
        result = await summary(spreadsheet_ids=["abc"], ctx=ctx)
        spreadsheets = lc.sheets_service.spreadsheets.return_value
        assert spreadsheets.get.return_value.execute.call_count == 2
        assert spreadsheets.values.return_value.get.return_value.execute.call_count == 4
        assert result[0]["title"] == "Big"
        assert [s["headers"] for s in result[0]["sheets"]] == [["H"], ["H"]]
        assert lc.cache.get_title("abc", current_version="rev:1@t") == "Old"
        old_data = lc.sheet_data_cache.get("abc", 0, 5, current_version="rev:1@t")
        assert old_data is not None and old_data["headers"] == ["Old"]

    async def test_reports_progress_per_spreadsheet(self):
        """#355: extends #316/#319's per-item ctx.report_progress pattern to
        get_multiple_spreadsheet_summary's concurrent fetches."""
        ctx = self._ctx(self._spreadsheet_meta(), [["A"]])
        ctx.report_progress = AsyncMock()
        await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc", "xyz"], ctx=ctx
        )
        assert ctx.report_progress.await_count == 2
        completed_values = sorted(c.args[0] for c in ctx.report_progress.await_args_list)
        assert completed_values == [1, 2]
        for c in ctx.report_progress.await_args_list:
            assert c.args[1] == 2  # total spreadsheets
            assert ": ok" in c.args[2]

    async def test_progress_outcome_reflects_a_per_sheet_error(self):
        """QA review, PR #758, finding #2: outcome used to check only the
        whole-spreadsheet fetch error (`summary_data["error"]`), never a per-sheet
        error set inside the per-sheet loop — a spreadsheet whose title/sheet-list
        fetch succeeds but whose one sheet's data fetch fails streamed an
        "{id}: ok" progress notification despite the returned summary carrying a
        real per-sheet error."""
        ctx = self._ctx(self._spreadsheet_meta(), [["A"]])
        ctx.report_progress = AsyncMock()
        sheets_service = ctx.request_context.lifespan_context.sheets_service
        sheets_service.spreadsheets.return_value.values.return_value.get.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        result = await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc"], ctx=ctx
        )
        assert result[0]["error"] is None  # whole-spreadsheet fetch itself succeeded
        assert result[0]["sheets"][0]["error"] is not None  # but the one sheet failed
        assert ": error" in ctx.report_progress.await_args_list[0].args[2]

    async def test_report_progress_failure_does_not_demote_a_successful_summary(self):
        """PR #351's review established this guard for download_folder/sync_folder:
        a broken notification channel must not turn an already-successful item into
        a failure. #355 extends the same pattern here."""
        ctx = self._ctx(self._spreadsheet_meta(), [["A"]])
        ctx.report_progress = AsyncMock(side_effect=RuntimeError("connection dropped"))
        result = await _data_tools["get_multiple_spreadsheet_summary"](
            spreadsheet_ids=["abc"], ctx=ctx
        )
        assert result[0]["error"] is None
        assert result[0]["title"] == "Big"


class TestFindInSpreadsheet:
    def _service(self, sheet_titles, values):
        svc = MagicMock()
        svc.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [
                {"properties": {"title": t, "sheetId": i}} for i, t in enumerate(sheet_titles)
            ]
        }
        svc.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": values
        }
        return svc

    def _ctx(self, sheet_titles, values):
        return _make_ctx(
            sheets_service=self._service(sheet_titles, values),
            cache=MagicMock(
                get_sheets=MagicMock(return_value=None), get_title=MagicMock(return_value=None)
            ),
        )

    async def test_finds_matching_cell(self):
        ctx = self._ctx(["Sheet1"], [["foo", "bar"], ["baz", "foobar"]])
        result = await _data_tools["find_in_spreadsheet"](
            spreadsheet_id="ss1", query="foo", ctx=ctx
        )
        assert {r["cell"] for r in result} == {"A1", "B2"}

    async def test_max_results_caps_match_count_not_size(self):
        # max_results bounds how many matches are returned, not how large each matched
        # value is — a handful of huge matching cells can still blow the size cap.
        ctx = self._ctx(["Sheet1"], [["foo" + "x" * 1000]])
        result = await _data_tools["find_in_spreadsheet"](
            spreadsheet_id="ss1", query="foo", max_results=1, ctx=ctx
        )
        assert len(result) == 1

    async def test_oversized_result_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx(["Sheet1"], [["foo" + "x" * 1000]])
        with pytest.raises(ValueError, match="safety cap"):
            await _data_tools["find_in_spreadsheet"](spreadsheet_id="ss1", query="foo", ctx=ctx)

    async def test_local_path_bypasses_cap_and_writes_results(self, tmp_path, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        ctx = self._ctx(["Sheet1"], [["foo" + "x" * 1000]])
        dest = tmp_path / "out.json"
        result = await _data_tools["find_in_spreadsheet"](
            spreadsheet_id="ss1", query="foo", local_path=str(dest), ctx=ctx
        )
        assert result["local_path"] == str(dest)
        assert result["match_count"] == 1
        written = json.loads(dest.read_text())
        assert len(written) == 1


class TestBatchUpdate:
    """Bug: batch_update only invalidated sheet_data_cache, leaving structure cache stale."""

    def _mock_sheets(self):
        mock = MagicMock()
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": []
        }
        return mock

    async def test_structure_cache_marked_dirty(self):
        mock_cache = MagicMock()
        ctx = _make_ctx(
            sheets_service=self._mock_sheets(),
            cache=mock_cache,
            sheet_data_cache=MagicMock(),
        )
        await _data_tools["batch_update"](
            spreadsheet_id="abc123",
            requests=[{"addSheet": {"properties": {"title": "New Sheet"}}}],
            ctx=ctx,
        )
        mock_cache.mark_dirty.assert_called_once_with("abc123")

    async def test_both_caches_marked_dirty_together(self):
        mock_data_cache = MagicMock()
        ctx = _make_ctx(
            sheets_service=self._mock_sheets(),
            cache=MagicMock(),
            sheet_data_cache=mock_data_cache,
        )
        await _data_tools["batch_update"](
            spreadsheet_id="abc123",
            requests=[{"updateCells": {}}],
            ctx=ctx,
        )
        mock_data_cache.mark_dirty.assert_called_once_with("abc123")


class TestBatchUpdateCells:
    def _service(self, batch_result=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.batchUpdate.return_value.execute.return_value = (
            batch_result or {"totalUpdatedCells": 2}
        )
        return mock

    async def test_writes_multiple_ranges_in_one_call(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, sheet_data_cache=MagicMock())
        result = await _data_tools["batch_update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            ranges={"A1:B2": [[1, 2], [3, 4]]},
            ctx=ctx,
        )
        assert result == {"totalUpdatedCells": 2}
        body = svc.spreadsheets.return_value.values.return_value.batchUpdate.call_args.kwargs[
            "body"
        ]
        assert body["data"] == [{"range": "'Sheet1'!A1:B2", "values": [[1, 2], [3, 4]]}]

    async def test_malformed_range_key_returns_error_not_raw_exception(self):
        # No local validation on these raw caller-supplied range-dict keys (issue #757).
        svc = self._service()
        svc.spreadsheets.return_value.values.return_value.batchUpdate.return_value.execute.side_effect = _bad_range_http_error()
        ctx = _make_ctx(sheets_service=svc, sheet_data_cache=MagicMock())
        result = await _data_tools["batch_update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            ranges={"ZZZZ9999999999999": [[1]]},
            ctx=ctx,
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]

    @pytest.mark.parametrize(
        "ranges",
        [{}, {"A1": []}, {"A1": [[]]}, {"A1": [], "B2": [[], []]}],
        ids=["empty-dict", "empty-values", "empty-row", "several-empty-ranges"],
    )
    async def test_no_cells_returns_error_without_a_call(self, ranges):
        # Sheets answers a batchUpdate with no cells as a success that wrote
        # nothing (checked live), so an empty call must not read as a write (#32).
        svc = self._service()
        cache = MagicMock()
        ctx = _make_ctx(sheets_service=svc, sheet_data_cache=cache)
        result = await _data_tools["batch_update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", ranges=ranges, ctx=ctx
        )
        assert result == {"error": "ranges holds no cells to write"}
        svc.spreadsheets.return_value.values.return_value.batchUpdate.assert_not_called()
        cache.mark_dirty.assert_not_called()

    async def test_empty_range_beside_a_written_one_still_writes(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, sheet_data_cache=MagicMock())
        result = await _data_tools["batch_update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            ranges={"A1": [], "B1": [["x"]]},
            ctx=ctx,
        )
        assert result == {"totalUpdatedCells": 2}
        svc.spreadsheets.return_value.values.return_value.batchUpdate.assert_called_once()


class TestUpdateCells:
    """Rich-text cells (issue #89): a cell value that's a list of
    {"text", "hyperlink"} run dicts builds a textFormatRuns updateCells request
    instead of a plain values().update() write. Mixed calls (plain cells
    alongside rich-text cells) write the plain cells via a values().batchUpdate()
    scoped to just those cell positions rather than the whole rectangle, so the
    rich-text cells are never blanked out and relied on to be overwritten back."""

    def _service(self, sheet_id=0, batch_replies=None, values_batch_result=None):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.update.return_value.execute.return_value = {
            "updatedRange": "Sheet1!A1:A1",
            "updatedCells": 1,
        }
        mock.spreadsheets.return_value.values.return_value.batchUpdate.return_value.execute.return_value = (
            values_batch_result or {"totalUpdatedCells": 1}
        )
        mock.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"title": "Sheet1", "sheetId": sheet_id}}]
        }
        mock.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = (
            batch_replies or {"replies": [{}]}
        )
        return mock

    async def test_plain_values_use_values_update_unchanged(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:B1", data=[["a", "b"]], ctx=ctx
        )
        svc.spreadsheets.return_value.values.return_value.update.assert_called_once()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()
        assert result == {"updatedRange": "Sheet1!A1:A1", "updatedCells": 1}

    async def test_rich_text_cell_builds_text_format_runs(self):
        svc = self._service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "See "}, {"text": "docs", "hyperlink": "https://example.com"}]
        await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", data=[[runs]], ctx=ctx
        )
        # Pure rich-text write — no plain values().update() call needed.
        svc.spreadsheets.return_value.values.return_value.update.assert_not_called()
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        request = body["requests"][0]["updateCells"]
        assert request["range"] == {
            "sheetId": 42,
            "startRowIndex": 0,
            "endRowIndex": 1,
            "startColumnIndex": 0,
            "endColumnIndex": 1,
        }
        cell = request["rows"][0]["values"][0]
        assert cell["userEnteredValue"] == {"stringValue": "See docs"}
        assert cell["userEnteredFormat"] == {"hyperlinkDisplayType": "LINKED"}
        assert cell["textFormatRuns"] == [
            {"format": {}},
            {"startIndex": 4, "format": {"link": {"uri": "https://example.com"}}},
        ]

    async def test_astral_character_run_offset_uses_utf16_units(self):
        # An astral-plane emoji is 1 Python char but 2 UTF-16 units — the second
        # run's startIndex must account for that surrogate pair, not len().
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "🚀"}, {"text": "link", "hyperlink": "https://example.com"}]
        await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", data=[[runs]], ctx=ctx
        )
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        cell = body["requests"][0]["updateCells"]["rows"][0]["values"][0]
        assert cell["textFormatRuns"][1]["startIndex"] == 2

    async def test_mixed_plain_and_rich_text_cells_writes_both(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "link", "hyperlink": "https://example.com"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:B1",
            data=[["plain", runs]],
            ctx=ctx,
        )
        # Whole-rectangle values().update() is never used for a mixed call — it would
        # need to blank the rich-text cell to "" first and rely on the batchUpdate
        # below to overwrite it back.
        svc.spreadsheets.return_value.values.return_value.update.assert_not_called()
        svc.spreadsheets.return_value.values.return_value.batchUpdate.assert_called_once()
        plain_body = svc.spreadsheets.return_value.values.return_value.batchUpdate.call_args.kwargs[
            "body"
        ]
        assert plain_body["data"] == [{"range": "'Sheet1'!A1", "values": [["plain"]]}]
        svc.spreadsheets.return_value.batchUpdate.assert_called_once()
        req_range = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]["requests"][
            0
        ]["updateCells"]["range"]
        assert req_range["startColumnIndex"] == 1
        # Neither call's result is silently dropped.
        assert result == {
            "values_update": {"totalUpdatedCells": 1},
            "rich_text_update": {"replies": [{}]},
        }

    async def test_mixed_cells_invalid_range_returns_error_without_api_call(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "link", "hyperlink": "https://example.com"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="Sheet1!A1:B1",
            data=[["plain", runs]],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.values.return_value.batchUpdate.assert_not_called()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_rich_text_only_invalid_range_returns_error_without_api_call(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "See "}, {"text": "docs", "hyperlink": "https://example.com"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", data=[[runs]], ctx=ctx
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_malformed_run_missing_text_key_returns_error(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            data=[[[{"hyperlink": "https://example.com"}]]],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()
        svc.spreadsheets.return_value.values.return_value.update.assert_not_called()

    async def test_run_with_non_string_text_returns_error(self):
        # A wrong-typed "text" value (e.g. None) used to reach _build_rich_text_cell
        # and crash with an unhandled TypeError instead of a clean error response.
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            data=[[[{"text": None}]]],
            ctx=ctx,
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_empty_run_list_returns_error(self):
        # [] used to pass validation (nothing to iterate) and silently clear the
        # cell instead of erroring.
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", data=[[[]]], ctx=ctx
        )
        assert "error" in result
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_empty_data_returns_error(self):
        svc = self._service()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", data=[], ctx=ctx
        )
        assert result == {"error": "data cannot be empty"}
        svc.spreadsheets.return_value.values.return_value.update.assert_not_called()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_sheet_not_found_returns_error(self):
        svc = self._service()
        svc.spreadsheets.return_value.get.return_value.execute.return_value = {"sheets": []}
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Missing",
            range="A1",
            data=[[[{"text": "x"}]]],
            ctx=ctx,
        )
        assert result == {"error": "Sheet 'Missing' not found"}

    async def test_plain_only_malformed_range_returns_error_not_raw_exception(self):
        # The plain-only fast path never locally validates `range` (issue #757) —
        # relies entirely on the Sheets API's own rejection, which must not leak
        # uncaught.
        svc = self._service()
        svc.spreadsheets.return_value.values.return_value.update.return_value.execute.side_effect = _bad_range_http_error()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="ZZZZ9999999999999",
            data=[["a"]],
            ctx=ctx,
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]

    async def test_rich_text_only_updatecells_httperror_returns_error(self):
        # updateCells doesn't auto-expand the grid the way values API calls do —
        # _parse_a1_notation_or_error only validates A1 *syntax*, not real grid
        # bounds, so an out-of-bounds index still reaches the API raw (issue #757).
        svc = self._service(sheet_id=42)
        svc.spreadsheets.return_value.batchUpdate.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "x"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", data=[[runs]], ctx=ctx
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]

    async def test_mixed_cells_rich_text_httperror_preserves_plain_success(self):
        # A mixed call makes two independent API calls (issue #380) — one failing
        # must not silently drop the other's already-successful result (issue #757
        # QA round 1: a naive "return error immediately" fix would have done exactly
        # that for this branch specifically).
        svc = self._service(sheet_id=42)
        svc.spreadsheets.return_value.batchUpdate.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "link", "hyperlink": "https://example.com"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:B1",
            data=[["plain", runs]],
            ctx=ctx,
        )
        assert result["values_update"] == {"totalUpdatedCells": 1}
        assert "error" in result["rich_text_update"]
        assert "Unable to parse range" in result["rich_text_update"]["error"]

    async def test_mixed_cells_plain_httperror_still_attempts_rich_text(self):
        # The inverse of the case above — the plain-cell batchUpdate failing must
        # not skip the independent rich-text write.
        svc = self._service(sheet_id=42)
        svc.spreadsheets.return_value.values.return_value.batchUpdate.return_value.execute.side_effect = _bad_range_http_error()
        ctx = _make_ctx(sheets_service=svc, cache=None, sheet_data_cache=MagicMock())
        runs = [{"text": "link", "hyperlink": "https://example.com"}]
        result = await _data_tools["update_cells"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1:B1",
            data=[["plain", runs]],
            ctx=ctx,
        )
        assert "error" in result["values_update"]
        assert "Unable to parse range" in result["values_update"]["error"]
        assert result["rich_text_update"] == {"replies": [{}]}
        svc.spreadsheets.return_value.batchUpdate.assert_called_once()


class TestClearValues:
    def _sheets_service(self):
        mock = MagicMock()
        mock.spreadsheets.return_value.values.return_value.clear.return_value.execute.return_value = {
            "spreadsheetId": "ss1",
            "clearedRange": "Sheet1!A1:Z1000",
        }
        return mock

    def _clear_call_kwargs(self, svc):
        return svc.spreadsheets.return_value.values.return_value.clear.call_args.kwargs

    async def test_with_range_builds_full_range(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["clear_values"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1:D10", ctx=ctx
        )
        kw = self._clear_call_kwargs(svc)
        assert kw["range"] == "'Sheet1'!A1:D10"
        assert kw["spreadsheetId"] == "ss1"

    async def test_without_range_uses_sheet_name_only(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["clear_values"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        kw = self._clear_call_kwargs(svc)
        assert kw["range"] == "'Sheet1'"
        assert "!" not in kw["range"]

    async def test_sheet_name_with_spaces_is_quoted(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["clear_values"](
            spreadsheet_id="ss1", sheet="My Data", range="A1:B5", ctx=ctx
        )
        kw = self._clear_call_kwargs(svc)
        assert kw["range"].startswith("'My Data'!")

    async def test_cell_reference_shaped_sheet_name_is_quoted(self):
        # A bare "Q1" is cell Q1 of the first sheet: the clear hit that cell and
        # left the Q1 tab untouched (#1792, confirmed live).
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc)
        await _data_tools["clear_values"](spreadsheet_id="ss1", sheet="Q1", ctx=ctx)
        assert self._clear_call_kwargs(svc)["range"] == "'Q1'"

    async def test_malformed_range_returns_error_not_raw_exception(self):
        # No local range validation on this raw caller-supplied string (issue #757).
        svc = self._sheets_service()
        svc.spreadsheets.return_value.values.return_value.clear.return_value.execute.side_effect = (
            _bad_range_http_error()
        )
        ctx = _make_ctx(sheets_service=svc)
        result = await _data_tools["clear_values"](
            spreadsheet_id="ss1", sheet="Sheet1", range="ZZZZ9999999999999", ctx=ctx
        )
        assert "error" in result
        assert "Unable to parse range" in result["error"]
