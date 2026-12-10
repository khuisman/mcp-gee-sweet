import asyncio
import base64
import errno
import json
import logging
import math
import os
import socket
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
import wsgiref.simple_server
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import Any, NamedTuple

import google.auth
from google.auth import compute_engine, external_account, impersonated_credentials
from google.auth.exceptions import TransportError
from google.auth.transport.requests import Request
from google.oauth2 import gdch_credentials, service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
from mcp.server.mcpserver import Context, MCPServer

from .cache import (
    CalendarCache,
    DocContentCache,
    DriveFolderCache,
    SheetDataCache,
    SheetStructureCache,
)
from .http_transport import (  # noqa: F401 — re-exported for tool imports
    after_abandoned_calls,
    execute_in_thread,
    invalidating,
    is_rejection,
    thread_http,
)

logger = logging.getLogger(__name__)

BASE_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/drive.activity.readonly",
]
# gmail.modify alone covers everything tools/gmail.py does (read, compose, send,
# draft, label, trash — every Gmail operation except permanent deletion, which no
# tool uses), so the narrower gmail.readonly/gmail.send scopes #786 also requested
# were redundant (#790).
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
# Every scope any tool can need — what a server with a Gmail tool registered (the
# `default` group, or `all`) requests, and what `mcp-gee-sweet auth` authorizes then.
SCOPES = BASE_SCOPES + GMAIL_SCOPES

# Whether any Gmail tool is registered. server.py sets this once registration is done
# (set_gmail_enabled), before the lifespan runs; defaults to True to match the
# default of every tool being registered.
_gmail_enabled = True


def set_gmail_enabled(enabled: bool) -> None:
    global _gmail_enabled
    _gmail_enabled = enabled


def gmail_enabled() -> bool:
    """Whether a Gmail tool is registered, so Gmail's scope is requested (#790)."""
    return _gmail_enabled


# Set by _oauth_creds when the saved token is missing only Gmail scopes: the server
# still starts (Sheets/Drive/Calendar/Activity are unaffected) and every Gmail tool
# returns this message as its error instead of calling the API. A startup failure
# would be invisible to a stdio client, which drops stderr and just reports
# "Connection closed" (#790, PR #807 QA round 1).
_gmail_unauthorized_message: str | None = None


def get_gmail_unauthorized_message() -> str | None:
    return _gmail_unauthorized_message


# Whether _oauth_creds may run the interactive consent flow when there's no usable
# token. server.main() turns it off for stdio (#811): there the flow blocked startup
# with no timeout, and google-auth-oauthlib print()s its "Please visit this URL"
# prompt to stdout, which is the JSON-RPC channel, so the user never saw it.
_interactive_consent = True
_STDIO_NO_CONSENT_REASON = "this server can't ask for consent itself over the stdio transport"
# Why consent is off, for the error message. The lifespan also turns it off after a
# failed attempt: under SSE the lifespan runs once per connection, and an unattended
# server shouldn't print a fresh prompt and hold each new connection for the timeout.
_interactive_consent_off_reason = _STDIO_NO_CONSENT_REASON


# Whether an auth failure in the lifespan raises (stdio: the server exits, as #790
# chose) or starts that connection without Google access (every other transport).
# server.main() turns it on for stdio. Under SSE a raising lifespan can leave the
# server unable to shut down (python-sdk#3616), and the server keeps running anyway.
_raise_auth_failures = False


def set_raise_auth_failures(enabled: bool) -> None:
    global _raise_auth_failures
    _raise_auth_failures = enabled


def set_interactive_consent(allowed: bool, reason: str = _STDIO_NO_CONSENT_REASON) -> None:
    global _interactive_consent, _interactive_consent_off_reason
    _interactive_consent = allowed
    _interactive_consent_off_reason = reason


def _consent_timeout_seconds() -> int:
    raw = os.environ.get("OAUTH_CONSENT_TIMEOUT_SECONDS", "300")
    try:
        return max(1, int(raw))
    except ValueError:
        # Value deliberately not echoed: CodeQL flags logging an OAUTH_* env var as
        # clear-text logging of sensitive data (PR #828).
        logger.warning("Ignoring non-integer OAUTH_CONSENT_TIMEOUT_SECONDS; using 300")
        return 300


# How long the interactive flow waits for the browser callback before giving up.
_CONSENT_TIMEOUT_SECONDS = _consent_timeout_seconds()


def required_scopes() -> list[str]:
    """The scopes the registered tools actually need: Gmail's are requested only
    when a Gmail tool is registered, so an ENABLED_TOOLS filter that leaves Gmail
    out never asks for mailbox access (#790)."""
    return SCOPES if _gmail_enabled else BASE_SCOPES


class OAuthConsentRequiredError(RuntimeError):
    """There's no usable OAuth token, and the interactive consent flow can't run here
    (stdio transport) or didn't complete (#811).

    `disables_consent=False` when the server's own consent never ran, because a tool
    call's consent is pending (#873): degrading then mustn't turn consent off."""

    def __init__(self, message: str, *, disables_consent: bool = True):
        super().__init__(message)
        self.disables_consent = disables_consent


class _ConsentDeferred(Exception):
    """_oauth_creds(defer_consent=True) found no usable token and consent is allowed:
    the caller runs the consent itself, off the event loop (#833)."""

    def __init__(self, scopes: list[str]):
        super().__init__("OAuth consent needed")
        self.scopes = scopes


class _ConsentStopped(Exception):
    """The consent wait was stopped because nothing is waiting for it any more."""


class MissingOAuthScopesError(RuntimeError):
    """The saved OAuth token wasn't authorized for scopes the registered tools need.

    Raised instead of falling back to the interactive consent flow, which would
    open a browser unprompted (or hang a headless/stdio deployment) right after an
    upgrade that added a scope (#790). Deliberately not swallowed by the auth
    waterfall either: a token file on disk means OAuth is the intended method, so
    silently switching to a service account would hide the problem."""


CREDENTIALS_CONFIG = os.environ.get("CREDENTIALS_CONFIG")
TOKEN_PATH = os.environ.get("TOKEN_PATH", "token.json")
CREDENTIALS_PATH = os.environ.get("CREDENTIALS_PATH", "credentials.json")
SERVICE_ACCOUNT_PATH = os.environ.get("SERVICE_ACCOUNT_PATH", "service_account.json")
# Whether SERVICE_ACCOUNT_PATH was set on purpose, as opposed to the default: a
# missing key file then counts as a misconfiguration worth reporting (#811).
SERVICE_ACCOUNT_PATH_EXPLICIT = "SERVICE_ACCOUNT_PATH" in os.environ
DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID", "")
# When unset, auth falls through: OAuth → service_account → ADC.
# Explicit values pin to one method with no fallback: "oauth" | "service_account" | "adc"
AUTH_METHOD = os.environ.get("AUTH_METHOD")


@dataclass
class SpreadsheetContext:
    sheets_service: Any
    drive_service: Any
    docs_service: Any
    calendar_service: Any
    activity_service: Any
    gmail_service: Any
    folder_id: str | None = None
    auth_method: str = "unknown"  # "service_account" | "oauth" | "adc"
    # True whenever the resolved credential has no personal Drive identity —
    # always true for auth_method == "service_account", but also true for
    # auth_method == "adc" when google.auth.default() itself resolved to a
    # service-account-backed credential (see _is_service_account_credential).
    is_service_account_identity: bool = False
    # Set when this connection started without Google access because OAuth needs
    # consent it couldn't get (#811): every service is None, and server.py's tool
    # wrapper raises this message instead of running any tool. Per context, not
    # process-wide: under SSE each connection runs its own lifespan.
    unauthorized_message: str | None = None
    # Whether a tool call may re-authorize this connection over OAuth in place (#873):
    # an OAuth connection, or one degraded because OAuth needed consent.
    oauth_reauthorizable: bool = False
    # The OAuth credentials the services were built from, and which published
    # generation they are (see auth.publish_oauth_credentials).
    credentials: Any = None
    oauth_generation: int = 0
    # The mailbox's own addresses (primary + send-as aliases) and when they were
    # read (time.monotonic()), cached by gmail._own_addresses once fully resolved
    # (#802) and cleared by refresh_cache and by apply_oauth_credentials. Per connection, like the rest.
    gmail_own_addresses: tuple[frozenset[str], float] | None = None
    # The mailbox's primary address, lowercased, recorded by the same lookup and
    # cleared with it; decides whether a send flags outside-organization recipients
    # (#1081).
    gmail_primary_address: str | None = None
    # The Google identity the caches below are bound to (ensure_cache_principal), or
    # None while unbound: every cache read misses and no write lands, so one identity
    # never reads another's cached data (GHSA-8jqx-w7j8-6xwm).
    cache_principal: str | None = None
    cache: SheetStructureCache = field(default_factory=SheetStructureCache)
    sheet_data_cache: SheetDataCache = field(default_factory=SheetDataCache)
    drive_folder_cache: DriveFolderCache = field(default_factory=DriveFolderCache)
    doc_cache: DocContentCache = field(default_factory=DocContentCache)
    calendar_cache: CalendarCache = field(default_factory=CalendarCache)


