"""Shared fake Google API services for unit tests."""

import os
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.oauth2 import service_account

# Windows-safe root check: os.geteuid does not exist there, and a direct call
# inside a @pytest.mark.skipif decorator (evaluated at import time) makes the
# whole module fail to collect instead of skipping the affected tests (#1156).
IS_ROOT = getattr(os, "geteuid", lambda: -1)() == 0

# A test that makes a file unreadable with chmod(0) and expects a read to fail.
# Root reads it anyway, and on Windows chmod only sets the read-only flag, so the
# file stays readable (#1194). A read-only (0o444) file does refuse a write on
# Windows, so a test of that needs only the IS_ROOT skip.
permissions_enforced = pytest.mark.skipif(
    IS_ROOT or os.name == "nt",
    reason="chmod(0) leaves a file readable for root and on Windows",
)

# A test of POSIX owner, group, or mode bits, which Windows doesn't keep.
posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX owner and mode bits")

# A test that runs one of the team's bash scripts (scripts/*.sh, a settings.json
# hook command). They're maintainer tooling for macOS and Linux, and on Windows
# the `bash` on PATH is usually the WSL launcher, which fails without a distro.
needs_posix_shell = pytest.mark.skipif(
    os.name == "nt", reason="runs a team bash script, which is macOS/Linux tooling"
)

# A test of how the kernel resolves `link/..` (the parent of link's target).
# Windows collapses `..` lexically before the filesystem sees the path, so there
# the write and the check both land beside the link, and the test has nothing to
# catch.
posix_dotdot = pytest.mark.skipif(
    os.name == "nt", reason="Windows resolves `link/..` lexically, not through the link"
)


def _can_create_symlinks() -> bool:
    with tempfile.TemporaryDirectory() as directory:
        try:
            os.symlink(os.path.join(directory, "target"), os.path.join(directory, "link"))
        except (OSError, NotImplementedError):
            return False
    return True


# Windows refuses symlink creation (WinError 1314) without Developer Mode or
# admin rights (#1194). Probed once at import rather than keyed on os.name, so a
# Windows machine that can create them still runs these tests.
needs_symlinks = pytest.mark.skipif(
    not _can_create_symlinks(),
    reason="this process can't create symlinks (Windows without Developer Mode or admin)",
)


class FakeSheetsService:
    """A minimal spreadsheets().get(...).execute() stand-in. Give it either
    `result` (returned by every execute() call) or `exception` (raised
    instead). Shared so a change to the mocked call shape is made once
    (#392)."""

    _http = SimpleNamespace(credentials=None)

    def __init__(self, *, result: dict | None = None, exception: Exception | None = None):
        self._result = result
        self._exception = exception

    def spreadsheets(self):
        return self

    def get(self, spreadsheetId, fields):
        return self

    def execute(self, **kwargs):
        if self._exception is not None:
            raise self._exception
        return self._result


def as_service_account(service):
    """Give a mocked Google API service (a MagicMock or a fake class) service-
    account credentials, so tools.drive._quota_error_text renders
    _SA_QUOTA_ERROR for it. A service without them reads as a user identity
    (#1009)."""
    service._http = SimpleNamespace(credentials=MagicMock(spec=service_account.Credentials))
    return service


def use_local_file_policy(monkeypatch, **env):
    """Install the local-file policy (#796) that `env` (LOCAL_FILE_ACCESS,
    LOCAL_FILE_ROOTS, ...) would resolve to under a stdio launch, for the rest of
    the test. Returns the policy."""
    from mcp_gee_sweet import local_files

    policy = local_files.resolve_policy(env, ["mcp-gee-sweet"])
    monkeypatch.setattr(local_files, "POLICY", policy)
    return policy


def all_tool_functions() -> dict:
    """Every tool function `register_all` defines, by name, whatever
    ENABLED_TOOLS and LOCAL_FILE_ACCESS select: unlike `mcp._tool_manager`, which
    holds only the tools this process registered. Each is the function `@tool()`
    receives, the same one `scripts/gen_tool_docs.py` documents."""
    from mcp_gee_sweet.tools import register_all

    captured = {}

    def tool(**_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    register_all(tool)
    return captured
