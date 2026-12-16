"""The default tool set chosen per client when ENABLED_TOOLS is unset (#1751)."""

import json
import logging
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CLIENT_INFO_META_KEY

from mcp_gee_sweet import client_views, server
from mcp_gee_sweet.client_views import ClientNameMiddleware, ClientViewMiddleware, ClientViews

SEARCH = ("search_tools", "run_read_tool", "run_tool")
VIEWS = ClientViews.build({"a", "b", "c", *SEARCH}, {"a"}, SEARCH)


class TestViews:
    def test_a_lazy_loading_client_sees_every_tool_but_the_search_tools(self):
        assert VIEWS.for_client("claude-code").tools == {"a", "b", "c"}

    @pytest.mark.parametrize("name", ["cursor", "Claude-Code", "claude-code ", "", None])
    def test_any_other_client_sees_default_and_the_search_tools(self, name):
        assert VIEWS.for_client(name).tools == {"a", *SEARCH}

    def test_without_search_tools_the_default_view_is_default(self):
        views = ClientViews.build({"a", "b"}, {"a"}, ())
        assert views.for_client(None).tools == {"a"}
        assert views.for_client("claude-code").tools == {"a", "b"}


def _ctx(method="tools/list", *, session_name=None, params=None, protocol="2025-11-25"):
    client_params = (
        SimpleNamespace(client_info=SimpleNamespace(name=session_name)) if session_name else None
    )
    return SimpleNamespace(
        method=method,
        params=params,
        request_id=1,
        protocol_version=protocol,
        session=SimpleNamespace(client_params=client_params),
    )


class TestClientName:
    def test_from_the_handshake(self):
        assert client_views.client_name(_ctx(session_name="claude-code")) == "claude-code"

    def test_initialize_reads_the_request_before_the_commit(self):
        ctx = _ctx("initialize", params={"clientInfo": {"name": "cursor", "version": "1"}})
        assert client_views.client_name(ctx) == "cursor"

    def test_a_2026_07_28_envelope_without_capabilities(self):
        ctx = _ctx(params={"_meta": {CLIENT_INFO_META_KEY: {"name": "claude-code"}}})
        assert client_views.client_name(ctx) == "claude-code"

    @pytest.mark.parametrize(
        "params",
        [
            None,
            {},
            {"_meta": "x"},
            {"_meta": {CLIENT_INFO_META_KEY: "claude-code"}},
            {"_meta": {CLIENT_INFO_META_KEY: {"name": 3}}},
            {"clientInfo": {"name": "claude-code"}},  # only read at initialize
        ],
    )
    def test_missing_or_malformed_is_none(self, params):
        assert client_views.client_name(_ctx(params=params)) is None


class TestClientNameMiddleware:
    """#1753: the reading request's client name, for server://auth-status."""

    async def test_holds_the_name_for_the_request_only(self):
        seen = []

        async def call_next(ctx):
            seen.append(client_views.current_client_name())
            return {}

        await ClientNameMiddleware()(_ctx(session_name="cursor"), call_next)
        assert seen == ["cursor"]
        assert client_views.current_client_name() is None

    async def test_no_name_is_none(self):
        seen = []

        async def call_next(ctx):
            seen.append(client_views.current_client_name())
            return {}

        await ClientNameMiddleware()(_ctx(), call_next)
        assert seen == [None]

    async def test_resets_the_name_when_the_request_raises(self):
        async def call_next(ctx):
            raise RuntimeError

        with pytest.raises(RuntimeError):
            await ClientNameMiddleware()(_ctx(session_name="cursor"), call_next)
        assert client_views.current_client_name() is None