# The type of the `ctx` mcp injects into a tool, and of every helper that takes one.
# The bare `Context` leaves the lifespan type unknown, so a type checker can't see
# `SpreadsheetContext`'s fields through `ctx.request_context.lifespan_context`.
# mcp's `find_context_parameter` still finds it: a parameterized pydantic generic is
# a real subclass of `Context`.
ToolContext = Context[SpreadsheetContext, Any]

# The default of an injected `ctx` parameter, typed `Any` so it satisfies
# `ToolContext`. mcp always passes `ctx`; the default only lets the parameter follow
# defaulted ones.
INJECTED: Any = None


def _is_service_account_credential(creds: Any) -> bool:
    """Whether `creds` is backed by a service-account identity (no personal Drive
    storage quota, no personal Drive identity) rather than a real user's own.

    True for the credentials `_service_account_creds()` returns, and — the case
    issue #506 is about — also true for an ADC-resolved credential
    (`google.auth.default()`) when ADC itself resolved to one of the
    non-user-identity credential classes `google.auth._default.py`'s own dispatch
    table can produce (confirmed against the installed `google-auth` package,
    PR #613 QA round 1 — the original version of this check only covered the
    first two and silently misclassified the rest the same way plain `"adc"` did
    before this fix existed):

    - `service_account.Credentials` — `GOOGLE_APPLICATION_CREDENTIALS` pointed at
      a key file, the same class the explicit `service_account` path uses.
    - `compute_engine.Credentials` — a GCE/Cloud Run/GKE attached metadata identity.
    - `external_account.Credentials` — Workload Identity Federation (AWS, a
      pluggable external process, or a file/URL-sourced identity pool; `aws`,
      `pluggable`, and `identity_pool` credentials all subclass this one base).
    - `impersonated_credentials.Credentials` — an impersonated service account,
      common in CI.
    - `gdch_credentials.ServiceAccountCredentials` — a GDCH service account.

    Deliberately excludes `external_account_authorized_user.Credentials`
    (Workforce Identity Federation): per its own module docstring it "usually
    access[es] resources on behalf of a user (resource owner)" — a real human
    authenticated through an external IdP, not a service identity — so it's
    treated the same as `google.oauth2.credentials.Credentials`, the class an ADC
    session backed by a real user (`gcloud auth application-default login`) or
    `_oauth_creds()`'s own OAuth flow resolves to.
    """
    return isinstance(
        creds,
        service_account.Credentials
        | compute_engine.Credentials
        | external_account.Credentials
        | impersonated_credentials.Credentials
        | gdch_credentials.ServiceAccountCredentials,
    )


def _missing_scopes_message(missing: list[str]) -> str:
    gmail_hint = (
        " The Gmail tools are what need them: to run without Gmail instead, leave "
        "the Gmail tools out of ENABLED_TOOLS / --include-tools."
        if any(s in GMAIL_SCOPES for s in missing)
        else ""
    )
    return (
        f'The OAuth token at "{TOKEN_PATH}" wasn\'t authorized for scope(s) the '
        f"enabled tools require: {', '.join(missing)}. {reauthorize_instructions()}"
        f"{gmail_hint}"
    )


def reauthorize_instructions(restart: bool = True, lead: str = "To authorize, run") -> str:
    """How to (re-)authorize: `mcp-gee-sweet auth`, run with the same settings as this
    server so it writes the token the server reads and requests the scopes its tools
    need. `restart=False` where a tool call picks the new token up by itself (#873):
    no usable token, or a refresh Google rejected. A missing scope still needs one."""
    after = (
        "then restart the server or reconnect to it."
        if restart
        else "then retry the call: the server picks up the new token without a restart."
    )
    return (
        f"{lead} `mcp-gee-sweet auth` in a terminal (`uvx mcp-gee-sweet auth` for a PyPI "
        f'install) with the same TOKEN_PATH ("{TOKEN_PATH}"), CREDENTIALS_PATH '
        f'("{CREDENTIALS_PATH}") and ENABLED_TOOLS as this server, {after}'
    )


def _missing_scopes_error(missing: list[str]) -> MissingOAuthScopesError:
    # Logged as well as raised: the traceback only reaches stderr, which stdio hosts
    # drop, so LOG_FILE (with DEBUG_LEVEL set) is where an operator can find why
    # startup failed.
    message = _missing_scopes_message(missing)
    logger.error("OAuth startup failed: %s", message)
    return MissingOAuthScopesError(message)


def _degrade_gmail(missing: list[str]) -> None:
    global _gmail_unauthorized_message
    _gmail_unauthorized_message = _missing_scopes_message(missing)
    logger.warning("Gmail tools disabled: %s", _gmail_unauthorized_message)


def _oauth_creds(*, defer_consent: bool = False, record_gmail: bool = True) -> Credentials:
    """Obtain OAuth credentials, refreshing or running the interactive flow as needed.

    With `defer_consent`, raises _ConsentDeferred instead of running the interactive
    flow here; the lifespan uses that to run it off the event loop (#833).

    `record_gmail=False` leaves the process-wide Gmail gate (_gmail_unauthorized_message)
    alone: a tool call's reload (#873) may not adopt what it loads, and one connection's
    reload mustn't re-gate Gmail for every other. publish_oauth_credentials sets the
    gate from the token that's actually adopted.

    The interactive flow only runs when there's no usable token at all. A token
    authorized for fewer scopes than the enabled tools need raises
    MissingOAuthScopesError instead (#790) — unless every missing scope is a Gmail
    one, in which case the server starts without Gmail and each Gmail tool reports
    the re-authorize instructions as its own error (see _gmail_unauthorized_message).
    The check reads the scopes saved in the token file itself, so the token is loaded
    with *those* scopes rather than required_scopes(): passing the required ones would
    both make has_scopes() trivially true and send ungranted scopes on refresh (Google
    answers that with `invalid_scope`, confirmed live)."""
    global _gmail_unauthorized_message
    if record_gmail:
        _gmail_unauthorized_message = None
    scopes = required_scopes()
    creds = None
    info = None
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH) as f:
            info = json.load(f)
        if info.get("scopes"):
            creds = Credentials.from_authorized_user_info(info)
            missing = [s for s in scopes if not creds.has_scopes([s])]
            if missing and all(s in GMAIL_SCOPES for s in missing):
                if record_gmail:
                    _degrade_gmail(missing)
            elif missing:
                raise _missing_scopes_error(missing)
        else:
            # No saved scope record to check against — keep the pre-#790 behavior.
            creds = Credentials.from_authorized_user_info(info, scopes)

    if creds and creds.expired and creds.refresh_token:
        try:
            logger.debug("Refreshing expired OAuth token...")
            creds.refresh(Request())
            _write_token(creds)
            logger.debug("Token refreshed successfully")
            return creds
        except TransportError as e:
            # Google unreachable (e.g. the network isn't up yet at login) says nothing
            # about the token itself. Keep it: google-auth refreshes an expired token
            # before its first API call, so this recovers without re-authorizing (#811).
            logger.warning(
                "Couldn't reach Google to refresh the OAuth token (%s); keeping it, "
                "it will refresh on first use",
                e,
            )
            return creds
        except Exception as e:
            # The saved scope record can overstate what was actually granted (e.g. a
            # hand-built token.json). Same clear failure as above, not a surprise
            # browser consent — and the same Gmail-only split: if the refresh
            # succeeds once the Gmail scopes are dropped, only Gmail was ungranted.
            if "invalid_scope" in str(e):
                creds = _refresh_without_gmail(
                    info, list(creds.scopes or scopes), record_gmail=record_gmail
                )
                if creds is None:
                    raise _missing_scopes_error(scopes) from e
                return creds
            logger.warning("Token refresh failed: %s — the token needs re-authorizing", e)
            creds = None

    if not creds or not creds.valid:
        _check_client_secrets()
        if not _interactive_consent:
            raise _consent_off_error()
        if defer_consent:
            raise _ConsentDeferred(scopes)
        creds = _run_server_consent(scopes, threading.Event())

    return creds


