#!/usr/bin/env python
"""
Google Spreadsheet MCP Server
A Model Context Protocol (MCP) server built with MCPServer for interacting with Google Sheets.

Invariants:

- A tool that can create a Drive file names `sa_limitation="no_drive_storage_quota"`
  at its own `@tool()` (`transfer_ownership` names `no_personal_drive_identity`; a
  Gmail tool gets `no_user_mailbox` from its module), and server://auth-status's
  lists are built from those, never kept by hand (#517). Every Drive, Docs or Sheets
  `create`/`copy` call in `src/` is held to a decision in
  `tests/test_sa_limitations.py`'s `CREATE_SITES`, so a new one fails CI until it's
  tagged or given the reason it limits nothing.
- `_auth_status_json` reports `is_service_account_identity` as passed and raises on
  `auth_method == "service_account"` without it, never correcting it (#614).
- `_timed` logs a returned error result (`tool_search.is_error_result`: a top-level
  `{"error": ...}`, or a list holding only that) as 500, as it does a raised error,
  and returns the result unchanged (#579). A runner reports the hidden tool's raw
  result through `tool_search.track_ran_error`, since it returns it converted.
- server://auth-status is a static resource with no request context, so anything it
  says about the reading client comes from `client_views.ClientNameMiddleware`, which
  runs for every request whatever ENABLED_TOOLS says (#1753).
"""

import argparse
import contextlib
import errno
import functools
import importlib.metadata
import json
import logging
import os
import stat
import sys
import time
from typing import Any, TextIO

logging.basicConfig(
    level=logging.WARNING,  # keeps third-party HTTP response bodies out of logs
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stderr,
    force=True,
)
logger = logging.getLogger(__name__)
logging.getLogger("sse_starlette.sse").setLevel(logging.WARNING)  # suppress keepalive ping noise

# Startup version banner: confirming which build is running is basic operational
# info, not verbosity-gated debug output, so it gets its own always-on logger
# with a dedicated handler and propagate=False — independent of DEBUG_LEVEL and
# the root WARNING default above, which would otherwise silently swallow it
# (issue #356 QA round: a plain logger.info() call was blocked by root's
# inherited WARNING level when DEBUG_LEVEL was unset, and re-filtered by the
# DEBUG_LEVEL block's own handler level when it was set to anything above INFO).
_version_logger = logging.getLogger(f"{__name__}.version")
_version_logger.setLevel(logging.INFO)
_version_logger.propagate = False
_version_handler = logging.StreamHandler(sys.stderr)
_version_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
_version_logger.addHandler(_version_handler)


# Module-level so a test can take the no-O_NOFOLLOW (Windows) path on POSIX.
_O_NOFOLLOW: int = getattr(os, "O_NOFOLLOW", 0)
_O_NONBLOCK: int = getattr(os, "O_NONBLOCK", 0)
_STDOUT_FD, _STDERR_FD = 1, 2


def _std_streams() -> dict[int, os.stat_result]:
    """The process's own stdout and stderr that a log may be, by fd, read
    before ``_log_stream``'s open (see its docstring). Under the stdio
    transport stdout is the JSON-RPC channel, so it isn't one."""
    from .local_files import cli_transport

    fds = [_STDERR_FD] if cli_transport(sys.argv) == "stdio" else [_STDOUT_FD, _STDERR_FD]
    streams: dict[int, os.stat_result] = {}
    for std_fd in fds:
        with contextlib.suppress(OSError):
            streams[std_fd] = os.fstat(std_fd)
    return streams


def _std_stream_blocking() -> dict[int, bool]:
    """The blocking mode of each of the process's open stdout and stderr, read
    before ``_log_stream``'s open (see its docstring)."""
    modes: dict[int, bool] = {}
    if not _O_NONBLOCK:
        return modes
    for std_fd in (_STDOUT_FD, _STDERR_FD):
        with contextlib.suppress(OSError):
            modes[std_fd] = os.get_blocking(std_fd)
    return modes


def _log_stream(path: str, name: str) -> TextIO:
    """Open a ``LOG_FILE``/``ACCESS_LOG_FILE`` path for appending, refusing
    anything but this user's own regular file, a character device, or the
    process's own stderr (or stdout, outside the stdio transport).

    The log directory is one of the few places the server writes on its own
    account, so a path that something else with write access there can swap
    for a symlink (or a FIFO) is refused instead of followed — a plain
    ``logging.FileHandler`` would append the log, auth troubleshooting output
    included (these same env names are the ones ``local_files`` keeps
    unreadable), wherever the link points (#1850). Invariants:

    - The open itself refuses a symlink in the last path component
      (O_NOFOLLOW) and never blocks on a FIFO (O_NONBLOCK). A symlink in a
      parent directory is followed: the directory is the user's choice
      (macOS's ``/tmp`` is itself one), documented in known-limitations.md.
      Windows has no ``O_NOFOLLOW``, so there the path is lstat-checked before
      the open and again after it, and the opened file must be the one the
      path names (``samestat``), so a link swapped in between is refused
      before anything is written. A dangling link swapped in there still
      leaves an empty file at its target: Windows' create follows a link, and
      so does its ``O_EXCL`` (PR #1900 round 2, Windows CI). That is
      documented in known-limitations.md, not undone, since deleting it would
      race a second swap.
    - A new file is created ``0600`` (#1874): the documented
      ``/tmp/mcp-gee-sweet.log`` came out ``0644``, readable by every local
      user. An existing one with group or other bits is set to ``0600`` too,
      with one line on the always-on version logger, as ``cache.py`` tightens
      its own files: an earlier version created every log readable.
    - A regular file must be owned by this user and have one link (#1874). In
      a sticky world-writable directory like ``/tmp`` another user can create
      the file first and read everything appended to it, and a hard link to
      another file passes the regular-file check. ``cache._prepare`` refuses
      another user's DB the same way.
    - A character device carries the log nowhere unexpected, so it is kept,
      named directly or through a symlink: when the refusing open fails on a
      symlink, the path is opened again following it.
    - The process's own stderr is kept whatever its type, directly or through
      a symlink (``/dev/stderr`` is a pipe or a regular file when the
      process's stderr is one; #1892), and so is its stdout outside the stdio
      transport. Under stdio, stdout is the JSON-RPC channel: a link to
      ``/dev/stdout`` planted at the log path would write log text into the
      protocol stream, so there stdout gets the ordinary checks (PR #1900
      round 1). The match is ``samestat`` against fds 1 and 2 as they were
      before the open (``_std_streams``): with fd 2 closed, the open itself
      returns fd 2, and a match read afterwards accepted any file (round 1).
      The process writes to its own stream already, so the owner, link and
      mode rules don't apply to it.
    - O_NONBLOCK is cleared once the file is accepted (#1892): on a tty, a
      write while output is paused raised ``BlockingIOError`` and lost the
      line. On macOS, opening ``/dev/stderr`` shares fd 2's file description,
      so clearing the flag there would change the process's own stderr; a
      std stream that was non-blocking before the open is put back.
    """

    def shown() -> str:
        from .local_files import shown_path

        return shown_path(path)

    def refuse(reason: str) -> SystemExit:
        return SystemExit(f"refusing {name} {shown()}: {reason}")

    def is_std_stream(st: os.stat_result) -> bool:
        return any(os.path.samestat(st, std) for std in std_streams.values())

    if not _O_NOFOLLOW and os.path.islink(path):
        raise refuse("the path is a symlink")
    std_streams = _std_streams()
    std_blocking = _std_stream_blocking()
    fd = None
    try:
        try:
            fd = os.open(
                path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND | _O_NONBLOCK | _O_NOFOLLOW,
                0o600,
            )
        except OSError as e:
            if e.errno != errno.ELOOP or not _O_NOFOLLOW:
                raise
            # The refusing open failed on a symlink. Follow it once and keep
            # only what can carry the log nowhere unexpected: a character
            # device or the process's own stderr (`/dev/stderr`).
            try:
                fd = os.open(path, os.O_WRONLY | os.O_APPEND | _O_NONBLOCK)
            except OSError:
                raise OSError(errno.ELOOP, "the path is a symlink") from None
            st = os.fstat(fd)
            if not (stat.S_ISCHR(st.st_mode) or is_std_stream(st)):
                raise OSError(errno.ELOOP, "the path is a symlink") from None
        else:
            st = os.fstat(fd)
            if not _O_NOFOLLOW:
                after = os.lstat(path)
                if stat.S_ISLNK(after.st_mode) or not os.path.samestat(after, st):
                    raise OSError(errno.ELOOP, "the path is a symlink")
            if is_std_stream(st) or stat.S_ISCHR(st.st_mode):
                pass
            elif not stat.S_ISREG(st.st_mode):
                raise OSError(errno.EINVAL, "not a regular file or character device")
            elif hasattr(os, "getuid") and st.st_uid != os.getuid():
                raise OSError(errno.EPERM, "the file is owned by another user")
            elif st.st_nlink > 1:
                raise OSError(errno.EMLINK, "the file has more than one hard link")
            elif hasattr(os, "getuid") and stat.S_IMODE(st.st_mode) & 0o077:
                # POSIX only (getuid): Windows' fchmod sets just the read-only
                # flag, and its st_mode always shows group and other bits.
                os.fchmod(fd, 0o600)
                _version_logger.info(
                    "%s %s was readable or writable by other users (mode %s); set it to 0600",
                    name,
                    shown(),
                    oct(stat.S_IMODE(st.st_mode)),
                )
        if _O_NONBLOCK:
            os.set_blocking(fd, True)
            # A std stream non-blocking before the open, now blocking, shared
            # its file description with fd: put the process's own mode back.
            for std_fd, was_blocking in std_blocking.items():
                if not was_blocking and os.get_blocking(std_fd):
                    os.set_blocking(std_fd, False)
    except OSError as e:
        if fd is not None:
            os.close(fd)
        raise refuse(e.strerror or str(e)) from None
    return os.fdopen(fd, "a", encoding="utf-8")