class TestAuthStatusDefaultSource:
    """#1753: `tool_selection` says where this connection's list came from."""

    def _status(self, monkeypatch, name, *, views=VIEWS, search=True):
        monkeypatch.setattr(server, "CLIENT_VIEWS", views)
        monkeypatch.setattr(server, "TOOL_SEARCH_REGISTERED", search)
        token = client_views._CLIENT_NAME.set(name)
        try:
            return server._tool_selection_status()
        finally:
            client_views._CLIENT_NAME.reset(token)

    def test_explicit(self, monkeypatch):
        status = self._status(monkeypatch, "cursor", views=None)
        assert status["default_source"] == "explicit"
        assert status["client_name"] == "cursor"
        assert "hint" not in status

    def test_a_lazy_loading_client_gets_every_tool_and_no_hint(self, monkeypatch):
        status = self._status(monkeypatch, "claude-code")
        assert status["default_source"] == "per_client_all"
        assert status["client_name"] == "claude-code"
        assert "hint" not in status

    def test_another_client_gets_default_and_the_hint(self, monkeypatch):
        status = self._status(monkeypatch, "cursor")
        assert status["default_source"] == "per_client_default"
        assert status["hint"].startswith("Client 'cursor' isn't on the lazy-loading list")
        assert "ENABLED_TOOLS=all" in status["hint"]
        assert "search_tools" in status["hint"]

    def test_a_client_with_no_name_gets_default(self, monkeypatch):
        status = self._status(monkeypatch, None)
        assert status["default_source"] == "per_client_default"
        assert status["client_name"] is None
        assert status["hint"].startswith("This client sent no name")

    def test_the_hint_names_search_tools_only_when_registered(self, monkeypatch):
        # TOOL_SEARCH=off: the hint mustn't point at tools that aren't there.
        status = self._status(monkeypatch, "cursor", search=False)
        assert "search_tools" not in status["hint"]
        assert "ENABLED_TOOLS=all" in status["hint"]


class TestMiddleware:
    async def test_holds_the_view_for_the_request_only(self):
        seen = []

        async def call_next(ctx):
            seen.append(client_views.current())
            return {}

        await ClientViewMiddleware(VIEWS)(_ctx(session_name="claude-code"), call_next)
        assert seen == [VIEWS.every_tool]
        assert client_views.current() is None

    async def test_resets_the_view_when_the_request_raises(self):
        async def call_next(ctx):
            raise RuntimeError

        with pytest.raises(RuntimeError):
            await ClientViewMiddleware(VIEWS)(_ctx(), call_next)
        assert client_views.current() is None

    async def test_logs_every_handshake(self, caplog):
        caplog.set_level(logging.INFO, logger=client_views.__name__)

        async def call_next(ctx):
            return {}

        ctx = _ctx("initialize", params={"clientInfo": {"name": "claude-code"}})
        for _ in range(2):
            await ClientViewMiddleware(VIEWS)(ctx, call_next)
        await ClientViewMiddleware(VIEWS)(_ctx(session_name="claude-code"), call_next)
        assert (
            caplog.messages
            == ["Client 'claude-code' is on the lazy-loading list: listing every tool (3 tools)."]
            * 2
        )

    async def test_logs_a_2026_07_28_client_once(self, caplog, monkeypatch):
        monkeypatch.setattr(client_views, "_logged_names", set())
        caplog.set_level(logging.INFO, logger=client_views.__name__)

        async def call_next(ctx):
            return {}

        for _ in range(3):
            await ClientViewMiddleware(VIEWS)(_ctx(protocol="2026-07-28"), call_next)
        assert caplog.messages == [
            "Client with no clientInfo isn't on the lazy-loading list: listing the "
            "default tool group (4 tools)."
        ]

    async def test_a_rejected_initialize_logs_nothing(self, caplog):
        caplog.set_level(logging.INFO, logger=client_views.__name__)

        async def call_next(ctx):
            raise ValueError("unsupported protocol version")

        ctx = _ctx("initialize", params={"clientInfo": {"name": "claude-code"}})
        with pytest.raises(ValueError):
            await ClientViewMiddleware(VIEWS)(ctx, call_next)
        assert caplog.messages == []

    async def test_logs_through_the_logger_it_is_given(self, caplog):
        given = logging.getLogger("mcp_gee_sweet.test_given")
        caplog.set_level(logging.INFO, logger=given.name)

        async def call_next(ctx):
            return {}

        ctx = _ctx("initialize", params={"clientInfo": {"name": "cursor"}})
        await ClientViewMiddleware(VIEWS, given)(ctx, call_next)
        assert [r.name for r in caplog.records] == [given.name]


class TestViewFilteredServer:
    async def test_a_tool_outside_the_view_is_unknown_before_validation(self):
        token = client_views._CURRENT.set(client_views.View(client_views.DEFAULT, frozenset()))
        try:
            with pytest.raises(ToolError, match=r"^Unknown tool: get_sheet_data$"):
                # Arguments that would fail validation: the view check comes first,
                # so nothing tells a filtered tool from an unregistered one.
                await server.mcp.call_tool("get_sheet_data", {"bogus": 1})
            assert await server.mcp.list_tools() == []
        finally:
            client_views._CURRENT.reset(token)

    async def test_no_view_lists_everything(self):
        assert len(await server.mcp.list_tools()) == len(server.mcp._tool_manager.list_tools())


