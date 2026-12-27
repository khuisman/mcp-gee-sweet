"""search_tools, run_read_tool and run_tool: finding and running the tools
ENABLED_TOOLS hides (#1750)."""

import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

import pytest
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from mcp_gee_sweet import auth, server, tool_groups, tool_search
from mcp_gee_sweet.tool_groups import Renamed, Selection

from . import fakes

_SHEETS = "mcp_gee_sweet.tools.sheets.data"
_GMAIL = "mcp_gee_sweet.tools.gmail"
_READ = ToolAnnotations(title="Read", readOnlyHint=True)
_WRITE = ToolAnnotations(title="Write", destructiveHint=True)


def _ctx(srv):
    healthy = SimpleNamespace(unauthorized_message=None, auth_method="oauth")
    return Context(request_context=SimpleNamespace(lifespan_context=healthy), mcp_server=srv)


@pytest.fixture
def fresh(monkeypatch):
    """A fresh MCPServer and registries, so server.tool() can be run under any
    selection without touching the module's own."""
    srv = MCPServer("test")
    monkeypatch.setattr(server, "mcp", srv)
    monkeypatch.setattr(server, "_known_tools", {})
    monkeypatch.setattr(server, "_registered_tool_modules", set())
    monkeypatch.setattr(server, "_registered_tools", {})
    monkeypatch.setattr(server, "_registered_aliases", [])
    monkeypatch.setattr(server, "_deprecated_tools", {})
    monkeypatch.setattr(server, "_unregistered_local_only_tools", [])
    monkeypatch.setattr(tool_search, "HIDDEN", tool_search.HiddenTools())
    return srv


def _select(monkeypatch, *entries, renamed=None):
    monkeypatch.setattr(server, "SELECTION", Selection.from_entries(entries, renamed or {}))


def _tool(name, module=_SHEETS, *, returns=None, raises=None):
    async def fn(value: int, label: str = "x", ctx: Context = None) -> dict[str, Any]:
        """Count the widgets in a spreadsheet.

        Args:
            value: How many.
        """
        if raises is not None:
            raise raises
        return returns if returns is not None else {"value": value, "label": label}

    fn.__name__ = fn.__qualname__ = name
    fn.__module__ = module
    return fn


def _register_search(srv):
    assert server._register_tool_search() is True
    return {t.name for t in srv._tool_manager.list_tools()}


class TestParseSetting:
    @pytest.mark.parametrize("value", [None, "", "  ", "auto"])
    def test_auto(self, value):
        assert tool_search.parse_setting(value) == ("auto", None)

    def test_off(self):
        assert tool_search.parse_setting(" off ") == ("off", None)

    @pytest.mark.parametrize(("value", "mode"), [("OFF", "off"), ("Auto", "auto")])
    def test_case_is_ignored(self, value, mode):
        assert tool_search.parse_setting(value) == (mode, None)

    @pytest.mark.parametrize("value", ["no", "false", "0", "auto,off"])
    def test_an_unknown_value_fails_closed_with_a_warning(self, value):
        # A lock-down setting: an invalid one turns tool search off, as an invalid
        # LOCAL_FILE_ACCESS is `off` (PR #1754 QA round 1).
        mode, problem = tool_search.parse_setting(value)
        assert mode == "off"
        assert problem == (
            f"TOOL_SEARCH: {value!r} is neither auto nor off; using off, so no "
            "tool-search tools are registered."
        )