def _consent_off_error() -> OAuthConsentRequiredError:
    return OAuthConsentRequiredError(
        f'No usable OAuth token at "{TOKEN_PATH}", and '
        f"{_interactive_consent_off_reason}. {reauthorize_instructions(restart=False)}"
    )


async def _oauth_creds_async() -> Credentials:
    """_oauth_creds for the lifespan. Nothing here runs on the event loop (#833): the
    token load and refresh run on a daemon thread, and so does the consent wait, so
    other connections keep being served and SIGTERM still stops the server. Before,
    a consent wait (or a hanging token endpoint) blocked the loop."""
    successes = _consent_successes
    try:
        return await _load_token()
    except _ConsentDeferred as deferred:
        if _consent_successes == successes:
            return await _await_server_consent(deferred.scopes)
    # A consent succeeded while this load ran on its thread, so the load may have read
    # TOKEN_PATH just before the token was written. Read it again rather than start a
    # second consent (PR #867 QA round 4).
    try:
        return await _load_token()
    except _ConsentDeferred as deferred:
        return await _await_server_consent(deferred.scopes)


async def _load_token() -> Credentials:
    loading = _run_in_daemon_thread(
        asyncio.get_running_loop(), lambda: _oauth_creds(defer_consent=True), name="oauth-token"
    )
    return await _await_unless_shutdown(
        loading,
        f"No usable OAuth token yet: the server shut down while loading the token at "
        f'"{TOKEN_PATH}".',
    )


def _run_server_consent(
    scopes: list[str],
    stop: threading.Event,
    listener: "_ConsentListener | None" = None,
    on_url: Callable[[str], None] | None = None,
) -> Credentials:
    """The server's consent flow: prompt on stderr, bounded by OAUTH_CONSENT_TIMEOUT_SECONDS
    (#811), stoppable through `stop`. Every failure becomes OAuthConsentRequiredError.
    With `listener` (a consent a tool call offered, #873), it only waits on that
    listener: no browser, no prompt, since the client already showed the user the URL."""
    try:
        if listener is not None:
            creds = listener.wait(_CONSENT_TIMEOUT_SECONDS, stop)
        else:
            creds = _serve_consent(_new_flow(scopes), _CONSENT_TIMEOUT_SECONDS, stop, on_url)
        _write_token(creds)
    except _ConsentStopped:
        raise
    except WSGITimeoutError as e:
        raise OAuthConsentRequiredError(
            f'No usable OAuth token at "{TOKEN_PATH}", and the browser consent wasn\'t '
            f"completed within {_CONSENT_TIMEOUT_SECONDS}s. "
            f"{reauthorize_instructions(restart=False)}"
        ) from e
    except Exception as e:
        # Denied consent, a scope unticked on the granular-consent screen, a stray
        # request consuming the one callback, an unwritable TOKEN_PATH: all leave
        # the server exactly where a timeout does.
        raise OAuthConsentRequiredError(
            f'No usable OAuth token at "{TOKEN_PATH}", and the browser consent '
            f"failed ({type(e).__name__}: {e}). {reauthorize_instructions(restart=False)}"
        ) from e
    logger.debug("OAuth flow completed successfully")
    return creds


# Printed after the URL by `mcp-gee-sweet auth`, whose wait has no timeout.
_NO_BROWSER_NOTICE = (
    "Couldn't open a browser. Open the URL above in a browser on this machine, or press "
    "Ctrl-C to cancel."
)
_CONSENT_PROMPT = "Please visit this URL to authorize this application: {url}"


def _consent_page(title: str, heading: str, message: str) -> str:
    """The shared skeleton of the consent pages (#1564): self-contained HTML
    with no external assets, light and dark. Only the title, the heading and
    the sentence differ between them."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;
font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;
background:#f6f8fa;color:#1f2328}}
main{{max-width:36rem;margin:2rem;padding:2.5rem 3rem;text-align:center;
background:#ffffff;border:1px solid #d0d7de;border-radius:12px}}
h1{{font-size:1.3rem;margin:0 0 .75rem}}
p{{margin:0}}
@media (prefers-color-scheme:dark){{
body{{background:#0d1117;color:#e6edf3}}
main{{background:#161b22;border-color:#30363d}}}}
</style>
</head>
<body>
<main>
<h1>{heading}</h1>
<p>{message}</p>
</main>
</body>
</html>"""


class _ConsentPages(NamedTuple):
    """The two pages a consent callback can answer with."""

    success: str
    cancelled: str


def _consent_pages(next_step: str, retry_step: str) -> _ConsentPages:
    """The success and cancelled pages (#1513), with the sentences that tell the user
    where to go next. The tab that just granted access is the first page a new user
    sees, so its visible text names the server and says what to do next.

    The callback answers the browser before the token exchange runs, so the success
    page cannot claim the exchange's outcome: granular consent with a scope unticked,
    a state mismatch, a token-endpoint or network failure, or an unwritable TOKEN_PATH
    can all still fail after this page was shown, so it says only that the
    authorization was received (#1564). The cancelled page answers a callback that
    carries an error or no authorization code, so a declined consent does not read as
    granted; it's worded for every callback that reaches it (#1597): a declined
    consent, a callback with no code, and one that carries a code and an error
    together. Both titles share one form, "mcp-gee-sweet: <heading>" (#1597)."""
    return _ConsentPages(
        success=_consent_page(
            "mcp-gee-sweet: authorization received",
            "Authorization received",
            f"mcp-gee-sweet received your authorization. You may close this window and {next_step}",
        ),
        cancelled=_consent_page(
            "mcp-gee-sweet: consent not completed",
            "Consent not completed",
            "The consent was declined or didn't finish, so mcp-gee-sweet did not get "
            f"access. You may close this window and {retry_step}",
        ),
    )


# The server's own consent: the user is in an MCP client.
_SERVER_PAGES = _consent_pages(
    next_step="go back to your MCP client.",
    retry_step="retry the consent from your MCP client.",
)
# `mcp-gee-sweet auth` (#1642): the user is in a terminal, where the command prints how
# the exchange went.
_TERMINAL_PAGES = _consent_pages(
    next_step="go back to the terminal, where mcp-gee-sweet prints the result.",
    retry_step="run the command again from your terminal.",
)
# How often the callback server's wait checks the deadline and the stop flag.
_CONSENT_POLL_SECONDS = 0.5
# How many ports the callback server tries when one is taken on ::1.
_BIND_ATTEMPTS = 5


class _CallbackApp:
    """Records the first request to the callback server. A stray request ends the wait
    too, as it does with google-auth-oauthlib's own server (its state won't match)."""

    def __init__(self, pages: _ConsentPages = _SERVER_PAGES):
        self.pages = pages
        # The first request's query string, "" when it had none; None until one arrives.
        self.query: str | None = None
        # Whether that request got the success page. The wait exchanges the code
        # only then, so the page and the outcome always agree (#1597).
        self.authorized = False

    def __call__(self, environ, start_response):
        # Only the query is kept: the exchange's URL is built from the flow's own
        # redirect_uri (_callback_response), so the request's Host header plays no
        # part in it (#1597).
        self.query = environ.get("QUERY_STRING", "")
        # A callback that carries an error (a declined consent) or no code at all
        # must not read as authorized: it gets the cancelled page (#1513 review).
        # The query is recorded either way, so a stray request still ends the wait.
        # keep_blank_values, so an empty `error=` still counts as an error and an
        # empty `code=` as no code (#1597).
        params = urllib.parse.parse_qs(self.query, keep_blank_values=True)
        self.authorized = any(params.get("code", [])) and "error" not in params
        page = self.pages.success if self.authorized else self.pages.cancelled
        # text/html, so the styled page renders (#1513).
        start_response("200 OK", [("Content-type", "text/html; charset=utf-8")])
        return [page.encode()]