# DEBUG_LEVEL controls all package and access logging. Accepts standard level names (DEBUG, INFO, WARNING…).
if _level_name := os.getenv("DEBUG_LEVEL"):
    _level = getattr(logging, _level_name.upper(), logging.DEBUG)
    _fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")

    # Package logger — give it a direct handler so uvicorn's dictConfig can't suppress it.
    _pkg_logger = logging.getLogger("mcp_gee_sweet")
    _pkg_logger.setLevel(_level)
    _h = logging.StreamHandler(sys.stderr)
    _h.setLevel(_level)
    _h.setFormatter(_fmt)
    _pkg_logger.addHandler(_h)
    if _log_file := os.getenv("LOG_FILE"):
        _fh = logging.StreamHandler(_log_stream(_log_file, "LOG_FILE"))
        _fh.setLevel(_level)
        _fh.setFormatter(_fmt)
        _pkg_logger.addHandler(_fh)
    _pkg_logger.propagate = False

    # uvicorn access logger — stderr (Docker captures it) + optional file for local SSE.
    _access_fmt = logging.Formatter("%(asctime)s %(message)s")
    _access_logger = logging.getLogger("uvicorn.access")
    _access_logger.setLevel(_level)
    _access_h = logging.StreamHandler(sys.stderr)
    _access_h.setLevel(_level)
    _access_h.setFormatter(_access_fmt)
    _access_logger.addHandler(_access_h)
    _access_logger.propagate = False

    # mcp_gee_sweet.access — tool-level access log; propagates to parent for LOG_FILE.
    # Optional ACCESS_LOG_FILE writes access lines separately (nginx-style, no debug noise).
    if _access_log_file := os.getenv("ACCESS_LOG_FILE"):
        _tool_access_logger = logging.getLogger("mcp_gee_sweet.access")
        _tool_access_fh = logging.StreamHandler(_log_stream(_access_log_file, "ACCESS_LOG_FILE"))
        _tool_access_fh.setLevel(logging.INFO)
        _tool_access_fh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        _tool_access_logger.addHandler(_tool_access_fh)

from google.auth.exceptions import GoogleAuthError, RefreshError  # noqa: E402
from googleapiclient.errors import Error as GoogleApiClientError  # noqa: E402
from httplib2 import HttpLib2Error  # noqa: E402
from mcp import UrlElicitationRequiredError  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ResourceError, ToolError  # noqa: E402
from mcp.types import InputRequiredResult, ToolAnnotations  # noqa: E402
from starlette.requests import Request  # noqa: E402

from . import (  # noqa: E402
    client_views,
    deprecation,
    http_auth,
    local_files,
    reauth,
    tool_groups,
    tool_search,
)
from .auth import (  # noqa: E402
    MissingOAuthScopesError,
    ToolContext,
    execute_in_thread,
    get_gmail_unauthorized_message,
    get_lifespan_context,
    reauthorize_instructions,
    run_auth_command,
    set_gmail_enabled,
    set_interactive_consent,
    set_raise_auth_failures,
    spreadsheet_lifespan,
)
from .http_auth import BearerAuth  # noqa: E402
from .http_transport import track_refresh_failures  # noqa: E402
from .sse_shutdown import SingleResponseGuard  # noqa: E402
from .tools.drive import _quota_error_text  # noqa: E402
from .tools.http_errors import is_storage_quota_error  # noqa: E402


def _configured_value() -> str | None:
    """The raw --include-tools / ENABLED_TOOLS value; the CLI wins when it names one."""
    for i, arg in enumerate(sys.argv):
        if arg == "--include-tools" and i + 1 < len(sys.argv):
            value = sys.argv[i + 1]
            break
        if arg.startswith("--include-tools="):
            value = arg.split("=", 1)[1]
            break
    else:
        value = None
    return value or os.environ.get("ENABLED_TOOLS")


def _parse_selection() -> tool_groups.Selection:
    """What --include-tools / ENABLED_TOOLS select: tool names and groups, or `default`
    when neither names any entry (#1364)."""
    return tool_groups.Selection.from_entries(tool_groups.parse_entries(_configured_value()))


SELECTION = _parse_selection()
# ENABLED_TOOLS unset: register every tool and choose what each connection lists
# from its client name (#1751, client_views). Set, every client sees what it names.
PER_CLIENT_DEFAULT = not SELECTION.configured


def _configured_tool_search() -> str | None:
    """The raw --tool-search / TOOL_SEARCH value; the CLI wins when it names one."""
    for i, arg in enumerate(sys.argv):
        if arg == "--tool-search" and i + 1 < len(sys.argv):
            value = sys.argv[i + 1]
            break
        if arg.startswith("--tool-search="):
            value = arg.split("=", 1)[1]
            break
    else:
        value = None
    return value or os.environ.get("TOOL_SEARCH")


