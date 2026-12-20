"""The five SQLite caches behind the Sheets, Drive, Docs and Calendar reads.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

The five SQLite caches (GHSA-8jqx-w7j8-6xwm).

- Every read and store filters on the instance's fixed `principal` (the Google identity,
  bound by `auth.ensure_cache_principal` from `reauth.before_call` and
  `_build_context`); unbound, reads miss and stores do nothing. Invalidation
  (`mark_dirty`, `_mark_dirty_prefix`, `mark_all_dirty`) deliberately doesn't filter, so
  a change reaches every identity's copy; only TTL expiry marks just the own row.
  Rebinding replaces all five instances (`auth._bind_caches`), never mutates one, so an
  in-flight fetch stores under the identity it fetched as. The replacement shares the
  old instance's `_Invalidations`, so #698's epoch guard spans the rebind; keep
  invalidation state on that object, never on the instance. A new read or write goes
  through `_fetch_row`/`_replace`/`_store_if_fresh`.

- A cache's connection opens at first use (the `_conn` property), not at construction. A
  context's default (unbound) instances are replaced by bound ones once the identity
  resolves, so they open the DB only if it never does (their `mark_dirty` still writes).
  A replaced instance is left for its in-flight fetch and closes its connection in
  `__del__`. No `chmod(follow_symlinks=False)`: it raises `NotImplementedError` on glibc
  < 2.32; check with `lstat`, then a plain `chmod` (`_chmod_own_file`).

- Under `CACHE_VALIDATE_MODIFIED_TIME` a sheet-structure or sheet-data entry is served
  only while the spreadsheet's head Drive revision (`revisions.get(revisionId="head")`,
  as `rev:<id>@<modifiedTime>`) matches the one it was stored at, not Drive's
  `modifiedTime` or `version`, which lag a Sheets edit by one to three minutes (#1790,
  checked live), except for an identity that can't read revisions (below). Every lookup
  goes through `check_source`, whose `SourceCheck` says what may be served and stored. A
  refused head read (Drive answers a viewer or commenter 404) falls back to
  `modifiedTime` (`mtime:<time>`), as before #1790, never to reading live on every call
  (PR #1820 QA round 1). A read Google didn't answer (`_is_transient` or a rate-limit
  403) serves by TTL, as `fetch_sheets`' stale fallback does. Only a refusal of both
  reads serves nothing. A fetch is stored only under a version the check read
  (`storable`): an unversioned entry never matches a version (`_check_source_version`),
  so storing one would overwrite a good entry with one no lookup can serve. An
  unversioned entry's miss logs its own line, never `Source modified since cache`, which
  QA reads as an edit detected.

- `fetch_sheets` serves a stale entry only on a transient error (`_is_transient`: 5xx,
  429, transport). A 403/404 is Google's answer and must propagate; a `RefreshError`
  must reach #873's path.

- `DocContentCache` holds one entry per doc: `get_doc_as_markdown`'s document under
  `<file_id>:document` (#1527). `mark_dirty(file_id)` marks by the `<file_id>:` prefix,
  so any entry keyed `<file_id>:...` is covered. It also marks the bare `<file_id>` key,
  where the removed `get_doc_content` cached a doc, since an older server sharing the DB
  still reads it; that goes one feature release after #1621.

- The default DB is in the user's own cache directory (`default_db_path`, pure at
  import); `_prepare` creates it `0700` and the files `0600`, and refuses another user's
  or a symlinked one (`_CacheFileRefused`, which `_open` answers with `:memory:`, never
  by deleting). A schema change bumps `_SCHEMA_VERSION`, which drops and recreates the
  table.

- Never open and close the DB file or a sidecar outside SQLite while it may be in use.
  On POSIX, closing any descriptor on a file drops every `fcntl` lock this process holds
  on it, so a bare open/close takes the locks of the caches already connected, and
  another process can then delete the `-wal` under them: their later writes report
  success and are lost (#1942). Check with `lstat`/`access`, create with `O_EXCL`
  (`_create_if_absent`), and keep a sidecar's inode from being reused with a hard link
  (`_pinned_sidecars`), not a held descriptor. Windows is the exception: a close there
  drops only its own handle's locks, and `access` doesn't read ACLs, so
  `_create_if_absent` does open the file.

- A pin (`_pinned_sidecars`) holds cached data, and a killed process leaves it behind:
  `_remove_stale_pins` deletes old ones at a later open, and `local_files` refuses
  them, by identity for the ones on disk (`existing_pins`) and by `pin_prefixes` for
  one created since. Change the name's format in all of these together.
"""

import contextlib
import errno
import json
import logging
import os
import pathlib
import sqlite3
import stat
import sys
import time
import unicodedata
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httplib2
from google.auth.exceptions import TransportError
from googleapiclient.errors import HttpError

from .http_transport import execute_in_thread

logger = logging.getLogger(__name__)


def _env_flag(name: str, default: str) -> bool:
    """Parse a boolean env var via an allowlist of truthy values.

    An unrecognized or misspelled value (e.g. "off", "disabled") falls back to
    disabled rather than silently staying enabled.
    """
    return os.environ.get(name, default).strip().lower() in ("true", "1", "yes", "y", "on")


def default_db_path(environ=os.environ, platform: str = sys.platform) -> str:
    """The cache DB's default location, in this user's own cache directory: Windows
    %LOCALAPPDATA%, macOS ~/Library/Caches, elsewhere an absolute $XDG_CACHE_HOME or
    ~/.cache, then mcp-gee-sweet/cache.db (GHSA-8jqx-w7j8-6xwm). Pure: creates
    nothing. With no resolvable home directory the result isn't absolute, and the
    first open falls back to an in-memory cache (`_prepare`)."""
    home = os.path.expanduser("~")
    if platform == "win32":
        base = environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    elif platform == "darwin":
        base = os.path.join(home, "Library", "Caches")
    else:
        xdg = environ.get("XDG_CACHE_HOME", "")
        # The XDG spec says to ignore a relative value.
        base = xdg if os.path.isabs(xdg) else os.path.join(home, ".cache")
    return os.path.join(base, "mcp-gee-sweet", "cache.db")


def db_path(environ=os.environ, platform: str = sys.platform) -> str:
    """CACHE_DB_PATH if set and non-empty (":memory:" included), else the default."""
    return environ.get("CACHE_DB_PATH") or default_db_path(environ, platform)


CACHE_DB_PATH = db_path()
CACHE_TTL = int(os.environ.get("CACHE_TTL", "1800"))  # 30 minutes
# When enabled, a cache hit is validated against the source file before being
# served, so edits from other users/tabs are picked up without waiting out the
# TTL: sheet structure/data against the spreadsheet's head Drive revision
# (`check_source`), doc content against Drive's modifiedTime. Costs one extra
# API call per cache lookup — disable if that overhead outweighs the benefit.
CACHE_VALIDATE_MODIFIED_TIME = _env_flag("CACHE_VALIDATE_MODIFIED_TIME", "true")

# The pre-GHSA-8jqx default: one world-readable file in /tmp shared by every user.
# Never migrated or deleted, only tightened (`_tighten_legacy_db`).
_LEGACY_DB_PATH = "/tmp/mcp_gee_sweet.db"
_legacy_db_checked = False

# Bumped when the table's shape changes. A DB at another version has its table
# dropped and recreated at open: nothing is migrated (it's a cache).
_SCHEMA_VERSION = 2

