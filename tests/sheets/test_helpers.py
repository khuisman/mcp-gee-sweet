from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.cache import SheetInfo, SheetStructureCache
from mcp_gee_sweet.tools.sheets import formatting, validation, view
from mcp_gee_sweet.tools.sheets.helpers import (
    _column_index_to_letter,
    _get_sheet_id,
    _get_sheet_index,
    _letter_to_column_index,
    _parse_a1_notation,
    _quote_sheet_name,
)

from ..fakes import FakeSheetsService
from .tool_registry import _make_ctx, _make_tool_registry


class TestQuoteSheetName:
    """A tab name is always quoted (#1792): a bare name shaped like a cell
    reference is read by Sheets as that cell of the first sheet."""

    @pytest.mark.parametrize("name", ["Q1", "S28", "A1", "FY24", "R1C1", "XFD1048576"])
    def test_cell_reference_shaped_name_is_quoted(self, name):
        assert _quote_sheet_name(name) == f"'{name}'"

    @pytest.mark.parametrize("name", ["Sheet1", "Sales", "data_2024"])
    def test_word_only_name_is_quoted(self, name):
        assert _quote_sheet_name(name) == f"'{name}'"

    def test_name_with_spaces_is_quoted(self):
        assert _quote_sheet_name("My Data") == "'My Data'"

    def test_single_quote_inside_is_doubled(self):
        assert _quote_sheet_name("Bob's Q1") == "'Bob''s Q1'"


class TestColumnIndexToLetter:
    def test_single_letters(self):
        assert _column_index_to_letter(0) == "A"
        assert _column_index_to_letter(25) == "Z"

    def test_double_letters(self):
        assert _column_index_to_letter(26) == "AA"
        assert _column_index_to_letter(27) == "AB"
        assert _column_index_to_letter(51) == "AZ"
        assert _column_index_to_letter(52) == "BA"

    def test_triple_letters(self):
        assert _column_index_to_letter(702) == "AAA"


class TestLetterToColumnIndex:
    def test_single_letters(self):
        assert _letter_to_column_index("A") == 0
        assert _letter_to_column_index("Z") == 25

    def test_double_letters(self):
        assert _letter_to_column_index("AA") == 26
        assert _letter_to_column_index("AB") == 27
        assert _letter_to_column_index("AZ") == 51
        assert _letter_to_column_index("BA") == 52

    def test_case_insensitive(self):
        assert _letter_to_column_index("a") == _letter_to_column_index("A")
        assert _letter_to_column_index("aa") == _letter_to_column_index("AA")

    def test_roundtrip(self):
        for i in range(200):
            assert _letter_to_column_index(_column_index_to_letter(i)) == i