# `auto` or `off` (#1750), and the startup warning for a value that's neither.
TOOL_SEARCH, _TOOL_SEARCH_PROBLEM = tool_search.parse_setting(_configured_tool_search())

# Loopback by default: any other address needs MCP_SERVER_TOKEN (http_auth.check_startup).
_resolved_host = os.environ.get("HOST") or os.environ.get("FASTMCP_HOST") or "127.0.0.1"
_resolved_port_str = os.environ.get("PORT") or os.environ.get("FASTMCP_PORT") or "8000"
try:
    _resolved_port = int(_resolved_port_str)
except ValueError:
    _resolved_port = 8000


class ViewFilteredServer(MCPServer):
    """MCPServer that lists and calls only the tools in the request's client view
    (#1751). Without a view (ENABLED_TOOLS set) it's MCPServer unchanged.

    A tool outside the view fails with the ToolError mcp's own ToolManager raises
    for an unregistered name, from inside `call_tool` as that one is, so the client
    gets the same result, before any argument validation could tell the two apart.
    The one lookup that runs before middleware, the Mcp-Param header check on
    2026-07-28 HTTP, is sent through tools/list instead (CLIENT_VIEWS, below)."""

    async def list_tools(self):
        tools = await super().list_tools()
        if (view := client_views.current()) is None:
            return tools
        return [t for t in tools if view.shows(t.name)]

    async def call_tool(self, name, arguments, context=None):
        if (view := client_views.current()) is not None and not view.shows(name):
            raise ToolError(f"Unknown tool: {name}")
        return await super().call_tool(name, arguments, context)


mcp = ViewFilteredServer(
    "Google Spreadsheet",
    dependencies=["google-auth", "google-auth-oauthlib", "google-api-python-client"],
    lifespan=spreadsheet_lifespan,
)

# mcp v2 moved host/port from the constructor to call-time kwargs on
# sse_app()/run_sse_async()/run() itself (confirmed live against mcp==2.0.0, issue #175).
# SingleResponseGuard keeps a SIGTERM with an open SSE stream from logging an ASGI
# traceback (#868); main() serves this app for every SSE launch so the guard applies.
# BearerAuth sits inside the guard, on the app itself, so --reload's import-string
# launch gets it too.
app = SingleResponseGuard(BearerAuth(mcp.sse_app(host=_resolved_host), host=_resolved_host))


_tool_access_logger = logging.getLogger("mcp_gee_sweet.access")


def _unauthorized_message(ctx) -> str | None:
    """The degraded-start message on this call's own lifespan context, if any. Per
    connection: under SSE each connection runs its own lifespan (#811)."""
    message = getattr(reauth.lifespan_context(ctx), "unauthorized_message", None)
    return message if isinstance(message, str) else None


# Failures a caller can act on: auth problems, Google API client errors, network
# failures, bad arguments a tool rejects with ValueError, and local file errors. From
# mcp 2.3, only ToolError/ResourceError text reaches the client; any other exception
# becomes a bare "Error executing tool <name>" (#872). So these are re-raised as
# ToolError (or ResourceError, for a resource) with their own text. Anything else is a
# crash: mcp withholds its text from the client and logs the traceback.
_CLIENT_VISIBLE_ERRORS = (
    MissingOAuthScopesError,
    GoogleApiClientError,
    GoogleAuthError,
    HttpLib2Error,
    ValueError,
    OSError,
)


def _client_error(exc: Exception, ctx) -> tuple[str, int] | None:
    """The text the client should see for `exc` and the access-log status, or None to
    leave it to mcp as a crash."""
    text = reauth.exception_text(exc)
    if (
        isinstance(exc, RefreshError)
        and not exc.retryable
        and getattr(reauth.lifespan_context(ctx), "auth_method", None) == "oauth"
    ):
        # A refresh token revoked or expired after startup: same fix as #811. Normally
        # _timed's re-authorization offer (#873) handles this first. A retryable one
        # (the token endpoint's own 5xx) says nothing about the token, so it gets no
        # hint and falls through to a plain 500.
        return (
            f"Google rejected the OAuth token refresh: {text.rstrip('.')}. "
            f"{reauthorize_instructions(restart=False)}",
            401,
        )
    if isinstance(exc, MissingOAuthScopesError):
        return text, 401
    if is_storage_quota_error(exc):
        # Every tool's storageQuotaExceeded gets the same advice, picked for this
        # call's identity (#670, #1009), here rather than at each tool (#1340).
        service = getattr(reauth.lifespan_context(ctx), "drive_service", None)
        return _quota_error_text(service), 500
    if isinstance(exc, _CLIENT_VISIBLE_ERRORS):
        return text, 500
    return None


def _client_visible(
    exc: Exception, ctx, error_cls: type[Exception]
) -> tuple[Exception, int] | None:
    """`exc` as `error_cls` (ToolError or ResourceError) plus its access-log status, or
    None for a crash. mcp logs a ToolError/ResourceError without a traceback, and one of
    these can still be our own bug (a malformed request's HttpError 400, a
    JSONDecodeError), so the original is logged here with its traceback first."""
    if (client_error := _client_error(exc, ctx)) is None:
        return None
    message, status = client_error
    logger.warning("Reporting %s to the client: %s", type(exc).__name__, exc, exc_info=exc)
    return error_cls(message), status


async def _run_tracking_reauth(func, args, kwargs):
    """Run the tool body, re-authorizing OAuth from this call when it needs it (#873).

    A token refresh Google rejects is recorded by the HTTP transport as it happens, so
    it's acted on even when the tool caught it and returned `{"error": ...}`, as most
    tools do: the result is discarded in favor of the re-authorization offer."""
    ctx = kwargs.get("ctx")
    with track_refresh_failures() as call:
        # Adopts a newer token, or on a connection degraded because OAuth needed
        # consent, offers re-authorization (raises) instead of running the tool.
        await reauth.before_call(ctx)
        # Degraded start (#811) with nothing to offer: no Google services, so no
        # tool can run. Raised rather than returned so it works whatever the
        # tool's return type, and as a ToolError so mcp shows the client its text.
        if unauthorized := _unauthorized_message(ctx):
            raise reauth.ReauthorizationRequired(unauthorized)
        try:
            result = await func(*args, **kwargs)
        except Exception as e:
            if call.refresh_error is None:
                raise
            await reauth.after_refresh_failure(
                ctx, call.refresh_error, reauth.describe_outcome(error=e)
            )
            raise
        if call.refresh_error is not None:
            # The tool's own result goes along with the offer: it may report work it
            # finished before the refresh failed, and the call isn't re-run.
            await reauth.after_refresh_failure(
                ctx, call.refresh_error, reauth.describe_outcome(result=result)
            )
        return result


