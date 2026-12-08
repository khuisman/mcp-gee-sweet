import os
import sqlite3
import time
from types import SimpleNamespace

from googleapiclient.errors import HttpError

from mcp_gee_sweet import cache as cache_module
from mcp_gee_sweet.cache import (
    CalendarCache,
    DocContentCache,
    DriveFolderCache,
    SheetDataCache,
    SheetInfo,
    SheetStructureCache,
    SourceCheck,
    _env_flag,
    _open,
    _safe_fetchone,
    _safe_write,
    check_source,
    fetch_sheets,
    get_source_version,
)
from mcp_gee_sweet.tools.sheets.helpers import _get_sheet_id

from .fakes import FakeSheetsService, posix_only

# All tests use an in-memory SQLite database.
DB = ":memory:"


class TestSheetStructureCache:
    def setup_method(self):
        self.cache = SheetStructureCache(db_path=DB, ttl=60, principal="test")
        self.sheets = [SheetInfo(title="Sheet1", sheet_id=0), SheetInfo(title="Sheet2", sheet_id=1)]

    def test_miss_returns_none(self):
        assert self.cache.get_sheets("nonexistent") is None

    def test_store_and_hit(self):
        self.cache.store("sid", self.sheets)
        result = self.cache.get_sheets("sid")
        assert result is not None
        assert len(result) == 2
        assert result[0].title == "Sheet1"

    def test_title_stored_and_retrieved(self):
        self.cache.store("sid", self.sheets, title="My Sheet")
        assert self.cache.get_title("sid") == "My Sheet"

    def test_title_none_when_not_stored(self):
        self.cache.store("sid", self.sheets)
        assert self.cache.get_title("sid") is None

    def test_dirty_flag_causes_miss(self):
        self.cache.store("sid", self.sheets)
        self.cache.mark_dirty("sid")
        assert self.cache.get_sheets("sid") is None

    def test_mark_all_dirty(self):
        self.cache.store("a", self.sheets)
        self.cache.store("b", self.sheets)
        self.cache.mark_all_dirty()
        assert self.cache.get_sheets("a") is None
        assert self.cache.get_sheets("b") is None

    def test_ttl_expiry(self):
        cache = SheetStructureCache(
            db_path=DB, ttl=0, principal="test"
        )  # TTL of 0 expires immediately
        cache.store("sid", self.sheets)
        time.sleep(0.01)
        assert cache.get_sheets("sid") is None

    def test_restore_after_dirty(self):
        self.cache.store("sid", self.sheets)
        self.cache.mark_dirty("sid")
        new_sheets = [SheetInfo(title="NewSheet", sheet_id=99)]
        self.cache.store("sid", new_sheets)
        result = self.cache.get_sheets("sid")
        assert result is not None
        assert result[0].title == "NewSheet"

    def test_get_stale_sheets_ignores_dirty(self):
        self.cache.store("sid", self.sheets)
        self.cache.mark_dirty("sid")
        result = self.cache.get_stale_sheets("sid")
        assert result is not None
        assert result[0].title == "Sheet1"

    def test_get_stale_sheets_miss_returns_none(self):
        assert self.cache.get_stale_sheets("nonexistent") is None

    def test_store_with_stale_epoch_is_skipped(self):
        """Regression test (QA finding, #183): a concurrent mark_dirty() (e.g. from
        refresh_cache()) landing while a fetch is in flight must not be silently
        undone by that fetch's store() call once it completes — this couldn't
        happen before tool calls were async (no await point existed for another
        call to interleave), so it's a race newly possible under concurrency."""
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("sid")  # simulates a concurrent invalidation mid-fetch
        self.cache.store("sid", self.sheets, epoch=epoch)
        assert self.cache.get_sheets("sid") is None

    def test_store_with_current_epoch_succeeds(self):
        """Sanity check: an unstale epoch (no invalidation happened) still writes."""
        epoch = self.cache.snapshot_epoch()
        self.cache.store("sid", self.sheets, epoch=epoch)
        assert self.cache.get_sheets("sid") is not None

    def test_close(self):
        self.cache.close()

    def test_set_ttl_shortens_window_for_existing_entry(self):
        self.cache.store("sid", self.sheets)
        self.cache.set_ttl(0)
        time.sleep(0.01)
        assert self.cache.get_sheets("sid") is None

    def test_set_ttl_lengthens_window(self):
        # ttl=0 would expire on the first lookup, but expiry is only evaluated
        # (and the row marked dirty) inside a read — raising the TTL before any
        # read happens keeps the entry alive.
        cache = SheetStructureCache(db_path=DB, ttl=0, principal="test")
        cache.store("sid", self.sheets)
        cache.set_ttl(60)
        assert cache.get_sheets("sid") is not None

    def test_source_version_mismatch_causes_miss(self):
        self.cache.store("sid", self.sheets, source_version="2026-01-01T00:00:00Z")
        result = self.cache.get_sheets("sid", current_version="2026-02-01T00:00:00Z")
        assert result is None

    def test_source_version_match_hits(self):
        self.cache.store("sid", self.sheets, source_version="2026-01-01T00:00:00Z")
        result = self.cache.get_sheets("sid", current_version="2026-01-01T00:00:00Z")
        assert result is not None

    def test_no_stored_source_version_misses_when_validating(self):
        # An entry stored with no version (validation off, or the head revision
        # unreadable when it was fetched) can't be shown current: under
        # validation it's a miss (#1790).
        self.cache.store("sid", self.sheets)
        assert self.cache.get_sheets("sid", current_version="7@t") is None

    def test_legacy_modified_time_entry_misses_when_validating(self):
        # Stored before #1790, under modified_time: no source_version, so a miss.
        self.cache._replace(
            "sid", {"sheets": [{"title": "S1", "sheet_id": 0}], "modified_time": "t"}
        )
        assert self.cache.get_sheets("sid", current_version="7@t") is None

    def test_no_stored_source_version_hits_without_validation(self):
        self.cache.store("sid", self.sheets)
        assert self.cache.get_sheets("sid") is not None

    def test_source_version_mismatch_marks_dirty(self):
        self.cache.store("sid", self.sheets, source_version="2026-01-01T00:00:00Z")
        self.cache.get_sheets("sid", current_version="2026-02-01T00:00:00Z")
        # Even a plain lookup (no current_version) now misses, since the
        # stale-detection path marks the row dirty rather than just skipping it.
        assert self.cache.get_sheets("sid") is None

    def test_title_source_version_check(self):
        self.cache.store("sid", self.sheets, title="T1", source_version="2026-01-01T00:00:00Z")
        assert self.cache.get_title("sid", current_version="2026-01-01T00:00:00Z") == "T1"
        assert self.cache.get_title("sid", current_version="2026-02-01T00:00:00Z") is None


