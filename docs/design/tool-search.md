# Tool Search: Reaching Hidden Tools

**Date:** 2026-12-05
**Issue:** #1750
**Status:** Implemented

## Problem

`ENABLED_TOOLS` decides which tools register (#1364). A tool outside the selection isn't hidden from the model, it's absent: nothing in the session says it exists, and the only fix is for the user to edit the config and restart. With `default` as the unset value, most sessions now run on 37 of the server's tools.

## Shape

Three tools, registered only when something runnable is hidden and `TOOL_SEARCH` isn't `off`:

| Tool | Annotations | Does |
|---|---|---|
| `search_tools(query, group=None)` | `readOnlyHint` | Keyword match over hidden tools' names, old names, groups and descriptions. Up to 5 results, each with description, input schema, annotations, availability and `run_with`. |
| `run_read_tool(name, arguments)` | `readOnlyHint` | Runs a hidden tool only if it is itself `readOnlyHint: true` and not local-only. |
| `run_tool(name, arguments)` | `destructiveHint` | Runs any hidden tool. |

**Two runners.** A tool carries one set of annotations for every call. One runner would either be read-only (and a client would skip its confirmation in front of a write such as `send_message`) or destructive (and a read-only client plan couldn't use it at all). Splitting them keeps both: reads go through `run_read_tool` with no prompt, writes through `run_tool` behind the client's own confirmation. The names avoid `call_tool`, which reads as MCP's own `tools/call`.

**Local-only reads go through `run_tool`.** `download_file` and `download_folder` are `readOnlyHint: true`, since they change nothing in Google, but they write files on the server's machine, and `default` leaves the local-file tools out on purpose. A client that skips the prompt for read-only tools would write to disk without asking, so `run_read_tool` refuses every local-only tool and search names `run_tool` for it (PR #1754 QA round 1).

**Fails closed.** `TOOL_SEARCH` is a lock-down setting, so it follows the server's others (an invalid `LOCAL_FILE_ACCESS` is `off`, an invalid `GMAIL_SEND` `confirm`): case is ignored, and any value but `auto` or `off` is `off`, with a startup warning.

**No `list_changed`.** The tool list is fixed at startup. Swapping tools per session would need a per-session list handler and clients that honor `notifications/tools/list_changed`, which several don't.

## Implementation

`tool_search.py` holds the registry (`HIDDEN`), the three tools and their bodies. `server.tool()` records each tool it skips as a `HiddenTool` (function, annotations, groups, whether `deprecated_tool` marks it, and its `RENAMED_TOOLS` old names). `_register_tool_search()` runs after `register_all`.

- **Same validation.** A hidden tool is built with mcp's `Tool.from_function` on first use, from the same function and annotations `tool()` would have registered, with `extra="forbid"` set as `_enforce_strict_tool_args` does. The runner calls `fn_metadata.validate_arguments` and `call_fn` itself, then the tool's own `convert_result`, so content, structured content and output-schema validation match the registered tool. An `InputRequiredResult` (Gmail's 2026-07-28 confirmation, #1235) passes through; the retry is a second `run_tool` call with the same arguments, which mcp's sealed `request_state` is bound to.
- **Same errors.** The hidden function runs inside the runner's own `_timed` wrapper, never a second one, so #873's refresh tracking and re-authorization offer, and the client-visible error conversion, apply once, exactly as for the registered tool. The access log names the runner.
- **Directly callable names.** `HIDDEN.registered` holds every registered tool, the three search tools and every registered alias, so running one of them says to call it directly instead of "no tool named" or a rename hint.
- **Absent, not hidden.** A local-only tool `LOCAL_FILE_ACCESS=off` excludes goes in `excluded_local_only`: never searched, refused by the runners with the reason. Deprecated tools are hidden but never searched (their replacement is what to find). An alias name is never a tool; searching it finds its new tool, and running it names the new tool.

## Ranking

Each query word scores against a tool's name (a whole word 3, a substring 2), its groups (2) and its description (1). Stop words and one-letter words are dropped, unless that leaves nothing. Each word is weighted by its rarity among the candidates (BM25's inverse document frequency), so a word most tools share (`doc`, `file`) can't outweigh the one that names the tool (`revisions`). Read verbs (`get`, `list`, `show`, ...) aren't keywords: they say what kind of tool is wanted, so a query with one adds a small bonus to read-only tools that matched another word. Ties go to the read-only tool, then by name. QA round 1's cases are pinned: "get the revisions of a doc" → `list_revisions`, "move a file to a folder" → `move_file`.

## Availability

Scopes follow the registered set (#790), so a hidden tool can be uncallable. `availability()` is read on every search and run:

| Value | When |
|---|---|
| `ready` | Default. |
| `needs_reauthorization` | A Gmail tool, Gmail registered, and `auth.get_gmail_unauthorized_message()` set: the same gate the Gmail tools check, so search and a run agree. The run itself goes ahead and returns the tool's own error. |
| `not_enabled` | A Gmail tool with no Gmail tool registered, so its scope was never requested. The runners refuse it before any call, naming the setting. |

Gmail is the only service whose scope the selection decides; every other scope is always requested.

## Default cut: 39 → 37

`get_event` and `list_drafts` left `default` so `default` plus the three tools stays within the 40 older Cursor builds allowed. Both are read-only, so they're one `run_read_tool` call away with no prompt. `list_events` returns the same event shape minus `created`/`updated`; a held send (#1081) returns its `draft_id`. The CI guard is now "`default` plus search tools ≤ 40" (`tests/test_tool_groups.py`).

## Size

The three tools' `tools/list` entries are pinned at ≤ 4,000 characters, about 1K tokens (`tests/test_tool_search.py::TestRealTools`); 1,945 when written.

## Per-client default (#1751)

With `ENABLED_TOOLS` unset the selection is still `default`, but every tool registers, and what a connection lists depends on its `clientInfo.name` (`client_views.py`). A client on the lazy-loading list (`claude-code`) lists every tool, so nothing is hidden for it and the three tools aren't listed; any other client lists `default` plus the three. So "hidden" means hidden from the default view, not unregistered: `tool()` records a tool outside `default` in `HIDDEN.tools` and registers it too. `HIDDEN.registered` keeps only the default view's tools, the only view the runners are listed in, so `run_read_tool` reaches `get_event` there instead of saying to call it directly. A runner still builds its own `Tool` from the raw function, so the registered copy is never called twice through `_timed`.

The filter sits in `server.ViewFilteredServer.list_tools`/`call_tool`, reading the view `ClientViewMiddleware` holds for the request, so a filtered name fails inside `call_tool` with mcp's own `Unknown tool: <name>`, before validation. The `instructions` line is one string for every client, so unset it names no count and points at `search_tools` only "if it's available". `TOOL_SEARCH=off` with `ENABLED_TOOLS` unset leaves the default view as plain `default`, but doesn't limit what a lazy-loading client can run: every tool is registered and listed to it, and its name is whatever the client sends. So `TOOL_SEARCH=off` limits what every client can run only alongside a set `ENABLED_TOOLS`. The Mcp-Param header check on 2026-07-28 HTTP reads a tool's schema before middleware runs, so with `ENABLED_TOOLS` unset `get_tool_input_schema` is unset, and mcp reads the schema from a `tools/list` that goes through the view filter instead. The view a connection got is logged through the always-on startup logger, after the request succeeds.

## Out of scope

Service-account limits in search results, and reporting a connection's view in `server://auth-status` (#1753).