def _timed(func):
    """Wrap a tool so each call writes one `mcp_gee_sweet.access` line and its errors
    reach the client with their text.

    The logged status: 200 for a result; 202 for an `InputRequiredResult`; 401 for a
    call that needs re-authorization (an offer, or a missing scope); 500 for a raised
    error, and for a returned error result (#579, `tool_search.is_error_result`: a
    top-level `{"error": ...}`, or a list of only that), including one from a hidden
    tool a runner ran (`tool_search.track_ran_error`). Many tools report a failure, a
    Google API outage included, by returning that instead of raising, so without the
    500 an access log watched for non-200 lines would miss them. The result itself is
    returned unchanged."""

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        start = time.perf_counter()
        status = 200
        # A Starlette Request under SSE and streamable HTTP, None under stdio: the
        # local-file policy's tripwire for a defaulted `full` served over HTTP (#796).
        request = getattr(getattr(kwargs.get("ctx"), "request_context", None), "request", None)
        over_http = local_files.request_over_http.set(isinstance(request, Request))
        try:
            with tool_search.track_ran_error() as ran_error:
                result = await _run_tracking_reauth(func, args, kwargs)
            if isinstance(result, InputRequiredResult):
                # A 2026-07-28 round that asks the user and is re-sent with the
                # answer (#1235): logged 202, so a confirmed send reads as one 200.
                status = 202
            elif tool_search.is_error_result(result) or ran_error[0]:
                status = 500
            return result
        except UrlElicitationRequiredError:
            # A protocol error, not a tool result: mcp sends it as-is (#873).
            status = 401
            raise
        except reauth.ReauthorizationRequired:
            status = 401
            raise
        except ToolError:
            status = 500
            raise
        except Exception as e:
            status = 500
            if (visible := _client_visible(e, kwargs.get("ctx"), ToolError)) is None:
                raise
            error, status = visible
            raise error from e
        finally:
            local_files.request_over_http.reset(over_http)
            elapsed = time.perf_counter() - start
            ctx = kwargs.get("ctx")
            req = getattr(ctx, "request_context", None)
            req = getattr(req, "request", req)  # unwrap if nested
            ip = getattr(getattr(req, "client", None), "host", None) or "-"
            ua = (getattr(req, "headers", None) or {}).get("user-agent", "-")
            _tool_access_logger.info(
                '"%s" %s "TOOL %s" %d %.3fs', ip, ua, func.__name__, status, elapsed
            )

    return wrapper


def _enforce_strict_tool_args(tool_name: str) -> None:
    """Reject unrecognized kwargs instead of silently ignoring them (issue #239).

    MCPServer's auto-generated per-tool pydantic arg model defaults to extra="ignore"
    (pydantic's own default) — neither func_metadata() nor Tool.from_function expose
    a public way to opt into extra="forbid". Verified absent in mcp 1.27.1 through
    2.3.0 (confirmed live against mcp==2.0.0, issue #175, and re-checked against the
    locked mcp==2.3.0, #872 — the private _tool_manager/fn_metadata/arg_model chain
    this function relies on is unchanged from v1 through 2.3). This reaches into
    private ToolManager/FuncMetadata internals to flip it after registration.
    model_rebuild(force=True) is REQUIRED: pydantic v2 bakes `extra` behavior into a
    compiled core schema at class-creation time, so mutating model_config alone is
    silently a no-op without it. If a future mcp upgrade has moved these internals,
    tests/test_server.py::TestToolStrictArgs will fail loudly in CI.
    """
    registered = mcp._tool_manager.get_tool(tool_name)
    # Called right after `tool_name` registered, so the lookup always finds it.
    arg_model = registered.fn_metadata.arg_model  # pyright: ignore[reportOptionalMemberAccess]
    arg_model.model_config["extra"] = "forbid"
    arg_model.model_rebuild(force=True)


# Modules that registered at least one tool, so auth can request a domain's scopes
# only when that domain has a registered tool (#790).
_registered_tool_modules: set[str] = set()
# Local-only tools LOCAL_FILE_ACCESS=off kept out that a caller could otherwise
# have reached (#796, #1778): registered (the selection selects it, or
# PER_CLIENT_DEFAULT registers every tool) or run through run_tool (TOOL_SEARCH
# auto). Reported by server://auth-status; the startup warning names the ones the
# selection asked for.
_unregistered_local_only_tools: list[str] = []
# Every tool the decorator saw, registered or not, with its groups (#1364): the
# unknown-entry check and the counts in the startup log and `instructions` need it.
_known_tools: dict[str, frozenset[str]] = {}
# The tools actually registered, aliases aside, with their groups, and the aliases
# registered: what `instructions`, the startup line and auth-status report.
_registered_tools: dict[str, frozenset[str]] = {}
_registered_aliases: list[str] = []
# The registered tools the selection itself selects. Under PER_CLIENT_DEFAULT that's
# `default`, the view of a client off the lazy-loading list (#1751); otherwise every
# registered tool.
_default_view_tools: set[str] = set()
# Registered tools marked with deprecation.deprecated_tool, for the startup warning
# and auth-status (#1209).
_deprecated_tools: dict[str, deprecation.ToolDeprecation] = {}

# Why a tool fails for a service identity, by category, for server://auth-status.
# Each category has its own reason and alternatives (issue #447: transfer_ownership
# fails for a missing Drive *identity*, not the storage quota the creating tools
# share). A tool names its category at its own decorator (`tool(sa_limitation=...)`),
# and every Gmail tool is in `no_user_mailbox` through its service group, so the tool
# lists are built from the tools themselves and can't drift from a list kept here
# (#517). `tests/test_sa_limitations.py` holds every Drive create or copy call in
# `src/` to a decision about which tools it limits.
_SWITCH_TO_OAUTH = "Switch to OAuth (CREDENTIALS_PATH)"
SA_NO_STORAGE = "no_drive_storage_quota"
SA_NO_IDENTITY = "no_personal_drive_identity"
SA_NO_MAILBOX = "no_user_mailbox"
_SA_LIMITATION_TEXT: dict[str, dict[str, str]] = {
    SA_NO_STORAGE: {
        "reason": (
            "Service accounts have no Drive storage quota and cannot create or copy "
            "files in personal Drive. These tools return an error unless the file goes "
            "to a Shared Drive (a Shared Drive folder_id, or DRIVE_FOLDER_ID). For "
            "sync_folder, this only applies to its upload and bidirectional directions. "
            "For export_revision, it applies only to a Google Doc's revision, which is "
            "exported through a temporary Doc; a spreadsheet's revision needs no "
            "storage. Three more tools upload an image to Drive for some inputs, and "
            "that image fails the same way while the rest of the call still runs: "
            "write_doc_content and update_doc_from_file for a local image in their "
            "content, and insert_inline_image when auto_downscale resizes an image "
            "(as it can for any Docs tool that takes auto_downscale)."
        ),
        "alternatives": f"{_SWITCH_TO_OAUTH} or ADC for full tool coverage.",
    },
    SA_NO_IDENTITY: {
        "reason": (
            "Service accounts have no personal Drive identity to transfer file "
            "ownership to/from, so Drive's API rejects the transfer."
        ),
        # Deliberately doesn't offer ADC here: ADC may itself resolve to a
        # service-account-backed credential (metadata service, or
        # GOOGLE_APPLICATION_CREDENTIALS pointed at a key file) with the exact same
        # identity limitation, which auth.py's is_service_account_identity flag
        # (#506) now detects and folds into this same limited branch — but "switch
        # to ADC" still isn't a *fix* on its own, since a caller would have to
        # additionally know to point ADC at a real user credential specifically.
        "alternatives": f"{_SWITCH_TO_OAUTH} for full tool coverage.",
    },
    SA_NO_MAILBOX: {
        "reason": (
            "Service accounts have no Gmail mailbox of their own, and acting on a "
            "user's mailbox via domain-wide delegation isn't wired up yet, so every "
            "Gmail tool fails."
        ),
        # Same reasoning as no_personal_drive_identity above for not offering ADC.
        "alternatives": f"{_SWITCH_TO_OAUTH} to use the Gmail tools.",
    },
}
# The quota category's alternatives for an ADC session that resolved to a service
# identity (#506): "switch to ADC" would be circular there.
_SA_STORAGE_ALTERNATIVES_ADC = (
    f"{_SWITCH_TO_OAUTH}, or point ADC at a real user credential (e.g. `gcloud auth "
    "application-default login`) instead of a service-account-backed one."
)
# Every tool the decorator saw, registered or not, by the category it's limited in.
_sa_limited_tools: dict[str, list[str]] = {category: [] for category in _SA_LIMITATION_TEXT}