class ConsentNotCompletedError(Exception):
    """The consent callback got the cancelled page, so its code wasn't exchanged."""


def _cancelled_callback_error(query: str) -> ConsentNotCompletedError:
    """The error for a callback that got the cancelled page, raised instead of the
    exchange (#1597). oauthlib parses the callback with blank values dropped, so
    `?code=<code>&error=` would have been exchanged behind a page saying no access
    was granted. The message names what the callback carried."""
    params = dict(urllib.parse.parse_qsl(query, keep_blank_values=True))
    if params.get("error"):
        reason = f"error={params['error']}"
    elif "error" in params:
        reason = "an empty error parameter"
    else:
        reason = "no authorization code"
    return ConsentNotCompletedError(
        f"the consent was declined or didn't finish (the callback carried {reason})"
    )


def _callback_response(redirect_uri: str, query: str) -> str:
    """The authorization response the token exchange reads: the flow's own
    redirect_uri, as https (oauthlib rejects an http:// one; the library makes the
    same swap for its localhost callback), plus the callback's query. Never built
    from the request's Host header, which wsgiref's request_uri copies: a malformed
    one ("[x") made fetch_token raise ValueError (Invalid IPv6 URL) after the
    browser was told the authorization was received (#1597). The path is always
    redirect_uri's: a callback server answers the first request whatever its path."""
    redirect = redirect_uri.replace("http", "https", 1)
    return f"{redirect}?{query}" if query else redirect


class _CallbackHandler(wsgiref.simple_server.WSGIRequestHandler):
    # A connection that sends nothing (a browser preconnect, a port scanner) would
    # otherwise block handle_request() in readline() until the client hung up, and
    # the deadline and stop checks between requests would never run (PR #867 QA).
    timeout = 5

    def log_message(self, format, *args):
        # Not logged at all: the request line carries the authorization code.
        pass


class _CallbackServer(wsgiref.simple_server.WSGIServer):
    # As in google-auth-oauthlib: on Windows, SO_REUSEADDR alone would let another
    # process bind the same port and receive the authorization code.
    allow_reuse_address = False
    # Class-level: server_close runs on a failed bind, inside __init__.
    _ipv6_socket: socket.socket | None = None

    @staticmethod
    def _set_exclusive(sock: socket.socket) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)

    def server_bind(self):
        self._set_exclusive(self.socket)
        super().server_bind()
        self._reserve_ipv6_loopback(self.server_address[1])

    def _reserve_ipv6_loopback(self, port: int) -> None:
        """Hold ::1:`port` for the wait, as google-auth-oauthlib's own server does: the
        redirect URI says "localhost", which a browser tries on ::1 first, so another
        process listening there would receive the authorization code. Raises EADDRINUSE
        if one already holds it. Bound but never listening, so the browser falls back
        to 127.0.0.1: refused at once on Linux and Windows, and on macOS, which drops
        the connection attempt, after the browser's own fallback delay (under a second)."""
        try:
            sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        except (AttributeError, OSError):
            return  # no IPv6 here, so nothing can listen on ::1
        # A connection test too: on Windows the bind succeeds beside a [::] listener.
        if self._ipv6_listener_present(port):
            sock.close()
            raise OSError(errno.EADDRINUSE, f"Port {port} is in use on ::1")
        try:
            self._set_exclusive(sock)
            sock.bind(("::1", port))
        except OSError as e:
            sock.close()
            if e.errno == errno.EADDRINUSE:
                raise
            return  # no ::1 address on this machine
        self._ipv6_socket = sock

    @staticmethod
    def _ipv6_listener_present(port: int) -> bool:
        try:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
                probe.settimeout(0.1)
                return probe.connect_ex(("::1", port)) == 0
        except OSError:
            return False

    def server_close(self):
        if self._ipv6_socket is not None:
            self._ipv6_socket.close()
            self._ipv6_socket = None
        super().server_close()

    def handle_error(self, request, client_address):
        # socketserver's default prints a traceback to stderr. A silent connection
        # timing out is expected, and nothing here is worth a traceback.
        logger.debug("Consent callback: dropped a connection", exc_info=True)


class _ConsentListener:
    """The consent's local callback server, bound, with the authorization URL that
    redirects to it. Split from the wait so a tool call can hand the URL to the client
    before anything blocks (#873)."""

    def __init__(self, flow: InstalledAppFlow, pages: _ConsentPages = _SERVER_PAGES):
        self.flow = flow
        self.app = _CallbackApp(pages)
        self.server = self._bind()
        try:
            flow.redirect_uri = f"http://localhost:{self.server.server_port}/"
            self.auth_url, _ = flow.authorization_url()
        except BaseException:
            self.server.server_close()
            raise

    def _bind(self) -> wsgiref.simple_server.WSGIServer:
        # The OS picks a free port on 127.0.0.1, which another process may hold on ::1:
        # take another one then, rather than fail the consent.
        for attempt in range(_BIND_ATTEMPTS):
            try:
                return wsgiref.simple_server.make_server(
                    "localhost",
                    0,
                    self.app,
                    server_class=_CallbackServer,
                    handler_class=_CallbackHandler,
                )
            except OSError as e:
                if e.errno != errno.EADDRINUSE or attempt == _BIND_ATTEMPTS - 1:
                    raise
        raise AssertionError("unreachable")

    def wait(self, timeout_seconds: float, stop: threading.Event) -> Credentials:
        """Wait for the callback and exchange its code. Always closes the server.
        `timeout_seconds` may be math.inf."""
        try:
            self.server.timeout = _CONSENT_POLL_SECONDS
            deadline = time.monotonic() + timeout_seconds
            while self.app.query is None:
                if stop.is_set():
                    raise _ConsentStopped()
                if time.monotonic() >= deadline:
                    raise WSGITimeoutError(
                        "Timed out waiting for response from authorization server"
                    )
                self.server.handle_request()
            # The cancelled page told the browser no access was granted, so the
            # code isn't exchanged, whatever oauthlib would make of the query (#1597).
            if not self.app.authorized:
                raise _cancelled_callback_error(self.app.query)
            self.flow.fetch_token(
                authorization_response=_callback_response(
                    str(self.flow.redirect_uri), self.app.query
                )
            )
        finally:
            self.server.server_close()
        # A flow built from an OAuth client file (_new_flow) yields user credentials;
        # only an external_account_authorized_user config yields the other type.
        return self.flow.credentials  # pyright: ignore[reportReturnType]

    def close(self) -> None:
        self.server.server_close()


def _serve_consent(
    flow: InstalledAppFlow,
    timeout_seconds: float,
    stop: threading.Event,
    on_url: Callable[[str], None] | None = None,
    *,
    terminal: bool = False,
    open_browser: bool = True,
    prompt: str = _CONSENT_PROMPT,
) -> Credentials:
    """InstalledAppFlow.run_local_server, but stoppable from another thread, with its
    prompt written to stderr instead of print()ed to stdout, and with an HTML page for
    the callback (the library answers text/plain). The library's wait is one blocking
    handle_request() for the whole timeout, and its prompt could only be moved with
    redirect_stdout, which swaps sys.stdout for every thread (#833).
    `on_url` gets the authorization URL as soon as it exists, so a tool call arriving
    during this consent can offer the same URL (#873).
    `terminal` is `mcp-gee-sweet auth`'s consent (run_consent_flow, #1642): the prompt
    goes to stdout, and the pages send the user back to the terminal. Never set it from
    the server, whose stdout is the JSON-RPC channel under stdio."""
    listener = _ConsentListener(flow, _TERMINAL_PAGES if terminal else _SERVER_PAGES)
    try:
        if on_url is not None:
            on_url(listener.auth_url)
        opened = True
        if open_browser:
            try:
                opened = webbrowser.get().open(listener.auth_url, new=1, autoraise=True)
            except webbrowser.Error:
                opened = False
        out = sys.stdout if terminal else sys.stderr
        print(prompt.format(url=listener.auth_url), file=out, flush=True)
        if not opened:
            logger.debug("No browser to open for the consent; the URL is printed")
            if terminal:
                print(_NO_BROWSER_NOTICE, file=sys.stderr, flush=True)
    except BaseException:
        listener.close()
        raise
    return listener.wait(timeout_seconds, stop)


