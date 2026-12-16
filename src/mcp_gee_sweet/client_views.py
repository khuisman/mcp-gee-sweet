"""The default tool set, chosen per client when ENABLED_TOOLS is unset (#1751).

A client that loads every tool schema up front (Cursor, VS Code, Claude Desktop, ...)
pays for each one, so it gets `default`, plus #1750's search tools for the rest. A
client that usually loads tools lazily (Claude Code) pays for nothing it doesn't
use, so the smaller set only hides tools from it: it gets every tool, as under
`all`, without the deprecated aliases or the search tools.

With ENABLED_TOOLS unset, `server.tool()` registers every tool, and this module
decides what each connection sees. `ClientViewMiddleware` reads the client's name
(`clientInfo.name`, from the handshake or, on 2026-07-28, the request's own
envelope), picks its `View` and holds it in `_CURRENT` for the request.
`server.ViewFilteredServer` reads it: `tools/list` lists only the view, and a call
to a tool outside it fails exactly as a call to an unregistered tool does.

A client that sends no name gets `default`: under the 2026-07-28 protocol
`clientInfo` is optional, so unknown has to be the safe side. With ENABLED_TOOLS
set, none of the view machinery is installed and every client sees what it names.

`ClientNameMiddleware` is the one exception, installed either way: it only holds
the client's name for the request, so server://auth-status can report it and, with
ENABLED_TOOLS unset, which view it got (#1753).
"""

import logging
from collections.abc import Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from mcp_types import CLIENT_INFO_META_KEY
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

logger = logging.getLogger(__name__)

# `clientInfo.name` of clients that usually load tool schemas lazily, so a long tool
# list costs them nothing. Exact, case-sensitive matches. Grow it from what release
# QA records each client actually sends (#1751's live checks).
LAZY_LOADING_CLIENTS = frozenset({"claude-code"})

EVERY_TOOL = "every tool"
DEFAULT = "default"

# Process-wide, on purpose: on 2026-07-28 there's no handshake to log once at, so a
# client name is logged the first time any request carries it. Capped so a client
# that varies its name can't grow it without bound.
_LOGGED_NAMES_CAP = 256
_logged_names: set[str | None] = set()


@dataclass(frozen=True)
class View:
    """The tools one connection sees: `kind` is EVERY_TOOL or DEFAULT."""

    kind: str
    tools: frozenset[str]

    def shows(self, name: str) -> bool:
        return name in self.tools


@dataclass(frozen=True)
class ClientViews:
    """The two views a server with ENABLED_TOOLS unset can give a connection."""

    every_tool: View
    default: View

    @classmethod
    def build(
        cls, registered: Iterable[str], default: Iterable[str], search_tools: Iterable[str]
    ) -> "ClientViews":
        """`registered` is every tool registered (search tools included), `default`
        those the default group selects, `search_tools` the three #1750 tools that
        registered, if any. A lazy-loading client sees everything but the search
        tools, which have nothing to find for it; any other client sees `default`
        plus the search tools."""
        search = frozenset(search_tools)
        return cls(
            every_tool=View(EVERY_TOOL, frozenset(registered) - search),
            default=View(DEFAULT, frozenset(default) | search),
        )

    def for_client(self, name: str | None) -> View:
        return self.every_tool if name in LAZY_LOADING_CLIENTS else self.default


_CURRENT: ContextVar[View | None] = ContextVar("mcp_gee_sweet_client_view", default=None)
# This request's `clientInfo.name`, held by ClientNameMiddleware whatever ENABLED_TOOLS
# says, for server://auth-status (#1753): a static resource gets no request context,
# but it runs inside the request's middleware chain.
_CLIENT_NAME: ContextVar[str | None] = ContextVar("mcp_gee_sweet_client_name", default=None)


def current() -> View | None:
    """This request's view, or None when nothing filters it: ENABLED_TOOLS is set,
    or the lookup runs outside a request's middleware chain."""
    return _CURRENT.get()


def current_client_name() -> str | None:
    """This request's client name, or None when the client sent none or the lookup
    runs outside a request's middleware chain."""
    return _CLIENT_NAME.get()


def _name_in(info: Any) -> str | None:
    """`info`'s `name`, when `info` is a raw clientInfo mapping carrying a string."""
    if isinstance(info, Mapping) and isinstance(name := info.get("name"), str):
        return name
    return None


def client_name(ctx: Any) -> str | None:
    """The client's `clientInfo.name`, or None when it sent none.

    On a handshake connection it's the one `initialize` committed; during
    `initialize` itself, before that commit, it's read from the request. On
    2026-07-28 each request carries its own envelope, and the session synthesizes
    `client_params` only when capabilities came with it, so the envelope's
    `clientInfo` is read directly as a fallback."""
    params = getattr(getattr(ctx, "session", None), "client_params", None)
    info = getattr(params, "client_info", None)
    if isinstance(name := getattr(info, "name", None), str):
        return name
    raw = ctx.params if isinstance(getattr(ctx, "params", None), Mapping) else {}
    if ctx.method == "initialize":
        return _name_in(raw.get("clientInfo"))
    meta = raw.get("_meta")
    return _name_in(meta.get(CLIENT_INFO_META_KEY)) if isinstance(meta, Mapping) else None


def _log_choice(log: logging.Logger, name: str | None, view: View, *, handshake: bool) -> None:
    """Log the view a client got: at every handshake, else once per client name."""
    if not handshake:
        if name in _logged_names or len(_logged_names) >= _LOGGED_NAMES_CAP:
            return
        _logged_names.add(name)
    matched = view.kind == EVERY_TOOL
    log.info(
        "Client %s %s the lazy-loading list: listing %s (%d tools).",
        repr(name) if name is not None else "with no clientInfo",
        "is on" if matched else "isn't on",
        "every tool" if matched else "the default tool group",
        len(view.tools),
    )


class ClientNameMiddleware:
    """Holds each request's client name in `_CLIENT_NAME`, so server://auth-status
    can say which client it's answering (#1753). Installed whether or not
    ENABLED_TOOLS is set: it filters nothing and logs nothing."""

    async def __call__(self, ctx: Any, call_next: Any) -> Any:
        token = _CLIENT_NAME.set(client_name(ctx))
        try:
            return await call_next(ctx)
        finally:
            _CLIENT_NAME.reset(token)


class ClientViewMiddleware:
    """Holds each request's view in `_CURRENT` for `ViewFilteredServer` to apply,
    and logs the view a client got through `log`.

    `server.py` passes its always-on startup logger, so the line is written whatever
    DEBUG_LEVEL says, as the startup line it pairs with is (PR #1756 QA round 1)."""

    def __init__(self, views: ClientViews, log: logging.Logger = logger):
        self.views = views
        self.log = log

    async def __call__(self, ctx: Any, call_next: Any) -> Any:
        name = client_name(ctx)
        view = self.views.for_client(name)
        token = _CURRENT.set(view)
        try:
            result = await call_next(ctx)
        finally:
            _CURRENT.reset(token)
        # Only once the request succeeded: an initialize the chain rejects never
        # gave the connection a list (PR #1756 QA round 1).
        if ctx.method == "initialize":
            _log_choice(self.log, name, view, handshake=True)
        elif ctx.request_id is not None and ctx.protocol_version in MODERN_PROTOCOL_VERSIONS:
            # A 2026-07-28 request: there's no initialize to log at.
            _log_choice(self.log, name, view, handshake=False)
        return result