def _sa_limitation_of(
    tool_name: str, member_of: frozenset[str], sa_limitation: str | None
) -> str | None:
    """The service-account limitation category of a tool, from its decorator: its own
    `sa_limitation`, or `no_user_mailbox` for a Gmail tool. An unknown category, or
    one on a Gmail tool, is a ValueError at import, as an unknown group is."""
    if sa_limitation is not None and sa_limitation not in _SA_LIMITATION_TEXT:
        raise ValueError(
            f"{tool_name}: unknown sa_limitation {sa_limitation!r}; "
            f"use one of {', '.join(sorted(_SA_LIMITATION_TEXT))}"
        )
    if "gmail" in member_of:
        if sa_limitation is not None:
            raise ValueError(
                f"{tool_name}: a Gmail tool is limited by its service group "
                f"({SA_NO_MAILBOX}); drop sa_limitation"
            )
        return SA_NO_MAILBOX
    return sa_limitation


def _alias_of(func, old_name: str, renamed: tool_groups.Renamed):
    """A callable alias of the tool `func` under its old name (#1209)."""

    @functools.wraps(func)
    async def alias(*args, **kwargs):
        return await func(*args, **kwargs)

    alias.__name__ = alias.__qualname__ = old_name
    alias.__doc__ = deprecation.deprecation_doc(
        f"Deprecated: use `{func.__name__}`. Removed in {renamed.removed_in}.", func.__doc__
    )
    return alias


def _register(func, annotations: ToolAnnotations | None):
    """Register `func` under its own name and return the wrapper mcp calls."""
    timed = _timed(func)
    if annotations:
        mcp.tool(annotations=annotations)(timed)
    else:
        mcp.tool()(timed)
    _enforce_strict_tool_args(func.__name__)
    return timed


def tool(
    annotations: ToolAnnotations | None = None,
    *,
    local_only: bool = False,
    default: bool = False,
    groups: tuple[str, ...] = (),
    sa_limitation: str | None = None,
):
    """Register a tool when ENABLED_TOOLS selects it, by name or through a group.

    Every flag is set at the tool's own decorator so a rename can't drop it from a
    list. `local_only` marks a tool that can only work on local files, which
    LOCAL_FILE_ACCESS=off doesn't register, and puts it in `local-files`; `default`
    puts it in `default`, the set a client off the lazy-loading list sees when
    ENABLED_TOOLS is unset (#1751; set, a tool registers only when selected); `groups`
    names any other group
    (tool_groups.DECLARED_GROUPS, or a second service group, #1511). Its own service
    group comes from its module (#1364). `sa_limitation` names the category
    server://auth-status lists it under for a service identity (#517), one of
    `_SA_LIMITATION_TEXT`'s; a Gmail tool gets `no_user_mailbox` from its module."""

    def decorator(func):
        tool_name = func.__name__
        member_of = tool_groups.tool_groups(
            func.__module__, default=default, local_only=local_only, groups=groups
        )
        _known_tools[tool_name] = member_of
        if category := _sa_limitation_of(tool_name, member_of, sa_limitation):
            _sa_limited_tools[category].append(tool_name)
        deprecated = deprecation.tool_deprecation(func)
        if deprecated and (
            old_names := sorted(o for o, r in SELECTION.renamed_items if r.new == tool_name)
        ):
            # The alias would point callers at a tool that is itself going away (#1209).
            raise TypeError(
                f"{tool_name} is marked deprecated_tool and is also the new name of "
                f"{', '.join(old_names)} in RENAMED_TOOLS; a rename and a removal can't "
                "overlap, so drop the RENAMED_TOOLS entry"
            )
        excluded = local_only and not local_files.registers_local_only_tools()
        # Under PER_CLIENT_DEFAULT the selection is `default`, the view a client off
        # the lazy-loading list gets: a tool outside it is hidden from that view
        # (for search_tools and the runners) and still registered for the rest.
        in_selection = SELECTION.selects(tool_name, member_of)
        if not in_selection:
            # Hidden, for search_tools and the runners to reach (#1750). A tool
            # LOCAL_FILE_ACCESS=off excludes is absent instead: never found or run.
            if excluded:
                tool_search.HIDDEN.excluded_local_only.add(tool_name)
                # Outside the selection it would still have been listed (every tool
                # registers under PER_CLIENT_DEFAULT) or run through run_tool, so
                # LOCAL_FILE_ACCESS=off is what keeps it out (#1778).
                if PER_CLIENT_DEFAULT or TOOL_SEARCH == tool_search.AUTO:
                    _unregistered_local_only_tools.append(tool_name)
            else:
                tool_search.HIDDEN.add(
                    tool_search.HiddenTool(
                        func,
                        annotations,
                        member_of,
                        deprecated=deprecated is not None,
                        local_only=local_only,
                        old_names=tuple(
                            sorted(o for o, r in SELECTION.renamed_items if r.new == tool_name)
                        ),
                    )
                )
            if excluded or not PER_CLIENT_DEFAULT:
                return _registered_mark(func)
        elif excluded:
            _unregistered_local_only_tools.append(tool_name)
            tool_search.HIDDEN.excluded_local_only.add(tool_name)
            return _registered_mark(func)
        else:
            # Registered and in the selection's view: the runners refuse it as one to
            # call directly. Under PER_CLIENT_DEFAULT that's the default view, the
            # only one the runners are listed in.
            tool_search.HIDDEN.registered.add(tool_name)
            _default_view_tools.add(tool_name)
        _registered_tool_modules.add(func.__module__)
        timed = _register(func, annotations)
        _registered_tools[tool_name] = member_of
        if deprecated:
            _deprecated_tools[tool_name] = deprecated
        for old_name in SELECTION.aliases_for(tool_name):
            _register(_alias_of(func, old_name, SELECTION.renamed[old_name]), annotations)
            _registered_aliases.append(old_name)
            # Callable directly, so a runner says so (PR #1754 QA round 1).
            tool_search.HIDDEN.registered.add(old_name)
        return _registered_mark(timed)

    return decorator


def _registered_mark(func):
    """Mark what `tool()` returns, registered or not, so a deprecation decorator
    written above `@tool()` raises at import instead of doing nothing (#1209)."""
    setattr(func, deprecation.REGISTERED_MARK, True)
    return func


# Register all tools
from .tools import gmail as _gmail_tools  # noqa: E402
from .tools import register_all  # noqa: E402

register_all(tool)