def _run_in_daemon_thread(
    loop: asyncio.AbstractEventLoop,
    fn: Callable[[], Any],
    name: str,
    on_settle: Callable[[BaseException | None], None] | None = None,
) -> asyncio.Future:
    """Run `fn` on a daemon thread and return a future for its result. A daemon
    thread, not asyncio.to_thread: interpreter shutdown joins the default executor's
    threads, so a call still waiting there would just move the hang to shutdown.
    `on_settle` runs on the loop just before the future settles."""
    future = loop.create_future()
    # Retrieve the outcome even if every awaiter gave up, so an exception settling
    # later isn't logged as never retrieved.
    future.add_done_callback(lambda f: f.cancelled() or f.exception())

    def settle(result: Any, error: BaseException | None) -> None:
        if on_settle is not None:
            on_settle(error)
        if future.done():
            return
        if error is None:
            future.set_result(result)
        else:
            future.set_exception(error)

    def run() -> None:
        try:
            result, error = fn(), None
        except BaseException as e:
            result, error = None, e
        # RuntimeError: the loop already closed, because the server shut down.
        with suppress(RuntimeError):
            loop.call_soon_threadsafe(settle, result, error)

    threading.Thread(target=run, name=name, daemon=True).start()
    return future


async def _await_unless_shutdown(future: asyncio.Future, shutdown_message: str) -> Any:
    """Await `future`, but give up with OAuthConsentRequiredError(`shutdown_message`)
    once the server starts shutting down. Uvicorn waits for open connections before
    exiting, and this one can't finish until its lifespan does, so without this,
    SIGTERM waits for whatever the thread is waiting on. The future itself isn't
    cancelled (a shared consent may have other waiters)."""
    waiter = asyncio.shield(future)
    try:
        while True:
            done, _ = await asyncio.wait({waiter}, timeout=_CONSENT_POLL_SECONDS)
            if done:
                return waiter.result()
            if _server_shutting_down():
                raise OAuthConsentRequiredError(shutdown_message)
    finally:
        waiter.cancel()  # no-op once done; otherwise detaches this waiter


class _ConsentAttempt:
    """One consent flow running on a daemon thread, awaited by every connection
    that needs it.

    Started either by a connection's lifespan (opens a browser, prompts on stderr) or
    by a tool call offering re-authorization (`listener` given, #873). A tool call
    doesn't wait for its attempt: the call ends with the URL, and the attempt runs to
    its timeout no matter who else joins or leaves."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        scopes: list[str],
        listener: _ConsentListener | None = None,
    ):
        self.stop = threading.Event()
        self.waiters = 0
        self.user_started = listener is not None
        # Whether a tool call has handed this attempt's URL to a client. Such an attempt
        # runs to its deadline even when every lifespan waiting on it leaves (#873).
        self.offered = self.user_started
        # Set from the consent thread once the lifespan's own listener exists, along
        # with the deadline its wait counts down to (time.monotonic()).
        self.auth_url: str | None = None
        self.deadline: float | None = None
        if listener is not None:
            self._set_auth_url(listener.auth_url)
        self.elicitation_id = uuid.uuid4().hex
        # (session, elicitation_id) pairs to tell when the consent completes.
        self.notify_sessions: list[Any] = []
        # This attempt and any tool-call attempt it replaced while that one was still
        # listening. Shared list: whichever completes tells every member's clients.
        self.group: list[_ConsentAttempt] = [self]
        self.future = _run_in_daemon_thread(
            loop,
            lambda: _run_server_consent(scopes, self.stop, listener, self._set_auth_url),
            name="oauth-consent",
            on_settle=self._on_settle,
        )
        self.future.add_done_callback(self._on_done)

    def _set_auth_url(self, url: str) -> None:
        # Both waits start right after the URL exists, with _CONSENT_TIMEOUT_SECONDS.
        self.deadline = time.monotonic() + _CONSENT_TIMEOUT_SECONDS
        self.auth_url = url

    def remaining_seconds(self) -> int:
        """How long the link still works, for the offer's text (#873)."""
        if self.deadline is None:
            return _CONSENT_TIMEOUT_SECONDS
        return max(0, int(self.deadline - time.monotonic()))

    def notify_on_completion(self, session: Any) -> None:
        if session is not None and all(s is not session for s in self.notify_sessions):
            self.notify_sessions.append(session)

    def join_group_of(self, replaced: "_ConsentAttempt") -> None:
        """Share `replaced`'s group: it keeps listening to its own deadline, and a
        consent through either link notifies both attempts' clients (PR #925 QA
        round 2)."""
        self.group = replaced.group
        self.group.append(self)

    def _on_done(self, future: asyncio.Future) -> None:
        if future.cancelled() or future.exception() is not None:
            self.group.remove(self)
            return
        # Every connection on this process adopts the new token on its next call.
        publish_oauth_credentials(future.result())
        for attempt in self.group:
            for session in attempt.notify_sessions:
                task = asyncio.ensure_future(_send_elicit_complete(session, attempt.elicitation_id))
                # Held until done: the loop keeps only a weak reference to a task.
                _notify_tasks.add(task)
                task.add_done_callback(_notify_tasks.discard)
            attempt.notify_sessions.clear()
        self.group.remove(self)

    def usable_on(self, loop: asyncio.AbstractEventLoop) -> bool:
        return not self.future.done() and not self.stop.is_set() and self.future.get_loop() is loop

    def _on_settle(self, error: BaseException | None) -> None:
        # A failed attempt turns off consent here, on the loop, before any waiter
        # sees the failure: not later in the lifespan, which a waterfall fallback
        # skips, and which a connection opening in between would race (PR #867 QA).
        # A stopped attempt (every waiter gave up) isn't a failure.
        # A success is counted here too, so a connection whose token load raced it
        # reads the saved token instead of starting another consent.
        # A failed tool-call attempt leaves the lifespan's consent alone: the user
        # started it, and the next failing call just offers a fresh URL (#873).
        global _consent_successes
        if error is None:
            _consent_successes += 1
        elif not isinstance(error, _ConsentStopped) and not self.user_started:
            _disable_consent_after_failure()


# How many consent attempts have succeeded in this process. Read and bumped on the loop.
_consent_successes = 0

# In-flight elicitation/complete notifications (see _ConsentAttempt._on_done).
_notify_tasks: set[asyncio.Task] = set()

# Process-wide on purpose: one consent wait (one prompt, one callback port) is shared
# by every connection that arrives while it runs, rather than one per connection.
_consent_attempt: _ConsentAttempt | None = None


def _server_shutting_down() -> bool:
    """Whether uvicorn got SIGTERM/SIGINT. sse_starlette's AppStatus flag is set from
    uvicorn's exit handler; it's how SSE streams learn to close, and the only shutdown
    signal code inside a connection's lifespan can see."""
    try:
        from sse_starlette.sse import AppStatus
    except ImportError:
        return False
    return bool(AppStatus.should_exit)