# A real import with ENABLED_TOOLS unset (or set, by env), driven through mcp's own
# Client: in-process on both protocols, then two concurrent sessions over HTTP.
_SCRIPT = r"""
import contextlib, json, socket, sys, threading, time, types
import anyio, uvicorn
sys.argv = ["mcp-gee-sweet"]
from mcp.client import Client
from mcp.types import Implementation
from mcp_gee_sweet import server

@contextlib.asynccontextmanager
async def no_auth(_):
    yield {}

server.mcp._lowlevel_server.lifespan = no_auth
# server://auth-status reads the process-wide context the real lifespan would set.
server.get_lifespan_context = lambda: types.SimpleNamespace(
    auth_method="oauth", is_service_account_identity=False, unauthorized_message=None
)

async def view(target, mode, name):
    async with Client(target, mode=mode, client_info=Implementation(name=name, version="1")) as c:
        tools = sorted(t.name for t in (await c.list_tools()).tools)
        out = {"tools": tools, "calls": {}}
        for tool, args in (
            ("get_event", {"calendar_id": "x", "event_id": "y"}),
            ("search_tools", {"query": "event"}),
            ("run_read_tool", {"name": "get_event", "arguments": {"calendar_id": "x", "event_id": "y"}}),
            ("run_tool", {"name": "search_tools", "arguments": {"query": "event"}}),
        ):
            r = await c.call_tool(tool, args)
            out["calls"][tool] = r.content[0].text if r.is_error else "ok"
        status = await c.read_resource("server://auth-status")
        out["status"] = json.loads(status.contents[0].text)["tool_selection"]
        return out

async def main():
    out = {
        "instructions": server.mcp._lowlevel_server.instructions,
        "schema_lookup": server.mcp._lowlevel_server.get_tool_input_schema is not None,
        "selection": server._tool_selection_status(),
        "registered": sorted(server._registered_tools),
        "default": sorted(n for n, g in server._registered_tools.items() if "default" in g),
        "in_process": {},
        "http": {},
    }
    for mode in ("legacy", "2026-07-28"):
        for name in ("claude-code", "cursor"):
            out["in_process"][f"{mode} {name}"] = await view(server.mcp, mode, name)
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    uv = uvicorn.Server(uvicorn.Config(
        server.mcp.streamable_http_app(host="127.0.0.1"), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=uv.run, daemon=True).start()
    while not uv.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}/mcp"
    out["http_status"] = {}
    for mode in ("legacy", "2026-07-28"):
        results, statuses = {}, {}
        async def one(name):
            v = await view(url, mode, name)
            results[name], statuses[name] = v["tools"], v["status"]
        async with anyio.create_task_group() as tg:
            tg.start_soon(one, "claude-code")
            tg.start_soon(one, "cursor")
        out["http"][mode] = results
        out["http_status"][mode] = statuses
    uv.should_exit = True
    print(json.dumps(out))

anyio.run(main)
"""


def _run(env: dict[str, str]) -> tuple[dict, str]:
    full_env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("LOCAL_FILE_ACCESS", "ENABLED_TOOLS", "TOOL_SEARCH", "AUTH_METHOD")
    }
    # As CI runs: no DEBUG_LEVEL, so only the always-on loggers write (PR #1756 QA
    # round 1: the per-connection line was written only when DEBUG_LEVEL was set).
    # Set empty rather than dropped, so a slot's .env can't set them either.
    full_env.update({"DEBUG_LEVEL": "", "LOG_FILE": ""})
    full_env.update(env)
    proc = subprocess.run(
        [sys.executable, "-c", _SCRIPT], env=full_env, capture_output=True, text=True, timeout=180
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1]), proc.stderr


def _registered_names(out: dict) -> set[str]:
    """Every tool the subprocess registered, aliases aside (an unset server registers
    none). Read there, not from this process, where other tests register their own."""
    return set(out["registered"])


@pytest.fixture(scope="module")
def unset():
    return _run({})