class TestSheetDataCache:
    def setup_method(self):
        self.cache = SheetDataCache(db_path=DB, ttl=60, principal="test")

    def test_miss_returns_none(self):
        assert self.cache.get("sid", 0, 10) is None

    def test_store_and_hit(self):
        self.cache.store("sid", 0, headers=["A", "B"], first_rows=[["1", "2"]], rows_to_fetch=5)
        result = self.cache.get("sid", 0, 5)
        assert result is not None
        assert result["headers"] == ["A", "B"]

    def test_insufficient_rows_causes_miss(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[["x"]], rows_to_fetch=3)
        assert self.cache.get("sid", 0, 10) is None

    def test_sufficient_rows_hits(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[["x"] * 9], rows_to_fetch=10)
        assert self.cache.get("sid", 0, 5) is not None

    def test_rows_to_fetch_zero_clamps_on_warm_cache(self):
        # issue #254: rows_to_fetch=0 must return no rows on a warm cache too,
        # matching the max(1, rows_to_fetch) clamp the cold-cache fetch path applies.
        self.cache.store("sid", 0, headers=["A"], first_rows=[["x"], ["y"], ["z"]], rows_to_fetch=5)
        result = self.cache.get("sid", 0, 0)
        assert result is not None
        assert result["first_rows"] == []

    def test_dirty_flag_causes_miss(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        self.cache.mark_dirty("sid", sheet_id=0)
        assert self.cache.get("sid", 0, 1) is None

    def test_mark_dirty_all_sheets_for_spreadsheet(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        self.cache.store("sid", 1, headers=["B"], first_rows=[], rows_to_fetch=1)
        self.cache.mark_dirty("sid")  # no sheet_id → mark all for that spreadsheet
        assert self.cache.get("sid", 0, 1) is None
        assert self.cache.get("sid", 1, 1) is None

    def test_mark_dirty_one_sheet_leaves_other_intact(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        self.cache.store("sid", 1, headers=["B"], first_rows=[], rows_to_fetch=1)
        self.cache.mark_dirty("sid", sheet_id=0)
        assert self.cache.get("sid", 0, 1) is None
        assert self.cache.get("sid", 1, 1) is not None

    def test_mark_all_dirty(self):
        self.cache.store("a", 0, headers=[], first_rows=[], rows_to_fetch=1)
        self.cache.store("b", 0, headers=[], first_rows=[], rows_to_fetch=1)
        self.cache.mark_all_dirty()
        assert self.cache.get("a", 0, 1) is None
        assert self.cache.get("b", 0, 1) is None

    def test_ttl_expiry(self):
        cache = SheetDataCache(db_path=DB, ttl=0, principal="test")
        cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        time.sleep(0.01)
        assert cache.get("sid", 0, 1) is None

    def test_partial_invalidation_leaves_other_spreadsheet_intact(self):
        self.cache.store("sid1", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        self.cache.store("sid2", 0, headers=["B"], first_rows=[], rows_to_fetch=1)
        self.cache.mark_dirty("sid1")
        assert self.cache.get("sid1", 0, 1) is None
        assert self.cache.get("sid2", 0, 1) is not None

    def test_set_ttl_shortens_window_for_existing_entry(self):
        self.cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1)
        self.cache.set_ttl(0)
        time.sleep(0.01)
        assert self.cache.get("sid", 0, 1) is None

    def test_source_version_mismatch_causes_miss(self):
        self.cache.store(
            "sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1, source_version="v1"
        )
        assert self.cache.get("sid", 0, 1, current_version="v2") is None

    def test_source_version_match_hits(self):
        self.cache.store(
            "sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1, source_version="v1"
        )
        result = self.cache.get("sid", 0, 1, current_version="v1")
        assert result is not None
        assert result["headers"] == ["A"]

    def test_store_with_stale_epoch_is_skipped(self):
        """Same epoch-guard mechanism as SheetStructureCache — see that class's
        test_store_with_stale_epoch_is_skipped for the full rationale."""
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("sid", sheet_id=0)
        self.cache.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=1, epoch=epoch)
        assert self.cache.get("sid", 0, 1) is None

    def test_close(self):
        self.cache.close()


class TestDriveFolderCache:
    def setup_method(self):
        self.cache = DriveFolderCache(db_path=DB, ttl=60, principal="test")
        self.files = [{"id": "f1", "name": "doc.docx"}]

    def test_miss_returns_none(self):
        assert self.cache.get("folder", None, 100) is None

    def test_store_and_hit(self):
        self.cache.store("folder", None, self.files, 100)
        result = self.cache.get("folder", None, 100)
        assert result == self.files

    def test_mime_type_differentiates_keys(self):
        self.cache.store("folder", "application/pdf", [{"id": "pdf"}], 100)
        self.cache.store("folder", None, [{"id": "all"}], 100)
        assert self.cache.get("folder", "application/pdf", 100) == [{"id": "pdf"}]
        assert self.cache.get("folder", None, 100) == [{"id": "all"}]

    def test_dirty_flag_causes_miss(self):
        self.cache.store("folder", None, self.files, 100)
        self.cache.mark_dirty("folder")
        assert self.cache.get("folder", None, 100) is None

    def test_mark_dirty_invalidates_all_mime_types_for_folder(self):
        self.cache.store("folder", None, self.files, 100)
        self.cache.store("folder", "image/png", [{"id": "img"}], 100)
        self.cache.mark_dirty("folder")
        assert self.cache.get("folder", None, 100) is None
        assert self.cache.get("folder", "image/png", 100) is None

    def test_mark_dirty_leaves_other_folder_intact(self):
        self.cache.store("f1", None, self.files, 100)
        self.cache.store("f2", None, [{"id": "other"}], 100)
        self.cache.mark_dirty("f1")
        assert self.cache.get("f1", None, 100) is None
        assert self.cache.get("f2", None, 100) is not None

    def test_mark_all_dirty(self):
        self.cache.store("f1", None, self.files, 100)
        self.cache.store("f2", None, self.files, 100)
        self.cache.mark_all_dirty()
        assert self.cache.get("f1", None, 100) is None
        assert self.cache.get("f2", None, 100) is None

    def test_ttl_expiry(self):
        cache = DriveFolderCache(db_path=DB, ttl=0, principal="test")
        cache.store("folder", None, self.files, 100)
        time.sleep(0.01)
        assert cache.get("folder", None, 100) is None

    def test_set_ttl_shortens_window_for_existing_entry(self):
        self.cache.store("folder", None, self.files, 100)
        self.cache.set_ttl(0)
        time.sleep(0.01)
        assert self.cache.get("folder", None, 100) is None

    def test_close(self):
        self.cache.close()

    def test_smaller_max_results_request_does_not_ignore_its_own_limit(self):
        # issue #688 bug 1: a cached larger fetch must be sliced down, not
        # returned unsliced and over the caller's own requested limit.
        five_files = [{"id": f"f{i}"} for i in range(5)]
        self.cache.store("folder", None, five_files, 100)
        result = self.cache.get("folder", None, 2)
        assert result == five_files[:2]

    def test_larger_max_results_request_after_smaller_cached_fetch_is_a_miss(self):
        # issue #688 bug 2: a small-max_results fetch must not poison the
        # cache for a later, larger request — that's a miss, not a truncated hit.
        self.cache.store("folder", None, [{"id": "f0"}, {"id": "f1"}], 2)
        assert self.cache.get("folder", None, 100) is None

    def test_sufficient_prior_fetch_size_hits_and_slices(self):
        five_files = [{"id": f"f{i}"} for i in range(5)]
        self.cache.store("folder", None, five_files, 10)
        assert self.cache.get("folder", None, 5) == five_files


class TestDocContentCache:
    def setup_method(self):
        self.cache = DocContentCache(db_path=DB, ttl=60, principal="test")
        self.doc = {"title": "My Doc", "body": {"content": []}}

    def test_miss_returns_none(self):
        assert self.cache.get("file_id") is None

    def test_store_and_hit(self):
        self.cache.store("fid", self.doc)
        assert self.cache.get("fid") == self.doc

    def test_dirty_flag_causes_miss(self):
        self.cache.store("fid", self.doc)
        self.cache.mark_dirty("fid")
        assert self.cache.get("fid") is None

    def test_mark_all_dirty(self):
        self.cache.store("a", self.doc)
        self.cache.store("b", self.doc)
        self.cache.mark_all_dirty()
        assert self.cache.get("a") is None
        assert self.cache.get("b") is None

    def test_ttl_expiry(self):
        cache = DocContentCache(db_path=DB, ttl=0, principal="test")
        cache.store("fid", self.doc)
        time.sleep(0.01)
        assert cache.get("fid") is None

    def test_restore_overwrites_stale(self):
        self.cache.store("fid", self.doc)
        self.cache.mark_dirty("fid")
        new_doc = {"title": "Updated"}
        self.cache.store("fid", new_doc)
        assert self.cache.get("fid") == new_doc

    def test_store_with_stale_epoch_is_skipped(self):
        """#1032: an edit's mark_dirty landing while a fetch is in flight must not be
        overwritten by that fetch's pre-edit result."""
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("fid")
        self.cache.store("fid", self.doc, epoch=epoch)
        assert self.cache.get("fid") is None

    def test_store_with_current_epoch_succeeds(self):
        epoch = self.cache.snapshot_epoch()
        self.cache.store("fid", self.doc, epoch=epoch)
        assert self.cache.get("fid") == self.doc

    def test_invalidating_another_doc_does_not_skip_the_store(self):
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("other")
        self.cache.store("fid", self.doc, epoch=epoch)
        assert self.cache.get("fid") == self.doc

    def test_set_ttl_shortens_window_for_existing_entry(self):
        self.cache.store("fid", self.doc)
        self.cache.set_ttl(0)
        time.sleep(0.01)
        assert self.cache.get("fid") is None

    def test_modified_time_mismatch_causes_miss(self):
        # get_doc_content stores modified_time as part of the cached doc dict
        # itself — no separate column needed.
        doc = {"title": "My Doc", "modified_time": "v1"}
        self.cache.store("fid", doc)
        assert self.cache.get("fid", current_modified_time="v2") is None

    def test_modified_time_match_hits(self):
        doc = {"title": "My Doc", "modified_time": "v1"}
        self.cache.store("fid", doc)
        assert self.cache.get("fid", current_modified_time="v1") == doc

    # get_doc_as_markdown's document entry (#1527)

    def test_document_round_trip(self):
        self.cache.store_document("fid", {"title": "T", "revisionId": "r1"})
        expected = {"title": "T", "revisionId": "r1"}
        assert self.cache.get_document("fid", current_revision_id="r1") == expected
        assert self.cache.get_document("fid") == expected

    def test_document_and_content_entries_are_separate(self):
        self.cache.store("fid", self.doc)
        assert self.cache.get_document("fid") is None
        self.cache.store_document("fid", {"title": "T"})
        assert self.cache.get("fid") == self.doc

    def test_document_revision_mismatch_causes_miss(self):
        self.cache.store_document("fid", {"title": "T", "revisionId": "r1"})
        assert self.cache.get_document("fid", current_revision_id="r2") is None

    def test_document_without_revision_misses_when_one_is_given(self):
        self.cache.store_document("fid", {"title": "T"})
        assert self.cache.get_document("fid", current_revision_id="r1") is None

    def test_mark_dirty_covers_the_document_entry(self):
        self.cache.store("fid", self.doc)
        self.cache.store_document("fid", {"title": "T"})
        self.cache.mark_dirty("fid")
        assert self.cache.get("fid") is None
        assert self.cache.get_document("fid") is None

    def test_mark_dirty_mid_fetch_skips_the_document_store(self):
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("fid")
        self.cache.store_document("fid", {"title": "T"}, epoch=epoch)
        assert self.cache.get_document("fid") is None

    def test_another_docs_mark_dirty_leaves_the_document_entry(self):
        self.cache.store_document("fid", {"title": "T"})
        self.cache.mark_dirty("fi")
        assert self.cache.get_document("fid") == {"title": "T"}

    def test_mark_all_dirty_covers_the_document_entry(self):
        self.cache.store_document("fid", {"title": "T"})
        self.cache.mark_all_dirty()
        assert self.cache.get_document("fid") is None

    def test_document_max_age_expires_before_the_ttl(self, monkeypatch):
        self.cache.set_ttl(3600)
        self.cache.store_document("fid", {"title": "T"}, max_age=60)
        assert self.cache.get_document("fid") == {"title": "T"}
        later = time.time() + 61
        monkeypatch.setattr(time, "time", lambda: later)
        assert self.cache.get_document("fid") is None

    def test_document_ttl_expiry(self):
        self.cache.store_document("fid", {"title": "T"})
        self.cache.set_ttl(0)
        time.sleep(0.01)
        assert self.cache.get_document("fid") is None

    def test_oversized_document_isnt_cached_and_drops_the_old_entry(self, monkeypatch):
        # PR #1548 QA round 1: cache I/O is on the event loop, so a huge entry stalls it.
        from mcp_gee_sweet import cache as cache_module

        self.cache.store_document("fid", {"title": "T", "revisionId": "r1"})
        monkeypatch.setattr(cache_module, "MAX_DOCUMENT_BYTES", 50)
        self.cache.store_document("fid", {"title": "T" * 100, "revisionId": "r2"})
        assert self.cache.get_document("fid") is None

    def test_close(self):
        self.cache.close()


def _http_error(status: int) -> HttpError:
    return HttpError(SimpleNamespace(status=status, reason="x"), b"{}")


class _FakeRevisionsDrive:
    """A Drive client whose revisions().get answers `result`, or raises it when
    it's an exception, recording each call's kwargs."""

    _http = SimpleNamespace(credentials=None)

    def __init__(self, result):
        self.result = result
        self.calls = []

    def revisions(self):
        outer = self

        class _Revisions:
            def get(self, **kwargs):
                outer.calls.append(kwargs)

                class _Request:
                    def execute(self, **_):
                        if isinstance(outer.result, Exception):
                            raise outer.result
                        return outer.result

                return _Request()

        return _Revisions()


class TestGetSourceVersion:
    async def test_none_drive_service_returns_none(self):
        assert await get_source_version(None, "fid") is None

    async def test_reads_the_head_revision(self):
        drive = _FakeRevisionsDrive({"id": "42", "modifiedTime": "2026-01-01T00:00:00Z"})
        assert await get_source_version(drive, "fid") == "42@2026-01-01T00:00:00Z"
        assert drive.calls == [{"fileId": "fid", "revisionId": "head", "fields": "id,modifiedTime"}]

    async def test_a_merged_revision_still_reads_as_changed(self):
        # Same id, later modifiedTime: Drive folded an edit into the head revision.
        a = await get_source_version(_FakeRevisionsDrive({"id": "7", "modifiedTime": "t1"}), "f")
        b = await get_source_version(_FakeRevisionsDrive({"id": "7", "modifiedTime": "t2"}), "f")
        assert a != b

    async def test_viewer_404_returns_none(self):
        # A viewer or commenter can't read revisions: Drive answers 404 (live, #1790).
        assert await get_source_version(_FakeRevisionsDrive(_http_error(404)), "fid") is None

    async def test_other_errors_return_none(self):
        for error in (_http_error(500), _http_error(403), RuntimeError("transport")):
            assert await get_source_version(_FakeRevisionsDrive(error), "fid") is None

    async def test_no_revision_id_returns_none(self):
        assert await get_source_version(_FakeRevisionsDrive({}), "fid") is None


class TestCheckSource:
    async def test_validation_off_serves_by_ttl(self, monkeypatch):
        monkeypatch.setattr(cache_module, "CACHE_VALIDATE_MODIFIED_TIME", False)
        drive = _FakeRevisionsDrive({"id": "1", "modifiedTime": "t"})
        assert await check_source(drive, "fid") == SourceCheck(version=None, servable=True)
        assert drive.calls == []

    async def test_no_drive_service_serves_by_ttl(self):
        assert await check_source(None, "fid") == SourceCheck(version=None, servable=True)

    async def test_readable_head_is_the_version(self):
        drive = _FakeRevisionsDrive({"id": "1", "modifiedTime": "t"})
        assert await check_source(drive, "fid") == SourceCheck(version="1@t", servable=True)

    async def test_unreadable_head_serves_nothing(self):
        drive = _FakeRevisionsDrive(_http_error(404))
        assert await check_source(drive, "fid") == SourceCheck(version=None, servable=False)


class TestEnvFlag:
    """CACHE_VALIDATE_MODIFIED_TIME uses an allowlist of truthy values, not a
    denylist of falsy ones — an unrecognized/misspelled value like "off" or
    "disabled" must fall back to disabled, not silently stay enabled."""

    def test_recognized_truthy_values(self, monkeypatch):
        for value in ("true", "TRUE", "1", "yes", "y", "on", " True "):
            monkeypatch.setenv("TEST_FLAG", value)
            assert _env_flag("TEST_FLAG", "false") is True, value

    def test_recognized_falsy_and_unrecognized_values(self, monkeypatch):
        for value in ("false", "0", "no", "off", "disabled", "banana"):
            monkeypatch.setenv("TEST_FLAG", value)
            assert _env_flag("TEST_FLAG", "true") is False, value

    def test_uses_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("TEST_FLAG", raising=False)
        assert _env_flag("TEST_FLAG", "true") is True
        assert _env_flag("TEST_FLAG", "false") is False


class TestCalendarCacheSetTtl:
    def test_set_ttl_shortens_window_for_existing_entry(self):
        cache = CalendarCache(db_path=DB, ttl=60, principal="test")
        cache.store_list([{"id": "cal1"}])
        cache.set_ttl(0)
        time.sleep(0.01)
        assert cache.get_list() is None

    def test_get_ttl_returns_current_value(self):
        cache = CalendarCache(db_path=DB, ttl=60, principal="test")
        assert cache.get_ttl() == 60
        cache.set_ttl(5)
        assert cache.get_ttl() == 5


_NEW_SHEET = {
    "properties": {"title": "New Title"},
    "sheets": [{"properties": {"title": "New", "sheetId": 1}}],
}


def _FakeDriveService():
    """Reports head revision 'v2' (modifiedTime 't') for any file."""
    return _FakeRevisionsDrive({"id": "v2", "modifiedTime": "t"})


class TestFetchSheetsSourceValidation:
    async def test_stale_cache_triggers_refetch_when_drive_service_given(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="v1")

        result = await fetch_sheets(
            FakeSheetsService(result=_NEW_SHEET), "sid", cache, _FakeDriveService()
        )

        assert len(result) == 1
        assert result[0].title == "New"

    async def test_fresh_cache_skipped_refetch_without_drive_service(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="v1")

        # No drive_service passed → no source check → TTL-valid cache hit,
        # even though the Sheets fake would return a different sheet.
        result = await fetch_sheets(FakeSheetsService(result=_NEW_SHEET), "sid", cache)

        assert result[0].title == "Old"

    async def test_current_entry_is_served_without_a_sheets_call(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="v2@t")
        sheets = FakeSheetsService(result=_NEW_SHEET)
        result = await fetch_sheets(sheets, "sid", cache, _FakeDriveService())
        assert result[0].title == "Old"

    async def test_unreadable_head_reads_live_over_a_current_entry(self):
        # #1790: a viewer's lookup can't show the entry is current, so it reads live
        # and never serves the entry, whatever version it was stored at.
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="v2@t")
        viewer_drive = _FakeRevisionsDrive(_http_error(404))
        result = await fetch_sheets(
            FakeSheetsService(result=_NEW_SHEET), "sid", cache, viewer_drive
        )
        assert result[0].title == "New"
        # Stored without a version, so a validated lookup still won't serve it.
        assert cache.get_sheets("sid", current_version="v2@t") is None

    async def test_edit_seen_as_soon_as_the_head_moves(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        drive = _FakeRevisionsDrive({"id": "5", "modifiedTime": "t5"})
        sheets = FakeSheetsService(result=_NEW_SHEET)
        await fetch_sheets(sheets, "sid", cache, drive)
        drive.result = {"id": "6", "modifiedTime": "t6"}  # an outside edit
        renamed = {
            "properties": {"title": "New Title"},
            "sheets": [{"properties": {"title": "Renamed", "sheetId": 1}}],
        }
        result = await fetch_sheets(FakeSheetsService(result=renamed), "sid", cache, drive)
        assert result[0].title == "Renamed"


class TestGetSheetIdModifiedTimePropagation:
    """Regression test (issue #99 review): _get_sheet_id is the sheet-name-to-ID
    resolver used by ~11 write-path tools (add_rows, format_cells, rename_sheet,
    etc.), all sharing the same SheetStructureCache row per spreadsheet_id as the
    read-path tools (list_sheets, find_in_spreadsheet). It originally called
    fetch_sheets() without drive_service, so any write-path lookup that missed
    the cache re-stored the row with its version (then modified_time, now
    source_version, #1790) absent from the JSON value —
    silently disabling staleness detection for every subsequent reader of that
    spreadsheet, since a None-vs-anything comparison always skips the check.
    """

    async def test_write_path_lookup_refreshes_source_version_tag_on_miss(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="v1")
        cache.mark_dirty("sid")  # force the next lookup to be a genuine miss

        sheet_id = await _get_sheet_id(
            FakeSheetsService(result=_NEW_SHEET), "sid", "New", cache, _FakeDriveService()
        )

        assert sheet_id == 1
        # The row was re-stored with a real source_version ("v2@t", from
        # _FakeDriveService) rather than silently omitting the key.
        assert cache.get_sheets("sid", current_version="v2@t") is not None
        # A later genuine edit (v3) is still detected — the exact capability this
        # bug defeated when drive_service wasn't threaded through.
        assert cache.get_sheets("sid", current_version="v3") is None


class TestSharedDb:
    """Verify that multiple cache instances pointing to the same DB file share state.

    Each cache class opens its own connection; WAL mode must allow cross-connection
    visibility of writes within the same process.
    """

    def test_two_connections_share_writes(self, tmp_path):
        db = str(tmp_path / "shared.db")
        writer = SheetStructureCache(db_path=db, ttl=60, principal="test")
        reader = SheetStructureCache(db_path=db, ttl=60, principal="test")
        sheets = [SheetInfo(title="S1", sheet_id=0)]
        writer.store("sid", sheets)
        result = reader.get_sheets("sid")
        assert result is not None
        assert result[0].title == "S1"

    def test_dirty_from_one_connection_seen_by_other(self, tmp_path):
        db = str(tmp_path / "shared.db")
        a = SheetStructureCache(db_path=db, ttl=60, principal="test")
        b = SheetStructureCache(db_path=db, ttl=60, principal="test")
        a.store("sid", [SheetInfo(title="X", sheet_id=0)])
        b.mark_dirty("sid")
        assert a.get_sheets("sid") is None

    def test_different_namespaces_coexist(self, tmp_path):
        db = str(tmp_path / "shared.db")
        struct = SheetStructureCache(db_path=db, ttl=60, principal="test")
        doc = DocContentCache(db_path=db, ttl=60, principal="test")
        struct.store("sid", [SheetInfo(title="T", sheet_id=0)])
        doc.store("fid", {"title": "Doc"})
        struct.mark_all_dirty()
        assert struct.get_sheets("sid") is None
        assert doc.get("fid") is not None  # different namespace, unaffected


class TestBusyTimeout:
    """issue #234: a busy_timeout must be set so a concurrent writer from another
    session waits instead of raising SQLITE_BUSY immediately."""

    def test_busy_timeout_is_set(self, tmp_path):
        db = str(tmp_path / "test.db")
        conn = _open(db)
        try:
            (value,) = conn.execute("PRAGMA busy_timeout").fetchone()
            assert value == 5000
        finally:
            conn.close()


class TestFailOpenOnSqliteError:
    """issue #234: a cache read/write must never crash a tool call — any sqlite
    error (locked/corrupted DB from another session) is treated as a cache miss
    on reads and silently dropped on writes."""

    def test_safe_fetchone_returns_none_on_error(self):
        conn = sqlite3.connect(":memory:")
        conn.close()  # any operation on a closed connection raises sqlite3.ProgrammingError
        assert _safe_fetchone(conn, "SELECT 1", ()) is None

    def test_safe_write_swallows_error(self):
        conn = sqlite3.connect(":memory:")
        conn.close()
        _safe_write(conn, "SELECT 1", ())  # must not raise

    def test_cache_get_survives_closed_connection(self):
        cache = SheetStructureCache(db_path=":memory:", ttl=60, principal="test")
        cache.store("sid", [SheetInfo(title="S1", sheet_id=0)])
        cache._conn.close()
        assert cache.get_sheets("sid") is None

    def test_cache_store_survives_closed_connection(self):
        cache = SheetStructureCache(db_path=":memory:", ttl=60, principal="test")
        cache._conn.close()
        cache.store("sid", [SheetInfo(title="S1", sheet_id=0)])  # must not raise

    def test_mark_dirty_survives_closed_connection(self):
        cache = SheetStructureCache(db_path=":memory:", ttl=60, principal="test")
        cache._conn.close()
        cache.mark_dirty("sid")  # must not raise

    def test_mark_all_dirty_survives_closed_connection(self):
        cache = SheetStructureCache(db_path=":memory:", ttl=60, principal="test")
        cache._conn.close()
        cache.mark_all_dirty()  # must not raise

    def test_doc_cache_get_survives_closed_connection(self):
        cache = DocContentCache(db_path=":memory:", ttl=60, principal="test")
        cache.store("fid", {"title": "Doc"})
        cache._conn.close()
        assert cache.get("fid") is None


class TestOpenFallback:
    """_open() must survive a read-only or corrupted DB file without crashing."""

    @posix_only
    def test_readonly_own_file_is_repaired(self, tmp_path):
        # chmod 444 on our own file: _prepare makes it 0600 before opening
        # (GHSA-8jqx-w7j8-6xwm), so it's used as a file DB, not the memory fallback.
        db = str(tmp_path / "test.db")
        open(db, "w").close()
        os.chmod(db, 0o444)
        try:
            conn = _open(db)
            conn.execute("SELECT 1").fetchone()
            assert conn.execute("PRAGMA database_list").fetchone()[2] != ""
            conn.close()
            assert os.stat(db).st_mode & 0o777 == 0o600
        finally:
            os.chmod(db, 0o644)

    def test_readonly_dir_falls_back_to_memory(self, tmp_path):
        # chmod 444 on the directory — both the initial open and the retry fail,
        # so _open must return a working :memory: connection without raising.
        ro_dir = tmp_path / "ro"
        ro_dir.mkdir()
        db = str(ro_dir / "test.db")
        os.chmod(str(ro_dir), 0o444)
        try:
            conn = _open(db)
            conn.execute("SELECT 1").fetchone()
            conn.close()
        finally:
            os.chmod(str(ro_dir), 0o755)

    def test_memory_fallback_cache_is_functional(self, tmp_path):
        # Full end-to-end: cache object backed by :memory: must store and retrieve.
        ro_dir = tmp_path / "ro"
        ro_dir.mkdir()
        db = str(ro_dir / "test.db")
        os.chmod(str(ro_dir), 0o444)
        try:
            cache = SheetStructureCache(db_path=db, ttl=60, principal="test")
            sheets = [SheetInfo(title="S1", sheet_id=0)]
            cache.store("sid", sheets)
            result = cache.get_sheets("sid")
            assert result is not None
            assert result[0].title == "S1"
        finally:
            os.chmod(str(ro_dir), 0o755)


class TestSizedCacheRaces:
    """#698: the rows_fetched sufficiency pattern shared by DriveFolderCache and
    SheetDataCache via _BaseCache._get_sized/_store_sized — epoch guard on every
    mark_dirty path, exhaustive-fetch tracking, and keep-larger compare-and-set."""

    def setup_method(self):
        self.folders = DriveFolderCache(db_path=DB, ttl=60, principal="test")
        self.data = SheetDataCache(db_path=DB, ttl=60, principal="test")

    # --- finding 1: epoch guard (plus the prefix mark_dirty epoch gap) ---

    def test_drive_mark_dirty_during_fetch_skips_stale_store(self):
        self.folders.store("folder", None, [{"id": "old"}], 10)
        epoch = self.folders.snapshot_epoch()
        # A concurrent mutation lands while list_files is awaiting Drive.
        self.folders.mark_dirty("folder")
        self.folders.store("folder", None, [{"id": "pre-mutation"}], 10, epoch=epoch)
        assert self.folders.get("folder", None, 10) is None

    def test_drive_store_with_current_epoch_writes(self):
        epoch = self.folders.snapshot_epoch()
        self.folders.store("folder", None, [{"id": "a"}], 10, epoch=epoch)
        assert self.folders.get("folder", None, 10) == [{"id": "a"}]

    def test_sheet_data_whole_spreadsheet_mark_dirty_bumps_epoch(self):
        # Every sheets/data.py write tool calls mark_dirty(spreadsheet_id) with no
        # sheet_id; that path used to skip the epoch bump, defeating the guard.
        epoch = self.data.snapshot_epoch()
        self.data.mark_dirty("sid")
        assert self.data.snapshot_epoch() != epoch
        self.data.store("sid", 0, headers=["A"], first_rows=[], rows_to_fetch=5, epoch=epoch)
        assert self.data.get("sid", 0, 5) is None

    def test_prefix_mark_dirty_treats_underscore_literally(self):
        # Drive IDs contain `_`; LIKE would have read it as a single-char wildcard.
        self.folders.store("a_b", None, [{"id": "1"}], 10)
        self.folders.store("aXb", None, [{"id": "2"}], 10)
        self.folders.mark_dirty("a_b")
        assert self.folders.get("a_b", None, 10) is None
        assert self.folders.get("aXb", None, 10) == [{"id": "2"}]

    def test_prefix_mark_dirty_does_not_match_longer_id(self):
        self.folders.store("f1", None, [{"id": "1"}], 10)
        self.folders.store("f10", None, [{"id": "2"}], 10)
        self.folders.mark_dirty("f1")
        assert self.folders.get("f10", None, 10) == [{"id": "2"}]

    # --- finding 3: exhaustive fetches ---

    def test_drive_exhaustive_listing_satisfies_any_larger_request(self):
        self.folders.store("folder", None, [{"id": "only"}], 5, exhaustive=True)
        assert self.folders.get("folder", None, 1000) == [{"id": "only"}]

    def test_drive_non_exhaustive_short_listing_still_misses_larger_request(self):
        # A short page with a nextPageToken isn't proof of completeness.
        self.folders.store("folder", None, [{"id": "only"}], 5, exhaustive=False)
        assert self.folders.get("folder", None, 1000) is None

    def test_sheet_data_short_result_still_misses_larger_rows_to_fetch(self):
        # PR #788 QA round 1: a short values().get doesn't mean the sheet is out of
        # data — rows past a gap of empty rows exist beyond the requested range.
        self.data.store("sid", 0, ["H"], [["r1"]], rows_to_fetch=5)
        assert self.data.get("sid", 0, 20) is None

    # --- finding 3 (QA round 1): invalidations only block stores they cover ---

    def test_mark_dirty_other_folder_does_not_block_store(self):
        epoch = self.folders.snapshot_epoch()
        self.folders.mark_dirty("other")
        self.folders.store("folder", None, [{"id": "a"}], 10, epoch=epoch)
        assert self.folders.get("folder", None, 10) == [{"id": "a"}]

    def test_ttl_expiry_does_not_block_in_flight_store(self):
        self.folders.store("x", None, [{"id": "old"}], 10)
        epoch = self.folders.snapshot_epoch()
        self.folders.set_ttl(0)
        time.sleep(0.01)
        assert self.folders.get("x", None, 10) is None  # expiry observed mid-fetch
        self.folders.set_ttl(60)
        self.folders.store("y", None, [{"id": "y"}], 10, epoch=epoch)
        self.folders.store("x", None, [{"id": "new"}], 10, epoch=epoch)
        assert self.folders.get("y", None, 10) == [{"id": "y"}]
        assert self.folders.get("x", None, 10) == [{"id": "new"}]

    def test_mark_all_dirty_blocks_every_in_flight_store(self):
        epoch = self.folders.snapshot_epoch()
        self.folders.mark_all_dirty()
        self.folders.store("folder", None, [{"id": "a"}], 10, epoch=epoch)
        assert self.folders.get("folder", None, 10) is None

    def test_sheet_mark_dirty_one_sheet_blocks_only_that_sheet(self):
        epoch = self.data.snapshot_epoch()
        self.data.mark_dirty("sid", 1)
        self.data.store("sid", 1, ["A"], [], rows_to_fetch=5, epoch=epoch)
        self.data.store("sid", 10, ["B"], [], rows_to_fetch=5, epoch=epoch)
        assert self.data.get("sid", 1, 5) is None
        assert self.data.get("sid", 10, 5) is not None  # "sid:1" isn't a prefix of "sid:10"

    def test_sheet_structure_epoch_scoped_to_spreadsheet(self):
        cache = SheetStructureCache(db_path=DB, ttl=60, principal="test")
        epoch = cache.snapshot_epoch()
        cache.mark_dirty("other")
        cache.store("sid", [SheetInfo(title="S", sheet_id=0)], epoch=epoch)
        assert cache.get_sheets("sid") is not None
        cache.mark_dirty("sid")
        cache.store("sid", [SheetInfo(title="S", sheet_id=0)], epoch=epoch)
        assert cache.get_sheets("sid") is None

    # --- finding 4 (QA round 1): _get_sized check order ---

    def test_stale_vs_source_entry_marked_dirty_even_when_request_too_large(self):
        self.data.store("sid", 0, ["H"], [], rows_to_fetch=5, source_version="t1")
        assert self.data.get("sid", 0, 50, current_version="t2") is None
        # Marked dirty, so a smaller refetch replaces it despite the keep-larger rule.
        self.data.store("sid", 0, ["H2"], [], rows_to_fetch=2, source_version="t2")
        hit = self.data.get("sid", 0, 2, current_version="t2")
        assert hit is not None and hit["headers"] == ["H2"]

    # --- finding 4: compare-and-set on rows_fetched ---

    def test_drive_smaller_fetch_finishing_later_does_not_clobber_larger(self):
        big = [{"id": f"f{i}"} for i in range(50)]
        self.folders.store("folder", None, big, 50)
        self.folders.store("folder", None, big[:5], 5)
        assert self.folders.get("folder", None, 50) == big

    def test_drive_non_exhaustive_does_not_clobber_exhaustive(self):
        self.folders.store("folder", None, [{"id": "a"}], 100, exhaustive=True)
        self.folders.store("folder", None, [{"id": "a"}], 10)
        assert self.folders.get("folder", None, 1000) == [{"id": "a"}]

    def test_drive_equal_size_store_replaces(self):
        self.folders.store("folder", None, [{"id": "old"}], 10)
        self.folders.store("folder", None, [{"id": "new"}], 10)
        assert self.folders.get("folder", None, 10) == [{"id": "new"}]

    def test_drive_smaller_fetch_replaces_dirty_larger(self):
        self.folders.store("folder", None, [{"id": "stale"}] * 50, 50)
        self.folders.mark_dirty("folder")
        self.folders.store("folder", None, [{"id": "fresh"}], 5)
        assert self.folders.get("folder", None, 5) == [{"id": "fresh"}]

    def test_drive_smaller_fetch_replaces_expired_larger(self):
        # Expired but not yet marked dirty (no get() has observed the expiry).
        self.folders.store("folder", None, [{"id": "stale"}] * 50, 50)
        self.folders.set_ttl(0)
        time.sleep(0.01)
        self.folders.store("folder", None, [{"id": "fresh"}], 5)
        self.folders.set_ttl(60)
        assert self.folders.get("folder", None, 5) == [{"id": "fresh"}]

    def test_sheet_data_smaller_fetch_does_not_clobber_larger(self):
        rows = [[str(i)] for i in range(9)]
        self.data.store("sid", 0, ["H"], rows, rows_to_fetch=10)
        self.data.store("sid", 0, ["H"], rows[:1], rows_to_fetch=2)
        assert self.data.get("sid", 0, 10) == {"headers": ["H"], "first_rows": rows}

    def test_declined_store_reports_not_written(self):
        self.folders.store("folder", None, [{"id": "a"}] * 50, 50)
        assert self.folders._store_sized("folder:", [], 5, False, None) is False
