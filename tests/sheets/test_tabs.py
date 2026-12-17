"""Tests for tools/sheets/tabs.py (list, create, delete, rename and copy a sheet tab)."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from mcp_gee_sweet.cache import SheetInfo
from mcp_gee_sweet.tools.sheets import tabs as sheets_tabs_module

from .tool_registry import _make_ctx, _make_tool_registry

_tool, _tools = _make_tool_registry()
sheets_tabs_module.register(_tool)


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
        return await _tools["copy_sheet"](ctx=ctx, **{**args, **kwargs})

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


class TestCopySheetInPlace:
    """copy_sheet with no destination is duplicateSheet (#1526)."""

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

    async def _call(self, svc, cache=None, **kwargs):
        ctx = _make_ctx(sheets_service=svc, cache=cache or self._cache_with_sheet(sheet_id=7))
        args = {"spreadsheet_id": "ss1", "sheet": "Sheet1"}
        return await _tools["copy_sheet"](ctx=ctx, **{**args, **kwargs})

    async def test_sends_duplicate_sheet_request_with_source_id(self):
        svc = self._sheets_service(sheet_id=7, source_index=0)
        await self._call(svc)
        assert self._request(svc)["sourceSheetId"] == 7
        assert not svc.spreadsheets.return_value.sheets.return_value.copyTo.called

    async def test_new_name_included_when_given(self):
        svc = self._sheets_service(sheet_id=7)
        await self._call(svc, new_name="My Copy")
        assert self._request(svc)["newSheetName"] == "My Copy"

    async def test_insert_index_included_when_given(self):
        svc = self._sheets_service(sheet_id=7)
        await self._call(svc, insert_index=3)
        assert self._request(svc)["insertSheetIndex"] == 3

    async def test_explicit_insert_index_skips_source_index_lookup(self):
        """When the caller supplies insert_index, no extra API call is needed to
        compute a default — the direct spreadsheets().get() (used only for that
        lookup) must not be invoked."""
        svc = self._sheets_service(sheet_id=7)
        await self._call(svc, insert_index=3)
        assert not svc.spreadsheets.return_value.get.called

    async def test_negative_insert_index_copies_nothing(self):
        svc = self._sheets_service(sheet_id=7)
        result = await self._call(svc, insert_index=-2)
        assert result == {"error": "insert_index must be non-negative, got -2"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_new_name_omitted_when_not_given(self):
        svc = self._sheets_service(sheet_id=7)
        await self._call(svc)
        assert "newSheetName" not in self._request(svc)

    async def test_insert_index_defaults_to_immediately_after_source(self):
        """Matches Sheets' native UI 'Duplicate' behavior: the copy lands right
        after the source tab. The Sheets API's own default (observed via live
        QA) is index 0 regardless of source position, so this must be computed
        and passed explicitly rather than relying on the API's default."""
        svc = self._sheets_service(sheet_id=7, source_index=2)
        await self._call(svc)
        assert self._request(svc)["insertSheetIndex"] == 3

    async def test_insert_index_omitted_when_source_index_lookup_fails(self):
        svc = self._sheets_service(sheet_id=7)
        svc.spreadsheets.return_value.get.return_value.execute.return_value = {"sheets": []}
        await self._call(svc)
        assert "insertSheetIndex" not in self._request(svc)

    async def test_returns_new_sheet_info(self):
        svc = self._sheets_service(
            sheet_id=7, reply_props={"sheetId": 99, "title": "Copy of Sheet1", "index": 2}
        )
        result = await self._call(svc)
        assert result == {
            "sheetId": 99,
            "title": "Copy of Sheet1",
            "index": 2,
            "spreadsheetId": "ss1",
        }

    async def test_returns_error_when_source_sheet_not_found(self):
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(title="Other", sheet_id=7)
        result = await self._call(svc, cache=cache, sheet="Missing")
        assert result == {"error": "Sheet 'Missing' not found"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_marks_cache_dirty_on_success(self):
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(sheet_id=7)
        await self._call(svc, cache=cache)
        cache.mark_dirty.assert_called_with("ss1")

    async def test_forwards_drive_service_to_get_sheet_id(self, monkeypatch):
        """Regression: this call site omitted drive_service, reintroducing the
        cache-poisoning bug fixed in #284 (modified_time silently disabled for
        all subsequent readers of the spreadsheet)."""
        svc = self._sheets_service(sheet_id=7)
        cache = self._cache_with_sheet(sheet_id=7)
        drive_svc = MagicMock()
        ctx = _make_ctx(sheets_service=svc, cache=cache, drive_service=drive_svc)
        mock_get_sheet_id = AsyncMock(return_value=7)
        monkeypatch.setattr(sheets_tabs_module, "_get_sheet_id", mock_get_sheet_id)
        await _tools["copy_sheet"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        mock_get_sheet_id.assert_called_once_with(svc, "ss1", "Sheet1", cache, drive_svc)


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
        await _tools["rename_sheet"](spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx)
        req = self._request(svc)
        assert req["properties"] == {"sheetId": 7, "title": "Renamed"}
        assert req["fields"] == "title"

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(title="Other")
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        result = await _tools["rename_sheet"](
            spreadsheet="ss1", sheet="Missing", new_name="Renamed", ctx=ctx
        )
        assert result == {"error": "Sheet 'Missing' not found"}
        assert not svc.spreadsheets.return_value.batchUpdate.called

    async def test_marks_cache_dirty_on_success(self):
        svc = self._mock_sheets()
        cache = self._cache_with_sheet(sheet_id=7)
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        await _tools["rename_sheet"](spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx)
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
        monkeypatch.setattr(sheets_tabs_module, "_get_sheet_id", mock_get_sheet_id)
        await _tools["rename_sheet"](spreadsheet="ss1", sheet="Sheet1", new_name="Renamed", ctx=ctx)
        mock_get_sheet_id.assert_called_once_with(svc, "ss1", "Sheet1", cache, drive_svc)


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
        await _tools["delete_sheet"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        body = svc.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
        assert body["requests"][0] == {"deleteSheet": {"sheetId": 7}}

    async def test_marks_cache_dirty_on_success(self):
        svc = self._sheets_service()
        cache = self._cache_with_sheet()
        ctx = _make_ctx(sheets_service=svc, cache=cache)
        await _tools["delete_sheet"](spreadsheet_id="ss1", sheet="Sheet1", ctx=ctx)
        cache.mark_dirty.assert_called_with("ss1")

    async def test_returns_error_when_sheet_not_found(self):
        svc = self._sheets_service()
        ctx = _make_ctx(sheets_service=svc, cache=None)
        result = await _tools["delete_sheet"](spreadsheet_id="ss1", sheet="Missing", ctx=ctx)
        assert "error" in result
        assert not svc.spreadsheets.return_value.batchUpdate.called