def _register_tool_search() -> bool:
    """Register search_tools and the two runners when TOOL_SEARCH is `auto` and the
    selection hides a tool they can reach (#1750). Under `all` nothing is hidden, so
    they never register there."""
    if TOOL_SEARCH != tool_search.AUTO or not tool_search.HIDDEN.runnable():
        return False
    for func, annotations in tool_search.SEARCH_TOOLS:
        _register(func, annotations)
        tool_search.HIDDEN.registered.add(func.__name__)
    return True


TOOL_SEARCH_REGISTERED = _register_tool_search()


def _client_views() -> client_views.ClientViews | None:
    """The two views PER_CLIENT_DEFAULT gives connections (#1751), or None when
    ENABLED_TOOLS is set and every client sees the same list."""
    if not PER_CLIENT_DEFAULT:
        return None
    search = tool_search.SEARCH_TOOL_NAMES if TOOL_SEARCH_REGISTERED else ()
    return client_views.ClientViews.build(
        (t.name for t in mcp._tool_manager.list_tools()), _default_view_tools, search
    )


CLIENT_VIEWS = _client_views()
# Whatever ENABLED_TOOLS says: server://auth-status reports the client name (#1753).
mcp.middleware.append(client_views.ClientNameMiddleware())
if CLIENT_VIEWS is not None:
    # Logged through the always-on startup logger, which DEBUG_LEVEL doesn't gate.
    mcp.middleware.append(client_views.ClientViewMiddleware(CLIENT_VIEWS, _version_logger))
    # mcp's Mcp-Param header check on 2026-07-28 HTTP reads a tool's schema before
    # middleware runs. Without this lookup it reads the schema from a tools/list run
    # through serve_one, so through the middleware, and a tool outside the caller's
    # view has none, as an unregistered one has none (PR #1756 QA round 1).
    mcp._lowlevel_server.get_tool_input_schema = None


def _local_only_tools_named(selection: tool_groups.Selection, dropped) -> list[str]:
    """The tools LOCAL_FILE_ACCESS=off dropped that the operator asked for by name or
    through `local-files`. Through `all`, `default` or a service group they're just
    not part of the set, so there's nothing to warn about."""
    if tool_groups.LOCAL_FILES in selection.entries:
        return sorted(dropped)
    return sorted(name for name in dropped if selection.names(name))


def _log_selection_problems(selection: tool_groups.Selection) -> None:
    """Startup warnings for ENABLED_TOOLS entries that don't do what they say."""
    if unknown := selection.unknown_entries(_known_tools):
        logger.warning(
            "ENABLED_TOOLS: ignoring %s, which name%s no tool or tool group. "
            "Names are case-sensitive; see docs/tools.md for tool names.",
            ", ".join(unknown),
            "s" if len(unknown) == 1 else "",
        )
    for old_name in selection.old_names():
        renamed = selection.renamed[old_name]
        logger.warning(
            "ENABLED_TOOLS: %s was renamed %s; loading %s. The old name is removed in %s.",
            old_name,
            renamed.new,
            renamed.new,
            renamed.removed_in,
        )
    for name, deprecated in sorted(_deprecated_tools.items()):
        if selection.names(name):
            logger.warning(
                "ENABLED_TOOLS: %s is deprecated; use %s instead. It is removed in %s.",
                name,
                deprecated.use,
                deprecated.removed_in,
            )
    if _TOOL_SEARCH_PROBLEM:
        logger.warning(_TOOL_SEARCH_PROBLEM)
    if named := _local_only_tools_named(selection, _unregistered_local_only_tools):
        logger.warning(
            "LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: %s",
            ", ".join(named),
        )


_log_selection_problems(SELECTION)
# Runs before the lifespan (i.e. before auth), so Gmail's mailbox scope is only
# requested when ENABLED_TOOLS leaves at least one Gmail tool in (#790).
set_gmail_enabled(_gmail_tools.__name__ in _registered_tool_modules)
# Under PER_CLIENT_DEFAULT the line is set once for every client, whether it lists
# every tool or `default` plus the search tools, so it states no count (#1751).
PER_CLIENT_INSTRUCTIONS = (
    "Tools: which tools are listed depends on the client and on ENABLED_TOOLS. If a "
    "tool you need isn't listed and `search_tools` is available, use it to find and run "
    "the tool; otherwise set ENABLED_TOOLS (tool names, groups, or all) and restart."
)
# Read by each client at initialize, so it must be set before serving.
mcp._lowlevel_server.instructions = (
    PER_CLIENT_INSTRUCTIONS
    if PER_CLIENT_DEFAULT
    else SELECTION.describe(_registered_tools, len(_known_tools), len(_registered_aliases))
    + (tool_search.INSTRUCTIONS if TOOL_SEARCH_REGISTERED else "")
)


def _startup_tools_line(selection: tool_groups.Selection) -> str:
    """The startup log line: how many tools, from which entries, and how to get all."""
    if not selection.configured:
        # Unset always builds the per-client views (#1751). No client exists yet: each
        # connection's set is logged when it connects.
        assert CLIENT_VIEWS is not None, "an unset ENABLED_TOOLS builds the client views"
        line = (
            f"ENABLED_TOOLS is unset, so the tool set is chosen per client: every tool "
            f"({len(CLIENT_VIEWS.every_tool.tools)} of {len(_known_tools)}) for a client "
            f"that usually loads tools lazily ({', '.join(sorted(client_views.LAZY_LOADING_CLIENTS))}), "
            f"the default tool group for any other "
            f"({len(CLIENT_VIEWS.default.tools)} listed). Set ENABLED_TOOLS to give every "
            "client the same set."
        )
        if TOOL_SEARCH_REGISTERED:
            line += (
                f" The {len(tool_search.HIDDEN.tools)} tools outside the default group are "
                "reachable there through search_tools, run_read_tool and run_tool "
                "(TOOL_SEARCH=off turns them off)."
            )
        return line
    source = f"ENABLED_TOOLS={','.join(selection.entries)}"
    line = f"Registered {len(_registered_tools)} of {len(_known_tools)} tools"
    if _registered_aliases:
        line += f" plus {len(_registered_aliases)} deprecated aliases"
    line += f" from {source}."
    if not selection.selects_all:
        line += " Set ENABLED_TOOLS=all to register every tool."
    if TOOL_SEARCH_REGISTERED:
        line += (
            f" The {len(tool_search.HIDDEN.tools)} hidden tools are reachable through "
            "search_tools, run_read_tool and run_tool (TOOL_SEARCH=off turns them off)."
        )
    return line