async def _await_server_consent(scopes: list[str]) -> Credentials:
    global _consent_attempt
    loop = asyncio.get_running_loop()
    attempt = _consent_attempt
    if attempt is not None and attempt.usable_on(loop) and attempt.user_started:
        # A tool call's consent (#873): its link went to that call's client, nothing
        # is printed here, and its outcome isn't the server's own consent failing. So
        # don't wait on it: start without access, and this connection's first tool
        # call offers the same link. Nor turn consent off (QA round 1 of PR #925).
        raise OAuthConsentRequiredError(
            f'No usable OAuth token at "{TOKEN_PATH}", and a re-authorization link a '
            "tool call offered is still open: call any tool to get it. "
            f"{reauthorize_instructions(restart=False, lead='Or run')}",
            disables_consent=False,
        )
    if attempt is None or not attempt.usable_on(loop):
        # Checked again here, on the loop: the token load that decided consent was
        # needed ran on a thread, and an attempt may have failed (turning consent
        # off) since. Without this, that caller would start a second consent.
        if not _interactive_consent:
            raise _consent_off_error()
        attempt = _consent_attempt = _ConsentAttempt(loop, scopes)
    attempt.waiters += 1
    try:
        return await _await_unless_shutdown(
            attempt.future,
            f'No usable OAuth token at "{TOKEN_PATH}", and the server shut down '
            f"before the browser consent completed. {reauthorize_instructions(restart=False)}",
        )
    finally:
        attempt.waiters -= 1
        if attempt.waiters == 0 and not attempt.future.done() and not attempt.offered:
            # Every connection waiting on it gave up (shutdown, or cancelled):
            # stop the wait now so its callback port closes, instead of at the timeout.
            # Not once a tool call offered its URL: the user may be on the consent page.
            attempt.stop.set()


async def start_user_consent() -> _ConsentAttempt:
    """The consent a tool call offers the user (#873): the pending attempt if there is
    one, so every failing call gets the same URL and one callback port serves them all,
    else a new one. A nearly expired tool-call attempt is replaced but keeps listening
    until its own deadline, so up to two ports overlap briefly. Never opens a browser. Raises if the consent can't start
    (no client secrets, an unwritable TOKEN_PATH).

    Not gated on `_interactive_consent`: that keeps the *server* from starting a consent
    on its own (stdio's stdout, an unattended SSE server). Here the user asked for it,
    from the client, over any transport."""
    global _consent_attempt
    loop = asyncio.get_running_loop()
    if (attempt := _joinable_attempt(loop)) is not None:
        return attempt
    scopes = required_scopes()
    # Off the loop, like the rest of the auth code: reads the client secrets file and
    # binds the callback port.
    building = _run_in_daemon_thread(
        loop, lambda: _ConsentListener(_new_flow(scopes)), name="oauth-consent-listener"
    )
    try:
        listener = await asyncio.shield(building)
    except asyncio.CancelledError:
        # The call was cancelled mid-build: close the listener once it's bound rather
        # than leave its port open until garbage collection. A done callback, not an
        # await in cleanup, so a cancel scope's re-delivered cancellation can't skip it.
        building.add_done_callback(
            lambda f: f.cancelled() or f.exception() is not None or f.result().close()
        )
        raise
    if (attempt := _joinable_attempt(loop)) is not None:
        # Another call started one while this listener was being built.
        listener.close()
        return attempt
    replaced = _consent_attempt
    _consent_attempt = _ConsentAttempt(loop, scopes, listener)
    if replaced is not None and replaced.user_started and replaced.usable_on(loop):
        # The nearly expired one _joinable_attempt passed over. Not stopped: a client
        # holds its link and was told it works until its deadline, so both listen
        # until then, for at most _min_offer_seconds() (PR #925 QA round 2).
        _consent_attempt.join_group_of(replaced)
    return _consent_attempt


def _min_offer_seconds() -> int:
    # Below this, a tool call's own pending link is too close to expiring to hand out.
    return min(60, _CONSENT_TIMEOUT_SECONDS // 2)


def _joinable_attempt(loop: asyncio.AbstractEventLoop) -> _ConsentAttempt | None:
    """The pending attempt a tool call should offer, marked as offered, or None to
    start a new one. A lifespan's attempt is offered whatever its time left (a second
    listener would break the one-port rule while it runs), with that time in the
    offer's text. A tool call's own nearly expired one is replaced instead."""
    attempt = _consent_attempt
    if attempt is None or not attempt.usable_on(loop):
        return None
    if attempt.user_started and attempt.remaining_seconds() < _min_offer_seconds():
        return None
    attempt.offered = True
    return attempt


async def _send_elicit_complete(session: Any, elicitation_id: str) -> None:
    """Tell a client that offered the URL that the consent finished, so it can retry
    the call. Best effort: a connection that has gone, or a transport with no channel
    for server-initiated messages, just doesn't hear about it."""
    try:
        await session.send_elicit_complete(elicitation_id)
    except Exception as e:
        logger.debug("Couldn't send elicitation/complete (%s: %s)", type(e).__name__, e)


async def load_saved_token() -> Credentials | None:
    """The token at TOKEN_PATH, refreshed if needed, or None if it isn't usable (#873).
    Picks up a token another process wrote, e.g. `mcp-gee-sweet auth` run in a terminal,
    without a restart. Never starts a consent."""
    loading = _run_in_daemon_thread(
        asyncio.get_running_loop(),
        lambda: _oauth_creds(defer_consent=True, record_gmail=False),
        name="oauth-token-reload",
    )
    try:
        return await _await_unless_shutdown(loading, "The server is shutting down.")
    except (_ConsentDeferred, OAuthConsentRequiredError, MissingOAuthScopesError):
        return None
    except Exception as e:
        logger.debug("Couldn't reload the OAuth token (%s: %s)", type(e).__name__, e)
        return None


# The newest OAuth credentials this process obtained after startup, and how many times
# that has happened. Process-wide on purpose: there's one TOKEN_PATH, so every
# connection's OAuth context should use the newest token. Each context records the
# generation it was built from and adopts a newer one on its next tool call (#873).
_oauth_generation = 0
_oauth_latest_creds: Credentials | None = None


def publish_oauth_credentials(creds: Credentials) -> None:
    global _oauth_generation, _oauth_latest_creds, _gmail_unauthorized_message
    _oauth_latest_creds = creds
    _oauth_generation += 1
    # The Gmail gate follows the token actually adopted: the reload that found it
    # doesn't touch the gate (record_gmail=False), and _oauth_creds already rejected a
    # token missing a base scope.
    missing = [s for s in required_scopes() if not creds.has_scopes([s])]
    if not missing:
        _gmail_unauthorized_message = None
    elif all(s in GMAIL_SCOPES for s in missing):
        _degrade_gmail(missing)


def adopt_published_credentials(context: SpreadsheetContext) -> bool:
    """Rebuild `context`'s services from the newest published OAuth token, if it's
    newer than the one the context has. True if it adopted one."""
    if not context.oauth_reauthorizable or context.oauth_generation >= _oauth_generation:
        return False
    # The generation check above means a publish has happened, which set the creds.
    apply_oauth_credentials(context, _oauth_latest_creds, _oauth_generation)  # pyright: ignore[reportArgumentType]
    return True


def apply_oauth_credentials(context: SpreadsheetContext, creds: Credentials, generation: int):
    """Swap `context` onto `creds` in place, so the connection recovers without a restart
    or reconnect. The new token may be a different account, so the caches are swapped
    for unbound ones (the next call's ensure_cache_principal binds them; the same
    account gets its cached entries back) and the mailbox's own addresses are
    cleared."""
    services = _build_services(creds)
    context.sheets_service = services["sheets"]
    context.drive_service = services["drive"]
    context.docs_service = services["docs"]
    context.calendar_service = services["calendar"]
    context.activity_service = services["driveactivity"]
    context.gmail_service = services["gmail"]
    context.credentials = creds
    context.auth_method = "oauth"
    context.is_service_account_identity = False
    context.unauthorized_message = None
    context.oauth_generation = generation
    context.gmail_own_addresses = None
    context.gmail_primary_address = None
    _bind_caches(context, None)
    logger.info("OAuth credentials reloaded; this connection is authorized again")


_CACHE_FIELDS = {
    "cache": SheetStructureCache,
    "sheet_data_cache": SheetDataCache,
    "drive_folder_cache": DriveFolderCache,
    "doc_cache": DocContentCache,
    "calendar_cache": CalendarCache,
}


def _bind_caches(context: SpreadsheetContext, principal: str | None) -> None:
    """Replace all five caches with new instances bound to `principal` (None: unbound).
    Never mutates the old ones: a fetch in flight holds one, and must store under the
    principal it was fetched as. Each replacement keeps the old one's TTL
    (set_cache_ttl) and shares its invalidation record, so an invalidation on the new
    instance still stops the old one's in-flight store (#698). The old one isn't
    closed here, since that fetch may still use it; it closes its connection when
    it's garbage-collected (`_BaseCache.__del__`)."""
    for name, cls in _CACHE_FIELDS.items():
        old = getattr(context, name)
        setattr(
            context,
            name,
            cls(ttl=old.get_ttl(), principal=principal, invalidations=old.invalidations),
        )
    context.cache_principal = principal


async def _resolve_cache_principal(context: SpreadsheetContext, in_lifespan: bool) -> str | None:
    """The identity to key this context's cache entries by: `drive:<permissionId>`
    from Drive's about(), for any auth method, else a service account's
    `sa:<email>`, else None. Never derived from a refresh token, which changes
    when the same account re-consents."""
    drive = context.drive_service
    if drive is not None:
        try:
            request = drive.about().get(fields="user(permissionId)")
            if in_lifespan:
                # Lifespan rule (#833): nothing in the auth phase waits on the loop
                # without watching for shutdown.
                future = _run_in_daemon_thread(
                    asyncio.get_running_loop(),
                    lambda: request.execute(http=thread_http(drive)),
                    "mcp-gee-sweet-cache-principal",
                )
                about = await _await_unless_shutdown(future, "Server is shutting down")
            else:
                about = await execute_in_thread(request.execute, drive)
            permission_id = (about.get("user") or {}).get("permissionId")
            if isinstance(permission_id, str) and permission_id:
                return f"drive:{permission_id}"
        except Exception as e:
            logger.debug(
                "Couldn't read the Drive identity for the cache (%s: %s)", type(e).__name__, e
            )
    email = getattr(context.credentials, "service_account_email", None)
    # Compute Engine credentials report "default" until their first refresh.
    if isinstance(email, str) and email and email != "default":
        return f"sa:{email}"
    return None


async def ensure_cache_principal(context: SpreadsheetContext, in_lifespan: bool = False) -> None:
    """Bind `context`'s caches to its Google identity if they aren't bound yet.
    Best-effort: if the identity can't be read, the caches stay unbound (no cache
    hits, nothing stored) and the next call tries again. Never raises."""
    if context.cache_principal is not None or context.unauthorized_message is not None:
        return
    credentials = context.credentials
    try:
        principal = await _resolve_cache_principal(context, in_lifespan)
    except Exception as e:
        logger.debug("Couldn't resolve the cache identity (%s: %s)", type(e).__name__, e)
        return
    # While this waited, another call may have bound the caches, or a re-authorization
    # (apply_oauth_credentials) swapped in another account's token: then this identity
    # is the old token's, not the context's.
    if principal is None or context.cache_principal is not None:
        return
    if context.credentials is not credentials:
        return
    _bind_caches(context, principal)


def _check_client_secrets() -> None:
    if not os.path.exists(CREDENTIALS_PATH):
        raise RuntimeError(
            f'"{CREDENTIALS_PATH}" not found. Set CREDENTIALS_PATH or provide credentials.json.'
        )


def _check_token_writable() -> None:
    """Fail before the consent, not after: a token that can't be saved once the user
    has consented is a lost refresh token."""
    parent = os.path.dirname(os.path.abspath(TOKEN_PATH))
    if not os.path.isdir(parent):
        raise RuntimeError(
            f'The directory for TOKEN_PATH ("{TOKEN_PATH}") doesn\'t exist. Create it first.'
        )
    target = TOKEN_PATH if os.path.exists(TOKEN_PATH) else parent
    if not os.access(target, os.W_OK):
        raise RuntimeError(f'TOKEN_PATH ("{TOKEN_PATH}") isn\'t writable.')


def write_token_json(token_json: str) -> None:
    """Save a token to TOKEN_PATH, readable by its owner only: it holds a refresh
    token for Drive (and, with Gmail enabled, the mailbox)."""
    fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        # O_CREAT's mode only applies to a new file; tighten an existing one too.
        if hasattr(os, "fchmod"):
            os.fchmod(f.fileno(), 0o600)
        f.write(token_json)


def _write_token(creds: Any) -> None:
    write_token_json(creds.to_json())


def _new_flow(scopes: list[str]) -> InstalledAppFlow:
    _check_client_secrets()
    _check_token_writable()
    return InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, scopes)


