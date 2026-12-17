"""Tests for tools/sheets/validation.py (add, get and clear data validation)."""

from itertools import groupby
from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools.sheets import validation as sheets_validation_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_validation_module.register(_tool)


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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
            spreadsheet_id="ss1",
            sheet="Sheet1",
            range="A1",
            condition_type=condition_type,
            values=["ab"] if condition_type.startswith("TEXT_") else None,
            ctx=ctx,
        )
        assert result["error"].startswith(f"Invalid condition_type '{condition_type}'")
        assert condition_type not in sheets_validation_module._CONDITION_SPECS
        svc.spreadsheets.return_value.get.assert_not_called()
        svc.spreadsheets.return_value.batchUpdate.assert_not_called()

    async def test_value_count_mismatch_returns_error_without_api_call(self):
        """Issue #366 — the exact case from the issue body: NUMBER_BETWEEN
        with only 1 value used to reach the real Sheets API and get a 400
        back; now caught locally before any API call."""
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
                result = await _tools["add_data_validation"](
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
                result = await _tools["add_data_validation"](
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
        assert set(sheets_validation_module._CONDITION_SPECS) == set(
            sheets_validation_module._VALID_CONDITION_TYPES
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
        normalized_doc = " ".join(sheets_validation_module._ADD_DATA_VALIDATION_DOCSTRING.split())
        specs = sheets_validation_module._CONDITION_SPECS
        for _, entries_iter in groupby(specs.items(), key=lambda kv: kv[1].group):
            entries = list(entries_iter)
            types = [condition_type for condition_type, _ in entries]
            spec = entries[0][1]
            expected = sheets_validation_module._render_condition_group(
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
        doc = sheets_validation_module._ADD_DATA_VALIDATION_DOCSTRING
        for line in doc.splitlines():
            types_on_line = [
                condition_type
                for condition_type in sheets_validation_module._CONDITION_SPECS
                if f'"{condition_type}"' in line
            ]
            groups_on_line = {
                sheets_validation_module._CONDITION_SPECS[condition_type].group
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

        wrapped = _timed(_tools["add_data_validation"])
        assert wrapped.__doc__ == sheets_validation_module._ADD_DATA_VALIDATION_DOCSTRING

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["add_data_validation"](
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
        result = await _tools["add_data_validation"](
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
        result = await _tools["get_data_validation"](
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
        result = await _tools["get_data_validation"](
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
        result = await _tools["get_data_validation"](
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
        result = await _tools["get_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A1", ctx=ctx
        )
        assert result == []

    async def test_sheet_not_found_returns_error_not_raw_http_error(self):
        """PR #361 review (TC-S100): a nonexistent sheet used to raise a raw
        HttpError straight through to the client instead of the clean
        {"error": ...} every sibling tool in this file already returns."""
        svc = self._sheets_service(grid_data=None, sheet_exists=False)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["get_data_validation"](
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
        await _tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="A2:A100", ctx=ctx
        )
        req = self._set_data_validation_request(svc)
        assert "rule" not in req

    async def test_range_maps_to_grid_range_indices(self):
        svc = self._sheets_service(sheet_id=42)
        ctx = _make_ctx(sheets_service=svc, cache=None)
        await _tools["clear_data_validation"](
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
        result = await _tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Missing", range="A1", ctx=ctx
        )
        assert result == {"error": "Sheet 'Missing' not found"}

    async def test_invalid_range_returns_error_without_api_call(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["clear_data_validation"](
            spreadsheet_id="ss1", sheet="Sheet1", range="Sheet1!A1", ctx=ctx
        )
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called