class TestRegistration:
    def test_hidden_tools_register_the_three(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        server.tool(_READ)(_tool("shown"))
        server.tool(_READ)(_tool("hidden"))
        assert _register_search(fresh) == {"shown", "search_tools", "run_read_tool", "run_tool"}
        assert set(tool_search.HIDDEN.tools) == {"hidden"}
        # The three are callable directly too, so a runner says so.
        assert tool_search.HIDDEN.registered == {
            "shown",
            "search_tools",
            "run_read_tool",
            "run_tool",
        }

    def test_nothing_hidden_registers_none(self, monkeypatch, fresh):
        _select(monkeypatch, "all")
        server.tool(_READ)(_tool("shown"))
        assert server._register_tool_search() is False
        assert {t.name for t in fresh._tool_manager.list_tools()} == {"shown"}

    def test_off_registers_none(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        monkeypatch.setattr(server, "TOOL_SEARCH", "off")
        server.tool(_READ)(_tool("hidden"))
        assert server._register_tool_search() is False

    def test_the_runners_annotations(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        server.tool(_READ)(_tool("hidden"))
        _register_search(fresh)
        tools = {t.name: t.annotations for t in fresh._tool_manager.list_tools()}
        assert tools["search_tools"].read_only_hint is True
        assert tools["run_read_tool"].read_only_hint is True
        assert tools["run_tool"].read_only_hint is False
        assert tools["run_tool"].destructive_hint is True

    def test_the_runners_refuse_unknown_arguments(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        server.tool(_READ)(_tool("hidden"))
        _register_search(fresh)
        arg_model = fresh._tool_manager.get_tool("run_tool").fn_metadata.arg_model
        assert arg_model.model_config["extra"] == "forbid"


class TestLocalFileExclusion:
    def test_off_leaves_a_local_only_tool_absent(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="off")
        server.tool(_READ, local_only=True)(_tool("local_tool"))
        assert "local_tool" not in tool_search.HIDDEN.tools
        assert tool_search.HIDDEN.excluded_local_only == {"local_tool"}

    async def test_a_runner_says_why(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="off")
        server.tool(_READ, local_only=True)(_tool("local_tool"))
        server.tool(_READ)(_tool("other"))
        _register_search(fresh)
        with pytest.raises(ToolError, match="LOCAL_FILE_ACCESS=off"):
            await fresh.call_tool(
                "run_read_tool", {"name": "local_tool", "arguments": {"value": 1}}, _ctx(fresh)
            )
        assert tool_search.search("local")["tools"] == []

    def test_full_keeps_it_hidden(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="full")
        server.tool(_READ, local_only=True)(_tool("local_tool"))
        assert "local_tool" in tool_search.HIDDEN.tools


class TestSearch:
    def _hide(self, monkeypatch, *tools, renamed=None):
        _select(monkeypatch, "shown", renamed=renamed)
        for annotations, fn in tools:
            server.tool(annotations)(fn)

    def test_a_name_match_comes_first_with_its_schema(self, monkeypatch, fresh):
        self._hide(monkeypatch, (_READ, _tool("list_widgets")), (_WRITE, _tool("delete_gadgets")))
        result = tool_search.search("widgets")
        names = [t["name"] for t in result["tools"]]
        assert names[0] == "list_widgets"
        top = result["tools"][0]
        assert top["input_schema"]["required"] == ["value"]
        assert set(top["input_schema"]["properties"]) == {"value", "label"}
        assert top["annotations"] == {"title": "Read", "readOnlyHint": True}
        assert top["availability"] == "ready"
        assert top["run_with"] == "run_read_tool"
        assert top["description"].startswith("Count the widgets in a spreadsheet.\n\nArgs:")
        assert "availability_detail" not in top

    def test_a_read_only_local_only_tool_names_run_tool(self, monkeypatch, fresh):
        # download_file is read-only to Google but writes local files (PR #1754 QA
        # round 1).
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="full")
        server.tool(_READ, local_only=True)(_tool("download_widgets"))
        found = tool_search.search("download widgets")["tools"][0]
        assert found["run_with"] == "run_tool"
        assert found["annotations"]["readOnlyHint"] is True

    @pytest.mark.parametrize(
        ("query", "first"),
        [
            ("get the revisions of a doc", "list_revisions"),
            ("move a file to a folder", "move_file"),
            ("export a doc revision", "export_revision"),
        ],
    )
    def test_the_word_that_names_the_tool_wins(self, query, first):
        # Real tools: stop words, short words and read verbs mustn't outweigh the
        # rarer word (PR #1754 QA round 1).
        from mcp_gee_sweet.tools import register_all

        hidden = tool_search.HiddenTools()

        def capture(
            annotations=None, *, local_only=False, default=False, groups=(), sa_limitation=None
        ):
            def decorator(func):
                hidden.add(
                    tool_search.HiddenTool(
                        func, annotations, frozenset(groups), local_only=local_only
                    )
                )
                return func

            return decorator

        register_all(capture)
        assert tool_search.search(query, hidden=hidden)["tools"][0]["name"] == first

    def test_a_write_names_run_tool(self, monkeypatch, fresh):
        self._hide(monkeypatch, (_WRITE, _tool("delete_gadgets")))
        assert tool_search.search("delete gadget")["tools"][0]["run_with"] == "run_tool"

    def test_a_group_narrows(self, monkeypatch, fresh):
        self._hide(
            monkeypatch,
            (_READ, _tool("list_widgets")),
            (_READ, _tool("list_messages_x", _GMAIL)),
        )
        assert [t["name"] for t in tool_search.search("list", group="gmail")["tools"]] == [
            "list_messages_x"
        ]

    def test_an_unknown_group(self, monkeypatch, fresh):
        self._hide(monkeypatch, (_READ, _tool("list_widgets")))
        assert "No tool group named 'Sheets'" in tool_search.search("x", "Sheets")["error"]

    def test_an_empty_query(self, monkeypatch, fresh):
        assert "error" in tool_search.search("  -- ")

    def test_no_match(self, monkeypatch, fresh):
        self._hide(monkeypatch, (_READ, _tool("list_widgets")))
        result = tool_search.search("zebra")
        assert result["tools"] == [] and "No hidden tool matches 'zebra'" in result["note"]

    def test_at_most_five(self, monkeypatch, fresh):
        self._hide(monkeypatch, *((_READ, _tool(f"list_widgets_{i}")) for i in range(8)))
        assert len(tool_search.search("widgets")["tools"]) == tool_search.MAX_RESULTS

    def test_registered_tools_arent_searched(self, monkeypatch, fresh):
        self._hide(monkeypatch, (_READ, _tool("shown")), (_READ, _tool("list_widgets")))
        assert [t["name"] for t in tool_search.search("widgets")["tools"]] == ["list_widgets"]

    def test_an_alias_name_finds_the_new_tool_never_itself(self, monkeypatch, fresh):
        renamed = {"count_gizmos": Renamed("list_widgets", "v1.0")}
        self._hide(monkeypatch, (_READ, _tool("list_widgets")), renamed=renamed)
        names = [t["name"] for t in tool_search.search("count_gizmos")["tools"]]
        assert names == ["list_widgets"]

    def test_a_deprecated_tool_never_appears(self, monkeypatch, fresh):
        from mcp_gee_sweet.deprecation import deprecated_tool

        _select(monkeypatch, "shown")
        server.tool(_READ)(
            deprecated_tool(use="list_widgets", removed_in="v1.0")(_tool("old_widgets"))
        )
        server.tool(_READ)(_tool("list_widgets"))
        assert [t["name"] for t in tool_search.search("widgets")["tools"]] == ["list_widgets"]


class TestAvailability:
    def _gmail_tool(self, monkeypatch):
        _select(monkeypatch, "shown")
        server.tool(_READ)(_tool("list_mail", _GMAIL))
        return tool_search.HIDDEN.tools["list_mail"]

    def test_not_enabled(self, monkeypatch, fresh):
        hidden = self._gmail_tool(monkeypatch)
        monkeypatch.setattr(auth, "_gmail_enabled", False)
        state, detail = tool_search.availability(hidden)
        assert state == "not_enabled"
        assert "Add `gmail` (or this tool's name) to ENABLED_TOOLS" in detail
        found = tool_search.search("mail")["tools"][0]
        assert found["availability"] == "not_enabled"
        assert found["availability_detail"] == detail

    def test_needs_reauthorization(self, monkeypatch, fresh):
        hidden = self._gmail_tool(monkeypatch)
        monkeypatch.setattr(auth, "_gmail_enabled", True)
        monkeypatch.setattr(auth, "_gmail_unauthorized_message", "Run `mcp-gee-sweet auth`.")
        assert tool_search.availability(hidden) == (
            "needs_reauthorization",
            "Run `mcp-gee-sweet auth`.",
        )

    def test_ready(self, monkeypatch, fresh):
        hidden = self._gmail_tool(monkeypatch)
        monkeypatch.setattr(auth, "_gmail_enabled", True)
        assert tool_search.availability(hidden) == ("ready", None)

    def test_other_services_are_ready(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        server.tool(_READ)(_tool("list_widgets"))
        monkeypatch.setattr(auth, "_gmail_enabled", False)
        assert tool_search.availability(tool_search.HIDDEN.tools["list_widgets"])[0] == "ready"

    async def test_a_not_enabled_tool_fails_before_it_runs(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        called = []

        async def list_mail(ctx: Context = None) -> dict:
            """List mail."""
            called.append(True)
            return {}

        list_mail.__module__ = _GMAIL
        server.tool(_READ)(list_mail)
        _register_search(fresh)
        monkeypatch.setattr(auth, "_gmail_enabled", False)
        with pytest.raises(ToolError, match=r"list_mail can't run on this server.*ENABLED_TOOLS"):
            await fresh.call_tool("run_read_tool", {"name": "list_mail"}, _ctx(fresh))
        assert called == []

    async def test_needs_reauthorization_runs_and_returns_the_tools_own_error(
        self, monkeypatch, fresh
    ):
        # The Gmail tools gate themselves on the same message and return it.
        _select(monkeypatch, "shown")

        async def list_mail(ctx: Context = None) -> dict[str, Any]:
            """List mail."""
            return {"error": auth.get_gmail_unauthorized_message()}

        list_mail.__module__ = _GMAIL
        server.tool(_READ)(list_mail)
        _register_search(fresh)
        monkeypatch.setattr(auth, "_gmail_enabled", True)
        monkeypatch.setattr(auth, "_gmail_unauthorized_message", "Re-authorize: run auth.")
        result = await fresh.call_tool("run_read_tool", {"name": "list_mail"}, _ctx(fresh))
        assert result.structured_content == {"error": "Re-authorize: run auth."}


class TestRunners:
    def _setup(self, monkeypatch, fresh, *tools):
        _select(monkeypatch, "shown")
        for annotations, fn in tools:
            server.tool(annotations)(fn)
        _register_search(fresh)

    async def test_run_read_tool_refuses_a_write(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_WRITE, _tool("delete_gadgets")))
        with pytest.raises(ToolError, match=r"isn't marked read-only.*Use run_tool"):
            await fresh.call_tool(
                "run_read_tool", {"name": "delete_gadgets", "arguments": {"value": 1}}, _ctx(fresh)
            )

    async def test_run_tool_runs_a_write(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_WRITE, _tool("delete_gadgets")))
        result = await fresh.call_tool(
            "run_tool", {"name": "delete_gadgets", "arguments": {"value": 1}}, _ctx(fresh)
        )
        assert result.structured_content == {"value": 1, "label": "x"}

    async def test_the_same_result_as_when_registered(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_READ, _tool("list_widgets")))
        via_runner = await fresh.call_tool(
            "run_read_tool",
            {"name": "list_widgets", "arguments": {"value": 3, "label": "y"}},
            _ctx(fresh),
        )
        direct_srv = MCPServer("direct")
        monkeypatch.setattr(server, "mcp", direct_srv)
        _select(monkeypatch, "all")
        server.tool(_READ)(_tool("list_widgets"))
        direct = await direct_srv.call_tool(
            "list_widgets", {"value": 3, "label": "y"}, _ctx(direct_srv)
        )
        assert via_runner.structured_content == direct.structured_content
        assert via_runner.content == direct.content

    async def test_arguments_given_as_a_json_string(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_READ, _tool("list_widgets")))
        result = await fresh.call_tool(
            "run_read_tool",
            {"name": "list_widgets", "arguments": json.dumps({"value": 2})},
            _ctx(fresh),
        )
        assert result.structured_content == {"value": 2, "label": "x"}

    @pytest.mark.parametrize(
        ("arguments", "message"),
        [
            ({}, "value\n  Field required"),
            ({"value": "many"}, "value\n  Input should be a valid integer"),
            ({"value": 1, "bogus": 2}, "bogus\n  Extra inputs are not permitted"),
        ],
    )
    async def test_the_same_validation_as_when_registered(
        self, monkeypatch, fresh, arguments, message
    ):
        self._setup(monkeypatch, fresh, (_READ, _tool("list_widgets")))
        with pytest.raises(ToolError, match="Invalid arguments for list_widgets") as raised:
            await fresh.call_tool(
                "run_read_tool", {"name": "list_widgets", "arguments": arguments}, _ctx(fresh)
            )
        assert message in str(raised.value)

    async def test_a_client_visible_error_keeps_its_text(self, monkeypatch, fresh):
        self._setup(
            monkeypatch, fresh, (_READ, _tool("list_widgets", raises=ValueError("bad range")))
        )
        with pytest.raises(ToolError, match="bad range"):
            await fresh.call_tool(
                "run_read_tool", {"name": "list_widgets", "arguments": {"value": 1}}, _ctx(fresh)
            )

    async def test_run_read_tool_refuses_a_read_only_local_only_tool(self, monkeypatch, fresh):
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="full")
        called = []

        async def download_widgets(ctx: Context = None) -> dict[str, Any]:
            """Download widgets to a local folder."""
            called.append(True)
            return {}

        download_widgets.__module__ = _SHEETS
        server.tool(_READ, local_only=True)(download_widgets)
        _register_search(fresh)
        with pytest.raises(
            ToolError, match=r"download_widgets writes files on the server's machine.*Use run_tool"
        ):
            await fresh.call_tool("run_read_tool", {"name": "download_widgets"}, _ctx(fresh))
        assert called == []
        result = await fresh.call_tool("run_tool", {"name": "download_widgets"}, _ctx(fresh))
        assert called == [True] and not result.is_error

    async def test_a_local_only_write_gives_the_write_reason(self, monkeypatch, fresh):
        # upload_local_file reads a local file and writes to Drive: the local-file
        # reason is for the read-only ones alone (PR #1754 QA round 2).
        _select(monkeypatch, "shown")
        fakes.use_local_file_policy(monkeypatch, LOCAL_FILE_ACCESS="full")
        server.tool(_WRITE, local_only=True)(_tool("upload_widgets"))
        _register_search(fresh)
        with pytest.raises(ToolError) as raised:
            await fresh.call_tool("run_read_tool", {"name": "upload_widgets"}, _ctx(fresh))
        assert str(raised.value).endswith(
            "upload_widgets can change data (it isn't marked read-only), so run_read_tool "
            "won't run it. Use run_tool."
        )

    @pytest.mark.parametrize("name", ["search_tools", "run_read_tool", "run_tool"])
    async def test_a_search_tool_is_called_directly(self, monkeypatch, fresh, name):
        self._setup(monkeypatch, fresh, (_READ, _tool("other")))
        with pytest.raises(ToolError, match=f"{name} is already one of this server's tools"):
            await fresh.call_tool("run_tool", {"name": name}, _ctx(fresh))

    async def test_a_registered_alias_is_called_directly(self, monkeypatch, fresh):
        renamed = {"count_gizmos": Renamed("list_widgets", "v1.0")}
        _select(monkeypatch, "count_gizmos", renamed=renamed)
        server.tool(_READ)(_tool("list_widgets"))
        server.tool(_READ)(_tool("other"))
        _register_search(fresh)
        with pytest.raises(ToolError, match="count_gizmos is already one of this server's tools"):
            await fresh.call_tool("run_tool", {"name": "count_gizmos"}, _ctx(fresh))

    async def test_a_registered_tool_is_called_directly(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_READ, _tool("shown")), (_READ, _tool("other")))
        with pytest.raises(ToolError, match="shown is already one of this server's tools"):
            await fresh.call_tool("run_read_tool", {"name": "shown"}, _ctx(fresh))

    async def test_an_alias_names_the_new_tool(self, monkeypatch, fresh):
        monkeypatch.setattr(
            tool_groups, "RENAMED_TOOLS", {"count_gizmos": Renamed("list_widgets", "v1.0")}
        )
        self._setup(monkeypatch, fresh, (_READ, _tool("other")))
        with pytest.raises(ToolError, match="count_gizmos was renamed list_widgets"):
            await fresh.call_tool("run_tool", {"name": "count_gizmos"}, _ctx(fresh))

    async def test_an_unknown_name(self, monkeypatch, fresh):
        self._setup(monkeypatch, fresh, (_READ, _tool("other")))
        with pytest.raises(ToolError, match=r"No tool named 'nope'\. Use search_tools"):
            await fresh.call_tool("run_tool", {"name": "nope"}, _ctx(fresh))

    async def test_a_refresh_failure_gets_the_reauthorization_offer(self, monkeypatch, fresh):
        # The runner's own _timed wrapper runs the hidden tool's body, so #873's
        # offer replaces its result exactly as it would the registered tool's.
        from mcp_gee_sweet import reauth

        offered = []

        async def after_refresh_failure(ctx, error, outcome=""):
            offered.append(error)
            raise reauth.ReauthorizationRequired("Re-authorize at https://example.invalid")

        monkeypatch.setattr(reauth, "after_refresh_failure", after_refresh_failure)

        from google.auth.exceptions import RefreshError

        from mcp_gee_sweet import http_transport

        async def body(ctx: Context = None) -> dict:
            """Read something."""
            http_transport._note_refresh_failure(RefreshError("invalid_grant", retryable=False))
            return {"error": "refresh failed"}

        body.__name__ = body.__qualname__ = "read_thing"
        body.__module__ = _SHEETS
        self._setup(monkeypatch, fresh, (_READ, body))
        with pytest.raises(ToolError, match=r"Re-authorize at https://example\.invalid"):
            await fresh.call_tool("run_read_tool", {"name": "read_thing"}, _ctx(fresh))
        assert len(offered) == 1