def run_consent_flow(
    scopes: list[str], *, open_browser: bool = True, prompt: str = _CONSENT_PROMPT
) -> Credentials:
    """Run the browser consent flow for `scopes` and save the token to TOKEN_PATH. For a
    terminal (`mcp-gee-sweet auth`): `prompt`, with `{url}` in it, goes to stdout, and the
    wait has no timeout, since the user can press Ctrl-C. The server's own consent is
    _run_server_consent."""
    creds = _serve_consent(
        _new_flow(scopes),
        math.inf,
        threading.Event(),  # never set
        terminal=True,
        open_browser=open_browser,
        prompt=prompt,
    )
    _write_token(creds)
    logger.debug("OAuth flow completed successfully")
    return creds


def run_auth_command(open_browser: bool = True) -> int:
    """`mcp-gee-sweet auth`: (re-)authorize from a terminal, overwriting any existing
    token, so a stdio or PyPI install has a way to recover (#811). Requests the scopes
    the registered tools need, the same set the server checks the token against."""
    scopes = required_scopes()
    print(f"Credentials : {CREDENTIALS_PATH}")
    print(f"Token target: {TOKEN_PATH}")
    print(f"Scopes      : {', '.join(scopes)}")
    print()
    try:
        run_consent_flow(scopes, open_browser=open_browser)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    except Exception as e:
        # Denied consent, an unticked scope, a malformed or web-type client JSON: a
        # terminal user needs the reason, not a traceback.
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(
        f"\nSaved the token to {TOKEN_PATH}. A running server picks it up on its next "
        "tool call. If it reported missing scopes, restart it instead."
    )
    return 0


def _refresh_without_gmail(
    info: dict | None, attempted: list[str], record_gmail: bool = True
) -> Credentials | None:
    """Retry an `invalid_scope` refresh with the Gmail scopes dropped. Returns the
    refreshed credentials (with Gmail marked unauthorized) if that succeeds, or None
    if the attempted scopes had no Gmail ones to drop or the retry still fails — a
    base scope is what's ungranted then, so the caller raises."""
    gmail = [s for s in attempted if s in GMAIL_SCOPES]
    base = [s for s in attempted if s not in GMAIL_SCOPES]
    if info is None or not gmail or not base:
        return None
    creds = Credentials.from_authorized_user_info(info, base)
    try:
        creds.refresh(Request())
    except Exception as e:
        logger.debug("Refresh without Gmail scopes also failed: %s", e)
        return None
    # Deliberately not written back to TOKEN_PATH: the saved token keeps its own
    # scope record, so re-authorizing later is `mcp-gee-sweet auth` and a restart.
    if record_gmail:
        _degrade_gmail(gmail)
    return creds


def _degrade_unauthorized(message: str, disable_consent: bool = True) -> str:
    # Logged as well: stdio hosts drop stderr, so LOG_FILE is where an operator sees it.
    logger.warning("Starting without Google access: %s", message)
    if _interactive_consent and disable_consent:
        # Normally already off: a failed attempt turns it off as it settles. Kept for
        # a degrade that didn't come from a settled attempt (e.g. a shutdown).
        _disable_consent_after_failure()
    return message


def _disable_consent_after_failure() -> None:
    # The lifespan runs per connection, so a retry would make each new connection
    # wait for the timeout again; later connections just re-read TOKEN_PATH instead.
    set_interactive_consent(
        False,
        reason="an earlier browser consent in this server process didn't complete "
        "(it isn't retried, so new connections don't each wait for it again)",
    )