def _tool_selection_status() -> dict:
    """ENABLED_TOOLS as server://auth-status reports it (#1364).

    With ENABLED_TOOLS unset, `registered_tools` is every tool the process registered,
    `hidden_tools` the ones hidden from the default view, and `per_client_views` what
    each view lists (#1751).

    `default_source` says where this connection's list came from (#1753): `explicit`
    (ENABLED_TOOLS set), `per_client_all` (a lazy-loading client, listing every tool)
    or `per_client_default` (any other client, or none). `client_name` is the
    `clientInfo.name` the reading request carries, or None. Only `per_client_default`
    gets `hint`, on how to reach the tools its list leaves out."""
    name = client_views.current_client_name()
    status: dict[str, Any] = {
        "entries": list(SELECTION.entries),
        "configured": SELECTION.configured,
        "default_source": "explicit",
        "client_name": name,
        "registered_tools": len(_registered_tools),
        "deprecated_aliases": sorted(_registered_aliases),
        "deprecated_tools": sorted(_deprecated_tools),
        "tool_search": TOOL_SEARCH,
        "tool_search_registered": TOOL_SEARCH_REGISTERED,
        "hidden_tools": len(tool_search.HIDDEN.tools),
    }
    if CLIENT_VIEWS is not None:
        status["per_client_views"] = {
            "lazy_loading_clients": sorted(client_views.LAZY_LOADING_CLIENTS),
            "every_tool": len(CLIENT_VIEWS.every_tool.tools),
            "default": len(CLIENT_VIEWS.default.tools),
        }
        if CLIENT_VIEWS.for_client(name).kind == client_views.EVERY_TOOL:
            status["default_source"] = "per_client_all"
        else:
            status["default_source"] = "per_client_default"
            status["hint"] = _default_view_hint(name)
    return status


def _default_view_hint(name: str | None) -> str:
    """Why this connection lists `default`, and how to reach the rest (#1753)."""
    who = f"Client {name!r} isn't" if name is not None else "This client sent no name, so it isn't"
    hint = (
        f"{who} on the lazy-loading list ({', '.join(sorted(client_views.LAZY_LOADING_CLIENTS))}), "
        f"so it lists the default tool group. Set ENABLED_TOOLS=all and restart to list "
        "every tool."
    )
    if TOOL_SEARCH_REGISTERED:
        hint += (
            " Until then, search_tools finds the others, and run_read_tool or run_tool runs them."
        )
    return hint


def _build_sa_limitations(*, adc: bool) -> list[dict]:
    """One entry per category, with the tools whose decorators name it (#517). With
    `adc`, the quota category's alternatives don't suggest switching to ADC, which the
    caller is already on (#506)."""
    limitations = []
    for category, text in _SA_LIMITATION_TEXT.items():
        alternatives = text["alternatives"]
        if adc and category == SA_NO_STORAGE:
            alternatives = _SA_STORAGE_ALTERNATIVES_ADC
        limitations.append(
            {
                "category": category,
                "tools": sorted(_sa_limited_tools[category]),
                "reason": text["reason"],
                "alternatives": alternatives,
            }
        )
    return limitations


# Built once, after register_all() has run every decorator: the tool lists are fixed
# for the process, so a resource read doesn't rebuild or re-flatten them (#517).
_SA_LIMITATIONS = _build_sa_limitations(adc=False)
_SA_LIMITATIONS_ADC = _build_sa_limitations(adc=True)
_SA_LIMITED_TOOLS = [t for lim in _SA_LIMITATIONS for t in lim["tools"]]


def _sa_limitations_for(auth_method: str) -> list[dict]:
    """The service-identity limitations for `auth_method`: on ADC, the quota
    category's `alternatives` don't say "switch to ADC" (issue #506)."""
    return _SA_LIMITATIONS_ADC if auth_method == "adc" else _SA_LIMITATIONS


def _local_file_access_status() -> dict:
    """The local-file policy as server://auth-status reports it (#796). `explicit`
    false with mode "full" means a defaulted stdio policy, which an HTTP request's
    tool call refuses anyway; this static resource can't see the reading request."""
    policy = local_files.POLICY
    return {
        "mode": policy.mode.value,
        "explicit": policy.explicit,
        "roots": [spelling for spelling, _ in policy.roots],
        "unregistered_tools": sorted(_unregistered_local_only_tools),
    }


def _auth_status_json(
    auth_method: str,
    is_service_account_identity: bool = False,
    gmail_unauthorized: str | None = None,
    oauth_unauthorized: str | None = None,
) -> str:
    """Return a JSON string describing the auth method and its Drive limitations.

    `oauth_unauthorized` is the context's `unauthorized_message`: set when the
    server started without any Google access because OAuth needs consent it couldn't
    ask for (#811). Every tool is limited then, reported as `"*"`.

    `gmail_unauthorized` is `auth.get_gmail_unauthorized_message()`: set when an
    OAuth token is missing only the Gmail scope, so the server started without Gmail
    (#790). Reported as its own limitation so a client can see it before calling a
    Gmail tool, not only from that tool's error.

    `is_service_account_identity` covers issue #506: `auth_method == "adc"` alone
    doesn't say whether `google.auth.default()` resolved to a real user or a
    service-account-backed credential (GCE/Cloud Run/GKE metadata identity, or
    `GOOGLE_APPLICATION_CREDENTIALS` pointed at a key file) — the latter has the
    exact same Drive limitations as `auth_method == "service_account"`, even though
    the auth *method* used to reach it was ADC. It's reported as passed, never
    re-derived from `auth_method` (#614): `auth_method == "service_account"` with it
    False is a contradiction (auth.py sets it from the credential itself), so that
    raises instead of being quietly corrected.
    """
    if auth_method == "service_account" and not is_service_account_identity:
        raise ValueError(
            "auth_method 'service_account' with is_service_account_identity False: "
            "a service account credential is always a service identity"
        )
    local_file_access = _local_file_access_status()
    tool_selection = _tool_selection_status()
    if oauth_unauthorized:
        return json.dumps(
            {
                "auth_method": auth_method,
                "is_service_account_identity": is_service_account_identity,
                "can_create_in_personal_drive": False,
                "local_file_access": local_file_access,
                "tool_selection": tool_selection,
                "limited_tools": ["*"],
                "limitations": [
                    {
                        "category": "oauth_not_authorized",
                        "tools": ["*"],
                        "reason": oauth_unauthorized,
                        # #873: the first tool call offers the consent URL itself.
                        "alternatives": "Call any tool to get a Google re-authorization "
                        f"link. {reauthorize_instructions(restart=False, lead='Or run')}",
                    }
                ],
            },
            indent=2,
        )
    if is_service_account_identity:
        return json.dumps(
            {
                "auth_method": auth_method,
                "is_service_account_identity": is_service_account_identity,
                "can_create_in_personal_drive": False,
                "local_file_access": local_file_access,
                "tool_selection": tool_selection,
                "limited_tools": _SA_LIMITED_TOOLS,
                "limitations": _sa_limitations_for(auth_method),
            },
            indent=2,
        )
    limitations = []
    if gmail_unauthorized:
        limitations.append(
            {
                "category": "gmail_not_authorized",
                "tools": sorted(_sa_limited_tools[SA_NO_MAILBOX]),
                "reason": gmail_unauthorized,
                "alternatives": f"{reauthorize_instructions()} Or leave the Gmail tools "
                "out of ENABLED_TOOLS.",
            }
        )
    return json.dumps(
        {
            "auth_method": auth_method,
            "is_service_account_identity": is_service_account_identity,
            "can_create_in_personal_drive": True,
            "local_file_access": local_file_access,
            "tool_selection": tool_selection,
            "limited_tools": [t for lim in limitations for t in lim["tools"]],
            "limitations": limitations,
        },
        indent=2,
    )