class TestRealTools:
    """The real tool set under a narrow selection, in a fresh interpreter."""

    def _run(self, env: dict[str, str], code: str):
        full_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("LOCAL_FILE_ACCESS", "ENABLED_TOOLS", "TOOL_SEARCH")
        }
        full_env.update(env)
        proc = subprocess.run(
            [sys.executable, "-c", "import json, sys\nsys.argv = ['mcp-gee-sweet']\n" + code],
            env=full_env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_docs_hides_gmail_as_not_enabled(self):
        found = self._run(
            {"ENABLED_TOOLS": "docs"},
            "from mcp_gee_sweet import server, tool_search\n"
            "r = tool_search.search('send message', group='gmail')\n"
            "print(json.dumps([(t['name'], t['availability']) for t in r['tools']]))\n",
        )
        assert ["send_message", "not_enabled"] in found

    def test_off_never_finds_a_local_only_tool(self):
        found = self._run(
            {"ENABLED_TOOLS": "docs", "LOCAL_FILE_ACCESS": "off"},
            "from mcp_gee_sweet import server, tool_search\n"
            "names = {t['name'] for q in ('upload local file', 'sync folder', 'import csv')\n"
            "         for t in tool_search.search(q)['tools']}\n"
            "print(json.dumps(sorted(names & {'upload_local_file', 'sync_folder',\n"
            "    'import_csv_to_sheet', 'download_folder'})))\n",
        )
        assert found == []

    def test_every_hidden_tool_builds(self):
        # Each hidden tool's schema builds, as registering it would, and no deprecated
        # tool or alias is searchable.
        result = self._run(
            {"ENABLED_TOOLS": "cache"},
            "from mcp_gee_sweet import server, tool_groups, tool_search\n"
            "for t in tool_search.HIDDEN.tools.values():\n"
            "    t.tool\n"
            "names = {t.name for t in tool_search.HIDDEN.searchable()}\n"
            "print(json.dumps([len(tool_search.HIDDEN.tools),\n"
            "    sorted(names & (set(server._deprecated_tools) | set(tool_groups.RENAMED_TOOLS))),\n"
            "    sorted(n for n, t in tool_search.HIDDEN.tools.items() if t.deprecated)]))\n",
        )
        count, leaked, deprecated = result
        assert count > 100
        assert leaked == []
        # No tool is deprecated since #1621 removed them all; the synthetic tests above
        # cover a deprecated tool staying out of the search.
        assert deprecated == []

    def test_the_three_tools_schemas_are_small(self):
        # What a client receives for the three tools in tools/list, which every
        # session with a narrow selection pays for. Target: under 1K tokens together,
        # about 4 characters a token.
        listed = self._run(
            {"ENABLED_TOOLS": "docs"},
            "import anyio\n"
            "from mcp_gee_sweet import server\n"
            "tools = anyio.run(server.mcp.list_tools)\n"
            "picked = [t.model_dump(mode='json', by_alias=True, exclude_none=True)\n"
            "          for t in tools if t.name in ('search_tools', 'run_read_tool', 'run_tool')]\n"
            "print(json.dumps(picked))\n",
        )
        assert {t["name"] for t in listed} == {"search_tools", "run_read_tool", "run_tool"}
        size = len(json.dumps(listed, separators=(",", ":")))
        assert size <= 4000, size


class TestCli:
    def test_the_flags_value_isnt_read_as_the_auth_subcommand(self):
        assert server._is_auth_command(["--tool-search", "auth"]) is False
        assert server._is_auth_command(["--tool-search", "off", "auth"]) is True

    def test_auth_accepts_the_flag(self, monkeypatch):
        seen = {}

        def run_auth_command(open_browser):
            seen["open_browser"] = open_browser
            return 0

        monkeypatch.setattr(server, "run_auth_command", run_auth_command)
        assert server._auth_main(["auth", "--tool-search", "off", "--no-browser"]) == 0
        assert seen == {"open_browser": False}

    @pytest.mark.parametrize(
        ("argv", "env", "expected"),
        [
            (["x"], None, None),
            (["x"], "off", "off"),
            (["x", "--tool-search", "off"], "auto", "off"),
            (["x", "--tool-search=off"], "auto", "off"),
            (["x", "--tool-search="], "off", "off"),
        ],
    )
    def test_the_cli_wins_over_the_env(self, monkeypatch, argv, env, expected):
        monkeypatch.setattr(sys, "argv", argv)
        if env is None:
            monkeypatch.delenv("TOOL_SEARCH", raising=False)
        else:
            monkeypatch.setenv("TOOL_SEARCH", env)
        assert server._configured_tool_search() == expected


def _every_tool() -> dict[str, tool_search.HiddenTool]:
    """Every tool as `server.tool()` sees it, from the decorator flags, so the runner
    a tool needs comes from `HiddenTool.read_only` itself."""
    from mcp_gee_sweet.tools import register_all

    tools = {}

    def capture(
        annotations=None, *, local_only=False, default=False, groups=(), sa_limitation=None
    ):
        def decorator(func):
            tools[func.__name__] = tool_search.HiddenTool(
                func,
                annotations,
                tool_groups.tool_groups(
                    func.__module__, default=default, local_only=local_only, groups=groups
                ),
                local_only=local_only,
            )
            return func

        return decorator

    register_all(capture)
    return tools


def _one_line(tool: tool_search.HiddenTool) -> str:
    return re.sub(r"\s+", " ", tool.func.__doc__ or "")


# How far past a mention its runner note may start: about the rest of its sentence.
_NOTE_WINDOW = 160
# "where available": the runners aren't registered under TOOL_SEARCH=off. The local
# files clause: LOCAL_FILE_ACCESS=off leaves a local-only tool out entirely, so
# run_tool refuses it too (PR #1772 QA round 1).
_LOCAL_CLAUSE = " and the server allows local files"
_NOTE = re.compile(
    r"if it isn't listed, through (run_read_tool|run_tool) where available"
    rf"({re.escape(_LOCAL_CLAUSE)})?"
)


def _note_for(tool: tool_search.HiddenTool) -> str:
    runner = "run_read_tool" if tool.read_only else "run_tool"
    clause = _LOCAL_CLAUSE if tool.local_only else ""
    return f"if it isn't listed, through {runner} where available{clause}"


_READ_NOTE = "if it isn't listed, through run_read_tool where available"
_WRITE_NOTE = "if it isn't listed, through run_tool where available"


def _missing_runner_notes(
    listed: dict[str, tool_search.HiddenTool],
    hidden: dict[str, tool_search.HiddenTool],
    descriptive: frozenset[tuple[str, str]],
) -> list[str]:
    """Each mention of a hidden tool in a listed tool's docstring whose own runner
    note is missing or wrong. Its note is the first one after it, within the window
    and before any mention of another hidden tool, so a later tool's note never
    covers it. A mention inside one of the listed tool's `descriptive` phrases is
    skipped."""
    missing = []
    for name, tool in sorted(listed.items()):
        text = _one_line(tool)
        exempt = [
            (m.start(), m.end())
            for tool_name, phrase in descriptive
            if tool_name == name
            for m in re.finditer(re.escape(phrase), text)
        ]
        mentions = sorted(
            (m.start(), m.end(), target)
            for target in hidden
            for m in re.finditer(rf"\b{target}\b", text)
        )
        for i, (start, end, target) in enumerate(mentions):
            if any(lo <= start < hi for lo, hi in exempt):
                continue
            stop = end + _NOTE_WINDOW
            for later_start, _, later in mentions[i + 1 :]:
                if later != target:
                    stop = min(stop, later_start)
                    break
            note = _NOTE.search(text, end, stop)
            expected = _note_for(hidden[target])
            if note is None or note.group(0) != expected:
                missing.append(f"{name} -> {target} (needs {expected!r})")
    return missing


class TestDefaultDocstringsNameTheRunner:
    """A `default` tool's docstring that sends the model to a tool the default view
    hides says which runner reaches it (#1758, #1768): a client off the lazy-loading
    list that calls the hidden tool by name gets "Unknown tool"."""

    # Mentions of a hidden tool that describe something rather than send the model
    # to it, so they need no runner note: (tool, the phrase holding the mention).
    DESCRIPTIVE = frozenset(
        {
            ("find_in_doc", "Same caveat as download_file/download_folder"),
            ("find_in_spreadsheet", "Same caveat as download_file/download_folder"),
            ("get_doc_structure", "Same caveat as download_file/download_folder"),
            ("get_sheet_data", "Same caveat as download_file/download_folder"),
            ("find_free_slots", "the same per-calendar error shape list_all_events uses"),
            ("get_doc_as_markdown", "the same Drive comments resource list_file_comments uses"),
            ("get_file_metadata", "starred is the state star_file sets"),
            ("send_draft", "(e.g. by update_draft)"),
            ("get_thread", "same shape as get_message"),
        }
    )

    def test_every_pointer_to_a_hidden_tool_names_its_runner(self):
        tools = _every_tool()
        listed = {n: t for n, t in tools.items() if tool_groups.DEFAULT in t.groups}
        hidden = {n: t for n, t in tools.items() if n not in listed}
        assert _missing_runner_notes(listed, hidden, self.DESCRIPTIVE) == []

    def test_every_descriptive_phrase_is_still_there(self):
        # A reworded phrase would leave its entry exempting nothing, and the
        # mention under the new wording unchecked.
        tools = _every_tool()
        stale = [
            (name, phrase)
            for name, phrase in sorted(self.DESCRIPTIVE)
            if name not in tools or phrase not in _one_line(tools[name])
        ]
        assert stale == []

    @staticmethod
    def _fake(name: str, doc: str, annotations=None, local_only=False):
        async def fn():
            pass

        fn.__name__ = name
        fn.__doc__ = doc
        return tool_search.HiddenTool(fn, annotations, frozenset(), local_only=local_only)

    @pytest.mark.parametrize(
        ("doc", "missing"),
        [
            ("Call get_widget (if it isn't listed, through run_read_tool where available).", []),
            ("Call get_widget to read it.", [f"lister -> get_widget (needs {_READ_NOTE!r})"]),
            # The wrong runner is caught, not just a missing one.
            (
                "Call get_widget (if it isn't listed, through run_tool where available).",
                [f"lister -> get_widget (needs {_READ_NOTE!r})"],
            ),
            (
                "Call save_widget (if it isn't listed, through run_read_tool where available).",
                [f"lister -> save_widget (needs {_WRITE_NOTE!r})"],
            ),
            # The old wording holds under neither TOOL_SEARCH=off nor
            # LOCAL_FILE_ACCESS=off (PR #1772 QA round 1).
            (
                "Call get_widget (through run_read_tool when this server doesn't list it).",
                [f"lister -> get_widget (needs {_READ_NOTE!r})"],
            ),
            # A read-only tool that writes local files goes through run_tool, and only
            # where the server allows local files.
            (
                f"Call fetch_widget ({_WRITE_NOTE} and the server allows local files).",
                [],
            ),
            (
                f"Call fetch_widget ({_WRITE_NOTE}).",
                [
                    f"lister -> fetch_widget (needs {_WRITE_NOTE + ' and the server allows local files'!r})"
                ],
            ),
            (
                f"Call save_widget ({_WRITE_NOTE} and the server allows local files).",
                [f"lister -> save_widget (needs {_WRITE_NOTE!r})"],
            ),
            # One note after two tools covers only the second, even when both need
            # the same runner, so the note would be right for the first too.
            (
                f"Use get_widget, then see list_widgets ({_READ_NOTE}).",
                [f"lister -> get_widget (needs {_READ_NOTE!r})"],
            ),
            # A note may follow a second mention of the same tool.
            (f"Call get_widget(a), or get_widget() for all ({_READ_NOTE}).", []),
            ("Same shape as get_widget.", []),
        ],
    )
    def test_the_check(self, doc, missing):
        hidden = {
            "get_widget": self._fake("get_widget", "", _READ),
            "list_widgets": self._fake("list_widgets", "", _READ),
            "save_widget": self._fake("save_widget", "", _WRITE),
            "fetch_widget": self._fake("fetch_widget", "", _READ, local_only=True),
        }
        listed = {"lister": self._fake("lister", doc)}
        descriptive = frozenset({("lister", "Same shape as get_widget")})
        assert _missing_runner_notes(listed, hidden, descriptive) == missing
