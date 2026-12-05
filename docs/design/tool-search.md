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
| `run_read_tool(name, arguments)` | `readOnlyHint` | Runs a hidden tool only if it is itself `readOnlyHint: true`. |
| `run_tool(name, arguments)` | `destructiveHint` | Runs any hidden tool. |

**Two runners.** A tool carries one set of annotations for every call. One runner would either be read-only (and a client would skip its confirmation in front of a write such as `send_message`) or destructive (and a read-only client plan couldn't use it at all). Splitting them keeps both: reads go through `run_read_tool` with no prompt, writes through `run_tool` behind the client's own confirmation. The names avoid `call_tool`, which reads as MCP's own `tools/call`.

**No `list_changed`.** The tool list is fixed at startup. Swapping tools per session would need a per-session list handler and clients that honor `notifications/tools/list_changed`, which several don't.

## Implementation

`tool_search.py` holds the registry (`HIDDEN`), the three tools and their bodies. `server.tool()` records each tool it skips as a `HiddenTool` (function, annotations, groups, whether `deprecated_tool` marks it, and its `RENAMED_TOOLS` old names). `_register_tool_search()` runs after `register_all`.

- **Same validation.** A hidden tool is built with mcp's `Tool.from_function` on first use, from the same function and annotations `tool()` would have registered, with `extra="forbid"` set as `_enforce_strict_tool_args` does. The runner calls `fn_metadata.validate_arguments` and `call_fn` itself, then the tool's own `convert_result`, so content, structured content and output-schema validation match the registered tool. An `InputRequiredResult` (Gmail's 2026-07-28 confirmation, #1235) passes through; the retry is a second `run_tool` call with the same arguments, which mcp's sealed `request_state` is bound to.
- **Same errors.** The hidden function runs inside the runner's own `_timed` wrapper, never a second one, so #873's refresh tracking and re-authorization offer, and the client-visible error conversion, apply once, exactly as for the registered tool. The access log names the runner.
- **Absent, not hidden.** A local-only tool `LOCAL_FILE_ACCESS=off` excludes goes in `excluded_local_only`: never searched, refused by the runners with the reason. Deprecated tools are hidden but never searched (their replacement is what to find). An alias name is never a tool; searching it finds its new tool, and running it names the new tool.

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

## Out of scope

Service-account limits in search results, and a per-client default.