@mcp.resource("server://auth-status")
def get_auth_status() -> str:
    """
    Current authentication method and its Drive capability limitations.

    Returns a JSON summary of the active auth method and which tools are
    restricted. Useful for deciding which tools to attempt before calling them.
    `local_file_access` gives the LOCAL_FILE_ACCESS policy: its mode, whether it
    was set explicitly, the allowed directories in roots mode, and the local-only
    tools off mode kept out of a caller's reach. `tool_selection` gives the ENABLED_TOOLS
    entries in effect (`default` when it's unset), whether it was set, and how many
    tools (aliases aside) and which deprecated aliases are registered. It also says
    which client is reading (`client_name`) and where its tool list came from
    (`default_source`), with a `hint` when it lists only the default group.
    """
    # mcp v2 dropped get_context() with no replacement for a static (non-templated)
    # resource — Context injection isn't supported there at all (confirmed live
    # against mcp==2.0.0, issue #175). SpreadsheetContext is a process-wide singleton
    # set once by the lifespan, so get_lifespan_context() reads it directly.
    context = get_lifespan_context()
    return _auth_status_json(
        context.auth_method,
        context.is_service_account_identity,
        get_gmail_unauthorized_message(),
        context.unauthorized_message,
    )


@mcp.resource("spreadsheet://{spreadsheet_id}/info")
async def get_spreadsheet_info(spreadsheet_id: str, ctx: ToolContext) -> str:
    """
    Get basic information about a Google Spreadsheet.

    Args:
        spreadsheet_id: The ID of the spreadsheet

    Returns:
        JSON string with spreadsheet information
    """
    if unauthorized := _unauthorized_message(ctx):
        raise ResourceError(unauthorized)
    context = ctx.request_context.lifespan_context
    sheets_service = context.sheets_service

    try:
        spreadsheet = await execute_in_thread(
            sheets_service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute,
            sheets_service,
        )
    except Exception as e:
        # Same rule as _timed: mcp 2.3 withholds a non-ResourceError's text (#872).
        if (visible := _client_visible(e, ctx, ResourceError)) is None:
            raise
        raise visible[0] from e
    info = {
        "title": spreadsheet.get("properties", {}).get("title", "Unknown"),
        "sheets": [
            {
                "title": sheet["properties"]["title"],
                "sheetId": sheet["properties"]["sheetId"],
                "gridProperties": sheet["properties"].get("gridProperties", {}),
            }
            for sheet in spreadsheet.get("sheets", [])
        ],
    }

    return json.dumps(info, indent=2)


# Server options that take a value, so their value isn't mistaken for a subcommand.
_VALUE_OPTIONS = {"--include-tools", "--tool-search", "--transport"}


def _is_auth_command(argv: list[str]) -> bool:
    """Whether the positional `auth` subcommand appears anywhere in argv, so
    `mcp-gee-sweet --include-tools X auth` works as well as `auth --include-tools X`."""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in _VALUE_OPTIONS:
            i += 2
            continue
        if arg == "auth":
            return True
        i += 1
    return False


def _auth_main(argv: list[str]) -> int:
    """`mcp-gee-sweet auth` (#811). Strict about its flags: a typo like --no-browswer
    would otherwise silently open a browser. Tool registration has already run at
    import, so --include-tools / ENABLED_TOOLS narrow the scopes the same way they
    do for the server."""
    parser = argparse.ArgumentParser(
        prog="mcp-gee-sweet auth",
        description="Authorize OAuth access and save the token to TOKEN_PATH.",
        # An abbreviated --include-tools would pass here, but _configured_value
        # wouldn't read it, so the consent would ask for every scope.
        allow_abbrev=False,
    )
    parser.add_argument("auth")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="print the consent URL instead of opening a browser",
    )
    parser.add_argument(
        "--include-tools",
        help="comma-separated tools and tool groups the server will register; narrows the scopes",
    )
    # Accepted so a server's own launch line still works with `auth` added. It changes
    # no scope: the runners never reach a scope the selection didn't request.
    parser.add_argument("--tool-search", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    return run_auth_command(open_browser=not args.no_browser)


def _streamable_http_app() -> SingleResponseGuard:
    """Build the guarded streamable-http app (#917).

    A factory rather than a module-level app like SSE's, since streamable_http_app()
    installs the server's session manager. Also uvicorn's ``factory=True`` import
    target for ``--reload``.
    """
    return SingleResponseGuard(
        BearerAuth(mcp.streamable_http_app(host=_resolved_host), host=_resolved_host)
    )


def _serve_guarded(guarded_app: SingleResponseGuard) -> None:
    """Serve an HTTP transport's guarded app the way mcp's run_*_async() launches do.

    anyio.run on the plain asyncio loop, which #833's auth handoff was built and
    QA'd on; uvicorn.run() would pick uvloop whenever it's installed.
    """
    import anyio
    import uvicorn

    config = uvicorn.Config(
        guarded_app,
        host=_resolved_host,
        port=_resolved_port,
        log_level=mcp.settings.log_level.lower(),
    )
    anyio.run(uvicorn.Server(config).serve)


def main():
    if _is_auth_command(sys.argv[1:]):
        sys.exit(_auth_main(sys.argv[1:]))
    # Serving only: an invalid LOCAL_FILE_ACCESS setting still lets `auth` run (#796).
    local_files.exit_if_invalid()

    try:
        version = importlib.metadata.version("mcp-gee-sweet")
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    _version_logger.info("mcp-gee-sweet version %s", version)

    # Here, not at import or in the lifespan: this runs once per server, and `auth`
    # and the doc generator never reach it. An SSE lifespan runs per connection.
    # Always shown, like the version: which tools a server offers is basic
    # operational info, and the root logger's WARNING default would swallow INFO.
    _version_logger.info(_startup_tools_line(SELECTION))

    # The same parse the local-file policy made at import, so they agree (#796).
    transport = local_files.cli_transport(sys.argv)
    reload = "--reload" in sys.argv

    if transport not in ("stdio", "sse", "streamable-http"):
        sys.exit(
            f"mcp-gee-sweet: unknown --transport {transport!r} (use stdio, sse, or streamable-http)"
        )

    if transport != "stdio":
        # Before either launch below, and never at import, so stdio, `auth` and the
        # doc generator are unaffected.
        http_auth.check_startup(_resolved_host, transport)

    if reload and transport == "stdio":
        logger.warning(
            "--reload applies only to the sse and streamable-http transports; ignoring it"
        )

    if reload and transport != "stdio":
        import uvicorn

        # uvicorn's reloader needs an import string, so point it at the same guarded
        # app the non-reload path serves.
        if transport == "sse":
            target, factory = "mcp_gee_sweet.server:app", False
        else:
            target, factory = "mcp_gee_sweet.server:_streamable_http_app", True
        uvicorn.run(
            target,
            factory=factory,
            host=_resolved_host,
            port=_resolved_port,
            reload=True,
        )
    elif transport == "stdio":
        # stdout is the protocol channel and nobody is watching for a browser tab, so
        # a missing token degrades instead of running the consent flow (#811).
        set_interactive_consent(False)
        # A failed auth stops a stdio server outright (#790); other transports start
        # the connection without Google access instead (PR #867).
        set_raise_auth_failures(True)
        mcp.run(transport="stdio")
    elif transport == "sse":
        # mcp.run(transport="sse") would build a second, unguarded sse_app, so serve
        # the guarded module-level app instead (#868).
        _serve_guarded(app)
    else:
        # Same for mcp.run(transport="streamable-http"), whose own app leaves an open
        # GET /mcp stream unterminated at SIGTERM (#917).
        _serve_guarded(_streamable_http_app())