class TestParseA1Notation:
    @pytest.mark.parametrize(
        "range_str",
        [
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
            "A\u0661",
            "\u212a1",
        ],
    )
    def test_missing_incompatible_or_non_ascii_bounds_raise(self, range_str):
        with pytest.raises(ValueError, match="Invalid A1 notation"):
            _parse_a1_notation(range_str)

    def test_invalid_newline_is_visible_in_error(self):
        with pytest.raises(ValueError) as exc:
            _parse_a1_notation("A1\n")
        assert str(exc.value) == "Invalid A1 notation: 'A1\\n'"

    def test_cell_to_row_range(self):
        assert _parse_a1_notation("b2:5") == {
            "startColumnIndex": 1,
            "startRowIndex": 1,
            "endRowIndex": 5,
        }

    @pytest.mark.parametrize("range_str", [":", "A1\n", "1:2\n", "B:D\n"])
    def test_incomplete_or_trailing_newline_range_raises(self, range_str):
        with pytest.raises(ValueError, match="Invalid A1 notation"):
            _parse_a1_notation(range_str)

    def test_single_cell(self):
        result = _parse_a1_notation("A1")
        assert result["startColumnIndex"] == 0
        assert result["startRowIndex"] == 0
        assert result["endColumnIndex"] == 1
        assert result["endRowIndex"] == 1

    def test_range(self):
        result = _parse_a1_notation("A1:C3")
        assert result["startColumnIndex"] == 0
        assert result["startRowIndex"] == 0
        assert result["endColumnIndex"] == 3  # exclusive
        assert result["endRowIndex"] == 3  # exclusive

    def test_column_only(self):
        result = _parse_a1_notation("B")
        assert result["startColumnIndex"] == 1
        assert result["endColumnIndex"] == 2
        assert "startRowIndex" not in result

    def test_row_range_only(self):
        result = _parse_a1_notation("1:3")
        assert result["startRowIndex"] == 0
        assert result["endRowIndex"] == 3
        assert "startColumnIndex" not in result

    def test_column_range_only(self):
        result = _parse_a1_notation("A:C")
        assert result["startColumnIndex"] == 0
        assert result["endColumnIndex"] == 3  # exclusive
        assert "startRowIndex" not in result

    def test_open_ended_range(self):
        # B2:D — colon present but no end row; endRowIndex should be absent (open-ended)
        result = _parse_a1_notation("B2:D")
        assert result["startColumnIndex"] == 1
        assert result["startRowIndex"] == 1
        assert result["endColumnIndex"] == 4  # exclusive
        assert "endRowIndex" not in result

    def test_multi_letter_column(self):
        result = _parse_a1_notation("AA1:AB2")
        assert result["startColumnIndex"] == 26
        assert result["endColumnIndex"] == 28  # exclusive

    def test_invalid_notation_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("Sheet1!A1")

    def test_invalid_empty_string_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("")

    def test_invalid_garbage_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("??!!")

    def test_row_zero_raises(self):
        # The regex's bare \d+ matches "0", but row 0 isn't valid 1-based A1
        # notation — int(start_row) - 1 would silently compute -1 and reach
        # the Sheets API as a raw HttpError instead (issue #747 QA round 1).
        with pytest.raises(ValueError):
            _parse_a1_notation("A0")

    def test_end_row_zero_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("A1:A0")

    def test_inverted_row_range_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("A5:A2")

    def test_zero_width_row_range_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("A5:A4")

    def test_inverted_column_range_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("C1:A1")

    def test_zero_width_column_range_raises(self):
        with pytest.raises(ValueError):
            _parse_a1_notation("B1:A1")

    def test_last_column_and_row_accepted(self):
        # ZZZ is column 18,278 and row 10,000,000 is the most a sheet can hold.
        assert _parse_a1_notation("ZZZ10000000") == {
            "startColumnIndex": 18277,
            "endColumnIndex": 18278,
            "startRowIndex": 9999999,
            "endRowIndex": 10000000,
        }

    def test_leading_zero_row_accepted(self):
        assert _parse_a1_notation("A01") == _parse_a1_notation("A1")

    @pytest.mark.parametrize(
        "range_str",
        ["AAAA1", "ZZZZZZZZ1", "A1:AAAA2", "AAAA", "A:AAAA", "A1:AAAA"],
    )
    def test_column_beyond_zzz_raises(self, range_str):
        with pytest.raises(ValueError, match="Invalid A1 notation: column is beyond ZZZ"):
            _parse_a1_notation(range_str)

    @pytest.mark.parametrize(
        "range_str",
        ["A10000001", "A99999999999", "1:10000001", "A1:B10000001", "A1:10000001", "10000001"],
    )
    def test_row_beyond_limit_raises(self, range_str):
        with pytest.raises(ValueError, match="Invalid A1 notation: row is beyond 10,000,000"):
            _parse_a1_notation(range_str)

    def test_row_over_int_digit_limit_keeps_prefix(self):
        # int() refuses a string over 4300 digits with its own ValueError,
        # which would lack the "Invalid A1 notation" prefix (#955).
        with pytest.raises(ValueError, match="Invalid A1 notation: row is beyond"):
            _parse_a1_notation("A" + "9" * 5000)

    def test_all_zero_row_raises(self):
        with pytest.raises(ValueError, match="row must be 1 or greater"):
            _parse_a1_notation("A000")


_ONE_OTHER_SHEET = {"sheets": [{"properties": {"title": "Other", "sheetId": 0}}]}
_TWO_SHEETS = {
    "sheets": [
        {"properties": {"title": "Sheet1", "sheetId": 0, "index": 0}},
        {"properties": {"title": "Sheet2", "sheetId": 123456, "index": 1}},
    ]
}


def _raising_service() -> FakeSheetsService:
    """Simulates a transient API failure (rate limit, timeout, auth hiccup)."""
    return FakeSheetsService(exception=TimeoutError("simulated transient API failure"))


def _empty_service() -> FakeSheetsService:
    """A real API response where the sheet genuinely doesn't exist."""
    return FakeSheetsService(result=_ONE_OTHER_SHEET)


def _matching_service() -> FakeSheetsService:
    """A real API response with more than one sheet, so a happy-path lookup
    exercises picking the right match rather than trivially returning the
    only entry present."""
    return FakeSheetsService(result=_TWO_SHEETS)