def _unusable_fallbacks_note(adc_error: Exception) -> str:
    """What the waterfall's fallbacks hit, when they were configured on purpose: a
    degraded start shouldn't hide a broken service-account or ADC setup behind "run
    mcp-gee-sweet auth" (#811). Unconfigured fallbacks aren't worth mentioning."""
    notes = []
    if SERVICE_ACCOUNT_PATH_EXPLICIT and not os.path.exists(SERVICE_ACCOUNT_PATH):
        notes.append(
            f'no service account key file at SERVICE_ACCOUNT_PATH ("{SERVICE_ACCOUNT_PATH}")'
        )
    if os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        notes.append(f"ADC failed ({adc_error})")
    if not notes:
        return ""
    return f" The fallbacks weren't usable either: {'; '.join(notes)}."


def _service_account_creds() -> service_account.Credentials | None:
    """Load service account credentials from env or file; None when neither is set."""
    if CREDENTIALS_CONFIG:
        return service_account.Credentials.from_service_account_info(
            json.loads(base64.b64decode(CREDENTIALS_CONFIG)), scopes=required_scopes()
        )
    if SERVICE_ACCOUNT_PATH and os.path.exists(SERVICE_ACCOUNT_PATH):
        return service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_PATH, scopes=required_scopes()
        )
    return None


# mcp v2's MCPServer dropped FastMCP's get_context() with no replacement for static
# (non-templated) resources — Context injection there raises ValueError outright, and
# there's no other way to reach the running server's per-process state (confirmed live
# against mcp==2.0.0, issue #175). SpreadsheetContext is created once per process by
# this lifespan (not per-request), so mirroring it here is the correct-shaped fix, not
# a workaround: server.py's get_auth_status() (a static resource) reads it via
# get_lifespan_context() instead of going through Context at all.
_lifespan_context: SpreadsheetContext | None = None


def get_lifespan_context() -> SpreadsheetContext:
    if _lifespan_context is None:
        raise RuntimeError("Server lifespan has not started yet")
    return _lifespan_context


def _degraded_context(message: str | None, reauthorizable: bool = False) -> SpreadsheetContext:
    # No services to build. server.py's tool wrapper raises context.unauthorized_message
    # before any tool body can reach them, or first offers re-authorization when the
    # degrade is OAuth needing consent (`reauthorizable`, #873).
    return SpreadsheetContext(
        sheets_service=None,
        drive_service=None,
        docs_service=None,
        calendar_service=None,
        activity_service=None,
        gmail_service=None,
        folder_id=DRIVE_FOLDER_ID if DRIVE_FOLDER_ID else None,
        auth_method="none",
        unauthorized_message=message,
        oauth_reauthorizable=reauthorizable,
        oauth_generation=_oauth_generation,
    )


def _auth_failure_message(error: Exception) -> str:
    message = str(error)
    if error.__cause__ is not None:
        message = f"{message} ({type(error.__cause__).__name__}: {error.__cause__})"
    return message


@asynccontextmanager
async def spreadsheet_lifespan(server: MCPServer) -> AsyncIterator[SpreadsheetContext]:
    global _lifespan_context
    try:
        context = await _build_context()
    except Exception as e:
        # Over SSE, raising here leaves a POST that raced in parked forever in mcp's
        # transport (its per-session stream is never closed when the lifespan fails),
        # and SIGTERM then waits on it (python-sdk#3616, PR #867 QA round 2). The server
        # keeps running either way, so start this connection without Google access and
        # give the client the reason on every tool call instead.
        if _raise_auth_failures:
            raise
        message = _auth_failure_message(e)
        logger.error("Starting without Google access: %s", message)
        logger.debug("Auth failure detail", exc_info=True)
        context = _degraded_context(message)
    _lifespan_context = context
    try:
        yield context
    finally:
        _lifespan_context = None


async def _build_context() -> SpreadsheetContext:
    logger.debug("AUTH_METHOD=%s", AUTH_METHOD or "auto (waterfall)")
    resolved = "unknown"
    unauthorized = None

    # --- Strict override modes (AUTH_METHOD set explicitly) ---

    if AUTH_METHOD == "oauth":
        try:
            creds = await _oauth_creds_async()
            resolved = "oauth"
        except OAuthConsentRequiredError as e:
            creds = None
            unauthorized = _degrade_unauthorized(str(e), e.disables_consent)

    elif AUTH_METHOD == "service_account":
        creds = _service_account_creds()
        if not creds:
            raise RuntimeError(
                "AUTH_METHOD=service_account but no credentials found. "
                "Set CREDENTIALS_CONFIG or SERVICE_ACCOUNT_PATH."
            )
        resolved = "service_account"

    elif AUTH_METHOD == "adc":
        try:
            creds, project = google.auth.default(scopes=required_scopes())
            logger.debug("ADC resolved project: %s", project)
            resolved = "adc"
        except Exception as e:
            raise RuntimeError("AUTH_METHOD=adc but ADC failed.") from e

    # --- Waterfall (AUTH_METHOD not set) ---

    else:
        creds = None
        consent_required = None

        # 1. OAuth
        try:
            creds = await _oauth_creds_async()
            resolved = "oauth"
            logger.debug("Waterfall: using OAuth")
        except MissingOAuthScopesError:
            raise
        except OAuthConsentRequiredError as e:
            consent_required = e
            logger.debug("Waterfall: OAuth needs consent (%s), trying service account", e)
        except Exception as e:
            logger.debug("Waterfall: OAuth unavailable (%s), trying service account", e)

        # 2. Service account
        if not creds:
            creds = _service_account_creds()
            if creds:
                resolved = "service_account"
                logger.debug("Waterfall: using service account")
                logger.debug("Drive folder ID: %s", DRIVE_FOLDER_ID or "not specified")

        # 3. ADC
        if not creds:
            try:
                creds, project = google.auth.default(scopes=required_scopes())
                resolved = "adc"
                logger.debug("Waterfall: using ADC for project: %s", project)
            except Exception as e:
                # OAuth client secrets on disk mean OAuth was the intended method, so
                # start without Google access and report how to authorize, rather than
                # failing startup where a stdio client can't show why.
                if consent_required is None:
                    raise RuntimeError(
                        "All authentication methods failed. Please configure credentials."
                    ) from e
                logger.debug("Waterfall: ADC unavailable (%s)", e)
                unauthorized = _degrade_unauthorized(
                    f"{consent_required}{_unusable_fallbacks_note(e)}",
                    consent_required.disables_consent,
                )

    if creds is None:
        # Both ways to get here are OAuth needing consent it couldn't get.
        return _degraded_context(unauthorized, reauthorizable=True)

    logger.debug("Auth resolved: %s", resolved)
    is_service_account_identity = _is_service_account_credential(creds)
    if resolved == "adc" and is_service_account_identity:
        logger.debug("ADC resolved to a service-account-backed credential")

    services = _build_services(creds)
    context = SpreadsheetContext(
        sheets_service=services["sheets"],
        drive_service=services["drive"],
        docs_service=services["docs"],
        calendar_service=services["calendar"],
        activity_service=services["driveactivity"],
        gmail_service=services["gmail"],
        folder_id=DRIVE_FOLDER_ID if DRIVE_FOLDER_ID else None,
        auth_method=resolved,
        is_service_account_identity=is_service_account_identity,
        oauth_reauthorizable=resolved == "oauth",
        credentials=creds,
        oauth_generation=_oauth_generation,
    )
    # Best-effort: unbound, the first tool call tries again (reauth.before_call).
    await ensure_cache_principal(context, in_lifespan=True)
    return context


_SERVICE_VERSIONS = {
    "sheets": "v4",
    "drive": "v3",
    "docs": "v1",
    "calendar": "v3",
    "driveactivity": "v2",
    "gmail": "v1",
}


def _build_services(creds: Any) -> dict[str, Any]:
    from googleapiclient.discovery import build

    # cache_discovery=False: file cache requires oauth2client<4.0; all auth paths here use google-auth
    return {
        name: build(name, version, credentials=creds, cache_discovery=False)
        for name, version in _SERVICE_VERSIONS.items()
    }