class TestUnsetEndToEnd:
    def test_claude_code_lists_every_tool_without_aliases_or_search(self, unset):
        out, _ = unset
        for mode in ("legacy", "2026-07-28"):
            assert set(out["in_process"][f"{mode} claude-code"]["tools"]) == _registered_names(out)

    def test_another_client_lists_default_plus_search(self, unset):
        out, _ = unset
        default = set(out["default"])
        for mode in ("legacy", "2026-07-28"):
            assert set(out["in_process"][f"{mode} cursor"]["tools"]) == default | set(SEARCH)

    def test_a_filtered_tool_is_unknown(self, unset):
        out, _ = unset
        for mode in ("legacy", "2026-07-28"):
            # get_event is outside `default`; the search tools are outside claude-code's.
            assert out["in_process"][f"{mode} cursor"]["calls"]["get_event"] == (
                "Unknown tool: get_event"
            )
            calls = out["in_process"][f"{mode} claude-code"]["calls"]
            assert calls["search_tools"] == "Unknown tool: search_tools"
            assert calls["run_read_tool"] == "Unknown tool: run_read_tool"
            assert calls["run_tool"] == "Unknown tool: run_tool"
            assert calls["get_event"] == "ok"

    def test_the_default_view_reaches_hidden_tools_through_search(self, unset):
        out, _ = unset
        calls = out["in_process"]["legacy cursor"]["calls"]
        assert calls["search_tools"] == "ok"
        # Dispatched to get_event itself, not refused as one to call directly.
        assert calls["run_read_tool"] == "ok"
        # A search tool is in the default view, so a runner names it as one to call
        # directly rather than not finding it.
        assert "search_tools is already one of this server's tools" in calls["run_tool"]

    def test_two_http_sessions_each_get_their_own_list(self, unset):
        out, _ = unset
        for mode in ("legacy", "2026-07-28"):
            lists = out["http"][mode]
            assert set(lists["claude-code"]) == _registered_names(out)
            assert "get_event" not in lists["cursor"]
            assert "search_tools" in lists["cursor"]

    def test_the_instructions_state_no_count(self, unset):
        out, _ = unset
        assert out["instructions"] == server.PER_CLIENT_INSTRUCTIONS
        assert not any(ch.isdigit() for ch in out["instructions"])

    def test_mcp_param_schemas_come_through_the_view(self, unset):
        # The direct lookup runs before middleware; without it mcp reads the schema
        # from a tools/list through the view filter (PR #1756 QA round 1).
        out, _ = unset
        assert out["schema_lookup"] is False

    def test_auth_status_counts_both_views(self, unset):
        out, _ = unset
        selection = out["selection"]
        every = len(_registered_names(out))
        default = set(out["default"])
        assert selection["registered_tools"] == every
        assert selection["hidden_tools"] == every - len(default)
        assert selection["per_client_views"] == {
            "lazy_loading_clients": ["claude-code"],
            "every_tool": every,
            "default": len(default) + len(SEARCH),
        }

    def test_auth_status_says_which_list_each_client_got(self, unset):
        # #1753: in process and over HTTP, on both protocols, each session reads
        # its own client's name and list source.
        out, _ = unset
        for mode in ("legacy", "2026-07-28"):
            for statuses in (
                {n: out["in_process"][f"{mode} {n}"]["status"] for n in ("claude-code", "cursor")},
                out["http_status"][mode],
            ):
                lazy, other = statuses["claude-code"], statuses["cursor"]
                assert lazy["client_name"] == "claude-code"
                assert lazy["default_source"] == "per_client_all"
                assert "hint" not in lazy
                assert other["client_name"] == "cursor"
                assert other["default_source"] == "per_client_default"
                assert "ENABLED_TOOLS=all" in other["hint"]
                assert "search_tools" in other["hint"]

    def test_each_connection_logs_its_view(self, unset):
        _, stderr = unset
        assert "Client 'claude-code' is on the lazy-loading list: listing every tool" in stderr
        assert "Client 'cursor' isn't on the lazy-loading list: listing the default tool group" in (
            stderr
        )


@pytest.mark.parametrize("enabled", ["all", "default"])
def test_a_set_enabled_tools_gives_every_client_the_same_list(enabled):
    out, stderr = _run({"ENABLED_TOOLS": enabled})
    lists = {key: v["tools"] for key, v in out["in_process"].items()}
    assert len({tuple(v) for v in lists.values()}) == 1
    assert out["http"]["legacy"]["claude-code"] == out["http"]["legacy"]["cursor"]
    assert "lazy-loading list" not in stderr
    assert out["schema_lookup"] is True
    assert "per_client_views" not in out["selection"]
    # #1753: the client name is still reported, with no hint.
    for mode in ("legacy", "2026-07-28"):
        for name in ("claude-code", "cursor"):
            status = out["in_process"][f"{mode} {name}"]["status"]
            assert status["default_source"] == "explicit"
            assert status["client_name"] == name
            assert "hint" not in status
        assert out["http_status"][mode]["cursor"]["client_name"] == "cursor"