class TestGetSheetIdExceptionPropagation:
    """Regression test for issue #384: _get_sheet_id used to catch every
    exception and return None, the same value returned for a genuine
    "sheet not found" — so callers misreported transient API failures as
    a missing sheet. It should now let those exceptions propagate."""

    async def test_no_cache_transient_api_error_propagates(self):
        with pytest.raises(TimeoutError):
            await _get_sheet_id(_raising_service(), "sid", "Sheet1")

    async def test_no_cache_genuine_missing_sheet_still_returns_none(self):
        sheet_id = await _get_sheet_id(_empty_service(), "sid", "Sheet1")
        assert sheet_id is None

    async def test_no_cache_matching_sheet_returns_its_id(self):
        """Happy-path coverage (PR #442 review, issue #442) — the existing
        exception-propagation/not-found tests never exercised a genuine
        match, so a bug in the match/return logic itself (wrong dict key,
        returning the wrong sheet's id) would have passed unnoticed."""
        sheet_id = await _get_sheet_id(_matching_service(), "sid", "Sheet2")
        assert sheet_id == 123456

    async def test_with_cache_matching_sheet_returns_its_id(self):
        # _raising_service() here proves the cache path never touches the
        # API at all for a fresh, matching cache entry — if it did, this
        # would raise TimeoutError instead of returning.
        cache = SheetStructureCache(db_path=":memory:", ttl=1000, principal="test")
        cache.store(
            "sid",
            [SheetInfo(title="Sheet1", sheet_id=0), SheetInfo(title="Sheet2", sheet_id=123456)],
        )
        sheet_id = await _get_sheet_id(_raising_service(), "sid", "Sheet2", cache)
        assert sheet_id == 123456

    async def test_with_cache_transient_api_error_propagates(self):
        cache = SheetStructureCache(db_path=":memory:", ttl=1000, principal="test")
        with pytest.raises(TimeoutError):
            await _get_sheet_id(_raising_service(), "sid", "Sheet1", cache)

    async def test_with_cache_stale_fallback_still_returns_none_for_missing_sheet(self):
        # A stale cache entry exists but doesn't contain "Missing" — the API
        # refetch fails, fetch_sheets() falls back to serving the stale
        # entry (its own documented behavior), and the sheet genuinely isn't
        # in it, so _get_sheet_id should still resolve to None, not raise.
        cache = SheetStructureCache(db_path=":memory:", ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Other", sheet_id=0)])
        cache.mark_dirty("sid")  # force a refetch attempt that will fail

        sheet_id = await _get_sheet_id(_raising_service(), "sid", "Missing", cache)

        assert sheet_id is None


class TestGetSheetIndexExceptionPropagation:
    """Regression test for issue #391: _get_sheet_index had the same
    catch-and-swallow bug #384 fixed in _get_sheet_id — it caught every
    exception and returned None, the same value returned for a genuine
    "sheet not found". It should now let those exceptions propagate."""

    async def test_transient_api_error_propagates(self):
        with pytest.raises(TimeoutError):
            await _get_sheet_index(_raising_service(), "sid", 0)

    async def test_genuine_missing_sheet_still_returns_none(self):
        sheet_index = await _get_sheet_index(_empty_service(), "sid", 999)
        assert sheet_index is None

    async def test_matching_sheet_returns_its_index(self):
        """Happy-path coverage (PR #442 review, issue #442) — same gap as
        TestGetSheetIdExceptionPropagation above."""
        sheet_index = await _get_sheet_index(_matching_service(), "sid", 123456)
        assert sheet_index == 1


# The tools that build a GridRange through _resolve_grid_range.
_grid_range_tool, _grid_range_tools = _make_tool_registry()
formatting.register(_grid_range_tool)
validation.register(_grid_range_tool)
view.register(_grid_range_tool)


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
        result = await _grid_range_tools[tool_name](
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
        await _grid_range_tools[tool_name](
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


class TestGetSheetIdCallSitesForwardDriveService:
    """Static regression guard: every _get_sheet_id() call in tools/sheets/ must
    forward drive_service as its 5th argument.

    PR #284 fixed cache poisoning caused by a missing drive_service (it silently
    disables modifiedTime staleness checks for all readers of that spreadsheet).
    duplicate_sheet reintroduced the bug by omitting the argument (caught in
    review of PR #286) — this scans all call sites so a future tool can't drop
    it again without a test failing.
    """

    async def test_all_call_sites_pass_drive_service(self):
        import importlib
        import inspect
        import pkgutil
        import re

        from mcp_gee_sweet.tools import sheets

        # Every module in the package, so a tool added to any of them is checked.
        source = "".join(
            inspect.getsource(importlib.import_module(f"{sheets.__name__}.{module.name}"))
            for module in pkgutil.iter_modules(sheets.__path__)
        )
        calls = re.findall(r"_get_sheet_id\(([^)]*)\)", source)
        assert len(calls) >= 12, (
            f"expected at least 12 _get_sheet_id call sites, found {len(calls)}"
        )
        for call_args in calls:
            assert "drive_service" in call_args, (
                f"_get_sheet_id call missing drive_service: {call_args}"
            )