# `principal` is the Google identity the row was fetched as (see auth.py's
# ensure_cache_principal): a read only ever sees its own principal's rows.
_DDL = """
CREATE TABLE IF NOT EXISTS cache (
    principal    TEXT NOT NULL,
    namespace    TEXT NOT NULL,
    key          TEXT NOT NULL,
    value        TEXT NOT NULL,
    fetched_at   REAL NOT NULL,
    dirty        INTEGER NOT NULL DEFAULT 0,
    rows_fetched INTEGER,
    PRIMARY KEY (principal, namespace, key)
)
"""

_SIDECARS = ("", "-wal", "-shm")
# Windows has no POSIX owner or mode bits to check.
_POSIX = os.name != "nt"
# How often `_create_if_absent` starts over when the file appears or vanishes under it.
_CREATE_ATTEMPTS = 10
# A pin older than this was left by a killed process (`_remove_stale_pins`): far longer
# than a corruption check takes. Removing one still in use only unpins that check.
_STALE_PIN_SECONDS = 600


class _CacheFileRefused(OSError):
    """A cache file or directory this process mustn't use (another user's, or a
    symlink). `_open` falls back to an in-memory cache without touching it."""


def _check_own_file(path: str) -> None:
    """Refuse `path` if it exists and isn't a regular file owned by this user."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(st.st_mode):
        raise _CacheFileRefused(f"{path} isn't a regular file")
    if _POSIX and st.st_uid != os.getuid():
        raise _CacheFileRefused(f"{path} is owned by another user")


def _prepare_dir(directory: str) -> None:
    """Create the default cache directory owner-only, and check an existing one: a
    real directory, owned by this user, tightened to 0700 if it has group or other
    bits."""
    os.makedirs(directory, mode=0o700, exist_ok=True)
    st = os.lstat(directory)
    if not stat.S_ISDIR(st.st_mode):
        raise _CacheFileRefused(f"{directory} isn't a directory")
    if not _POSIX:
        return
    if st.st_uid != os.getuid():
        raise _CacheFileRefused(f"{directory} is owned by another user")
    if st.st_mode & 0o077:
        os.chmod(directory, 0o700)


def _prepare(path: str) -> None:
    """Before connecting to a file DB: set up its directory (the default location
    only; an explicit CACHE_DB_PATH's directory is left alone), then create the DB
    file owner-only without following a symlink, and refuse one that isn't ours.
    Raises OSError (`_CacheFileRefused` for a refusal)."""
    if path == default_db_path():
        if not os.path.isabs(path):
            raise _CacheFileRefused("no home directory to put the cache in")
        _prepare_dir(os.path.dirname(path))
        _tighten_legacy_db()
    for suffix in _SIDECARS:
        _check_own_file(path + suffix)
    # Ours (or absent), so make it owner-only now: that also repairs a read-only one.
    _tighten_files(path)
    _remove_stale_pins(path)
    _create_if_absent(path)


def _create_if_absent(path: str) -> None:
    """Create the DB file owner-only, or check the one that's there, without ever
    opening an existing one: closing that descriptor would drop the locks of this
    process's live connections to it (#1942, see "Invariants"). Raises OSError
    for a file that isn't ours (`_CacheFileRefused`) or can't be read and written."""
    for _ in range(_CREATE_ATTEMPTS):
        if os.path.lexists(path):
            _check_own_file(path)
            if os.access(path, os.R_OK | os.W_OK):
                if not _POSIX:
                    # access() sees only the read-only attribute here, not an ACL
                    # that denies writes; opening costs no other handle its locks.
                    try:
                        os.close(os.open(path, os.O_RDWR))
                    except FileNotFoundError:
                        continue
                return
            if os.path.lexists(path):
                # e.g. a read-only filesystem. SQLite would open it read-only, and
                # every invalidation would then fail while reads kept being served.
                raise PermissionError(errno.EACCES, "not readable and writable", path)
            continue  # deleted since the first check: create it
        try:
            # O_EXCL: only ever a file nobody has open yet, and never through a symlink.
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        except FileExistsError:
            continue  # another process created it first: check that one
        os.close(fd)
        return
    raise OSError(errno.EAGAIN, "kept being created and deleted by another process", path)


def pin_prefixes(db_path: str) -> tuple[str, ...]:
    """What every pin of `db_path`'s sidecars starts with (`_pinned_sidecars`)."""
    return (f"{db_path}-shm.pin-", f"{db_path}-wal.pin-")


def existing_pins(prefixes: tuple[str, ...]) -> list[str]:
    """The pins on disk whose path starts with one of `prefixes` (`pin_prefixes`, so
    all in one directory). Names are compared whatever their case or Unicode form:
    another process may spell the same DB's path differently."""

    def fold(name: str) -> str:
        return unicodedata.normalize("NFC", name).casefold()

    directory = os.path.dirname(prefixes[0])
    starts = tuple(fold(os.path.basename(prefix)) for prefix in prefixes)
    try:
        names = os.listdir(directory or ".")
    except OSError:
        return []
    return [os.path.join(directory, name) for name in names if fold(name).startswith(starts)]


def _remove_stale_pins(db_path: str) -> None:
    """Delete the pins a process killed inside `_pinned_sidecars` left behind. They're
    links to old sidecars, so they hold cached data. Best effort."""
    if not _POSIX:
        return  # none are made there
    for pin in existing_pins(pin_prefixes(db_path)):
        made_at = pin.rpartition(".pin-")[2].partition("-")[0]
        if made_at.isdecimal() and time.time() - int(made_at) > _STALE_PIN_SECONDS:
            with contextlib.suppress(OSError):
                os.remove(pin)


def _chmod_own_file(path: str, mode: int) -> None:
    """chmod `path` if it's a regular file owned by this user and looser than `mode`;
    anything else (absent, a symlink, another user's) is left alone. Checked with
    lstat, then a plain chmod: `chmod(follow_symlinks=False)` raises
    NotImplementedError on glibc < 2.32 (RHEL 8, Ubuntu 20.04, Debian 11)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
        return
    if stat.S_IMODE(st.st_mode) & ~mode:
        os.chmod(path, mode)


def _tighten_files(path: str) -> None:
    """chmod the DB and its WAL sidecars to 0600: a file created before this rule,
    or a sidecar SQLite created under a looser umask."""
    if not _POSIX:
        return
    for suffix in _SIDECARS:
        _chmod_own_file(path + suffix, 0o600)


def _tighten_legacy_db() -> None:
    """Once per process: make the old shared /tmp DB owner-only if it's ours. It
    may still hold cached Google data readable by every local user (decision A on
    GHSA-8jqx-w7j8-6xwm). Never deleted: the release notes tell users to."""
    global _legacy_db_checked
    if _legacy_db_checked or not _POSIX:
        return
    _legacy_db_checked = True
    for suffix in _SIDECARS:
        with contextlib.suppress(OSError):
            _chmod_own_file(_LEGACY_DB_PATH + suffix, 0o600)


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """Recreate the table if the DB is at another schema version. Checked again
    under the write lock, so two processes opening an old DB at once drop it once."""
    if conn.execute("PRAGMA user_version").fetchone()[0] == _SCHEMA_VERSION:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA_VERSION:
            conn.execute("DROP TABLE IF EXISTS cache")
            conn.execute(_DDL)
            conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


_WAL_RETRY_SECONDS = 5.0


# _open's own retry: its failure may belong to another process's live
# connection, so "briefly" is the word — _enable_wal's longer deadline covers
# the lock waits inside the open (#1882).
_OPEN_RETRY_SECONDS = 1.0


def _enable_wal(conn: sqlite3.Connection) -> None:
    """Switch to WAL, retrying while another opener holds the file. Switching a new
    DB's journal mode needs a lock SQLite won't wait for (the busy handler isn't
    called), so two processes opening it at once can get "database is locked",
    which _open would once have answered by deleting the file."""
    deadline = time.monotonic() + _WAL_RETRY_SECONDS
    while True:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        _prepare(path)
    conn = sqlite3.connect(path, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        # Concurrent Claude sessions share this DB file by default; without a busy_timeout
        # a write from another session hits SQLITE_BUSY immediately instead of waiting.
        conn.execute("PRAGMA busy_timeout=5000")
        _enable_wal(conn)
        _ensure_schema(conn)
        if path != ":memory:":
            _tighten_files(path)
    except BaseException:
        conn.close()
        raise
    return conn


def _connect_retrying(db_path: str) -> sqlite3.Connection:
    """_connect, retrying briefly while the failure reads transient — a disk I/O
    error, the signature of another process maintaining the shared DB
    under this open (#1882). A lock isn't retried here: _connect already
    waits locks out (busy_timeout, _enable_wal's own retry), and stacking
    another retry on top could hold the event loop for ~20 s (#1891).
    Raises the last error past the deadline."""
    deadline = time.monotonic() + _OPEN_RETRY_SECONDS
    while True:
        try:
            return _connect(db_path)
        except sqlite3.OperationalError as e:
            if "disk I/O error" not in str(e):
                raise
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _file_identity(path: str) -> tuple[int, int, int, int, int] | None:
    """(st_dev, st_ino, st_ctime_ns, st_mtime_ns, st_size) of `path`, or None
    when it can't be stated. _open rechecks this just before deleting a corrupt
    cache file, so one another process deleted and recreated in between is
    left alone (#1891). The ctime/mtime/size legs matter where Linux reuses
    the inode number of a just-deleted file for its replacement: the numbers
    repeat, the creation time does not (#1895)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)


def _read_only_uri(path: str) -> str:
    """A file: URI that opens `path` read-only (mode=ro), so the corruption
    check can never create the file or write to it (#1891)."""
    return _read_only_uri_for(pathlib.Path(os.path.abspath(path)))


def _read_only_uri_for(path: pathlib.PurePath) -> str:
    """`_read_only_uri` for an absolute path of either flavor (split out so a
    test can pass a Windows UNC path on any OS).

    `as_uri()` puts a UNC path's server in the authority
    (`file://server/share/cache.db`), which SQLite rejects ("invalid uri
    authority"): it takes only an empty authority or `localhost`. With an
    empty authority and the whole UNC path in the path part
    (`file:////server/share/cache.db`), SQLite hands the VFS `//server/share/...`
    (#1919)."""
    uri = path.as_uri()
    if not uri.startswith("file:///"):
        uri = "file://" + uri[len("file:") :]
    return uri + "?mode=ro"


def _file_reads_corrupt(db_path: str) -> bool:
    """Whether a fresh connection opens the file and reads it as corrupt — the
    only condition under which _open deletes the shared file (#1882). A check
    that fails with a lock or an I/O error doesn't count: that failure may
    belong to another process's live connection, not to the file.

    The check opens read-only (mode=ro) and skips the file — or a sidecar —
    that has become a symlink, another user's, or not a regular file, so it
    can never create a file or follow into one _prepare hasn't vetted, and the
    delete gate never unlinks one that isn't this process's own (#1891, #1913)."""
    for suffix in _SIDECARS:
        try:
            _check_own_file(db_path + suffix)
        except OSError:
            # _CacheFileRefused, and a path that can't even be lstat'd now —
            # a parent turned into a regular file, a permission change: either
            # way it isn't this process's to delete (#1933).
            return False
    try:
        conn = sqlite3.connect(_read_only_uri(db_path), uri=True)
    except sqlite3.OperationalError:
        return False
    except sqlite3.Error:
        return True
    try:
        try:
            (verdict,) = conn.execute("PRAGMA quick_check").fetchone()
        except sqlite3.OperationalError:
            return False
        except sqlite3.Error:
            return True
    finally:
        conn.close()
    return verdict != "ok"


@contextlib.contextmanager
def _pinned_sidecars(db_path: str) -> Iterator[dict[str, tuple[int, int] | None]]:
    """The (st_dev, st_ino) of each of `db_path`'s sidecars, None for an absent one,
    with each inode kept allocated until the block ends.

    Linux reuses a just-deleted file's inode number, so without this another
    process's replacement sidecar can carry the number of the one it replaced. A
    temporary hard link keeps the number taken; a held descriptor would too, but
    closing it drops this process's locks on the file (#1942, see "Invariants").
    Where a link can't be made, the numbers are still compared, unpinned. Windows
    needs no pin (NTFS file IDs carry a reuse counter), and couldn't delete the link
    while another process has the sidecar open."""
    seen: dict[str, tuple[int, int] | None] = {}
    pins: list[str] = []
    try:
        for suffix, prefix in zip(("-shm", "-wal"), pin_prefixes(db_path), strict=True):
            path = db_path + suffix
            source = path
            if _POSIX:
                # The time lets a later open tell one a killed process left behind.
                pin = f"{prefix}{int(time.time())}-{uuid.uuid4().hex}"
                # NotImplementedError: no linkat() to refuse following a symlink with.
                with contextlib.suppress(OSError, NotImplementedError):
                    os.link(path, pin, follow_symlinks=False)
                    pins.append(pin)
                    source = pin
            identity = _file_identity(source)
            seen[suffix] = None if identity is None else identity[:2]
        yield seen
    finally:
        for pin in pins:
            with contextlib.suppress(OSError):
                os.remove(pin)


def _delete_corrupt_file(db_path: str, exc: BaseException) -> bool:
    """Delete the DB file and its sidecars if the file reads as corrupt, sparing
    anything another process has put there since. True when `_open` should
    reconnect to the path, False when it should fall back to :memory:. `exc` is
    the failed open's error, for the log."""
    was = _file_identity(db_path)
    with _pinned_sidecars(db_path) as was_sidecars:
        if not _file_reads_corrupt(db_path):
            logger.warning(
                "Cache open failed (%s), the corruption check doesn't read the file "
                "as corrupt, not deleting it, falling back to :memory:",
                exc,
            )
            return False
        if _file_identity(db_path) != was:
            # Another process deleted the corrupt file and recreated it while this
            # process read it — the new file isn't corrupt and must survive (#1891).
            logger.warning(
                "Cache file was replaced by another process while it read "
                "as corrupt, not deleting the new file, falling back to :memory: %s",
                db_path,
            )
            return False
        try:
            os.remove(db_path)
        except FileNotFoundError:
            # Another process deleted the corrupt file first; carry on as if the
            # remove had succeeded.
            pass
        except OSError as remove_exc:
            # e.g. Windows, where a file another process holds open can't be deleted.
            now = _file_identity(db_path)
            if now == was:
                # Still the corrupt file, and its sidecars belong with it (#1933).
                logger.warning(
                    "Cache file corrupt (%s) but could not be deleted "
                    "(%s), leaving it and its sidecars alone: %s",
                    exc,
                    remove_exc,
                    db_path,
                )
                return False
            if now is not None:
                # Another process replaced the corrupt file and holds the new one
                # open: that's the healthy shared DB, so use it (#1942).
                logger.warning(
                    "Cache file could not be deleted (%s), but another process has "
                    "replaced the corrupt one, reconnecting to the new file: %s",
                    remove_exc,
                    db_path,
                )
                return True
        if _file_identity(db_path) is not None:
            # Another process already put a fresh DB where the corrupt one was; its
            # sidecars belong to that file, not to the corrupt one (#1913).
            logger.warning(
                "Cache file was recreated while the corrupt one was "
                "deleted, leaving the new file's sidecars alone: %s",
                db_path,
            )
        else:
            for suffix, was_side in was_sidecars.items():
                if was_side is None:
                    # Absent when the file read corrupt, there since: another
                    # process's open, not a sidecar of the corrupt file (#1913).
                    continue
                path = db_path + suffix
                current = _file_identity(path)
                # The ctime/mtime/size legs are no help for a sidecar — this
                # process's own corruption read can extend the -shm — so only the
                # inode has to still be the pinned one (#1913, #1942).
                if current is not None and current[:2] == was_side:
                    with contextlib.suppress(OSError):
                        os.remove(path)
    logger.warning("Cache file corrupt (%s), deleted and retrying: %s", exc, db_path)
    return True


def _open(db_path: str) -> sqlite3.Connection:
    # Each cache class holds its own connection to the same DB file. WAL mode lets
    # them read concurrently without blocking each other. All cache I/O is synchronous
    # on the asyncio event loop — deliberately NOT wrapped in asyncio.to_thread(), even
    # though tool code now runs concurrent .execute() calls via asyncio.gather() (#183).
    # A sync call here only ever runs on the single event-loop thread, interleaved
    # between awaits, so it can never race with another coroutine's cache access —
    # wrapping it in to_thread() would introduce real OS-thread concurrency against
    # this connection with no lock protecting it. Leave this synchronous.
    try:
        return _connect(db_path)
    except OSError as exc:
        # Another user's file or directory, a symlink, or a directory that can't be
        # created (e.g. a container user with no home). Never deleted.
        logger.warning("Cache file not usable (%s), falling back to :memory:", exc)
    except sqlite3.Error as exc:
        # Any sqlite failure from the open itself: a corrupt file ("file is not a
        # database", a failed quick_check) or an operational one. The default DB
        # is shared by every server process of the same user, so deleting it
        # happens under other live connections and needs the file to be unusable,
        # not the open (#1882): a lock falls back to :memory: at once, a disk I/O
        # error is retried briefly, the file is deleted only when a fresh
        # connection reads it as corrupt, and anything else falls back to
        # :memory: with the shared file left alone.
        if db_path == ":memory:":
            logger.warning("In-memory cache failed to initialise (%s)", exc)
        elif "database is locked" in str(exc):
            # The first _connect already waited out the busy timeout once, and
            # _connect_retrying would pay it again only to land back here (#1895).
            # The corruption check is skipped too: a lock is another process's
            # live connection, not a corrupt file, and the check answers a lock
            # with "not corrupt" anyway. Straight to :memory:, with the
            # shared file left alone (#1919).
            logger.warning(
                "Cache open failed (%s), another connection holds the file, not "
                "retrying or deleting it, falling back to :memory:",
                exc,
            )
        else:
            try:
                return _connect_retrying(db_path)
            except OSError as retry_exc:
                # The file became one _prepare refuses (another user's, a
                # symlink) between the failed open and the retry. It isn't
                # ours to check or delete — never reach the corruption gate
                # with it (#1891).
                logger.warning(
                    "Cache file not usable on retry (%s), falling back to :memory:",
                    retry_exc,
                )
                return _connect(":memory:")
            except sqlite3.Error as retry_exc:
                exc = retry_exc
            if _delete_corrupt_file(db_path, exc):
                try:
                    return _connect(db_path)
                except (OSError, sqlite3.Error) as exc2:
                    logger.warning("Cache file still unusable (%s), falling back to :memory:", exc2)
    return _connect(":memory:")


def _safe_fetchone(conn: sqlite3.Connection, sql: str, params: tuple) -> sqlite3.Row | None:
    """Run a SELECT and fetchone(), treating any sqlite error as a cache miss.

    Another session's crash can leave a locked/corrupted WAL behind; a cache read
    should never take down a tool call over it (fail open, same as the API-fetch
    fallback in fetch_sheets()).
    """
    try:
        return conn.execute(sql, params).fetchone()
    except sqlite3.Error as exc:
        logger.warning("Cache read failed (%s), treating as cache miss", exc)
        return None


def _safe_write(conn: sqlite3.Connection, sql: str, params: tuple) -> int:
    """Run a write statement + commit, swallowing sqlite errors (fail-open cache write).

    A failed cache write must not fail the tool call that already succeeded against
    the underlying Google API — it just means that result won't be cached this time.
    Returns the affected row count (0 on error, or when a conditional upsert declined).
    """
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.rowcount
    except sqlite3.Error as exc:
        logger.warning("Cache write failed (%s), continuing without caching", exc)
        return 0


# Stored as `rows_fetched` when a fetch is known to have returned *everything* there
# was (a Drive listing with no nextPageToken and no incompleteSearch flag),
# so any later request size — however large — is satisfied by it. SQLite's INTEGER
# max, so the ordinary `rows_fetched >= requested` comparison needs no special case.
ROWS_EXHAUSTIVE = 2**63 - 1

_REPLACE_SQL = (
    "INSERT OR REPLACE INTO cache (principal, namespace, key, value, fetched_at, dirty)"
    " VALUES (?,?,?,?,?,0)"
)

_SIZED_UPSERT_SQL = (
    "INSERT INTO cache (principal, namespace, key, value, fetched_at, dirty, rows_fetched)"
    " VALUES (?,?,?,?,?,0,?)"
    " ON CONFLICT(principal, namespace, key) DO UPDATE SET"
    " value=excluded.value, fetched_at=excluded.fetched_at, dirty=0,"
    " rows_fetched=excluded.rows_fetched"
    # Compare-and-set: never let a smaller fetch clobber a larger, still-valid one
    # just because it finished later (#698) — only replace a row that's already
    # invalid (dirty or TTL-expired) or no larger than what's being written.
    " WHERE cache.dirty=1 OR cache.fetched_at < ?"
    " OR COALESCE(cache.rows_fetched, 0) <= excluded.rows_fetched"
)


async def _head_revision_version(drive_service: Any, file_id: str) -> str | None:
    """The file's head Drive revision as `rev:<id>@<modifiedTime>`, or None if
    Drive returns one with no ID. Raises what the read raises.

    Drive moves the head revision as soon as a Sheets edit lands, where its
    `modifiedTime` and `version` file fields lag the edit by one to three
    minutes (#1790, checked live for both on an OAuth user and a service
    account). Both parts are kept, so a revision Drive later merges into
    another still reads as a change. Only an editor can read it: Drive answers
    a viewer or commenter 404.
    """
    revision = await execute_in_thread(
        drive_service.revisions()
        .get(fileId=file_id, revisionId="head", fields="id,modifiedTime")
        .execute,
        drive_service,
    )
    revision_id = revision.get("id")
    if not revision_id:
        return None
    return f"rev:{revision_id}@{revision.get('modifiedTime')}"


async def _modified_time_version(drive_service: Any, file_id: str) -> str | None:
    """The file's Drive modifiedTime as `mtime:<modifiedTime>`, or None if Drive
    returns none. Raises what the read raises. Lags a Sheets edit by minutes:
    the fallback for an identity that can't read the head revision."""
    meta = await execute_in_thread(
        drive_service.files()
        .get(fileId=file_id, fields="modifiedTime", supportsAllDrives=True)
        .execute,
        drive_service,
    )
    modified_time = meta.get("modifiedTime")
    return f"mtime:{modified_time}" if modified_time else None


@dataclass(frozen=True)
class SourceCheck:
    """What a sheet-cache lookup may serve and store, from `check_source`.

    `version` is what a cached entry is compared against and a fetch is stored
    under. None means no version was read: validation is off (or there's no
    Drive client), or Google didn't answer. Then an entry is served by TTL
    alone. `servable` False means Google refused both reads (no access, or the
    file is gone): nothing cached is served, and the live read reports why.
    `storable` False means a fetch isn't stored, since an entry stored with no
    version could never be served under validation (PR #1820 QA round 1).
    """

    version: str | None
    servable: bool
    storable: bool


_UNVALIDATED = SourceCheck(version=None, servable=True, storable=True)
# Google didn't answer (a 5xx, 429, rate-limit 403 or transport failure): serve
# what's cached by TTL, as fetch_sheets' stale fallback does, and store nothing.
_UNANSWERED = SourceCheck(version=None, servable=True, storable=False)
_REFUSED = SourceCheck(version=None, servable=False, storable=False)


def _unanswered(error: Exception) -> bool:
    # Imported here: tools/__init__ imports the tool modules, which import this one.
    from .tools.http_errors import is_rate_limit_403

    return _is_transient(error) or is_rate_limit_403(error)


async def check_source(drive_service: Any, file_id: str) -> SourceCheck:
    """The check a sheet-structure or sheet-data cache lookup for `file_id` goes
    through before serving or storing anything (see `SourceCheck`).

    It reads the head revision, which moves with the edit. When Drive refuses
    that (a viewer or commenter gets 404), it falls back to modifiedTime, which
    lags, as every lookup did before #1790. One read per lookup for an editor,
    two for a viewer.
    """
    if not CACHE_VALIDATE_MODIFIED_TIME or drive_service is None:
        return _UNVALIDATED
    try:
        version = await _head_revision_version(drive_service, file_id)
    except Exception as e:
        if _unanswered(e):
            logger.warning("Could not read the head revision of %s, serving by TTL: %s", file_id, e)
            return _UNANSWERED
        if not isinstance(e, HttpError):
            logger.warning("Could not read the head revision of %s, reading live: %s", file_id, e)
            return _REFUSED
        logger.debug("No head revision readable for %s, checking modifiedTime", file_id)
        version = None
    if version is not None:
        return SourceCheck(version=version, servable=True, storable=True)
    try:
        version = await _modified_time_version(drive_service, file_id)
    except Exception as e:
        if _unanswered(e):
            logger.warning("Could not read modifiedTime of %s, serving by TTL: %s", file_id, e)
            return _UNANSWERED
        logger.debug("Could not read modifiedTime of %s, reading live: %s", file_id, e)
        return _REFUSED
    if version is None:
        return _REFUSED
    return SourceCheck(version=version, servable=True, storable=True)


class _Invalidations:
    """In-memory only (not persisted): when each exact key, key prefix, or the whole
    namespace was last invalidated, as values of a monotonic counter bumped on every
    invalidation. A read that snapshots the counter before an async fetch and passes
    it to store() afterward lets store() detect whether a refresh_cache() (or any
    other invalidation) landed *during* that fetch's await, and skip overwriting
    dirty=1 with stale-relative-to-the-invalidation data. Per key, so a store is only
    rejected by an invalidation that covers its own key, not one for an unrelated
    folder or spreadsheet in the same namespace (#698). Grows with the number of
    distinct keys ever invalidated in this process: one int per key, negligible.

    Its own object, not fields of a cache instance, so a rebound replacement shares
    it with the instance it replaces (`auth._bind_caches`)."""

    def __init__(self):
        self.epoch = 0
        self._keys: dict[str, int] = {}
        self._prefixes: dict[str, int] = {}
        self._all = 0

    def key(self, key: str) -> None:
        self.epoch += 1
        self._keys[key] = self.epoch

    def prefix(self, prefix: str) -> None:
        self.epoch += 1
        self._prefixes[prefix] = self.epoch

    def all(self) -> None:
        self.epoch += 1
        self._all = self.epoch

    def covers(self, key: str, epoch: int) -> bool:
        """True if an invalidation covering `key` happened after `epoch` was snapshot.
        Prefixes are `<id>:`, so only the key's own `:`-delimited leading segments
        can match — checked directly rather than scanning every recorded prefix."""
        if self._all > epoch or self._keys.get(key, 0) > epoch:
            return True
        start = 0
        while (i := key.find(":", start)) != -1:
            if self._prefixes.get(key[: i + 1], 0) > epoch:
                return True
            start = i + 1
        return False


class _BaseCache:
    """Shared connection/TTL/dirty-marking plumbing for the five cache namespaces.

    Subclasses set `_NS` and provide their own `get`/`store` methods (key shape and
    cached payload shape differ per namespace), built on the shared pieces here:
    the source-version and modifiedTime comparisons, the TTL-expiry check, the
    epoch-guarded write
    (`_store_if_fresh`), and — for caches bounded by a row/result count — the
    `_get_sized`/`_store_sized` pair, so that fixing one (e.g. a staleness bug)
    doesn't require hunting down near-identical copies.

    Each instance is bound to one fixed `principal`, the Google identity its
    entries were fetched as (GHSA-8jqx-w7j8-6xwm): reads and writes see only that
    principal's rows. Unbound (`None`), a read always misses and a write does
    nothing. Invalidation (`mark_dirty`, `mark_all_dirty`) is deliberately not
    scoped to the principal: a change one identity made is stale for every other.
    Rebinding means replacing the instance, never mutating it, so a fetch already
    in flight stores under the principal it was fetched as. The replacement shares
    the old instance's `invalidations`, so an invalidation on either one still
    stops that in-flight store (#698's guard spans the rebind).

    The DB connection opens at first use, not at construction: a context's
    default (unbound) instances are replaced by bound ones once its identity
    resolves, so they open the DB only if it never does.
    """

    _NS: str

    def __init__(
        self,
        db_path: str | None = None,
        ttl: int = CACHE_TTL,
        principal: str | None = None,
        invalidations: _Invalidations | None = None,
    ):
        self._db_path = CACHE_DB_PATH if db_path is None else db_path
        self._ttl = ttl
        self._principal = principal
        self._connection: sqlite3.Connection | None = None
        self.invalidations = invalidations if invalidations is not None else _Invalidations()

    @property
    def _conn(self) -> sqlite3.Connection:
        if self._connection is None:
            self._connection = _open(self._db_path)
            opened = self._connection.execute("PRAGMA database_list").fetchone()[2]
            # The path actually in use: after a refusal it's in-memory, not db_path.
            logger.debug("%s cache opened: %s", self._NS, opened or ":memory:")
        return self._connection

    def set_ttl(self, ttl: int) -> None:
        self._ttl = ttl

    def get_ttl(self) -> int:
        return self._ttl

    @property
    def principal(self) -> str | None:
        return self._principal

    def _fetch_row(self, columns: str, key: str) -> sqlite3.Row | None:
        """This principal's row for `key`, or None (always None when unbound)."""
        if self._principal is None:
            return None
        return _safe_fetchone(
            self._conn,
            f"SELECT {columns} FROM cache WHERE principal=? AND namespace=? AND key=?",
            (self._principal, self._NS, key),
        )

    def _replace(self, key: str, value: Any, epoch: int | None = None) -> bool:
        """Write `value` as this principal's entry for `key`, unconditionally apart
        from the epoch guard. Does nothing when unbound. Returns whether it wrote."""
        return self._store_if_fresh(
            key,
            _REPLACE_SQL,
            (self._principal, self._NS, key, json.dumps(value), time.time()),
            epoch,
        )

    def close(self):
        """Close the connection. Safe on a never-used instance, and a later read or
        write on a closed one is a miss or a dropped write (`_safe_*`), not a crash:
        a fetch still in flight may hold a replaced instance."""
        if self._connection is None:
            self._connection = sqlite3.connect(":memory:", check_same_thread=False)
        self._connection.close()

    def __del__(self):
        # A rebound instance is dropped, not closed (auth._bind_caches): close its
        # connection once nothing holds it, rather than leaving it to sqlite3's
        # finalizer (a ResourceWarning on 3.13+).
        if (connection := getattr(self, "_connection", None)) is not None:
            with contextlib.suppress(Exception):
                connection.close()

    def snapshot_epoch(self) -> int:
        """Call before starting a fetch that will later call store(); pass the result
        as store()'s `epoch` kwarg so it can detect a concurrent invalidation."""
        return self.invalidations.epoch

    def _invalidated_since(self, key: str, epoch: int) -> bool:
        return self.invalidations.covers(key, epoch)

    def _store_if_fresh(self, key: str, sql: str, params: tuple, epoch: int | None) -> bool:
        """Run a cache write for `key` unless an invalidation covering it happened after
        the caller's snapshot_epoch() call. Returns whether it wrote (a conditional
        upsert that declined also counts as not written). Never writes when unbound.
        """
        if self._principal is None:
            return False
        if epoch is not None and self._invalidated_since(key, epoch):
            logger.debug("%s cache store skipped for %s — invalidated during fetch", self._NS, key)
            return False
        return _safe_write(self._conn, sql, params) > 0

    def _get_sized(
        self, key: str, requested: int, current_version: str | None = None
    ) -> Any | None:
        """Shared read for size-bounded caches (a fetch limited by a row/result count).

        Returns the decoded cached value, or None on miss/dirty/stale-vs-source/
        expired/insufficient prior fetch size. `current_version` is
        `_check_source_version`'s. The size parameter
        (`max_results`/`rows_to_fetch`) is deliberately not part of the key: an entry
        records how many results the fetch that produced it asked for (or
        ROWS_EXHAUSTIVE if it got everything), and a request is a hit only if that
        covers what it's asking for now — the caller slices the value down to size.
        Keying on the count instead would either serve a larger cached result
        unsliced or let a small fetch poison the entry for a later larger one (#688).
        """
        row = self._fetch_row("value, fetched_at, dirty, rows_fetched", key)
        if row is None or row["dirty"]:
            return None
        if not self._check_ttl(row["fetched_at"], key):
            return None
        value = None
        if current_version is not None:
            # Checked before the size test (not after) so a stale-vs-source entry
            # gets marked dirty even when this request is too large for it — else
            # the refetch's compare-and-set store would decline to replace it.
            value = json.loads(row["value"])
            if not self._check_source_version(value, current_version, key):
                return None
        if (row["rows_fetched"] or 0) < requested:
            return None
        return value if value is not None else json.loads(row["value"])

    def _store_sized(
        self, key: str, value: Any, requested: int, exhaustive: bool, epoch: int | None
    ) -> bool:
        """Shared write for size-bounded caches — see `_get_sized`. Epoch-guarded like
        `_store_if_fresh`, plus a compare-and-set that keeps a larger still-valid
        entry over a smaller one. Returns whether it wrote."""
        now = time.time()
        return self._store_if_fresh(
            key,
            _SIZED_UPSERT_SQL,
            (
                self._principal,
                self._NS,
                key,
                json.dumps(value),
                now,
                ROWS_EXHAUSTIVE if exhaustive else requested,
                now - self._ttl,
            ),
            epoch,
        )

    def _mark_dirty_key(self, key: str, invalidate_in_flight: bool = True) -> None:
        """`invalidate_in_flight=False` is for TTL expiry: an entry aging out isn't a
        change a concurrent fetch's result predates, so it mustn't block that store.
        Expiry is this principal's own row aging out, so it marks only that row; any
        other invalidation marks every principal's row for `key`."""
        if invalidate_in_flight:
            _safe_write(
                self._conn,
                "UPDATE cache SET dirty=1 WHERE namespace=? AND key=?",
                (self._NS, key),
            )
            self.invalidations.key(key)
        else:
            _safe_write(
                self._conn,
                "UPDATE cache SET dirty=1 WHERE principal=? AND namespace=? AND key=?",
                (self._principal, self._NS, key),
            )

    def _mark_dirty_prefix(self, prefix: str) -> None:
        """Mark every key starting with `prefix` (an `<id>:`) dirty, and record the
        invalidation so an in-flight fetch for a covered key can't overwrite it (#698).
        Uses substr rather than LIKE so a `_`/`%` in a Drive/Sheets ID isn't read as a
        wildcard."""
        _safe_write(
            self._conn,
            "UPDATE cache SET dirty=1 WHERE namespace=? AND substr(key, 1, ?)=?",
            (self._NS, len(prefix), prefix),
        )
        self.invalidations.prefix(prefix)

    def mark_all_dirty(self):
        _safe_write(self._conn, "UPDATE cache SET dirty=1 WHERE namespace=?", (self._NS,))
        self.invalidations.all()
        logger.debug("Invalidated all %s cache entries", self._NS)

    def _check_source_version(self, value: dict, current_version: str | None, key: str) -> bool:
        """True if the cached value was stored at `current_version` (or no version
        was given: validation is off, or Google didn't answer). False means it
        wasn't, and the entry has been marked dirty.

        An entry stored with no version (while validation was off, or before
        #1790 under `modified_time`) never matches one: nothing shows it's
        current. Its miss logs its own line, not `Source modified since cache`,
        which QA reads as an edit detected (PR #1820 QA round 1).
        """
        if current_version is None:
            return True
        stored = value.get("source_version")
        if stored == current_version:
            return True
        if stored is None:
            logger.debug("Cached entry for %s has no source version, marking dirty", key)
        else:
            logger.debug("Source modified since cache for %s, marking dirty", key)
        self._mark_dirty_key(key)
        return False

    def _check_ttl(self, fetched_at: float, key: str) -> bool:
        """True if fetched_at is still within TTL; False means expired+marked dirty."""
        if time.time() - fetched_at > self._ttl:
            logger.debug("Cache TTL expired for %s, marking dirty", key)
            self._mark_dirty_key(key, invalidate_in_flight=False)
            return False
        return True


@dataclass
class SheetInfo:
    title: str
    sheet_id: int


class SheetStructureCache(_BaseCache):
    """Caches a spreadsheet's title and sheet list, keyed by spreadsheet_id.

    Every `current_version` here is `check_source`'s: the spreadsheet's head
    Drive revision, which an entry must have been stored at to be served, or
    None when validation is off."""

    _NS = "sheet_structure"

    def _get_valid(self, spreadsheet_id: str, current_version: str | None = None) -> dict | None:
        row = self._fetch_row("value, fetched_at, dirty", spreadsheet_id)
        if row is None or row["dirty"]:
            return None
        value = json.loads(row["value"])
        if not self._check_source_version(value, current_version, spreadsheet_id):
            return None
        if not self._check_ttl(row["fetched_at"], spreadsheet_id):
            return None
        return value

    def get_sheets(
        self, spreadsheet_id: str, current_version: str | None = None
    ) -> list[SheetInfo] | None:
        """Returns cached sheet list, or None on cache miss/dirty/expired/stale-vs-source."""
        value = self._get_valid(spreadsheet_id, current_version)
        if value is None:
            return None
        return [SheetInfo(**s) for s in value["sheets"]]

    def get_title(self, spreadsheet_id: str, current_version: str | None = None) -> str | None:
        """Returns cached spreadsheet title, or None on cache miss/dirty/expired/stale-vs-source."""
        value = self._get_valid(spreadsheet_id, current_version)
        if value is None:
            return None
        return value.get("title")

    def store(
        self,
        spreadsheet_id: str,
        sheets: list[SheetInfo],
        title: str | None = None,
        source_version: str | None = None,
        epoch: int | None = None,
    ):
        """`source_version` is the `check_source` version read before the fetch."""
        value: dict = {"sheets": [{"title": s.title, "sheet_id": s.sheet_id} for s in sheets]}
        if title is not None:
            value["title"] = title
        if source_version is not None:
            value["source_version"] = source_version
        if self._replace(spreadsheet_id, value, epoch):
            logger.debug("Cached %d sheets for %s", len(sheets), spreadsheet_id)

    def mark_dirty(self, spreadsheet_id: str):
        self._mark_dirty_key(spreadsheet_id)
        logger.debug("Marked cache dirty for %s", spreadsheet_id)

    def get_stale_sheets(self, spreadsheet_id: str) -> list[SheetInfo] | None:
        """Returns this principal's cached sheet list regardless of dirty/TTL state;
        None on a complete miss or when unbound."""
        row = self._fetch_row("value", spreadsheet_id)
        if row is None:
            return None
        return [SheetInfo(**s) for s in json.loads(row["value"])["sheets"]]


class SheetDataCache(_BaseCache):
    """Caches per-sheet summary data (headers + first N rows) keyed by (spreadsheet_id, sheet_id)."""

    _NS = "sheet_data"

    def _key(self, spreadsheet_id: str, sheet_id: int) -> str:
        return f"{spreadsheet_id}:{sheet_id}"

    def get(
        self,
        spreadsheet_id: str,
        sheet_id: int,
        rows_to_fetch: int,
        current_version: str | None = None,
    ) -> dict | None:
        """Returns cached {headers, first_rows}, or None on miss/dirty/expired/insufficient rows/stale-vs-source.
        `current_version` is `check_source`'s, as for SheetStructureCache."""
        value = self._get_sized(self._key(spreadsheet_id, sheet_id), rows_to_fetch, current_version)
        if value is None:
            return None
        logger.debug("Sheet data cache hit: %s/%s", spreadsheet_id, sheet_id)
        return {
            "headers": value["headers"],
            "first_rows": value["first_rows"][: max(1, rows_to_fetch) - 1],
        }

    def store(
        self,
        spreadsheet_id: str,
        sheet_id: int,
        headers: list,
        first_rows: list,
        rows_to_fetch: int,
        source_version: str | None = None,
        epoch: int | None = None,
    ):
        # Never exhaustive: a values().get on A1:N shorter than N rows only means rows
        # up to N are trailing-empty, not that the sheet has no data further down
        # (a gap of empty rows followed by more data) — PR #788 QA round 1.
        value: dict = {"headers": headers, "first_rows": first_rows}
        if source_version is not None:
            value["source_version"] = source_version
        wrote = self._store_sized(
            self._key(spreadsheet_id, sheet_id), value, rows_to_fetch, False, epoch
        )
        if wrote:
            logger.debug("Cached sheet data for %s/%s", spreadsheet_id, sheet_id)

    def mark_dirty(self, spreadsheet_id: str, sheet_id: int | None = None):
        if sheet_id is not None:
            self._mark_dirty_key(self._key(spreadsheet_id, sheet_id))
            logger.debug("Marked sheet data dirty for %s/%s", spreadsheet_id, sheet_id)
        else:
            self._mark_dirty_prefix(f"{spreadsheet_id}:")
            logger.debug("Marked all sheet data dirty for %s", spreadsheet_id)


class DriveFolderCache(_BaseCache):
    """Caches Drive folder listings keyed by (folder_id, mime_type).

    No modifiedTime-based validation: a folder's own modifiedTime does not
    change when children are added/removed, so it can't detect staleness here.

    Size-bounded by `max_results` via `_BaseCache._get_sized`/`_store_sized` — the
    same sufficiency/epoch/compare-and-set mechanism SheetDataCache uses (#688, #698).
    """

    _NS = "drive_folder"

    def _key(self, folder_id: str, mime_type: str | None) -> str:
        return f"{folder_id}:{mime_type or ''}"

    def get(self, folder_id: str, mime_type: str | None, max_results: int) -> list | None:
        """Returns cached file list (sliced to max_results), or None on miss/dirty/
        expired/insufficient prior fetch size."""
        files = self._get_sized(self._key(folder_id, mime_type), max_results)
        if files is None:
            return None
        logger.debug("Drive folder cache hit: %s (mime=%s)", folder_id, mime_type)
        return files[:max_results]

    def store(
        self,
        folder_id: str,
        mime_type: str | None,
        files: list,
        max_results: int,
        epoch: int | None = None,
        exhaustive: bool = False,
    ):
        """`exhaustive=True` means Drive returned no nextPageToken — the listing is
        complete — so any later, larger `max_results` is a hit."""
        wrote = self._store_sized(
            self._key(folder_id, mime_type), files, max_results, exhaustive, epoch
        )
        if wrote:
            logger.debug(
                "Cached %d files for folder %s (mime=%s)", len(files), folder_id, mime_type
            )

    def mark_dirty(self, folder_id: str):
        self._mark_dirty_prefix(f"{folder_id}:")
        logger.debug("Marked drive folder cache dirty for %s", folder_id)


# The largest serialized document get_doc_as_markdown's cache entry holds (#1527).
MAX_DOCUMENT_BYTES = 1_000_000


class DocContentCache(_BaseCache):
    """Caches get_doc_as_markdown's Docs API document resource, every tab's content
    included, under `<file_id>:document-checkboxes` (`get_document`/`store_document`,
    #1527, #1203).
    `mark_dirty(file_id)` marks every entry under `<file_id>:`, and the bare
    `<file_id>` key too (below)."""

    _NS = "doc_content"

    def get_document(self, file_id: str, current_revision_id: str | None = None) -> dict | None:
        """The cached Docs API document resource for `file_id`, or None on
        miss/dirty/expired/stale-vs-source.

        `current_revision_id` is the doc's revisionId as the Docs API reports it
        now: an entry stored at another revision, or with none, is a miss. The
        Docs API changes it as soon as a doc is edited, where Drive's
        modifiedTime lags by minutes (PR #1548 QA round 1). An entry stored with
        a `max_age` is a miss once older than that, whatever the TTL."""
        key = _document_key(file_id)
        row = self._fetch_row("value, fetched_at, dirty", key)
        if row is None or row["dirty"]:
            return None
        value = json.loads(row["value"])
        if current_revision_id is not None and value.get("revision_id") != current_revision_id:
            return None
        if not self._check_ttl(row["fetched_at"], key):
            return None
        max_age = value.get("max_age")
        if max_age is not None and time.time() - row["fetched_at"] > max_age:
            return None
        logger.debug("Doc document cache hit: %s", file_id)
        return value["document"]

    def store_document(
        self,
        file_id: str,
        document: dict,
        max_age: float | None = None,
        epoch: int | None = None,
    ):
        """Cache `document` for `file_id`, under the revisionId it carries.
        `max_age` caps the entry's lifetime below the TTL (see `get_document`).

        A document over `MAX_DOCUMENT_BYTES` serialized isn't cached, and any
        older entry for it is dropped: cache I/O runs on the event loop, so a
        multi-megabyte entry would stall every call that reads it."""
        key = _document_key(file_id)
        value = {
            "revision_id": document.get("revisionId"),
            "max_age": max_age,
            "document": document,
        }
        encoded = json.dumps(value)
        if len(encoded) > MAX_DOCUMENT_BYTES:
            logger.debug("Doc document %s too large to cache (%d bytes)", file_id, len(encoded))
            self._mark_dirty_key(key, invalidate_in_flight=False)
            return
        if self._store_if_fresh(
            key, _REPLACE_SQL, (self._principal, self._NS, key, encoded, time.time()), epoch
        ):
            logger.debug("Cached doc document %s", file_id)

    def mark_dirty(self, file_id: str):
        # The bare key is where get_doc_content (removed in #1621) cached the doc.
        # An older server sharing this DB still reads it, so an edit made here must
        # reach it too. Drop this one feature release after #1621.
        self._mark_dirty_key(file_id)
        # Every entry for the doc (`<file_id>:document`), and any in-flight store of one.
        self._mark_dirty_prefix(f"{file_id}:")
        logger.debug("Marked doc cache dirty for %s", file_id)


def _document_key(file_id: str) -> str:
    """DocContentCache's key for get_doc_as_markdown's document resource, read with
    every tab's content (#1203). Not `<file_id>:document`, where a server from before
    tabs stored a resource holding only the first tab, which a read must never serve
    as the whole document. Nor `<file_id>:document-tabs`, where a server from before
    #1280 stores one without its checkboxes' states, which would read as open."""
    return f"{file_id}:document-checkboxes"


class CalendarCache(_BaseCache):
    """Caches calendar list and per-calendar metadata keyed by calendar_id.

    No modifiedTime-based validation: calendars aren't Drive files and don't
    expose a comparable field via the Calendar API; TTL/dirty invalidation only.
    """

    _NS = "calendar"
    _LIST_KEY = "__list__"

    def _get_valid(self, key: str) -> sqlite3.Row | None:
        row = self._fetch_row("value, fetched_at, dirty", key)
        if row is None or row["dirty"]:
            return None
        if not self._check_ttl(row["fetched_at"], key):
            return None
        return row

    def get_list(self) -> list | None:
        """Returns cached calendar list, or None on miss/dirty/expired."""
        row = self._get_valid(self._LIST_KEY)
        if row is None:
            return None
        logger.debug("Calendar list cache hit")
        return json.loads(row["value"])

    def store_list(self, calendars: list, epoch: int | None = None):
        if self._replace(self._LIST_KEY, calendars, epoch):
            logger.debug("Cached calendar list (%d entries)", len(calendars))

    def get(self, calendar_id: str) -> dict | None:
        """Returns cached calendar metadata, or None on miss/dirty/expired."""
        row = self._get_valid(calendar_id)
        if row is None:
            return None
        logger.debug("Calendar cache hit: %s", calendar_id)
        return json.loads(row["value"])

    def store(self, calendar_id: str, calendar: dict, epoch: int | None = None):
        if self._replace(calendar_id, calendar, epoch):
            logger.debug("Cached calendar %s", calendar_id)

    def mark_dirty(self, calendar_id: str):
        for key in (calendar_id, self._LIST_KEY):
            self._mark_dirty_key(key)
        logger.debug("Marked calendar cache dirty for %s", calendar_id)


async def fetch_sheets(
    sheets_service: Any,
    spreadsheet_id: str,
    cache: SheetStructureCache,
    drive_service: Any = None,
) -> list[SheetInfo]:
    """Fetch sheet list with caching. Falls back to stale cache if API call fails.

    If drive_service is given and CACHE_VALIDATE_MODIFIED_TIME is enabled, a
    cache hit is validated against the spreadsheet's head Drive revision first
    (`check_source`) — an edit from another session invalidates the cache
    immediately instead of waiting out the TTL. A viewer or commenter, who
    can't read revisions, is checked against modifiedTime instead, which lags.
    A fetch is stored only under a version `check_source` read.
    """
    source = await check_source(drive_service, spreadsheet_id)
    cached = (
        cache.get_sheets(spreadsheet_id, current_version=source.version)
        if source.servable
        else None
    )
    if cached is not None:
        logger.debug("Cache hit: %d sheets for %s", len(cached), spreadsheet_id)
        return cached

    # Snapshot before the API await so store() can tell whether a concurrent
    # mark_dirty() (e.g. refresh_cache()) landed while this fetch was in flight —
    # if so, store() skips writing rather than silently clearing that invalidation.
    epoch = cache.snapshot_epoch()
    try:
        spreadsheet = await execute_in_thread(
            sheets_service.spreadsheets()
            .get(
                spreadsheetId=spreadsheet_id,
                fields="properties.title,sheets(properties(title,sheetId))",
            )
            .execute,
            sheets_service,
        )
        sheets = [
            SheetInfo(title=s["properties"]["title"], sheet_id=s["properties"]["sheetId"])
            for s in spreadsheet.get("sheets", [])
        ]
        title = spreadsheet.get("properties", {}).get("title")
        if source.storable:
            cache.store(
                spreadsheet_id, sheets, title=title, source_version=source.version, epoch=epoch
            )
        return sheets
    except Exception as e:
        # Fall back to stale cache rather than hard-failing, but only when the API
        # couldn't answer. A 403 or 404 is an answer: serving cached data then would
        # hand it to a caller Google just refused (GHSA-8jqx-w7j8-6xwm).
        if not _is_transient(e):
            raise
        stale = cache.get_stale_sheets(spreadsheet_id)
        if stale is not None:
            logger.warning("API call failed for %s, serving stale cache: %s", spreadsheet_id, e)
            return stale
        raise


def _is_transient(error: Exception) -> bool:
    """Whether `error` means Google couldn't answer (a 5xx, a 429, or a transport
    failure), as opposed to an answer such as a 403/404. A RefreshError isn't
    transient: it must reach #873's re-authorization path."""
    if isinstance(error, HttpError):
        status = getattr(error, "status_code", None) or getattr(error.resp, "status", 0)
        return int(status) >= 500 or int(status) == 429
    return isinstance(error, (httplib2.error.HttpLib2Error, TransportError, TimeoutError, OSError))
