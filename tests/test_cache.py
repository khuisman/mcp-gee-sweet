import os
import sqlite3
import stat
import subprocess
import sys
import time
from pathlib import PureWindowsPath
from types import SimpleNamespace

import pytest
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
)
from mcp_gee_sweet.tools.sheets.helpers import _get_sheet_id

from .fakes import FakeSheetsService, permissions_enforced, posix_only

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

    def test_unversioned_entry_logs_its_own_line_not_source_modified(self, caplog):
        # PR #1820 QA round 1: "Source modified since cache" is QA's evidence of a
        # detected edit, so an entry with no version logs a line of its own.
        caplog.set_level("DEBUG", logger="mcp_gee_sweet.cache")
        self.cache._replace(
            "sid", {"sheets": [{"title": "S1", "sheet_id": 0}], "modified_time": "t"}
        )
        self.cache.get_sheets("sid", current_version="rev:7@t")
        assert "has no source version" in caplog.text
        assert "Source modified since cache" not in caplog.text
        caplog.clear()
        self.cache.store("sid", self.sheets, source_version="rev:7@t")
        self.cache.get_sheets("sid", current_version="rev:8@t")
        assert "Source modified since cache" in caplog.text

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
        assert self.cache.get_document("file_id") is None

    def test_document_round_trip(self):
        self.cache.store_document("fid", {"title": "T", "revisionId": "r1"})
        expected = {"title": "T", "revisionId": "r1"}
        assert self.cache.get_document("fid", current_revision_id="r1") == expected
        assert self.cache.get_document("fid") == expected

    def test_restore_overwrites_stale(self):
        self.cache.store_document("fid", self.doc)
        self.cache.mark_dirty("fid")
        new_doc = {"title": "Updated"}
        self.cache.store_document("fid", new_doc)
        assert self.cache.get_document("fid") == new_doc

    def test_store_with_current_epoch_succeeds(self):
        epoch = self.cache.snapshot_epoch()
        self.cache.store_document("fid", self.doc, epoch=epoch)
        assert self.cache.get_document("fid") == self.doc

    def test_invalidating_another_doc_does_not_skip_the_store(self):
        epoch = self.cache.snapshot_epoch()
        self.cache.mark_dirty("other")
        self.cache.store_document("fid", self.doc, epoch=epoch)
        assert self.cache.get_document("fid") == self.doc

    def test_document_revision_mismatch_causes_miss(self):
        self.cache.store_document("fid", {"title": "T", "revisionId": "r1"})
        assert self.cache.get_document("fid", current_revision_id="r2") is None

    def test_document_without_revision_misses_when_one_is_given(self):
        self.cache.store_document("fid", {"title": "T"})
        assert self.cache.get_document("fid", current_revision_id="r1") is None

    def test_mark_dirty_covers_the_document_entry(self):
        self.cache.store_document("fid", {"title": "T"})
        self.cache.mark_dirty("fid")
        assert self.cache.get_document("fid") is None

    def test_mark_dirty_covers_an_older_servers_bare_key_entry(self):
        # get_doc_content (removed in #1621) cached under the bare file_id; an older
        # server sharing the DB still reads that row, so an edit here must mark it.
        self.cache._replace("fid", {"content": "old"})
        self.cache.mark_dirty("fid")
        row = self.cache._fetch_row("dirty", "fid")
        assert row is not None and row["dirty"]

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


def _http_error(status: int, reason: str = "x") -> HttpError:
    content = f'{{"error": {{"errors": [{{"reason": "{reason}"}}]}}}}'.encode()
    return HttpError(SimpleNamespace(status=status, reason=reason), content)


class _FakeDrive:
    """A Drive client whose revisions().get answers `head` and files().get answers
    `meta`, each a dict or an exception to raise, recording each call."""

    _http = SimpleNamespace(credentials=None)

    def __init__(self, head, meta=None):
        self.head = head
        self.meta = meta if meta is not None else {"modifiedTime": "m1"}
        self.calls = []

    def _resource(self, name, answer):
        outer = self

        class _Resource:
            def get(self, **kwargs):
                outer.calls.append((name, kwargs))

                class _Request:
                    def execute(self, **_):
                        result = getattr(outer, answer)
                        if isinstance(result, Exception):
                            raise result
                        return result

                return _Request()

        return _Resource()

    def revisions(self):
        return self._resource("revisions", "head")

    def files(self):
        return self._resource("files", "meta")


_SERVE_BY_TTL = SourceCheck(version=None, servable=True, storable=False)
_READ_LIVE = SourceCheck(version=None, servable=False, storable=False)


class TestCheckSource:
    async def test_validation_off_serves_by_ttl(self, monkeypatch):
        monkeypatch.setattr(cache_module, "CACHE_VALIDATE_MODIFIED_TIME", False)
        drive = _FakeDrive({"id": "1", "modifiedTime": "t"})
        expected = SourceCheck(version=None, servable=True, storable=True)
        assert await check_source(drive, "fid") == expected
        assert drive.calls == []

    async def test_no_drive_service_serves_by_ttl(self):
        expected = SourceCheck(version=None, servable=True, storable=True)
        assert await check_source(None, "fid") == expected

    async def test_readable_head_is_the_version_in_one_read(self):
        drive = _FakeDrive({"id": "42", "modifiedTime": "2026-01-01T00:00:00Z"})
        expected = SourceCheck(version="rev:42@2026-01-01T00:00:00Z", servable=True, storable=True)
        assert await check_source(drive, "fid") == expected
        assert drive.calls == [
            ("revisions", {"fileId": "fid", "revisionId": "head", "fields": "id,modifiedTime"})
        ]

    async def test_a_merged_revision_still_reads_as_changed(self):
        # Same id, later modifiedTime: Drive folded an edit into the head revision.
        a = await check_source(_FakeDrive({"id": "7", "modifiedTime": "t1"}), "f")
        b = await check_source(_FakeDrive({"id": "7", "modifiedTime": "t2"}), "f")
        assert a.version != b.version

    async def test_viewer_falls_back_to_modified_time(self):
        # A viewer or commenter can't read revisions: Drive answers 404 (live,
        # #1790). Its lookups keep develop's modifiedTime check rather than
        # losing the cache (PR #1820 QA round 1).
        drive = _FakeDrive(_http_error(404), {"modifiedTime": "2026-01-01T00:00:00Z"})
        expected = SourceCheck(version="mtime:2026-01-01T00:00:00Z", servable=True, storable=True)
        assert await check_source(drive, "fid") == expected
        assert [name for name, _ in drive.calls] == ["revisions", "files"]
        assert drive.calls[1][1]["fields"] == "modifiedTime"
        assert drive.calls[1][1]["supportsAllDrives"] is True

    async def test_head_with_no_id_falls_back_to_modified_time(self):
        check = await check_source(_FakeDrive({}, {"modifiedTime": "m"}), "fid")
        assert check.version == "mtime:m"

    async def test_unanswered_head_read_serves_by_ttl_without_storing(self):
        # Google didn't answer: serve what's cached, as develop did and as
        # fetch_sheets' stale fallback does; don't fall back to a second read.
        unanswered = (
            _http_error(500),
            _http_error(429),
            _http_error(403, "userRateLimitExceeded"),
            TimeoutError("timed out"),
        )
        for error in unanswered:
            drive = _FakeDrive(error)
            assert await check_source(drive, "fid") == _SERVE_BY_TTL, error
            assert [name for name, _ in drive.calls] == ["revisions"]

    async def test_unanswered_modified_time_read_serves_by_ttl(self):
        drive = _FakeDrive(_http_error(404), _http_error(503))
        assert await check_source(drive, "fid") == _SERVE_BY_TTL

    async def test_both_reads_refused_reads_live(self):
        # No access, or the file is gone: nothing cached is served, and the live
        # read reports Google's answer (GHSA-8jqx-w7j8-6xwm).
        for meta in (_http_error(404), _http_error(403, "insufficientFilePermissions")):
            assert await check_source(_FakeDrive(_http_error(404), meta), "fid") == _READ_LIVE

    async def test_no_modified_time_reads_live(self):
        assert await check_source(_FakeDrive(_http_error(404), {}), "fid") == _READ_LIVE

    async def test_other_head_error_reads_live(self):
        # Not an HTTP answer and not transient (a refresh failure, say): no
        # fallback read; the live read raises it on its own path (#873).
        drive = _FakeDrive(RuntimeError("refresh failed"))
        assert await check_source(drive, "fid") == _READ_LIVE
        assert [name for name, _ in drive.calls] == ["revisions"]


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
    return _FakeDrive({"id": "v2", "modifiedTime": "t"})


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
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="rev:v2@t")
        sheets = FakeSheetsService(result=_NEW_SHEET)
        result = await fetch_sheets(sheets, "sid", cache, _FakeDriveService())
        assert result[0].title == "Old"

    async def test_viewer_is_served_while_modified_time_matches(self):
        # PR #1820 QA round 1: a viewer keeps the cache, checked by modifiedTime.
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        viewer_drive = _FakeDrive(_http_error(404), {"modifiedTime": "m1"})
        await fetch_sheets(FakeSheetsService(result=_NEW_SHEET), "sid", cache, viewer_drive)
        renamed = {"sheets": [{"properties": {"title": "Renamed", "sheetId": 1}}]}
        result = await fetch_sheets(FakeSheetsService(result=renamed), "sid", cache, viewer_drive)
        assert result[0].title == "New"  # served: modifiedTime hasn't moved
        viewer_drive.meta = {"modifiedTime": "m2"}
        result = await fetch_sheets(FakeSheetsService(result=renamed), "sid", cache, viewer_drive)
        assert result[0].title == "Renamed"

    async def test_unanswered_check_serves_the_entry_and_keeps_it(self):
        # PR #1820 QA round 1: a 5xx on the head read serves by TTL, and a fetch it
        # makes isn't stored, so the good versioned entry isn't overwritten.
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="rev:v2@t")
        down = _FakeDrive(_http_error(503))
        result = await fetch_sheets(FakeSheetsService(result=_NEW_SHEET), "sid", cache, down)
        assert result[0].title == "Old"
        cache.mark_dirty("sid")
        result = await fetch_sheets(FakeSheetsService(result=_NEW_SHEET), "sid", cache, down)
        assert result[0].title == "New"  # dirty, so fetched live...
        assert cache.get_sheets("sid") is None  # ...and not stored

    async def test_refused_check_reads_live_and_stores_nothing(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        cache.store("sid", [SheetInfo(title="Old", sheet_id=0)], source_version="mtime:m1")
        refused = _FakeDrive(_http_error(404), _http_error(404))
        result = await fetch_sheets(FakeSheetsService(result=_NEW_SHEET), "sid", cache, refused)
        assert result[0].title == "New"
        # Not stored: the earlier entry is still the one there.
        assert cache.get_sheets("sid", current_version="mtime:m1")[0].title == "Old"

    async def test_edit_seen_as_soon_as_the_head_moves(self):
        cache = SheetStructureCache(db_path=DB, ttl=1000, principal="test")
        drive = _FakeDrive({"id": "5", "modifiedTime": "t5"})
        sheets = FakeSheetsService(result=_NEW_SHEET)
        await fetch_sheets(sheets, "sid", cache, drive)
        drive.head = {"id": "6", "modifiedTime": "t6"}  # an outside edit
        renamed = {
            "properties": {"title": "New Title"},
            "sheets": [{"properties": {"title": "Renamed", "sheetId": 1}}],
        }
        result = await fetch_sheets(FakeSheetsService(result=renamed), "sid", cache, drive)
        assert result[0].title == "Renamed"


class TestGetSheetIdModifiedTimePropagation:
    """Regression test (issue #99 review): _get_sheet_id is the sheet-name-to-ID
    resolver used by ~11 write-path tools (add_rows_or_columns, format_cells, rename_sheet,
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
        # The row was re-stored with a real source_version ("rev:v2@t", from
        # _FakeDriveService) rather than silently omitting the key.
        assert cache.get_sheets("sid", current_version="rev:v2@t") is not None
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
        doc.store_document("fid", {"title": "Doc"})
        struct.mark_all_dirty()
        assert struct.get_sheets("sid") is None
        assert doc.get_document("fid") is not None  # different namespace, unaffected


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
        cache.store_document("fid", {"title": "Doc"})
        cache._conn.close()
        assert cache.get_document("fid") is None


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


class TestOpenDeletesOnlyAnUnusableFile:
    """#1882: the default DB is shared by every server process of the same user,
    so _open deletes it only when a fresh connection reads the file as corrupt —
    not when the open merely failed, which may be another process's doing."""

    def test_a_garbage_header_file_is_deleted_and_recreated(self, tmp_path):
        # "file is not a database" is a DatabaseError, not an OperationalError,
        # so it once escaped _open's handlers and crashed the caller instead of
        # reaching the delete-and-retry path written for it.
        db = str(tmp_path / "corrupt.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)

        conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        assert os.path.exists(db)  # recreated fresh, not fallen back

    def test_the_corruption_gate_reads_quick_check(self, tmp_path):
        healthy = str(tmp_path / "healthy.db")
        conn = sqlite3.connect(healthy)
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        conn.close()
        garbage = str(tmp_path / "garbage.db")
        with open(garbage, "wb") as f:
            f.write(b"not a database at all" * 10)

        assert cache_module._file_reads_corrupt(healthy) is False
        assert cache_module._file_reads_corrupt(garbage) is True

    @pytest.mark.parametrize("message", ["disk I/O error", "database is locked"])
    def test_a_transient_open_failure_leaves_the_shared_file_alone(
        self, tmp_path, monkeypatch, caplog, message
    ):
        # The QA incident: one transient "disk I/O error" under other live
        # connections deleted the shared DB and cascaded. The open is retried
        # briefly, then falls back to :memory: with the file untouched.
        db = str(tmp_path / "shared.db")
        other = sqlite3.connect(db)  # a live connection, as another process's
        other.execute("CREATE TABLE t (x)")
        other.commit()
        real_connect = cache_module._connect

        def flaky(path):
            if path == ":memory:":
                return real_connect(path)
            raise sqlite3.OperationalError(message)

        monkeypatch.setattr(cache_module, "_connect", flaky)
        monkeypatch.setattr(cache_module, "_OPEN_RETRY_SECONDS", 0.05)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            try:
                fallback = _open(db)
            finally:
                other.close()
        try:
            assert fallback.execute("PRAGMA database_list").fetchone()[2] == ""
            assert fallback.execute("SELECT 1").fetchone()
        finally:
            fallback.close()
        assert os.path.exists(db), "the shared file was deleted"
        assert not any("deleted and retrying" in r.message for r in caplog.records)

    def test_a_transient_error_then_a_successful_retry_returns_the_file(
        self, tmp_path, monkeypatch
    ):
        # #1891 item 4: the retry exists to carry a transient failure across,
        # so it has to be able to succeed — one disk I/O error, then the open
        # returns the file-backed connection.
        db = str(tmp_path / "shared.db")
        real_connect = cache_module._connect
        failures = [sqlite3.OperationalError("disk I/O error")]

        def flaky(path):
            if path == ":memory:":
                return real_connect(path)
            if failures:
                raise failures.pop()
            return real_connect(path)

        monkeypatch.setattr(cache_module, "_connect", flaky)
        conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()

    def test_a_locked_open_is_not_retried(self, tmp_path, monkeypatch, caplog):
        # #1891 item 3: _connect already waits locks out (busy_timeout,
        # _enable_wal's own 5 s retry); retrying "locked" here stacked the
        # waits to ~20 s on the event loop. #1919: the fallback still says so
        # in the log — #1895 made it silent.
        db = str(tmp_path / "shared.db")
        real_connect = cache_module._connect
        attempts = {"n": 0}

        def always_locked(path):
            if path == ":memory:":
                return real_connect(path)
            attempts["n"] += 1
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(cache_module, "_connect", always_locked)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            try:
                fallback = _open(db)
            finally:
                assert attempts["n"] == 1, "the locked open was retried past _connect's own waits"
        try:
            assert fallback.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            fallback.close()
        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert any(
            "database is locked" in m and "falling back to :memory:" in m for m in warnings
        ), warnings

    def test_the_read_only_uri_keeps_a_unc_server_out_of_the_authority(self):
        # #1919: as_uri() puts a UNC path's server in the URI authority, which
        # SQLite rejects ("invalid uri authority"), so the corruption check
        # read every file on a network share as not corrupt.
        unc = PureWindowsPath(r"\\server\share\dir\cache.db")
        assert cache_module._read_only_uri_for(unc) == (
            "file:////server/share/dir/cache.db?mode=ro"
        )
        drive = PureWindowsPath(r"C:\Users\a b\cache#1.db")
        assert cache_module._read_only_uri_for(drive) == (
            "file:///C:/Users/a%20b/cache%231.db?mode=ro"
        )

    def test_sqlite_accepts_the_unc_uri(self):
        # SQLite parses the empty-authority form and only fails to find the
        # file here; the as_uri() form fails at the URI itself. Run on any OS:
        # it checks SQLite's URI parser, not a Windows share.
        uri = cache_module._read_only_uri_for(PureWindowsPath(r"\\server\share\cache.db"))
        with pytest.raises(sqlite3.OperationalError) as exc_info:
            sqlite3.connect(uri, uri=True)
        assert "authority" not in str(exc_info.value)
        with pytest.raises(sqlite3.OperationalError, match="authority"):
            sqlite3.connect("file://server/share/cache.db?mode=ro", uri=True)

    def test_the_read_only_uri_opens_a_local_path(self, tmp_path):
        db = str(tmp_path / "with space#and%marks.db")
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        conn.close()
        ro = sqlite3.connect(cache_module._read_only_uri(db), uri=True)
        try:
            assert ro.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                ro.execute("CREATE TABLE u (x)")
        finally:
            ro.close()

    def test_the_corruption_check_is_read_only(self, tmp_path):
        # #1891 item 1: the check opens mode=ro and answers "not corrupt" for
        # a path that has become a symlink, so it can never create a file or
        # follow into one _prepare hasn't vetted.
        missing = str(tmp_path / "missing.db")
        assert cache_module._file_reads_corrupt(missing) is False
        assert not os.path.exists(missing), "the corruption check created the file"

        target = str(tmp_path / "target.db")
        with open(target, "wb") as f:
            f.write(b"not a database at all" * 10)
        link = str(tmp_path / "link.db")
        os.symlink(target, link)
        assert cache_module._file_reads_corrupt(link) is False

    def test_a_file_refused_on_the_retry_never_reaches_the_corruption_check(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1891 item 1: the first open fails with a sqlite error, and by the
        # retry another process has swapped the file for a symlink. The
        # refused file must skip the corruption gate — opening it (and
        # deleting it on a failed quick_check) isn't this process's call.
        db = str(tmp_path / "shared.db")
        elsewhere = str(tmp_path / "elsewhere.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(elsewhere, "wb") as f:
            f.write(b"not a database at all" * 10)
        real_connect = cache_module._connect
        first = {"done": False}

        def swap_then_real(path):
            if path == ":memory:":
                return real_connect(path)
            if not first["done"]:
                first["done"] = True
                raise sqlite3.DatabaseError("file is not a database")
            os.remove(db)
            os.symlink(elsewhere, db)
            return real_connect(path)  # _prepare refuses the symlink

        monkeypatch.setattr(cache_module, "_connect", swap_then_real)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            fallback = _open(db)
        try:
            assert fallback.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            fallback.close()
        assert os.path.islink(db), "the refused symlink was deleted by the corruption path"
        assert os.path.exists(elsewhere)
        assert not any("deleted and retrying" in r.message for r in caplog.records)

    def test_a_file_replaced_while_it_read_as_corrupt_is_not_deleted(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1891 item 2: two processes read the file as corrupt, both delete,
        # and the second delete removes the first process's fresh file. The
        # inode recheck keeps a file another process recreated while this
        # one was still reading it.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        real_corrupt = cache_module._file_reads_corrupt

        def replaced_while_checking(path):
            verdict = real_corrupt(path)
            # Another process deleted the corrupt file and recreated it fresh
            # while this process was still reading it.
            os.remove(db)
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE t (x)")
            conn.commit()
            conn.close()
            return verdict

        monkeypatch.setattr(cache_module, "_file_reads_corrupt", replaced_while_checking)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            fallback = _open(db)
        try:
            assert fallback.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            fallback.close()
        assert os.path.exists(db), "the other process's recreated file was deleted"
        conn = sqlite3.connect(db)
        try:
            assert (
                conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 't'").fetchone()[0]
                == 1
            )
        finally:
            conn.close()
        assert any("replaced by another process" in r.message for r in caplog.records)

    def test_a_sidecar_replaced_while_the_file_read_as_corrupt_is_left_alone(
        self, tmp_path, monkeypatch
    ):
        # #1913 item 1: the -shm this process saw when the file read corrupt is
        # gone by the unlink — another process replaced it — so what sits at
        # that name now isn't the corrupt file's sidecar and must survive. The
        # -shm is the sidecar that survives the failed opens (sqlite drops an
        # invalid -wal itself), so it's the one the gate can be seen sparing.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        shm = db + "-shm"
        with open(shm, "wb") as f:
            f.write(b"stale shm" * 512)
        elsewhere = str(tmp_path / "elsewhere.db")
        # The unlink is what must leave the replacement alone; whatever the
        # reconnect does with the path afterwards is sqlite's own business.
        unlinked = []
        gate_passed = {"done": False}
        real_remove = os.remove
        real_corrupt = cache_module._file_reads_corrupt

        def replaced_shm_while_checking(path):
            verdict = real_corrupt(path)
            # Another process replaced the sidecar while this process read the
            # file: a fresh inode (created while the old one still held its
            # own) moved into place, not the freed one reused.
            with open(elsewhere, "wb") as f:
                f.write(b"another process's shm" * 100)
            if os.path.exists(shm):
                real_remove(shm)
            os.rename(elsewhere, shm)
            gate_passed["done"] = True
            return verdict

        def recording_remove(path):
            if gate_passed["done"]:
                unlinked.append(path)
            return real_remove(path)

        monkeypatch.setattr(cache_module, "_file_reads_corrupt", replaced_shm_while_checking)
        monkeypatch.setattr(cache_module.os, "remove", recording_remove)
        conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        assert db in unlinked, "the corrupt file itself survived the delete"
        assert shm not in unlinked, "another process's sidecar was unlinked"

    def test_a_sidecar_appearing_during_the_corruption_read_is_left_alone(
        self, tmp_path, monkeypatch
    ):
        # #1913 item 1: no sidecar existed when the file read corrupt, so one
        # that exists by the unlink belongs to another process's open of that
        # file — the corrupt file's own cleanup must not remove it.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        shm = db + "-shm"
        unlinked = []
        gate_passed = {"done": False}
        real_remove = os.remove
        real_corrupt = cache_module._file_reads_corrupt

        def shm_appears_while_checking(path):
            verdict = real_corrupt(path)
            # Another process's open created the -shm while this process was
            # still reading.
            with open(shm, "wb") as f:
                f.write(b"another process's shm" * 100)
            gate_passed["done"] = True
            return verdict

        def recording_remove(path):
            if gate_passed["done"]:
                unlinked.append(path)
            return real_remove(path)

        monkeypatch.setattr(cache_module, "_file_reads_corrupt", shm_appears_while_checking)
        monkeypatch.setattr(cache_module.os, "remove", recording_remove)
        conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        assert db in unlinked, "the corrupt file was not deleted and retried"
        assert shm not in unlinked, "a sidecar that appeared during the read was unlinked"

    def test_a_file_recreated_while_the_corrupt_one_was_deleted_keeps_its_sidecars(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1913 item 1: another process deleted the corrupt file and put a
        # fresh DB there while this process was between its own unlink and the
        # sidecars — the fresh DB's sidecars are live files, not garbage of the
        # corrupt one.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(db + "-wal", "wb") as f:
            f.write(b"stale wal" * 512)
        real_remove = os.remove
        recreated = {"done": False}

        def remove_then_recreate(path):
            real_remove(path)
            if path != db or recreated["done"]:
                return
            recreated["done"] = True
            # Another process recreates a fresh DB the instant the corrupt
            # file is gone, in WAL mode, so its sidecars exist right away.
            conn = sqlite3.connect(db)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE t (x)")
            conn.commit()
            conn.close()

        monkeypatch.setattr(cache_module.os, "remove", remove_then_recreate)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        assert any(
            "recreated while the corrupt one was deleted" in r.message for r in caplog.records
        )
        fresh = sqlite3.connect(db)
        try:
            assert (
                fresh.execute("SELECT count(*) FROM sqlite_master WHERE name = 't'").fetchone()[0]
                == 1
            )
        finally:
            fresh.close()

    def test_the_corrupt_file_s_own_sidecars_go_with_it(self, tmp_path):
        # The narrowing must not spare the corrupt file's own sidecars: with
        # nothing else touching them they go with the file, and only the fresh
        # connection's own sidecars (gone again once it closes) can remain.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        tags = {"-wal": b"stale wal" * 512, "-shm": b"stale shm" * 512}
        for suffix, tag in tags.items():
            with open(db + suffix, "wb") as f:
                f.write(tag)

        conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
        finally:
            conn.close()
        assert os.path.exists(db), "the corrupt file was deleted and recreated"
        for suffix, tag in tags.items():
            if os.path.exists(db + suffix):
                with open(db + suffix, "rb") as f:
                    assert f.read() != tag, f"the corrupt file's {suffix} survived the delete"

    def test_a_symlinked_sidecar_blocks_the_delete_gate(self, tmp_path, monkeypatch, caplog):
        # #1913 item 2: _prepare refused the open, but by the corruption check
        # another process has swapped a sidecar for a symlink — the gate
        # lstat-checks each sidecar the way _check_own_file does, answers "not
        # corrupt", and nothing is deleted.
        db = str(tmp_path / "shared.db")
        elsewhere = str(tmp_path / "elsewhere.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(elsewhere, "wb") as f:
            f.write(b"someone else's data" * 10)
        shm = db + "-shm"
        real_connect = cache_module._connect
        attempts = {"n": 0}

        def swap_sidecar_then_fail(path):
            if path == ":memory:":
                return real_connect(path)
            attempts["n"] += 1
            if attempts["n"] == 2:
                os.symlink(elsewhere, shm)
            raise sqlite3.DatabaseError("file is not a database")

        monkeypatch.setattr(cache_module, "_connect", swap_sidecar_then_fail)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            fallback = _open(db)
        try:
            assert fallback.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            fallback.close()
        assert os.path.islink(shm), "the symlinked sidecar was deleted"
        assert os.path.exists(elsewhere)
        assert not any("deleted and retrying" in r.message for r in caplog.records)

    def test_an_unlstatable_sidecar_path_answers_not_corrupt(self, tmp_path):
        # #1933 item 2: a sidecar path that can't be lstat'd at gate time — a
        # parent that turned into a regular file, a permission change — raised
        # ENOTDIR/EACCES out of _check_own_file, and only _CacheFileRefused was
        # caught, so the error escaped _open and failed the tool call.
        regular = tmp_path / "regular.txt"
        regular.write_bytes(b"a regular file where a directory should be")
        under = str(regular / "shared.db")

        assert cache_module._file_reads_corrupt(under) is False

    def test_a_file_deleted_by_another_process_before_the_remove_is_fine(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1933: if another process deleted the corrupt file between the read
        # and our os.remove, FileNotFoundError is the remove having succeeded,
        # not a delete that failed — carry on to the reconnect.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        real_remove = os.remove

        def removing_twice(path):
            if path == db:
                real_remove(path)
                raise FileNotFoundError(2, "No such file or directory")
            return real_remove(path)

        monkeypatch.setattr(cache_module.os, "remove", removing_twice)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        assert "could not be deleted" not in caplog.text

    def test_a_remove_that_fails_does_not_claim_the_file_was_recreated(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1933 item 3a: the "recreated while the corrupt one was deleted"
        # line was logged even when the delete itself failed — e.g. on Windows,
        # a file another process holds open. What's still at the path then is
        # the corrupt file, not a fresh recreation of it.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(db + "-shm", "wb") as f:
            f.write(b"stale shm" * 512)
        real_remove = os.remove

        def failing_remove(path):
            if path == db:
                raise PermissionError(13, "another process holds the file open")
            return real_remove(path)

        monkeypatch.setattr(cache_module.os, "remove", failing_remove)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            conn.close()
        assert "could not be deleted" in caplog.text
        assert not any("recreated" in r.message for r in caplog.records)
        assert os.path.exists(db), "the corrupt file was deleted despite the failed remove"
        assert os.path.exists(db + "-shm"), "a sidecar was unlinked despite the failed remove"

    def test_a_refused_sidecar_is_not_logged_as_passing_quick_check(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1933 item 3b: when a refused sidecar — a symlink, another user's —
        # makes the gate answer "not corrupt", the fallback log claimed the
        # file "passes quick_check", which isn't what happened. The sidecar
        # turns into a symlink between the two _connect attempts, the same
        # window test_a_symlinked_sidecar_blocks_the_delete_gate stages — before
        # the corruption read holds any fd on it.
        db = str(tmp_path / "shared.db")
        elsewhere = str(tmp_path / "elsewhere.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(elsewhere, "wb") as f:
            f.write(b"someone else's data" * 10)
        shm = db + "-shm"
        real_connect = cache_module._connect
        attempts = {"n": 0}

        def swap_sidecar_then_fail(path):
            if path == ":memory:":
                return real_connect(path)
            attempts["n"] += 1
            if attempts["n"] == 2:
                os.symlink(elsewhere, shm)
            raise sqlite3.DatabaseError("file is not a database")

        monkeypatch.setattr(cache_module, "_connect", swap_sidecar_then_fail)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            conn.close()
        assert os.path.islink(shm), "the refused sidecar was deleted"
        assert not any("passes quick_check" in r.message for r in caplog.records)
        assert any("doesn't read the file as corrupt" in r.message for r in caplog.records)

    def test_a_failed_remove_reconnects_to_a_file_another_process_put_there(
        self, tmp_path, monkeypatch, caplog
    ):
        # #1942: on Windows the remove also fails when another process has just
        # recreated the file and holds it open. That file is the healthy shared DB.
        db = str(tmp_path / "shared.db")
        with open(db, "wb") as f:
            f.write(b"not a database at all" * 10)
        with open(db + "-shm", "wb") as f:
            f.write(b"stale shm" * 512)
        real_remove = os.remove
        others = []
        tried = []

        def replaced_then_refused(path):
            if path != db:
                tried.append(path)
                return real_remove(path)
            real_remove(db)
            real_remove(db + "-shm")
            conn = sqlite3.connect(db)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE t (x)")
            conn.commit()
            others.append(conn)
            raise PermissionError(13, "another process holds the file open")

        monkeypatch.setattr(cache_module.os, "remove", replaced_then_refused)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == db
            assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0
        finally:
            conn.close()
            for other in others:
                other.close()
        assert not {db + "-shm", db + "-wal"} & set(tried), "the new file's sidecar was unlinked"
        assert "reconnecting to the new file" in caplog.text
        assert "deleted and retrying" not in caplog.text

    @posix_only
    def test_a_sidecar_s_inode_cant_be_reused_while_the_file_is_checked(self, tmp_path):
        # #1942 (from #1933 item 1): Linux gives a new file the inode number of one
        # just deleted, so the number alone can't tell a replacement sidecar apart
        # unless the old inode is still allocated.
        db = str(tmp_path / "shared.db")
        shm = db + "-shm"
        with open(shm, "wb") as f:
            f.write(b"stale shm")
        inode = os.stat(shm).st_ino

        with cache_module._pinned_sidecars(db) as seen:
            assert seen["-shm"] == (os.stat(shm).st_dev, inode)
            assert seen["-wal"] is None
            os.remove(shm)
            held = [e for e in os.scandir(tmp_path) if e.stat().st_ino == inode]
            assert held, "nothing keeps the deleted sidecar's inode allocated"
            with open(shm, "wb") as f:
                f.write(b"another process's shm")
            assert os.stat(shm).st_ino != inode

        assert os.listdir(tmp_path) == ["shared.db-shm"], "a pin was left behind"

    @posix_only
    def test_a_sidecar_that_cant_be_linked_is_still_compared_by_inode(self, tmp_path, monkeypatch):
        def no_links(*args, **kwargs):
            raise PermissionError(1, "no hard links on this filesystem")

        monkeypatch.setattr(cache_module.os, "link", no_links)
        db = str(tmp_path / "shared.db")
        with open(db + "-shm", "wb") as f:
            f.write(b"stale shm")
        st = os.stat(db + "-shm")
        with cache_module._pinned_sidecars(db) as seen:
            assert seen == {"-shm": (st.st_dev, st.st_ino), "-wal": None}

    @posix_only
    def test_pins_a_killed_process_left_are_removed_at_a_later_open(self, tmp_path, monkeypatch):
        # PR #1958 QA round 1: they hold cached data, and nothing removed them.
        db = str(tmp_path / "shared.db")
        for suffix in ("-wal", "-shm"):
            with open(db + suffix, "wb") as f:
                f.write(b"cached data")
        killed = cache_module._pinned_sidecars(db)
        killed.__enter__()  # never exited, as under SIGKILL
        pins = {n for n in os.listdir(tmp_path) if ".pin-" in n}
        assert len(pins) == 2
        unrelated = {"shared.db-wal.pin-notes.txt", "other.db-wal.pin-1-abc"}
        for name in unrelated:
            (tmp_path / name).write_bytes(b"")

        cache_module._remove_stale_pins(db)
        assert pins <= set(os.listdir(tmp_path)), "a pin still in use was removed"

        now = time.time()
        monkeypatch.setattr(
            cache_module.time, "time", lambda: now + cache_module._STALE_PIN_SECONDS + 2
        )
        _open(db).close()
        left = set(os.listdir(tmp_path))
        assert not pins & left
        assert unrelated <= left


_INSERT = (
    "INSERT INTO cache(principal, namespace, key, value, fetched_at) VALUES('p', 'n', ?, 'v', 0)"
)


def _in_another_process(db: str, code: str) -> str:
    """Run `code` in a fresh interpreter with `c` connected to `db` and `INSERT` set."""
    script = f"import sqlite3\nc = sqlite3.connect({db!r})\nINSERT = {_INSERT!r}\n{code}\nc.close()"
    return subprocess.run(
        [sys.executable, "-c", script], check=True, capture_output=True, text=True, timeout=30
    ).stdout


class TestOpenKeepsLiveLocks:
    """#1942: closing any descriptor on a file drops all of the process's POSIX locks
    on it, so _open must never open a DB file or sidecar that's already there."""

    def test_a_write_after_another_process_closes_is_not_lost(self, tmp_path):
        # The bug as observed on SQLite 3.50.4. Some other versions hide it, so the
        # next test checks the rule itself.
        db = str(tmp_path / "shared.db")
        conns = [_open(db) for _ in range(5)]
        try:
            conns[0].execute(_INSERT, ("first",))
            conns[0].commit()
            _in_another_process(db, "c.execute(INSERT, ('theirs',)); c.commit()")
            conns[0].execute(_INSERT, ("late",))
            conns[0].commit()
            seen = _in_another_process(
                db, "print(*sorted(r[0] for r in c.execute('SELECT key FROM cache')))"
            )
        finally:
            for conn in conns:
                conn.close()
        assert seen.split() == ["first", "late", "theirs"]

    @posix_only  # Windows does open it, below: closing costs no other handle its locks
    @pytest.mark.parametrize("corrupt", [False, True])
    def test_an_existing_file_is_never_opened_outside_sqlite(self, tmp_path, monkeypatch, corrupt):
        db = str(tmp_path / "shared.db")
        if corrupt:  # the delete path handles the sidecars too
            for suffix in ("", "-wal", "-shm"):
                with open(db + suffix, "wb") as f:
                    f.write(b"not a database at all" * 100)
            first = None
        else:
            first = _open(db)
        opened_existing = []
        real_open = os.open

        def recording_open(path, *args, **kwargs):
            if os.path.lexists(path):
                opened_existing.append(path)
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(cache_module.os, "open", recording_open)
        second = _open(db)
        monkeypatch.undo()
        try:
            assert second.execute("PRAGMA database_list").fetchone()[2] == db
        finally:
            second.close()
            if first is not None:
                first.close()
        assert opened_existing == []

    @posix_only
    def test_a_new_file_is_created_owner_only(self, tmp_path):
        db = str(tmp_path / "new.db")
        old = os.umask(0)
        try:
            cache_module._create_if_absent(db)
        finally:
            os.umask(old)
        assert stat.S_IMODE(os.stat(db).st_mode) == 0o600

    @posix_only
    @pytest.mark.parametrize("dangling", [False, True])
    def test_a_symlink_is_refused_and_never_followed(self, tmp_path, dangling):
        target = tmp_path / "target"
        if not dangling:
            target.write_bytes(b"")
        link = str(tmp_path / "cache.db")
        os.symlink(target, link)
        with pytest.raises(cache_module._CacheFileRefused):
            cache_module._create_if_absent(link)
        assert target.exists() is not dangling

    @posix_only
    def test_a_symlink_planted_between_the_check_and_the_create_is_refused(
        self, tmp_path, monkeypatch
    ):
        target = tmp_path / "target"
        link = str(tmp_path / "cache.db")
        real_open = os.open

        def planted(path, *args, **kwargs):
            if not os.path.lexists(link):
                os.symlink(target, link)
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(cache_module.os, "open", planted)
        with pytest.raises(cache_module._CacheFileRefused):
            cache_module._create_if_absent(link)
        assert not target.exists()

    def test_a_file_that_cant_be_written_falls_back_to_memory(self, tmp_path, monkeypatch, caplog):
        # A read-only filesystem: SQLite alone would open the file read-only, serving
        # rows no mark_dirty can reach.
        db = str(tmp_path / "shared.db")
        _open(db).close()
        monkeypatch.setattr(cache_module.os, "access", lambda *a, **k: False)
        with caplog.at_level("WARNING", logger="mcp_gee_sweet.cache"):
            conn = _open(db)
        try:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == ""
        finally:
            conn.close()
        assert "Cache file not usable" in caplog.text
        assert os.path.exists(db)

    @permissions_enforced
    def test_windows_opens_the_file_because_access_misses_acls(self, tmp_path, monkeypatch):
        # PR #1958 QA round 1. Simulates Windows: access() says yes, the open says no.
        db = str(tmp_path / "shared.db")
        with open(db, "wb"):
            pass
        os.chmod(db, 0o444)
        monkeypatch.setattr(cache_module, "_POSIX", False)
        monkeypatch.setattr(cache_module.os, "access", lambda *a, **k: True)
        with pytest.raises(PermissionError):
            cache_module._create_if_absent(db)

    @pytest.mark.skipif(os.name != "nt", reason="NTFS ACLs")
    def test_an_acl_denying_writes_falls_back_to_memory(self, tmp_path):
        db = str(tmp_path / "shared.db")
        _open(db).close()
        everyone = "*S-1-1-0"
        subprocess.run(["icacls", db, "/deny", f"{everyone}:(WD,AD)"], check=True)
        try:
            assert os.access(db, os.W_OK), "access() sees the ACL: the open is redundant"
            conn = _open(db)
            try:
                assert conn.execute("PRAGMA database_list").fetchone()[2] == ""
            finally:
                conn.close()
        finally:
            subprocess.run(["icacls", db, "/remove:d", everyone], check=True)

    def test_a_file_deleted_during_the_check_is_created(self, tmp_path, monkeypatch):
        db = str(tmp_path / "shared.db")
        with open(db, "wb"):
            pass

        def vanished(path, mode):
            os.remove(path)
            return False

        monkeypatch.setattr(cache_module.os, "access", vanished)
        cache_module._create_if_absent(db)
        assert os.path.exists(db)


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
