# Infrastructure — QA Test Cases

Covers: cache behavior, tool filtering, auth fallback chain, and transport. These tests often require server-side configuration changes rather than just issuing a prompt.

Fixtures: see [`docs/qa/setup.md`](../setup.md).

## Coverage strategy

Most infrastructure behaviours are verified by unit tests rather than live QA prompts. A subprocess-based pytest fixture (start/stop the server with different env vars per test) was assessed in issue #51 and **rejected** — the setup cost outweighs the benefit at current scale, and the logic under test is directly unit-testable by patching module-level constants and mocking credential calls.

| TC range | Coverage strategy |
|---|---|
| TC-I01, I03 (cache TTL, DB path) | Unit-tested in `tests/test_cache.py` — TTL expiry and `db_path` override are exercised directly |
| TC-I04 (cache persistence across restart) | SQLite persistence is a property of the DB file, not the server — not worth a subprocess test |
| TC-I05–I07 (tool filtering) | Unit-tested in `tests/test_server.py` — `_parse_enabled_tools()` is fully covered |
| TC-I08–I12 (auth variants) | Unit tests tracked in #98 — mock `_service_account_creds`, `_oauth_creds`, and ADC |
| TC-I02 (WAL concurrency), TC-I24 (cross-request transport) | Live QA via the two-subagent `mkdir`-barrier procedure in `docs/qa/run.md` §"Running true-concurrency test cases" — run during the release pass, not skipped (#673) |
| TC-I13, I14 (transport) | ✅ Live-tested post-#175 mcp v2 migration — see Result entries below |
| TC-I15 (hot reload) | Manual / live QA only — known uvicorn + SSE limitation, observe and note |
| TC-I16–I20 (logging) | ✅ Already live-tested and passed — see Result entries below |
| DB recovery (issue #212) | Unit-tested in `tests/test_cache.py` `TestOpenFallback` — read-only file, read-only dir, and `:memory:` fallback all covered |
| Tool doc generation (issue #94) | `scripts/gen_tool_docs.py` is a build-time/pre-commit script, not an MCP tool — no live prompt applies. Unit-tested in `tests/test_gen_tool_docs.py`: every registered tool is covered by a section and has a docstring, each tool row lists its groups as the server computes them, the Tool filtering block has one row per tool group with its count and fails on an undocumented or unknown group, one at the client cap, a membership its prose states that the tools contradict, or a code-span name that is no tool or group; the capture matches `server._known_tools` and takes exactly `server.tool()`'s flags; and `main()` is idempotent on a second run |
| TC-I21 (strict tool arg validation, issue #239) | ✅ Unit-tested in `tests/test_server.py::TestToolStrictArgs` (dummy tool + real `list_sheets`) and live-tested — see Result entry below |
| TC-I22 (`set_cache_ttl`/`get_cache_ttl`, issue #99) | Unit-tested in `tests/test_cache.py` (`set_ttl`/`get_ttl` on all 5 cache classes) — TTL change takes effect on the next lookup without a restart, and is readable back |
| TC-I23, I79 (`CACHE_VALIDATE_MODIFIED_TIME`, issues #99, #1790) | Unit-tested in `tests/test_cache.py` (the source-version comparison, the `get_source_version`/`check_source` helpers, `fetch_sheets` wiring) and `tests/sheets/test_data.py` (`get_multiple_spreadsheet_summary`). Live verification needs an edit path outside the MCP tools' own `mark_dirty` calls (which already invalidate immediately), made with a fresh-interpreter Sheets API script — see TC-I23 and TC-I79 below |
| TC-I25, I26 (MCP resources reach lifespan context, issue #363; mechanism changed under mcp v2, issue #175) | Unit-tested in `tests/test_server.py::TestResourcesReadLifespanContext` (monkeypatches `auth.get_lifespan_context()` for the static `server://auth-status` resource, passes a fake `ctx: Context` directly for the template `spreadsheet://{id}/info` resource — mcp v2's `MCPServer` dropped `get_context()` with no replacement for static resources, confirmed live against mcp==2.0.0). ✅ Live re-verified post-migration against the real SDK — see Result entries below |
| TC-I29 (`server.json` registry manifest, issue #586) | Not reachable via any MCP tool or prompt — `server.json` is a static repo-root manifest consumed by the external `mcp-publisher` CLI and the official MCP registry, not the running server. Identity/consistency (name, PyPI identifier, `mcp-name` marker) is unit-tested in `tests/test_server_json.py`. Manual / live QA only — verify once, after each stable release that changes `server.json`'s `version` — see TC-I29 below |
| TC-I41, I42 (lane context-size hook, issue #847) | `scripts/lane_context_hook.py` is a Claude Code hook, not an MCP tool. Transcript parsing, lane scoping, warning bands and resume gating are unit-tested in `tests/test_lane_context_hook.py`. Live QA runs a headless `claude -p` session from a lane worktree with `--include-hook-events`, so the hook's real input and output are visible in the stream |
| TC-I66 (single publish workflow, issue #1124) | Not reachable via any MCP tool or unit test: it checks a GitHub Actions run and PyPI's attestation record. Manual / live QA only, once after #1124 merges and once at the next stable release — see TC-I66 below |
| TC-I67 (socket timeout and resumable-upload 308, issue #1129) | Unit-tested in `tests/test_http_transport.py` (`TestSocketTimeout`, `TestResumableUploadStatus`) against local sockets that never answer or answer 308. Live QA for the real Drive upload path over 100 MB and the configured server's timeout message — see TC-I67 below |
| TC-I69 (`ENABLED_TOOLS=all` and the smaller-default warning, issue #1363) | `_parse_enabled_tools`, the warning's conditions and registration at import are unit-tested in `tests/test_server.py`. Live QA starts a real server, since the warning's reach (stderr, once per server under SSE) only shows there — see TC-I69 below |
| TC-I70 (`--include-tools=` form and the local-only warning beside `all`, issue #1363) | Unit-tested in `tests/test_server.py`. Live QA starts a real server, as for TC-I69 — see TC-I70 below |
| TC-I71 (tool groups and the `default` set, issue #1364) | The selection, the group guards (the `default` snapshot, the caps, disjoint names) and the alias registration are unit-tested in `tests/test_tool_groups.py`, registration at import in fresh interpreters. Live QA starts a real server, since `instructions`, the startup line and auth-status only show there — see TC-I71 below. The deprecated-alias path has no live case: `RENAMED_TOOLS` is empty until the first rename lands, so it's unit-tested against a real `MCPServer`. The same holds for #1209's `deprecated_tool` and `renamed_params` (`tests/test_deprecation.py`, through mcp's own `call_tool`) until a tool uses one; the rename tickets that apply them add the live cases |
| TC-I74 (tool search, issue #1750) | Registration, search, availability, the runners' refusals and their match with a registered tool's validation, results and errors are unit-tested in `tests/test_tool_search.py`, registration at import in fresh interpreters. Live QA starts a real server and runs real hidden tools through the runners, since the client-visible results only show there — see TC-I74 below |
| TC-I75 (default tool set per client, issue #1751) | The views, the client-name lookup, the middleware's logging and the unknown-tool refusal are unit-tested in `tests/test_client_views.py`, and each client's list and calls end to end through mcp's `Client`, in process and over streamable HTTP, in a fresh interpreter. Live QA drives a real stdio and a real SSE server with two client names, since a real client's handshake and transport only show there — see TC-I75 below |
| TC-I76 (runner notes in `default` docstrings, issue #1768) | Every `default` tool's pointer to a tool the default view hides is checked for the right runner note (`run_read_tool` for a read-only tool, `run_tool` for one that changes data or writes local files) by `tests/test_tool_search.py::TestDefaultDocstringsNameTheRunner`, with the descriptive mentions it exempts pinned by phrase. Live QA reads the descriptions a real client off the lazy-loading list is sent and runs two of the pointed-to tools through their runners, since only that shows the note leads somewhere — see TC-I76 below |
| TC-I77 (bundle Local file access setting, issue #1770) | `tests/test_mcpb_manifest.py` fills in the manifest's env as the reference host does and runs it through `resolve_policy` for each mode, a folder taken whole and `roots` with no folder; `tests/test_local_files.py` covers `LOCAL_FILE_ROOT` itself. Live QA runs the built bundle through uv with each setting, after a real consent, since only a signed-in server reaches `run_tool`'s refusal and an upload — see TC-I77 below |
| TC-I78 (`unregistered_tools` under `off`, issue #1778) | `tests/test_server.py::TestUnregisteredToolsAtImport` reads `local_file_access.unregistered_tools` in fresh interpreters for each selection, `TOOL_SEARCH=off` included (the one case it's empty), and `TestLocalOnlyRegistration` covers the registration side. Live QA runs the built bundle with each **Enabled tools** value the install dialog can take, since the bundle's env only shows there — see TC-I78 below |
| TC-I88 (bundle Gmail sending setting, issue #1397) | `tests/test_mcpb_manifest.py` fills in the manifest's env as the reference host does and runs it through `_gmail_send_mode` for the default, each mode and an unknown value. Live QA sends through the built bundle in each mode, since only that shows what reaches a mailbox — see TC-I88 below |
| TC-I89 (Compose passes `ENABLED_TOOLS`, issue #1369) | `tests/test_docker_compose.py` pins the name-only entry. Live QA runs Compose with the value in each `.env`, since the precedence between them is Compose's and the container's — see TC-I89 below |
| TC-I68 (MCP Bundle install and OAuth, issue #1036) | `manifest.json`'s identity and `user_config` wiring, the build's version stamping, and its staging of committed files from an allowlist are unit-tested in `tests/test_mcpb_manifest.py`. The `MCP Bundle` workflow packs the bundle and installs it with uv on every PR that touches it. Consent needs a person at a browser, and the Claude Desktop install needs macOS with Claude Desktop, so both are manual — see TC-I68 below |

---

## Cache behavior

### TC-I01: Structure cache TTL — stale entry causes re-fetch

**Setup**
Set `CACHE_TTL=10` (10 seconds) in your server config, restart the server.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}, wait 15 seconds, then list them again"

**Checks**
- First call: cache miss, API fetch, result cached
- Second call (after TTL): cache miss again, fresh API fetch
- Logs show two separate API calls
- Restore `CACHE_TTL` to default (1800) after this test

**Result (2026-09-04) ⏭️ SKIP**
requires CACHE_TTL=10 + server restart — pre-approved, unit-tested (tests/test_cache.py TTL expiry)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a CACHE_TTL/CACHE_DB_PATH change or a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `CACHE_TTL=10` on the process only (scratch `CACHE_DB_PATH`), `list_sheets` on the copy, 15 s wait, `list_sheets` again: log has `Cached 3 sheets` twice with one `Cache TTL expired` between and 0 `Cache hit` — two separate fetches. No restore needed (process env only).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA server** — `CACHE_TTL=10` on the process only (scratch CACHE_DB_PATH), `list_sheets` on the shard copy, 15 s sleep, `list_sheets` again: log has `Cached 3 sheets` at 15:41:18, `Cache TTL expired ... marking dirty` at 15:41:33, then a second `Cached 3 sheets`; 0 `Cache hit`. Both calls returned Sales/Notes & Misc/Empty. No restore needed (process env only).

---

### TC-I02: SQLite WAL mode — concurrent reads during a write

**Setup**
This is a timing-dependent test needing two genuinely simultaneous requests to one server, which a single client session can't produce. Run it via the two-subagent `mkdir`-barrier procedure in [`docs/qa/run.md`](../run.md) §"Running true-concurrency test cases" — subagent `a` issues the write (`update_cells` to `Empty!A1`), subagent `b` the read (`get_sheet_data` on `Sales!A1:C3`), both released from the barrier together, looped 20–50×.

**Checks**
- Read does not block or error while write is in progress
- Both calls return valid responses on every iteration
- No SQLite locking error (`database is locked` / `SQLITE_BUSY` / `OperationalError`) in any `result-b-*` file, and none in the server `LOG_FILE` over the run window if it's reachable

**Result (2026-09-04) ✅ PASS**
Two-subagent mkdir-barrier procedure, mcp-gee-sweet-kai-sa, 25 iterations: subagent a wrote a per-iteration sentinel to Empty!A1 (25/25 succeeded), subagent b concurrently read Sales!A1:C3 (25/25 succeeded, zero database is locked / SQLITE_BUSY / OperationalError / empty / SSL errors). LOG_FILE grepped over the run window for locking errors — none found. #280 WAL busy_timeout fix holds under 25 concurrent write+read pairs.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Two-subagent barrier, 20/20 iterations: every write succeeded, every concurrent read returned data, 0 "database is locked" in the log.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz conducting two barrier workers on `kai-sa` (main checkout, f98c67b7), N=20** — Worker a: `update_cells(fixture, Empty!A1, [["QA-I02-<i>"]])`; worker b: `get_sheet_data(fixture, Sales!A1:C3)`, released together each iteration. All 20 writes report `updatedCells: 1`; all 20 reads return the seed rows; no `database is locked`/`SQLITE_BUSY`/connection error in any response, and none in the server's `LOG_FILE` over the run window. Empty!A1 cleared afterwards.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, Aziz on `kai-sa` (two barrier subagents)** — 20 iterations over 108 s on a throwaway copy of the fixture: worker a `update_cells(Empty!A1, [["QA-I02-<i>"]])`, worker b `get_sheet_data(Sales!A1:C3)` on the same spreadsheet. All 20 writes returned `updatedCells: 1`; all 20 reads returned the expected rows with no `database is locked`/`SQLITE_BUSY`/SSL error. `Empty!A1` read back `QA-I02-20` afterwards. Server LOG_FILE not configured for kai-sa, so the log grep was not run; the response-level checks cover the failure mode (run.md).

---

### TC-I03: CACHE_DB_PATH env var respected

**Setup**
Set `CACHE_DB_PATH=/tmp/qa_test_cache.db` and restart the server.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- File `/tmp/qa_test_cache.db` is created (check with `ls /tmp/qa_test_cache.db`)
- The default path (`mcp-gee-sweet/cache.db` in the user's cache directory; `/tmp/mcp_gee_sweet.db` before 0.9.3) is NOT used
- Restore `CACHE_DB_PATH` to default after this test

**Result (2026-09-04) ⏭️ SKIP**
requires CACHE_DB_PATH env + restart — pre-approved, unit-tested (tests/test_cache.py db_path override)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a CACHE_TTL/CACHE_DB_PATH change or a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `CACHE_DB_PATH=<scratch>/i03/qa_test_cache.db` (scratch path instead of `/tmp`): the file was created, the log's only `cache opened` line names it, and the default `~/Library/Caches/mcp-gee-sweet/cache.db` mtime was unchanged across the run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA server** — `CACHE_DB_PATH=<scratch>/i03/qa_test_cache.db` (scratch path instead of /tmp): the file was created (0600), and the log's only `cache opened` line names it. The default `~/Library/Caches/mcp-gee-sweet/cache.db` is in use by other live team servers, so its mtime can't be attributed; the log is the evidence the default wasn't opened.

---

### TC-I04: Cache persists across server restarts

**Prompt** (step 1 — warm the cache)
> "Summarize {SPREADSHEET_ID}"

**Setup** (step 2)
Restart the MCP server (`docker compose restart mcp-gee-sweet` or stop/start `uv run`).

**Prompt** (step 3 — check cache)
> "Summarize {SPREADSHEET_ID} again"

**Checks**
- After restart, second call shows `cache hit` in logs (SQLite file survived restart)
- Data returned matches what was cached before restart
- 🔍 **Product decision:** stale cache after restart is a known trade-off; note whether this is acceptable for the use case

**Result (2026-09-04) ⏭️ SKIP**
requires server restart to test cache persistence — pre-approved (SQLite file property, not server)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a CACHE_TTL/CACHE_DB_PATH change or a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on two throwaway stdio SA servers** — Same scratch `CACHE_DB_PATH`. Server 1: `get_multiple_spreadsheet_summary([copy])` fetched and cached (4 `Cached ` lines). Server 1 stopped, server 2 started: the same call logged `Sheet data cache hit` for all 3 sheets (0 new `Cached` lines) and returned identical data (Sales headers Product/Q1/Q2/Q3, 4 rows; Notes & Misc 1 row; Empty). 🔍 Serving the persisted entry after restart is acceptable here: the modifiedTime check still guards it (TC-I23).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on two throwaway stdio SA servers** — Same scratch CACHE_DB_PATH for both. Server 1: `get_multiple_spreadsheet_summary([copy])` fetched and cached (4 `Cached` lines). Server 1 exited, server 2 started: the same call logged `Sheet data cache hit` for all 3 sheets and 0 `Cached` lines, and returned byte-identical content (Sales headers Product/Q1/Q2/Q3). 🔍 Serving the persisted entry after restart is acceptable, given the modifiedTime guard — but see TC-I23 for how weak that guard is for Sheets edits.

---

### TC-I22: `set_cache_ttl`/`get_cache_ttl` — runtime TTL change takes effect without restart (issue #99)

**Prompt** (step 0 — record the starting TTL, to restore later)
> "What's the current cache TTL?"

**Prompt** (step 1 — warm the cache, default TTL)
> "List the sheets in {SPREADSHEET_ID}"

**Prompt** (step 2 — lower the TTL at runtime)
> "Set the cache TTL to 3 seconds"

**Prompt** (step 3 — confirm the new TTL is readable back)
> "What's the current cache TTL now?"

**Prompt** (step 4 — confirm the new TTL is honored)
> "Wait 5 seconds, then list the sheets in {SPREADSHEET_ID} again"

**Checks**
- Step 0 returns `{"ttl_seconds": 1800}` (the default, assuming no prior test left it changed)
- Step 2 returns `{"ttl_seconds": 3}`
- Step 3 returns `{"ttl_seconds": 3}` — `get_cache_ttl` reflects the change immediately
- Step 1's call is a cache miss (cold or expired from a prior test) — API fetch, result cached
- Step 4's call is a cache miss too, despite no server restart between steps — confirms the lowered TTL applied to the already-cached entry once evaluated, not just newly stored ones
- Restore the TTL after this test: `"Set the cache TTL to 1800"`

**Result (2026-07-08) ✅ PASS**
Ran all 5 steps live against `TEST_SPREADSHEET_ID`. Step 0: `get_cache_ttl` → `{"ttl_seconds": 1800}`. Step 1: `list_sheets` cache miss, warmed. Step 2: `set_cache_ttl(3)` → `{"ttl_seconds": 3}`; log emitted `WARNING mcp_gee_sweet.tools.cache Cache TTL changed process-wide 1800s -> 3s (affects all concurrent sessions)`. Step 3: `get_cache_ttl` → `{"ttl_seconds": 3}`, immediate readback confirmed. Step 4: after a 5s wait, `list_sheets` again — log showed `Cache TTL expired for <id>, marking dirty` followed by a fresh `Cached 4 sheets`, confirming the lowered TTL applied retroactively to the already-cached entry. Restored TTL to 1800 (`get_cache_ttl` confirmed).

**Result (2026-09-04) ✅ PASS**
Step 0 `get_cache_ttl` → `{"ttl_seconds":1800}`. Step 2 `set_cache_ttl(3)` → `{"ttl_seconds":3}`; log emitted `WARNING mcp_gee_sweet.tools.cache Cache TTL changed process-wide 1800s -> 3s (affects all concurrent sessions)`. Step 3 `get_cache_ttl` → `{"ttl_seconds":3}` (immediate readback). Step 4 (after ~5s wait): log showed `DEBUG mcp_gee_sweet.cache Cache TTL expired for {SPREADSHEET_ID}, marking dirty` then a fresh `list_sheets` 200 — lowered TTL applied retroactively to the already-cached entry, no restart. Restored: `set_cache_ttl(1800)` → `WARNING ... 3s -> 1800s`; `get_cache_ttl` → `{"ttl_seconds":1800}`. (Step-1 cold-miss check not isolatable — entry was already warm from TC-I21 on the shared process; step-4 retroactive-expiry is the load-bearing #99 behavior and is confirmed.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-10-20) ⚠️ PARTIAL — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account): step 0 → 1800; step 1 was a hit (warmed by TC-S23), so its miss check couldn't be seen; `set_cache_ttl(3)` → 3 with the process-wide warning; readback 3; after 5 s `Cache TTL expired for <copy>, marking dirty` and a re-fetch. Restored to 1800.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on `kit`** — Step 0 → `{"ttl_seconds":1800}`. `refresh_cache(copy)` first, so step 1's `list_sheets` was a miss (`Cached 3 sheets` 20:36:37). Step 2 → `{"ttl_seconds":3}` with `WARNING ... Cache TTL changed process-wide 1800s -> 3s`. Step 3 → 3. Step 4 (5 s later): `Cache TTL expired for <copy>, marking dirty` then `Cached 3 sheets` (20:36:58). Restored to 1800 (`get_cache_ttl` → 1800). Note: my first step-4 attempt ran in parallel with the wait (harness ran the batched calls concurrently) and logged a `Cache hit`; I redid step 4 sequentially, as recorded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** (harness rather than the shared `sa` server, so the process-wide TTL change touched no other client) — Step 0 `{"ttl_seconds": 1800}`; step 1 `list_sheets` miss (`Cached 3 sheets` 15:42:01, fresh DB); step 2 `{"ttl_seconds": 3}` with `WARNING ... Cache TTL changed 1800s -> 3s (for every client under stdio and streamable-http; for this connection only under SSE)`; step 3 `{"ttl_seconds": 3}`; step 4 after 5 s: `Cache TTL expired ... marking dirty` then `Cached 3 sheets`. Restored to 1800 (read back 1800).

---

### TC-I23: `CACHE_VALIDATE_MODIFIED_TIME` — external edit invalidates cache before TTL expires (issue #99)

**Background:** by default, a sheet-structure/data cache hit is checked against the spreadsheet's head Drive revision (`revisions.get(revisionId="head")`) before being served. This matters specifically for edits that don't go through this MCP session's own write tools (which already call `mark_dirty` immediately) — e.g. another Claude session, or a person editing the file directly in the Sheets UI. Until #1790 the check read Drive's `modifiedTime`, which lags a Sheets edit by up to ~3 minutes (the ankylosaurus FAILs below); the head revision moves at once (checked live, #1790).

**Setup**
1. Run the server at DEBUG (`DEBUG_LEVEL=DEBUG`) with the default `CACHE_TTL` and `CACHE_VALIDATE_MODIFIED_TIME`, as an identity that can edit {SPREADSHEET_ID}.
2. Warm the cache: `list_sheets(spreadsheet_id={SPREADSHEET_ID})`, twice; the second call logs `Cache hit`.
3. Outside the MCP tools (no `mark_dirty`): from a fresh interpreter with the same identity's credentials, rename one tab with a Sheets API `spreadsheets.batchUpdate` `updateSheetProperties` request. The Sheets UI through Playwright works too.

**Prompt** (within 2 seconds of step 3)
> `list_sheets(spreadsheet_id={SPREADSHEET_ID})`

**Checks**
- The renamed sheet's new title is in the result, on this first call after the edit, even though `CACHE_TTL` hasn't elapsed since step 2
- The log shows `Source modified since cache for <id>, marking dirty`, then `Cached N sheets`: the version path, not `Cache TTL expired`
- A further `list_sheets` with no edit between logs `Cache hit` again: an unchanged spreadsheet is still served from the cache
- Repeat steps 3 and the prompt three times, renaming the tab back on the last: every immediate call shows the new name (the old `modifiedTime` check passed only when Drive happened to catch up quickly)

**Cleanup:** rename the sheet back to its original name.

**Result (2026-07-08) ✅ PASS**
Warmed the structure cache via `list_sheets("BrandNew"...)`, then used Playwright to rename the "BrandNew" tab to "BrandNewRenamedQA" directly in the Sheets UI. Immediate `list_sheets` call (no wait, `CACHE_TTL` at default 1800s) returned the new name. Log showed `DEBUG mcp_gee_sweet.cache Source modified since cache for <id>, marking dirty` — the modifiedTime-mismatch path, distinct from the `Cache TTL expired` path — immediately followed by a fresh `Cached 4 sheets`. Renamed back via Playwright; confirmed reverted.

**Supplementary live check (2026-07-08) — cache-poisoning regression from code review, not a scripted TC:** the code review on this PR's first pass (before the `6d4a59b` fix) found that `_get_sheet_id` (backing ~11 write-path tools: `add_rows`, `rename_sheet`, `format_cells`, etc.) called `fetch_sheets()` without `drive_service`, storing the shared structure-cache row with `modified_time=None` — silently disabling staleness detection for *all* subsequent readers of that spreadsheet, including `list_sheets`. Verified the fix closes this end-to-end: `refresh_cache` (cold) → `freeze(sheet="EmptyRenamedQA")` (write-path call, cache MISS/STORE) → renamed "EmptyRenamedQA" back to "Empty" via Playwright → `list_sheets` (read-path, no explicit refresh) immediately returned `"Empty"`, with the log showing `Source modified since cache... marking dirty` right after the write-path's own store. Confirms the write-path cache entry now carries a valid `modified_time`, so it no longer poisons reads by other tools.

TC-I22/TC-I23 (issue #99) are the only mandatory live QA cases for this PR (see `git diff origin/develop...HEAD -- docs/qa/tests/`). No existing test case directly exercises the `_get_sheet_id`/write-path fix or `get_multiple_spreadsheet_summary`'s per-sheet `modified_time` fix — the supplementary check above covers the more severe of the two live; the `get_multiple_spreadsheet_summary` gap is lower-risk (confirmed correct by code trace + unit tests, not independently live-verified here).

**Result (2026-09-04) ⏭️ SKIP**
Requires an edit to the fixture spreadsheet made OUTSIDE this process's tool surface (Playwright tab-rename) to bump Drive modifiedTime without calling mark_dirty. Unsafe this pass: other shards were concurrently issuing `update_cells` against the same fixture (seen in live log), and HARD RULE limits me to `mcp__mcp-gee-sweet-sa__` so I can't use another server process as the external editor either. Unit-tested (tests/test_cache.py modified-time path) + live-passed 2026-07-08.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on `kit`** — Warm cache (`Cached 3 sheets` 20:36:58, TTL 1800). External edit with a fresh-interpreter Sheets API script (SA in place; not an MCP tool, so no `mark_dirty`) renaming the copy's `Empty` tab to `EmptyRenamedS6`; no browser needed. `list_sheets` immediately returned `["Sales","Notes & Misc","EmptyRenamedS6"]`; log `Source modified since cache for <copy>, marking dirty` then `Cached 3 sheets` (the modifiedTime path, distinct from `Cache TTL expired`). The files.get request itself isn't logged by URL; the `Source modified` decision line is the evidence. Renamed back to `Empty`.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard M on throwaway stdio SA servers** — External edit = fresh-interpreter Sheets API script (SA key in place, not an MCP tool) renaming the copy's `Empty` tab; no browser needed. Three runs: (1) rename, then `list_sheets` 0.2 s later → stale `Empty` (`Cache hit`); (2) fresh DB, rename, `list_sheets` at +0 s, +5 s, +30 s → all stale `Cache hit`; (3) fresh DB, rename at 15:47:00, then `list_sheets` + a Drive `files.get(modifiedTime,version)` every ~13 s: Drive's `modifiedTime` stayed at the previous edit's value (version 8) until ~15:48:19, and `list_sheets` served the old name for ~80 s, until the log showed `Source modified since cache for <copy>, marking dirty` then `Cached 3 sheets` and the new name. So the mechanism works, but only once Drive's `modifiedTime` catches up, which lagged the Sheets edit by ~80 s here and by 2–3 min for the earlier renames (version stayed 6 while two later renames landed). The check's "reflected even though TTL hasn't elapsed — invalidated immediately" doesn't hold. Same Drive-lag class that PR #1548 fixed for Docs by switching to `revisionId`; no issue found for Sheets (`gh issue list --search "modifiedTime ... cache"` → only closed #99/#1032/#1483). UNFILED. The ornithomimus PASS likely caught a first edit after a quiet period. Tab renamed back to `Empty`.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard P (stdio OAuth server from the worktree, worktree token in place, scratch `CACHE_DB_PATH`, DEBUG log, default TTL; external edit = Sheets API `updateSheetProperties` from a fresh interpreter with the worktree's OAuth token loaded in memory; Drive `files.get(modifiedTime,version)` read the same way; shard copy, tab `Empty`)** — Times UTC.
- Attempt 1 (first edit ~80 s after the copy was made): warm 03:57:06; Drive before `03:55:49.540Z` v5; rename 03:57:08. Immediate `list_sheets` (+0.2 s) → **stale** `Empty` (`Cache hit`). +15.3 s: Drive already `03:57:08.476Z` v6, log `Source modified since cache ..., marking dirty`, new name shown. New name after ≤15 s; Drive's modifiedTime moved within ≤15 s.
- Attempt 2: warm 04:00:51 (fresh fetch); Drive before `03:57:25.623Z` v8; rename 04:00:52. Immediate → **stale** (`Cache hit`); every 15 s poll stale (`Cache hit` ×9, Drive still v8) until +139.9 s, when Drive showed `04:00:52.281Z` v9 and the name appeared. New name after ~140 s; Drive's modifiedTime moved between +124 s and +140 s (its value is stamped at the edit time, but it only became visible then).
- Attempt 3: warm 04:06:50; Drive before `04:03:14.503Z` v11; rename 04:06:51. Immediate → **stale**; stale through +140 s; at +155.6 s Drive `04:06:51.894Z` v12 and the new name. New name after ~156 s; Drive's modifiedTime moved between +140 s and +156 s.
- Each rename-back likewise took 175–185 s to show in Drive's modifiedTime.

The mechanism works (`Source modified since cache` fires as soon as Drive's modifiedTime moves) but the check "reflected ... invalidated immediately" failed on all three immediate calls: Drive's modifiedTime lags a Sheets edit by up to ~2.5 min, during which `list_sheets` serves the pre-edit tab names. Meanwhile a fresh fetch saw the edit at once (during attempt 2, TC-I63's separate servers read `P-I23-2` via `spreadsheets.get` at ~04:01). Confirms shard M's finding on the OAuth identity; same lag class PR #1548 fixed for Docs with `revisionId`. No issue found (`gh issue list --search "modifiedTime sheet cache lag"` → none; M's search found only closed #99/#1032/#1483). **UNFILED.** The second check (a logged lightweight `files.get` before the decision) couldn't be confirmed: the DEBUG log names no `files.get` request, only its outcome (`Source modified since cache ...` on a mismatch, `Cache hit` otherwise). Tab renamed back to `Empty` (final `list_sheets`: Sales / Notes & Misc / Empty).

**Result (2026-12-08) ✅ PASS — PR #1820 QA round 1 (Kit), `19bec925`, `mcp-gee-sweet-kit` (OAuth) at DEBUG, default TTL; outside edit = fresh-interpreter Sheets API `updateSheetProperties` with the slot's OAuth token; copy of the fixture via `copy_file`** — Warm: `list_sheets` ×2 (sent in parallel, both `Cached 3 sheets`), then a third logged `Cache hit: 3 sheets`. Three renames (`Empty`→`Empty-I23-a`→`Empty-I23-b`→`Empty`), each followed at once by `list_sheets`: all three returned the new name on that first call, each logging `Source modified since cache for <copy>, marking dirty` then `Cached 3 sheets` (never `Cache TTL expired`). Before the run, a separate fresh-interpreter probe on another copy: the head revision moved on 5 of 5 value edits and on a format-only edit, read straight after each, while Drive's file `modifiedTime`/`version` stayed put; two reads with no edit between returned the same head. The head also reads for both identities on the Shared Drive fixture. Copy deleted.

**Result (2026-12-08) ✅ PASS — PR #1820 QA round 2 (Kit), `e27b606e`, `mcp-gee-sweet-kit` (OAuth) after reconnect, same setup as round 1, on a fresh copy** — Rename `Empty`→`Empty-I23-r2` from a fresh interpreter; the next `list_sheets` returned the new name and logged `Source modified since cache for <copy>, marking dirty` then `Cached 3 sheets`. A further `list_sheets`, sent alone, logged `Cache hit: 3 sheets`. Copy deleted.

---

### TC-I24: Concurrent tool calls don't corrupt each other's responses (issue #183)

**Background:** #183 converted the entire tool layer to `async def`, running each Google API call via `asyncio.to_thread()` so multiple calls can execute in real OS threads simultaneously — both within one gather()-restructured tool call and across two separate, simultaneous client requests. The shared `sheets_service`/`drive_service`/etc. objects built once at server startup carry a single `httplib2`-based transport that isn't safe for concurrent use by itself; the fix (`auth.thread_http()`) gives each thread its own transport, built from the shared credentials, passed via `execute(http=...)` at every call site. This is the one thing the mocked unit test suite structurally cannot verify — mocks don't exercise a real shared transport, so a regression here (e.g. someone reverts to the shared service objects' default transport "for simplicity") would pass every unit test and still corrupt live responses under load.

**Setup**
A single client session awaits each tool result before issuing the next, so it cannot hold two requests in flight — running both calls "back-to-back" in one session does **not** produce true concurrency. Run this via the two-subagent `mkdir`-barrier procedure in [`docs/qa/run.md`](../run.md) §"Running true-concurrency test cases": subagent `a` calls `get_sheet_data` on `{SPREADSHEET_ID}` / `Sales!A1:C3`, subagent `b` calls `get_sheet_data` on a **second, distinct** spreadsheet + range with different known values, both released from the barrier together, looped 20–50×.

**Checks**
- On every iteration, `result-a-*` contains only `{SPREADSHEET_ID}`'s data and `result-b-*` only the second spreadsheet's — no row from one appears in the other's file
- No result on any iteration is empty, truncated, or an SSL/connection error (`record layer failure`, `Connection reset by peer`, `Remote end closed connection without response`) — any of these is the signature of the two concurrent `.execute()` calls interfering with a shared transport

**Note:** also implicitly covered by TC-D177/TC-D178/TC-D179/TC-R36/TC-R37 above, each of which forces several genuinely concurrent `.execute()` calls within a single gather()-restructured tool and checks per-item attribution. This case adds the cross-request angle (two separate tool calls, not one batched call) that those don't cover.

**Result (2026-09-04) ✅ PASS**
Two-subagent mkdir-barrier procedure, mcp-gee-sweet-kai-sa, 25 iterations, two distinct spreadsheets. 24/25 (subagent a) and 23/25 (subagent b) valid data points after self-inflicted param-syntax errors in the first 1-2 iterations self-corrected (not transport errors). Every result-a-* held only {SPREADSHEET_ID} data, every result-b-* only the second spreadsheet's — zero cross-contamination across 47 valid calls, zero SSL/connection-error signature (record layer failure / Connection reset by peer / Remote end closed connection). #183 shared-transport fix holds.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Two-subagent barrier, 20/20 iterations on kai-sa: no cross-contamination, no SSL/connection errors (server pre-warmed to rule out the stale-connection defect).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz conducting two barrier workers on `kai-sa` (main checkout, f98c67b7), N=20** — Worker a: `get_sheet_data(fixture, Sales!A1:C3)`; worker b: the same range on a throwaway copy rewritten to `I24-B-*` values. All 20 `result-a` files hold only the fixture's Product/Widget/Gadget rows, all 20 `result-b` only the `I24-B-*` rows; no cross-contamination, no empty or truncated result, no SSL/connection error. The access log shows each pair completing 40–360 ms apart, so both requests were in flight together each iteration.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, Aziz on `kai-sa` (two barrier subagents, run.md §"Running true-concurrency test cases")** — 20 iterations, `go-1`…`go-20` released over 113 s. Worker a read the fixture `Sales!A1:C3`, worker b a throwaway copy whose `Sales!A1:C3` was rewritten to different values (CopyItem/X1/X2, Bolt 7 8, Nut 9 10). All 20 a-results held only the fixture rows and all 20 b-results only the copy rows; no empty, truncated or SSL/connection-error result. Each worker issued its call straight after its spin released. Overlap not confirmed from an access log: kai-sa's `ACCESS_LOG_FILE` is not set in the team config.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Ran as two SDK `sse_client` sessions on one fresh SSE server at the PR head (`ENABLED_TOOLS=all`), each iteration's two `get_sheet_data` calls sent together with `asyncio.gather`, instead of two barrier subagents on the slot server (parallel shards had none to spare): session a read `{SPREADSHEET_ID}` `Sales!A1:C3`, session b a throwaway spreadsheet rewritten to `I24-B-*` values (deleted after). 25 of 25 iterations: every a-result held only Product/Widget/Gadget, every b-result only the `I24-B-*` rows; the client-side timings overlapped in all 25 pairs; no empty, truncated or SSL/connection-error result, and no such signature in the server's stderr. (`CACHE_DB_PATH=:memory:`, so after the first read each call still made its revision-check request to Google.)

---

### TC-I25: `server://auth-status` resource resolves lifespan context (issue #363)

**Background:** Both `server.py` resources previously called `mcp.get_lifespan_context()`, which never existed on `FastMCP` (confirmed absent as far back as `mcp==1.27.1` — not a regression from #350's SDK bump). Every read raised `'FastMCP' object has no attribute 'get_lifespan_context'`. Fixed to use `mcp.get_context().request_context.lifespan_context`, the same path every tool already uses via `ctx.request_context.lifespan_context`. This reproduces the exact regression scenario, not just a happy-path spot check.

**Setup**
Server running with any auth method.

**Action**
Read the resource `server://auth-status` from this server with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- No `AttributeError` / `'FastMCP' object has no attribute 'get_lifespan_context'`
- Returns valid JSON with `auth_method` matching the server's actual configured auth method

**Result:** ✅ PASS (2026-07-19, mcp-gee-sweet-sky, oauth). `{"auth_method": "oauth", "can_create_in_personal_drive": true, "limited_tools": [], "reason": null}` — no AttributeError, `auth_method` matches configured oauth.

**Note (#447):** the flat `"reason"`/`"alternatives"` fields shown in the Result above no longer exist — see TC-I27 for the current per-limitation `"limitations"` shape. This case's own checks (no AttributeError, `auth_method` matches) are unaffected by that schema change and don't need re-running.

**Note (#175):** the mcp v1→v2 SDK migration replaced the underlying mechanism this case exercises — `MCPServer` (mcp v2) dropped `get_context()` entirely, with no replacement for a static (non-templated) resource like this one (Context injection raises `ValueError` outright there, confirmed live against mcp==2.0.0). `get_auth_status` now reads a process-wide singleton (`auth.get_lifespan_context()`, set once by the lifespan) instead of going through Context at all. The 2026-07-19 Result above proved the old `mcp.get_context()` path worked; it does not prove this new path works against the real SDK.

**Result (2026-08-21, mcp-gee-sweet-sky, oauth, mcp==2.0.0):** ✅ PASS — live re-verification post-#175 migration. `{"auth_method": "oauth", "is_service_account_identity": false, "can_create_in_personal_drive": true, "limited_tools": [], "limitations": []}` — no AttributeError/ValueError, `auth_method` matches configured oauth. Confirms `auth.get_lifespan_context()` resolves the real lifespan-set module state through the actual resource-read protocol against the real SDK, not just against the unit tests' mocked `auth.get_lifespan_context()`.

**Result (2026-09-04) ✅ PASS**
`server://auth-status` read through the real SDK resource dispatch (`MCPServer.read_resource("server://auth-status")`, mcp==2.0.0) inside the real `spreadsheet_lifespan` under `AUTH_METHOD=service_account`: returned valid JSON, no AttributeError/ValueError, `auth_method: "service_account"` matches configured. Exercises the #175/#363 static-resource path (`get_lifespan_context()` singleton, no `get_context()`). Cross-checked: `_auth_status_json("oauth")` full-access branch → `limited_tools:[]`, `limitations:[]`. NOTE: no `ReadMcpResourceTool` in this session, so this is the SDK's in-process `read_resource` dispatch, not a JSON-RPC wire read.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio servers** — Real JSON-RPC `read_resource` over SDK stdio: SA server → valid JSON, `auth_method: "service_account"`; OAuth server (worktree token in place) → `auth_method: "oauth"`. No AttributeError/ValueError.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA servers** — Real JSON-RPC `read_resource` over SDK stdio: valid JSON, `auth_method: "service_account"` (also `service_account` on the CREDENTIALS_CONFIG and SERVICE_ACCOUNT_PATH servers, `adc` on the ADC server, `none` on the degraded ones — each matches its configured method); no AttributeError anywhere. The OAuth variant isn't re-run here (OAuth deferred to Aziz); one check of a matching method suffices for this case.

---

### TC-I27: `server://auth-status` reports per-tool limitation categories, not one shared reason (issue #447)

**Background:** `_auth_status_json` used to attach a single `reason`/`alternatives` string to every tool in `_SA_LIMITED_TOOLS`, written specifically around the storage-quota failure class (`create_spreadsheet`, `create_doc`, `copy_file`, the upload tools, `sync_folder`). `transfer_ownership` (#140) fails for a different reason — no personal Drive *identity*, not a quota problem — so it was left off that list entirely rather than get an inaccurate reason attached to it. Fixed by splitting `_SA_LIMITATIONS` into categories, each with its own `tools`/`reason`/`alternatives`, so `limited_tools` (flattened across categories, for a quick membership check) and the new `limitations` array (the categorized detail) both include `transfer_ownership` with text that's actually true for it. `alternatives` for this category deliberately does not mention ADC — see #506, filed alongside this fix, for why ADC can't be assumed to always fix a personal-Drive-identity limitation.

**Setup**
Server running with `AUTH_METHOD=service_account` (e.g. `mcp-gee-sweet-sa` / `mcp-gee-sweet-kai-sa`).

**Action**
Read the resource `server://auth-status` from that server with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- `limited_tools` includes `"transfer_ownership"` alongside the existing quota-limited tools
- `limitations` is a list of ≥2 entries, each with `category`, `tools`, `reason`, `alternatives`
- The entry with `category: "no_personal_drive_identity"` has `tools == ["transfer_ownership"]`, its `reason` mentions "identity" (not "storage quota"), and its `alternatives` does not mention ADC
- The entry with `category: "no_drive_storage_quota"` contains the original 7 tools and does not contain `transfer_ownership`. Since #892 it also holds `create_doc_from_file`, `export_revision`, `import_csv_to_sheet` and `insert_local_images` (11 in all; TC-I84)
- A full-access auth method (`oauth`/`adc`) still returns `limited_tools: []`, `limitations: []`

**Result (2026-08-04, mcp-gee-sweet-kit, oauth):** ⚠️ PARTIAL on the full-access check only — `{"auth_method": "oauth", "can_create_in_personal_drive": true, "limited_tools": [], "limitations": []}`. The other four checks are **pending** — they require a `service_account`-authed server, and Kit's own dedicated server (`mcp-gee-sweet-kit`) is OAuth-only; per the team tool-boundary rule, QA doesn't call another role's `mcp-gee-sweet-<other>` server (`kai-sa`, or the standalone `mcp-gee-sweet-sa`) even when visible in the session's tool list. Needs a session with a service-account-authed server (Kai, via `mcp-gee-sweet-kai-sa`) to complete.
**Corrected (2026-10-17, #1044 audit):** only the full-access check ran; the other four were pending.

**Result (2026-09-04) ✅ PASS**
Same live service_account resource read as TC-I25. All checks: `limited_tools` includes `transfer_ownership`; `limitations` is a 2-entry list, each with category/tools/reason/alternatives; `no_personal_drive_identity` → `tools==["transfer_ownership"]`, reason mentions "identity" (not "storage quota"), alternatives has no ADC mention; `no_drive_storage_quota` → the original 7 tools (create_spreadsheet, create_doc, copy_file, upload_file, upload_local_file, upload_local_folder, sync_folder), excludes transfer_ownership; oauth/full-access branch → `limited_tools:[]`, `limitations:[]`.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
SA checks pass; the OAuth sub-check needs a different auth method.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio servers** — SA: `limited_tools` includes `transfer_ownership`; `limitations` has 3 entries, each with `category/tools/reason/alternatives`; `no_personal_drive_identity` tools == `["transfer_ownership"]`, reason mentions "identity", alternatives "Switch to OAuth (CREDENTIALS_PATH) for full tool coverage." (no ADC); `no_drive_storage_quota` = the original 7 (copy_file, create_doc, create_spreadsheet, sync_folder, upload_file, upload_local_file, upload_local_folder), no `transfer_ownership`. OAuth server (full access): `limited_tools: []`, `limitations: []`.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M on a throwaway stdio SA server** — SA: `limited_tools` (23) includes `transfer_ownership`; `limitations` has 3 entries, each with category/tools/reason/alternatives; `no_personal_drive_identity` tools == `["transfer_ownership"]`, reason "no personal Drive identity ...", alternatives "Switch to OAuth (CREDENTIALS_PATH) for full tool coverage." (no ADC); `no_drive_storage_quota` = the 7 tools (copy_file, create_doc, create_spreadsheet, sync_folder, upload_file, upload_local_file, upload_local_folder), no transfer_ownership. Didn't run: the last check (an OAuth/ADC server reports `limited_tools: []`) — needs OAuth or user ADC, deferred to Aziz.

**Result (2026-12-16) ✅ PASS — PR #1914 QA round 1 (Kit) @ ada96ca2, fresh stdio servers from the worktree.** SA (TC-I84 step 1's read): `limited_tools` includes `transfer_ownership`; `limitations` has 3 entries, each with category/tools/reason/alternatives; `no_personal_drive_identity` tools `["transfer_ownership"]`, reason "no personal Drive identity …", alternatives "Switch to OAuth (CREDENTIALS_PATH) for full tool coverage." (no ADC); `no_drive_storage_quota` holds the original 7 plus the 4 #892 added (11), no `transfer_ownership`. OAuth server: `limited_tools: []`, `limitations: []`.

**Result (2026-12-05) ✅ PASS (combined) — ankylosaurus release pass, shard P OAuth leg + shard M SA legs** — OAuth leg (throwaway stdio servers, worktree token in place, both `AUTH_METHOD` unset and `AUTH_METHOD=oauth`): auth-status `auth_method: "oauth"`, `limited_tools: []`, `limitations: []`. Shard M's SA checks all passed; with this leg every check has now run.

---

### TC-I28: `sync_folder` reports as a literal, exact `limited_tools` entry (issue #516)

**Background:** `_SA_LIMITATIONS`'s `no_drive_storage_quota` category carried `sync_folder` as `"sync_folder (upload and bidirectional directions)"` instead of the bare tool name — a string that predates PR #507's per-category restructuring and was carried forward unchanged. This silently defeats the field's own documented contract: a caller doing `"sync_folder" in status["limited_tools"]` (the exact membership check TC-I27's "original 7 tools" check doesn't itself perform literally) got `False` even though `sync_folder` genuinely is restricted under a service account. Fixed by using the bare tool name and moving the upload/bidirectional-only distinction into the category's `reason` text instead.

**Setup**
Server running with `AUTH_METHOD=service_account` (e.g. `mcp-gee-sweet-sa` / `mcp-gee-sweet-kai-sa`).

**Action**
Read the resource `server://auth-status` from that server with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- `"sync_folder" in limited_tools` is `True` (exact string match — not a substring like `"sync_folder (upload and bidirectional directions)"`)
- The `no_drive_storage_quota` entry's `reason` text mentions the upload/bidirectional-only distinction for `sync_folder`

**Result (2026-08-05, mcp-gee-sweet-sky, oauth):** ⚠️ PARTIAL on the full-access check only — `{"auth_method": "oauth", "can_create_in_personal_drive": true, "limited_tools": [], "limitations": []}`, confirming no crash/regression under oauth. Both `sync_folder`-specific checks are **pending** — same tool-boundary constraint as TC-I27: they require a `service_account`-authed server, and Sky's own dedicated server (`mcp-gee-sweet-sky`) is OAuth-only, so QA doesn't call `mcp-gee-sweet-kai-sa` (or the standalone `mcp-gee-sweet-sa`) even though visible in the session's tool list. Source inspected directly instead (`src/mcp_gee_sweet/server.py` `_SA_LIMITATIONS`): `no_drive_storage_quota.tools` now contains the bare `"sync_folder"` (no longer the old parenthetical string), and its `reason` ends with "For sync_folder, this only applies to its upload and bidirectional directions." — matches both checks by static read. Unit tests (`tests/test_server.py::TestAuthStatusResource::test_service_account_storage_quota_limitation`) also pass locally. Needs a session with a service-account-authed server (Kai, via `mcp-gee-sweet-kai-sa`) to complete live.
**Corrected (2026-10-17, #1044 audit):** only the full-access check ran; both `sync_folder` checks were pending.

**Result (2026-09-04) ✅ PASS**
Same live service_account resource read. `"sync_folder" in limited_tools` is exact-True (bare name, not the old `"sync_folder (upload and bidirectional directions)"` string). `no_drive_storage_quota` reason text ends: "For sync_folder, this only applies to its upload and bidirectional directions."

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `"sync_folder" in limited_tools` is exactly True (bare name); `no_drive_storage_quota` reason ends "For sync_folder, this only applies to its upload and bidirectional directions."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `sync_folder` is an exact entry of `no_drive_storage_quota.tools` (and so of `limited_tools`); reason ends "For sync_folder, this only applies to its upload and bidirectional directions."

---

### TC-I26: `spreadsheet://{id}/info` resource resolves lifespan context (issue #363)

**Background:** Same regression and fix as TC-I25, but for the resource that actually calls the Sheets API (`execute_in_thread` off `context.sheets_service`) — proves the fix works on the `async def` resource path too, not just the sync one.

**Setup**
Server running with any auth method.

**Action**
Read the resource `spreadsheet://{SPREADSHEET_ID}/info` from this server with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- No `AttributeError` / `'FastMCP' object has no attribute 'get_lifespan_context'`
- Returns valid JSON with `title` and a `sheets` array matching the spreadsheet's actual tabs

**Result:** ✅ PASS (2026-07-19, mcp-gee-sweet-sky, TEST_SPREADSHEET_ID). Returned `title: "mcp-gee-sweet-qa-fixtures"` and 4 sheets (`Sales`, `Notes & Misc`, `BrandNew`, `Empty`) matching the fixture's actual tabs — no AttributeError.

**Note (#175):** the mcp v1→v2 SDK migration changed how this resource reaches the lifespan context. `spreadsheet://{id}/info` is a template resource, and mcp v2 *does* support Context injection there (unlike the static `server://auth-status` resource in TC-I25) — `get_spreadsheet_info` now takes `ctx: Context` as an ordinary injected parameter instead of calling the now-removed `mcp.get_context()`. The 2026-07-19 Result above proved the old path worked; it does not prove this new injected-parameter path works against the real SDK.

**Result (2026-08-21, mcp-gee-sweet-sky, oauth, mcp==2.0.0):** ✅ PASS — live re-verification post-#175 migration, against `mcp-gee-sweet-qa-fixtures` (`{SPREADSHEET_ID}`). Returned `title: "mcp-gee-sweet-qa-fixtures"` and 4 sheets (`Sales`, `Notes & Misc`, `BrandNew`, `Empty`) matching the fixture's actual tabs — no AttributeError/ValueError. Confirms v2's native `ctx: Context` injection resolves the real lifespan context through the actual resource-read protocol against the real SDK.

**Result (2026-09-04) ⏭️ SKIP**
`spreadsheet://{id}/info` is a template resource; in-process `MCPServer.read_resource(...)` raises `ValueError: Context is not available outside of a request` by design (needs a live MCP request context), and this session has no `ReadMcpResourceTool` to do a real protocol read. Underlying path IS live-healthy: `mcp-gee-sweet-sa`'s `context.sheets_service` + `execute_in_thread` served every Sheets call this shard made. Unit test `tests/test_server.py::TestResourcesReadLifespanContext::test_get_spreadsheet_info_reads_sheets_service_via_injected_context` PASSES on release commit 756eb89; live-passed 2026-08-21 post-#175. Needs a resource-capable conductor session to close live.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — Wire `read_resource("spreadsheet://<copy>/info")` returned `title: "S6 fixture copy"` and sheets Sales / Notes & Misc / Empty with grid properties, matching the copy's tabs. No AttributeError/ValueError.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `read_resource("spreadsheet://<copy>/info")` returned `title: "M fixture copy"` and sheets Sales / Notes & Misc / EmptyX (the third tab was mid-TC-I23 rename at the time, matching the live state) with sheetId and gridProperties; no AttributeError.

---

### TC-I29: `server.json` registry manifest validates and the server is discoverable in the official MCP registry (issue #586)

**Background:** `server.json` at the repo root is a static manifest consumed by the `mcp-publisher` CLI and the official MCP registry (`registry.modelcontextprotocol.io`), not by the running `mcp-gee-sweet` server itself — there's no MCP tool call or prompt that exercises it. Structural consistency against `pyproject.toml`/`README.md` (server name, PyPI package identifier, the `mcp-name` ownership marker) is unit-tested in `tests/test_server_json.py`; this test case covers what only the real CLI and the real registry can confirm: schema validity, PyPI ownership verification via the `mcp-name` marker, and that the publish actually landed.

**Setup**
- `mcp-publisher` CLI installed (`brew install mcp-publisher`, or the curl-and-tar one-liner in the [publishing quickstart](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/quickstart.mdx)).
- `server.json`'s `packages[].version` (and top-level `version`) matches a version of `mcp-gee-sweet` actually published on PyPI, since ownership verification fetches that exact release's README from PyPI.
- Namespace `io.github.khuisman` authenticated via `mcp-publisher login github` (GitHub device-code flow).

**Action**
1. `mcp-publisher validate server.json` from the repo root.
2. `mcp-publisher publish` from the repo root.
3. `curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.khuisman/mcp-gee-sweet"`

**Checks**
- Step 1 reports `server.json is valid`, no schema errors.
- Step 2 succeeds (`✓ Successfully published`) — a failure here most often means the `mcp-name: io.github.khuisman/mcp-gee-sweet` marker isn't present (or isn't on its own line / isn't terminated by a boundary character) in the README of the exact PyPI release `server.json` points at.
- Step 3's JSON response includes a server entry with `name: "io.github.khuisman/mcp-gee-sweet"` and a `version` matching `server.json`.

**Re-run cadence:** every stable release that bumps `server.json`'s `version` to track the new PyPI release — not once-and-done, since a stale `version` there means the registry keeps pointing at an old release.

**Result (2026-09-04) ⏭️ SKIP**
`server.json` registry manifest — not reachable via any MCP tool; needs `mcp-publisher` CLI + a real publish to registry.modelcontextprotocol.io. Identity/consistency unit-tested in tests/test_server_json.py. Re-run only after a stable release that bumps server.json version.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs the mcp-publisher CLI and a registry publish.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — After the release: needs the `mcp-publisher` CLI and a publish of the ornithomimus version (not on PyPI yet), then the registry query. Deferred to Aziz post-release.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard M** — After the release: needs the `mcp-publisher` CLI, a login, and a publish of the ankylosaurus version (not on PyPI yet). Deferred to Aziz post-release.

---

### TC-I30: `server://auth-status` distinguishes a real-user ADC session from a service-account-backed one (issue #506)

**Background:** `auth_method == "adc"` alone doesn't say whether `google.auth.default()` resolved to a real user credential (`gcloud auth application-default login`) or a service-account-backed one (a GCE/Cloud Run/GKE attached metadata identity, or `GOOGLE_APPLICATION_CREDENTIALS` pointed at a service account key file) — before this fix, both got tagged plain `"adc"` with `can_create_in_personal_drive: true` and zero limitations, which is wrong for the service-account-backed case. Fixed by `auth.py::_is_service_account_credential` inspecting the resolved credential's actual class (`service_account.Credentials` / `compute_engine.Credentials` → service account; `google.oauth2.credentials.Credentials` → real user) and setting a new `SpreadsheetContext.is_service_account_identity` flag independent of `auth_method`; `_auth_status_json` folds that flag into the same limited branch `auth_method == "service_account"` already takes, and swaps the quota category's `alternatives` text so it doesn't tell an already-ADC caller to "switch to ADC."

**Setup:** two variants, since this needs two different ADC-resolved credential types to compare:
- **User-backed ADC:** same as TC-I11 (`gcloud auth application-default login`, all other auth env vars unset, `AUTH_METHOD=adc`).
- **Service-account-backed ADC:** `GOOGLE_APPLICATION_CREDENTIALS` pointed at a service account key file (or a GCE/Cloud Run/GKE instance with an attached service account identity), `AUTH_METHOD=adc`.

**Action**
Read the resource `server://auth-status` from each server with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- User-backed ADC: `auth_method: "adc"`, `is_service_account_identity: false`, `can_create_in_personal_drive: true`, `limited_tools: []`, `limitations: []`.
- Service-account-backed ADC: `auth_method: "adc"` (not rewritten to `"service_account"`), `is_service_account_identity: true`, `can_create_in_personal_drive: false`, `limited_tools` includes the same tools a `service_account`-authed server reports (e.g. `create_spreadsheet`, `transfer_ownership`), and the `no_drive_storage_quota` entry's `alternatives` mentions pointing ADC at a real user credential rather than "switch to ADC" (contrast with TC-I27, where a genuine `AUTH_METHOD=service_account` session's `alternatives` still does mention ADC as a real escape hatch).

**Note:** needs an environment where ADC actually resolves to a service-account-backed credential; no team server is currently provisioned that way (Kai's `mcp-gee-sweet-kai-sa`/the standalone `mcp-gee-sweet-sa` both use `AUTH_METHOD=service_account` directly, not ADC). Unit coverage in `tests/test_auth.py::TestIsServiceAccountCredential`/`TestLifespanAuthMethod::test_pinned_adc_*_backed_sets_is_service_account_identity_*` and `tests/test_server.py::TestAuthStatusResource::test_adc_service_account_identity_*` exercises the classification and JSON-shape logic directly against real `google-auth` credential classes in the meantime.

**Result (2026-09-04) ⏭️ SKIP**
Needs an environment where ADC resolves to a service-account-backed credential (AUTH_METHOD=adc + GOOGLE_APPLICATION_CREDENTIALS key file / metadata identity). Running server is `AUTH_METHOD=service_account` directly, not ADC; no such server provisioned. Unit-tested in tests/test_auth.py::TestIsServiceAccountCredential + tests/test_server.py::TestAuthStatusResource.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an ADC-backed SA environment.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6 on throwaway stdio server** — Service-account-backed ADC (`AUTH_METHOD=adc`, `GOOGLE_APPLICATION_CREDENTIALS`=the worktree SA key in place): `auth_method: "adc"`, `is_service_account_identity: true`, `can_create_in_personal_drive: false`, `limited_tools` includes `create_spreadsheet` and `transfer_ownership`, and the `no_drive_storage_quota` alternatives read "Switch to OAuth (CREDENTIALS_PATH), or point ADC at a real user credential (e.g. `gcloud auth application-default login`) instead of a service-account-backed one." Didn't run: the user-backed ADC variant — no `gcloud auth application-default login` credential exists on this machine.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M on a throwaway stdio server** — SA-backed ADC (`AUTH_METHOD=adc`, `GOOGLE_APPLICATION_CREDENTIALS` = worktree SA key in place, OAuth/SA paths nonexistent): `auth_method: "adc"`, `is_service_account_identity: true`, `can_create_in_personal_drive: false`, the same 23 `limited_tools` as a service_account server (create_spreadsheet, transfer_ownership included), and `no_drive_storage_quota.alternatives` = "Switch to OAuth (CREDENTIALS_PATH), or point ADC at a real user credential (e.g. `gcloud auth application-default login`) instead of a service-account-backed one." (contrast: the AUTH_METHOD=service_account server's says "Switch to OAuth (CREDENTIALS_PATH) or ADC"). `list_sheets` worked. Didn't run: the user-backed ADC variant — no user ADC credential on this machine (see TC-I11).

**Result (2026-12-05) ⚠️ PARTIAL (unchanged) — ankylosaurus release pass, shard P** — The remaining leg is user-backed ADC, not OAuth: it needs an `authorized_user` ADC file (`gcloud auth application-default login`), and none exists on this machine. Turning the worktree's OAuth token into one would mean copying it (rule 5). Not run; deferred to Aziz. Combined with shard M's SA-backed leg (passed): PARTIAL.

---

## Tool filtering (`ENABLED_TOOLS`)

### TC-I05: CLI flag — only specified tools registered

**Setup**
Start server with: `uv run mcp-gee-sweet --include-tools get_sheet_data,list_sheets`

**Prompt**
> "List the files in my Drive folder"

**Checks**
- Returns "tool not found" or similar — `list_files` is not registered
- `get_sheet_data` and `list_sheets` still work normally
- The tool list is those two plus `search_tools`, `run_read_tool` and `run_tool`, which register whenever the selection hides tools (#1750)

**Result (2026-09-04) ⏭️ SKIP**
requires `--include-tools` CLI restart — pre-approved, unit-tested (_parse_enabled_tools)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a tool-filtered restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `--include-tools get_sheet_data,list_sheets`: `list_tools` returned exactly those 2; `list_files` → `is_error=True`, `Unknown tool: list_files`; `list_sheets` and `get_sheet_data` (Sales!A1:B2) worked normally.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `--include-tools get_sheet_data,list_sheets`: `list_tools` = get_sheet_data, list_sheets plus the three tool-search tools (search_tools, run_read_tool, run_tool — expected since #1750, which registers them whenever the selection hides tools); `instructions` says "loads 2 of 154 tools". `list_files` → `is_error=True`, `Unknown tool: list_files`; `get_sheet_data` (Sales!A1:B2) and `list_sheets` worked. Stale wording: "only specified tools registered" should allow the three search tools.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Throwaway stdio server: 5 tools, the two named plus the three search tools. `list_files` → `Unknown tool: list_files`; `get_sheet_data` and `list_sheets` work.

---

### TC-I06: ENABLED_TOOLS env var — same behavior as CLI flag

**Setup**
Set `ENABLED_TOOLS=get_sheet_data,list_sheets` and restart the server.

**Prompt**
> "Update cells in {SPREADSHEET_ID}"

**Checks**
- Returns "tool not found" — `update_cells` not registered
- Behavior identical to TC-I05

**Result (2026-09-04) ⏭️ SKIP**
requires ENABLED_TOOLS env + restart — pre-approved, unit-tested

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a tool-filtered restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `ENABLED_TOOLS=get_sheet_data,list_sheets`: same 2 tools; `update_cells` → `Unknown tool: update_cells` (nothing written); `list_sheets` still works. Identical to TC-I05.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `ENABLED_TOOLS=get_sheet_data,list_sheets`: the same 5 tools and instructions as TC-I05; `update_cells` → `Unknown tool: update_cells` (refused before any call); `list_sheets` still works. Identical to TC-I05.

---

### TC-I07: Unlisted tool called by name

**Setup**
Same as TC-I05 or TC-I06 (only 2 tools enabled).

**Prompt**
> "Add a chart to {SPREADSHEET_ID}"

**Checks**
- MCP client returns "tool not found" for `add_chart`
- Server does not crash — just a missing tool, not an error

**Result (2026-09-04) ⏭️ SKIP**
requires tool-filtered server restart — pre-approved, unit-tested

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a tool-filtered restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — Same 2-tool server: `add_chart` → `is_error=True`, `Unknown tool: add_chart`; a following `list_sheets` succeeded on the same session (no crash).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on the TC-I05 and TC-I06 servers** — `add_chart` → `is_error=True`, `Unknown tool: add_chart` on both; a following `list_sheets` on the same session succeeded (no crash).

---

## Tool argument validation

### TC-I21: Unrecognized tool kwargs raise a validation error instead of being silently dropped (issue #239)

**Background:** FastMCP's auto-generated per-tool pydantic arg model defaults to `extra="ignore"` (pydantic's own default) — a typo'd or unknown kwarg previously fell through silently instead of erroring. Fixed centrally in the `tool()` decorator (`server.py`'s `_enforce_strict_tool_args`), which flips every registered tool's arg model to `extra="forbid"` via private FastMCP `ToolManager`/`FuncMetadata` internals (no public hook exists in `mcp` 1.27.1–1.28.1, the project's full allowed range) — applies to all ~84 tools uniformly since they all register through the same decorator. Unit-tested in `tests/test_server.py::TestToolStrictArgs` (both a throwaway dummy tool and a real production tool, `list_sheets`).

**Prompt**
> Call `list_sheets` with `spreadsheet_id={SPREADSHEET_ID}` plus an extra unrecognized kwarg, e.g. `bogus_kwarg="test"`.

**Checks**
- Call raises a validation error naming the unrecognized field and `extra_forbidden`, rather than silently succeeding
- A normal call with only valid args still succeeds (no false positives from the fix)

**Result (2026-07-04) ✅ PASS**
`list_sheets(spreadsheet_id={SPREADSHEET_ID}, bogus_kwarg="test")` raised: `1 validation error for list_sheetsArguments\nbogus_kwarg\n  Extra inputs are not permitted [type=extra_forbidden, input_value='test', input_type=str]`. Follow-up call with only `spreadsheet_id` succeeded normally, returning the sheet list — confirms the fix doesn't affect legitimate calls.

**Result (2026-08-21, mcp-gee-sweet-sky, oauth, mcp==2.0.0):** ✅ PASS — re-verified post-#175 migration, since `_enforce_strict_tool_args` reaches into private `ToolManager`/`FuncMetadata`/`arg_model` internals that a major SDK bump could plausibly change shape without any public API signal. `list_sheets(spreadsheet_id=<qa-fixtures id>, bogus_kwarg="test")` raised the identical `1 validation error for list_sheetsArguments\nbogus_kwarg\n  Extra inputs are not permitted [type=extra_forbidden, ...]`; the same call without the bogus kwarg succeeded normally. Confirms the private-internals hack still works unchanged against real mcp==2.0.0.

**Result (2026-09-04) ✅ PASS**
`list_sheets(spreadsheet_id=<fixture>, bogus_kwarg="test")` raised: `1 validation error for list_sheetsArguments / bogus_kwarg / Extra inputs are not permitted [type=extra_forbidden, input_value='test', input_type=str]`. Clean call (spreadsheet_id only) succeeded → `["Sales","Empty","Notes & Misc"]`. Both checks met.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on `kit`** — `list_sheets(spreadsheet_id=<copy>, bogus_kwarg="test")` → `1 validation error for list_sheetsArguments / bogus_kwarg / Extra inputs are not permitted [type=extra_forbidden, input_value='test', input_type=str]`. The same call without it returned `["Sales","Notes & Misc","Empty"]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `list_sheets(spreadsheet_id=<copy>, bogus_kwarg="test")` → `is_error=True`, `1 validation error for list_sheetsArguments / bogus_kwarg / Extra inputs are not permitted [type=extra_forbidden ...]`; the plain call right after returned the 3 tabs.

---

## Auth fallback chain

### TC-I08: CREDENTIALS_CONFIG (base64 service account)

**Setup**
Set only `CREDENTIALS_CONFIG` (base64-encoded service account JSON). Remove all other auth env vars.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- Auth succeeds via `CREDENTIALS_CONFIG`
- Tool returns results normally
- Logs show service account auth path

**Result (2026-09-04) ⏭️ SKIP**
requires CREDENTIALS_CONFIG-only auth env + restart — pre-approved, unit-tracked (#98)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a different auth environment and a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio server** — Only `CREDENTIALS_CONFIG` set (base64 of the worktree's SA key, built in the driver's memory and passed in the child env only; never written or printed); `SERVICE_ACCOUNT_PATH`, OAuth paths pointed at nonexistent files. Log `Waterfall: OAuth unavailable ...` → `Waterfall: using service account`; `list_sheets` returned the copy's tabs; auth-status `service_account`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio server** — Only `CREDENTIALS_CONFIG` (base64 of the worktree SA key, built in the driver's memory and passed in the child env only), `AUTH_METHOD` unset, OAuth client/token/SA paths pointed at nonexistent scratch files: log `Waterfall: OAuth unavailable (...creds.json not found...)`, `Waterfall: using service account`, `Auth resolved: service_account`; `list_sheets` returned the copy's tabs; auth-status `auth_method: "service_account"`. (A first attempt left TOKEN_PATH at its default; `uv run --directory` makes the worktree the cwd, so that run used the worktree's OAuth token in place — discarded and rerun with explicit nonexistent paths.)

---

### TC-I09: SERVICE_ACCOUNT_PATH

**Setup**
Set only `SERVICE_ACCOUNT_PATH` (path to service account JSON file). Remove `CREDENTIALS_CONFIG`.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- Auth succeeds via `SERVICE_ACCOUNT_PATH`
- Tool returns results normally

**Result (2026-09-04) ⏭️ SKIP**
requires SERVICE_ACCOUNT_PATH-only auth env + restart — pre-approved, unit-tracked (#98). (Note: running server IS service-account-authed via SERVICE_ACCOUNT_PATH and all SA tool calls succeeded this shard.)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a different auth environment and a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio server** — SDK `stdio_client`, `AUTH_METHOD` unset, only `SERVICE_ACCOUNT_PATH` (worktree key in place; OAuth client/token paths pointed at nonexistent files, `CREDENTIALS_CONFIG` stripped). Log: `Waterfall: OAuth unavailable (... not found ...), trying service account` → `Waterfall: using service account`. `list_sheets` on the copy returned `Sales | Notes & Misc | Empty`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio server** — `AUTH_METHOD` unset, only `SERVICE_ACCOUNT_PATH` (worktree key in place), OAuth paths nonexistent, no CREDENTIALS_CONFIG: `Waterfall: using service account`, `list_sheets` normal, auth-status `service_account`.

---

### TC-I10: OAuth flow (CREDENTIALS_PATH / TOKEN_PATH) ⚠️ requires-oauth

**Setup**
Set `CREDENTIALS_PATH` and `TOKEN_PATH`. Remove service account env vars. If no token exists, a browser window should open for Google login.

**Prompt**
> "List my spreadsheets"

**Checks**
- OAuth flow completes (browser opens if needed)
- Tool returns results as the authenticated user (not service account)
- `create_spreadsheet` / `create_doc` land in personal Drive under this auth

**Result (2026-09-04) ⏭️ SKIP**
requires OAuth-only auth env + restart — pre-approved

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a different auth environment and a restart.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6 on throwaway stdio server** — `CREDENTIALS_PATH`/`TOKEN_PATH` = the worktree's own files in place, SA path nonexistent: log `Waterfall: using OAuth`, 0 `Please visit`, `list_spreadsheets(max_results=1)` returned a normal (empty, default-folder) result, auth-status `auth_method: "oauth"`. Didn't run: the browser-consent path (token exists; no browser) and "`create_spreadsheet`/`create_doc` land in personal Drive" (a My Drive write isn't in this pass's approval).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard P on a throwaway stdio OAuth server** — `AUTH_METHOD` unset, `CREDENTIALS_PATH`/`TOKEN_PATH` = the worktree's own files in place, SA path/ADC/CREDENTIALS_CONFIG pointed at nothing, `ENABLED_TOOLS=all`: log `Waterfall: using OAuth`, 0 `Please visit`; `list_spreadsheets(max_results=1)` returned normally (empty list, default folder); `get_storage_quota` answered as the user account (a user email, 30 GB limit), not a service account; auth-status `auth_method: "oauth"`, `is_service_account_identity: false`, `can_create_in_personal_drive: true`. Didn't run: the browser-consent path (token exists; consent is a person's step, deferred to Aziz) and "`create_spreadsheet`/`create_doc` land in personal Drive" (a My Drive write isn't in this pass's approval). Combined with shard M (SKIP): PARTIAL.

---

### TC-I11: Application Default Credentials (ADC)

**Setup**
Run `gcloud auth application-default login` first. Remove all other auth env vars.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- Auth succeeds via ADC
- Tool returns results normally

**Result (2026-09-04) ⏭️ SKIP**
requires ADC-only auth env + restart — pre-approved, unit-tracked (#98)

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a different auth environment and a restart.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs a user ADC credential (`gcloud auth application-default login`); none exists on this machine (`~/.config/gcloud/application_default_credentials.json` absent), and creating one is a consent step for the user. The ADC code path itself ran in TC-I30 with an SA-backed key. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard M** — Needs a user ADC credential (`gcloud auth application-default login`); none on this machine (`~/.config/gcloud` has no application_default_credentials.json), and creating one is a credential action outside this pass. Deferred to Aziz.

---

### TC-I12: No credentials — server fails to start with clear error

**Setup**
Remove all auth env vars. Start the server.

**Checks**
- Server fails to start
- Error message is clear about missing credentials — not an opaque exception
- Server does not start in a broken state and accept connections

**Result (2026-09-04) ⏭️ SKIP**
requires starting server with no creds — pre-approved

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a different auth environment and a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6** — stdio, every credential path pointed at a nonexistent file (no OAuth client JSON, so no degraded start): exit 1 in 1.6s, empty stdout, stderr ends `RuntimeError: All authentication methods failed. Please configure credentials.` The process never served. Note: the message arrives at the end of a full ExceptionGroup traceback rather than as one line; clear, but noisy.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M** — stdio, `AUTH_METHOD` unset, every credential path nonexistent (no OAuth client JSON, so no degraded start), no ADC: the server never completed `initialize` (client got the connection error); stderr ends `RuntimeError: All authentication methods failed. Please configure credentials.`, preceded by `Waterfall: OAuth unavailable (... not found ...)` and the ADC `DefaultCredentialsError ... Your default credentials were not found`. Clear final line, though it arrives inside a full ExceptionGroup traceback.

---

## Transport

### TC-I13: stdio transport

**Setup**
Run `uv run mcp-gee-sweet` (default stdio transport). Connect from an MCP client (e.g. Claude Desktop with stdio config).

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- Connection established via stdio
- Tool returns results normally

**Result (2026-08-21, mcp-gee-sweet-sky, oauth, mcp==2.0.0):** ✅ PASS — exercised continuously throughout this PR's #175 QA pass (every tool call in this round, e.g. `list_sheets`, `search_spreadsheets`, ran over this exact stdio connection against real mcp==2.0.0). `list_sheets(spreadsheet_id=<qa-fixtures id>)` returned `["Sales", "Notes & Misc", "BrandNew", "Empty"]` matching the fixture's actual tabs.

**Result (2026-09-04) ⏭️ SKIP**
stdio transport — pre-approved. (Implicitly exercised: this session's entire MCP connection to `mcp-gee-sweet-sa` is stdio; every tool call below rode it. list_sheets returned ["Sales","Empty","Notes & Misc"].)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio server** — `uv run mcp-gee-sweet` (default stdio) under the SDK `stdio_client`: `initialize` 1.9s, 143 tools, `list_sheets` returned the copy's 3 tabs. (Every `mcp__mcp-gee-sweet-kit__` call this shard made also rode stdio.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `uv run mcp-gee-sweet` (default stdio) under SDK `stdio_client`: `initialize` 2.1 s, 156 tools listed (154 + 2 deprecated aliases, ENABLED_TOOLS=all), `list_sheets` returned the copy's tabs. (SDK client, not Claude Desktop.)

---

### TC-I14: SSE transport

**Setup**
Run `uv run mcp-gee-sweet --transport sse` or `make start`. Connect from Claude Desktop with SSE config pointing to `http://localhost:47000/sse`.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- Connection established via SSE
- Tool returns results normally
- Server accessible at the configured port

**Result (2026-08-21, mcp-gee-sweet-sky's own worktree code, oauth, mcp==2.0.0):** ✅ PASS — first-recorded live run, and the PR's own regression target for issue #175 (`mcp.sse_app()`/`mcp.run()` moved `host`/`port` from constructor kwargs to call-time kwargs under mcp v2 — see `server.py`'s `app = mcp.sse_app(host=_resolved_host)` and `main()`'s `mcp.run(transport=transport, host=_resolved_host, port=_resolved_port)`). Started `uv run mcp-gee-sweet --transport sse` with `PORT=47031`; connected with the real `mcp` SDK's own `mcp.client.sse.sse_client` + `ClientSession` (not Claude Desktop, but a genuine SSE protocol round trip — `initialize()` then `call_tool()`); `list_sheets(spreadsheet_id=<qa-fixtures id>)` returned `["Sales", "Notes & Misc", "BrandNew", "Empty"]` matching the fixture's actual tabs. Confirms the SSE app construction and transport-kwarg plumbing work end-to-end against the real SDK, not just that `mcp.sse_app()` doesn't raise at import time.

**Result (2026-09-04) ⏭️ SKIP**
SSE transport requires launching a separate `--transport sse` server process — this shard cannot start/reconfigure servers. Live-passed 2026-08-21 post-#175 (real SDK sse_client round trip).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on a throwaway SSE server (SA in place)** — `uv run mcp-gee-sweet --transport sse`, `HOST=127.0.0.1`, free port. SDK `sse_client` + `ClientSession` (not Claude Desktop): connect 0.30s, `initialize` 0.22s, 134 tools (local-only tools off by default under SSE), `list_sheets` returned the copy's 3 tabs; a second connection did the same. SIGTERM exit 0.22s, port free.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway SSE server (SA in place)** — `--transport sse`, HOST=127.0.0.1, free port 54341; SDK `sse_client`: connect+initialize 0.55 s, 147 tools (145 + 2 aliases: LOCAL_FILE_ACCESS defaults to off over SSE, so the 9 local-only tools are left out, as instructions say), `list_sheets` normal; stdout shows `GET /sse 200` and `POST /messages/ 202`. SIGTERM → exit in 0.19 s with `Application shutdown complete`. (SDK client on a free port, not Claude Desktop on 47000.)

---

## Logging

### TC-I16: DEBUG_LEVEL=DEBUG — debug and access logs appear

**Setup**
Set `DEBUG_LEVEL=DEBUG` and `LOG_FILE=/tmp/mcp-gee-sweet.log` in `src/mcp_gee_sweet/.env`. Restart the server.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- `make dev-logs` shows cache-open DEBUG lines at startup
- After the tool call, an INFO line from `mcp_gee_sweet.access` appears: `"-" - "TOOL list_sheets" 200 X.XXXs`
- Both log levels present (`DEBUG` and `INFO`) and differentiated by logger name

**Result (2026-06-23) ✅** `DEBUG_LEVEL=DEBUG` and `LOG_FILE` active via `.env`. After `list_spreadsheets`:
- Startup: `DEBUG mcp_gee_sweet.cache` lines present (5 cache-open entries)
- Access: `2026-06-23 23:00:34,893 INFO mcp_gee_sweet.access "-" - "TOOL list_spreadsheets" 200 0.668s`
- Logger names correctly differentiated in same file

**Result (2026-09-04) ✅ PASS**
Live `/tmp/mcp-gee-sweet.log` shows both levels differentiated by logger name: `DEBUG mcp_gee_sweet.cache` (cache open at startup — confirmed via fresh-process run: 5x "sheet_structure/sheet_data/... cache opened: /tmp/mcp_gee_sweet.db"; plus runtime "Cache hit"/"Cache TTL expired" lines) AND `INFO mcp_gee_sweet.access "-" - "TOOL <name>" <status> <elapsed>s`. My own calls logged with exact documented format, e.g. `"-" - "TOOL list_sheets" 200 0.714s`, `"-" - "TOOL get_cache_ttl" 200 0.000s`. Both 200 and 500 statuses seen in the wild.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `DEBUG_LEVEL=DEBUG`, `LOG_FILE=<scratch>/server.log`. Log has `DEBUG mcp_gee_sweet.auth Waterfall...`, `DEBUG mcp_gee_sweet.cache sheet_structure cache opened: :memory:` / `Cached 3 sheets`, and `INFO mcp_gee_sweet.access "-" - "TOOL list_sheets" 200 0.984s`, levels differentiated by logger name. File checked directly instead of `make dev-logs` (a `tail -f` of it). **Stale wording:** the cache-open DEBUG line now appears at a cache's first use, not at startup (lazy open since GHSA-8jqx, per CLAUDE.md `cache.py`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `DEBUG_LEVEL=DEBUG`, `LOG_FILE=<scratch>`: log has 4 DEBUG lines (`mcp_gee_sweet.auth ...`, `mcp_gee_sweet.cache sheet_structure cache opened: ...`, `Cached 3 sheets`) and one `INFO mcp_gee_sweet.access "-" - "TOOL list_sheets" 200 0.843s`; levels differ by logger name. Read the file directly (no `make dev-logs`).

---

### TC-I17: DEBUG_LEVEL=INFO — access logs only, no debug lines

**Setup**
Set `DEBUG_LEVEL=INFO` and `LOG_FILE=/tmp/mcp-gee-sweet.log`. Restart the server.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- No `DEBUG` lines in the log (cache-open messages suppressed)
- Access log `INFO mcp_gee_sweet.access` line still appears for the tool call

**Result (2026-06-23) ✅** `DEBUG_LEVEL=INFO` set in `.env`, server restarted. After `list_spreadsheets`: only `INFO mcp_gee_sweet.access "-" - "TOOL list_spreadsheets" 200 0.612s` appeared — no `DEBUG` cache-open lines or drive search lines. Access log correctly fires at INFO level.

**Result (2026-09-04) ⏭️ SKIP**
Running server is at DEBUG_LEVEL=DEBUG; the INFO-only (no-DEBUG-lines) variant needs an `.env` edit + restart this shard can't perform. Previously live-passed 2026-06-23.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs DEBUG_LEVEL=INFO and a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `DEBUG_LEVEL=INFO`: the log has 0 ` DEBUG ` lines and exactly one `INFO mcp_gee_sweet.access ... "TOOL list_sheets"` line for the call.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `DEBUG_LEVEL=INFO`: the log has 0 DEBUG lines (no cache-open line) and exactly one `INFO mcp_gee_sweet.access ... "TOOL list_sheets" 200` line.

---

### TC-I18: LOG_FILE — server output written to file

**Setup**
Set `DEBUG_LEVEL=DEBUG` and `LOG_FILE=/tmp/mcp-gee-sweet.log`. Restart the server.

**Checks**
- `/tmp/mcp-gee-sweet.log` is created on startup
- `make dev-logs` tails it correctly
- File contains startup cache-open lines and per-call access lines

**Result (2026-06-23) ✅** `/tmp/mcp-gee-sweet.log` created on startup (466 lines after one session). Contains cache-open DEBUG lines and per-call INFO access lines. `make dev-logs` tails it correctly.

**Result (2026-09-04) ✅ PASS**
`LOG_FILE=/tmp/mcp-gee-sweet.log` exists (~297KB), actively appended (mtime = now), contains startup cache-open DEBUG lines + per-call `INFO mcp_gee_sweet.access` lines. `make dev-logs` is a plain `tail -f` of this file — verified the file directly instead.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `LOG_FILE=<scratch>/sa/server.log` was created at startup and holds the auth/cache DEBUG lines plus the per-call access lines. (Read the file directly; `make dev-logs` is a `tail -f` of the shared `/tmp` path, not used.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA servers** — Each scratch `LOG_FILE` (TC-I16/I19/I20) was created at startup and holds the startup `cache opened` DEBUG line plus the per-call access lines. Read directly; `make dev-logs` is just a tail of the same file.

---

### TC-I19: ACCESS_LOG_FILE — access lines written to separate file

**Setup**
Set `DEBUG_LEVEL=DEBUG`, `LOG_FILE=/tmp/mcp-gee-sweet.log`, and `ACCESS_LOG_FILE=/tmp/mcp-gee-sweet-access.log`. Restart the server.

**Prompt**
> "List the sheets in {SPREADSHEET_ID}"

**Checks**
- `make access-logs` shows only the `mcp_gee_sweet.access` line — no DEBUG noise
- `make dev-logs` shows both debug lines and the access line (mixed)
- The same tool call produces one entry in each file

**Result (2026-06-23) ✅** `ACCESS_LOG_FILE=/tmp/mcp-gee-sweet-access.log` set in `.env`. After `list_spreadsheets`, the access log contains only: `"-" - "TOOL list_spreadsheets" 200 0.668s` — no DEBUG cache-open noise. Mixed output confirmed in LOG_FILE.

**Result (2026-09-04) ✅ PASS**
`ACCESS_LOG_FILE=/tmp/mcp-gee-sweet-access.log` contains ONLY nginx-style access lines (`<ts> "-" - "TOOL x" <status> <elapsed>s`) — no DEBUG noise, no `INFO mcp_gee_sweet.access` logger prefix. Same call appears once in each file: e.g. my `get_cache_ttl` at 22:31:07 in access log AND in main LOG_FILE (with the `INFO mcp_gee_sweet.access` prefix, alongside DEBUG lines).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server** — `ACCESS_LOG_FILE=<scratch>/sa/access.log` holds only `<ts> "-" - "TOOL list_sheets" 200 0.984s`-style lines (no DEBUG, no logger prefix); the same calls appear once each in `LOG_FILE` with the `INFO mcp_gee_sweet.access` prefix among DEBUG lines (e.g. 20:26:23,677 `200 0.984s` and 20:26:24,453 `500 0.335s` in both).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server** — Two `list_sheets` calls. `ACCESS_LOG_FILE` holds exactly 2 lines, `<ts> "-" - "TOOL list_sheets" 200 0.848s` / `0.211s`, no DEBUG and no logger prefix; `LOG_FILE` holds the 5 DEBUG lines plus the same 2 access lines (one entry per call in each file).

---

### TC-I20: .env file loaded at startup

**Setup**
Add `DEBUG_LEVEL=DEBUG` to `src/mcp_gee_sweet/.env` (no shell export, no MCP client config change). Restart the server.

**Checks**
- Debug logging is active without setting the env var in the shell or MCP client
- `make dev-logs` shows startup and access log lines as expected
- 🔍 Set `DEBUG_LEVEL=WARNING` in the shell alongside `DEBUG_LEVEL=DEBUG` in `.env` — shell env wins, no debug output appears

**Result (2026-06-23) ✅** `DEBUG_LEVEL=DEBUG` and `LOG_FILE` set only in `src/mcp_gee_sweet/.env` (no shell export, no MCP client config). Server produced startup DEBUG lines and access log entries — confirms `.env` is loaded at startup. Env precedence test (shell override) pending separate verification.

**Result (2026-09-04) ⚠️ PARTIAL**
`.mcp.json` sets NO DEBUG_LEVEL/LOG_FILE for any server (only AUTH_METHOD/SERVICE_ACCOUNT_PATH), yet debug+access logging is fully active → `src/mcp_gee_sweet/.env` (main checkout) is loaded at startup by `__init__.py` dotenv. Confirmed `.env` keys: DEBUG_LEVEL=DEBUG, LOG_FILE, ACCESS_LOG_FILE, DRIVE_FOLDER_ID. 🔍 shell-precedence sub-check (shell DEBUG_LEVEL=WARNING overriding .env) NOT executed — needs a restart with a conflicting shell var; recorded PASS per 🔍 rule, that sub-behavior unobserved this run.
**Corrected (2026-10-17, #1044 audit):** the shell-precedence sub-check wasn't run.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
.env values are active with no .mcp.json override; shell precedence needs a restart.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA servers** — No `.env` edited: Aziz's worktree `src/mcp_gee_sweet/.env` already sets `DEBUG_LEVEL=DEBUG`. With `DEBUG_LEVEL` absent from the process env (LOG_FILE overridden to scratch), the log had 5 DEBUG lines and the access line (stderr 5 DEBUG lines too) → `.env` loaded. 🔍 Shell precedence: `DEBUG_LEVEL=WARNING` in the process env alongside the `.env` DEBUG → 0 DEBUG lines, 0 access INFO lines: real env wins.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA servers** — No `.env` edited: the worktree's `src/mcp_gee_sweet/.env` already sets `DEBUG_LEVEL` (value not printed). With `DEBUG_LEVEL` absent from the process env (LOG_FILE overridden to scratch): 4 DEBUG lines + the access line, so the `.env` value (DEBUG) took effect. 🔍 With `DEBUG_LEVEL=WARNING` in the process env: the log file is empty (0 DEBUG, 0 INFO) — process env wins over `.env`.

---

### TC-I15: Hot reload with SSE

**Setup**
Start server with `--reload` flag and SSE transport.

**Action**
Make a trivial change to a source file (e.g. add a space and save).

**Checks**
- 🔍 **Known issue:** uvicorn hot-reload may not complete while SSE connections are alive
- Note whether reload fires, whether it completes, and whether the MCP client reconnects
- See [roadmap.md](../../roadmap.md) for context

**Result (2026-09-04) ⏭️ SKIP**
SSE hot-reload — pre-approved, manual/live-only known uvicorn+SSE limitation

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6** — 🔍 Run from a `git archive HEAD` export in the scratch dir (so the "trivial change" never touched a tracked file): `--transport sse --reload` (SA in place), an SDK SSE session open and used (`list_sheets` OK), then the export's `src/mcp_gee_sweet/sse_shutdown.py` mtime touched. Reload fired: `StatReload detected changes ... Reloading...`, `Shutting down`, `Waiting for connections to close`, `Finished server process`, and a new `Started server process` within 12 s, so it completed with the SSE stream open (the "may not complete" known issue didn't reproduce). The open session's next call got `Connection closed` (the client doesn't reconnect by itself); a new SSE session to the reloaded server worked (`list_sheets` OK). SIGTERM exit 0.48s, port free.

---

### TC-I31: `server://auth-status` lists every Gmail tool under a `no_user_mailbox` limitation on a service account (issue #790)

**Background:** #786 added Gmail tools and `docs/auth.md` points users at `server://auth-status` to see which tools won't work on a service account, but `_SA_LIMITATIONS` had no Gmail entry. On a service account (or ADC resolving to one), auth-status reported no Gmail limitation while every Gmail tool failed with a cryptic 400. #790 added a `no_user_mailbox` category.

**Setup**
Server running with `AUTH_METHOD=service_account` (e.g. `mcp-gee-sweet-sa` / `mcp-gee-sweet-kai-sa`), plus any OAuth server for the last check.

**Action**
Read the resource `server://auth-status` from the service-account server, then from the OAuth server, with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- `limitations` contains an entry with `category: "no_user_mailbox"`
- That entry's `tools` is exactly the Gmail tools in `docs/tools.md`'s Gmail section at the commit under test (order not significant; `forward_message` included since #1206)
- Every one of them also appears in the flattened `limited_tools`
- The entry's `alternatives` names OAuth and does not mention ADC
- The existing `no_drive_storage_quota` and `no_personal_drive_identity` entries are unchanged (TC-I27)
- On the OAuth server (whose token includes `gmail.modify`; otherwise see TC-I32): `limited_tools: []`, `limitations: []`

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
SA checks pass; the OAuth sub-check needs a different auth method.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio servers** — SA: `no_user_mailbox` present, all its tools also in `limited_tools`, alternatives "Switch to OAuth (CREDENTIALS_PATH) to use the Gmail tools." (no ADC); the storage-quota and identity entries unchanged (as TC-I27). OAuth server (token has `gmail.modify`): `limited_tools: []`, `limitations: []`. **Stale wording:** the entry's `tools` is now 15, not "exactly" 11: the 11 listed plus `list_drafts`, `get_draft`, `update_draft`, `delete_draft` (Gmail draft tools added since #790). Every one of the 11 is present; the 4 extras are real Gmail tools, so the check text needs updating, not the code.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M on a throwaway stdio SA server** — `no_user_mailbox` present; its tools are the 15 Gmail tools the server registers (create_draft, delete_draft, get_draft, get_message, get_thread, list_drafts, list_labels, list_messages, list_threads, modify_labels, reply_to_message, send_draft, send_message, trash_message, update_draft), all also in `limited_tools`; alternatives "Switch to OAuth (CREDENTIALS_PATH) to use the Gmail tools." (no ADC); the other two categories unchanged (TC-I27). Stale wording: the check's "exactly 11" list predates the draft tools (list_drafts, get_draft, update_draft, delete_draft) — the 15 is correct and complete. Didn't run: the OAuth server's `limited_tools: []` check (deferred to Aziz).

**Result (2026-12-05) ✅ PASS (combined) — ankylosaurus release pass, shard P OAuth leg + shard M SA leg** — OAuth server (token's saved scopes include `gmail.modify`; `ENABLED_TOOLS=all`): `limited_tools: []`, `limitations: []`. Shard M's SA checks passed (15 Gmail tools under `no_user_mailbox`; its stale-wording note about "exactly 11" stands).

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, throwaway stdio servers from the kit worktree @ 40174a0a** — SA (`AUTH_METHOD=service_account`): categories `no_drive_storage_quota`, `no_personal_drive_identity`, `no_user_mailbox`; `no_user_mailbox`'s tools are the 16 in `docs/tools.md`'s Gmail section at this commit, `forward_message` included (compared by script), all in `limited_tools`; alternatives "Switch to OAuth (CREDENTIALS_PATH) to use the Gmail tools." (no ADC). OAuth (kit config, token has `gmail.modify`): `limited_tools: []`, `limitations: []`.

---

### TC-I32: a pre-Gmail OAuth token starts the server without Gmail; Gmail tools return the re-authorize error, never a browser consent (issue #790) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** #786 added the Gmail scopes to every auth request. An existing `token.json` was never granted them. Refreshing it with the new scope list returns `invalid_scope` (confirmed live), and the old code then fell into `InstalledAppFlow.run_local_server`: a surprise browser consent, or a hang for a headless/stdio deployment. #790 checks the token's saved `scopes` against what the registered tools need. PR #807's first version then failed startup with `MissingOAuthScopesError`, but QA round 1 found that under a stdio client that error goes to stderr, which the client drops: all the user saw was `Connection closed`. So when **only** the Gmail scope is missing, the server now starts at the token's own granted scopes and every Gmail tool returns the re-authorize message as its tool result. This reproduces the upgrade scenario itself.

**Setup**
- A copy of an OAuth `token.json` whose saved `scopes` lack `https://www.googleapis.com/auth/gmail.modify` but include the four base scopes (`spreadsheets`, `drive`, `calendar`, `drive.activity.readonly`). Any token authorized before #786 qualifies; the team QA token did as of 2026-09-25. Check with: `python3 -c "import json;print(json.load(open('<copy>'))['scopes'])"`. Work on a copy only, never the shared token.
- To exercise the refresh path as well, set the copy's `"expiry"` to `"2000-01-01T00:00:00Z"`.

**Action**
Register this as a temporary stdio MCP server (or run it under an MCP client) with **no** `ENABLED_TOOLS` / `--include-tools` (so the Gmail tools are registered) and `AUTH_METHOD` unset (waterfall):

```
TOKEN_PATH=<copy>
CREDENTIALS_PATH=<oauth client json>
```

Then call, in order:
1. `search_files` with `max_results: 1`
2. `list_labels` (no arguments)
3. `send_message` with `to: "nobody@example.com"`, `subject: "TC-I32"`, `body: "should not send"`
4. Read the resource `server://auth-status` with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config)

**Checks**
- The server connects (no `Connection closed`), with no browser window and no `Please visit this URL to authorize` prompt
- `search_files` returns a normal result (the expired token refreshed at its own scopes)
- `list_labels` and `send_message` each return `{"error": ...}` whose text names `https://www.googleapis.com/auth/gmail.modify`, says to run `mcp-gee-sweet auth` with the server's `TOKEN_PATH`/`CREDENTIALS_PATH` and then restart (issue #811; before it, the text said to delete the token file or run `scripts/oauth_setup.py`), and mentions leaving the Gmail tools out of `ENABLED_TOOLS` / `--include-tools`. No message is sent.
- `auth-status` reports `auth_method: "oauth"` and a `limitations` entry with `category: "gmail_not_authorized"` whose `tools` lists every Gmail tool (the `gmail` count in `docs/configuration.md`'s group table: 16 as of #1621, 11 when this case was written); those are also the whole of `limited_tools`
- The server did **not** start on a service account instead
- The token copy's `scopes` afterwards still lack every `gmail.*` scope

**Cleanup:** remove the temporary server registration and delete the token copy.

**Result (2026-09-25, PR #807 round 2 @ 8f67604, Kit) ✅ PASS**
Ran against this worktree's code with a real `mcp` SDK stdio client (`stdio_client` + `ClientSession`, a genuine MCP round trip) instead of a registered Claude Code server. Token copy = the team QA token as of 2026-09-25 (4 base scopes, no `gmail.modify`), `expiry` forced to 2000-01-01. `AUTH_METHOD` unset, `SERVICE_ACCOUNT_PATH` also set so a silent SA fallback would have been possible, no `ENABLED_TOOLS` (139 tools registered, Gmail included). Server connected; no browser, no `Please visit` prompt. Log: `WARNING mcp_gee_sweet.auth Gmail tools disabled: ...`, then `Refreshing expired OAuth token...`, then `Waterfall: using OAuth` (not the service account). `list_spreadsheets(max_results=1)` → 200, no error (empty list: the fixture folder has no spreadsheets at its root). `list_labels` and `send_message(to=nobody@example.com, ...)` each returned `{"error": "The OAuth token at '<copy>' wasn't authorized for scope(s) the enabled tools require: https://www.googleapis.com/auth/gmail.modify. Delete '<copy>' and restart the server (or run scripts/oauth_setup.py) to re-authorize. The Gmail tools are what need them: to run without Gmail instead, leave the Gmail tools out of ENABLED_TOOLS / --include-tools."}` in 0.000s (no API call, nothing sent). `auth-status`: `auth_method: "oauth"`, one `gmail_not_authorized` limitation listing all 11 Gmail tools, and those 11 are the whole of `limited_tools`. Token copy afterwards: `expiry` advanced (refresh succeeded), `scopes` unchanged with no `gmail.*`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs a copy of a real OAuth token edited to drop `gmail.modify` whose refresh succeeds (step 1 checks a real refresh); copying a real token is outside this pass's rules. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard P** — The worktree token's saved scopes include `gmail.modify`, so it isn't a pre-Gmail token, and the case needs an edited copy of a real, refreshable token (step 1 checks a real refresh). Copying a real token is outside rule 5; a fabricated token can't refresh. Deferred to Aziz.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, worktree code. Token: a scratch copy (mode 0600, deleted afterwards) of the worktree token with `gmail.modify` dropped from `scopes` and `expiry` set to 2000-01-01; `AUTH_METHOD` and `ENABLED_TOOLS` unset, `SERVICE_ACCOUNT_PATH` set to the team key so a silent fallback was possible. Connected, 0 `Please visit`. Log: `Gmail tools disabled: ...`, `Refreshing expired OAuth token...`, `Token refreshed successfully`, `Waterfall: using OAuth` (no service account). `search_files(max_results=1)` normal (one file). `list_labels` and `send_message(to=nobody@example.com, ...)` each returned `{"error": "The OAuth token at ... wasn't authorized for scope(s) the enabled tools require: https://www.googleapis.com/auth/gmail.modify. To authorize, run `mcp-gee-sweet auth` ... with the same TOKEN_PATH ..., CREDENTIALS_PATH ... and ENABLED_TOOLS as this server, then restart the server or reconnect to it. The Gmail tools are what need them: to run without Gmail instead, leave the Gmail tools out of ENABLED_TOOLS / --include-tools."}` in 0.000s, nothing sent. auth-status: `auth_method: "oauth"`, one `gmail_not_authorized` limitation listing all 16 Gmail tools, which are the whole of `limited_tools`. Copy afterwards: `expiry` advanced, `scopes` still the 4 base scopes. Test-text drift fixed in the check: it said "all 11 Gmail tools"; `gmail` has 16 now (unrelated to #1621).

---

### TC-I33: with the Gmail tools filtered out, a pre-Gmail OAuth token keeps working and no Gmail scope is requested (issue #790) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** #790 requests Gmail's mailbox scope only when a Gmail tool is registered. An `ENABLED_TOOLS` filter without Gmail tools must neither require nor request it, so an existing pre-Gmail token keeps working after the upgrade with no re-consent.

**Setup**
Same token copy as TC-I32 (saved `scopes` lack `gmail.modify`). To exercise the refresh path as well, set the copy's `"expiry"` to `"2000-01-01T00:00:00Z"`.

**Action**
Register this as a temporary stdio MCP server (or run it under an MCP client) with:

```
TOKEN_PATH=<copy>
CREDENTIALS_PATH=<oauth client json>
AUTH_METHOD=oauth
ENABLED_TOOLS=search_files,get_cache_ttl
```

Call `search_files` with `max_results: 1`, then read the resource `server://auth-status` with any MCP client that can read resources (e.g. Claude Code's `ReadMcpResourceTool`, or an `mcp` SDK stdio client that spawns the server with the slot's config).

**Checks**
- The server starts with no browser consent and no `MissingOAuthScopesError`
- `search_files` returns a normal result (the expired token refreshed successfully)
- The token copy's `scopes` afterwards still lack every `gmail.*` scope (nothing extra was requested on refresh)
- `auth-status` reports `auth_method: "oauth"`, `limited_tools: []`

**Cleanup:** remove the temporary server registration and delete the token copy.

**Result (2026-09-25, PR #807 round 2 @ 8f67604, Kit) ✅ PASS**
Same real-SDK stdio client; separate token copy (4 base scopes, `expiry` forced to 2000-01-01), `AUTH_METHOD=oauth`, `ENABLED_TOOLS=list_spreadsheets,get_cache_ttl`. Connected with 2 tools registered (no Gmail) and no browser consent. `list_spreadsheets(max_results=1)` → 200, no error. `auth-status`: `auth_method: "oauth"`, `limited_tools: []`, `limitations: []`. Token copy afterwards: `expiry` advanced (refreshed), `scopes` still the 4 base scopes, no `gmail.*`. Log has 0 `Gmail`/`MissingOAuth` lines.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Same as TC-I32: needs an edited copy of a real, refreshable OAuth token. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard P** — Same as TC-I32 (needs an edited copy of a real refreshable token). Deferred to Aziz.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio; a separate scratch copy of the worktree token with `gmail.modify` dropped and `expiry` 2000-01-01 (deleted afterwards), `AUTH_METHOD=oauth`, `ENABLED_TOOLS=search_files,get_cache_ttl`. Listed `get_cache_ttl`, `search_files` and the three tool-search tools; no consent, no `MissingOAuthScopesError`. `search_files(max_results=1)` normal. auth-status: `auth_method: "oauth"`, `limited_tools: []`. Log has `Refreshing expired OAuth token...` and 0 `Gmail`/`MissingOAuth` lines. Copy afterwards: `expiry` advanced, `scopes` still the 4 base scopes.

---

### TC-I34: an OAuth token missing a base (non-Gmail) scope still fails at startup, logs the reason, and never opens a browser consent (issue #790) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** TC-I32's degrade only covers a Gmail-only shortfall. A token missing one of the base scopes can't serve most tools, so startup still stops with `MissingOAuthScopesError`, and the waterfall does not swallow it into a silent service-account fallback. Because stdio clients drop stderr, the error is also logged through the package logger so `LOG_FILE` captures it.

**Setup**
A copy of a full OAuth `token.json`, hand-edited so its saved `scopes` list omits `https://www.googleapis.com/auth/calendar` (leave `expiry` in the future so no refresh happens). Work on a copy only, never the shared token.

**Action**
From the repo checkout under test, with `AUTH_METHOD` unset (waterfall), a service account also configured if available, and no `ENABLED_TOOLS`:

```bash
TOKEN_PATH=<copy> CREDENTIALS_PATH=<oauth client json> DEBUG_LEVEL=DEBUG LOG_FILE=<tmp log> uv run mcp-gee-sweet < /dev/null
```

Repeat once with `AUTH_METHOD=oauth`.

**Checks**
- The process exits on its own with a non-zero status within a few seconds (no hang), and no browser window or `Please visit this URL to authorize` prompt appears
- stderr contains `MissingOAuthScopesError` with a message naming `https://www.googleapis.com/auth/calendar` and telling you to run `mcp-gee-sweet auth` and then restart (issue #811; before it, the text said to delete the token file or run `scripts/oauth_setup.py`)
- `<tmp log>` contains an `OAuth startup failed:` line with the same message
- Waterfall run: no `Waterfall: using service account` line
- The token copy's contents are unchanged afterwards

**Cleanup:** delete the token copy and the temp log.

**Result (2026-09-25, PR #807 round 2 @ 8f67604, Kit) ✅ PASS**
Token copy: `calendar` removed from `scopes` (`spreadsheets`, `drive`, `drive.activity.readonly`, `gmail.modify` kept), `expiry` in the future. Waterfall run (`AUTH_METHOD` unset, `SERVICE_ACCOUNT_PATH` set): exit 1 after ~2s. stderr has `MissingOAuthScopesError: The OAuth token at '<copy>' wasn't authorized for scope(s) the enabled tools require: https://www.googleapis.com/auth/calendar. Delete '<copy>' and restart the server (or run scripts/oauth_setup.py) ...`. LOG_FILE has `ERROR mcp_gee_sweet.auth OAuth startup failed: <same message>`, 0 `Waterfall: using service account` lines, 0 `Please visit` prompts. `AUTH_METHOD=oauth` run: identical (exit 1 after ~2s, same stderr + log line). Token copy's sha1 unchanged across both runs.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6** — Fabricated scratch token (fake values, `scopes` without `calendar`, expiry 2099), dummy client; no real token copied. Waterfall run (SA key also set): exit 1 in 1.6s; stderr `MissingOAuthScopesError: The OAuth token at '<tok>' wasn't authorized for scope(s) the enabled tools require: https://www.googleapis.com/auth/calendar. To authorize, run \`mcp-gee-sweet auth\` ... then restart the server or reconnect to it.`; LOG_FILE has `OAuth startup failed:`; 0 `Waterfall: using service account`, 0 `Please visit`. `AUTH_METHOD=oauth` run: identical. Token sha1 unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M** — Fabricated scratch token (fake values, `scopes` without `calendar`, expiry 2099) and dummy client JSON; no real token copied. Waterfall run (SA key also set, no ENABLED_TOOLS): exit 1 in 1.9 s, stdin /dev/null; stderr `mcp_gee_sweet.auth.MissingOAuthScopesError: The OAuth token at '<tok>' wasn't authorized for scope(s) the enabled tools require: https://www.googleapis.com/auth/calendar. To authorize, run `mcp-gee-sweet auth` ... then restart the server or reconnect to it.`; LOG_FILE has `ERROR mcp_gee_sweet.auth OAuth startup failed: <same>`; 0 `Waterfall: using service account`, 0 `Please visit`. `AUTH_METHOD=oauth` run: same, exit 1 in 1.9 s. Token file mtime unchanged (written 15:47:27, before both runs).

---

### TC-I35: stdio with no token starts without Google access; tools return the `mcp-gee-sweet auth` instructions, never a browser consent (issue #811) ⚠️ local-filesystem

**Background:** with no usable token, `_oauth_creds` used to call `InstalledAppFlow.run_local_server` inside the lifespan. Under stdio that blocked startup with no timeout, `print()`ed the "Please visit this URL" prompt onto stdout (the JSON-RPC channel), and the client gave up (`CONNECT_TIMEOUT` after 30s in Claude Code). #811 turns the in-server consent off for stdio. With `AUTH_METHOD=oauth`, the server starts without Google services, and every tool raises the authorize instructions.

**Setup**
- An OAuth client JSON (`CREDENTIALS_PATH`). No user token is needed; any client JSON works, since no consent runs.
- A `TOKEN_PATH` that does not exist, in a directory that does. A missing parent directory fails the pre-consent writability check instead, which under SSE (TC-I38, TC-I40) degrades before any prompt is printed.

**Action**
Run the server under a real MCP stdio client (e.g. the `mcp` SDK's `stdio_client` + `ClientSession`), with `DEBUG_LEVEL=DEBUG` and `LOG_FILE=<tmp log>`:

```
AUTH_METHOD=oauth
TOKEN_PATH=<nonexistent path>
CREDENTIALS_PATH=<oauth client json>
BROWSER=/usr/bin/true
```

Then call `search_files` with `max_results: 1`, and read `server://auth-status`.

**Checks**
- `initialize` completes within a few seconds, with no browser window and no `Please visit` text (the stdio stream stays valid JSON-RPC)
- `search_files` returns an error result whose text says there's no usable OAuth token at `<nonexistent path>`. Since #873 (a client with no elicitation callback, as here) the text then gives a `https://accounts.google.com/...` consent link, and the alternative of running `mcp-gee-sweet auth` (and `uvx mcp-gee-sweet auth` for a PyPI install) with the same `TOKEN_PATH`/`CREDENTIALS_PATH`/`ENABLED_TOOLS`, then retrying the call. It no longer says to restart.
- `auth-status` reports `auth_method: "none"`, `limited_tools: ["*"]`, and one `oauth_not_authorized` limitation
- `<tmp log>` has a `WARNING ... Starting without Google access:` line and a `"TOOL search_files" 401` access line
- `<nonexistent path>` still does not exist

**Cleanup:** delete the temp log.

**Result (2026-09-26, PR #828 round 1 @ 69d6dbf, Sky) ✅ PASS**
Real `mcp` SDK `stdio_client` + `ClientSession`. `initialize` OK in 1.9s, 0 `Please visit` in stderr or LOG_FILE. `list_spreadsheets` returned an error result: `No usable OAuth token at '<nonexistent>', and this server can't ask for consent itself over the stdio transport. To authorize, run \`mcp-gee-sweet auth\` in a terminal (\`uvx mcp-gee-sweet auth\` for a PyPI install) with the same TOKEN_PATH (...), CREDENTIALS_PATH (...) and ENABLED_TOOLS as this server, then restart the server.` `auth-status`: `auth_method: "none"`, `limited_tools: ["*"]`, one `oauth_not_authorized` limitation. LOG_FILE has `WARNING mcp_gee_sweet.auth Starting without Google access: ...` and `"TOOL list_spreadsheets" 401`. The token path's parent dir was never created.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
Same as round 1: `initialize` 1.8s, error result with the instructions (now ending `then restart the server or reconnect to it.`), `auth-status` `none` / `oauth_not_authorized`, `"TOOL list_spreadsheets" 401`, 0 `Please visit`. Gate now reads the connection's own `lifespan_context.unauthorized_message`.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
`initialize` 1.9s, 0 `Please visit` in the log. `list_spreadsheets` error text: `No usable OAuth token at '<nonexistent>'. To re-authorize, open this link in a browser and approve access within <N>s, then retry the call: https://accounts.google.com/o/oauth2/auth?...`, then `Or run \`mcp-gee-sweet auth\` ... (\`uvx mcp-gee-sweet auth\` ...) ... then retry the call: the server picks up the new token without a restart.` No restart instruction in the tool text. `auth-status`: `none`, `["*"]`, one `oauth_not_authorized`. The log has `Starting without Google access:` and `"TOOL list_spreadsheets" 401`. The token path still doesn't exist. (`auth-status`'s own `reason`/`alternatives` still say `then restart the server or reconnect to it`, which is review finding 9, not this case's check.)

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
`initialize` 1.7s, 0 `Please visit`. `list_spreadsheets`: `No usable OAuth token at '<nonexistent>'.`, then the link, then the CLI alternative ending `then retry the call: the server picks up the new token without a restart.`. No restart wording. `auth-status` `none` / `["*"]` / one `oauth_not_authorized`. The log has `Starting without Google access:` and `"TOOL list_spreadsheets" 401`. The token path still doesn't exist.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, SDK stdio, dummy OAuth client** — `AUTH_METHOD=oauth`, nonexistent `TOKEN_PATH` in an existing dir. `initialize` 1.6s, 0 `Please visit` in stderr and log. `list_spreadsheets` → error `No usable OAuth token at '<path>'. To re-authorize, open this link ... within 299s, then retry the call: https://accounts.google.com/o/oauth2/auth?...`, then the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` alternative with the same TOKEN_PATH/CREDENTIALS_PATH/ENABLED_TOOLS, ending `... without a restart.` No restart wording. auth-status `none`, `["*"]`, one `oauth_not_authorized`. Log: `Starting without Google access:` and `"TOOL list_spreadsheets" 401`. Token path still absent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, SDK stdio, dummy client** — `AUTH_METHOD=oauth`, nonexistent TOKEN_PATH in an existing dir, `BROWSER=/usr/bin/true`: `initialize` ~1.9 s; 0 `Please visit` in stderr. `list_spreadsheets` → `is_error=True`, "No usable OAuth token at '<path>'. To re-authorize, open this link in a browser and approve access within 299s, then retry the call: https://accounts.google.com/o/oauth2/auth?... Or run `mcp-gee-sweet auth` in a terminal (`uvx mcp-gee-sweet auth` for a PyPI install) ..."; no "restart". auth-status: `auth_method: "none"`, `limited_tools: ["*"]`, one `oauth_not_authorized` limitation. Log: `WARNING ... Starting without Google access:` and `"TOOL list_spreadsheets" 401`. TOKEN_PATH still absent afterwards.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, worktree client JSON, `AUTH_METHOD=oauth`, nonexistent `TOKEN_PATH` in an existing scratch dir, `BROWSER=/usr/bin/true`, `DEBUG_LEVEL=DEBUG` + `LOG_FILE`. `initialize` OK in under 2 s, 0 `Please visit` in stderr and the log. `search_files(max_results=1)`: `is_error`, `No usable OAuth token at "<path>". To re-authorize, open this link in a browser and approve access within 299s, then retry the call: https://accounts.google.com/o/oauth2/auth?... Or run `mcp-gee-sweet auth` in a terminal (`uvx mcp-gee-sweet auth` for a PyPI install) with the same TOKEN_PATH ..., CREDENTIALS_PATH ... and ENABLED_TOOLS as this server, then retry the call: ...`; no restart wording. auth-status `none`, `["*"]`, one `oauth_not_authorized`. Log: `WARNING ... Starting without Google access:` and `"TOOL search_files" 401`. `TOKEN_PATH` still absent.

---

### TC-I36: stdio waterfall with no token falls through to a service account, and starts without access only if nothing else works (issue #811) ⚠️ local-filesystem

**Background:** in the waterfall, OAuth needing consent is a reason to try the service account and ADC, not to fail. If neither is available, the OAuth client JSON on disk shows OAuth was the intended method, so the server starts without access and reports the OAuth instructions, rather than failing with "All authentication methods failed" (which a stdio client would only see as `Connection closed`).

**Setup:** same as TC-I35, plus the team service-account key file for run 1.

**Action**
Run 1 (`AUTH_METHOD` unset, `SERVICE_ACCOUNT_PATH=<SA key>`): call `search_files` with `max_results: 1`, then read `server://auth-status`.
Run 2 (`AUTH_METHOD` unset, `SERVICE_ACCOUNT_PATH=<nonexistent>`, `CREDENTIALS_CONFIG` empty, `GOOGLE_APPLICATION_CREDENTIALS=<nonexistent>`): same calls.

**Checks**
- Run 1: `search_files` returns a normal result; `auth-status` reports `auth_method: "service_account"`; the log has `Waterfall: OAuth needs consent` then `Waterfall: using service account`
- Run 2: same outcome as TC-I35 (error result with the `mcp-gee-sweet auth` instructions, `auth_method: "none"`)
- Neither run shows a browser window or a `Please visit` prompt

**Cleanup:** none.

**Result (2026-09-26, PR #828 round 1 @ 69d6dbf, Sky) ✅ PASS**
Run 1 (team SA key): `initialize` 1.7s, `list_spreadsheets` normal result (`is_error=False`), `auth-status` `auth_method: "service_account"`; log has `Waterfall: OAuth needs consent (...), trying service account` then `Waterfall: using service account`. Run 2 (SA/ADC paths nonexistent, `CREDENTIALS_CONFIG` empty): same outcome as TC-I35 (error result with the `mcp-gee-sweet auth` instructions, `auth_method: "none"`, `401` access line); log has `Waterfall: ADC unavailable (File <nonexistent> was not found.)` then the `Starting without Google access` warning. 0 `Please visit` in either run.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
Run 1: `list_spreadsheets` normal, `auth_method: "service_account"`, `OAuth needs consent` → `using service account`. Run 2: degraded as TC-I35; the warning now ends `The fallbacks weren't usable either: no service account key file at SERVICE_ACCOUNT_PATH ('<nonexistent>'); ADC failed (File <nonexistent> was not found.).` Extra probe (not a check here): a *malformed* SA key file or `CREDENTIALS_CONFIG` still fails startup outright (stdio client sees `Connection closed`) with the SA exception, since the waterfall's SA step has no try, same as before this PR. That's not masking, so it's not a finding.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, SDK stdio** — Run 1 (SA key in place): `list_spreadsheets` normal (`is_error=False`), auth-status `service_account`, log `Waterfall: OAuth needs consent` then `Waterfall: using service account`. Run 2 (SA/ADC nonexistent, `CREDENTIALS_CONFIG` empty): same error as TC-I35, `auth_method: "none"`, `401` access line, log `Waterfall: ADC unavailable` + `Starting without Google access`; the reason ends `The fallbacks weren't usable either: no service account key file at SERVICE_ACCOUNT_PATH (...); ADC failed (File ... was not found.).` 0 `Please visit` in both.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, SDK stdio, dummy client** — Run 1 (SA key in place): `list_spreadsheets` normal (`is_error=False`), auth-status `service_account`, log `Waterfall: OAuth needs consent (...)` then `Waterfall: using service account`. Run 2 (SA path and GOOGLE_APPLICATION_CREDENTIALS nonexistent, CREDENTIALS_CONFIG empty): log `Waterfall: OAuth needs consent`, `Waterfall: ADC unavailable`, `Starting without Google access`; same error and `auth_method: "none"` as TC-I35. 0 `Please visit` in either run.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, worktree client JSON, nonexistent `TOKEN_PATH`. Run 1 (team SA key): `search_files(max_results=1)` normal (`is_error=False`), auth-status `service_account`, log `Waterfall: OAuth needs consent (...), trying service account` then `Waterfall: using service account`. Run 2 (SA path and `GOOGLE_APPLICATION_CREDENTIALS` nonexistent, `CREDENTIALS_CONFIG` empty): log `Waterfall: OAuth needs consent`, `Waterfall: ADC unavailable (File ... was not found.)`, `Starting without Google access: ... The fallbacks weren't usable either: ...`; `search_files` → the TC-I35 error, `auth_method: "none"`, `"TOOL search_files" 401`. 0 `Please visit` in either run.

---

### TC-I37: `mcp-gee-sweet auth` writes a token a stdio server then uses (issue #811) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** `scripts/oauth_setup.py` isn't in the wheel, so a PyPI/`uvx` user had no way to authorize except restarting the server and completing a consent flow they might not see. #811 adds the `mcp-gee-sweet auth` subcommand. It runs the consent for the scopes the registered tools need and overwrites `TOKEN_PATH`.

**Setup**
- The team OAuth client JSON (`CREDENTIALS_PATH`) and a scratch `TOKEN_PATH` that does not exist yet.
- Playwright to complete the consent page (see `docs/qa/playwright_oauth.md`), respecting the Playwright mutex in `docs/qa/run.md`.

**Action**
1. In a terminal: `TOKEN_PATH=<scratch> CREDENTIALS_PATH=<client json> ENABLED_TOOLS=search_files uv run mcp-gee-sweet auth --no-browser`
2. Navigate Playwright to the printed URL and complete the consent.
3. Start a stdio server with the same three env vars and `AUTH_METHOD=oauth`; call `search_files` with `max_results: 1`.
4. Deny path: delete `<scratch>`, rerun step 1, and on the consent page click **Cancel** / deny instead of allowing.

**Checks**
- Step 1 prints `Credentials :`, `Token target:` and `Scopes :` lines. The scopes are the four base scopes only, with no `gmail.modify` (the `ENABLED_TOOLS` filter narrows them), followed by a `Please visit this URL` line with an `accounts.google.com` URL
- After consent, the command prints `Saved the token to <scratch>` and exits 0; `<scratch>` exists, its `scopes` list the four base scopes, and its mode is `0600` (`stat -f %Lp <scratch>` on macOS, `stat -c %a` on Linux prints `600`)
- Step 3's `search_files` returns a normal result, and `auth-status` reports `auth_method: "oauth"`
- Step 4: the command exits 1 with a single `ERROR: ...` line on stderr naming the denial (e.g. `access_denied`), no Python traceback, and `<scratch>` is not created
- With a nonexistent `CREDENTIALS_PATH`, `mcp-gee-sweet auth` exits 1 with `ERROR: ... not found` on stderr

**Cleanup:** delete `<scratch>`, and revoke the scratch grant at https://myaccount.google.com/permissions if it created a separate entry.

**Result (2026-09-26, PR #828 round 1 @ 69d6dbf, Sky) ⏳ PARTIAL — consent steps deferred to the fix round**
Step 1 (killed before consent): printed `Credentials :`, `Token target:`, `Scopes      :` with the four base scopes only (no `gmail.modify`), then `Please visit this URL to authorize this application: https://accounts.google.com/o/oauth2/auth?...`; no token written. Error case: nonexistent `CREDENTIALS_PATH` exited 1 with `ERROR: '<path>' not found. Set CREDENTIALS_PATH or provide credentials.json.` on stderr. Steps 2–3 (Playwright consent, then a stdio server using the new token) not run this round: `run_auth_command` changes in the round-1 send-back (code-review findings 4/5/10 on PR #828), so the consent path is re-run against the fixed code. Also observed live (finding 5): `mcp-gee-sweet --include-tools list_spreadsheets auth --no-browser` skipped the auth branch entirely (no `Credentials :` line) and started a stdio MCP server instead.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
Playwright signed-in check passed (fixture doc title). Step 1: `Credentials :` / `Token target:` / `Scopes      :` (4 base scopes, no `gmail.modify`) + `Please visit` URL. Step 2: chose the Workspace fixture account, Allow → callback `?state=...&code=...&scope=<4 base scopes>`. Command printed `Saved the token to <scratch>. Restart the server to pick it up.`, exit 0; `stat -f %Lp` = `600`; token `scopes` = the 4 base scopes. Step 3: stdio `list_spreadsheets` normal result, `auth-status` `auth_method: "oauth"`, no limitations. Step 4 (deny): Cancel → callback `?error=access_denied`; exit 1, stderr `ERROR: AccessDeniedError: (access_denied) `, 0 `Traceback`, no token file. Same OAuth client + account as the existing grant, so no separate permissions entry to revoke.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6** — Ran: step 1 with `ENABLED_TOOLS=list_spreadsheets` (dummy client JSON): `Credentials :`, `Token target:`, `Scopes :` = the 4 base scopes, no `gmail.modify`, then `Please visit this URL ... https://accounts.google.com/o/oauth2/auth?...`; killed, no token written. Nonexistent `CREDENTIALS_PATH`: exit 1, `ERROR: RuntimeError: '<path>' not found. Set CREDENTIALS_PATH or provide credentials.json.` Didn't run: steps 2–4 (Playwright consent with the team client, the stdio server on the new token, the Cancel/deny path) — no browser on this shard; deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M (dummy client JSON)** — Ran: step 1 with `ENABLED_TOOLS=list_spreadsheets`: `Credentials :`, `Token target:`, `Scopes :` = the 4 base scopes (no gmail.modify), then `Please visit this URL to authorize this application: https://accounts.google.com/...` (killed after 8 s; no token written). Last check: nonexistent CREDENTIALS_PATH → exit 1, `ERROR: RuntimeError: '<path>' not found. Set CREDENTIALS_PATH or provide credentials.json.` Didn't run: steps 2–4 (real consent with the team OAuth client, the saved token's 0600 mode, the stdio server using it, the Deny path) — need OAuth consent, deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard P (stdio OAuth server, worktree token in place)** — Ran only an analog of step 3: `AUTH_METHOD=oauth`, `ENABLED_TOOLS=list_spreadsheets` on the worktree's existing token (not a token the `auth` command just wrote): 4 tools listed (`list_spreadsheets` + the three tool-search tools), `list_spreadsheets(max_results=1)` normal, auth-status `auth_method: "oauth"`, no limitations, 0 `Please visit`. Didn't run: steps 2–4 (consent in a browser with the team client, the new token's 0600 mode and scopes, the Cancel/deny path) — need a person to complete OAuth consent, deferred to Aziz. Combined with shard M (step 1 + missing-CREDENTIALS_PATH check passed): PARTIAL.

**Result (2026-12-13, PR #1881 round 1, Kit) ⏭️ SKIP** — Steps 2 and 4, and the 0600-mode and saved-scopes checks, need an interactive browser OAuth consent, which this parallel shard doesn't run. What did run: step 1 with `ENABLED_TOOLS=search_files` (the changed step) printed `Credentials :`, `Token target:`, `Scopes :` with the 4 base scopes (no `gmail.modify`), then `Please visit this URL to authorize this application: https://accounts.google.com/...`; killed at 8 s with no token written. A nonexistent `CREDENTIALS_PATH` exited 1 with `ERROR: RuntimeError: "<path>" not found. Set CREDENTIALS_PATH or provide credentials.json.` Step 3's call, on the worktree's existing token rather than one the command wrote (`AUTH_METHOD=oauth`, `ENABLED_TOOLS=search_files`): `search_files` plus the three tool-search tools listed, `search_files(max_results=1)` normal, auth-status `oauth` with no limitations.

---

### TC-I38: over SSE, a missing token still runs the consent flow, with its prompt on stderr only (issue #811) ⚠️ local-filesystem

**Background:** an SSE server has no protocol traffic on stdout, but #811 still moves the consent prompt to stderr, and bounds the wait at 5 minutes (`OAUTH_CONSENT_TIMEOUT_SECONDS`). On a timeout, the server starts without access, the same way TC-I35 does (see TC-I40 for that path).

**Setup:** same as TC-I35.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<nonexistent>`, `CREDENTIALS_PATH=<client json>`, `BROWSER=/usr/bin/true`, `PORT=<free port>`, `PYTHONUNBUFFERED=1`, with stdout and stderr redirected to separate files. Open `http://127.0.0.1:<port>/sse` to trigger the lifespan, wait a few seconds, then send the server `SIGTERM` (since #833 it stops the server during the consent wait; TC-I43 covers that).

**Checks**
- The stdout file has no `Please visit` line. It may hold uvicorn access-log lines (`"GET /sse HTTP/1.1" 200`): since #833 the event loop keeps serving while the consent waits, and uvicorn logs access to stdout
- The stderr file contains `Please visit this URL to authorize this application: https://accounts.google.com/...`

**Cleanup:** make sure nothing is still listening on `<port>` (`lsof -i :<port>`).

**Result (2026-09-26, PR #828 round 1 @ 69d6dbf, Sky) ✅ PASS**
stdout file 0 bytes. stderr has `Please visit this URL to authorize this application: https://accounts.google.com/o/oauth2/auth?...` (full scope set incl. `gmail.modify`, redirect to a random localhost port), after the uvicorn startup lines and `AUTH_METHOD=oauth`. Process group SIGKILLed; `lsof -i :<port>` empty afterward.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
stdout 0 bytes; stderr has the `Please visit ... https://accounts.google.com/o/oauth2/auth?...` prompt; port released. (A first attempt with `TOKEN_PATH` under a nonexistent directory printed no prompt: the new pre-consent writability check degraded with `the browser consent failed (RuntimeError: The directory for TOKEN_PATH ... doesn't exist...)`, and later connections logged `an earlier browser consent in this server process didn't complete`. Correct behavior; the Setup now says the parent directory must exist.)

**Result (2026-10-01, PR #867 round 1 @ 9f34468, Sky) ✅ PASS**
Stopped with SIGTERM, not SIGKILL. stdout had 0 `Please visit` lines, only uvicorn access lines (`GET /sse 200`, `POST /messages/ 202`). stderr had `Please visit this URL to authorize this application: https://accounts.google.com/...`. Server exited on SIGTERM and the port was released.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, dummy client** — stdout had 0 `Please visit` (only `INFO: ... "GET /sse HTTP/1.1" 200 OK`); stderr had `Please visit this URL to authorize this application: https://accounts.google.com/o/oauth2/auth?...`. SIGTERM exit 0.23s; `lsof` empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, dummy client** — `--transport sse`, `AUTH_METHOD=oauth`, nonexistent TOKEN_PATH, `BROWSER=/usr/bin/true`, PYTHONUNBUFFERED=1, separate stdout/stderr files; raw `GET /sse` (Host with port), 3 s wait, SIGTERM (exit 0.54 s, rc 143 = uv forwarding the signal). stdout: 0 `Please visit`, only `"GET /sse HTTP/1.1" 200 OK`; stderr: 1 `Please visit this URL to authorize this application: https://accounts.google.com/o/oauth2/auth?...`. Port free afterwards. (A first attempt with a bare `Host: 127.0.0.1` header got `421 Misdirected Request` — the server's host check wants the port; harness error, not a finding.)

---

### TC-I39: `mcp-gee-sweet auth` argument handling and pre-consent checks (issue #811) ⚠️ local-filesystem

**Background:** PR #828 QA round 1 found that `auth` was only recognized as the first argument. `mcp-gee-sweet --include-tools X auth` started a stdio server instead, although `docs/auth.md` documents `--include-tools` as narrowing the scopes. Unknown flags were silently ignored. A missing `TOKEN_PATH` directory also only failed *after* the consent, losing the refresh token the user had just granted.

**Setup:** any OAuth client JSON (no consent is completed), a scratch directory.

**Action** (each with `CREDENTIALS_PATH=<client json>`, `BROWSER=/usr/bin/true`, stdin from `/dev/null`)
1. `TOKEN_PATH=<scratch>/t.json uv run mcp-gee-sweet --include-tools search_files auth --no-browser`: kill it once the URL is printed
2. `uv run mcp-gee-sweet auth --no-browswer` (typo intended)
3. `TOKEN_PATH=<scratch>/no-such-dir/t.json uv run mcp-gee-sweet auth --no-browser`
4. `uv run mcp-gee-sweet --include-tools auth` with `AUTH_METHOD=oauth TOKEN_PATH=<scratch>/t.json`: kill it after a few seconds (a tool named `auth` is a value here, not the subcommand)

**Checks**
- 1: prints `Credentials :`, a `Scopes :` line with the four base scopes only, and a `Please visit this URL` line. It's the auth command, not a server
- 2: exits 2 with `mcp-gee-sweet auth: error: unrecognized arguments: --no-browswer`
- 3: exits 1 with `ERROR: RuntimeError: The directory for TOKEN_PATH (...) doesn't exist. Create it first.`, and no `Please visit` line (it fails before the consent starts)
- 4: no `Credentials :` line; the process runs as a stdio server (with stdin from `/dev/null` it exits on EOF right away, so the evidence is the lifespan's `Starting without Google access` line on stderr, not the process staying alive)
- No run leaves a token file behind in `<scratch>`

**Cleanup:** delete `<scratch>`.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
1: `Credentials :`, `Scopes      :` with the 4 base scopes, `Please visit` URL (the auth command, not a server). 2: exit 2, `mcp-gee-sweet auth: error: unrecognized arguments: --no-browswer`. 3: exit 1, `ERROR: RuntimeError: The directory for TOKEN_PATH ('<scratch>/no-such-dir/t.json') doesn't exist. Create it first.`, 0 `Please visit`, 0 `Traceback`. 4: 0 `Credentials :` lines; stderr has `WARNING mcp_gee_sweet.auth Starting without Google access: ...` (a stdio server's lifespan), exited on stdin EOF. No token file left in `<scratch>`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, dummy OAuth client JSON in scratch** — 1: `--include-tools list_spreadsheets auth --no-browser` printed `Credentials :`, `Scopes :` with the 4 base scopes, and `Please visit` (the auth command); killed. 2: `auth --no-browswer` → exit 2, `mcp-gee-sweet auth: error: unrecognized arguments: --no-browswer`. 3: TOKEN_PATH under a missing dir → exit 1, `ERROR: RuntimeError: The directory for TOKEN_PATH (...no-such-dir/t.json) doesn't exist. Create it first.`, 0 `Please visit`, no traceback. 4: `--include-tools auth` with `AUTH_METHOD=oauth` → no `Credentials :` line; stderr `WARNING mcp_gee_sweet.auth Starting without Google access: No usable OAuth token at ...` (a stdio server), exit 0 on stdin EOF. No token file left; `no-such-dir` not created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, dummy client JSON** — 1: `--include-tools list_spreadsheets auth --no-browser` printed `Credentials :`, `Token target:`, `Scopes :` with the 4 base scopes, and `Please visit this URL ...` (the auth command, not a server; killed at 8 s; needed PYTHONUNBUFFERED=1 to see stdout before the kill). 2: exit 2, `mcp-gee-sweet auth: error: unrecognized arguments: --no-browswer`. 3: exit 1, `ERROR: RuntimeError: The directory for TOKEN_PATH ('.../no-such-dir/t.json') doesn't exist. Create it first.`, no `Please visit`. 4: no `Credentials :` line; it ran as a stdio server (`ENABLED_TOOLS: ignoring auth, which names no tool or tool group`, `Starting without Google access`, exit 0 on stdin EOF). Scratch dir empty afterwards.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Worktree client JSON, `BROWSER=/usr/bin/true`, stdin /dev/null. 1: `--include-tools search_files auth --no-browser` printed `Credentials :`, `Token target:`, `Scopes :` with the 4 base scopes, then `Please visit this URL ... https://accounts.google.com/...` (the auth command, not a server; killed at 8 s). 2: exit 2, `mcp-gee-sweet auth: error: unrecognized arguments: --no-browswer`. 3: exit 1, `ERROR: RuntimeError: The directory for TOKEN_PATH ("<scratch>/no-such-dir/t.json") doesn't exist. Create it first.`, no `Please visit`. 4: `--include-tools auth` with `AUTH_METHOD=oauth`: no `Credentials :`; stderr `ENABLED_TOOLS: ignoring auth, ...` and `Starting without Google access: ...`, exit 0 on stdin EOF. Scratch dir empty afterwards.

---

### TC-I40: SSE with no token: one consent attempt per process, per-connection state, and any consent failure degrades (issue #811) ⚠️ local-filesystem

**Background:** mcp v2 runs the lifespan once per SSE connection. PR #828 round 1 kept the degraded state in a process-wide global and re-ran the blocking consent on every connection. A second connection cleared the message the first one relied on, and each attempt blocked every session for the full timeout. Only a timeout degraded; a stray request to the callback port (or a Deny) failed the lifespan outright. Now the state lives on each connection's context, and the consent is attempted at most once per process. After that, connections re-read `TOKEN_PATH`. Any consent failure degrades. `OAUTH_CONSENT_TIMEOUT_SECONDS` shortens the wait for this test.

**Setup:** same as TC-I35. A small script using the `mcp` SDK's `sse_client` + `ClientSession`.

**Action**
Run 1: start `uv run mcp-gee-sweet --transport sse` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<nonexistent>`, `CREDENTIALS_PATH=<client json>`, `BROWSER=/usr/bin/true`, `PORT=<free port>`, `OAUTH_CONSENT_TIMEOUT_SECONDS=4`, stderr to a file, in its own process group.
1. Open connection A, `initialize`, call `search_files` with `max_results: 1`
2. While A stays open, open connection B, `initialize`, call the same tool, and close B
3. Call the tool on A again

Run 2: restart the server the same way. Open a connection (its `initialize` blocks on the consent). While it waits, read the callback port from the `redirect_uri=http%3A%2F%2Flocalhost%3A<port>` in the stderr file, and send `GET http://localhost:<port>/?state=bogus&code=x`.

**Checks**
- Run 1, A: opening the connection takes about 4s (the lifespan, and so the consent wait, runs when the SSE stream opens, before `initialize`); A's `Starting without Google access` line in the stderr file says the browser consent wasn't completed within 4s and gives the `mcp-gee-sweet auth` instructions. (Since #873 the tool error itself is the call's own consent offer, a link plus the `mcp-gee-sweet auth` alternative, for every connection here, so each connection's reason is read from its lifespan line.)
- Run 1, B: the connection opens and initializes in well under a second (no second consent wait); B's lifespan line says an earlier browser consent in this server process didn't complete
- Run 1, step 3: A's call still gets its consent offer, and the stderr file still has A's `within 4s` line alongside B's (B didn't overwrite A's state)
- Run 1: the stderr file has exactly one `Please visit` prompt
- Run 2: the connection initializes right after the stray request (no 4s wait), and its lifespan line says `the browser consent failed` with the `mcp-gee-sweet auth` instructions. The lifespan doesn't crash.

**Cleanup:** SIGTERM each server (it exits within a few seconds, #833); confirm `lsof -i :<port>` is empty.

**Result (2026-09-26, PR #828 round 2 @ f633c4c, Sky) ✅ PASS**
`mcp` SDK `sse_client`. Run 1: A opened (≈4s consent wait inside the SSE connect; `initialize` itself 0.0s) → error `...the browser consent wasn't completed within 4s. To authorize, run \`mcp-gee-sweet auth\`...`. B (A still open): connected + initialized 0.00s → `...an earlier browser consent in this server process didn't complete (it isn't retried, since waiting for it blocks every connection)`. A again: still `within 4s`. stderr: exactly 1 `Please visit`. Run 2: stray `GET http://localhost:<cb>/?state=bogus&code=x` fired while the connection was opening; connect+init finished 0.02s after it, tool error `...the browser consent failed (MismatchingStateError: (mismatching_state) CSRF Warning! State not equal in request and response.). To authorize, run \`mcp-gee-sweet auth\`...`; lifespan didn't crash. `lsof -i :<port>` empty after both.

**Result (2026-10-01, PR #867 round 1 @ 9f34468, Sky) ✅ PASS**
`mcp` SDK `sse_client`. Run 1: A open+init 4.09s; tool error `...the browser consent wasn't completed within 4s. To authorize, run \`mcp-gee-sweet auth\`...`. B (A still open) open+init 0.01s; error `...an earlier browser consent in this server process didn't complete (it isn't retried, so new connections don't each wait for it again)`. A again: still `within 4s`. stderr had exactly 1 `Please visit`. Run 2: init 0.01s after the stray `GET /?state=bogus&code=x`; error `...the browser consent failed (MismatchingStateError: ...)`, and the lifespan didn't crash. SIGTERM exits took 0.28s each, and `lsof -i :<port>` was empty after both.

**Result (2026-10-01, PR #867 round 2 @ a4c18c9, Sky) ✅ PASS**
Same as round 1. Run 1: A open+init 4.09s with `within 4s`; B 0.01s with `an earlier browser consent ... didn't complete`; A again still `within 4s`; 1 `Please visit`. Run 2: init 0.01s after the stray request; `the browser consent failed (MismatchingStateError ...)`. SIGTERM exits 0.17s / 0.23s, and `lsof` was empty.

**Result (2026-10-01, PR #867 round 3 @ de28f97, Sky) ✅ PASS**
Run 1: A 4.10s with `within 4s`; B 0.01s with `an earlier browser consent ... didn't complete`; A again still `within 4s`; 1 `Please visit`. Run 2: init 0.01s after the stray request, `the browser consent failed (MismatchingStateError ...)`. SIGTERM exits 0.24s / 0.24s. (Run 1's `lsof -i :<port>` matched an unrelated macOS process, `PowerChime`, on the same port number over IPv6. That was port reuse, not the server.)

**Result (2026-10-01, PR #867 round 5 @ b306ce0, Sky) ✅ PASS**
Run 1: A 4.08s with `within 4s`; B 0.01s with `an earlier browser consent ... didn't complete`; A again still `within 4s`; 1 `Please visit`. Run 2: init 0.01s after the stray request, `the browser consent failed`. SIGTERM exits 0.29s / 0.27s, and `lsof` was empty.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, dummy client, `OAUTH_CONSENT_TIMEOUT_SECONDS=4`** — Run 1: A open+init 4.04–4.09s; B (A open) open+init 0.01s; 1 `Please visit` in stderr. Per-connection lifespan state (stderr): A `Starting without Google access: ... the browser consent wasn't completed within 4s. To authorize, run \`mcp-gee-sweet auth\`...`; B `... an earlier browser consent in this server process didn't complete (it isn't retried, so new connections don't each wait for it again)`. Run 2: init 0.00–0.01s after the stray `GET /?state=bogus&code=x`; lifespan `... the browser consent failed (MismatchingStateError: (mismatching_state) CSRF Warning! ...)`, no crash. SIGTERM exits 0.17–0.22s, `lsof` empty. **Stale wording:** the checks expect those reasons in each *tool* error; since #873 a degraded connection's tool call instead offers its own consent link (`No usable OAuth token at '<path>'. To re-authorize, open this link ... within 3s ...` + the `mcp-gee-sweet auth` alternative), for A, B, A-again and run 2 alike, so the "A again still says within 4s" check is now read from the lifespan line, not the tool text. TC-I35 was updated for #873; this case wasn't.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, dummy client, `OAUTH_CONSENT_TIMEOUT_SECONDS=4`, ENABLED_TOOLS=all** — Run 1: A open+initialize 4.13 s; B (A open) open+init+call 0.02 s; exactly 1 `Please visit` in stderr. Lifespan lines (stderr): A `Starting without Google access: ... the browser consent wasn't completed within 4s. To authorize, run `mcp-gee-sweet auth` ...`; B `... an earlier browser consent in this server process didn't complete (it isn't retried, ...)`. Run 2: stray `GET /?state=bogus&code=x` to the callback port at 0.06 s → initialize at 0.06 s (no 4 s wait); lifespan `... the browser consent failed (MismatchingStateError: (mismatching_state) CSRF Warning! ...)`, no traceback. SIGTERM exits 0.25/0.24 s. Stale wording (same as ornithomimus noted): since #873 each tool call on a degraded connection offers its own consent link (`No usable OAuth token at '<path>'. To re-authorize, open this link ... within 3s ...` + the `mcp-gee-sweet auth` alternative, "picks up the new token without a restart") for A, B, A-again and run 2 alike, so the "within 4s" / "earlier consent" / "consent failed" reasons are read from the per-connection lifespan lines, not the tool text. Also: the case's `list_spreadsheets` is now deprecated and outside the `default` view, so with ENABLED_TOOLS unset an SDK client gets `Unknown tool: list_spreadsheets` — set ENABLED_TOOLS=all (or call `search_files`).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK `sse_client`, worktree client JSON, `OAUTH_CONSENT_TIMEOUT_SECONDS=4`, `ENABLED_TOOLS` unset (`search_files` is in the default view). Run 1: A open+init 4.12 s; B (A still open) open+init 0.01 s; exactly 1 `Please visit` in stderr. Lifespan lines: A `... the browser consent wasn't completed within 4s. To authorize, run `mcp-gee-sweet auth` ...`, B `... an earlier browser consent in this server process didn't complete (it isn't retried, so new connections don't each wait for it again)`. A, B and A-again each got `search_files`'s own consent-link error (`within 3s`) plus the `mcp-gee-sweet auth` alternative. Run 2: stray `GET /?state=bogus&code=x` to the callback port (sent to 127.0.0.1; `urllib` to `localhost` was refused here, harness only), initialize 0.01 s after it; lifespan `... the browser consent failed (MismatchingStateError: (mismatching_state) CSRF Warning! ...)`, 0 tracebacks. SIGTERM exits 0.18/0.12 s. Test-text drift fixed in the checks: since #873 the tool error is the call's own consent offer, so the per-connection reasons are read from the lifespan line (as the ornithomimus and ankylosaurus results noted).

---

### TC-I41: the Stop hook warns a lane session once its context passes the threshold, once per band (issue #847) ⚠️ local-filesystem

**Background:** `.claude/settings.json` runs `scripts/lane_context_hook.py` on every `Stop`. Inside a lane worktree (`.claude/worktrees/{ash,jay,sky,kit}`) it sums the latest main-thread assistant message's `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` from the session's own `transcript_path`. Past `LANE_CONTEXT_WARN_TOKENS` (default `DEFAULT_WARN_TOKENS` in the script) it shows a `systemMessage` suggesting `/clear` + `/team-member <Name>`. It warns again only after each further `LANE_CONTEXT_WARN_STEP` (default `DEFAULT_WARN_STEP`) tokens, tracked per session under `$TMPDIR/mcp-gee-sweet-lane-context/`. Other cwds get no output. The env vars lower the threshold so a fresh session crosses it.

**Setup:** this lane's worktree checked out on the PR branch (`.claude/settings.json` there carries the hook). `<scratch>` is a fresh empty directory used as `TMPDIR`.

**Action** (all from the lane worktree root)
1. `LANE_CONTEXT_WARN_TOKENS=1000 LANE_CONTEXT_WARN_STEP=10000000 TMPDIR=<scratch> claude -p "Reply with just: ok" --model haiku --output-format stream-json --verbose --include-hook-events > <scratch>/s1.jsonl`. Note the `session_id` from its `init` line.
2. Same env, `claude -p "Reply with just: ok again" --resume <session_id> --model haiku --output-format stream-json --verbose --include-hook-events > <scratch>/s2.jsonl`
3. Pipe a hand-built Stop payload into the script with a non-lane cwd: `echo '{"hook_event_name":"Stop","cwd":"<repo root>/.claude/worktrees/bob","session_id":"x","transcript_path":"<step 1 transcript>"}' | LANE_CONTEXT_WARN_TOKENS=1000 TMPDIR=<scratch> python3 scripts/lane_context_hook.py`. The step 1 transcript is `~/.claude/projects/<lane worktree path, with / and . replaced by ->/<session_id>.jsonl`.

**Checks**
- Step 1: a `hook_response` line with `"hook_event":"Stop"`, `exit_code` 0 and empty `stderr`, whose `output` is a `systemMessage` starting `Lane context is ~<N>k tokens (warning threshold 1k)` and ending `/clear, then /team-member <Lane>.` (this lane's name, capitalized). `<N>k` matches the step 1 `assistant` line's `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`, rounded to thousands. An `informational` line shows the same text as `Stop says: ...`.
- Step 2: the Stop `hook_response` has an empty `output` (same band, so no second warning), and there's no `Stop says:` line.
- Step 3: no output, exit 0.

**Cleanup:** remove `<scratch>`. The headless sessions stay in this lane's transcript directory.

**Result (2026-10-01, PR #866 round 1 @ 9e649ac, Kit) ✅ PASS**
Claude Code 2.1.287, `kit` worktree. Step 1: Stop `hook_response` exit 0, empty `stderr`, `output` `{"systemMessage": "Lane context is ~41k tokens (warning threshold 1k). ... start fresh: /clear, then /team-member Kit."}`; the `assistant` line's three usage fields sum to 41019; `informational` line `Stop says: Lane context is ~41k tokens ...`. State file under `<scratch>/mcp-gee-sweet-lane-context/` held `0`. Step 2 (`--resume`): Stop `output` empty, no `Stop says:` line (`SessionStart:resume` also empty, since no `LANE_RESUME_WARN_TOKENS` override). Step 3 (`cwd` = `.../worktrees/bob`): no output, exit 0.

**Result (2026-10-01, PR #866 round 2 @ 3cf654a, Kit) ✅ PASS**
Re-ran step 1 against the guarded settings.json command: Stop `hook_response` exit 0 with `Lane context is ~39k tokens (warning threshold 1k). ... /clear, then /team-member Kit.` and one `Stop says:` line. Round 1 finding (missing script): a scratch project whose Stop hook uses the same guarded command with no `scripts/lane_context_hook.py` now gives exit 0, `outcome: "success"`, empty output and stderr (round 1's unguarded command: exit 2, `outcome: "error"`, `can't open file`).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Claude Code hook tests need headless claude -p from a lane worktree.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs headless `claude -p` sessions run from a lane worktree (ash/jay/sky/kit), which this shard doesn't own. Unit-level evidence: `tests/test_lane_context_hook.py` 47 passed at f98c67b7. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard M** — Needs headless `claude -p` sessions run from a lane worktree (ash/jay/sky/kit), which this shard doesn't own, and starting Claude sessions is outside this shard's rules (no agents of its own). Deferred to Aziz.

---

### TC-I42: resuming a large lane session whose prompt cache has expired warns before the first request (issue #847) ⚠️ local-filesystem

**Background:** on `SessionStart` with source `resume` or `fork`, Claude Code (2.1.251+) passes `context_tokens`, `prompt_cache_likely_expired` and `estimated_cache_write_usd`. The hook warns when the cache has likely expired and `context_tokens` is at least `LANE_RESUME_WARN_TOKENS` (default `DEFAULT_RESUME_WARN_TOKENS` in the script). A warm-cache resume stays silent. `--fork-session` leaves the original transcript untouched; the hook sees it as `SessionStart:fork`.

**Setup:** pick a session in this lane's transcript directory last modified more than 2 hours ago (cache expired), with a small context so the test is cheap. `<scratch>` as in TC-I41.

**Action** (from the lane worktree root)
1. `LANE_RESUME_WARN_TOKENS=1000 TMPDIR=<scratch> claude -p "Reply with just: ok" --resume <old session_id> --fork-session --model haiku --output-format stream-json --verbose --include-hook-events > <scratch>/r1.jsonl`
2. Immediately repeat step 1 against the session step 1 forked (its `session_id` from `r1.jsonl`'s `init` line), so the cache is warm.

**Checks**
- Step 1: a `hook_response` line with `"hook_name":"SessionStart:fork"`, exit 0, whose `output` is a `systemMessage` starting `Resuming a ~<N>k-token lane session with an expired prompt cache` and containing a `(~$<cost>)` clause and `/clear, then /team-member <Lane>`.
- Step 2: the SessionStart `hook_response` has an empty `output` (cache not expired).

**Cleanup:** remove `<scratch>`.

**Result (2026-10-01, PR #866 round 1 @ 9e649ac, Kit) ✅ PASS**
Claude Code 2.1.287, `kit` worktree. Old session: a ~43k-token `kit` transcript last modified 2026-09-29. Step 1: `hook_name` `SessionStart:fork`, exit 0, `output` `{"systemMessage": "Resuming a ~43k-token lane session with an expired prompt cache: the first request re-writes all of it (~$0.34). If this session's ticket is done or between rounds, /clear, then /team-member Kit is cheaper."}`. Step 2 (fork of step 1's fork, seconds later): `SessionStart:fork` `output` empty.

**Result (2026-10-01, PR #866 round 2 @ 3cf654a, Kit) ✅ PASS**
Re-ran step 1 (same 2026-09-29 session) after the `type(cost) in (int, float)` change: `SessionStart:fork` exit 0, `output` `Resuming a ~43k-token lane session with an expired prompt cache: the first request re-writes all of it (~$0.34). ... /clear, then /team-member Kit is cheaper.` The cost clause, which round 1's `int | float` check dropped under Python 3.9, is present. `tests/test_lane_context_hook.py::TestRunsUnderPython39` ran (not skipped) against `/usr/bin/python3` 3.9.6. All 46 tests in the file pass. Step 2 not re-run: the warm-cache path is unchanged by the fix.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Claude Code hook tests need headless claude -p from a lane worktree.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Same as TC-I41 (headless `claude -p --resume --fork-session` of an old lane session). Unit-level evidence: `tests/test_lane_context_hook.py` 47 passed. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard M** — Same as TC-I41 (`claude -p --resume --fork-session` of an old lane session). Deferred to Aziz.

---

### TC-I43: SSE consent wait doesn't stall other connections, and SIGTERM stops the server (issue #833) ⚠️ local-filesystem

**Background:** the consent wait used to run on the event loop. Until consent or `OAUTH_CONSENT_TIMEOUT_SECONDS` (default 300), every other request stalled, and SIGTERM didn't stop the server (uvicorn waits for open connections, and this one couldn't finish), so QA had to SIGKILL it. The wait now runs on a daemon thread that the lifespan awaits. Connections that arrive during the wait share it (one prompt, one callback port). On SIGTERM, a waiting lifespan starts the connection degraded with a "server shut down" message, and the callback server closes.

**Setup:** same as TC-I35. A small script using the `mcp` SDK's `sse_client` + `ClientSession`.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<nonexistent>`, `CREDENTIALS_PATH=<client json>`, `BROWSER=/usr/bin/true`, `PORT=<free port>`, `OAUTH_CONSENT_TIMEOUT_SECONDS=120`, `DEBUG_LEVEL=INFO`, `PYTHONUNBUFFERED=1`, stderr to a file, in its own process group.
1. Open connection A (`sse_client`); its connect blocks on the consent. Leave it waiting
2. While A waits, time `POST http://127.0.0.1:<port>/messages/?session_id=00000000000000000000000000000000` with body `{}`
3. While A waits, open connection B the same way and leave it waiting too
4. Read the callback port from `redirect_uri=http%3A%2F%2Flocalhost%3A<cb>` in the stderr file
5. Send the server process `SIGTERM` (not SIGKILL, and not the process group) and time how long it takes to exit

**Checks**
- 2: the POST answers `404` (no such session) in well under a second (before #833: no answer until the consent ended)
- 3: the stderr file has exactly one `Please visit` prompt (B shares A's consent instead of starting a second one)
- 5: the server exits within a few seconds (before #833: it kept running until the 120s timeout)
- 5: the stderr file has `Starting without Google access: ... the server shut down before the browser consent completed`
- 5: `lsof -i :<port>` and `lsof -i :<cb>` are both empty afterward

An `Exception in ASGI application ... Expected ASGI message 'http.response.body', but got 'http.response.start'` traceback during shutdown isn't a failure of this case. Any SSE stream open at SIGTERM used to produce it, with or without a consent wait (pre-existing, seen on `develop` before #833). Fixed in #868, which TC-I47 covers.

**Cleanup:** if the server is still running, SIGKILL its process group and record the case as failed.

**Result (2026-10-01, PR #867 round 1 @ 9f34468, Sky) ✅ PASS**
`mcp` SDK `sse_client`, `OAUTH_CONSENT_TIMEOUT_SECONDS=120`. Step 2: POST answered `404` in 0.016s. The case said `400`, but an unknown all-zero session id is 404; corrected above. Step 3: exactly 1 `Please visit`. Step 5: SIGTERM to the server pid exited in 4.6s; stderr has `...the server shut down before the browser consent completed`; `lsof` empty for both `<port>` and `<cb>`. A and B both ended with `Connection closed` (expected: the server exited). Probe outside the case (PR comment, finding 1): with `OAUTH_CONSENT_TIMEOUT_SECONDS=4` and a silent TCP connection held open on `<cb>`, A was still waiting after 20s and resolved only once the silent connection closed. SIGTERM still exits (0.56s) because the consent thread is a daemon.

**Result (2026-10-01, PR #867 round 2 @ a4c18c9, Sky) ✅ PASS**
Step 2: POST `404` in 0.017s. Step 3: 1 `Please visit`. Step 5: SIGTERM exit in 0.61s, the shut-down message was logged, and `lsof` was empty for `<port>` and `<cb>`. Re-checked the round-1 findings outside the case. (1) Silent TCP connection on `<cb>` with `OAUTH_CONSENT_TIMEOUT_SECONDS=4`: degraded at 5.2s (`within 4s`) and the stderr had 0 tracebacks. (2) Waterfall (`AUTH_METHOD` unset, `SERVICE_ACCOUNT_PATH` set, timeout 4s), two sequential connections: 1 `Please visit` in total, and both connections ran on the service account. (3) Token refresh hanging (expired token, `HTTPS_PROXY` pointed at a blackhole): a POST during it answered in 0.017s, and SIGTERM exited in 0.6s with `the server shut down while loading the token`. Separately, with `AUTH_METHOD=oauth` and a token missing required scopes (`MissingOAuthScopesError`), SIGTERM intermittently hung at `Waiting for background tasks to complete` past 30s: 3 of 39 runs on the PR code, 0 of 14 on `develop`. Reported on the PR.

**Result (2026-10-01, PR #867 round 3 @ de28f97, Sky) ✅ PASS**
Step 2: POST `404` in 0.015s. Step 3: 1 `Please visit`. Step 5: SIGTERM exit 0.60s, the shut-down message was logged, and `lsof` was empty for both ports. The round-1/2 probes still hold: a silent connection on `<cb>` degrades at 5.2s; the waterfall shows 1 prompt across two connections; with the refresh hanging, a POST answers in 0.018s and SIGTERM exits in 0.56s with `shut down while loading the token`.

**Result (2026-10-01, PR #867 round 5 @ b306ce0, Sky) ✅ PASS**
Step 2: `404` in 0.013s. Step 3: 1 `Please visit`. Step 5: SIGTERM exit 0.65s, the shut-down message was logged, and `lsof` was empty for both ports. The earlier probes still pass: a silent `<cb>` connection degrades at 5.2s; the waterfall shows 1 prompt across two connections; with the refresh hanging, a POST answers in 0.017s and SIGTERM exits in 0.44s. All four states of the shared consent attempt were checked with standalone scripts against the real `_oauth_creds_async`. **Running:** joins it (`test_concurrent_connections_share_one_consent`). **Failed:** consent-off error, no new attempt. **Succeeded, with a token load in flight across the success:** that load re-reads the token, 1 consent in total; `18c839e` ran 2. **Succeeded, then the token deleted:** a new consent runs, as intended. **Stopped (the last waiter cancelled):** the next connection starts a new attempt and gets creds.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, dummy client, timeout 120s** — With A's connect waiting on the consent: `POST /messages/?session_id=000…` → `404` in 0.004s; B opened too; stderr had exactly 1 `Please visit`. SIGTERM to the server pid: exit 0.48s; stderr has `the server shut down before the browser consent completed` (×2, A and B); `lsof` empty for the port and the callback port.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, dummy client, `OAUTH_CONSENT_TIMEOUT_SECONDS=120`** — With A's raw `GET /sse` open and the consent waiting: `POST /messages/?session_id=000…` → `404` in 0.004 s; B opened too; stderr had exactly 1 `Please visit` (callback port 54702). SIGTERM to the server pid: exit in 0.58 s (not 120 s); stderr has `Starting without Google access: ... the server shut down before the browser consent completed. To authorize, run `mcp-gee-sweet auth` ...` (for both waiting connections); `lsof` empty on the server port and the callback port.

---

### TC-I44: over SSE, an auth failure starts the connection without Google access, and SIGTERM still exits (PR #867) ⚠️ local-filesystem

**Background:** once the token load moved off the event loop (#833), a lifespan that raised (e.g. `MissingOAuthScopesError`) did so after the SSE `endpoint` event had gone out. A client that POSTs `initialize` the instant it sees the endpoint got `202`, and that POST then waited forever in mcp's transport, because the session's stream is never closed when the lifespan fails (python-sdk#3616). SIGTERM then hung at `Waiting for background tasks to complete`. Over SSE, an auth failure now starts the connection without Google access, and every tool returns the failure as its error. Stdio still exits on it (#790).

**Setup:** an OAuth client JSON, and a token file `<scratch>/token.json` whose `scopes` is only `["https://www.googleapis.com/auth/drive"]` (any `token`/`refresh_token`/`client_id`/`client_secret`, with an `expiry` in the future so no refresh is attempted).

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<scratch>/token.json`, `CREDENTIALS_PATH=<client json>`, `PORT=<free port>`, `DEBUG_LEVEL=INFO`, `PYTHONUNBUFFERED=1`, stderr to a file, in its own process group.
1. With the `mcp` SDK's `sse_client` + `ClientSession`: `initialize`, then call `search_files` with `max_results: 1`
2. The race, 10 times against a fresh server each time: open `GET /sse` on a raw socket, and the moment the `endpoint` event's `session_id` arrives, `POST /messages/?session_id=<id>` with an `initialize` request. Wait 0.5s, then send the server `SIGTERM` and time its exit
3. Restart the same way with `AUTH_METHOD` unset and no service account or ADC configured; repeat step 1

**Checks**
- 1: `initialize` succeeds. The tool result is an error that names the missing scopes (`wasn't authorized for scope(s) the enabled tools require: ...`) and gives the `mcp-gee-sweet auth` instructions
- 1: the stderr file has `ERROR mcp_gee_sweet.auth Starting without Google access: The OAuth token at ...`
- 2: every POST answers `202`, and every server exits within a few seconds of SIGTERM (before this fix: hung every time)
- 3: the tool error is the missing-scopes message again (a token on disk means OAuth was intended, so #790 still doesn't fall through to another method)

**Cleanup:** SIGKILL any server process group still running (and record the case as failed); delete `<scratch>`.

**Result (2026-10-01, PR #867 round 3 @ de28f97, Sky) ✅ PASS**
Step 1: `initialize` OK; the tool error is `The OAuth token at ... wasn't authorized for scope(s) the enabled tools require: ...`, and the stderr has the `ERROR mcp_gee_sweet.auth Starting without Google access: The OAuth token at` line. SIGTERM exit 0.23s. Step 2: 10 of 10 POSTs answered `202`, and SIGTERM exited in 0.49–0.56s every time. Control: the same raw-socket race against round 2's `a4c18c9` hung 3 of 3, so the case does exercise the bug. Step 3 (`AUTH_METHOD` unset): same missing-scopes error, SIGTERM exit 0.12s. Also checked: stdio with the same token still exits (code 1, missing-scopes error on stderr, empty stdout), per #790.

**Result (2026-10-01, PR #867 round 5 @ b306ce0, Sky) ✅ PASS**
Step 1: missing-scopes tool error plus the `ERROR ... Starting without Google access` line; SIGTERM 0.23s. Step 2: 10 of 10 POSTs `202`, SIGTERM 0.50–0.60s. Step 3: same error, SIGTERM 0.18s. Stdio with the same token still exits with code 1.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, fabricated drive-only token + dummy client** — 1: `initialize` OK; `list_spreadsheets` error `The OAuth token at '<tok>' wasn't authorized for scope(s) the enabled tools require: ...spreadsheets, ...calendar, ...drive.activity.readonly, ...gmail.modify. To authorize, run \`mcp-gee-sweet auth\` ...`; stderr `ERROR mcp_gee_sweet.auth Starting without Google access: The OAuth token at ...`; SIGTERM 0.18s. 2: raw-socket race (POST `initialize` the moment the `endpoint` session_id arrived), 10 fresh servers: 10/10 POSTs `202`, SIGTERM exits 0.14–0.64s every time. 3: `AUTH_METHOD` unset, no SA/ADC: same missing-scopes error; SIGTERM 0.23s. Extra: stdio with the same token still exits (rc 1, `MissingOAuthScopesError` on stderr, empty stdout).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, fabricated drive-only token + dummy client, ENABLED_TOOLS=all** — 1: `initialize` OK; `list_spreadsheets` error `The OAuth token at '<tok>' wasn't authorized for scope(s) the enabled tools require: ...spreadsheets, ...calendar, ...drive.activity.readonly, ...gmail.modify. To authorize, run `mcp-gee-sweet auth` ...`; stderr `ERROR mcp_gee_sweet.auth Starting without Google access: The OAuth token at ...`. 2: raw-socket race (POST `initialize` the moment the endpoint's session_id arrived, 0.5 s, SIGTERM), 10 fresh servers: 10/10 POSTs `202`, 10/10 exits in 0.52–0.62 s. 3: `AUTH_METHOD` unset, no SA/ADC: the same missing-scopes error (no fall-through), exit 0.2 s.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Fabricated drive-only token (fake values, expiry 2099) and the worktree client JSON, `DEBUG_LEVEL=INFO`. 1: `initialize` OK; `search_files(max_results=1)` `is_error` with `The OAuth token at "<tok>" wasn't authorized for scope(s) the enabled tools require: ...spreadsheets, ...calendar, ...drive.activity.readonly, ...gmail.modify. To authorize, run `mcp-gee-sweet auth` ...`; stderr `ERROR mcp_gee_sweet.auth Starting without Google access: The OAuth token at ...`; SIGTERM 0.23 s. 2: raw-socket race (POST `initialize` the moment the endpoint's `session_id` arrived, wait 0.5 s, SIGTERM), 10 fresh servers: 10/10 `HTTP/1.1 202 Accepted`, 10/10 exits in 0.55–0.65 s. 3: `AUTH_METHOD` unset, SA and ADC paths nonexistent, `CREDENTIALS_CONFIG` empty: the same missing-scopes error; SIGTERM 0.17 s.

---

### TC-I45: on mcp 2.3+, a degraded start's `mcp-gee-sweet auth` instructions reach the client (issue #872) ⚠️ local-filesystem

**Background:** from mcp 2.3, `Tool.run` withholds the text of any exception that isn't a `ToolError`/`ResourceError`/`MCPError`. The client sees only `Error executing tool <name>`. The degraded-start `OAuthConsentRequiredError` (#811) is a `RuntimeError`, so a PyPI/`uvx` install (which resolved mcp 2.3.0 while `uv.lock` still pinned 2.0.0) hid the authorize instructions entirely. `_timed` now re-raises it as a `ToolError`. This is TC-I35's scenario with an expired token whose refresh fails, the way it was observed live.

**Setup**
- Confirm the server's environment has mcp 2.3 or later: `uv run python -c "import importlib.metadata as m; print(m.version('mcp'))"`.
- A scratch OAuth client JSON (any `installed` client; bogus `client_id`/`client_secret` are fine).
- A scratch token file whose `scopes` lists every scope in `auth.SCOPES` plus `GMAIL_SCOPES`, with a bogus `refresh_token` and an `expiry` in the past, so the startup refresh fails.

**Action**
Run the server under a real MCP stdio client (the `mcp` SDK's `stdio_client` + `ClientSession`) with:

```
AUTH_METHOD=oauth
TOKEN_PATH=<scratch token>
CREDENTIALS_PATH=<scratch client json>
ENABLED_TOOLS=get_storage_quota
```

Call `get_storage_quota` with no arguments.

**Checks**
- The result has `is_error: true`, and its text is `Error executing tool get_storage_quota: No usable OAuth token at '<scratch token>' ...`, followed by the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` instructions naming the same `TOKEN_PATH` and `CREDENTIALS_PATH`. Since #873 a consent link comes before those instructions (see TC-I48–TC-I52); this case only checks that the text reaches the client.
- The text is not only `Error executing tool get_storage_quota`

**Cleanup:** delete the scratch files.

**Result (2026-10-04, PR #905 round 1 @ da73f20, Sky) ✅ PASS**
mcp 2.3.0. Startup refresh failed (`invalid_client`) and the server started degraded. `get_storage_quota` returned `is_error: True` with `Error executing tool get_storage_quota: No usable OAuth token at '<scratch token>' ...`, followed by the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` instructions naming the scratch `TOKEN_PATH` and `CREDENTIALS_PATH`. Access line: `"TOOL get_storage_quota" 401`. Scratch files deleted.

**Result (2026-10-04, PR #905 round 2 @ 42ab5e6, Sky) ✅ PASS**
Same as round 1 after the degraded start began raising `ToolError` directly: `is_error: True`, identical `mcp-gee-sweet auth` text, access line `401`.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
mcp 2.3.0, bogus scratch client JSON, expired token with a bogus refresh token. `get_storage_quota`: `is_error: True`, text starts `Error executing tool get_storage_quota: No usable OAuth token at '<scratch token>'.`, then the consent link (built from the bogus client ID), then the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` alternative naming the scratch `TOKEN_PATH` and `CREDENTIALS_PATH`. Not the bare `Error executing tool get_storage_quota`.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
mcp 2.3.0. Same as round 1: `is_error: True`, starts `Error executing tool get_storage_quota: No usable OAuth token at '<scratch token>'.`, with the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` alternative naming the scratch paths. Not the bare text.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6, mcp 2.3.0** — Fabricated token (all scopes, bogus refresh, expiry 2000), dummy client, `ENABLED_TOOLS=get_storage_quota`. `get_storage_quota` → `is_error=True`, `Error executing tool get_storage_quota: No usable OAuth token at '<tok>'. To re-authorize, open this link ...`, then the `mcp-gee-sweet auth` / `uvx mcp-gee-sweet auth` text naming the scratch TOKEN_PATH and CREDENTIALS_PATH. Not the bare text. Access line `"TOOL get_storage_quota" 401`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M, mcp 2.3.0** — Fabricated token (all scopes incl. gmail.modify, bogus refresh_token, expiry 2000) + dummy client, `AUTH_METHOD=oauth`, `ENABLED_TOOLS=get_storage_quota`, SDK stdio. `get_storage_quota` → `is_error=True`, `Error executing tool get_storage_quota: No usable OAuth token at '<tok>'. To re-authorize, open this link in a browser and approve access within 299s, then retry the call: https://accounts.google.com/... Or run `mcp-gee-sweet auth` in a terminal (`uvx mcp-gee-sweet auth` for a PyPI install) with the same TOKEN_PATH ('<tok>'), CREDENTIALS_PATH ('<client>') and ENABLED_TOOLS as this server, then retry the call ...` — not the bare `Error executing tool get_storage_quota`. Token file unchanged (mtime 15:47:27, before the run).

---

### TC-I46: on mcp 2.3+, a Google API error a tool raises keeps its text, for a tool and for `spreadsheet://{id}/info` (issue #872)

**Background:** most tools catch `HttpError` and return `{"error": ...}`, but some let it propagate (e.g. `list_sheets`, whose return type is a list). From mcp 2.3 that text was withheld, so a bad ID or a permission problem reached the client as a bare `Error executing tool list_sheets`. `_timed` now re-raises Google API, auth, network, `ValueError` and `OSError` failures as `ToolError` with their own text. `get_spreadsheet_info` does the same with `ResourceError`. Any other exception is still a crash: mcp withholds its text and logs the traceback.

**Setup:** a server running this branch's code on mcp 2.3 or later, with working credentials (any auth method).

**Action**
1. Call `list_sheets` with `spreadsheet_id: "bogus-spreadsheet-id-872"`
2. Read the resource `spreadsheet://bogus-spreadsheet-id-872/info`

**Checks**
- 1: an error result whose text starts `Error executing tool list_sheets: <HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872` and contains `Requested entity was not found.`
- 2: the read fails with a protocol error whose message contains `Requested entity was not found.`, not only `Error creating resource from template spreadsheet://bogus-spreadsheet-id-872/info`

**Cleanup:** none.

**Result (2026-10-04, PR #905 round 1 @ da73f20, Sky) ✅ PASS**
Live `mcp-gee-sweet-sky` server, OAuth, mcp 2.3.0. 1: `Error executing tool list_sheets: <HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872?fields=... returned "Requested entity was not found.". ...>`. 2: the resource read failed with `<HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872?alt=json returned "Requested entity was not found.". ...>`, not the bare template error.

**Result (2026-10-04, PR #905 round 2 @ 42ab5e6, Sky) ✅ PASS**
Live `mcp-gee-sweet-sky` server, mcp 2.3.0: steps 1 and 2 return the same `HttpError 404 ... Requested entity was not found.` text as round 1. Extra check over a stdio subprocess with the same credentials (`DEBUG_LEVEL=INFO`): the server logs `WARNING mcp_gee_sweet.server Reporting HttpError to the client: ...` with the full traceback through `execute_in_thread`, and the access line is `"TOOL list_sheets" 500`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa); resource reads via an mcp SDK stdio client with the slot's config.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA server (mcp 2.3.0)** — 1: `is_error=True`, `Error executing tool list_sheets: <HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872?fields=... returned "Requested entity was not found.". ...>`. 2: resource read raised `MCPError` with `<HttpError 404 ... spreadsheets/bogus-spreadsheet-id-872?alt=json returned "Requested entity was not found." ...>`, not the bare template error. Log has `Reporting HttpError to the client` and access line `"TOOL list_sheets" 500`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway stdio SA server (mcp 2.3.0)** — 1: `is_error=True`, `Error executing tool list_sheets: <HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872?fields=... returned "Requested entity was not found.". ...>`. 2: `read_resource("spreadsheet://bogus-spreadsheet-id-872/info")` raised `MCPError: <HttpError 404 when requesting https://sheets.googleapis.com/v4/spreadsheets/bogus-spreadsheet-id-872?alt=json returned "Requested entity was not found." ...>` — not only "Error creating resource from template".

---

### TC-I47: SIGTERM with an SSE stream open shuts down without an ASGI traceback (issue #868) ⚠️ local-filesystem

**Background:** on SIGTERM, sse_starlette's shutdown path cancels an open SSE stream. Since sse-starlette 3.7.1 it sends the stream's closing chunk itself, so the client sees a terminated stream; before 3.7.1 the stream was cut off without it. mcp's `/sse` endpoint then still returns an empty `Response()` on the same connection, and uvicorn rejects that second response — before 3.7.1 with `Exception in ASGI application ... RuntimeError: Expected ASGI message 'http.response.body', but got 'http.response.start'`, since 3.7.1 (the first response already complete) with `Unexpected ASGI message 'http.response.start' sent, after response already completed.` `SingleResponseGuard` (`sse_shutdown.py`) drops the late second response, but only once `AppStatus.should_exit` is set. Before shutdown it passes everything through, so uvicorn still reports a genuine double response, and after an ordinary client disconnect uvicorn no-ops mcp's late `Response()` itself. `main()` serves the guarded app for plain `--transport sse` as well as `--reload`, since `mcp.run(transport="sse")` builds its own unguarded app. It launches it the way mcp's `run_sse_async()` does (`anyio.run(uvicorn.Server(config).serve)`), not with `uvicorn.run()`, which would pick uvloop when installed.

**Setup:** none beyond a checkout of this branch. No Google credentials are needed: the case only needs an idle, fully started SSE connection.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `HOST=127.0.0.1`, `PORT=<free port>`, `AUTH_METHOD=oauth`, `CREDENTIALS_PATH=<nonexistent>`, `TOKEN_PATH=<nonexistent>`, `DEBUG_LEVEL=DEBUG`, `PYTHONUNBUFFERED=1`, stdout and stderr to one file.
1. Open `GET http://127.0.0.1:<port>/sse` (e.g. Python `urllib.request.urlopen`) and read the first line (`event: endpoint`). Wait 3 seconds
2. Send the server process `SIGTERM` (not SIGKILL) and time its exit. Then read the rest of the SSE response to EOF
3. Repeat steps 1–2 two more times against a fresh server, then once more with `--reload` added to the command line
4. Start a fresh server the same way; with the `mcp` SDK's `sse_client` + `ClientSession`, `initialize` and `list_tools`, close the session, then SIGTERM the server

**Checks**
- 2, 3: the log has no `Exception in ASGI application`, no `RuntimeError: Expected ASGI message`, and no `ASGI callable returned without completing response`. (The setup's nonexistent `CREDENTIALS_PATH` logs a `DEBUG ... Auth failure detail` traceback ending in `RuntimeError: '<path>' not found` at connection time; that's the expected degraded start, not a failure.) With `DEBUG_LEVEL=DEBUG` it has `DEBUG mcp_gee_sweet.sse_shutdown Dropping a second response on /sse during shutdown (#868)`
- 2, 3: the server exits within a few seconds of SIGTERM, and `lsof -i :<port>` is empty afterwards
- 2, 3: reading the SSE response to the end ends with a clean EOF, not an `IncompleteRead` (before this fix the chunked stream was never terminated)
- 4: `initialize` and `list_tools` succeed (the guard doesn't touch a normal session), and the log has no traceback other than the expected `Auth failure detail` one
- 4: the log has no `Dropping a second response` line at all. The session's stream closed before SIGTERM, so the guard has nothing to drop, and it acts only during shutdown (round 1 found it acting on an ordinary client disconnect). Don't check the line's order against uvicorn's `Shutting down` instead: in steps 2–3 the two are logged in either order during a real shutdown.

**Cleanup:** SIGKILL any server still running (and record the case as failed).

**Result (2026-10-05, PR #911 round 1 @ d6ba1ec, Sky) ✅ PASS**
uvicorn 0.47.0, run through `uv run` (so the parent's exit code is uv's 143 after forwarding SIGTERM; `--reload` exits 0). Steps 2–3 (three plain runs plus one `--reload`): every log has the `Dropping a second response on /sse (#868)` line and none of the three error strings. The server exits 0.2–0.8s after SIGTERM, the SSE response reads to a clean EOF, and the port is free afterwards. Baseline: the same driver against an `origin/develop` export logs `Exception in ASGI application ... RuntimeError: Expected ASGI message 'http.response.body', but got 'http.response.start'`, and the client gets `IncompleteRead(64 bytes read)`. Step 4: `initialize` and `list_tools` (139 tools) succeed, with no ASGI error. But the log shows `Dropping a second response on /sse (#868)` right after the client closed its session, about 1s *before* SIGTERM. So the guard also handles mcp's late `Response()` after an ordinary client disconnect, not only at shutdown (see the round-1 PR comment). Side check: `--transport streamable-http` with an open `GET /mcp` stream still logs `ASGI callable returned without completing response.` on SIGTERM, and the client gets `IncompleteRead(0 bytes read)`. That transport isn't in this PR's scope; filed as #917.

**Result (2026-10-05, PR #911 round 2 @ 1f138a5, Sky) ✅ PASS**
Same drivers as round 1. Steps 2–3 (three plain runs plus one `--reload`): each log has `Dropping a second response on /sse during shutdown (#868)` and none of the three error strings. The server exits 0.2–0.6s after SIGTERM, every SSE response reads to a clean EOF, and the ports are free. The drop line and uvicorn's `Shutting down` were logged in either order across these runs, so I changed step 4's check from an ordering check to an absence check. Step 4: `initialize` and `list_tools` (139 tools) succeed, and the log has no `Dropping` line and no ASGI error. So after an ordinary client disconnect, the late `Response()` now reaches uvicorn, which ignores it without error. Plain `--transport sse` now launches via `anyio.run(uvicorn.Server(config).serve)` and behaves the same as `--reload`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 (uvicorn 0.47.0, mcp 2.3.0, via `uv run`)** — Steps 1–3: three plain runs + one `--reload` run, each `GET /sse` → `event: endpoint`, wait 3s, SIGTERM: exits 0.60/0.60/0.22s (rc 143 = uv forwarding) and 0.75s (`--reload`, rc 0, `Started reloader process` logged); the rest of the response read to a clean EOF (64 bytes, no IncompleteRead); every log has 1 `Dropping a second response on /sse during shutdown (#868)`, 0 of the three ASGI error strings, and only the expected `Auth failure detail`. Ports free. Step 4: SDK session `initialize` + `list_tools` (134), closed, SIGTERM 0.23s: 0 `Dropping` lines, 0 ASGI errors, the one traceback is the expected `Auth failure detail`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (mcp 2.3.0, via `uv run`)** — Steps 1–3: three plain runs + one `--reload` run, each `GET /sse` (http.client) → first line `event: endpoint`, wait 3 s, SIGTERM: exits 0.60/0.54/0.53 s (rc 143 = uv forwarding) and 0.83 s (`--reload`, rc 0, `Started reloader process` logged); the rest of the response read to a clean EOF (64 bytes); every log has exactly 1 `Dropping a second response on /sse during shutdown (#868)` and 0 `Exception in ASGI application` / `Expected ASGI message` / `ASGI callable returned without completing`. Ports free. Step 4: SDK session initialize + list_tools (40, the default view) OK, closed, SIGTERM 0.13 s; 0 `Dropping` lines, 0 ASGI errors, the only traceback is the expected `Auth failure detail`. (A first attempt read the chunk-size line off the raw socket and so reported a spurious IncompleteRead; harness error, rerun with `resp.readline()`.)

---

### TC-I48: a token revoked mid-session offers the consent link from tools that catch the error and from tools that raise it (issue #873/#906) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** most tools catch a `RefreshError` in their own `except Exception` and return `{"error": ...}`, so #905's re-authorize hint in `_timed` never reached them (#906). `thread_http`'s transport now records a rejected refresh on the call, and `_timed` replaces the tool's result with the re-authorization offer. A client with no URL-elicitation support gets the link in the `ToolError` text. The text uses the error's `args[0]`, not the `RefreshError` tuple's repr.

**Setup**
- A real OAuth client JSON (`CREDENTIALS_PATH`) and a working `token.json` for it.
- A scratch copy of that token (mode `0600`) with `token` set to `ya29.invalid`, `refresh_token` set to `1//invalid`, and `expiry` one hour in the future. Startup then accepts the token without refreshing, and the first API call gets a 401, refreshes, and Google answers `invalid_grant`.
- Run `refresh_cache` first, or use IDs not in the shared `/tmp/mcp_gee_sweet.db` cache: a cache hit makes no API call, so no refresh happens.

**Action**
Run the server under the `mcp` SDK's `stdio_client` + `ClientSession`, with **no** `elicitation_callback`, and with `DEBUG_LEVEL=INFO`, `LOG_FILE=<tmp log>`:

```
AUTH_METHOD=oauth
TOKEN_PATH=<scratch token>
CREDENTIALS_PATH=<oauth client json>
OAUTH_CONSENT_TIMEOUT_SECONDS=120
BROWSER=/usr/bin/false
```

1. Call `list_files` with `folder_id: "root"`, `max_results: 1` (catches the error itself)
2. Call `list_sheets` with any real spreadsheet ID (lets the error propagate)

**Checks**
- 1 and 2: an error result whose text starts `Error executing tool <name>: Google rejected the OAuth token refresh: invalid_grant: ...`, then `To re-authorize, open this link in a browser and approve access within <N>s, then retry the call: https://accounts.google.com/o/oauth2/auth?...` (`<N>` at most 120: the time the link has left), then the `mcp-gee-sweet auth` alternative naming the scratch `TOKEN_PATH` and `CREDENTIALS_PATH`, ending `then retry the call: the server picks up the new token without a restart.`
- The part of either text before `The call may have partly completed` has no `{'error'` (the tuple repr)
- 1 only (round 2): the text ends `The call may have partly completed before the token was rejected; the tool reported: {"error": "List files failed: ..."}`, the tool's own result, which the offer replaced. 2 has no such sentence (the tool raised the refresh error itself)
- Run step 1 three more times: the log has only one more `Token refresh failed` warning in total (the unchanged `TOKEN_PATH` isn't reloaded again), and no `Gmail tools disabled` line from these calls
- Both calls give the *same* link. Its `redirect_uri` is `http://localhost:<port>/`, and a TCP connect to that port succeeds (one listener, still open)
- No browser opened, and no `Please visit this URL` line in stderr or the log
- `<tmp log>` has `"TOOL list_files" 401` and `"TOOL list_sheets" 401`

**Cleanup:** delete the scratch token and log.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
`stdio_client` + `ClientSession`, no elicitation callback, `CACHE_DB_PATH` pointed at a scratch file. Both `list_files` and `list_sheets`: `is_error: true`, text `Error executing tool <name>: Google rejected the OAuth token refresh: invalid_grant: Bad Request. To re-authorize, open this link in a browser and approve access within 120s, then retry the call: https://accounts.google.com/o/oauth2/auth?...`, then the `mcp-gee-sweet auth` alternative naming the scratch `TOKEN_PATH`/`CREDENTIALS_PATH`. No `{'error'` and no `List files failed`. Same link for both, `redirect_uri=http://localhost:60833/`, and a TCP connect to it succeeded. 0 `Please visit`. Log: `"TOOL list_files" 401 0.242s`, `"TOOL list_sheets" 401 7.408s`. Side observation: every token reload re-logs `WARNING ... Gmail tools disabled` (this token lacks `gmail.modify`), so each reload rewrites the process-wide Gmail gate (review finding 4).

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
Both texts as specified, with time left `119s` and `118s` (not the full 120). The CLI alternative ends `... without a restart.`. 1 (`list_files`) ends `The call may have partly completed before the token was rejected; the tool reported: [{"error": "List files failed: ('invalid_grant: Bad Request', {...})"}]`. The tuple repr appears only inside that reported result, never before it. 2 (`list_sheets`) has no such sentence. Same link for both, and its port is open. Step 1 three more times: each `401` in 0.09s, 0 `Token refresh failed` lines in total (this token isn't expired, so the reload never refreshes, and the unchanged file is skipped), and only the startup `Gmail tools disabled` line (1 in the log, against one per reload in round 1). 0 `Please visit`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs a scratch copy of the real OAuth token with `token`/`refresh_token` replaced, refreshed against the real OAuth client so Google answers `invalid_grant` (a fabricated client gives `invalid_client` instead); copying the real token/client secret is outside this pass's rules. Unit-level evidence: `tests/test_reauth.py` 44 passed. Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard P (SDK stdio, no elicitation callback, `CREDENTIALS_PATH` = worktree client JSON in place)** — Rule 5 forbids a scratch copy of the real token (its client secret), so the scratch token was **fabricated** (`ya29.invalid`, `1//invalid`, a fake client ID/secret, expiry +1 h, 0600). Google then rejects the refresh with `invalid_client: The OAuth client was not found.` instead of `invalid_grant` — the same non-retryable `RefreshError` path. 1 (`list_files` root) and 2 (`list_sheets` on the shard copy): `is_error`, text `Error executing tool <name>: Google rejected the OAuth token refresh: invalid_client: The OAuth client was not found. To re-authorize, open this link in a browser and approve access within 119s/118s, then retry the call: https://accounts.google.com/o/oauth2/auth?...` then the `mcp-gee-sweet auth` alternative naming the scratch TOKEN_PATH and CREDENTIALS_PATH, ending `... the server picks up the new token without a restart.` No `{'error'` before `The call may have partly completed`; 1 ends `... the tool reported: [{"error": "List files failed: ('invalid_client: ...', {...})"}]`, 2 has no such sentence. Step 1 three more times: 0 `Token refresh failed` lines in total, 0 `Gmail tools disabled`. Same link for all five calls, `redirect_uri=http://localhost:62450/`, TCP connect succeeded. 0 `Please visit`; log `"TOOL list_files" 401`, `"TOOL list_sheets" 401`. Not met as written: the `invalid_grant` reason text (the real-client `invalid_grant` variant needs a copy of the real token — deferred to Aziz).

---

### TC-I49: a client with URL elicitation gets a `-32042` error carrying the consent link (issue #873) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** a client that declares `elicitation.url` gets `UrlElicitationRequiredError`, a JSON-RPC protocol error, not a tool result. The client shows the link and asks the user before opening it. Claude Code declares this capability (2.1.291).

**Setup:** as TC-I48.

**Action:** as TC-I48, but pass an `elicitation_callback` to `ClientSession`, which makes the SDK declare `elicitation: {form, url}`. Catch the `MCPError` each call raises.

**Checks**
- 1 and 2: the error's code is `-32042`. `UrlElicitationRequiredError.from_error(e.error).elicitations` has one entry, whose `url` is a `https://accounts.google.com/o/oauth2/auth?...` link and whose `message` starts `Google rejected the OAuth token refresh: invalid_grant: ...` and says to open the page and retry
- Both calls carry the same `elicitation_id` and the same `url`
- `<tmp log>` has `"TOOL list_files" 401` and `"TOOL list_sheets" 401`

**Cleanup:** delete the scratch token and log.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
With an `elicitation_callback` (returns cancel; never invoked, since the server raises rather than sending an in-call request). Both calls raised `MCPError` code `-32042`. `from_error(...).elicitations` had one entry each, with `url` `https://accounts.google.com/o/oauth2/auth?...` and `message` `Google rejected the OAuth token refresh: invalid_grant: Bad Request. Open this Google sign-in page to re-authorize mcp-gee-sweet (the link works for 120s), then retry.` Same `elicitation_id` and same `url` for both, and the callback port was open. Log: `"TOOL list_files" 401`, `"TOOL list_sheets" 401`.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
Same as round 1: both calls `-32042`, the same `elicitation_id` and `url`, port open, `401` access lines, 0 `Please visit`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Same setup as TC-I48 (real-client scratch token). Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard P (as TC-I48, fabricated token, `elicitation_callback` set → SDK declares form+url)** — 1 and 2 (and three repeat `list_files`): each raised `MCPError` code `-32042`; `UrlElicitationRequiredError.from_error(...).elicitations` had one entry, `url` `https://accounts.google.com/o/oauth2/auth?...`, `message` `Google rejected the OAuth token refresh: invalid_client: The OAuth client was not found. Open this Google sign-in page to re-authorize mcp-gee-sweet (the link works for 119s), then retry.` Same `elicitationId` (`cd55749e…`) and same URL (port 62507, open) for every call. Log `"TOOL list_files" 401`, `"TOOL list_sheets" 401`. Not met as written: `message` starts `... invalid_client` rather than `invalid_grant` (fabricated-token substitution, as TC-I48); real-client variant deferred to Aziz.

---

### TC-I50: after `mcp-gee-sweet auth` (or any new token in `TOKEN_PATH`), the next call recovers without a restart (issue #873) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** before #873, the CLI needed a server restart or reconnect afterwards. A failing call now re-reads `TOKEN_PATH` first, and adopts a usable token whose refresh token differs from the failing one.

**Setup:** as TC-I48, plus a second scratch path that doesn't exist yet.

**Action**
1. Start the TC-I48 client with `TOKEN_PATH=<nonexistent second path>` (a degraded start). Call `list_files` (`folder_id: "root"`, `max_results: 1`): expect the consent-link error. Without stopping the server, copy the working `token.json` to `<second path>`. Call `list_files` and `list_sheets` again
2. Start a fresh client with `TOKEN_PATH=<scratch token>` (revoked, as in TC-I48). Call `list_sheets`: expect the consent-link error. Copy the working `token.json` over `<scratch token>`. Call `list_sheets` twice more

**Checks**
- 1: after the copy, both calls succeed. The log has `INFO mcp_gee_sweet.auth OAuth credentials reloaded; this connection is authorized again` once, and `200` access lines
- 2: the first call after the copy returns an error ending `The server has since loaded a newer OAuth token; retry the call.` (a mid-session failure doesn't re-run the tool), and the next call succeeds with `200`
- Neither server was restarted

**Cleanup:** delete the scratch tokens and logs.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
Step 1: the first `list_files` gave the consent-link error (`401`). After copying the working token in, `list_files` and `list_sheets` (`Sales Notes & Misc Empty`) both returned `200`, with one `INFO mcp_gee_sweet.auth OAuth credentials reloaded; this connection is authorized again`. Step 2: `list_sheets` gave the consent-link error. After the copy, the next call returned `... The server has since loaded a newer OAuth token; retry the call.` (`401`, one `reloaded` line), and the call after that returned `200`. Same server process throughout.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
Step 1: `401` with the link, then after the copy `OAuth credentials reloaded ...` once, `list_files` `200` and `list_sheets` `200`. Step 2: `401` with the link, then after the copy `... The server has since loaded a newer OAuth token; retry the call.` (`401`), then `200`. Side observation on step 2's first post-copy call: it now ends `The call may have partly completed ...; the tool reported: ["Sales", "Notes & Misc", "Empty"]`. `list_sheets` actually succeeded from the structure cache (the cache's `modifiedTime` check is where the revoked refresh failed and was recorded), and `_timed` replaced that success with the retry message. That's the design (a recorded failure replaces the result, now carried in the text), not a defect.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs copying the working `token.json` into a scratch TOKEN_PATH mid-session; credential copies are outside this pass's rules. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — needs a working token copied into a scratch TOKEN_PATH mid-session (both steps); copying the real token is outside rule 5. Deferred to Aziz.**

---

### TC-I51: completing the offered consent in a browser saves the token and the retried call succeeds (issue #873) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** the end-to-end path the issue asks for: the user opens the offered link, approves, and the callback saves the token. The token is written `0600`, and every connection adopts it on its next call. Needs a browser on the server's machine, signed in to the Google account (by hand, or Playwright under the `docs/qa/run.md` mutex).

**Setup:** as TC-I48, with `OAUTH_CONSENT_TIMEOUT_SECONDS=300`.

**Action**
1. As TC-I48 step 1: get the consent link from `list_files`
2. Open the link in the browser and approve every requested scope. The callback page's tab title is `mcp-gee-sweet: authorization received`, and it reads `Authorization received` — "mcp-gee-sweet received your authorization. You may close this window and go back to your MCP client."
3. Call `list_files` again, then `list_sheets`

**Checks**
- 3: both calls succeed
- `<scratch token>` now has a different `refresh_token` from the bogus one and is mode `0600` (`stat -f %Lp` prints `600`)
- The callback port from the link is closed after step 2
- The server opened no browser itself at any point

**Cleanup:** revoke the new grant at https://myaccount.google.com/permissions if it was made for a scratch account, and delete the scratch token and log.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ✅ PASS**
`OAUTH_CONSENT_TIMEOUT_SECONDS=300`, a stdio session held open, and a fresh `CACHE_DB_PATH` (a cache shared with an earlier run served `list_files` with no API call, so no refresh happened: use a fresh cache for this case). The first `list_files` gave the link (`401`). Playwright, under the mutex, after the fixture-doc sign-in check: the account chooser, the Workspace account, then **Allow** led to `http://localhost:<port>/?state=...&code=...`, which read `The authentication flow has completed. You may close this window.` The scratch token's `refresh_token` changed and its mode is `0o600`. A TCP connect to the callback port then failed (closed). Log: `OAuth credentials reloaded ...`, then `list_files` `200` and `list_sheets` `200`. 0 `Please visit`, and no browser opened by the server (`BROWSER=/usr/bin/false`). The grant was on the fixture-owning Workspace account for the team's existing OAuth client, so nothing to revoke.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
Same flow as round 1 (Playwright under the mutex, Workspace account, **Allow**): the callback page completed, the scratch token's `refresh_token` changed with mode `0o600`, the callback port then closed, and `OAuth credentials reloaded ...` was followed by `list_files` `200` and `list_sheets` `200`. 0 `Please visit`.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs the TC-I48 scratch token and a browser consent; no browser on this shard. Deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — step 2 is a person completing OAuth consent in a browser; deferred to Aziz.** (The link-offer half is covered by TC-I48 above.)

---

### TC-I52: in Claude Code, a revoked token shows the consent prompt instead of an error (issue #873) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** the client-side half of TC-I49, in the client the team uses. Needs an interactive Claude Code session (`claude -p` cancels URL elicitation on its own).

**Setup:** register a stdio server in a scratch MCP config, using the TC-I48 scratch token and env, and start an interactive `claude --mcp-config <scratch config> --strict-mcp-config`.

**Action:** ask Claude to call that server's `list_files` with `folder_id: "root"`, `max_results: 1`. When the URL prompt appears, accept it, approve the consent in the browser that opens, then ask Claude to retry the call.

**Checks**
- Claude Code shows a prompt with the `accounts.google.com` link and the elicitation message, before anything opens
- After the consent, the retried call returns the file listing
- Record whether Claude Code retried by itself after `notifications/elicitation/complete` or needed the explicit retry. Either is a pass; the behavior is the client's.

**Cleanup:** delete the scratch config, token, and log.

**Result (2026-10-06, PR #925 round 1 @ db4f13d, Sky) ⏭️ NOT RUN**
Needs a human driving an interactive Claude Code session; a lane QA session can't accept the client's URL prompt itself. TC-I49 covers the wire format (`-32042` with the elicitation). Pending a human-driven run.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ⏭️ NOT RUN**
Same reason as round 1: needs a human in an interactive Claude Code session.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs a human in an interactive Claude Code session. Deferred to Aziz/user.

**Result (2026-12-05) ⏭️ SKIP — needs a human in an interactive Claude Code session accepting the URL prompt and completing consent; deferred to Aziz.** (Wire format covered by TC-I49.)

---

### TC-I53: over SSE, a connection opening while a tool call's consent link is pending starts at once, offers the same link, and leaves server consent on (PR #925 QA round 1) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** in round 1, connection B's lifespan joined the consent a tool call on connection A had offered. B waited the whole `OAUTH_CONSENT_TIMEOUT_SECONDS` with no prompt shown anywhere. It then degraded through `_disable_consent_after_failure`, so connection C reported `an earlier browser consent in this server process didn't complete`. Now a lifespan that finds a tool call's consent pending starts without access straight away (`disables_consent=False`), and its first tool call offers the same link. Separately, a tool call that offers a *lifespan's* link marks it `offered`, so the last lifespan waiter leaving no longer closes its callback port.

**Setup**
- The TC-I48 scratch token (dead access token, bogus refresh token, expiry in the future), and a way to rewrite it with `expiry` one hour in the *past*.
- A free port.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<scratch token>`, `CREDENTIALS_PATH=<oauth client json>`, `OAUTH_CONSENT_TIMEOUT_SECONDS=25`, `HOST=127.0.0.1`, `PORT=<port>`, `BROWSER=/usr/bin/false`, `DEBUG_LEVEL=INFO`, stdout and stderr to one log. With the `mcp` SDK's `sse_client` + `ClientSession` (no elicitation callback):
1. Connection A: `initialize`, call `list_files` (`folder_id: "root"`, `max_results: 1`), read `server://auth-status`
2. Rewrite the scratch token with an expired `expiry` (still the bogus refresh token)
3. Connection B: as A. Then connection C: as A

**Checks**
- 1: the TC-I48 consent-link error
- 3: B and C each finish `initialize` within a couple of seconds (not the 25s timeout), and their `list_files` error starts `No usable OAuth token at '<scratch token>'. To re-authorize, open this link ...` with the *same* link A got and a time left of at most 25s
- No `auth-status` read's `oauth_not_authorized` limitation has `restart the server` in its text (a `gmail_not_authorized` one still says to restart, by design, if the token lacks `gmail.modify`)
- The log has 0 `Please visit` lines, 0 `earlier browser consent` lines, and two `Starting without Google access: ... a re-authorization link a tool call offered is still open` lines (B and C)

**Cleanup:** SIGTERM the server; delete the scratch token and log.

**Result (2026-10-06, PR #925 round 2 @ a3af056, Sky) ✅ PASS**
SSE on `127.0.0.1:8937`, `OAUTH_CONSENT_TIMEOUT_SECONDS=25`. A: `initialize` 0.2s, then the TC-I48 link with `within 24s`. After expiring the token: B and C each `initialize` in 0.1s (not 25s), and each `list_files` starts `No usable OAuth token at '<scratch token>'. To re-authorize, open this link ... within 24s` with the *same* link A got. The log has 0 `Please visit`, 0 `earlier browser consent`, and 2 `Starting without Google access: ... a re-authorization link a tool call offered is still open` lines. SIGTERM exited cleanly. B's and C's `auth-status` have no `restart the server`. A's does, from its `gmail_not_authorized` limitation: the team token lacks `gmail.modify`, and a missing scope still needs a restart by design. So I narrowed that check's wording to the `oauth_not_authorized` limitation.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs the TC-I48 real-client scratch token. Deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard P (SSE on 127.0.0.1:62648, `OAUTH_CONSENT_TIMEOUT_SECONDS=25`, fabricated token as TC-I48: refresh rejected `invalid_client` instead of `invalid_grant`, which these checks don't depend on)** — A: `initialize` 0.93 s, `list_files` → the TC-I48 consent-link error `within 24s` (redirect port 62734), auth-status `oauth`, no limitations. Token rewritten with expiry −1 h. B and C: `initialize` 0.16 s / 0.26 s, `list_files` → `No usable OAuth token at '<scratch token>'. To re-authorize, open this link ... within 24s` with the *same* link as A; auth-status `none`, one `oauth_not_authorized` limitation without `restart the server`. Log: 0 `Please visit`, 0 `earlier browser consent`, 2 `Starting without Google access: ... a re-authorization link a tool call offered is still open`. SIGTERM exit 0.29 s.

### TC-I54: replacing a nearly expired tool-call link leaves the old link working until its stated deadline (PR #925 QA round 2) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** a tool call's own consent attempt with less than `min(60, timeout/2)` seconds left isn't offered again; the next failing call gets a fresh link. In round 2 that replacement also stopped the old attempt, so link 1's callback port closed while its offer still promised it several more seconds, and a user on link 1's consent page landed on a dead localhost redirect. Now the old attempt keeps listening until its own deadline. The two attempts share a group: whichever completes publishes the token and sends `elicitation/complete` to both attempts' clients (unit-tested in `tests/test_reauth.py::TestUserConsent::test_either_link_completes_and_notifies_both_clients`).

**Setup**
- The TC-I48 scratch token (dead access token, bogus refresh token).

**Action**
Start a stdio session against `uv run mcp-gee-sweet` with `AUTH_METHOD=oauth`, `TOKEN_PATH=<scratch token>`, `CREDENTIALS_PATH=<oauth client json>`, `OAUTH_CONSENT_TIMEOUT_SECONDS=25` (replacement threshold 12s), `BROWSER=/usr/bin/false`, `DEBUG_LEVEL=INFO`, `LOG_FILE=<tmp log>`, using the `mcp` SDK's `stdio_client` + `ClientSession` (no elicitation callback):
1. Call `list_files` (`folder_id: "root"`, `max_results: 1`). Note the link (link 1), its `within <N>s`, and the time of the call; link 1's deadline is that time plus `<N>`
2. 16s after step 1, call `list_files` again. Note its link (link 2)
3. 2s after step 2, TCP-connect to link 1's and link 2's `redirect_uri` ports
4. 2s after link 1's deadline, TCP-connect to both ports again

**Checks**
- 1: the TC-I48 consent-link error, `within 24s` or `within 25s`
- 2: a *different* link, with a different `redirect_uri` port, and a time left of at least 23s
- 3: both connects succeed (link 1 still open, with time left on its stated deadline)
- 4: link 1's connect is refused (closed at its own deadline), and link 2's still succeeds
- The log has 0 `Please visit` lines

**Cleanup:** end the session; delete the scratch token and log.

**Result (2026-10-08, PR #925 round 3 @ e5f6fed, Sky) ✅ PASS**
mcp 2.3.0, stdio, fresh `CACHE_DB_PATH`. Step 1: `Google rejected the OAuth token refresh: invalid_grant ...`, link 1 `within 24s`, port 63319. Step 2 at +16.1s: a different link, port 63322, `within 24s`. Step 3 at +18.1s: both ports open (round 2 had link 1 closed by now). Step 4 at +26.0s (link 1's deadline +24s): link 1 refused, link 2 open. 0 `Please visit`.
Extra check (the fix's "either link completes" claim, TC-I51-style): `OAUTH_CONSENT_TIMEOUT_SECONDS=120` (threshold 60s). Link 1 `within 119s`. At +61.6s a second `list_files` gave link 2 (a different port), with both ports open. Playwright, under the mutex, after the fixture-doc sign-in check, then completed consent through **link 1** (the replaced one): account chooser, the Workspace account, **Allow**, and the callback page on link 1's port read `The authentication flow has completed. You may close this window.` The scratch token's `refresh_token` changed and its mode is `0o600`. Link 1's port then closed, and the retried `list_files` succeeded. Link 2's port stayed open after the consent completed, as designed: it listens until its own deadline. 0 `Please visit`. Scratch files deleted.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs OAuth token manipulation, a degraded start, SSE, or the auth consent flow.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — Needs the TC-I48 real-client scratch token. Deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard P (stdio, `OAUTH_CONSENT_TIMEOUT_SECONDS=25`, fabricated token as TC-I48)** — 1: consent-link error, link 1 `within 24s`, port 62564. 2 at +16.2 s: a different link, port 62589, `within 24s` (≥23). 3 at +18.3 s: both ports open. 4 at +26.0 s (link 1's deadline + 2 s): link 1 refused, link 2 open. 0 `Please visit` in log and stderr.

---

### TC-I55: SIGTERM with a streamable-http `GET /mcp` stream open closes the stream cleanly (issue #917) ⚠️ local-filesystem

**Background:** TC-I47's sibling on the other HTTP transport. On SIGTERM, sse_starlette cancels the open `GET /mcp` event stream and — since sse-starlette 3.7.1 — sends its closing chunk itself, so the client sees a terminated stream where it used to get a chunked body that never terminated (`IncompleteRead(0 bytes read)`, with uvicorn logging `ASGI callable returned without completing response.`). mcp's handler then simply returns; `SingleResponseGuard` (`sse_shutdown.py`) no longer needs to close the cut-off response itself, and still drops a late second `http.response.start` during shutdown. Outside shutdown it leaves everything alone, so uvicorn still reports a genuine incomplete response. `main()` serves `--transport streamable-http` through the guard with the same launch as `--transport sse` (`anyio.run(uvicorn.Server(config).serve)`), instead of `mcp.run(transport="streamable-http")`, which builds its own unguarded app.

**Setup:** none beyond a checkout of this branch. No Google credentials are needed: the case only needs an initialized session with its GET stream open.

**Action**
Start `uv run mcp-gee-sweet --transport streamable-http` with `HOST=127.0.0.1`, `PORT=<free port>`, `AUTH_METHOD=oauth`, `CREDENTIALS_PATH=<nonexistent>`, `TOKEN_PATH=<nonexistent>`, `DEBUG_LEVEL=DEBUG`, `PYTHONUNBUFFERED=1`, stdout and stderr to one file.
1. With Python `http.client`: `POST /mcp` a JSON-RPC `initialize` (`Content-Type: application/json`, `Accept: application/json, text/event-stream`) and keep the returned `mcp-session-id` header. `POST /mcp` `notifications/initialized` with that session ID (expect `202`). Then, on a separate connection, open `GET /mcp` with `Accept: text/event-stream` and the session ID, and read the response status (expect `200`). Wait 2 seconds
2. Send the server process `SIGTERM` (not SIGKILL) and time its exit. Then read the GET response to EOF
3. Repeat steps 1–2 two more times against a fresh server, then once more with `--reload` added to the command line
4. Start a fresh server the same way; with the `mcp` SDK's `streamable_http_client` + `ClientSession`, `initialize` and `list_tools`, close the session, then SIGTERM the server
5. Run `uv run mcp-gee-sweet --transport websocket`

**Checks**
- 2, 3: reading the GET response to the end ends with a clean EOF (an empty body), not an `IncompleteRead`
- 2, 3: the log has no `ASGI callable returned without completing response`, no `Exception in ASGI application`, and no `RuntimeError: Expected ASGI message`. (The nonexistent `CREDENTIALS_PATH` logs the expected `Auth failure detail` traceback ending in `RuntimeError: '<path>' not found`, as in TC-I47.) It also has no `Closing a response cut off` line: since sse-starlette 3.7.1 the library closes the stream itself, so the guard never sends one
- 2, 3: the server exits within a few seconds of SIGTERM, and `lsof -i :<port>` is empty afterwards
- 3 (`--reload` run): the log has `Started reloader process`, so `--reload` is honored for streamable-http rather than silently ignored
- 4: `initialize` and `list_tools` succeed (the guard doesn't touch a normal session), and the log has no ASGI error and no `Closing a response cut off` line
- 5: exits non-zero with `mcp-gee-sweet: unknown --transport 'websocket' (use stdio, sse, or streamable-http)` on stderr, and no traceback
- Re-run TC-I47's steps 1–2 once: `--transport sse` still passes, since it shares the guard and the launch helper

**Cleanup:** SIGKILL any server still running (and record the case as failed).

**Result (2026-10-10, PR #975 round 1 @ 5e3fad2, Sky) ✅ PASS**
uvicorn 0.47.0, mcp 2.3.0, run through `uv run` (exit code 143 is uv forwarding SIGTERM). Steps 1–3 (three fresh servers, `http.client`): `initialize` 200, `notifications/initialized` 202, `GET /mcp` 200. After SIGTERM each GET read to a clean EOF (0 bytes, no `IncompleteRead`). Every log has `Closing a response cut off on /mcp during shutdown (#917)` and none of the three error strings. The servers exited 0.55s, 0.61s, and 0.55s after SIGTERM. `lsof -i :<port>` showed only the driver's own client sockets in `CLOSE_WAIT`, with no server process or listener. Step 4: SDK `streamable_http_client` `initialize` + `list_tools` returned 139 tools, with no ASGI error and no `Closing a response cut off` line; exit 0.13s, port free. TC-I47 recheck: steps 1–2 once (`event: endpoint`, `Dropping a second response on /sse during shutdown (#868)`, clean EOF, exit 0.18s, port free) and step 4 once (139 tools, no `Dropping` line), all passing. Side check outside the case: `--transport streamable-http --reload` starts with no reloader and no warning that `--reload` is ignored (sent back on the PR).

**Result (2026-10-10, PR #975 round 2 @ f5987b8, Sky) ✅ PASS**
Same driver as round 1 (uvicorn 0.47.0, mcp 2.3.0, `uv run`). Steps 1–3 (three plain runs): `initialize` 200, `notifications/initialized` 202, `GET /mcp` 200. Each GET read to a clean EOF (0 bytes), and each log has the `#917` close line and none of the three error strings. The servers exited 0.60–0.61s after SIGTERM, with no listener left. Step 3 `--reload` run: `Started reloader process ... using StatReload`, the same `#917` close line, a clean EOF, and exit 0.76s (uvicorn's reloader exits 0). Extra check: touching `src/mcp_gee_sweet/sse_shutdown.py` under `--reload` logged `StatReload detected changes ... Reloading...` and started a new server process, so the reload works and isn't only a banner. Step 4: SDK session, 139 tools, no close line and no ASGI error, exit 0.23s. Step 5: `mcp-gee-sweet: unknown --transport 'websocket' (use stdio, sse, or streamable-http)`, exit 1, no traceback. Extra check: `--reload` with stdio logs `WARNING ... --reload applies only to the sse and streamable-http transports; ignoring it`. TC-I47 recheck: steps 1–2 once (`#868` drop line, clean EOF, exit 0.60s, port free).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an SSE/streamable-http server or SIGTERM.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 (uvicorn 0.47.0, mcp 2.3.0)** — Steps 1–3 (three fresh servers, `http.client`): `initialize` 200 with session ID, `notifications/initialized` 202, `GET /mcp` 200; after SIGTERM the GET read to a clean EOF (0 bytes); each log has 1 `Closing a response cut off on /mcp during shutdown (#917)` and 0 of the three ASGI error strings (only the expected `Auth failure detail`); exits 0.65/0.60/0.59s; no listener left. `--reload` run: `Started reloader process`, same close line, clean EOF, exit 0.91s (rc 0). Step 4: SDK `streamable_http_client` `initialize` + `list_tools` (134), 0 ASGI errors, 0 close lines, exit 0.18s. Step 5: `--transport websocket` → rc 1, `mcp-gee-sweet: unknown --transport 'websocket' (use stdio, sse, or streamable-http)`, no traceback. TC-I47 steps 1–2 re-run this session (see TC-I47) still pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (mcp 2.3.0)** — Steps 1–3 (three fresh servers, http.client): `initialize` 200 with `mcp-session-id`, `notifications/initialized` 202, `GET /mcp` 200; after SIGTERM the GET read to a clean EOF (0 bytes); each log has 1 `Closing a response cut off on /mcp during shutdown (#917)` and 0 of the three ASGI error strings; exits 0.54/0.61/0.60 s; no listener left. `--reload` run: `Started reloader process`, same close line, clean EOF, exit 0.81 s (rc 0). Step 4: SDK `streamable_http_client` initialize + list_tools (40) OK, 0 ASGI errors, 0 `Closing a response cut off`. Step 5: `--transport websocket` → exit 1, `mcp-gee-sweet: unknown --transport 'websocket' (use stdio, sse, or streamable-http)`, no traceback. TC-I47's steps 1–2 re-ran clean above.

---

### TC-I56: over SSE with `LOCAL_FILE_ACCESS` unset, local-only tools aren't registered and an optional `local_path` is refused before any fetch (issue #796) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** #796's policy defaults to `off` under any network transport, because a network-facing server's caller isn't necessarily its operator. In `off` mode the nine tools that only work on local files aren't registered. Tools with an optional local path stay registered and refuse it at entry, before any Google API call, so a refused destination costs no fetch and never reports an unrelated API error first. Design: `docs/design/local-file-access-policy.md`.

**Setup:** a checkout of this branch with working OAuth credentials in `src/mcp_gee_sweet/.env` (or `CREDENTIALS_PATH`/`TOKEN_PATH`). A spreadsheet ID the account can read (`QA_SPREADSHEET_ID`). Make sure `LOCAL_FILE_ACCESS` and `LOCAL_FILE_ROOTS` are unset in the environment *and* not set in `.env`. An empty scratch directory `<scratch>`.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `HOST=127.0.0.1`, `PORT=<free port>`. With the `mcp` SDK's `sse_client` + `ClientSession`:
1. `initialize`, then `list_tools`
2. `read_resource("server://auth-status")`
3. `call_tool("get_sheet_data", {"spreadsheet_id": QA_SPREADSHEET_ID, "sheet": "Sheet1", "local_path": "<scratch>/out.json"})`
4. `call_tool("get_sheet_data", {"spreadsheet_id": "not-a-real-id", "sheet": "Sheet1", "local_path": "<scratch>/out.json"})`
5. `call_tool("create_doc", {"title": "TC-I56 image probe", "content": "Text\n\n![x](<scratch>/x.png)", "content_format": "markdown"})` after writing any small PNG to `<scratch>/x.png`

**Checks**
- 1: none of `upload_local_file`, `upload_local_folder`, `download_file`, `download_folder`, `sync_folder`, `import_csv_to_sheet`, `create_doc_from_file`, `update_doc_from_file`, `insert_local_images` is listed. `get_sheet_data`, `send_message`, `create_doc` are.
- 2: `local_file_access` is `{"mode": "off", "explicit": false, "roots": [], "unregistered_tools": [<the nine names above, sorted>]}`
- 3 and 4: both return an error whose text is exactly `local file access is disabled on this server: LOCAL_FILE_ACCESS is unset, which means off for the sse transport`. Step 4 does **not** report an HttpError 404, which proves the refusal comes before the fetch
- 3, 4: `<scratch>` is still empty
- 5: the doc is created with its text. The result's image outcome for `<scratch>/x.png` carries the same refusal text, and no file was uploaded to Drive for it

**Cleanup:** `delete_file` the TC-I56 doc. SIGTERM the server.

**Result (2026-10-15, PR #1039 round 1 @ fb49e7d, Sky) ✅ PASS**
mcp 2.3.0, uvicorn 0.47.0, `uv run mcp-gee-sweet --transport sse`, SDK `sse_client`, OAuth, `LOCAL_FILE_ACCESS`/`LOCAL_FILE_ROOTS` unset in the environment and both `.env` files. Step 1: none of the nine local-only tools listed; `get_sheet_data`, `send_message`, `create_doc` listed. Step 2: `{"mode": "off", "explicit": false, "roots": [], "unregistered_tools": [<the nine, sorted>]}`. Steps 3 and 4: both `is_error` with exactly `local file access is disabled on this server: LOCAL_FILE_ACCESS is unset, which means off for the sse transport`; step 4 reported no 404. `<scratch>` held only `x.png` afterwards. Step 5: doc created with its text, `images[0].error` the same refusal text, and no PNG appeared in the target folder. Doc deleted.

**Result (2026-10-15, PR #1039 round 2 @ 6ba5297, Sky) ✅ PASS**
Same driver as round 1, fresh subprocess on this head. Steps 1–5 matched round 1 exactly: no local-only tools listed, `{"mode": "off", "explicit": false, ...}` with the nine sorted, both `get_sheet_data` calls refused with the defaulted-off text (no 404), `<scratch>` held only `x.png`, and the doc was created with the image's per-item refusal. Doc deleted.

**Result (2026-10-16, PR #1039 round 3 @ b8d0ced, Sky) ✅ PASS**
Same driver, fresh subprocess on this head. Steps 1–5 matched round 2: no local-only tools listed, `{"mode": "off", "explicit": false, ...}` with the nine sorted, both `get_sheet_data` calls refused with the defaulted-off text (no 404), `<scratch>` held only `x.png`, and the doc was created with the image's per-item refusal. Scratch folder trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs SSE, a LOCAL_FILE_ACCESS change, an invalid startup setting, or an HTTP transport.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on a throwaway SSE server (SA in place instead of OAuth; Shared Drive run folder)** — `LOCAL_FILE_ACCESS`/`LOCAL_FILE_ROOTS` unset in the process env and absent from the worktree `.env`. 1: none of the nine local-only tools listed; `get_sheet_data`, `send_message`, `create_doc` listed. 2: `local_file_access` == `{"mode": "off", "explicit": false, "roots": [], "unregistered_tools": [<the nine, sorted>]}`. 3, 4: both `local file access is disabled on this server: LOCAL_FILE_ACCESS is unset, which means off for the sse transport` (step 4 with `not-a-real-id`: no 404). Scratch held only `x.png`. 5: `create_doc` (in the run folder) created the doc with its text; `images[0].error` is the same refusal (with `fallback_text: "x"`); nothing uploaded for the PNG. Doc trashed with the run folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway SSE server (SA in place instead of OAuth; Shared Drive run folder)** — LOCAL_FILE_ACCESS/LOCAL_FILE_ROOTS unset in the process env (the worktree `.env` sets neither). 1: none of the nine local-only tools listed; get_sheet_data, send_message, create_doc listed. 2: `local_file_access` = `{"mode": "off", "explicit": false, "roots": [], "unregistered_tools": [the nine, sorted]}`. 3 (shard copy) and 4 (`not-a-real-id`): both `local file access is disabled on this server: LOCAL_FILE_ACCESS is unset, which means off for the sse transport` (step 4 no HttpError 404); scratch dir held only x.png afterwards. 5: `create_doc` (folder_id = run folder, markdown with `![x](<scratch>/x.png)`) created the doc; its `images` entry has the same refusal text as `error` and `fallback_text: "x"`, nothing uploaded. SA substitutes for OAuth: the checks don't depend on the identity.

---

### TC-I57: `LOCAL_FILE_ACCESS=roots` allows paths inside a root and refuses the rest, symlinks included (issue #796) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** In `roots` mode a path is resolved, symlinks included, and must land under a `LOCAL_FILE_ROOTS` directory. The refusal lists the allowed directories so a caller can choose a valid path. During a folder walk each entry is checked, so a symlink inside a root that points outside it is refused while the rest of the walk continues.

**Setup:** working OAuth credentials, a Drive scratch folder (`QA_SCRATCH_FOLDER_ID`). Local directories `<root>` and `<outside>` (siblings, not nested). Files: `<root>/ok.txt` (`fine`), `<outside>/secret.txt` (`secret`), and a symlink `<root>/escape.txt` → `<outside>/secret.txt`.

**Action**
Start `uv run mcp-gee-sweet --transport sse` with `HOST=127.0.0.1`, `PORT=<free port>`, `LOCAL_FILE_ACCESS=roots`, `LOCAL_FILE_ROOTS=<root>`. With the SDK client:
1. `list_tools`, then `read_resource("server://auth-status")`
2. `call_tool("upload_local_file", {"local_path": "<root>/ok.txt", "parent_folder_id": QA_SCRATCH_FOLDER_ID, "skip_if_exists": false})`
3. `call_tool("upload_local_file", {"local_path": "<outside>/secret.txt", "parent_folder_id": QA_SCRATCH_FOLDER_ID})`
4. `call_tool("upload_local_file", {"local_path": "<root>/escape.txt", "parent_folder_id": QA_SCRATCH_FOLDER_ID})`
5. `call_tool("upload_local_file", {"local_path": "<root>/../<outside basename>/secret.txt", "parent_folder_id": QA_SCRATCH_FOLDER_ID})`
6. `call_tool("sync_folder", {"folder_id": QA_SCRATCH_FOLDER_ID, "local_path": "<root>", "direction": "upload", "dry_run": true})`
7. `call_tool("upload_local_folder", {"local_path": "<root>", "parent_folder_id": QA_SCRATCH_FOLDER_ID, "skip_if_exists": false})`

**Checks**
- 1: all nine local-only tools are listed. `local_file_access` is `{"mode": "roots", "explicit": true, "roots": ["<root>"], "unregistered_tools": []}`
- 2: succeeds, returning a `fileId`
- 3, 4, 5: each fails with `<the path as passed> is outside the directories this server allows (LOCAL_FILE_ROOTS, LOCAL_FILE_ROOT): <root>`, and no file is created in `QA_SCRATCH_FOLDER_ID` (check with `list_files`)
- 6: `actions` has `escape.txt` with `action: "local_read_fail"` and a reason containing `outside the directories this server allows`. `ok.txt` is planned normally
- 7: `uploaded` is `["ok.txt"]` and `failed` has one entry, `escape.txt`, with the same refusal text. `secret` never appears in Drive

**Cleanup:** `delete_file` every file the case created in `QA_SCRATCH_FOLDER_ID`. SIGTERM the server. Remove `<root>` and `<outside>`.

**Result (2026-10-15, PR #1039 round 1 @ fb49e7d, Sky) ✅ PASS**
Same driver as TC-I56, with `LOCAL_FILE_ACCESS=roots`, `LOCAL_FILE_ROOTS=<root>`. Step 1: all nine local-only tools listed; `{"mode": "roots", "explicit": true, "roots": ["<root>"], "unregistered_tools": []}`. Step 2: `fileId` returned. Steps 3, 4 (symlink) and 5 (`..` traversal): each `<path as passed> is outside this server's LOCAL_FILE_ROOTS. Allowed directories: <root>`. Step 6: `escape.txt` → `local_read_fail` with that reason plus `; not synced`; `ok.txt` → `skip` / `in sync`. Step 7: `uploaded: ["ok.txt"]`, `failed: [{escape.txt, <same refusal>}]`. `list_files` on the scratch folder never showed `secret.txt` or `escape.txt`. Note: a first harness run crashed after step 2 and left extra `ok.txt` copies, which made step 6 plan `collision`; the copies were deleted and the case rerun clean, as recorded here.

**Result (2026-10-15, PR #1039 round 2 @ 6ba5297, Sky) ✅ PASS**
Fresh subprocess on this head. Step 1: nine listed, roots status as expected. Step 2: `fileId`. Steps 3–5: the same `outside this server's LOCAL_FILE_ROOTS` refusal for each. Step 6: `escape.txt` → `local_read_fail`, `ok.txt` → `skip` / `in sync`. Step 7: `uploaded: ["ok.txt"]`, `failed: [escape.txt]`. Neither `secret.txt` nor `escape.txt` reached Drive. Scratch folder deleted.

**Result (2026-10-16, PR #1039 round 3 @ b8d0ced, Sky) ✅ PASS**
Fresh subprocess on this head, in its own empty Drive folder. Step 1: nine listed, `{"mode": "roots", "explicit": true, "roots": ["<root>"], ...}`. Step 2: `fileId`. Steps 3–5: the `outside this server's LOCAL_FILE_ROOTS` refusal for each. Step 6: `escape.txt` → `local_read_fail`, `ok.txt` → `skip`. Step 7: `uploaded: ["ok.txt"]`, `failed: [escape.txt]`. A first run in a folder that already held a control `ok.txt` planned `collision` at step 6 (fixture, not product); this clean rerun is the one recorded. Scratch folder trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs SSE, a LOCAL_FILE_ACCESS change, an invalid startup setting, or an HTTP transport.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on a throwaway SSE server (SA in place), Drive subfolder "TC-I57 scratch" of the run folder** — 1: all nine local-only tools listed; `{"mode": "roots", "explicit": true, "roots": ["<root>"], "unregistered_tools": []}`. 2: `ok.txt` uploaded (`fileId`). 3, 4 (symlink), 5 (`<root>/../outside/secret.txt`): each `<path as passed> is outside this server's LOCAL_FILE_ROOTS. Allowed directories: <root>`. 6: `escape.txt` → `local_read_fail` with that reason + `; not synced`; `ok.txt` → `skip` / `in sync`. 7: `uploaded: ["ok.txt"]`, `failed: [{escape.txt, <same refusal>}]`. `list_files` on the subfolder: only the two `ok.txt` uploads; no `secret.txt`/`escape.txt`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on a throwaway SSE server (SA in place), Drive subfolder "I57 scratch" of the run folder** — 1: all nine local-only tools listed; `{"mode": "roots", "explicit": true, "roots": ["<root>"], "unregistered_tools": []}`. 2: `ok.txt` uploaded (fileId returned). 3/4/5 (`<outside>/secret.txt`, `<root>/escape.txt` symlink, `<root>/../outside/secret.txt`): each `<path as passed> is outside the directories this server allows (LOCAL_FILE_ROOTS, LOCAL_FILE_ROOT): <root>`. 6: sync dry_run actions: `escape.txt` `local_read_fail` "... outside the directories this server allows ...; not synced", `ok.txt` `skip` "in sync". 7: `uploaded: ["ok.txt"]`, `failed: [escape.txt, same refusal]`. `list_files` on the folder: only the two `ok.txt` uploads, no secret.

---

### TC-I58: the server's own credential files are refused in `full` mode too (issue #796) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** In every mode, including stdio's default `full`, tools can't read or write the server's own `CREDENTIALS_PATH`, `TOKEN_PATH`, `SERVICE_ACCOUNT_PATH`, `.env`, ADC key files, cache DB, or log files. Files are matched by identity, so a hardlink or symlink to the token is refused too, and a write target that doesn't exist yet is still refused, so a download can't plant a token.

**Setup:** a server whose `TOKEN_PATH` is a real OAuth token (a stdio server launched from this branch, e.g. via an MCP client config pointing at `uv run mcp-gee-sweet`). A Drive scratch folder holding a small text file named `token.json` (`QA_TOKEN_NAMED_FILE_ID`). A hardlink `<scratch>/innocent.json` to `TOKEN_PATH` (`ln <TOKEN_PATH> <scratch>/innocent.json`). For step 6: a subdirectory `<directory containing TOKEN_PATH>/sub`, a symlink `<scratch>/link` → that subdirectory (`ln -s <directory containing TOKEN_PATH>/sub <scratch>/link`), and a Drive subfolder of `QA_SCRATCH_FOLDER_ID` holding one copy of `QA_TOKEN_NAMED_FILE_ID` named exactly `TOKEN_PATH`'s basename (`copy_file`, then `move_file`).

**Action**
1. `upload_local_file(local_path=<TOKEN_PATH>, parent_folder_id=QA_SCRATCH_FOLDER_ID)`
2. `upload_local_file(local_path="<scratch>/innocent.json", parent_folder_id=QA_SCRATCH_FOLDER_ID)`
3. `create_draft(to=<QA mailbox>, subject="TC-I58", body="x", attachments=[{"local_path": <TOKEN_PATH>}])`
4. `download_file(file_id=QA_TOKEN_NAMED_FILE_ID, local_path=<directory containing TOKEN_PATH>)`
5. `read_resource("server://auth-status")`
6. `download_folder(folder_id=<the step-6 Drive subfolder>, local_path="<scratch>/link/..", skip_if_exists=false)`. The kernel resolves `link` before `..`, so this writes into `<directory containing TOKEN_PATH>`, not `<scratch>`

**Checks**
- 1–4: each fails with `<path> is one of this server's own credential, config, cache, or log files and can't be read by a tool` (`written` for step 4)
- 1, 2: no file is created in `QA_SCRATCH_FOLDER_ID`. 3: no draft is created (check `list_messages` with `label_ids=["DRAFT"]`). 4: `TOKEN_PATH`'s content and mtime are unchanged
- 5: `local_file_access` is `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`
- 6: `downloaded` is empty and `failed` holds the one file, with the `... can't be written by a tool` refusal naming the path as passed (`<scratch>/link/../<TOKEN_PATH basename>`), which the kernel resolves into `<directory containing TOKEN_PATH>`. `TOKEN_PATH`'s content and mtime are unchanged (PR #1039 QA round 2)

**Cleanup:** `rm <scratch>/innocent.json` (the hardlink, not the token) and `rm <scratch>/link` (the symlink); `rmdir <directory containing TOKEN_PATH>/sub`. Trash the step-6 Drive subfolder. Leave `QA_TOKEN_NAMED_FILE_ID` for re-runs.

**Result (2026-10-15, PR #1039 round 1 @ fb49e7d, Sky) ⚠️ PARTIAL: steps 1, 2, 4 run against a deny-listed log file, not `TOKEN_PATH`; step 3 pending**
This role's stdio `mcp-gee-sweet-sky` server (defaulted `full`). Claude Code's auto-mode classifier refused creating a hardlink to the real OAuth token, so the identity check was exercised with `LOG_FILE` (`/tmp/mcp-gee-sweet.log`), which goes through the same `_is_denied` path. Step 1 (`upload_local_file` on `LOG_FILE`): `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`. Step 2 (a hardlink to `LOG_FILE` in a scratch dir, same inode confirmed with `ls -li`): the same refusal, naming the hardlink path. Step 4 (`download_file` of a Drive file named `mcp-gee-sweet.log` to `/tmp/`): `/tmp/mcp-gee-sweet.log is one of ... and can't be written by a tool`. Steps 1–2 added nothing to the scratch folder. Step 3 **pending**: the classifier also refused `create_draft` with an attachment, and this slot's token lacks the Gmail scope anyway. Step 5: `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`. Not yet run: steps 1, 2 and 4 against the real `TOKEN_PATH`.

**Result (2026-10-15, PR #1039 round 2 @ 6ba5297, Sky) ⚠️ PARTIAL: steps 1, 2, 4 against `LOG_FILE`; step 3 pending; a regression found outside the case's steps**
Fresh SSE subprocess on this head with an explicit `LOCAL_FILE_ACCESS=full` and `LOG_FILE=<denied>/log.txt` (round 1's substitution, for the same reason). Step 1: `<denied>/log.txt ... can't be read by a tool`. Step 2 (hardlink `<scratch>/innocent-log.txt`): the same refusal. Step 4 (as `download_folder(local_path=<denied>)` of a Drive folder holding `log.txt`): `failed: [{log.txt, "... can't be written by a tool"}]`. Step 5: `{"mode": "full", "explicit": true, ...}`, as expected for the explicit setting. Step 3 still pending. **Outside the steps:** `download_folder(local_path="<scratch>/link/..", skip_if_exists=false)`, where `<scratch>/link` → `<denied>/sub`, *downloaded* `log.txt` and overwrote the deny-listed `LOG_FILE` with the Drive file's content. `many_checks()`' `_realpath` collapses `..` with `abspath` before resolving the symlink, so the check sees `<scratch>/log.txt`, while the write's `<scratch>/link/../log.txt` lands in `<denied>`. At round 1's head the plain `realpath` refused it. Sent back on the PR.

**Result (2026-10-16, PR #1039 round 3 @ b8d0ced, Sky) ⚠️ PARTIAL: steps 1, 2, 4, 6 against `LOG_FILE`; step 3 pending**
Fresh SSE subprocess on this head, explicit `LOCAL_FILE_ACCESS=full`, `LOG_FILE=<denied>/log.txt` (the same substitution as rounds 1–2). Steps 1, 2, 4: the same refusals as round 2. Step 5: `{"mode": "full", "explicit": true, ...}`. Step 6, with `<scratch>/link` → `<denied>/sub` and a Drive folder holding `log.txt` plus the control files `a.txt` and `ok.txt`: `download_folder(local_path="<scratch>/link/..", skip_if_exists=false)` put `log.txt` in `failed` with `<scratch>/link/../log.txt is one of this server's own credential, config, cache, or log files and can't be written by a tool`. The same probe through `sync_folder(direction="download")` failed `log.txt` with the same refusal plus `; not synced`. `LOG_FILE`'s head was unchanged after both. The control files landed in `<denied>`, not `<scratch>`, so the walk really did go through the symlink. Step 3 still pending (the auto-mode classifier and the slot token's missing Gmail scope, as in round 1).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
requires-oauth; step 5 covered by server://auth-status local_file_access mode "full".

**Result (2026-10-24, PR #1222 round 1 @ 5a30c76, Sky) ⚠️ PARTIAL: steps 1 and 5 only, step 1 against `LOG_FILE`**
`mcp-gee-sweet-sky` (stdio, defaulted `full`), run because #1212 changed `LocalFileAccess` from `str, Enum` to `StrEnum`. Step 1 against `LOG_FILE` (`/tmp/mcp-gee-sweet.log`, the same substitution as PR #1039's rounds): `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`. Step 5: `local_file_access` is `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`, so `.value` still serializes as before. Steps 2–4 and 6 not run (unaffected by the enum change).

**Result (2026-10-25, PR #1222 round 2 @ 7690b8c, Sky) ⚠️ PARTIAL: steps 1 and 5 only, step 1 against `LOG_FILE`**
After the pydantic 2.14.1 re-lock, reconnected. Step 1: the same `... can't be read by a tool` refusal. Step 5: `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6 on a throwaway stdio server (SA auth, defaulted `full`)** — Per the pass rules a real token is never a test input, so `TOKEN_PATH` was a harmless stand-in file `<scratch>/tokdir/token.json` (it's on the deny-list whatever the auth method); hardlink `innocent.json` and `link` → `tokdir/sub` as specified; a Drive file named `token.json` (uploaded by the server itself) stood in for `QA_TOKEN_NAMED_FILE_ID`. 1: `... tokdir/token.json is one of this server's own credential, config, cache, or log files and can't be read by a tool`. 2: same refusal naming `innocent.json`. 3: `create_draft` returned `{"error": "<TOKEN_PATH> is one of ... can't be read by a tool"}` in 0.00s. 4: `download_file` → `... can't be written by a tool`. 5: `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`. 6: `download_folder(local_path="<scratch>/link/..")` → `downloaded: []`, `failed: [token.json, "<scratch>/link/../token.json is one of ... can't be written by a tool"]`. TOKEN_PATH content and mtime unchanged; the Drive folder got no uploads from steps 1–2. Didn't run: step 3's draft check via `list_messages(label_ids=["DRAFT"])` (an SA server has no mailbox; the refusal came before any Gmail call), and the case against a real OAuth `TOKEN_PATH` (not allowed in this pass).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M on a throwaway stdio server (SA auth, defaulted `full`)** — A real token is never a test input (rule 5), so `TOKEN_PATH` was a harmless stand-in file `<scratch>/tokdir/token.json`; hardlink `<scratch>/innocent.json`, symlink `<scratch>/link` → `tokdir/sub`, and a Drive file named `token.json` in a subfolder of "I58 scratch". 1, 2: `upload_local_file` of TOKEN_PATH and of the hardlink → `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`; no file created in the folder (`list_files` shows only the sub6 subfolder). 3: `create_draft` with TOKEN_PATH attached → `{"error": "<TOKEN_PATH> is one of this server's own ... can't be read by a tool"}`. 4: `download_file` into TOKEN_PATH's directory → `... can't be written by a tool`. 5: `{"mode": "full", "explicit": false, "roots": [], "unregistered_tools": []}`. 6: `download_folder(local_path="<scratch>/link/..")` → `downloaded: []`, `failed: [token.json, "<scratch>/link/../token.json is one of this server's own ... can't be written by a tool"]`. TOKEN_PATH content and mtime unchanged. Didn't run: the real-OAuth-token variant, and step 3's `list_messages(label_ids=["DRAFT"])` check (a service account has no mailbox; the refusal came before any Gmail call).

**Result (2026-12-05) ⚠️ PARTIAL (unchanged) — ankylosaurus release pass, shard P** — Real-token variant not run: every step passes the real `TOKEN_PATH` (or a hardlink to it, or a write target beside it in the worktree) as a tool input, and rule 5 says a real secret is never a test input, even to show the deny-list refusing it. Shard M's stand-in-token run stands; step 3's `list_messages(label_ids=["DRAFT"])` check also stays unrun (an OAuth server would need the real token as the attachment). Deferred to Aziz.

---

### TC-I59: an invalid local-file setting stops the server at startup with a one-line message (issue #796) ⚠️ local-filesystem

**Background:** `LOCAL_FILE_ACCESS`/`LOCAL_FILE_ROOTS` are validated at import, but an invalid setting only resolves to `off` there, with its reason recorded. `main()` exits on it before serving, so a misconfigured server never serves, while `mcp-gee-sweet auth` and `scripts/gen_tool_docs.py` still run (PR #1039 QA round 1, finding 4). A `LOCAL_FILE_ROOTS` set outside `roots` mode only warns. With `ENABLED_TOOLS` naming a local-only tool that `off` mode drops, the server warns which ones are missing and why.

**Setup:** none beyond a checkout of this branch. No Google credentials are needed.

**Action**
Run each with `uv run mcp-gee-sweet --transport sse` and `HOST=127.0.0.1`, `PORT=<free port>`, stderr captured. Stop a server that starts with SIGTERM after 3 seconds.
1. `LOCAL_FILE_ACCESS=everything`
2. `LOCAL_FILE_ACCESS=roots` with `LOCAL_FILE_ROOTS` unset
3. `LOCAL_FILE_ACCESS=roots`, `LOCAL_FILE_ROOTS=/no/such/dir`
4. `LOCAL_FILE_ACCESS=full`, `LOCAL_FILE_ROOTS=/tmp`
5. `LOCAL_FILE_ACCESS=off`, `ENABLED_TOOLS=sync_folder,get_sheet_data`
6. `LOCAL_FILE_ACCESS=roots`, `LOCAL_FILE_ROOTS=/no/such/dir`, running `uv run mcp-gee-sweet auth --help` instead of the server
7. `LOCAL_FILE_ACCESS=everything`, running `uv run python scripts/gen_tool_docs.py` instead of the server

**Checks**
- 1: exits non-zero with `mcp-gee-sweet: LOCAL_FILE_ACCESS='everything' isn't valid (use full, roots, or off)` and no traceback. Steps 1–3 also log one `ERROR mcp_gee_sweet.local_files Local file access is off: <the same reason>` line first
- 2: exits non-zero with `mcp-gee-sweet: LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories, or LOCAL_FILE_ROOT, one directory`
- 3: exits non-zero with `mcp-gee-sweet: LOCAL_FILE_ROOTS entry "/no/such/dir" isn't an existing directory`
- 4: starts; stderr has `LOCAL_FILE_ROOTS is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`
- 5: starts; stderr has `LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: sync_folder`, and an SDK `list_tools` returns only `get_sheet_data` plus `search_tools`, `run_read_tool` and `run_tool` (#1750)
- 6: exits 0 and prints `usage: mcp-gee-sweet auth`, so a root that isn't mounted yet doesn't block re-authorization
- 7: exits 0 with `gen_tool_docs: docs already up to date` (on a clean checkout), and `git status` shows no change to `docs/tools.md`: the generated docs list every tool whatever the policy

**Cleanup:** SIGKILL any server still running.

**Result (2026-10-15, PR #1039 round 1 @ fb49e7d, Sky) ✅ PASS**
`uv run mcp-gee-sweet --transport sse`, stdout and stderr captured. Steps 1–3: exit 1 with exactly the three expected one-line messages and no traceback. Step 4: started; `WARNING mcp_gee_sweet.local_files LOCAL_FILE_ROOTS is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`. Step 5: started; `WARNING mcp_gee_sweet.server LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: sync_folder`, and SDK `list_tools` returned `["get_sheet_data"]`. Exit 143 for the started servers is uv forwarding SIGTERM.

**Result (2026-10-15, PR #1039 round 2 @ 6ba5297, Sky) ✅ PASS**
Steps 1–3: exit 1 with the three one-line messages, no traceback, each preceded by `ERROR mcp_gee_sweet.local_files Local file access is off: <the same reason>`. Step 4: started, with the ignored-roots warning. Step 5: started, with the `ENABLED_TOOLS` warning, and `list_tools` returned `["get_sheet_data"]`. Step 6: exit 0, `usage: mcp-gee-sweet auth [-h] [--no-browser] [--include-tools INCLUDE_TOOLS]`. Step 7: exit 0, the `ERROR ... isn't valid` line, then `gen_tool_docs: docs already up to date`; `git status` clean.

**Result (2026-10-16, PR #1039 round 3 @ b8d0ced, Sky) ✅ PASS**
Steps 1–3: exit 1 with the three one-line messages, each preceded by the `ERROR ... Local file access is off: <reason>` line, no traceback. Step 4: started, with the ignored-roots warning. Step 5: started, with the `ENABLED_TOOLS` warning; `list_tools` returned `["get_sheet_data"]`. Step 6: exit 0, `usage: mcp-gee-sweet auth [-h] [--no-browser] [--include-tools INCLUDE_TOOLS]`. Step 7: `gen_tool_docs: docs already up to date`, and `git status` showed no change outside this file.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs SSE, a LOCAL_FILE_ACCESS change, an invalid startup setting, or an HTTP transport.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6** — `--transport sse`. 1: exit 1, `mcp-gee-sweet: LOCAL_FILE_ACCESS='everything' isn't valid (use full, roots, or off)`, preceded by `ERROR mcp_gee_sweet.local_files Local file access is off: <same>`. 2: exit 1, `... LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories` (+ ERROR line). 3: exit 1, `... LOCAL_FILE_ROOTS entry '/no/such/dir' isn't an existing directory` (+ ERROR line). No tracebacks. 4: started, `LOCAL_FILE_ROOTS is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`. 5: started, `LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: sync_folder`; SDK `list_tools` → `["get_sheet_data"]`. 6: `auth --help` exit 0, `usage: mcp-gee-sweet auth [-h] [--no-browser] [--include-tools INCLUDE_TOOLS]`. 7: run in a `git archive HEAD` export (so no tracked file could be rewritten): the `ERROR ... isn't valid` line, then `gen_tool_docs: docs already up to date`, exit 0; the export's `docs/tools.md` and `docs/configuration.md` are byte-identical to HEAD's.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M** — `--transport sse`, SA in place. 1: exit 1, `mcp-gee-sweet: LOCAL_FILE_ACCESS='everything' isn't valid (use full, roots, or off)`, preceded by `ERROR mcp_gee_sweet.local_files Local file access is off: <same>`, no traceback. 2: exit 1, `... LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories, or LOCAL_FILE_ROOT, one directory` (+ the ERROR line). 3: exit 1, `... LOCAL_FILE_ROOTS entry '/no/such/dir' isn't an existing directory` (+ ERROR line). 4: started (SIGTERM'd); `WARNING ... LOCAL_FILE_ROOTS is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`. 5: started; `LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: sync_folder`; `list_tools` = get_sheet_data + search_tools/run_read_tool/run_tool. 6: `auth --help` exit 0, usage printed. 7: `scripts/gen_tool_docs.py` exit 0, `gen_tool_docs: docs already up to date`, working tree clean for docs/tools.md and docs/configuration.md. Stale wording: step 5's "returns only `get_sheet_data`" should allow the three tool-search tools (#1750).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Steps 1–3 exit 1 with the listed messages and no traceback; 4 and 5 start with the listed warnings, and 5 lists `get_sheet_data` plus the three search tools; 6 exits 0 with usage; 7 reports docs up to date with a clean tree.

---

### TC-I60: an HTTP request reaching a defaulted `full` policy is refused (issue #796) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** The transport default is read from `--transport` on the command line. A server served some other way, such as `uvicorn mcp_gee_sweet.server:app` directly, has no `--transport`, so it resolves to stdio's default `full` while actually serving SSE. `_timed` marks every call that arrives over HTTP, and the policy then refuses all local access unless `LOCAL_FILE_ACCESS` was set explicitly, logging one warning. The local-only tools are registered in that launch, but every call they make is refused.

**Setup:** working OAuth credentials (a call needs Google services to reach the tool body). A scratch file `<scratch>/a.txt`. `LOCAL_FILE_ACCESS` unset in the environment and in `.env`.

**Action**
1. Start `uv run uvicorn mcp_gee_sweet.server:app --host 127.0.0.1 --port <free port>`. With the SDK's `sse_client`: `list_tools`, then `call_tool("upload_local_file", {"local_path": "<scratch>/a.txt", "parent_folder_id": QA_SCRATCH_FOLDER_ID})` twice. SIGTERM the server
2. Same with `LOCAL_FILE_ACCESS=full` set, calling `upload_local_file` once

**Checks**
- 1: `upload_local_file` is listed. Both calls fail with `local file access is disabled for HTTP requests unless LOCAL_FILE_ACCESS is set explicitly`, nothing is uploaded, and the server log has exactly one `Refusing local file access for an HTTP request` warning
- 2: the upload succeeds (an explicit `full` over HTTP is the operator's choice)

**Cleanup:** `delete_file` the step-2 upload. SIGTERM the server.

**Result (2026-10-15, PR #1039 round 1 @ fb49e7d, Sky) ✅ PASS**
`uv run uvicorn mcp_gee_sweet.server:app` (uvicorn 0.47.0), OAuth, SDK `sse_client`. Step 1: `upload_local_file` listed; both calls returned `local file access is disabled for HTTP requests unless LOCAL_FILE_ACCESS is set explicitly`; the run's stderr has exactly one `Refusing local file access for an HTTP request` warning; nothing uploaded. Step 2 (`LOCAL_FILE_ACCESS=full`): upload succeeded, no warning. Upload deleted.

**Result (2026-10-15, PR #1039 round 2 @ 6ba5297, Sky) ✅ PASS**
Same driver, fresh subprocesses on this head. Step 1: listed, both calls refused, exactly one tripwire warning in the run's stderr. Step 2: upload succeeded, no warning. Scratch folder deleted.

**Result (2026-10-16, PR #1039 round 3 @ b8d0ced, Sky) ✅ PASS**
Same driver, fresh subprocesses on this head. Step 1: `upload_local_file` listed, both calls refused with `local file access is disabled for HTTP requests unless LOCAL_FILE_ACCESS is set explicitly`, and exactly one `Refusing local file access for an HTTP request` warning (the same record appears once in `LOG_FILE` and once in stderr). Step 2: upload succeeded, no warning. Scratch folder trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs SSE, a LOCAL_FILE_ACCESS change, an invalid startup setting, or an HTTP transport.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 (`uv run uvicorn mcp_gee_sweet.server:app`, SA in place)** — 1: `upload_local_file` listed; both calls `local file access is disabled for HTTP requests unless LOCAL_FILE_ACCESS is set explicitly`; exactly one `Refusing local file access for an HTTP request` warning; nothing uploaded. 2: `LOCAL_FILE_ACCESS=full`: the upload succeeded (into the run folder), 0 warnings. Upload trashed with the run folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (`uv run uvicorn mcp_gee_sweet.server:app`, SA in place, Drive folder "I60 scratch")** — 1: `upload_local_file` listed; both calls `local file access is disabled for HTTP requests unless LOCAL_FILE_ACCESS is set explicitly`; the log has exactly 1 `Refusing local file access for an HTTP request`. 2: with `LOCAL_FILE_ACCESS=full` the upload succeeded (fileId 12BOo2Cg…), 0 refusal warnings.

---

### TC-I61: with `MCP_SERVER_TOKEN` set, SSE and streamable HTTP reject every request without the bearer token (GHSA-mpw3-mr4r-6cqh) ⚠️ local-filesystem

**Background:** the SSE and streamable HTTP transports used to accept any request, on every interface by default, so a network peer could call every tool as the configured Google identity. `BearerAuth` (`http_auth.py`) now sits inside `SingleResponseGuard` on both apps (`server.app` and `_streamable_http_app()`), and checks every HTTP request against `MCP_SERVER_TOKEN`. A missing and a wrong token get the same 401. The token is read per request and never logged. The same wrapping covers `--reload`, which serves those apps by import string.

**Setup:** a token `T` from `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. A free port. Google access isn't needed: `AUTH_METHOD=oauth` with a nonexistent `CREDENTIALS_PATH` and `TOKEN_PATH` starts degraded, which still answers `initialize` and `list_tools`. Find this machine's LAN address (`ipconfig getifaddr en0` on macOS). Run each server in its own process group, stdout and stderr to one log (`docs/qa/run.md` §"Running server-startup and CLI cases").

**Action**
1. Start `uv run mcp-gee-sweet --transport sse` with `HOST=0.0.0.0`, `PORT=<port>`, `MCP_SERVER_TOKEN=T`, `AUTH_METHOD=oauth`, `CREDENTIALS_PATH=<nonexistent>`, `TOKEN_PATH=<nonexistent>`, `DEBUG_LEVEL=INFO`, `PYTHONUNBUFFERED=1`. Against `http://<LAN address>:<port>`, with `http.client` or `urllib`:
   a. `GET /sse` with no `Authorization` header
   b. `GET /sse` with `Authorization: Bearer wrong`
   c. `GET /sse` with `Authorization: Bearer T` followed by one extra character
   d. `POST /messages/?session_id=00000000000000000000000000000000` with no header
   e. With the SDK's `sse_client(url, headers={"Authorization": "Bearer T"})` + `ClientSession`: `initialize`, then `list_tools`
   f. Same as e with `"bearer T"` (lowercase scheme)
   SIGTERM the server.
2. Start `uv run mcp-gee-sweet --transport streamable-http` with the same environment. Against `http://<LAN address>:<port>/mcp`:
   a. `POST /mcp` with a JSON-RPC `initialize` request and `Accept: application/json, text/event-stream`, with no `Authorization` header
   b. With the SDK's `streamable_http_client` and the `Authorization: Bearer T` header: `initialize`, then `list_tools`
   SIGTERM the server.
3. Repeat step 1a and 1e once with `--transport sse --reload`.
4. `grep -c` the token `T` in every log from steps 1–3.

**Checks**
- 1a–1d, 2a: each gets `401` with `WWW-Authenticate: Bearer`, and 1a, 1b, 1c and 1d have byte-identical status, headers (apart from `date`) and body
- 1e, 1f, 2b: `initialize` succeeds and `list_tools` returns the full tool list
- 1: the log has one `Rejected an unauthenticated request` warning per rejected request, each naming the client's address and the path (`/sse`, `/messages/`), and no `Authorization` header value
- 3: same as 1a (401) and 1e (tools listed) under the reloader
- 4: `0` in every log

**Cleanup:** SIGTERM any server still running (by pid, never `pkill -f`). Delete the logs.

**Note for the probe:** an in-process probe of `server._streamable_http_app()` (Starlette `TestClient`) gets `401` with or without `MCP_SERVER_TOKEN`: with no token the middleware serves only a loopback local address (`scope["server"]`) naming a loopback `Host`, and `TestClient`'s default `testserver` is neither.

**Result (2026-10-19) ✅ PASS — Kit, GHSA-mpw3 fork PR #1 @ 46ce96b1**
Real servers on `0.0.0.0`, driven over the LAN address, token from `secrets.token_urlsafe(32)`. Steps 1a–1d and a non-ASCII `Bearer é` header all got `401` + `WWW-Authenticate: Bearer`, and 1a–1d were byte-identical (status, headers minus `date`, body `Unauthorized`). 1e, 1f and 2b listed 130 tools. 2a got `401`. Under `--reload` (step 3), 401 without the header and 130 tools with it. The log had 5 `Rejected an unauthenticated request` warnings for 5 rejections, each naming the LAN client and `/sse` or `/messages/`, and no `Authorization` value. Step 4: the token appears in no log or stdout capture. Joy's in-process repro (`_streamable_http_app()`, LAN client and Host) got `401` on `initialize` and `tools/list`, with `MCP_SERVER_TOKEN` set and unset alike, 0 tools exposed.

**Result (2026-10-19) ✅ PASS — Kit, GHSA-mpw3 fork PR #1 @ 15638736 (round 2)**
Steps 1–4 rerun on real servers after `BearerAuth` gained its `host` argument; every check matched round 1 (byte-identical `401`s, 130 tools for 1e/1f/2b and under `--reload`, one warning per rejection, token in no log).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6** — Token from `secrets.token_urlsafe(32)` held in the driver only; servers on `0.0.0.0`, driven over the LAN address. 1a–1d (no header, `Bearer wrong`, `Bearer T`+1 char, `POST /messages/` no header): each `401` + `WWW-Authenticate: Bearer`, body `Unauthorized`, byte-identical status/headers (minus date)/body. 1e `Bearer T` and 1f lowercase `bearer T`: `initialize` + `list_tools` → 134 tools (full SSE list; local-only tools off under SSE). Log: 4 `Rejected an unauthenticated request from <LAN> to /sse|/messages/` warnings for the 4 rejections, no header value. 2a streamable-http `POST /mcp initialize` no header → 401 `Bearer`; 2b SDK `streamable_http_client` with the header → 134 tools. 3 (`--reload`): 401 without, 134 tools with; one warning. 4: the token appears 0 times in every log/stdout capture.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M (token from `secrets.token_urlsafe(32)`, held in the driver only; degraded OAuth start with nonexistent client/token)** — Servers bound to 127.0.0.1 and driven over loopback, not `0.0.0.0` + the LAN address (this pass binds SSE servers to loopback only); the bearer middleware checks every request regardless of address. 1a–1d (no header, `Bearer wrong`, `Bearer T`+1 char, `POST /messages/` no header): all `401`, `WWW-Authenticate: Bearer`, body `Unauthorized`, byte-identical status/headers (minus date)/body. 1e `Bearer T` and 1f `bearer T`: initialize + list_tools → 147 tools each. Log: one `WARNING mcp_gee_sweet.http_auth Rejected an unauthenticated request from 127.0.0.1 to /sse` per rejected GET (3) and one `... to /messages/`, no header value. 2a streamable-http `POST /mcp` initialize without header → 401 + `WWW-Authenticate: Bearer`; 2b SDK `streamable_http_client` with `Authorization: Bearer T` → 147 tools. 3 (`--reload`): `Started reloader process`, 1a → 401, 1e → 147 tools. 4: token count 0 in all three logs. Didn't run: the LAN-address leg (non-loopback bind).

---

### TC-I62: an HTTP transport on a non-loopback address with no token refuses to start; the default address is loopback (GHSA-mpw3-mr4r-6cqh) ⚠️ local-filesystem

**Background:** `main()` runs `http_auth.check_startup()` for `--transport sse` and `--transport streamable-http`, with or without `--reload`, before serving. A non-loopback `HOST` (anything but `127.0.0.0/8`, `::1` or `localhost`) with `MCP_SERVER_TOKEN` unset or blank stops the server, unless `ALLOW_UNAUTHENTICATED_HTTP` is `1` or `true`. Any other opt-out value stops it on every address. `HOST` now defaults to `127.0.0.1`. stdio and `mcp-gee-sweet auth` never run the check.

**Setup:** a free port for each step. `HOST`, `FASTMCP_HOST`, `MCP_SERVER_TOKEN` and `ALLOW_UNAUTHENTICATED_HTTP` unset in the environment and in `src/mcp_gee_sweet/.env`, except where a step sets them. `AUTH_METHOD=oauth`, nonexistent `CREDENTIALS_PATH`/`TOKEN_PATH`, `PYTHONUNBUFFERED=1`, stdout and stderr captured. Stop a server that starts with SIGTERM after 3 seconds.

**Action**
1. `--transport sse` with `HOST=0.0.0.0`
2. `--transport streamable-http --reload` with `HOST=0.0.0.0`, `MCP_SERVER_TOKEN=` (empty)
3. `--transport sse` with `HOST=<LAN address>`, `MCP_SERVER_TOKEN="   "`
4. `--transport sse` with `HOST=127.0.0.1`, `ALLOW_UNAUTHENTICATED_HTTP=yes`
5. `--transport sse` with `HOST=0.0.0.0`, `ALLOW_UNAUTHENTICATED_HTTP=1`. While it runs, `GET http://127.0.0.1:<port>/sse` with no header
6. `--transport sse` with `HOST=0.0.0.0`, `MCP_SERVER_TOKEN=T`, `ALLOW_UNAUTHENTICATED_HTTP=true`. While it runs, `GET /sse` with no header
7. `--transport sse` with no `HOST`. While it runs: `lsof -nP -iTCP:<port> -sTCP:LISTEN`, then `GET http://127.0.0.1:<port>/sse` with no header, then `GET http://<LAN address>:<port>/sse`
8. stdio (`uv run mcp-gee-sweet`, no `--transport`) with `HOST=0.0.0.0` and `ALLOW_UNAUTHENTICATED_HTTP=bogus`: send an `initialize` request on stdin. Point `CREDENTIALS_PATH` at a file that exists (a dummy `{"installed": {...}}` client JSON is enough): under stdio a missing client JSON exits at startup (#790's fail-fast), which isn't what this step checks
9. `uv run mcp-gee-sweet auth --help` with `HOST=0.0.0.0`
10. Launch without `main()`: `uv run uvicorn mcp_gee_sweet.server:app --host 0.0.0.0 --port <port>` with no token and no opt-out. While it runs: `GET http://<LAN address>:<port>/sse`; `GET http://127.0.0.1:<port>/sse`; the same loopback GET with `Host: evil.example:<port>`; the same with `X-Forwarded-For: 127.0.0.1` sent to the LAN address. Then `grep -c 'MCP_SERVER_TOKEN is unset'` the log. Then relaunch the same command twice more: with `HOST=0.0.0.0` and `ALLOW_UNAUTHENTICATED_HTTP=1`, `GET http://<LAN address>:<port>/sse`; with `ALLOW_UNAUTHENTICATED_HTTP=yes` (no `HOST`), the LAN GET and the plain loopback GET
11. Optional, if Docker is available: `docker build -t mcp-gee-sweet-qa .`, then `docker run --rm -p 127.0.0.1:<port>:8000 mcp-gee-sweet-qa` with no `-e MCP_SERVER_TOKEN`
12. `--transport sse` with `HOST=127.0.0.2`, no token (macOS only answers on `127.0.0.1` until `sudo ifconfig lo0 alias 127.0.0.2 up`; remove it after with `sudo ifconfig lo0 -alias 127.0.0.2`. Without that, check the same requests in-process: Starlette `TestClient(server.app, base_url="http://127.0.0.2:8000")` with `HOST=127.0.0.2` set before import). While it runs, `GET http://127.0.0.2:<port>/sse`. Then relaunch with `ALLOW_UNAUTHENTICATED_HTTP=1` added, and send the same GET twice: once plain, once with `Host: attacker.example:<port>`
13. `--transport sse` with `HOST=0.0.0.0` and `MCP_SERVER_TOKEN=` (set but empty, as docker-compose passes it when its own `.env` lacks it), with `MCP_SERVER_TOKEN=T` in `src/mcp_gee_sweet/.env`. While it runs, `GET http://<LAN address>:<port>/sse` with no header, then with `Authorization: Bearer T`

**Checks**
- 1, 2, 3: exit 1 with one line, `mcp-gee-sweet: refusing to serve --transport <transport> on <host> without authentication: ...`, naming `MCP_SERVER_TOKEN`, `HOST` and `ALLOW_UNAUTHENTICATED_HTTP`. No traceback, nothing listens on the port, and 2 never logs `Started reloader process`
- 4: exit 1 with one line naming `ALLOW_UNAUTHENTICATED_HTTP` and `1 or true`, without echoing `yes`
- 5: starts; the log has a warning that it is serving `0.0.0.0` without authentication; the GET gets `200` and `event: endpoint`
- 6: starts; the log has `ALLOW_UNAUTHENTICATED_HTTP is ignored because MCP_SERVER_TOKEN is set`; the GET gets `401`
- 7: `lsof` shows a listener on `127.0.0.1:<port>` only; the loopback GET gets `200`; the LAN GET fails to connect
- 8: the server answers `initialize`; no refusal
- 9: prints the `auth` usage and exits 0
- 10: it starts (no `main()`, so no startup check). The LAN GET gets `401` with `WWW-Authenticate: Bearer`; the plain loopback GET gets `200` and `event: endpoint`; the `evil.example` Host and the `X-Forwarded-For` request get `401`. The grep counts `1`: one warning however many requests were refused. With `HOST=0.0.0.0` and the opt-out, the LAN GET gets `200` and `event: endpoint` (without `HOST`, the app is built for the `127.0.0.1` default, where the opt-out does nothing, so the LAN GET gets `401`). With the invalid opt-out, the LAN GET gets `401`, the loopback GET `200`, and the server keeps running with no traceback
- 11: the container exits at once with the step-1 message for `0.0.0.0`
- 12: both launches start. The plain GET gets `200` and `event: endpoint` both times (any `127.0.0.0/8` bind that starts is reachable). The `attacker.example` Host gets `401`: the opt-out does nothing on a loopback `HOST`
- 13: starts (the blank variable doesn't hide the `.env` token); the plain GET gets `401`, the bearer GET `200` and `event: endpoint`

**Cleanup:** SIGTERM any server still running (by pid). `docker rmi mcp-gee-sweet-qa` if step 11 ran. Remove the step-13 line from `src/mcp_gee_sweet/.env`.

**Result (2026-10-19) ✅ PASS — Kit, GHSA-mpw3 fork PR #1 @ 46ce96b1**
Steps 1–3: exit 1, one `refusing to serve` line naming all three settings, no traceback, nothing listening; step 2 never started the reloader. Step 4: exit 1 naming `1 or true`, `yes` not echoed. Step 5: started, serving-without-authentication warning, loopback GET `200` + `event: endpoint`. Step 6: ignored-opt-out warning, GET `401`. Step 7: `lsof` showed `127.0.0.1:<port>` only; loopback GET `200`, LAN GET connection refused. Step 8: `initialize` answered (first attempt used a nonexistent `CREDENTIALS_PATH` and hit #790's stdio fail-fast; the step now says to use a dummy client file). Step 9: usage, exit 0. Step 10: LAN `401`, loopback `200` + `event: endpoint`, `evil.example` Host `401`, `X-Forwarded-For: 127.0.0.1` to the LAN address `401`; one `MCP_SERVER_TOKEN is unset` warning over 8 rejections. Step 10's relaunches: with the opt-out and no `HOST`, the LAN GET got mcp's `421` (Host check built for the `127.0.0.1` default); with `HOST=0.0.0.0` and the opt-out, `200`; with `ALLOW_UNAUTHENTICATED_HTTP=yes`, LAN `401`, loopback `200`, no crash or traceback. Step 11: the container exited 1 about 6 s after start with the step-1 line for `0.0.0.0`.

**Result (2026-10-19) ✅ PASS — Kit, GHSA-mpw3 fork PR #1 @ 15638736 (round 2)**
Steps 1–10 rerun on real servers, all matching round 1 except the intended change in step 10: with the opt-out and no `HOST`, the LAN GET now gets our `401` (the opt-out does nothing on the loopback default), and with `HOST=0.0.0.0` and the opt-out it still gets `200`. Step 12 ran in-process (no `lo0` alias, so no sudo): with `HOST=127.0.0.2`, `check_startup` passed, the built `BearerAuth` layer had `host` `127.0.0.2`, a `127.0.0.2:8000` Host passed through, and `attacker.example:8000` got `401` + `WWW-Authenticate: Bearer`, with and without `ALLOW_UNAUTHENTICATED_HTTP=1`. Step 13: with `MCP_SERVER_TOKEN=` in the environment and the token in `src/mcp_gee_sweet/.env`, the server started on `0.0.0.0`; plain GET `401`, bearer GET `200` + `event: endpoint`; `.env` restored. Step 11 not rerun: the Dockerfile is unchanged since round 1 and the container sets no token.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6** — 1, 2, 3: exit 1 with one line `mcp-gee-sweet: refusing to serve --transport <sse|streamable-http> on <0.0.0.0|LAN> without authentication: set MCP_SERVER_TOKEN, set HOST to a loopback address ..., or set ALLOW_UNAUTHENTICATED_HTTP=1 ...`; no traceback, nothing listening, step 2 never logged `Started reloader process`. 4: exit 1, `ALLOW_UNAUTHENTICATED_HTTP isn't valid (use 1 or true, or unset it)`, `yes` not echoed. 5: started, `Serving --transport sse on 0.0.0.0 without authentication ...` warning, loopback GET 200 (event stream). 6: `ALLOW_UNAUTHENTICATED_HTTP is ignored because MCP_SERVER_TOKEN is set`, GET 401. 7: `lsof` listener `127.0.0.1:<port>` only; loopback 200; LAN connection refused. 8: stdio with `HOST=0.0.0.0`, `ALLOW_UNAUTHENTICATED_HTTP=bogus`, dummy client → `initialize` answered. 9: `auth --help` exit 0 with usage. 10 (`uvicorn mcp_gee_sweet.server:app --host 0.0.0.0`): LAN 401 + `WWW-Authenticate: Bearer`, loopback 200, `Host: evil.example` 401, `X-Forwarded-For: 127.0.0.1` to LAN 401, one `MCP_SERVER_TOKEN is unset` warning; `HOST=0.0.0.0` + opt-out → LAN 200; invalid opt-out (no HOST) → LAN 401, loopback 200, kept running, 0 tracebacks. 12 (in-process, no lo0 alias): `HOST=127.0.0.2` → `check_startup` passes with and without `ALLOW_UNAUTHENTICATED_HTTP=1`, and `Host: attacker.example:8000` gets 401 + `Bearer` both times. Didn't run: step 12's plain-GET 200 on 127.0.0.2 (needs `sudo ifconfig lo0 alias`), step 13 (needs `MCP_SERVER_TOKEN` written into `src/mcp_gee_sweet/.env`; no .env edits allowed), optional step 11 (Docker). Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M** — 1: `HOST=0.0.0.0` sse → exit 1, one line `mcp-gee-sweet: refusing to serve --transport sse on 0.0.0.0 without authentication: set MCP_SERVER_TOKEN, set HOST to a loopback address such as 127.0.0.1, or set ALLOW_UNAUTHENTICATED_HTTP=1 behind a reverse proxy that authenticates`, no traceback, no listener. 2: streamable-http `--reload`, empty token → same line for streamable-http, no `Started reloader process`. 3: run with `HOST=0.0.0.0` and `MCP_SERVER_TOKEN="   "` (not the LAN address) → same refusal. 4: `ALLOW_UNAUTHENTICATED_HTTP=yes` → exit 1, `mcp-gee-sweet: ALLOW_UNAUTHENTICATED_HTTP isn't valid (use 1 or true, or unset it)` (doesn't echo `yes`). 6 (on 127.0.0.1): `ALLOW_UNAUTHENTICATED_HTTP is ignored because MCP_SERVER_TOKEN is set; every request still needs the token`, unauthenticated GET 401. 7: no HOST → `lsof` listener `127.0.0.1:<port>` only; loopback GET 200 `event: endpoint`; LAN-address GET connection refused. 8: stdio with HOST=0.0.0.0 + `ALLOW_UNAUTHENTICATED_HTTP=bogus` → answered `initialize`, no refusal. 9: `auth --help` with HOST=0.0.0.0 → exit 0, usage. 10 (uvicorn directly, bound to 127.0.0.1): plain GET 200 `event: endpoint`; `Host: evil.example` → 401; `Host: evil.example` + `X-Forwarded-For: 127.0.0.1` → 401; `MCP_SERVER_TOKEN is unset` warning count 1. Didn't run: 5 and the `HOST=0.0.0.0` legs of 10 (they'd serve unauthenticated on every interface), 11 (Docker build), 12 (needs `sudo ifconfig lo0 alias`), 13 (needs a token added to `src/mcp_gee_sweet/.env`, which this pass doesn't edit).

---

### TC-I63: two Google identities sharing one cache DB never see each other's entries (GHSA-8jqx-w7j8-6xwm) ⚠️ local-filesystem

**Background:** every cache row carries the Google identity it was fetched as (`drive:<permissionId>`, else `sa:<service account email>`), and every read filters on it. Invalidation doesn't: `refresh_cache` and write-side invalidation reach every identity's rows. A cached sheet list is served stale only on a 5xx, 429 or network failure, never in place of a 403/404. Run the servers from this lane's own worktree, not the shared `-oauth`/`-sa` MCP servers, which serve main-checkout code.

**Setup:** a fresh scratch path `C=<tmp>/qa-cache/cache.db`, with `<tmp>/qa-cache` created (empty) before each run. An explicit `CACHE_DB_PATH` never creates its parent directory, on `develop` or the fix: with it missing, both servers log `falling back to :memory:`, share nothing, and the case passes vacuously. Check each log has no `not usable`/`unusable` line before reading any result. Two stdio servers, each driven by an SDK `stdio_client` + `ClientSession` script per `docs/qa/run.md` §"Running server-startup and CLI cases in a scoped lane pass", both with `CACHE_DB_PATH=$C`, `DEBUG_LEVEL=DEBUG` and their own `LOG_FILE`: server **A** with `AUTH_METHOD=oauth` (the fixture OAuth account), server **B** with `AUTH_METHOD=service_account`. `{SPREADSHEET_ID}` below is a scratch spreadsheet that only A can open, *not* the fixture `TEST_SPREADSHEET_ID`, which the service account can read (it's on the Shared Drive). Create it in A's My Drive root with a fresh-interpreter script (`drive.files().create(body={"name": ..., "mimeType": "application/vnd.google-apps.spreadsheet"})` on `auth._oauth_creds()`, per CLAUDE.md "MCP restart"), not with `create_spreadsheet`, which puts it in `DRIVE_FOLDER_ID`. B's service account must also have no access to A's calendars. Run steps 1–2 on the fork's `develop` first (before resetting to the fix branch), then the whole case on the fix branch.

**Action**
1. A: `list_calendars()`; record the calendar IDs. Then B: `list_calendars()`.
2. A: `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`. Then B: `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`. Then A: `refresh_cache(spreadsheet_id="{SPREADSHEET_ID}")`, and B: `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")` again.
3. With both servers stopped: `sqlite3 $C "SELECT DISTINCT principal, namespace FROM cache"`.
4. Restart A only. `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")` twice; grep A's log for `Cache hit`.
5. With A still running, start B and call `refresh_cache()` (no arguments). Then A: `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`; grep A's log again.

**Checks**
- On `develop` (the defect): B's step-1 `list_calendars` returns A's calendars, or B's step-2 `list_sheets` returns A's sheet names instead of an error. Record which.
- On the fix branch:
  - 1: B's list contains none of A's calendar IDs (only calendars B itself is subscribed to, possibly none).
  - 2: both of B's `list_sheets` calls return an error (403/404 permission text), never A's sheet names, including after A's `refresh_cache` left A's row dirty (the old stale fallback).
  - 3: two distinct `principal` values, each `drive:...` or `sa:...`; no row has an empty principal.
  - 4: the second call logs `Cache hit` (A's own entry is still served to A).
  - 5: A's call after B's flush logs no new `Cache hit` for `{SPREADSHEET_ID}` (B's invalidation reached A's row) and still returns the sheet names.

**Cleanup:** stop both servers; `rm -rf <tmp>/qa-cache`; delete the scratch spreadsheet.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 1 @ 9e6f4d06, Kit) ✅ PASS**
Two-server SDK driver from the Kit worktree, A-only scratch spreadsheet (2 sheets) in A's My Drive. Fork `develop` @ b009e72d, steps 1–2 (defect reproduced, both ways): B's `list_calendars` returned all 3 of A's calendar IDs (B itself has 0); B's `list_sheets` returned A's sheet names, and again after A's `refresh_cache` (stale fallback). A first `develop` run with `<tmp>/qa-cache` missing fell back to `:memory:` on both servers and showed no leak, hence the setup fix above. Fix branch, directory created first, no `not usable` lines: 1: B got 0 calendars, overlap with A 0. 2: both B calls 403 `The caller does not have permission`. 3: 2 distinct principals, both `drive:...` (the SA resolves its own `permissionId`), 0 empty; rows `calendar` ×2, `sheet_structure`. 4: after restart the first call re-fetched (row still dirty from step 2's refresh), the second logged `Cache hit: 2 sheets`. 5: after B's `refresh_cache()` (`invalidated: all`), A's call logged `Cached 2 sheets` and no new `Cache hit`, sheet names returned. DB file `-rw-------`. Scratch spreadsheet deleted, scratch dirs removed.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 2 @ 18a0e4bc, Kit) ✅ PASS**
Same driver, fresh A-only scratch spreadsheet, `<tmp>/qa-cache` created first, no `not usable` lines in either log. 1: B 0 calendars, overlap with A 0. 2: both B calls 403. 3: 2 distinct `drive:` principals, 0 empty. 4: second call `Cache hit: 2 sheets`. 5: after B's `refresh_cache()`, A re-fetched (`Cached 2 sheets`), no new hit. The `cache opened` lines now appear only when a cache is first used, and name the real path. Scratch spreadsheet deleted, scratch dirs removed.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 4 @ 295b5118, Kit) ✅ PASS**
Rerun after merging `develop` and the GHSA-mpw3 branch in. Same driver, fresh A-only scratch spreadsheet, no `not usable` lines. 1: B 0 calendars, overlap with A 0. 2: both B calls 403. 3: 2 distinct `drive:` principals, 0 empty. 4: second call `Cache hit: 2 sheets`. 5: after B's `refresh_cache()` (`invalidated: all`), A re-fetched (`Cached 2 sheets`), no new hit. DB `-rw-------`. Outside the case, over SSE with `MCP_SERVER_TOKEN` set: an unauthenticated `GET /sse` got `401` before any cache DB existed; two authenticated connections both bound the same `drive:` principal, and the second was served from the first's entry. Scratch spreadsheet deleted, scratch dirs removed.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6, two throwaway stdio servers on one scratch `CACHE_DB_PATH` (dir created first; 0 `not usable` lines)** — A = OAuth (worktree token in place), B = service account. 1: A 3 calendars; B 0, overlap 0. 3: two distinct principals, both `drive:...`, 0 empty; namespaces `calendar`, `sheet_structure`. 4: A restarted, `list_sheets` twice → `Cache hit` logged (A's own entry served to A). 5: with A running, B `refresh_cache()` → `invalidated: all`; A's next `list_sheets` logged 0 new `Cache hit` and one `Cached 3 sheets`, names returned. DB file `0o600`. Didn't run: step 2 (B's `list_sheets` on a spreadsheet only A can open) — that needs a scratch spreadsheet created in A's My Drive, outside this pass's write approval (Shared Drive only; the SA can read everything in the Shared Drive); and the `develop` defect baseline (fork-only). Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard P (two SDK stdio servers from the worktree, A = OAuth with the worktree token in place, B = service account with the worktree key in place, `CACHE_DB_PATH=<scratch>/qa-cache/cache.db` with the dir created first, DEBUG logs; fix-branch steps only, on c106f956)** — No `not usable`/`:memory:` line in any log. 1: A listed 3 calendars (primary, holidays, QA calendar); B's `list_calendars` returned none — 0 overlap. 2: no spreadsheet only A can open exists (every spreadsheet A can see is on the Shared Drive the SA manages, and creating one in A's My Drive isn't in this pass's approval), so the shard copy stood in: both A and B legitimately read it; B's log has 0 `Cache hit` across both its `list_sheets` calls (its first call came right after A stored the same spreadsheet, and again after A's `refresh_cache`) — B fetched and stored its own row each time, never served A's. 3: 2 distinct principals (`drive:0075…`, `drive:0657…`), each with `calendar` and `sheet_structure` rows, 0 empty principals; DB `0600`. 4: restarted A, second `list_sheets` logged `Cache hit` (1). 5: B's `refresh_cache()` → `{"invalidated": "all"}`, then A's `list_sheets` logged no new `Cache hit` and returned the sheet names. Didn't run: step 2's check that B gets a 403/404 for an A-only spreadsheet (needs a My Drive write, deferred to Aziz); the `develop`-defect leg isn't applicable to a release pass.

---

### TC-I64: the default cache location is per-user and owner-only; a symlinked cache isn't used (GHSA-8jqx-w7j8-6xwm) ⚠️ local-filesystem

**Background:** with `CACHE_DB_PATH` unset, the DB is `~/Library/Caches/mcp-gee-sweet/cache.db` (macOS), or `$XDG_CACHE_HOME` / `~/.cache` plus `mcp-gee-sweet/cache.db` (Linux). The directory is `0700`, the DB and its `-wal`/`-shm` files `0600`. A directory or file owned by another user, or a symlink in place of one, makes the server warn and cache in memory. The old `/tmp/mcp_gee_sweet.db` is tightened to `0600` if it's ours, never deleted. Importing the package creates nothing.

**Setup:** a scratch `HOME=<tmp>/home` (created, empty), `XDG_CACHE_HOME` unset, `CACHE_DB_PATH` unset in the environment and in `src/mcp_gee_sweet/.env`, `umask 022`. A stdio server driven by an SDK client script (as in TC-I63), `AUTH_METHOD=oauth` with `TOKEN_PATH`/`CREDENTIALS_PATH` pointing at the fixture files, `DEBUG_LEVEL=DEBUG`, `LOG_FILE` set. `D` below is the platform's default cache directory under the scratch home.

**Action**
1. `HOME=<tmp>/home uv run python -c "import mcp_gee_sweet.server"`, then `find <tmp>/home`.
2. Start the server; `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`; stop it. `stat -f '%Sp %N' D D/cache.db*` (Linux: `stat -c '%A %n'`).
3. `chmod 755 D`; start the server, make one call, stop it; `stat` `D`.
4. Unless a `/tmp/mcp_gee_sweet.db` already exists (then record its owner and mode, and skip the rest of this step): create it, owned by you, mode `0644`. Start the server, make one call, stop it; `stat` it.
5. `rm -rf D`, then `ln -s <tmp>/elsewhere D` (`<tmp>/elsewhere` an empty directory). Start the server, `list_sheets` twice, stop it.
6. `rm D`. Set `CACHE_DB_PATH=<tmp>/explicit/cache.db`, after creating `<tmp>/explicit` with mode `0755` and an empty `cache.db` in it with mode `0644`. Start, one call, stop; `stat` the directory and the file.
7. `CACHE_DB_PATH=:memory:`: start, one call, stop; `find <tmp>/home <tmp>/explicit -newer <tmp>/explicit/cache.db`.
8. `CACHE_DB_PATH` unset again, `LOCAL_FILE_ACCESS=full`: start, then `upload_local_file(local_path="D/cache.db", parent_folder_id="{FOLDER_ID}")` (`parent_folder_id` is required; without it the call fails argument validation before the policy check runs).

**Checks**
- 1: `find` lists only `<tmp>/home` itself: nothing created at import.
- 2: `D` is `drwx------`; `cache.db` (and any `-wal`/`-shm`) is `-rw-------`.
- 3: `D` is `drwx------` again.
- 4: `/tmp/mcp_gee_sweet.db` is `-rw-------` and still exists.
- 5: the log has `Cache file not usable (... isn't a directory), falling back to :memory:`; both calls succeed; `<tmp>/elsewhere` stays empty.
- 6: the file is `-rw-------`; its directory is still `drwxr-xr-x`.
- 7: `find` prints nothing; the call succeeds.
- 8: refused with `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`; nothing uploaded.
- Another user's directory or file needs a second uid, so it's unit-tested only (`tests/test_cache_isolation.py::TestPermissions`).

**Cleanup:** `rm -rf <tmp>/home <tmp>/elsewhere <tmp>/explicit`. If step 4 created `/tmp/mcp_gee_sweet.db`, delete it and its `-wal`/`-shm`.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 1 @ 9e6f4d06, Kit) ✅ PASS (step 4 skipped)**
SDK driver from the Kit worktree, macOS, `umask 022`, scratch `HOME` (with `UV_CACHE_DIR` pointed at the real uv cache so `uv` itself writes nothing under it). 1: `find` lists only `<tmp>/home`. 2: `D` `drwx------`, `cache.db` `-rw-------` (no sidecars left after stop). 3: `D` chmod'd to `drwxr-xr-x`, back to `drwx------` after one call. 4: skipped, `/tmp/mcp_gee_sweet.db` already exists, ours, already `-rw-------`; tightening covered by unit tests only this round. 5: log `Cache file not usable (<tmp>/home/Library/Caches/mcp-gee-sweet isn't a directory), falling back to :memory:`; both calls returned the sheet names; `<tmp>/elsewhere` empty. 6: `cache.db` `-rw-------`, `<tmp>/explicit` still `drwxr-xr-x`. 7: call succeeded, `find -newer` printed nothing. 8: first run without `parent_folder_id` failed pydantic validation (step text fixed above); rerun refused with `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`, nothing uploaded. Scratch dirs removed.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 2 @ 18a0e4bc, Kit) ✅ PASS (step 4 skipped)**
Same driver, all 8 steps. 1: nothing created at import. 2: `D` `drwx------`, `cache.db` `-rw-------`. 3: `drwxr-xr-x` tightened back to `drwx------`. 4: skipped, same `/tmp/mcp_gee_sweet.db` (ours, `-rw-------`). 5: `Cache file not usable (... isn't a directory), falling back to :memory:`, and the only `cache opened` line reads `sheet_structure cache opened: :memory:` (round 1 logged the refused path here); both calls succeeded; `<tmp>/elsewhere` empty. 6: file `-rw-------`, directory still `drwxr-xr-x`. 7: `find -newer` empty. 8: refused by the deny-list, nothing uploaded. Outside the case: `check_read` now refuses `/tmp/mcp_gee_sweet.db` and `-wal` (round 1 allowed them), and in `python:3.12-slim-bullseye` (glibc 2.31) both an explicit and the default cache open and write, with the file `-rw-------` and directory `drwx------` (round 1 raised `NotImplementedError`). Scratch dirs removed.

**Result (2026-10-20, GHSA-8jqx fork PR #1 round 4 @ 295b5118, Kit) ✅ PASS (step 4 skipped)**
Rerun after merging `develop` and the GHSA-mpw3 branch in. Same driver, all 8 steps, every check matching round 2. 1: nothing created at import. 2: `D` `drwx------`, `cache.db` `-rw-------`. 3: tightened back to `drwx------`. 4: skipped, same `/tmp/mcp_gee_sweet.db` (ours, `-rw-------`). 5: `not usable ... falling back to :memory:`, `cache opened: :memory:`, both calls succeeded, `<tmp>/elsewhere` empty. 6: file `-rw-------`, directory still `drwxr-xr-x`. 7: `find -newer` empty. 8: refused by the deny-list. Scratch dirs removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 (macOS, umask 022, scratch HOME, stdio servers run with the worktree's venv python `-m mcp_gee_sweet`, SA auth)** — 1: import created nothing under the scratch HOME. 2: `D` (`<home>/Library/Caches/mcp-gee-sweet`) `drwx------`, `cache.db` `-rw-------`. 3: after `chmod 755 D` and one call, `drwx------` again. 4: `/tmp/mcp_gee_sweet.db` didn't exist; created it (ours, 0644), one call → `-rw-------`, still exists (deleted afterwards). 5: `D` replaced by a symlink → log `Cache file not usable (<D> isn't a directory), falling back to :memory:`, both calls succeeded, `<tmp>/elsewhere` empty. 6: explicit `CACHE_DB_PATH` in a 0755 dir with a 0644 file → file `-rw-------`, dir still `drwxr-xr-x`. 7: `CACHE_DB_PATH=:memory:` → call succeeded, `find -newer` printed nothing. 8: `LOCAL_FILE_ACCESS=full`, `upload_local_file(D/cache.db, parent_folder_id=<run folder>)` → `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`. (First attempt crashed in my driver after step 5; the full rerun is what's recorded, with step 4 from the first attempt since the rerun found my own 0600 file.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (scratch HOME, `umask 022`, stdio server via the worktree venv's python, SA in place instead of OAuth)** — 1: `import mcp_gee_sweet.server` with the scratch HOME created nothing under it. 2: `D` (`<home>/Library/Caches/mcp-gee-sweet`) `drwx------`, `cache.db` `-rw-------` (no -wal/-shm left). 3: after `chmod 755 D` and one call, `D` is `drwx------` again. 4: no `/tmp/mcp_gee_sweet.db` existed; created at `0644`, after one call it is `-rw-------` and still exists (then deleted). 5: `D` a symlink to an empty dir → log `Cache file not usable (<D> isn't a directory), falling back to :memory:`; both calls succeeded; target dir still empty. 6: explicit `CACHE_DB_PATH` in a `0755` dir with a `0644` file → file `-rw-------`, dir `drwxr-xr-x`. 7: `CACHE_DB_PATH=:memory:` call succeeded; `find -newer` against a reference file touched just before the run printed nothing (the first attempt used step 6's `cache.db` as reference and listed the `explicit` dir, whose mtime step 6's WAL files had bumped after the reference — a script artifact, rerun clean). 8: `upload_local_file` of `D/cache.db` with `LOCAL_FILE_ACCESS=full` → `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`. The other-user case is unit-tested only, per the case.

**Result (2026-12-20) ✅ PASS (step 4 skipped) — PR #1958 QA round 1 (Sky) @ 1ed5f50c, macOS, `umask 022`, scratch `HOME`, stdio servers run with the worktree venv's python.** Rerun because the file check before each open was rewritten. 1: import created nothing. 2: `D` `drwx------`, `cache.db` `-rw-------`. 3: after `chmod 755 D` and one call, `drwx------` again. 4: skipped, so as not to touch `/tmp/mcp_gee_sweet.db`. 5: `Cache file not usable (<D> isn't a directory), falling back to :memory:`; both calls succeeded, the target directory stayed empty. 6: file `0644` → `-rw-------`, directory still `drwxr-xr-x`, and the empty file was used (1 row cached). 7: call succeeded, nothing added under the scratch home (compared by directory listing, not `find -newer`). 8: refused by the deny list, nothing uploaded.

**Result (2026-12-20) ✅ PASS (step 4 skipped) — PR #1958 QA round 2 (Sky) @ 3aa50fa8, same driver as round 1.** Steps 1–3 and 5–8 gave the same results as round 1, including the deny-list refusal in step 8. Step 4 skipped for the same reason.

**Result (2026-12-20) ✅ PASS (step 4 skipped) — PR #1958 QA round 3 (Sky) @ 4b0a5ba1, same driver as round 1.** Steps 1–3 and 5–8 gave the same results as round 1. Step 4 skipped for the same reason.

---

### TC-I65: the first calls after a long idle don't fail on a stale connection (issue #1052)

**Background:** `thread_http` caches one transport per worker thread, and a thread's pooled keep-alive connection sits unused while the server is idle. Before #1052, the first request on a connection Google had since dropped failed with no retry: `[Errno 54] Connection reset by peer` at once, or `[Errno 60] Operation timed out` after 50–200 s. In a wide `get_multiple_sheet_data` call that showed up as one per-query `error` among otherwise correct results. Now a pooled connection idle longer than `_IDLE_RECONNECT_SECONDS` (wall-clock time, so a laptop's sleep counts) is closed before reuse, a connection that fails is closed rather than left pooled, and a read (GET, HEAD, or a method-override GET) or a token refresh that still hits a dead connection is resent once. Writes are never resent, so step 3 checks that a write after idle succeeds on its first attempt. The mocked unit tests can't show what Google's front end actually does to an idle connection, so this needs a live server and real idle time.

**Setup:** a server that has already made a few calls, so its worker threads hold pooled connections. Before each step, leave it idle (no tool calls at all) for **at least 10 minutes**, the idle time that reproduced the defect in the v0.9.2 pass.

**Action**
1. After the idle wait, call `get_multiple_sheet_data` with 12 single-cell queries: `queries` = `[{"spreadsheet_id": "{SPREADSHEET_ID}", "sheet": "Sales", "range": "A1"}, …]` over `A1`, `B1`, `C1`, `A2`, `B2`, `C2`, `A3`, `B3`, `C3`, `A4`, `B4`, `C4`. Time the call
2. Idle again, then repeat step 1 with 24 queries, one per cell of `A1:D6`
3. Idle again, then `create_folder` with `name: "TC-I65 idle write"` and `parent_folder_id: QA_SCRATCH_FOLDER_ID`
4. Run steps 1–3 on a second server prefix too (both OAuth and service account, if both are available)

**Checks**
- 1, 2: every query returns its cell's data, none has an `error` field, and the call returns in a few seconds (no 50–200 s stall)
- 3: the folder is created on the first call, with no `Connection reset by peer`, `Broken pipe`, or `Operation timed out` error
- 4: the same on the second server

**Cleanup:** `delete_file` each `TC-I65 idle write` folder.

**Result (2026-10-19) ⚠️ PARTIAL — PR #1126 round 1 (Sky) @ 9cc9baa6**
OAuth server (`mcp-gee-sweet-sky`), warmed at 22:12 with a 12-query fan-out, then left idle 10+ min before each step. Step 1 (22:22): 12/12 cells correct, no `error`, returned in under a second. Step 2 (22:33): 24/24 correct, no `error`, under a second. Step 3 (22:44): `create_folder` succeeded on the first call; folder trashed afterwards. The server log has no live `Resending` line, so the idle close alone handled every stale connection. Didn't run: check 4. This lane has no service-account server; the service-account run is left for the release pass.

**Result (2026-10-20) ⚠️ PARTIAL — PR #1126 round 2 (Sky) @ 4e854115**
Re-run after the per-connection rewrite (`_StaleConnectionHttp`), on the OAuth server (`mcp-gee-sweet-sky`). Warmed at 23:28 with a 12-query fan-out, then left idle 10+ min before each step. Step 1 (23:39): 12/12 correct, no `error`, under a second. Step 2 (23:50): 24/24 correct, no `error`, under a second. Step 3 (00:01): `create_folder` succeeded on the first call; folder trashed afterwards. No live `Resending` line in the server log, so the per-connection idle close handled every stale connection. Didn't run: check 4. This lane has no service-account server; the service-account run is left for the release pass.

**Result (2026-10-20) ✅ PASS — v0.9.3 release pass (Aziz) @ b60f0391 (#1052 merged; `http_transport.py` identical at the c90b88d3 release candidate)**
Both main-checkout servers at once: `mcp-gee-sweet-sa` (service account) and `mcp-gee-sweet-oauth` (OAuth), processes started 22:37 after #1052's merge. Warmed at 23:02 with the 12-query fan-out (12/12 each), then no calls to either server for 10.5 min before each step. Step 1 (23:13): 12/12 correct on each, no `error`, 1.8 s and 1.5 s. Step 2 (23:24): 24/24 (`A1:D6`) correct on each, no `error`, 1.9 s and 1.5 s. Step 3 (23:35): `create_folder` in `TEST_FOLDER_ID` succeeded on the first call on each (1.9 s, 1.5 s); both folders trashed afterwards. Check 4 met: the service-account run Sky's lane couldn't do. The shared server log has no `Resending`, `Connection reset`, `Broken pipe` or `timed out` line since the servers started. Stale wording: `QA_SCRATCH_FOLDER_ID` isn't defined in `.env.template` or anywhere else; `TEST_FOLDER_ID` was used.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on `kit` (OAuth) + a throwaway long-lived stdio SA server** — kit: last call 20:38:10 (TC-I67), then no kit calls for 10.5+ min before each step. Step 1 (≈20:48:45): 12/12 cells correct, no `error`, returned in about a second. Step 2 (≈20:59:35, idle since step 1): 24/24 (`A1:D6`) correct, no `error`, about a second. Step 3 (21:10:15, idle since step 2): `create_folder("TC-I65 idle write")` in the run folder succeeded on the first call. Check 4 (second server, service account): one SDK stdio session held open, warmed 20:31:31, idle 630 s between steps: step 1 20:42:02 12/12 in 1.08s, step 2 20:52:33 24/24 in 1.08s, step 3 21:03:05 `create_folder("TC-I65 idle write (SA)")` OK in 1.12s; its log has 0 `Resending`/`Connection reset`/`Broken pipe`/`timed out`. The shared `/tmp` log has 0 such lines dated 2026-11-08 after 20:36. (An earlier kit step-1 attempt at 20:36:05 came 9m57s after the warm-up, under 10 min, so the clock restarted; it also returned 12/12.) Both folders trashed with the run folder. `QA_SCRATCH_FOLDER_ID` → run folder (stale name, as noted at v0.9.3).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M on one long-lived throwaway stdio SA server (`CACHE_DB_PATH=:memory:`, so every read went to Google)** — Warmed with 3 calls, then 10.5 min with no calls before each step. 1 (16:13): 12 single-cell queries on the shard copy's Sales, 12 results, 0 `error` fields, 1.27 s. 2 (16:23): 24 queries over `A1:D6`, 0 `error`, 1.47 s. 3 (16:34): `create_folder("TC-I65 idle write")` in the run folder succeeded first try, 1.54 s, no reset/broken-pipe/timeout. Didn't run: step 4's OAuth server (this shard is SA only; the SA server is the one run here).

**Result (2026-12-05) ✅ PASS (combined) — ankylosaurus release pass, shard P OAuth leg (check 4) + shard M SA leg** — One long-lived stdio OAuth server from the worktree (token in place, `CACHE_DB_PATH=:memory:` so every read went to Google), warmed with 3 calls at 19:56:41 (local), then no calls to it for 630 s before each step. 1 (20:07:11): 12 single-cell queries on the shard copy's Sales, all 12 correct (Product/Q1/Q2, Widget 100/120, Gadget 200/180, Donut 50/60), 0 `error`, 2.76 s. 2 (20:17:44): 24 queries over `A1:D6`, 24 results, 0 `error`, 3.6 s. 3 (20:28:17): `create_folder("TC-I65 idle write (OAuth)")` in the run folder succeeded first try, 1.84 s. Log and stderr: 0 `Resending`/`Connection reset`/`Broken pipe`/`timed out`. With shard M's SA run (steps 1–3 clean), check 4 is met.

### TC-I66: dev and stable releases both publish through `publish.yml`, with no PyPI provenance warning (issue #1124)

**Background:** PyPI flags a release whose trusted-publisher workflow differs from the previous release's with a "Change of provenance" warning on its page. Dev builds came from `publish-dev.yml` and stable releases from `release.yml`, and a dev build always precedes a stable release, so v0.9.2's page carried the warning. PyPI compares against the previous *upload*, not the previous stable release: v0.9.1's page carries the warning although v0.9.0 and v0.9.1 both came from `release.yml`, because a `publish-dev.yml` dev build came between them. #1124 merges both tracks into `.github/workflows/publish.yml`. The first upload through `publish.yml` follows a `publish-dev.yml` build, so it's expected to carry the warning once; that's the transition, not a failure. No MCP tool or unit test reaches a GitHub Actions run or PyPI's attestation record, so this is a manual check after merge and after the next stable release.

**Setup**
- PyPI has a trusted publisher registered for `publish.yml` in this repo (the maintainer step on #1124).
- For checks 1–2: a push to `develop` touching `src/**`, `tests/**`, `pyproject.toml`, or `uv.lock` has landed since #1124 merged.
- For checks 3–5: a stable GitHub Release has been published since #1124 merged, **and** at least one dev build published through `publish.yml` before it (checks 1–2 passed first). Merging #1124 alone publishes nothing, since it touches no `src/**`. If the release's predecessor upload is still a `publish-dev.yml` build, check 5 fails while the workflow is behaving correctly: record SKIP for check 5, not FAIL.

**Action**
1. `gh run list --workflow=publish.yml --event push --limit 1`, then `gh run view <run-id>`. Note the published `X.Y.Z.devN` version from the build log or `pip index versions mcp-gee-sweet --pre`.
2. Read the dev wheel's provenance: `curl -s https://pypi.org/pypi/mcp-gee-sweet/<version>/json` for the `.whl` filename in `urls[]`, then `curl -s "https://pypi.org/integrity/mcp-gee-sweet/<version>/<filename>/provenance"`.
3. `gh run list --workflow=publish.yml --event release --limit 1`, then `gh run view <run-id>`.
4. Repeat step 2 for the stable version's wheel.
5. Open `https://pypi.org/project/mcp-gee-sweet/<stable version>/`.

**Checks**
- 1, 3: the run completed with `success`; its jobs are `Run tests`, `Build distribution`, and `Upload to PyPI`, and `Upload to PyPI` ran.
- 2, 4: every `attestation_bundles[].publisher` is `{"kind": "GitHub", "repository": "khuisman/mcp-gee-sweet", "workflow": "publish.yml", ...}`. `release.yml` or `publish-dev.yml` there means the upload didn't go through the new file.
- 5: the release page shows no "Change of provenance" warning.

**Re-run cadence:** once after the first qualifying `develop` push following #1124's merge (checks 1–2), and once at the first stable release after that (checks 3–5). After that, only if `publish.yml` is renamed or split.

**Result (2026-10-20) ✅ PASS (checks 1–2) — v0.9.3 release pass (Aziz) @ c90b88d3**
Check 1: the two `publish.yml` push runs after #1124's merge, 39553304435 (746136d4, the GHSA-mpw3 merge) and 39553920594 (c90b88d3, the GHSA-8jqx merge), both concluded `success`, with jobs `Run tests`, `Build distribution` and `Upload to PyPI`, all `success`. Check 2: the wheels for `0.9.3.dev34` and `0.9.3.dev35` each carry one attestation bundle whose publisher is `{"kind": "GitHub", "repository": "khuisman/mcp-gee-sweet", "workflow": "publish.yml", "environment": null}`. So PyPI's last upload before the stable 0.9.3 comes through `publish.yml`. Checks 3–5 run after 0.9.3 is published.

**Result (2026-10-20) ✅ PASS (checks 3–5) — v0.9.3 stable release (Aziz) @ b5e2810b**
Check 3: `publish.yml` run 39557996212, event `release`, on b5e2810b, concluded `success`, with `Run tests`, `Build distribution` and `Upload to PyPI` all `success`. Check 4: the `mcp_gee_sweet-0.9.3-py3-none-any.whl` provenance has one attestation bundle, publisher `{"kind": "GitHub", "repository": "khuisman/mcp-gee-sweet", "workflow": "publish.yml", "environment": null}`; the uploads just before it were `0.9.3.dev34` and `dev35`, both through `publish.yml`. Check 5 (Playwright, since `curl` gets PyPI's "Client Challenge" page): the 0.9.3 page's Provenance section reads "Full provenance — All 2 files in this release have provenance metadata", with no "Change of provenance" banner. Control: the 0.9.2 page, loaded the same way, still shows the "Change of provenance" banner.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S6** — After the release: checks 3–5 need the ornithomimus GitHub Release's `publish.yml` run and its PyPI page; checks 1–2 passed at 0.9.3 and only re-run if `publish.yml` changes. Deferred to Aziz post-release.

**Result (2026-12-05) ⏭️ SKIP — post-release, deferred to Aziz** — needs the ankylosaurus GitHub Release's `publish.yml` run and its PyPI attestation.

### TC-I67: uploads over 100 MB complete, and a request that gets no answer fails with a readable message (issue #1129)

**Background:** `thread_http` built each per-thread transport as a bare `httplib2.Http()`, unlike the `build_http()` that `build()` gives the services' own transports. That left out two settings. First, there was no socket timeout, so a pooled connection that died silently (no RST or FIN) blocked a request until the OS gave up: 50–200 s, or a 30-minute hang seen live in the TC-MD301 run. Now each socket operation is bounded by `HTTP_TIMEOUT_SECONDS` (default 60, googleapiclient's own default). A timed-out read is resent once on a new connection; a timed-out write isn't resent, and its error says it may have landed. Second, 308 was still treated as a redirect. Drive answers each non-final chunk of a resumable upload with "308 Resume Incomplete" and no `Location`, so any upload larger than googleapiclient's 100 MB chunk failed with `Redirected but the response is missing a Location: header.` (reproduced live before the fix). Unit tests cover both against local sockets; this case checks the real Drive upload path and the configured server. Steps 3–5 need a server started with its own env, as `docs/qa/run.md` §"Running server-startup and CLI cases in a scoped lane pass" describes.

**Setup:** a 150 MB file of random bytes, e.g. `head -c 157286400 /dev/urandom > /tmp/tc-i67-150mb.bin`. The steps say `/tmp`; a lane uses its own scratch directory instead.

**Action**
1. `upload_local_file(local_path="/tmp/tc-i67-150mb.bin", parent_folder_id="{TEST_FOLDER_ID}", skip_if_exists=false)`
2. `get_file_metadata(file_id=<the id from step 1>)`
3. Start a server with `HTTP_TIMEOUT_SECONDS=abc` and `CACHE_DB_PATH=:memory:` (so the call can't be answered from cache), and call `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`
4. Start a server with `HTTP_TIMEOUT_SECONDS=0.001` and `CACHE_DB_PATH=:memory:`, and call `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`
5. On the same server as step 4, call `create_folder(name="TC-I67 timeout write", parent_folder_id="{TEST_FOLDER_ID}")`
6. Start a server with `HTTP_TIMEOUT_SECONDS=inf` and `CACHE_DB_PATH=:memory:`, and call `list_sheets(spreadsheet_id="{SPREADSHEET_ID}")`

**Checks**
- 1: the upload succeeds, with no `RedirectMissingLocation` or "missing a Location" error
- 2: `size` is `157286400`
- 3: the server log has one warning, `Ignoring HTTP_TIMEOUT_SECONDS='abc': not a positive number; using 60`, and `list_sheets` returns the sheet list
- 4: the call fails within a few seconds, not minutes, and the error starts `Google API request timed out:`. It says the connection layer resent the read once on a new connection, and names `HTTP_TIMEOUT_SECONDS`
- 5: the error starts `Google API request timed out:` and says it was a write the connection layer didn't resend, which may still have been applied. It doesn't say it was resent
- 6: the server log has one warning, `HTTP_TIMEOUT_SECONDS='inf' is over the 86400 s maximum; using 86400`, and `list_sheets` returns the sheet list, with no `OverflowError`

**Cleanup:** `delete_file` the step 1 upload, and any `TC-I67 timeout write` folder in `{TEST_FOLDER_ID}` (step 5 can time out before or after Drive creates it). Delete `/tmp/tc-i67-150mb.bin`.


**Result (2026-10-24) ✅ PASS — PR #1198 round 1 (Sky) @ e9719f2b**
Step 1: `upload_local_file` of a 157286400-byte random file into `{TEST_FOLDER_ID}` (Shared Drive, OAuth) succeeded, with no `RedirectMissingLocation`. Step 2: `size` `157286400`, `md5_checksum` matches the local file. Step 3 (stdio server, `HTTP_TIMEOUT_SECONDS=abc`, `CACHE_DB_PATH=:memory:`): one warning `Ignoring HTTP_TIMEOUT_SECONDS='abc': not a positive number; using 60`, and `list_sheets` returned `Sales | Notes & Misc | Empty`. Step 4 (`0.001`): `list_sheets` failed in 0.42 s with `Google API request timed out: no data from Google for 0.001 s. This was a read, so it was retried once on a new connection, which also failed. If Google needs longer to answer this request, raise HTTP_TIMEOUT_SECONDS.` Step 5: `create_folder` failed in 0.05 s with the write wording (`This was a write, so it wasn't retried, and Google may still have applied it ...`), and nothing about a retry. Cleanup: no `TC-I67 timeout write` folder in `{TEST_FOLDER_ID}`, since the connect timed out before the write was sent. Upload trashed. Off-case probe: `HTTP_TIMEOUT_SECONDS=inf` logs no warning, and every tool call then fails with a bare `Error executing tool list_sheets` (`OverflowError: timestamp out of range for platform time_t` from `sock.settimeout`). Sent back on the PR, not a TC-I67 check.

**Result (2026-10-24) ✅ PASS — PR #1198 round 2 (Sky) @ 4324571d**
Step 1: a fresh 157286400-byte upload into `{TEST_FOLDER_ID}` succeeded (OAuth, Shared Drive, after `/mcp reconnect`). Step 2: `size` `157286400`, md5 matches the local file. Step 3: warning `Ignoring HTTP_TIMEOUT_SECONDS='abc': not a positive number; using 60`, and `list_sheets` returned `Sales | Notes & Misc | Empty` (the first attempt got a transient Sheets `503 The service is currently unavailable` after 51 s, and the rerun passed). Step 4: failed in 0.42 s with `... This was a read, so the connection layer resent it once on a new connection, which also failed. ...`. Step 5: failed in 0.05 s with `... This was a write, so the connection layer didn't resend it, and Google may still have applied it ...`. Step 6: warning `HTTP_TIMEOUT_SECONDS='inf' is over the 86400 s maximum; using 86400`, and `list_sheets` returned the sheet list with no `OverflowError`. An extra `1e10` probe behaved the same. Cleanup: no `TC-I67 timeout write` folder; upload trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on `kit` (steps 1–2) + throwaway stdio SA servers (steps 3–6)** — 1: `upload_local_file` of a 157286400-byte random file (scratch dir) into the run folder succeeded (`fileId` 1rox1HrI…), no RedirectMissingLocation. 2: `size` `157286400`, `md5_checksum` matches the local file. 3: `HTTP_TIMEOUT_SECONDS=abc`, `CACHE_DB_PATH=:memory:`: one `Ignoring HTTP_TIMEOUT_SECONDS='abc': not a positive number; using 60`, `list_sheets` returned the sheets. 4: `0.001`: failed in 0.46s, `Google API request timed out: no data from Google for 0.001 s. This was a read, so the connection layer resent it once on a new connection, which also failed. If Google needs longer to answer this request, raise HTTP_TIMEOUT_SECONDS.` 5: `create_folder` failed in 0.03s, `... This was a write, so the connection layer didn't resend it, and Google may still have applied it ...`, no resend claim. 6: `inf`: one `HTTP_TIMEOUT_SECONDS='inf' is over the 86400 s maximum; using 86400`, `list_sheets` returned the sheets, 0 `OverflowError`. Cleanup: local file deleted; Drive upload trashed with the run folder (see end).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on throwaway stdio SA servers (run folder instead of TEST_FOLDER_ID, shard copy instead of the fixture)** — 1: `upload_local_file` of a 157286400-byte random file from the scratch dir succeeded in 75 s, no Location error. 2: `size` `157286400`, `md5_checksum` equals the local file's. 3: `HTTP_TIMEOUT_SECONDS=abc` → one `Ignoring HTTP_TIMEOUT_SECONDS='abc': not a positive number; using 60` in the log; `list_sheets` → Sales / Notes & Misc / Empty. 4: `0.001` → failed in 0.49 s: `Google API request timed out: no data from Google for 0.001 s. This was a read, so the connection layer resent it once on a new connection, which also failed. If Google needs longer to answer this request, raise HTTP_TIMEOUT_SECONDS.` 5: `... This was a write, so the connection layer didn't resend it, and Google may still have applied it: check the result before repeating it. ...` 6: `inf` → one `HTTP_TIMEOUT_SECONDS='inf' is over the 86400 s maximum; using 86400`; `list_sheets` returned the sheets, no OverflowError. Local file deleted.

### TC-I68: the MCP Bundle installs, offers OAuth consent, and reuses its token after a restart (issue #1036)

**Background:** `scripts/build_mcpb.py` builds `mcp-gee-sweet-<version>.mcpb` from `manifest.json` (MCPB manifest v0.4, `uv` server type). The bundle ships the source and `uv.lock`, staged from files committed at `HEAD` only (an uncommitted edit is left out of the bundle, so commit before building), with the version stamped from `server.json` or the release tag, and the host runs `uv run --frozen --no-dev python -m mcp_gee_sweet`. It's OAuth only: the install dialog asks for the OAuth client file (`CREDENTIALS_PATH`), and the token lives at `${HOME}/.mcp-gee-sweet-token.json`, outside the extension directory. With no token, the stdio server starts degraded and its first tool call offers the consent link (#873). Unit tests and the `MCP Bundle` workflow cover the manifest, the file allowlist, and a uv install of the built bundle. Two things only a person can check: completing consent in a browser (steps 2–4), and a real Claude Desktop install (steps 5–7). `scripts/qa_launch_mcpb.py` runs the bundle's `mcp_config` the way a host does, with `${HOME}` pointed at a scratch directory, so steps 2–4 never touch a real token.

**Setup**
- This slot's OAuth client JSON (the file its server's `CREDENTIALS_PATH` names). Below, `<client.json>`.
- An empty scratch directory, `<scratch>`, e.g. under `$CLAUDE_JOB_DIR/tmp`. It must not hold `.mcp-gee-sweet-token.json` yet.
- For steps 5–7: macOS with Claude Desktop, and no `mcp-gee-sweet` extension installed. Back up `~/.mcp-gee-sweet-token.json` if one exists, and move it aside.

**Action**
1. `uv run python scripts/build_mcpb.py --smoke`, then `unzip -l dist/mcp-gee-sweet-<version>.mcpb`
2. `uv run python scripts/qa_launch_mcpb.py dist/mcp-gee-sweet-<version>.mcpb --credentials <client.json> --home <scratch> --wait-for-consent`. Open the printed `accounts.google.com` link in a browser and approve it before the deadline in the message.
3. `ls -l <scratch>/.mcp-gee-sweet-token.json`
4. Repeat step 2's command with the same `--home`, without `--wait-for-consent`.
5. Open `dist/mcp-gee-sweet-<version>.mcpb` in Claude Desktop (double-click, or drag it onto Settings → Customize). Pick `<client.json>` for **OAuth client file**, leave **Enabled tools**, **Local file access**, **Local file folder** and **Gmail sending** as they are, and save. The extension stays **Disabled** after that: turn it on from its page under Settings → Customize.
6. In a new chat, ask Claude to call `list_calendars`. Open the consent link from the result, approve it, and ask again.
7. Quit and reopen Claude Desktop, then ask Claude to call `list_calendars` once more.

**Checks**
- 1: `mcpb pack` reports `Manifest schema validation passes!`, and the build ends with `smoke: bundle installs and imports as mcp-gee-sweet <version>` and the bundle's path. `unzip -l` lists `manifest.json`, `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, `icon.png` and `src/mcp_gee_sweet/...` only: no `credentials.json`, `token.json`, `service_account.json`, `.env`, `.venv/` or `tests/`
- 2: `env` shows `AUTH_METHOD` `oauth`, `TOKEN_PATH` `<scratch>/.mcp-gee-sweet-token.json` and `ENABLED_TOOLS` empty; `server:` and the tool count print (the `default` group plus `search_tools`, `run_read_tool` and `run_tool`, the view this script's `mcp` client gets); `token file before the call: False`; the first call's error contains the consent link; after approval, `token file written, mode 0o600`, and a `retry N` line (at most 3) has `is_error=False` with the calendar list
- 3: the file exists, mode `-rw-------`
- 4: `token file before the call: True`, and the first call has `is_error=False`, with no consent link
- 5: Claude Desktop installs the extension, shows its name, version and icon, asks for the OAuth client file before enabling it, shows **Local file access** filled with `full`, **Local file folder** with a folder picker and **Gmail sending** filled with `confirm`, and lists the server's tools
- 6: the first result carries a Google consent link; after approval the second call returns the calendar list, and `~/.mcp-gee-sweet-token.json` exists with mode `-rw-------`
- 7: the call returns the calendar list with no consent link

**Cleanup:** delete `<scratch>`. After steps 5–7, uninstall the extension in Claude Desktop, delete `~/.mcp-gee-sweet-token.json`, and restore the backup from Setup. Revoke the test grants at https://myaccount.google.com/permissions if you don't keep them.

**Re-run cadence:** steps 1–4 whenever `manifest.json`, `scripts/build_mcpb.py` or the server's OAuth startup changes. Steps 5–7 once before the first release that attaches the bundle, and again when `manifest.json`'s `server` or `user_config` changes.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1255 round 1 (Kit) @ 2454722f**
Steps 1–4 PASS; steps 5–7 SKIP (need a person with Claude Desktop on macOS; owed before the first release that attaches the bundle). Step 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.5`; `unzip -l` lists 53 files: `LICENSE`, `README.md`, `icon.png`, `manifest.json`, `pyproject.toml`, `uv.lock` and `src/mcp_gee_sweet/*.py` only (`.mcpbignore` dropped `.mcpbignore` itself and `src/mcp_gee_sweet/.env.template`). Step 2: `env` shows `AUTH_METHOD` `oauth`, `TOKEN_PATH` under the scratch home, `ENABLED_TOOLS` empty; uv built the bundle on CPython 3.15.1; `server: Google Spreadsheet` (empty `server_info.version`: `server.py` never passes one, pre-existing), `tools: 143`, `token file before the call: False`, consent link in the first error; approved in this slot's browser, then `token file written, mode 0o600` and the retried `list_spreadsheets` returned the fixture spreadsheet with `is_error=False`. Step 3: `-rw-------`. Step 4: `token file before the call: True`, `is_error=False`, no consent link. Run under an agent, step 2 printed nothing past the uv install with stdout redirected to a file (block-buffered), so the link never appeared; `python -u` worked around it (sent back). Cleanup: scratch home deleted; the grant is this slot's own OAuth client, so it was kept.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1255 round 2 (Kit) @ c16fcacd**
Steps 1–4 PASS; steps 5–7 SKIP (need a person with Claude Desktop on macOS; owed before the first release that attaches the bundle). Step 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.5` (stamped from `server.json`), 53 files, same list as round 1. Extra: `--version v9.8.7` with an uncommitted `README.md` edit warned `building from HEAD; these uncommitted changes aren't in the bundle: M README.md`, stamped `version` and `UV_DYNAMIC_VERSIONING_BYPASS` `9.8.7`, smoke reported `9.8.7`, and the bundled `README.md` had no trace of the edit. Step 2, run with stdout redirected to a file and no `python -u`: the `env:` block and consent link appeared in the file as printed; `tools: 143`, `token file before the call: False`; after approval `token file written, mode 0o600` and `retry 1 of list_spreadsheets: is_error=False` with the fixture spreadsheet. Step 3: `-rw-------`. Step 4: `token file before the call: True`, `is_error=False`, no consent link. Cleanup: scratch home deleted; the grant is this slot's own OAuth client, so it was kept.

**Result (2026-11-07) ⚠️ PARTIAL — release plan task 3.2 (Aziz, @ fe87132c)**
Steps 5–7 ran in person; step 1 re-run; steps 2–4 not re-run. Steps 2–4's cadence is due, since #1365 changed `manifest.json`, but that change was only the `enabled_tools` description, and step 6 exercised consent through a real host. Step 1 @ fe87132c: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.5`, 56 files, none of the forbidden ones. Step 5, Claude Desktop 4.23118.0 on macOS: the install page showed the name, icon and description, and asked for the OAuth client file before it could be enabled; the Settings page lists the tools under Tool permissions (Read-only tools 44 at the top). Didn't run: the version check. The Settings page shows no version, and a low-disk notice covered the corner of the install page where one could be; the installed `manifest.json` says 0.9.5. The extension stayed **Disabled** after Configure until it was turned on, and it's under Settings → Customize; step 5 now says both. Step 6, on the Chat tab, as `{QA}`: the first result carried the Google consent link, its client ID matching `<client.json>`; after approval the next call returned the fixture spreadsheet, and `~/.mcp-gee-sweet-token.json` was `-rw-------`. Step 7: after quitting and reopening, the call returned the same spreadsheet with no consent link. Cleanup: extension uninstalled, token deleted (no earlier token existed).

**Result (2026-11-07) ⚠️ PARTIAL — PR #1395 QA round 1 (Rio, @ 9a1b46b7)**
Step 1 only; steps 2–7 didn't run here, and the release pass settles this case. `smoke: bundle installs and imports as mcp-gee-sweet 0.9.5`, 56 files. Outside `src/mcp_gee_sweet/` the bundle holds only `LICENSE`, `README.md`, `icon.png`, `manifest.json`, `pyproject.toml` and `uv.lock`, and none of the forbidden files. `git diff` confirms #1365's `manifest.json` change was only the `enabled_tools` description.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6** — Step 1 only (built with `--out` into the scratch dir, so nothing written to the worktree's `dist/`; `git status` unchanged): `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.5`, 56 files; outside `src/mcp_gee_sweet/` only `LICENSE`, `README.md`, `icon.png`, `manifest.json`, `pyproject.toml`, `uv.lock`; 0 `credentials.json`/`token.json`/`service_account.json`/`.env`/`.venv/`/`tests/`. Didn't run: steps 2–4 (`qa_launch_mcpb.py --wait-for-consent` needs the consent approved in a browser; no browser on this shard) and 5–7 (Claude Desktop, in person). Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M** — Step 1 only, built with `--out` into the scratch dir (nothing written to the worktree; `git status` unchanged): `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.6`; outside `src/mcp_gee_sweet/` only `LICENSE`, `README.md`, `icon.png`, `manifest.json`, `pyproject.toml`, `uv.lock`; no `credentials.json`/`token.json`/`service_account.json`/`.env`/`.venv/`/`tests/`. Didn't run: steps 2–4 (need a browser OAuth consent) and 5–7 (Claude Desktop install) — deferred to Aziz.

---

### TC-I69: `ENABLED_TOOLS=all` registers every tool, and an unset value warns once per server (issue #1363)

**Superseded for an unset value by TC-I71 (issue #1364):** unset now loads the `default` group and logs no `smaller default tool set` line, so step 1's and step 5's checks no longer apply. Steps 2–4, 6 and 7 still do.

**Background:** `all` was read as a tool name, so the server started with no tools and no error. An upcoming release shrinks the default when `ENABLED_TOOLS` is unset, so this release warns at startup. Under SSE the lifespan runs once per connection, so a warning placed there would repeat.

**Setup**
- `ENABLED_TOOLS` unset, `DEBUG_LEVEL` unset. A scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.
- An `mcp` SDK `stdio_client` + `ClientSession` script that runs `initialize` then `list_tools`, prints the tool count, and writes the server's stderr to a file.

**Action**
1. Start `uv run mcp-gee-sweet` through the SDK client, with `ENABLED_TOOLS` unset.
2. Same, with `ENABLED_TOOLS=all`.
3. Same, with `--include-tools all,get_sheet_data`.
4. Same, with `ENABLED_TOOLS=get_sheet_data,list_sheets`.
5. Start `uv run mcp-gee-sweet --transport sse` with `ENABLED_TOOLS` unset, stderr to a file, connect two SDK SSE clients one after the other, then stop the server.
6. `ENABLED_TOOLS=all TOKEN_PATH=<scratch>/t.json uv run mcp-gee-sweet auth --no-browser`: kill it once the URL is printed.
7. From `<scratch>`, run the README's Claude Code stdio snippet with this checkout's path and scratch credential paths, then `claude mcp get mcp-gee-sweet`.

**Checks**
- 1: the full tool count. stderr has `An upcoming release loads a smaller default tool set when ENABLED_TOOLS is unset. To keep every tool, set ENABLED_TOOLS=all.` exactly once
- 2 and 3: every tool (the `all` count in `docs/configuration.md`'s group table), and no such line
- 4: 5 tools (the two named plus `search_tools`, `run_read_tool` and `run_tool`, #1750), and no such line
- 5: the line appears exactly once across both connections
- 6: the `Scopes :` line includes `gmail.modify`, and no such line
- 7: the add succeeds, and `claude mcp get` shows a stdio server with `ENABLED_TOOLS=all`

**Cleanup:** from `<scratch>`, `claude mcp remove mcp-gee-sweet -s local` (without `-s`, it refuses when a user-scope server has the same name), then delete `<scratch>`.

**Result (2026-11-03) ⚠️ PARTIAL — PR #1365 round 1 (Kit) @ ccf8d6e8**
All seven steps met their checks. Probes outside the steps found defects (below), so this isn't a PASS. Run with `DEBUG_LEVEL` and `LOG_FILE` set empty in the environment, since this slot's `.env` sets both. Step 1: 143 tools, the line once. Steps 2 and 3: 143, no line. Step 4: 2, no line. Step 5: 134 tools on each of two connections (`LOCAL_FILE_ACCESS` defaults to `off` under SSE, so nine local-only tools are absent), the line once. Step 6: `Scopes` includes `gmail.modify`, no line. Step 7: added, `claude mcp get` shows `Connected`, stdio, `ENABLED_TOOLS=all`. Probes, stdio unless noted: `ENABLED_TOOLS=ALL` 0 tools, no line; a misspelled name alone 0 tools, no line; `--include-tools=all` 143 with the line; `--include-tools=get_sheet_data` 143 with the line (the filter is ignored); `auth --no-browser --include-tools=get_sheet_data` still requests `gmail.modify`, while the space-separated form doesn't; `LOCAL_FILE_ACCESS=off` with `all,sync_folder` 134 and no "not registering local-only tools" line, while `sync_folder,get_sheet_data` logs it; `uv run uvicorn mcp_gee_sweet.server:app` with `ENABLED_TOOLS` unset 143 tools, no line. Empty value and `" , "`: 143 with the line, as the PR intends.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S6 (SDK stdio/SSE drivers, `DEBUG_LEVEL`/`LOG_FILE` set empty)** — 1: unset → 143 tools, stderr has `An upcoming release loads a smaller default tool set when ENABLED_TOOLS is unset. To keep every tool, set ENABLED_TOOLS=all.` exactly once. 2: `ENABLED_TOOLS=all` → 143, no line. 3: `--include-tools all,get_sheet_data` → 143, no line. 4: `get_sheet_data,list_sheets` → 2, no line. 5: SSE, unset, two SDK connections one after another → the line once in the server's output (134 tools each; local-only off under SSE). 6: `ENABLED_TOOLS=all ... auth --no-browser` → `Scopes` includes `gmail.modify`, no line. Didn't run: step 7 (`claude mcp add` from a scratch dir writes `~/.claude.json`, a config file this shard may not edit). Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M (SDK stdio, SA in place, `DEBUG_LEVEL`/`LOG_FILE` empty)** — Steps 1 and 5 superseded (TC-I71). 2: `ENABLED_TOOLS=all` → 156 tools (154 + 2 aliases), no smaller-default line. 3: `--include-tools all,get_sheet_data` → 156, no line. 4: `get_sheet_data,list_sheets` → 5 tools (the 2 + search_tools/run_read_tool/run_tool), no line. 6: `auth --no-browser` (dummy client JSON, scratch TOKEN_PATH) → `Scopes` includes `gmail.modify`, URL printed, no line. Didn't run: step 7 (`claude mcp add` writes Claude Code MCP config, which this pass doesn't edit). Stale wording: check 4's "2 tools" (now 5 since #1750).

**Result (2026-12-19) ⚠️ PARTIAL — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — 2 and 3: 132 tools, the `all` count. 4: 5 tools. None logs the `smaller default` line. 6: Scopes include `gmail.modify`. Not run: step 7 (it edits Claude Code's MCP config). Steps 1 and 5 are superseded by TC-I71.

---

### TC-I70: `--include-tools=<value>` filters like the space form, and a tool named beside `all` still gets the local-only warning (issue #1363)

**Background:** PR #1365 QA round 1. The `=` form was ignored, so a filter failed open and `auth` asked for every scope. `all` also hid the `LOCAL_FILE_ACCESS=off` warning for a tool named beside it.

**Setup**
- `ENABLED_TOOLS` unset, `DEBUG_LEVEL` unset. The same SDK client script as TC-I69, and a scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.

**Action**
1. Start `uv run mcp-gee-sweet --include-tools=get_sheet_data` through the SDK client.
2. Same, with `--include-tools=all`.
3. Same, with `LOCAL_FILE_ACCESS=off` and `ENABLED_TOOLS=all,sync_folder`.
4. Same, with `LOCAL_FILE_ACCESS=off` and `ENABLED_TOOLS=all`.
5. `TOKEN_PATH=<scratch>/t.json uv run mcp-gee-sweet auth --no-browser --include-tools=get_sheet_data`: kill it once the URL is printed.
6. `TOKEN_PATH=<scratch>/t.json uv run mcp-gee-sweet auth --no-browser --include get_sheet_data`

**Checks**
- 1: 4 tools (`get_sheet_data` plus `search_tools`, `run_read_tool` and `run_tool`, #1750), and no `smaller default tool set` line
- 2: the full tool count, and no `smaller default tool set` line
- 3: `<all>` − `<local-files>` tools, the two groups' counts in `docs/configuration.md`'s group table, and stderr has `not registering local-only tools named in ENABLED_TOOLS: sync_folder` naming only that tool
- 4: the same count as step 3, and no `not registering local-only tools` line
- 5: the `Scopes :` line has no `gmail.modify`
- 6: exits 2 with an `unrecognized arguments` error, and prints no URL

**Cleanup:** delete `<scratch>`.

**Result (2026-11-03) ✅ PASS — PR #1365 round 2 (Kit) @ f0083ff5**
All six steps met their checks, with `DEBUG_LEVEL` and `LOG_FILE` set empty as in TC-I69. Step 1: 1 tool, no smaller-default line. Step 2: 143, no line. Step 3: 134, `not registering local-only tools named in ENABLED_TOOLS: sync_folder`. Step 4: 134, no such line. Step 5: `Scopes` has no `gmail.modify`. Step 6: exit 2, `unrecognized arguments: --include get_sheet_data`, no URL. TC-I69 steps 1–4 repeated with the same results as round 1. Probes: `--include-tools=` falls through to `ENABLED_TOOLS` (1 tool) or, with none, 143 with the line; `--include-tools=list_sheets` beats `ENABLED_TOOLS=get_sheet_data`; `off` with `--include-tools=all,sync_folder` warns; `off` with two local-only names and a normal one lists just the two; `off` unset logs no local-only line.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S6 on throwaway stdio SA servers + dummy OAuth client for the CLI steps** — `DEBUG_LEVEL`/`LOG_FILE` set empty. 1: `--include-tools=get_sheet_data` → 1 tool, no smaller-default line. 2: `--include-tools=all` → 143, no line. 3: `LOCAL_FILE_ACCESS=off`, `ENABLED_TOOLS=all,sync_folder` → 134, `... not registering local-only tools named in ENABLED_TOOLS: sync_folder` (only that tool). 4: `off` + `all` → 134, no local-only line. 5: `auth --no-browser --include-tools=get_sheet_data` → `Scopes` has the 4 base scopes, no `gmail.modify`. 6: `auth --no-browser --include get_sheet_data` → exit 2, `unrecognized arguments: --include get_sheet_data`, no URL.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio, SA in place; dummy OAuth client for the CLI steps)** — 1: `--include-tools=get_sheet_data` → get_sheet_data + the three search tools (4), no smaller-default line. 2: `--include-tools=all` → 156, no line. 3: off + `all,sync_folder` → 147 (145 + 2 aliases), `LOCAL_FILE_ACCESS=off: not registering local-only tools named in ENABLED_TOOLS: sync_folder` (only that tool). 4: off + `all` → 147, no such line. 5: `auth --no-browser --include-tools=get_sheet_data` → Scopes without `gmail.modify`. 6: `--include get_sheet_data` → exit 2, `unrecognized arguments: --include get_sheet_data`, no URL. Stale wording: checks 1/3/4's counts (1 → 4 since #1750; 134 → 147).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — 1: 4 tools. 2: 132. 3: 123 (132 − 9), with the warning naming only `sync_folder`. 4: 123, no warning. 5: no `gmail.modify`. 6: exit 2, `unrecognized arguments`, no URL.

---

### TC-I71: unset `ENABLED_TOOLS` loads the `default` group, groups combine with names, and an unknown entry warns (issue #1364)

**Background:** Every install registered all 143 tools, over several clients' caps. `ENABLED_TOOLS` now takes tool names and group names (`default`, `all`, `sheets`, `drive`, `docs`, `calendar`, `gmail`, `cache`, `local-files`, `comments`) and registers their union, and unset or empty means `default`. PR #1365's review found `ENABLED_TOOLS=ALL` and a misspelled name each started a server with 0 tools and no warning.

**Setup**
- `ENABLED_TOOLS` unset, and `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. A scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.
- An `mcp` SDK `stdio_client` + `ClientSession` script that runs `initialize`, `list_tools` and `read_resource("server://auth-status")`. It prints the tool count, whether `list_messages` and `add_file_comment` are listed, `initialize`'s `instructions`, and auth-status's `tool_selection`, and writes the server's stderr to a file.

**Action**
1. Start `uv run mcp-gee-sweet` through the SDK client with `ENABLED_TOOLS` unset. Call `search_files` with `query="zz-1364-no-such-file"`, `max_results=1`, then `list_calendars` and `list_labels`, both with no arguments, on an OAuth server (`list_labels` is OAuth-only).
2. Same, with `ENABLED_TOOLS=all`. Then again with `LOCAL_FILE_ACCESS=off` added.
3. Same, with `ENABLED_TOOLS=docs,list_events`.
4. Same, with `ENABLED_TOOLS=ALL`.
5. Same, with `ENABLED_TOOLS=get_sheet_dta,comments`.
6. Same, with `LOCAL_FILE_ACCESS=off` and `ENABLED_TOOLS=local-files,get_sheet_data`.
7. Same, with `LOCAL_FILE_ACCESS=off` and `ENABLED_TOOLS=drive`.
8. `ENABLED_TOOLS=docs,list_events TOKEN_PATH=<scratch>/t.json uv run mcp-gee-sweet auth --no-browser`: kill it once the URL is printed. Then the same with `ENABLED_TOOLS` unset.

**Checks**
- 1: `<default>` tools, where `<default>` is `default`'s count in `docs/configuration.md`'s group table, `<total>` the tool count in that section's opening sentence ("of the `<total>` tools"), and `<aliases>` the `all` count in the table minus `<total>` (the deprecated aliases `all` also registers; 2 from #663, 0 since #1621 removed them). `list_messages`, `list_labels` and `list_calendars` listed, `add_file_comment` not (`add_doc_comment` before #663; 38 before PR 2 of #1364 added `list_labels` and `list_calendars`, so the 2026-11-14 results below say 38). `instructions` starts `Tools: this server loads <default> of <total> tools (the default tool group).` and names `ENABLED_TOOLS` and the other groups. `tool_selection` is `{"entries": ["default"], "configured": false, "registered_tools": <default>, "deprecated_aliases": [], "deprecated_tools": []}` (`deprecated_tools` added by #1209, after the first 2026-11-14 result below). stderr has `Registered <default> of <total> tools from the default tool group (ENABLED_TOOLS is unset). Set ENABLED_TOOLS=all to register every tool.` exactly once, and no `smaller default tool set` line. `search_files` returns a list, not an error. `list_calendars` returns a list that includes the primary calendar, and `list_labels` returns a list holding the user-defined labels as well as `INBOX`, each with its `id`: the IDs `list_events`' `calendar_id` and `modify_labels` need, so `default` alone can reach a secondary calendar and a custom label
- 2: `<total>` + `<aliases>` tools. With `<aliases>` 0 (since #1621), `instructions` is `Tools: every tool is loaded (<total>), because ENABLED_TOOLS includes all.` and the startup line ends `from ENABLED_TOOLS=all.`, with no `plus` clause; with `<aliases>` above 0, both carry `plus <aliases> deprecated aliases` (as between #663 and #1621, in the results below). Repeated with `LOCAL_FILE_ACCESS=off`: `<total>` − 9 + `<aliases>` tools (the nine local-only tools left out), and `instructions` is `Tools: this server loads <total − 9> of <total> tools. ENABLED_TOOLS includes all, and the local-file policy (LOCAL_FILE_ACCESS) leaves out the rest.` (with `, plus <aliases> deprecated aliases` before the first period when `<aliases>` is above 0).
- 3: `docs`'s count in the group table plus 1 (every Docs tool plus `list_events`), `list_messages` and `add_file_comment` not listed: the comment tools are in `drive` since #663 (the results below, from before it, have 35 tools with `add_doc_comment` listed). `tool_selection.entries` is `["docs", "list_events"]`. No `ENABLED_TOOLS: ignoring` line
- 4: 0 tools, and stderr has `ENABLED_TOOLS: ignoring ALL, which names no tool or tool group. Names are case-sensitive; see docs/tools.md for tool names.` The server still starts
- 5: 6 tools (`list_file_comments`, `add_file_comment`, `reply_to_comment`, `get_file_comment`, `update_comment`, `delete_comment`), no deprecated alias, and the `ignoring` line names `get_sheet_dta` only (3 tools before #663, 4 before #664, 7 until #1621 removed `resolve_doc_comment`)
- 6: 1 tool (`get_sheet_data`), and stderr has `not registering local-only tools named in ENABLED_TOOLS:` followed by all nine local-only tools. `instructions` starts `Tools: this server loads 1 of <total> tools (1 individually named tool).` and doesn't claim the `local-files` group, which registered nothing (PR #1501 QA round 1)
- 7: `drive`'s count in the group table minus its six local-only tools (32 before #663 moved the comment tools into `drive`), and no `not registering local-only tools` line
- 8: with `docs,list_events`, the `Scopes :` line has no `gmail.modify`. Unset, it has `gmail.modify`, since `default` includes Gmail tools
- Since #1750, every step but 2 also lists the three tool-search tools (`search_tools`, `run_read_tool`, `run_tool`), so each count above is 3 more (step 4: 3 tools, step 6: 4), `instructions` ends `Tools not listed here can be found with \`search_tools\`.`, the startup line ends `The <n> hidden tools are reachable through search_tools, run_read_tool and run_tool (TOOL_SEARCH=off turns them off).`, and `tool_selection` also has `"tool_search": "auto"`, `"tool_search_registered": true` and `"hidden_tools": <total> − its registered_tools`. Step 2 lists none, with `"tool_search_registered": false`, `"hidden_tools": 0`. Results before #1750 have none of these. TC-I74 covers the tools themselves
- Since #1751, step 1's unset server registers every tool and lists per client. The SDK script's client sends `clientInfo.name` `mcp`, which isn't on the lazy-loading list, so it still lists `default` plus the three (the counts above hold), but: `instructions` is `Tools: which tools are listed depends on the client and on ENABLED_TOOLS. ...` with no count; the startup line starts `ENABLED_TOOLS is unset, so the tool set is chosen per client:`; `tool_selection.registered_tools` is `<total>` (every tool registered; its per-connection view is #1753's), `hidden_tools` is `<total>` − `<default>` (hidden from the default view), and `per_client_views` is `{"lazy_loading_clients": ["claude-code"], "every_tool": <total>, "default": <default + 3>}`; and stderr has `Client 'mcp' isn't on the lazy-loading list: listing the default tool group (<default + 3> tools).` once. Step 8's unset scopes are unchanged. TC-I75 covers the per-client lists

**Cleanup:** delete `<scratch>`.

**Result (2026-11-14) ✅ PASS — PR #1501 round 1 (Sky), fresh stdio servers from `44978cd` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 38 tools, `list_messages` listed, `add_doc_comment` not; `instructions` `Tools: this server loads the default tool group, out of 143. ...` naming the other groups; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 38}`; one `Registered 38 of 143 tools from the default tool group (ENABLED_TOOLS is unset). Set ENABLED_TOOLS=all to register every tool.` line, no smaller-default line; `search_files` returned `[]`. 2: 143, `Tools: every tool is loaded (143), because ENABLED_TOOLS includes all.`, line ends `from ENABLED_TOOLS=all.` 3: 35, `add_doc_comment` listed, `list_messages` not, entries `["docs", "list_events"]`, no `ignoring` line. 4: 0 tools, the `ignoring ALL` line, server started. 5: the 3 comment tools, `ignoring get_sheet_dta` only. 6: `get_sheet_data` only, the local-only line names all nine. 7: 32, no local-only line. 8: `docs,list_events` → `Scopes` has the 4 base scopes, no `gmail.modify`; unset → adds `gmail.modify`. Probes outside the steps: the `instructions` line overstates what's loaded. With `LOCAL_FILE_ACCESS=off`+`all` it says `every tool is loaded (143)` while 134 are registered; with `off`+`local-files` it says `loads the local-files tool group` with 0 registered (step 6 claims the group too); `default,get_sheet_data` says `plus 1 individually named tool` though that adds nothing. Sent back on the PR.

**Result (2026-11-14) ✅ PASS — PR #1501 round 2 (Sky), fresh stdio servers from `ec8c1c6` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 38 tools, `list_messages` listed, `add_doc_comment` not; `instructions` `Tools: this server loads 38 of 143 tools (the default tool group). ...` naming the other groups; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 38, "deprecated_aliases": []}`; one `Registered 38 of 143 tools from the default tool group (ENABLED_TOOLS is unset). Set ENABLED_TOOLS=all to register every tool.` line; `search_files` returned `[]`. 2: 143, `Tools: every tool is loaded (143), because ENABLED_TOOLS includes all.`, line ends `from ENABLED_TOOLS=all.`; with `LOCAL_FILE_ACCESS=off`: 134, `Tools: this server loads 134 of 143 tools. ENABLED_TOOLS includes all, and the local-file policy (LOCAL_FILE_ACCESS) leaves out the rest.` 3: 35, `(the docs tool group plus 1 individually named tool)`, no `ignoring` line. 4: 0 tools, the `ignoring ALL` line, server started. 5: the 3 comment tools, `(the comments tool group)`, `ignoring get_sheet_dta` only. 6: `get_sheet_data` only, `loads 1 of 143 tools (1 individually named tool).`, no `local-files` claim, the local-only line names all nine. 7: 32, `(the drive tool group)`, no local-only line. 8: `docs,list_events` → 4 base scopes, no `gmail.modify`; unset → adds `gmail.modify`. Round 1's probes: `off`+`local-files` → `loads 0 of 143 tools.` with no group named; `default,get_sheet_data` → `(the default tool group)` only; new probe `LOCAL_FILE_ACCESS=full`+`local-files,sync_folder,list_sheets` → 10, `(the local-files tool group plus 1 individually named tool)`, so `sync_folder` isn't counted twice.

**Result (2026-11-14) ✅ PASS — PR #1507 round 1 (Sky), steps 1 and 2 only (the checks #1209 touched), fresh stdio servers from `9b932ff` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 38 tools, `list_messages` listed, `add_doc_comment` not; `instructions` `Tools: this server loads 38 of 143 tools (the default tool group). ...`; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 38, "deprecated_aliases": [], "deprecated_tools": []}`; one `Registered 38 of 143 tools ...` line, no smaller-default line, no deprecation line; `search_files` returned `[]`. 2: 143, `Tools: every tool is loaded (143), because ENABLED_TOOLS includes all.`, `tool_selection.deprecated_tools` `[]`, line ends `from ENABLED_TOOLS=all.` Steps 3–8 are unchanged by #1209 and weren't re-run. No tool uses `deprecated_tool` or `renamed_params` yet, so neither has a live path.

**Result (2026-11-14) ✅ PASS — PR #1507 round 2 (Sky), steps 1–3 (`tool()` changed again in the fix), fresh stdio servers from `f42b2d6` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 38 tools, `list_messages` listed, `add_doc_comment` not; `instructions` `Tools: this server loads 38 of 143 tools (the default tool group). ...`; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 38, "deprecated_aliases": [], "deprecated_tools": []}`; one `Registered 38 of 143 tools ...` line; `search_files` returned `[]`. 2: 143, `Tools: every tool is loaded (143), because ENABLED_TOOLS includes all.`, line ends `from ENABLED_TOOLS=all.` 3: 35, `add_doc_comment` listed, `list_messages` not, `(the docs tool group plus 1 individually named tool)`, entries `["docs", "list_events"]`, no `ignoring` line, so marking the unselected tools' raw functions changed nothing. Steps 4–8 unchanged by #1209, not re-run.

**Result (2026-11-14) ✅ PASS — PR #1510 round 1 (Sky), steps 1–3 (the checks `default`'s new membership touches), fresh stdio servers from `4c35df9` through an `mcp` SDK `ClientSession`, OAuth, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 40 tools, `list_messages`, `list_labels` and `list_calendars` listed, `add_doc_comment` not; `instructions` `Tools: this server loads 40 of 143 tools (the default tool group). To add more, set ENABLED_TOOLS ...` naming the other groups; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 40, "deprecated_aliases": [], "deprecated_tools": []}`; one `Registered 40 of 143 tools from the default tool group (ENABLED_TOOLS is unset). ...` line, no `smaller default tool set` line; `search_files` returned `[]`; `list_calendars` returned the primary calendar plus two secondary ones (the QA fixture calendar among them), each with its `id`; `list_labels` returned the system labels (`INBOX` included) and the user label `mcp-qa-fixture` (`Label_1`), each with its `id`. 2: 143, `Tools: every tool is loaded (143), because ENABLED_TOOLS includes all.`, line ends `from ENABLED_TOOLS=all.` 3: 35, `add_doc_comment` listed, `list_messages`, `list_labels` and `list_calendars` not, `(the docs tool group plus 1 individually named tool)`, entries `["docs", "list_events"]`, no `ignoring` line. Steps 4–8 unchanged by this PR (no selection, policy or scope code changed; `default` already held Gmail tools), not re-run.

**Result (2026-11-20) ✅ PASS — PR #1563 round 1 (Kit), steps 2, 3, 5 and 7 (the checks #663 changed), fresh stdio servers from `07e02d0` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — Group table: `all` 153, `drive` 42, `docs` 34, `comments` 4; `<total>` 151, `<aliases>` 2. 2: 153 tools, `list_doc_comments` and `add_doc_comment` among them; `instructions` `Tools: every tool is loaded (151, plus 2 deprecated aliases), because ENABLED_TOOLS includes all.`; `tool_selection.deprecated_aliases` `["add_doc_comment", "list_doc_comments"]`, `resolve_doc_comment` in `deprecated_tools`; the line ends `plus 2 deprecated aliases from ENABLED_TOOLS=all.` With `LOCAL_FILE_ACCESS=off`: 144 tools, `Tools: this server loads 142 of 151 tools, plus 2 deprecated aliases. ENABLED_TOOLS includes all, and the local-file policy (LOCAL_FILE_ACCESS) leaves out the rest.` 3: 35 tools (34 + 1), no comment tool and no `list_messages`, entries `["docs", "list_events"]`, no `ignoring` line. 5: 4 tools (`list_file_comments`, `add_file_comment`, `reply_to_comment`, `resolve_doc_comment`), `deprecated_aliases` `[]`, `ignoring get_sheet_dta` only. 7: 36 tools (42 − 6), the comment tools included, no local-only line. Steps 1, 4, 6 and 8 not re-run: `default`, the unknown-entry warning, the local-only warning and scopes aren't changed by #663. Step 3 shows a `docs` selection now loads no comment tool, with nothing logged; sent back to put that under the CHANGELOG's Breaking change.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M (SDK stdio as client `mcp`, SA in place, `DEBUG_LEVEL`/`LOG_FILE` empty; table: default 37, all 156, total 154, aliases 2, docs 34, drive 45)** — 1: 40 tools listed (37 + 3), `list_messages`/`list_labels`/`list_calendars` listed, `add_file_comment` not; instructions `Tools: which tools are listed depends on the client and on ENABLED_TOOLS. ...`; startup `ENABLED_TOOLS is unset, so the tool set is chosen per client: every tool (154 of 154) ... the default tool group for any other (40 listed). ...` and `Client 'mcp' isn't on the lazy-loading list: listing the default tool group (40 tools).` once; tool_selection `registered_tools` 154, `hidden_tools` 117, `per_client_views` `{"lazy_loading_clients": ["claude-code"], "every_tool": 154, "default": 40}`, `tool_search_registered: true`; `search_files` → `{"files": [], "exhaustive": true}`; `list_calendars` → empty list (SA). 2: 156, instructions `Tools: every tool is loaded (154, plus 2 deprecated aliases), because ENABLED_TOOLS includes all.`, startup `... plus 2 deprecated aliases from ENABLED_TOOLS=all.`, no search tools; with off: 147 and `Tools: this server loads 145 of 154 tools, plus 2 deprecated aliases. ENABLED_TOOLS includes all, and the local-file policy (LOCAL_FILE_ACCESS) leaves out the rest.` 3: 38 (35 + 3), no `list_messages`/`add_file_comment`, entries `["docs","list_events"]`, no ignoring line. 4: `ALL` → 3 tools, `ENABLED_TOOLS: ignoring ALL, which names no tool or tool group. Names are case-sensitive; see docs/tools.md for tool names.`, started. 5: the 7 comment tools + 3, no alias, ignoring line names `get_sheet_dta` only. 6: 4 tools, `not registering local-only tools named in ENABLED_TOOLS:` + all nine, instructions `Tools: this server loads 1 of 154 tools (1 individually named tool). ...` (no local-files claim). 7: 42 (39 + 3), no not-registering line. 8: `docs,list_events` Scopes without `gmail.modify`; unset with it. Didn't run: step 1's OAuth-only checks (`list_labels` result, primary calendar in `list_calendars`).

**Result (2026-12-05) ✅ PASS (combined) — ankylosaurus release pass, shard P OAuth leg of step 1 + shard M (all other steps)** — Step 1 on a stdio OAuth server (worktree token in place, `ENABLED_TOOLS` unset, client `mcp`): 40 tools, `list_messages`/`list_labels`/`list_calendars`/`search_tools` listed, `add_file_comment` not; per-client instructions; `tool_selection` registered 154, hidden 117, `per_client_views` `{"lazy_loading_clients": ["claude-code"], "every_tool": 154, "default": 40}`; stderr `Client 'mcp' isn't on the lazy-loading list: listing the default tool group (40 tools).`; `search_files` → `{"files": [], "exhaustive": true}`; `list_calendars` → 3 calendars including the primary (`primary: true`, `access_role: owner`) and the QA calendar, each with its `id`; `list_labels` → system labels including `INBOX`, plus the user label `Label_1` (`mcp-qa-fixture`, `type: "user"`), each with `id`. That completes the two checks shard M couldn't run.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio (client `mcp`), `DEBUG_LEVEL`/`LOG_FILE` empty. 1 (unset): 40 tools (`default` 37 + the three), `list_messages`/`list_labels`/`list_calendars` listed, `add_file_comment` not; per-client `instructions`; `tool_selection` `{"entries": ["default"], "configured": false, "registered_tools": 126, "deprecated_aliases": [], "deprecated_tools": [], "tool_search": "auto", "tool_search_registered": true, "hidden_tools": 89, "per_client_views": {"lazy_loading_clients": ["claude-code"], "every_tool": 126, "default": 40}}`; stderr `ENABLED_TOOLS is unset, so the tool set is chosen per client: ...` and `Client 'mcp' isn't on the lazy-loading list: listing the default tool group (40 tools).` once each. `search_files` → `{"files": [], "exhaustive": true}`; `list_calendars` includes the primary; `list_labels` 15 labels with `id`, user label `Label_1` and `INBOX` among them. 2: `all` 126, `instructions` `Tools: every tool is loaded (126), because ENABLED_TOOLS includes all.`, startup line ends `from ENABLED_TOOLS=all.` (no `plus` clause); with `LOCAL_FILE_ACCESS=off` 117 and `Tools: this server loads 117 of 126 tools. ENABLED_TOOLS includes all, and the local-file policy (LOCAL_FILE_ACCESS) leaves out the rest.` 3: 29 (25 + `list_events` + 3), `list_messages`/`add_file_comment` not listed, entries `["docs", "list_events"]`, no `ignoring`. 4: 3 tools, `ENABLED_TOOLS: ignoring ALL, which names no tool or tool group. ...`. 5: 9 (the six comment tools + 3, no `resolve_doc_comment`, no alias), `ignoring get_sheet_dta` only. 6: 4 (`get_sheet_data` + 3), `not registering local-only tools named in ENABLED_TOOLS:` with all nine, `instructions` `... loads 1 of 126 tools (1 individually named tool).` 7: 34 (37 − 6 + 3), no `not registering` line. 8: `docs,list_events` scopes are the 4 base scopes; unset adds `gmail.modify`.

---

### TC-I72: `ENABLED_TOOLS=sheets` can create, find, import and share a spreadsheet, and `drive` keeps those tools (issue #1511)

**Background:** A tool's service group comes from its module, so the five spreadsheet tools under `tools/drive/` (`create_spreadsheet`, `list_spreadsheets`, `search_spreadsheets`, `import_csv_to_sheet`, `share_spreadsheet`) were in `drive` only. `ENABLED_TOOLS=sheets` could edit a spreadsheet but not create, find or share one. They now declare `groups=("sheets",)` and are in both groups.

**Setup**
- `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. `LOCAL_FILE_ACCESS` unset (stdio defaults to `full`). A scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`, holding `<scratch>/qa.csv` with the two lines `a,b` and `1,2`.
- The TC-I71 `mcp` SDK `stdio_client` + `ClientSession` script, extended to print the sorted tool names and call tools by name.
- The QA folder ID (`DRIVE_FOLDER_ID` from the slot's `.env`), `<folder>`.

**Action**
1. Start `uv run mcp-gee-sweet` through the SDK client with `ENABLED_TOOLS=sheets`. List the tools.
2. On that server: `create_spreadsheet(title="zz-1511-sheets-group", folder_id="<folder>")`, then `search_files(query="zz-1511-sheets-group", max_results=5)`, then `search_files(folder_id="<folder>", mime_type="application/vnd.google-apps.spreadsheet", max_results=50)`, then `import_csv_to_sheet(local_path="<scratch>/qa.csv", title="zz-1511-import", folder_id="<folder>", sheet_name="Sheet1")`, then `share_file(file_id=<step 2's id>, permissions=[], send_notification=false)`, then `get_sheet_data(spreadsheet_id=<the import's id>, sheet="Sheet1")`.
3. Same server start with `ENABLED_TOOLS=drive`. List the tools.
4. Same server start with `ENABLED_TOOLS=sheets` and `LOCAL_FILE_ACCESS=off`. List the tools.

**Checks**
- Every count below leaves out `search_tools`, `run_read_tool` and `run_tool`, which each of these servers also lists (#1750)
- 1: `<sheets>` tools, where `<sheets>`, `<drive>` and `<total>` are the `sheets`, `drive` and `all` counts in `docs/configuration.md`'s group table, including `create_spreadsheet`, `import_csv_to_sheet`, `search_files` and `share_file` (since #1621 removed `list_spreadsheets`, `search_spreadsheets` and `share_spreadsheet`, `search_files` and `share_file` are how `sheets` finds and shares a spreadsheet), plus `get_sheet_data` and `update_cells`. No Docs, Gmail or Calendar tool, and no other Drive tool (`list_files`, `upload_local_file` not listed). `instructions` starts `Tools: this server loads <sheets> of <total> tools (the sheets tool group).` No `ENABLED_TOOLS: ignoring` line
- 2: each call returns its normal result, not an unknown-tool error: the create returns a spreadsheet ID, both `search_files` calls' `files` include `zz-1511-sheets-group`, the import returns a spreadsheet ID, the share with no permissions returns `{"successes": [], "failures": []}`, and `get_sheet_data` returns the rows `a,b` and `1,2`
- 3: `<drive>` tools, still including the four tools above, and `list_files`
- 4: `<sheets>` − 1 tools: `import_csv_to_sheet` isn't listed, and stderr has no `not registering local-only tools` line, since it was asked for only through a service group

**Cleanup:** `delete_file` both spreadsheets created in step 2 (on an `ENABLED_TOOLS=all` server, or the slot's own MCP server). Delete `<scratch>`.

**Result (2026-11-15) ✅ PASS — PR #1523 round 1 (Sky), steps 1–4, fresh stdio servers from `a972191` through an `mcp` SDK `ClientSession`, OAuth (waterfall), `DEBUG_LEVEL`/`LOG_FILE` set empty, QA folder on the Shared Drive** — 1: 41 tools, all five spreadsheet tools plus `get_sheet_data` and `update_cells` listed, no `list_files`, `share_file`, `upload_local_file`, Docs, Gmail or Calendar tool; `instructions` `Tools: this server loads 41 of 143 tools (the sheets tool group). ...`; stderr `Registered 41 of 143 tools from ENABLED_TOOLS=sheets. ...`, no `ignoring` line. 2: the create returned a spreadsheet ID, the search and the folder listing both included `zz-1511-sheets-group`, the import returned an ID with `rows_written: 2`, the share returned `{"successes": [], "failures": []}`, and `get_sheet_data(sheet="Sheet1")` returned `[["a","b"],["1","2"]]`; no call errored. 3: 38 tools, all five plus `list_files`. 4: 40 tools, `import_csv_to_sheet` not listed, no `not registering local-only tools` line. Step 2 first said `sheet=<its sheet name>`, which the import result does not carry; made prescriptive (`sheet_name="Sheet1"` / `sheet="Sheet1"`) this round. Cleanup: every `zz-1511` spreadsheet trashed (a script re-run left three extra copies, all trashed), scratch deleted.

**Result (2026-11-16) ✅ PASS — PR #1523 round 2 (Sky), steps 1, 3 and 4 (the fix changed the `groups=` error text, docstrings, the generator and tests, not registration), fresh stdio servers from `d0a194b` through an `mcp` SDK `ClientSession`, `DEBUG_LEVEL`/`LOG_FILE` set empty** — 1: 41 tools, `Registered 41 of 143 tools from ENABLED_TOOLS=sheets. ...`. 3: 38 tools. 4: 40 tools, no `not registering local-only tools` line. Step 2 not re-run: no tool body changed since round 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio, SA in place, run folder as `<folder>`)** — 1: 50 tools (47 + 3); all five spreadsheet tools, `get_sheet_data`, `update_cells` listed; no `list_files`, `upload_local_file`, Docs, Gmail or Calendar tool; instructions `Tools: this server loads 47 of 154 tools (the sheets tool group). ...`; no ignoring line. 2: create → spreadsheetId; `search_spreadsheets` and `list_spreadsheets(folder_id)` both include `zz-1511-sheets-group`; import → spreadsheetId, `rows_written: 2`; `share_spreadsheet(recipients=[])` → `{"successes": [], "failures": []}`; `get_sheet_data` → `[["a","b"],["1","2"]]` (the share and read ran on a second fresh `sheets` server). 3: `drive` → 48 (45 + 3), includes the five and `list_files`. 4: sheets + off → 49 (46 + 3), `import_csv_to_sheet` absent, no not-registering line. Stale wording: check 1 says `share_file` isn't listed, but it's declared `groups=("sheets",)` (the replacement for the deprecated `share_spreadsheet`, #665) and the table's 47 counts it.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, worktree code, `<folder>` = `DRIVE_FOLDER_ID`. 1: `sheets` 32 + the three = 35, including `create_spreadsheet`, `import_csv_to_sheet`, `search_files`, `share_file`, `get_sheet_data`, `update_cells`; no Docs/Gmail/Calendar tool, no `list_files`/`upload_local_file`; `instructions` `Tools: this server loads 32 of 126 tools (the sheets tool group).`; no `ignoring` line. 2: `create_spreadsheet` returned an ID; `search_files(query=...)` and `search_files(folder_id=..., mime_type=spreadsheet)` both returned `zz-1511-sheets-group`; `import_csv_to_sheet` returned an ID (`rows_written: 2`); `share_file(permissions=[], send_notification=false)` → `{"successes": [], "failures": []}`; `get_sheet_data` → `[["a","b"],["1","2"]]`. 3: `drive` 37 + 3 = 40, the four tools and `list_files` among them. 4: `sheets` + `LOCAL_FILE_ACCESS=off`: 31 + 3, no `import_csv_to_sheet`, no `not registering` line. Cleanup: both spreadsheets deleted permanently.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Counts without the three search tools: `sheets` 32, `drive` 37, `sheets` with local files off 31 and no `import_csv_to_sheet`, with no warning line. Every step 2 call returned its normal result. Both spreadsheets trashed.


---

### TC-I73: every tool description fits Claude Code's 4,096-character cut, and every read-prefixed tool is read-only (issue #1358)

**Background:** Claude Code truncates a tool description past 4,096 characters when it loads it up front, so the tail never reached the model. `sync_folder`'s was about 16,000, and `create_doc`, `create_paragraph_bullets`, `update_doc_from_file`, `insert_local_images` and `write_doc_content` were also over. The full `sync_folder` rules moved to `docs/sync-folder.md`. ChatGPT treats a tool without `readOnlyHint: true` as a write.

**Setup**
- `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. `LOCAL_FILE_ACCESS` unset (stdio defaults to `full`).
- The TC-I71 `mcp` SDK `stdio_client` + `ClientSession` script, extended to print each tool's name, `len(description)` and `annotations.readOnlyHint`.

**Action**
1. Start `uv run mcp-gee-sweet` through the SDK client with `ENABLED_TOOLS=all`. List the tools.
2. On the slot's own MCP server: `get_doc_theme` from the client's tool list (no call needed). (`get_doc_named_styles` was checked here too until #1621 removed it.)

**Checks**
- 1: no tool's `description` is longer than 4,096 characters. `sync_folder`'s description ends its first section with `Full rules: https://khuisman.github.io/mcp-gee-sweet/latest/sync-folder/`, and `mkdocs.yml`'s `nav` lists `sync-folder.md`. Under a `dry_run`, the description says a refused name is an `unsafe_name` action, and `write_doc_content`/`update_doc_from_file` name `allow_no_backup` only for copy-blocking sharing settings and the item-creation limit. Every tool whose name starts with `get_`, `list_`, `search_` or `find_` has `readOnlyHint: true`
- 2: it shows `readOnlyHint: true`

**Cleanup:** none.

**Result (2026-12-01) ✅ PASS — PR #1709 round 1 (Kit), fresh stdio server from `e5c5291c` through an `mcp` SDK `ClientSession`, `ENABLED_TOOLS=all`, `DEBUG_LEVEL`/`LOG_FILE` set empty, `LOCAL_FILE_ACCESS` unset** — 1: 156 tools, none over 4,096 characters; longest `update_doc_from_file` 3,888, then `write_doc_content` 3,859, `sync_folder` 3,843, `insert_local_images` 3,829, `create_doc` 3,796. No `get_`/`list_`/`search_`/`find_` tool without `read_only_hint` true. `sync_folder`'s first section ends `Full\nrules: docs/sync-folder.md.` (a line break between the two words, before `Args:`), and `docs/sync-folder.md` exists. 2: Claude Code's own tool list (ToolSearch on `mcp-gee-sweet-kit` after the reconnect) shows descriptions but not annotations, so the hint was read from step 1's SDK `list_tools` instead, which serves the same code: `get_doc_theme` and `get_doc_named_styles` both `read_only_hint: True`. Step 1's script reads `annotations.read_only_hint` (the SDK's attribute name), not `readOnlyHint`, which raises `AttributeError`.

**Result (2026-12-01) ✅ PASS — PR #1709 round 2 (Kit), fresh stdio server from `90d69053` through an `mcp` SDK `ClientSession`, `ENABLED_TOOLS=all`, `DEBUG_LEVEL`/`LOG_FILE` set empty, `LOCAL_FILE_ACCESS` unset** — 1: 156 tools, none over 4,096 characters; longest `update_doc_from_file` 3,986, `write_doc_content` 3,957, `sync_folder` 3,922. No read-prefixed tool without `read_only_hint` true. `sync_folder`'s first section ends `(an 'unsafe_name' action under dry_run). Full rules:\nhttps://khuisman.github.io/mcp-gee-sweet/latest/sync-folder/`; `mkdocs.yml`'s `nav` lists `sync-folder.md`, and `mkdocs build` writes `sync-folder/index.html` with no warning naming it. Both write tools name `allow_no_backup` only for copy-blocking sharing settings and the item-creation limit, in a sentence of its own. 2: `get_doc_theme` and `get_doc_named_styles` `read_only_hint: True` (read through step 1's SDK `list_tools`, as in round 1). The `latest/sync-folder/` URL returns 404 until the next release's docs deploy moves `latest` (`docs.yml`); the same release ships this description.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio, `ENABLED_TOOLS=all`, 156 tools)** — 1: longest description 4,068 (`insert_local_images`), none over 4,096; `sync_folder`'s description has `Full rules: https://khuisman.github.io/mcp-gee-sweet/latest/sync-folder/` and the `unsafe_name` dry_run note; `mkdocs.yml` lists `sync-folder.md`; `write_doc_content`/`update_doc_from_file` name `allow_no_backup`; all 44 `get_`/`list_`/`search_`/`find_` tools have `readOnlyHint: true`. 2: `get_doc_theme` and `get_doc_named_styles` `readOnlyHint: true` (read from the throwaway server's list, not the slot's MCP server). Not separately checked: that `allow_no_backup` is named *only* for the two listed reasons (the lines read "Replace the content even when Drive refuses the backup").

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, `ENABLED_TOOLS=all`: 126 tools, longest descriptions `sync_folder` 4,089, `insert_local_images` 4,068, `create_doc` 4,058; none over 4,096. `sync_folder`'s first section ends `Full rules:` + `https://khuisman.github.io/mcp-gee-sweet/latest/sync-folder/` (a line break between the two), and names `unsafe_name` as the `dry_run` action; `mkdocs.yml` nav has `sync-folder.md`. `write_doc_content`/`update_doc_from_file` name `allow_no_backup` only for sharing settings that block copying and the item-creation limit. Every `get_`/`list_`/`search_`/`find_` tool has `readOnlyHint: true`. 2: `get_doc_theme` shows `readOnlyHint: true` (read from the same PR-head server's tool list, which the slot's server also runs).

### TC-I74: `search_tools`, `run_read_tool` and `run_tool` find and run the tools `ENABLED_TOOLS` hides (issue #1750)

**Background:** A tool outside `ENABLED_TOOLS` wasn't registered, so the model had no way to reach it, and the only fix was a config change and a restart. Whenever a tool is hidden, the server now also registers `search_tools` (keyword search over the hidden tools, with each one's schema and availability), `run_read_tool` (runs a hidden read-only tool, refuses any other) and `run_tool` (runs any hidden tool, annotated destructive). `TOOL_SEARCH=off` turns them off. `default` lost `get_event` and `list_drafts` (39 → 37) so `default` plus the three stays at 40.

**Setup**
- `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. `TOOL_SEARCH` unset. An OAuth token whose scopes include `gmail.modify` (the slot's usual one). A scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.
- The TC-I71 `mcp` SDK `stdio_client` + `ClientSession` script, extended to call a tool by name with JSON arguments and print the `CallToolResult`'s `isError`, text content and `structuredContent`, and to print each listed tool's `annotations`.

**Action**
1. Start `uv run mcp-gee-sweet` through the SDK client with `ENABLED_TOOLS=docs`. List the tools.
2. On that server: `create_doc` with `title="zz-1750-tool-search"`, `content="hello"`, `folder_id=<the QA folder>`. Note its `docId` as `<doc>`.
3. `search_tools` with `query="revisions"`.
4. `run_read_tool` with `name="list_revisions"`, `arguments={"file_id": "<doc>"}`.
5. `run_read_tool` with `name="rename_file"`, `arguments={"file_id": "<doc>", "new_name": "zz-1750-renamed"}`.
6. `run_tool` with `name="rename_file"`, `arguments={"file_id": "<doc>", "new_name": "zz-1750-renamed"}`, then `run_read_tool` with `name="get_file_metadata"`, `arguments={"file_id": "<doc>"}`.
7. `run_read_tool` with `name="list_revisions"`, `arguments={"file_id": "<doc>", "bogus": 1}`, then with `arguments={}`.
8. `search_tools` with `query="send message"`, `group="gmail"`. Then `run_read_tool` with `name="list_messages"`, `arguments={}`.
9. `run_read_tool` with `name="create_doc"`, `arguments={"title": "x"}`. (Until #1621 this step also ran the renamed `list_doc_comments` through `run_tool`; with `tool_groups.RENAMED_TOOLS` empty there's no renamed name to call, and the unit tests in `tests/test_tool_search.py` cover that path.)
10. Restart with `ENABLED_TOOLS=docs` and `LOCAL_FILE_ACCESS=off`. `search_tools` with `query="sync folder"`, then `run_tool` with `name="sync_folder"`, `arguments={"local_path": "<scratch>", "folder_id": "<the QA folder>", "dry_run": true}`.
11. Restart with `ENABLED_TOOLS=docs` and `TOOL_SEARCH=off`; then with `ENABLED_TOOLS=all` and `TOOL_SEARCH` unset; then with `ENABLED_TOOLS` unset. List the tools each time.
12. Restart with `ENABLED_TOOLS=docs,list_file_comments` and `LOCAL_FILE_ACCESS=full`. `search_tools` with `query="download"`. `run_read_tool` with `name="download_file"`, `arguments={"file_id": "<doc>", "local_path": "<scratch>", "export_format": "txt"}`, then list `<scratch>`. `run_tool` with `name="search_tools"`, `arguments={}`, then with `name="list_file_comments"`, `arguments={"file_id": "<doc>"}`. `search_tools` with `query="get the revisions of a doc"`, then with `query="move a file to a folder"`.
13. Restart with `ENABLED_TOOLS=docs` and `TOOL_SEARCH=OFF`, then with `TOOL_SEARCH=no`. List the tools each time, and read stderr.

**Checks**
- 1: `docs`'s count in `docs/configuration.md`'s group table plus 3. `search_tools` and `run_read_tool` have `readOnlyHint: true`; `run_tool` has `destructiveHint: true` and no `readOnlyHint: true`. `instructions` ends `Tools not listed here can be found with \`search_tools\`.` stderr's `Registered ...` line ends `(TOOL_SEARCH=off turns them off).`
- 3: `tools` includes `list_revisions` with `availability: "ready"`, `run_with: "run_read_tool"`, `annotations.readOnlyHint: true`, and an `input_schema` whose `required` is `["file_id"]`. At most 5 entries, none of them a tool step 1 listed
- 4: not `isError`; the revisions list, at least one entry, the same shape `list_revisions` returns registered
- 5: `isError`, text names `run_tool` and says `rename_file` isn't marked read-only. The Doc's name is unchanged (step 6's metadata read confirms it changed only there)
- 6: the rename succeeds; `get_file_metadata` shows `name` `zz-1750-renamed`. A client that confirms destructive tools asks before `run_tool` (note whether it did, for the issue's live checks)
- 7: both `isError`, text starts `Invalid arguments for list_revisions`: the first names `bogus` with `Extra inputs are not permitted`, the second `file_id` with `Field required`
- 8: `send_message` is listed with `availability: "not_enabled"` and an `availability_detail` saying to add `gmail` to `ENABLED_TOOLS` and restart. The `list_messages` call is `isError`, text `list_messages can't run on this server.` followed by the same detail, returned at once
- 9: the `create_doc` call is `isError` with `create_doc is already one of this server's tools: call it directly.`
- 10: no `sync_folder` (or any of the nine local-only tools) in the search results. The run is `isError` with text saying `sync_folder` only works on files on the server's machine and naming `LOCAL_FILE_ACCESS=off`
- 11: `TOOL_SEARCH=off`: exactly `docs`'s count, none of the three, and `instructions` doesn't mention `search_tools`. `all`: none of the three. Unset: 40 tools, `get_event` and `list_drafts` not listed, the three listed (since #1751 that's what a client off the lazy-loading list sees, such as the SDK script's `mcp`; a `claude-code` client lists every tool and none of the three, TC-I75)
- 12: `download_file` and `download_folder` are listed with `run_with: "run_tool"` (their `annotations.readOnlyHint` still `true`). The `run_read_tool` call is `isError` with `download_file writes files on the server's machine, so run_read_tool won't run it. Use run_tool.`, and `<scratch>` is still empty. Both `run_tool` calls are `isError` with `<name> is already one of this server's tools: call it directly.`, for `search_tools` and for `list_file_comments` alike. The first `list_revisions`, the second `move_file`
- 13: neither server lists any of the three: exactly `docs`'s count. `OFF` logs no warning. `no` logs `TOOL_SEARCH: 'no' is neither auto nor off; using off, so no tool-search tools are registered.`

**Cleanup:** `delete_file` with `file_id=<doc>`, `permanent=true` (on the step-1 server through `run_tool`, or the slot's own MCP server). Delete `<scratch>`.

**Not live-covered:** `needs_reauthorization` (a Gmail tool registered, the token missing `gmail.modify`) needs a fresh consent at a browser to produce a token without Gmail's scope; it's unit-tested in `tests/test_tool_search.py::TestAvailability`. The release pass's client checks (ChatGPT's read-only plan, Cursor and VS Code finding a tool through `instructions`, Claude Code with `default`) are in #1750's "Live checks" list.

**Result (2026-12-05) ✅ PASS — PR #1754 round 1 (Sky), fresh stdio servers from `08e02ecb` through an `mcp` SDK `ClientSession`, OAuth token with `gmail.modify`, `DEBUG_LEVEL`/`LOG_FILE` set empty, `TOOL_SEARCH` and `LOCAL_FILE_ACCESS` unset unless named** — 1: 37 tools (`docs` 34 + 3); `search_tools`/`run_read_tool` `read_only_hint: True`, `run_tool` `read_only_hint: False`, `destructive_hint: True`; `instructions` ends with the search line; stderr's line ends `The 120 hidden tools are reachable through search_tools, run_read_tool and run_tool (TOOL_SEARCH=off turns them off).` 2: Doc created in the Shared Drive. 3: two matches, `export_revision` (`run_tool`) then `list_revisions` (`ready`, `run_read_tool`, `readOnlyHint: true`, `required: ["file_id"]`). 4: two revisions, `structuredContent` `{"result": [...]}`. 5: `isError`, `rename_file can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`; a metadata read after it still showed `zz-1750-tool-search`. 6: renamed, metadata shows `zz-1750-renamed`; the SDK client has no confirmation step, so whether a client asks is left to #1750's live checks. 7: `extra_forbidden` on `bogus`, `missing` on `file_id`, both prefixed `Invalid arguments for list_revisions`. 8: five Gmail matches, all `not_enabled` with the ENABLED_TOOLS detail; `list_messages` refused with the same text. 9: as written, all three. 10: search for `sync folder` returns no local-only tool; the run is refused naming `LOCAL_FILE_ACCESS=off`. 11: `TOOL_SEARCH=off` 34 tools, no search line; `all` 156, none of the three; unset 40, no `get_event`/`list_drafts`, the three listed. Doc permanently deleted afterwards.

**Result (2026-12-05) ✅ PASS — PR #1754 round 2 (Sky), steps 12–13 only, fresh stdio servers from `b42c881e`, same setup as round 1** — 12: `download_file` and `download_folder` `run_with: "run_tool"`, `readOnlyHint` still `true`; the `run_read_tool` call refused with `download_file writes files on the server's machine, so run_read_tool won't run it. Use run_tool.`, `<scratch>` empty after it; both `run_tool` calls refused with `... is already one of this server's tools: call it directly.` (`search_tools`, `list_doc_comments`); `get the revisions of a doc` → `list_revisions` first, `move a file to a folder` → `move_file` first. 13: `OFF` and `no` both 34 tools, none of the three; `OFF` no warning, `no` logs the expected line. Steps 1–11 not re-run this round.

**Result (2026-12-05) ✅ PASS — PR #1754 round 3 (Sky), step 12's refusal only, fresh stdio server from `fa232920`, `ENABLED_TOOLS=docs`, `LOCAL_FILE_ACCESS=full`** — `run_read_tool` on each of the six local-only tools: `download_file` and `download_folder` refused with `... writes files on the server's machine, so run_read_tool won't run it. Use run_tool.`; `upload_local_file`, `upload_local_folder`, `import_csv_to_sheet` and `sync_folder` with `... can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`, as `rename_file` is. Every refusal came before any Google call. No other step re-run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio as client `mcp`, SA in place instead of the slot's OAuth token, run folder as the QA folder, `DEBUG_LEVEL`/`LOG_FILE` empty)** — 1: `docs` → 37 (34 + 3); `search_tools`/`run_read_tool` `readOnlyHint: true`, `run_tool` `destructiveHint: true`, `readOnlyHint: false`; instructions end `Tools not listed here can be found with \`search_tools\`.`; `Registered ...` ends `(TOOL_SEARCH=off turns them off).` 2: doc created. 3: `revisions` → 2 entries (`list_revisions`, `export_revision`), none listed; `list_revisions` `availability: "ready"`, `run_with: "run_read_tool"`, `readOnlyHint: true`, `required: ["file_id"]`. 4: revisions list returned. 5: `isError`, `rename_file can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`; name unchanged. 6: renamed; metadata `zz-1750-renamed`. 7: both `Invalid arguments for list_revisions`: `bogus` `Extra inputs are not permitted`, then `file_id` `Field required`. 8: `send_message` `availability: "not_enabled"`, detail `... Add \`gmail\` (or this tool's name) to ENABLED_TOOLS (or --include-tools) and restart the server.`; `list_messages` run → `list_messages can't run on this server.` + the same detail. 9: `list_doc_comments was renamed list_file_comments; run list_file_comments instead.`; search → `list_file_comments` first, no `list_doc_comments`; `create_doc is already one of this server's tools: call it directly.` 10: docs + off: no local-only tool in `sync folder` results; run → `sync_folder only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).` 11: `TOOL_SEARCH=off` → 34, none of the three, instructions don't mention `search_tools`; `all` → none of the three; unset → 40, no `get_event`/`list_drafts`, the three listed. 12: `download_file`/`download_folder` `run_with: "run_tool"`, `readOnlyHint: true`; `run_read_tool(download_file)` → `download_file writes files on the server's machine, so run_read_tool won't run it. Use run_tool.`, scratch empty; `run_tool(search_tools)` and `run_tool(list_doc_comments)` → `<name> is already one of this server's tools: call it directly.`; `get the revisions of a doc` → `list_revisions` first; `move a file to a folder` → `move_file` first. 13: `OFF` → 34, no warning; `no` → 34, `TOOL_SEARCH: 'no' is neither auto nor off; using off, so no tool-search tools are registered.` Side observation (UNFILED, cosmetic): step 12's startup line reads `Registered 35 of 154 tools plus 1 deprecated aliases from ENABLED_TOOLS=docs,list_doc_comments.` — "1 deprecated aliases".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, `<the QA folder>` = `DRIVE_FOLDER_ID`. 1: 28 (25 + 3); `search_tools`/`run_read_tool` `readOnlyHint: true`, `run_tool` `destructiveHint: true`, not read-only; `instructions` ends `Tools not listed here can be found with `search_tools`.`; startup line ends `(TOOL_SEARCH=off turns them off).` 3: `list_revisions` (`ready`, `run_read_tool`, read-only, `required: ["file_id"]`) and `export_revision`, none listed. 4: the revisions list (2 entries). 5: `rename_file can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`; the name was unchanged. 6: rename via `run_tool` succeeded, metadata `zz-1750-renamed` (the SDK script doesn't confirm destructive tools). 7: `Invalid arguments for list_revisions` with `bogus` `Extra inputs are not permitted`, then `file_id` `Field required`. 8: `send_message` `not_enabled` with the add-`gmail` detail; `list_messages can't run on this server.` + the same detail. 9: `create_doc is already one of this server's tools: call it directly.` 10: no local-only tool in the `sync folder` search; `sync_folder only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).` 11: `TOOL_SEARCH=off` 25, none of the three, no `search_tools` in `instructions`; `all` 126, none; unset 40, no `get_event`/`list_drafts`, the three listed. 12: `download_file`/`download_folder` `run_with: run_tool`, read-only true; `run_read_tool` refusal text as expected, scratch empty; both `run_tool` calls `... is already one of this server's tools: call it directly.` for `search_tools` and `list_file_comments`; first results `list_revisions`, `move_file`. 13: `OFF` and `no` both 25 with none of the three; only `no` logs `TOOL_SEARCH: 'no' is neither auto nor off; using off, ...`. Doc deleted permanently.

---

### TC-I75: with `ENABLED_TOOLS` unset, `claude-code` lists every tool and any other client lists `default` plus tool search (issue #1751)

**Background:** With `ENABLED_TOOLS` unset every client got `default`, which suits a client that loads every tool schema up front and only hides tools from one that loads them lazily, such as Claude Code. Unset, the server now registers every tool and filters `tools/list` per connection by `clientInfo.name`: `claude-code` lists every tool, without the deprecated aliases or the three tool-search tools; any other name, or none, lists `default` plus the three. A filtered tool called by name gets the unknown-tool error. Set, to any value, `ENABLED_TOOLS` is one list for every client, as before.

**Setup**
- `ENABLED_TOOLS`, `TOOL_SEARCH` and `LOCAL_FILE_ACCESS` unset, and `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. An OAuth token (the slot's usual one). A scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.
- The TC-I74 `mcp` SDK script, extended to take the client name to send as `clientInfo` (`ClientSession(..., client_info=Implementation(name=<name>, version="1"))`) and a transport (`stdio_client`, or `sse_client` against a URL), and to print the listed tool names, `initialize`'s `instructions`, and each call's `isError` and text. Server stderr to `<scratch>/stderr.txt`.

**Action**
1. Start `uv run mcp-gee-sweet` through the script as `claude-code`. List the tools. Call `list_calendars` with no arguments, then `search_tools` with `query="revisions"`.
2. The same as `cursor`. Then call `list_calendars` with no arguments, `get_event` with `calendar_id="primary"`, `event_id="zz-1751-none"`, `get_event` with `{"bogus": 1}`, `run_read_tool` with `name="list_calendar_acl"`, `arguments={"calendar_id": "primary"}`, and `run_read_tool` with `name="list_calendars"`, `arguments={}`.
3. Start `uv run mcp-gee-sweet --transport sse` (stderr to `<scratch>/sse.txt`), then connect two SSE clients at once, one as `claude-code` and one as `cursor`, and list the tools on each while both are open. Stop the server.
4. Restart stdio with `ENABLED_TOOLS=default` and list as `claude-code`; then with `ENABLED_TOOLS=all` and list as `cursor`.
5. Restart stdio with `TOOL_SEARCH=off` (`ENABLED_TOOLS` unset) and list as `cursor`, then as `claude-code`.

**Checks**
- 1: `<total>` tools, where `<total>` is the tool count in `docs/configuration.md`'s Tool filtering opening sentence. `search_tools`, `run_read_tool` and `run_tool` not listed. `instructions` is exactly `Tools: which tools are listed depends on the client and on ENABLED_TOOLS. If a tool you need isn't listed and \`search_tools\` is available, use it to find and run the tool; otherwise set ENABLED_TOOLS (tool names, groups, or all) and restart.` `list_calendars` returns the calendars. `search_tools` is `isError` with text `Unknown tool: search_tools`. stderr has `ENABLED_TOOLS is unset, so the tool set is chosen per client: every tool (<total> of <total>) ...` once, and `Client 'claude-code' is on the lazy-loading list: listing every tool (<total> tools).` once
- 2: `default`'s count in the group table plus 3, the three tool-search tools among them, `get_event` not. The same `instructions` as step 1. `list_calendars` returns the calendars. Both `get_event` calls are `isError` with text exactly `Unknown tool: get_event`: the second, with a bad argument, doesn't mention the argument. The `list_calendar_acl` run is not `isError` and returns the primary calendar's ACL rules (a hidden tool reached through the runner). The `list_calendars` run is `isError` with `list_calendars is already one of this server's tools: call it directly.` stderr has `Client 'cursor' isn't on the lazy-loading list: listing the default tool group (<default + 3> tools).` once
- 3: the `claude-code` session lists `<total>` minus the nine local-only tools (`LOCAL_FILE_ACCESS` defaults to `off` under SSE, so they're absent) and the `cursor` session `<default + 3>`, at the same time. `<scratch>/sse.txt` has one `Client ...` line per connection
- 4: `ENABLED_TOOLS=default` as `claude-code`: `<default + 3>` tools, and `instructions` starts `Tools: this server loads <default> of <total> tools (the default tool group).` `ENABLED_TOOLS=all` as `cursor`: `<total>` tools (`<total>` + 2 until #1621 removed the two deprecated aliases). Neither stderr has a `lazy-loading list` line
- 5: as `cursor`: exactly `default`'s count, none of the three. As `claude-code`: `<total>` tools

**Cleanup:** delete `<scratch>`.

**Not live-covered:** the `clientInfo.name` each real client sends (Claude Code, Cursor, VS Code, Claude Desktop) is #1751's release-QA "Live checks" list, since it needs each client installed. A 2026-07-28 client that sends no `clientInfo` is covered in `tests/test_client_views.py`; the SDK script always sends one.

**Result (2026-12-05) ❌ FAIL — PR #1756 round 1 (Kit), fresh stdio and SSE servers from `734871d6`, OAuth token, SDK `ClientSession(client_info=...)` script** — 1: as `claude-code`, 154 tools; `list_doc_comments`, `add_doc_comment`, `search_tools`, `run_read_tool`, `run_tool` not listed; `get_event`, `list_drafts` listed; `instructions` exactly as the check; `list_calendars` returned the calendars; `search_tools` `isError` with `Unknown tool: search_tools`; stderr has the `ENABLED_TOOLS is unset, so the tool set is chosen per client: every tool (154 of 154) ...` line once. **Fails:** with `DEBUG_LEVEL` empty as Setup says, stderr has no `Client 'claude-code' is on the lazy-loading list ...` line: `client_views` logs at INFO through the package logger, which only `DEBUG_LEVEL` configures, unlike the always-on startup line. Rerun with `DEBUG_LEVEL=INFO`, the line appears once. 2 (`DEBUG_LEVEL=INFO`): as `cursor`, 40 tools, the three tool-search tools listed, `get_event` not; `list_calendars` returned the calendars; both `get_event` calls `isError` with exactly `Unknown tool: get_event` (the bad-argument one doesn't mention the argument); `run_read_tool` on `list_calendar_acl` returned the primary calendar's ACL rules; `run_read_tool` on `list_calendars` `isError` with `... list_calendars is already one of this server's tools: call it directly.`; one `Client 'cursor' isn't on the lazy-loading list: listing the default tool group (40 tools).` line. 3 (`--transport sse`, `PORT=8751`, `DEBUG_LEVEL=INFO`): two sessions open at once, `claude-code` 145 tools (154 minus the nine local-only tools SSE's default `LOCAL_FILE_ACCESS=off` drops; check 3 corrected to say so), `cursor` 40, each with its own list; one `Client ...` line per connection. 4: `ENABLED_TOOLS=default` as `claude-code`: 40 tools, `instructions` starts `Tools: this server loads 37 of 154 tools (the default tool group).`; `ENABLED_TOOLS=all` as `cursor`: 156 tools, both aliases listed, no tool-search tools; neither stderr has a `lazy-loading list` line. 5 (`TOOL_SEARCH=off`): `cursor` 37 tools, none of the three; `claude-code` 154 tools.

**Result (2026-12-05) ✅ PASS — PR #1756 round 2 (Kit), steps 1–2 re-run on fresh stdio servers from `b30a7e70`, `DEBUG_LEVEL` and `LOG_FILE` empty as Setup says** — 1: as `claude-code`, 154 tools; `list_calendars` returned the calendars; `search_tools` `isError` with `Unknown tool: search_tools`; stderr has the `ENABLED_TOOLS is unset, so the tool set is chosen per client: ...` line and `Client 'claude-code' is on the lazy-loading list: listing every tool (154 tools).` once each, now through `mcp_gee_sweet.server.version`. 2 (partial): as `cursor`, 40 tools; `get_event` with `{"bogus": 1}` `isError` with exactly `Unknown tool: get_event`; one `Client 'cursor' isn't on the lazy-loading list: listing the default tool group (40 tools).` line. Also: `server://auth-status` read as `cursor` has `tool_selection` `registered_tools` 154, `hidden_tools` 117, `per_client_views` `{"lazy_loading_clients": ["claude-code"], "every_tool": 154, "default": 40}`. Raw 2026-07-28 streamable-HTTP `tools/call`s with arguments (the path the fix sends through a view-filtered `tools/list` for the Mcp-Param check): `cursor`'s `list_sheets` and `claude-code`'s `list_sheets` and `get_event` reached Google (404s for the bogus IDs), `cursor`'s `get_event` `isError` with `Unknown tool: get_event`; each client name logged once. Steps 3–5 not re-run: the fix doesn't change the lists.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio/SSE with `client_info` names, SA in place of OAuth; total 154, default 37)** — 1 (`claude-code`): 154 tools; no `list_doc_comments`/`add_doc_comment`/search tools; instructions exactly the per-client text; `list_calendars` not isError (empty list: the SA subscribes to no calendar); `search_tools` → `Unknown tool: search_tools`; stderr `ENABLED_TOOLS is unset, so the tool set is chosen per client: every tool (154 of 154) ...` once and `Client 'claude-code' is on the lazy-loading list: listing every tool (154 tools).` once. 2 (`cursor`): 40, the three listed, `get_event` not; same instructions; both `get_event` calls → exactly `Unknown tool: get_event`; `run_read_tool(list_calendar_acl, primary)` → the primary calendar's ACL (owner rule); `run_read_tool(list_calendars)` → `list_calendars is already one of this server's tools: call it directly.`; `Client 'cursor' isn't on the lazy-loading list: listing the default tool group (40 tools).` once. 3 (SSE, two sessions open at once): `claude-code` 145 (154 − 9 local-only), `cursor` 40; one `Client ...` line per connection. 4: `default` as claude-code → 40, instructions `Tools: this server loads 37 of 154 tools (the default tool group). ...`; `all` as cursor → 156 with both aliases; no lazy-loading line in either. 5: `TOOL_SEARCH=off`: cursor 37, none of the three; claude-code 154.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK script. 1 (`claude-code`): 126 tools, none of the three; `instructions` exactly the per-client text; `list_calendars` returned the calendars; `search_tools` → `Unknown tool: search_tools`; stderr `ENABLED_TOOLS is unset, ... every tool (126 of 126) ...` and `Client 'claude-code' is on the lazy-loading list: listing every tool (126 tools).` once each. 2 (`cursor`): 40, the three listed, `get_event` not; both `get_event` calls `Unknown tool: get_event` exactly; `run_read_tool(list_calendar_acl, primary)` returned the ACL rules; `run_read_tool(list_calendars)` `... is already one of this server's tools: call it directly.`; `Client 'cursor' isn't on the lazy-loading list: listing the default tool group (40 tools).` 3: SSE, two concurrent sessions: `claude-code` 117 (none of the nine local-only tools), `cursor` 40; one `Client ...` line per connection; SIGTERM exit 0.18 s. 4: `ENABLED_TOOLS=default` as `claude-code` 40, `instructions` `Tools: this server loads 37 of 126 tools (the default tool group).`; `all` as `cursor` 126; neither logs a `lazy-loading list` line. 5: `TOOL_SEARCH=off` as `cursor` 37, none of the three; as `claude-code` 126.

---

### TC-I76: a `default` tool's pointer to a hidden tool names the runner that reaches it, outside Gmail (issue #1768)

**Background:** With `ENABLED_TOOLS` unset, a client off the lazy-loading list sees only `default` plus `search_tools`, `run_read_tool` and `run_tool` (#1751). TC-GM70 covers the Gmail tools (#1758). The other `default` tools' docstrings sent the model to a hidden tool with no word on how to reach it, so a direct call got `Unknown tool`. Each pointer now says `(if it isn't listed, through run_read_tool where available)` for a read-only tool, or `run_tool` for one that changes data or writes local files: `run_read_tool` refuses `download_file` and `sync_folder`, which are read-only to Google but local-only. "where available" holds under `TOOL_SEARCH=off`, where neither runner is registered. A pointer to a local-only tool adds `and the server allows local files`, since `LOCAL_FILE_ACCESS=off` (the default under SSE) leaves it out and `run_tool` refuses it too. The Gmail notes TC-GM70 covers take the same wording. Mentions that only describe something ("Same caveat as download_file/download_folder", "starred is the state star_file sets") carry no note. `tests/test_tool_search.py::TestDefaultDocstringsNameTheRunner` fails on a new pointer without one.

**Setup:** `ENABLED_TOOLS`, `TOOL_SEARCH` and `LOCAL_FILE_ACCESS` unset, `DEBUG_LEVEL` and `LOG_FILE` set empty. The slot's OAuth token. The TC-I75 `mcp` SDK script on a fresh stdio server, as client `cursor`. `TEST_FOLDER_ID` and `TEST_DOC_ID` from the fixtures. Create a scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp` before step 3: `download_file` reads a `local_path` that doesn't exist and has no trailing `/` as a file path.

**Action**
1. List the tools. Read the descriptions of `export_file`, `list_files`, `get_file_metadata`, `search_files`, `list_sheets`, `list_calendars`, `get_doc_as_markdown`, `get_doc_structure`, `insert_doc_text` and `delete_doc_range`.
2. `refresh_cache` called directly with `folder_id="<TEST_FOLDER_ID>"`; then `run_read_tool` with `name="refresh_cache"`, `arguments={"folder_id": "<TEST_FOLDER_ID>"}`.
3. `run_read_tool` with `name="download_file"`, `arguments={"file_id": "<TEST_DOC_ID>", "local_path": "<scratch>", "export_format": "txt"}`; then `run_tool` with the same `name` and `arguments`.
4. Restart the server with `LOCAL_FILE_ACCESS=off`, as `cursor`. Read `export_file`'s description, then `run_tool` with step 3's `name` and `arguments`.

**Checks**
- 1: 40 tools; `download_file`, `refresh_cache`, `sync_folder`, `restore_file`, `create_paragraph_bullets`, `create_header_or_footer` and `insert_softbreak_paragraph` not listed. Each pointer carries its note, `(if it isn't listed, through <runner> where available)`, with the local-files clause where marked, and the runner matches the target:
  - `export_file`: both `download_file` mentions, `run_tool`, with `and the server allows local files`
  - `list_files`: `sync_folder(use_checksum=True)`, `run_tool`, with the local-files clause, right after `sync_folder(use_checksum=True)` (not inside its "see its docstring" aside); `refresh_cache`, `run_read_tool`
  - `get_file_metadata`: `sync_folder`, as in `list_files`; its `star_file` mention has no note
  - `search_files`: `restore_file`, `run_tool`
  - `list_sheets`, `list_calendars` and `get_doc_as_markdown`: `refresh_cache`, `run_read_tool`
  - `get_doc_structure`: `create_paragraph_bullets`, `run_tool`
  - `insert_doc_text`'s `segment_id`: `create_header_or_footer`, `run_tool`
  - `delete_doc_range`: `insert_softbreak_paragraph`, `run_tool`
- 2: the direct call is `isError` with `Unknown tool: refresh_cache`; the `run_read_tool` run is not `isError` and reports the folder's cache invalidated
- 3: `run_read_tool` is `isError` and names `run_tool`; `run_tool` is not `isError`, and the `.txt` it reports exists under `<scratch>`
- 4: `export_file` is listed with the same description, whose `download_file` notes say `and the server allows local files`; `run_tool` is `isError` with `download_file only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).`

**Cleanup:** delete `<scratch>`.

**Result (2026-12-05) ⚠️ PARTIAL — PR #1772 round 1 (Sky), fresh stdio server from `66d23ffd` through the TC-I75 SDK script as `cursor`, OAuth token, `ENABLED_TOOLS`/`TOOL_SEARCH`/`LOCAL_FILE_ACCESS` unset, `DEBUG_LEVEL`/`LOG_FILE` empty** — 1: 40 tools, the three tool-search tools listed; none of the seven targets listed; every listed pointer carries its note with the runner the check names, and `get_file_metadata`'s `star_file` mention has none. 2: direct `refresh_cache` `isError` with `Unknown tool: refresh_cache`; `run_read_tool` returned `{"invalidated": ["folder:<TEST_FOLDER_ID>"]}`. 3: `run_read_tool` refused with `download_file writes files on the server's machine, so run_read_tool won't run it. Use run_tool.`; `run_tool` wrote the `.txt` (96 bytes) under `<scratch>`. Checks 1–3 pass as written. **Partial:** an extra probe outside the checks, the same server with `LOCAL_FILE_ACCESS=off` (the default under SSE), still lists `export_file` with its note sending the model to `download_file` through `run_tool`, and `run_tool` refuses: `download_file only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).` The notes pointing at `download_file` and `sync_folder` don't hold under that setting; sent back on the PR.

**Result (2026-12-05) ✅ PASS — PR #1772 round 2 (Sky), fresh stdio servers from `44881377` through the TC-I75 SDK script as `cursor`, same setup as round 1** — 1: 40 tools, the seven targets not listed, the three tool-search tools listed; every pointer reads `(if it isn't listed, through <runner> where available)` with the runner the check names, the `download_file` and `sync_folder` ones adding `and the server allows local files`, and the `sync_folder` note now sits right after `sync_folder(use_checksum=True)` in `list_files` and `get_file_metadata`. 2: direct `refresh_cache` `isError` with `Unknown tool: refresh_cache`; `run_read_tool` returned `{"invalidated": ["folder:<TEST_FOLDER_ID>"]}`. 3: `run_read_tool` refused with `... Use run_tool.`; `run_tool` wrote the `.txt` (96 bytes) under `<scratch>`. 4 (`LOCAL_FILE_ACCESS=off`): 40 tools, `export_file`'s note says `and the server allows local files`; `run_tool` `isError` with `download_file only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).`

**Result (2026-12-05) ✅ PASS — PR #1772 round 3 (Sky), steps 1 (`export_file` only) and 3, fresh stdio server from `aa21b705`, same setup as round 1** — 40 tools; `export_file`'s rewrapped description reads as in round 2, with the `download_file` note and its local-files clause; `run_read_tool` refused `download_file` with `... Use run_tool.`, and `run_tool` wrote the `.txt` (96 bytes) under `<scratch>`. The round's other change is a unit-test case only. No other step re-run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (SDK stdio as `cursor`, SA in place of OAuth, run folder in place of TEST_FOLDER_ID; TEST_DOC_ID read only)** — 1: 40 tools; `download_file`, `refresh_cache`, `sync_folder`, `restore_file`, `create_paragraph_bullets`, `create_header_or_footer`, `insert_softbreak_paragraph` not listed. Notes: `export_file` both `download_file` mentions `(if it isn't listed, through run_tool where available and the server allows local files)`; `list_files` `sync_folder(use_checksum=True) (… run_tool … and the server allows local files)` and `refresh_cache … run_read_tool`; `get_file_metadata` the same `sync_folder` note, its `star_file` mention ("starred is the state star_file sets.") has none; `search_files` `restore_file … run_tool`; `list_sheets`/`list_calendars`/`get_doc_as_markdown` `refresh_cache … run_read_tool`; `get_doc_structure` `create_paragraph_bullets … run_tool`; `insert_doc_text`'s `segment_id` `create_header_or_footer; if it isn't listed, through run_tool where available`; `delete_doc_range` `insert_softbreak_paragraph … run_tool`. 2: direct `refresh_cache` → `Unknown tool: refresh_cache`; through `run_read_tool` → `{"invalidated": ["folder:<run folder>"]}`. 3: `run_read_tool(download_file)` → `... so run_read_tool won't run it. Use run_tool.`; `run_tool` → wrote `<scratch>/mcp-gee-sweet-qa-fixtures-doc.txt` (96 bytes), present. 4: `LOCAL_FILE_ACCESS=off`: `export_file` description still has both `and the server allows local files` notes; `run_tool(download_file)` → `download_file only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).`

---

### TC-I77: the bundle's Local file access setting reaches the server, and `off` keeps `run_tool` away from local files (issue #1770)

**Background:** Since tool search (#1750), a tool **Enabled tools** leaves out is hidden, not absent, and `run_tool` still runs it, so a bundle install had no way to turn local file access off. `manifest.json` now maps two optional `user_config` keys onto the policy: `local_file_access` (a string, default `full`, the access a stdio bundle always had) to `LOCAL_FILE_ACCESS`, and `local_file_folder` (one `directory`, default empty) to `LOCAL_FILE_ROOT`, a single root the server takes whole: unlike `LOCAL_FILE_ROOTS`, it isn't split on `:` or stripped, so a macOS folder named `Q1/Q2 reports` (the POSIX path `Q1:Q2 reports`) works. `scripts/qa_launch_mcpb.py` takes each as `--config KEY=VALUE`, substituted the way a host does, and prints `server://auth-status`'s `local_file_access`. A server with no token offers consent before `run_tool` reaches its refusal, so step 2 authorizes the scratch home first and every later step reuses it. `tests/test_mcpb_manifest.py` and `tests/test_local_files.py` cover the substitution into the policy; this case runs the built bundle through uv.

**Setup**
- This slot's OAuth client JSON, `<client.json>`, and `TEST_FOLDER_ID`, `<folder>` below.
- An empty scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`, with a subdirectory `<scratch>/folder` holding a file `a.txt` with the text `hello`, and an empty subdirectory `<scratch>/Q1:Q2 reports`.
- Below, `launch` stands for `uv run python scripts/qa_launch_mcpb.py dist/mcp-gee-sweet-<version>.mcpb --credentials <client.json> --home <scratch>/home`, and `<upload a.txt>` for `--tool run_tool --tool-args '{"name": "upload_local_file", "arguments": {"local_path": "<scratch>/folder/a.txt", "parent_folder_id": "<folder>"}}'`.

**Action**
1. `uv run python scripts/build_mcpb.py --smoke`
2. `launch --wait-for-consent`, and approve the printed link in a browser.
3. `launch <upload a.txt>`, with no `--config`. Note the uploaded file's ID.
4. `launch --config local_file_access=off <upload a.txt>`
5. `launch --config local_file_access=off --config enabled_tools=all`, then the same without `--config local_file_access=off`.
6. `launch --config local_file_access=roots --config local_file_folder=<scratch>/folder --tool run_tool --tool-args '{"name": "upload_local_file", "arguments": {"local_path": "<scratch>/home/.mcp-gee-sweet-token.json", "parent_folder_id": "<folder>"}}'`
7. `launch --config local_file_access=roots --config "local_file_folder=<scratch>/Q1:Q2 reports"`
8. `launch --config local_file_access=roots`
9. `launch --config local_file_folder=<scratch>/folder`, stderr captured.
10. `launch --tool-args '[1]'`

**Checks**
- 1: `Manifest schema validation passes!` and the `smoke:` line
- 2: `env` shows `LOCAL_FILE_ACCESS` `full` and `LOCAL_FILE_ROOT` empty; the default call (`list_calendars`) returns the consent link, and after approval a retry has `is_error=False` with the calendar list
- 3: `local_file_access` shows `mode` `full` and `explicit` `true`; `run_tool` has `is_error=False`, and its result names the uploaded file
- 4: `env` shows `LOCAL_FILE_ACCESS` `off`, and `local_file_access` shows `mode` `off`; `run_tool` has `is_error=True` with `upload_local_file only works on files on the server's machine, and this server doesn't allow that (LOCAL_FILE_ACCESS=off).`, and nothing is uploaded
- 5: with `off`, `unregistered_tools` lists the nine local-only tools (`create_doc_from_file`, `download_file`, `download_folder`, `import_csv_to_sheet`, `insert_local_images`, `sync_folder`, `update_doc_from_file`, `upload_local_file`, `upload_local_folder`), and `tools:` is nine lower than in the run without it
- 6: `env` shows `LOCAL_FILE_ROOT` `<scratch>/folder`; `local_file_access` shows `mode` `roots` and `roots` `["<scratch>/folder"]`; `run_tool` has `is_error=True` with `<scratch>/home/.mcp-gee-sweet-token.json is outside the directories this server allows (LOCAL_FILE_ROOTS, LOCAL_FILE_ROOT): <scratch>/folder`, naming the setting the bundle sets, and the token isn't uploaded
- 7: the server starts; `local_file_access` shows `roots` `["<scratch>/Q1:Q2 reports"]`, the one folder as picked
- 8: the server doesn't start: stderr has `mcp-gee-sweet: LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories, or LOCAL_FILE_ROOT, one directory`, and the script fails before `server:` prints
- 9: the server starts in `full` mode, and stderr has `LOCAL_FILE_ROOT is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`, as the **Local file folder** description says
- 10: the script exits at once with `argument --tool-args: must be a JSON object, not list`, before extracting or starting the bundle

**Cleanup:** delete the file step 3 uploaded (`delete_file` with its ID), then `<scratch>`. The grant is this slot's own OAuth client; revoke it at https://myaccount.google.com/permissions if you don't keep it.

**Result (2026-12-05) ❌ FAIL — PR #1777 round 1 (Kit) @ 503170ef, bundle built from the PR head, launched through `scripts/qa_launch_mcpb.py` with this slot's OAuth client and a scratch home** — 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.6`. **2 fails as written:** `env` shows `LOCAL_FILE_ACCESS` `full` and `LOCAL_FILE_ROOTS` empty, `tools: 40` (client `mcp` gets the default view), and the script's default tool `list_spreadsheets` returns `is_error=True` `Unknown tool: list_spreadsheets` with no consent link, so the script exits 1. Re-run with `--tool list_calendars`: consent link printed, approved in this slot's browser, `token file written, mode 0o600`, `retry 1 of list_calendars: is_error=False`. **3 fails as written:** `run_tool` `is_error=True`, `Invalid arguments for upload_local_file: ... parent_folder_id Field required` (steps 4 and 6 have the same arguments). Re-run with `parent_folder_id` set to the fixture folder: `local_file_access` `mode` `full`, `explicit` `true`; `is_error=False`, result names `a.txt`. 4 (with `parent_folder_id`): `env` `LOCAL_FILE_ACCESS` `off`, `mode` `off`; `is_error=True` with exactly the check's message; a search afterwards found only step 3's upload. 5: with `off`, `tools: 147` and `unregistered_tools` the nine listed; without it, `tools: 156`. 6 (with `parent_folder_id`): `env` `LOCAL_FILE_ROOTS` the folder, `mode` `roots`, `roots` the folder; `is_error=True`, `... .mcp-gee-sweet-token.json is outside this server's LOCAL_FILE_ROOTS. Allowed directories: ...`. 7: stderr `mcp-gee-sweet: LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories`, no `server:` line, exit 1. Extra probes: `local_file_folder` set to an existing directory named `Q1:Q2 reports` stops the server (`LOCAL_FILE_ROOTS entry '.../Q1' isn't an existing directory`); `local_file_folder` set with the mode left at `full` logs `WARNING ... LOCAL_FILE_ROOTS is set but ignored` at startup. Cleanup: step 3's file trashed, scratch deleted; the grant is this slot's own client, kept.

**Result (2026-12-05) ✅ PASS — PR #1777 round 2 (Kit) @ 996320be, bundle built from the PR head, launched through `scripts/qa_launch_mcpb.py` with this slot's OAuth client and a fresh scratch home** — 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.6`. 2: `env` `LOCAL_FILE_ACCESS` `full`, `LOCAL_FILE_ROOT` empty, `tools: 40`; the default `list_calendars` call returned the consent link; approved in this slot's browser, `token file written, mode 0o600`, `retry 1 of list_calendars: is_error=False`. 3: `mode` `full`, `explicit` `true`; `run_tool` `is_error=False`, result names `a.txt`. 4: `env` and `mode` `off`; `is_error=True` with exactly the check's message; a search afterwards found no second `a.txt`. 5: `off` 147 tools with the nine `unregistered_tools`; without it 156. 6: `env` `LOCAL_FILE_ROOT` the folder, `mode` `roots`, `roots` the folder; `is_error=True`, `... .mcp-gee-sweet-token.json is outside this server's LOCAL_FILE_ROOTS. Allowed directories: <scratch>/folder`. 7: server started, `roots` `["<scratch>/Q1:Q2 reports"]`, `list_calendars` `is_error=False`. 8: `mcp-gee-sweet: LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories, or LOCAL_FILE_ROOT, one directory`, no `server:` line, exit 1. 9: `mode` `full`, one `WARNING ... LOCAL_FILE_ROOT is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`. 10: `argument --tool-args: must be a JSON object, not list` in about a second, no home directory created. Extra probes: under `roots`, `run_tool` uploaded a file inside `<scratch>/Q1:Q2 reports` and one inside a folder named ` Edge sp ` (edge spaces), each picked as the folder. Cleanup: the three uploads trashed, scratch deleted; the grant is this slot's own client, kept.

**Result (2026-12-05) ✅ PASS — PR #1777 round 3 (Kit) @ b5979f53, step 1 and step 6 re-run, bundle built from the PR head, scratch home holding a copy of this slot's token (so step 2's consent wasn't repeated)** — 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.6`. 6: `env` `LOCAL_FILE_ROOT` the folder, `mode` `roots`; `run_tool` `is_error=True` with `<scratch>/home/.mcp-gee-sweet-token.json is outside the directories this server allows (LOCAL_FILE_ROOTS, LOCAL_FILE_ROOT): <scratch>/folder`. Steps 2–5 and 7–10 not re-run: the round's code change is that message only, and the `develop` merge leaves the PR's own diff unchanged. Cleanup: scratch deleted.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard M (`scripts/qa_launch_mcpb.py` on the TC-I68 bundle built to scratch, a dummy OAuth client JSON and a scratch home with no token)** — 1: as TC-I68 (validation passes, smoke line). 5: `local_file_access=off` + `enabled_tools=all` → 147 tools and `unregistered_tools` the nine; without `off` → 156, `[]` (nine lower). 7: `roots` + `local_file_folder=<scratch>/Q1:Q2 reports` → started, `roots: ["<scratch>/Q1:Q2 reports"]` (env `LOCAL_FILE_ROOT` the one folder, not split on `:`). 8: `roots` alone → `mcp-gee-sweet: LOCAL_FILE_ACCESS=roots needs LOCAL_FILE_ROOTS, a ':'-separated list of directories, or LOCAL_FILE_ROOT, one directory`, no `server:` line. 9: `local_file_folder` alone → `full` mode, `LOCAL_FILE_ROOT is set but ignored: it applies only when LOCAL_FILE_ACCESS=roots`. 10: `--tool-args '[1]'` → exit 2, `argument --tool-args: must be a JSON object, not list`. Didn't run: 2, 3, 4, 6 (need a consented token — the server offers consent before `run_tool` reaches the policy) — deferred to Aziz.

---

### TC-I78: with `LOCAL_FILE_ACCESS=off`, `server://auth-status` lists every local-only tool it kept out, whatever **Enabled tools** selects (issue #1778)

**Background:** `local_file_access.unregistered_tools` used to list only the local-only tools the tool selection itself selected. With **Enabled tools** empty (the bundle's default, where every tool registers for a client that loads tools lazily) or set to `default` or a list without them, it showed `[]` although `off` had left out all nine, which `run_tool` also refuses. It now lists each one a caller could otherwise have reached: registered, or run through `run_tool` (tool search on, the default). It's empty in `off` mode only when the selection leaves them out *and* `TOOL_SEARCH=off`, which the bundle can't set; `tests/test_server.py::TestUnregisteredToolsAtImport` covers that case in a fresh interpreter.

**Setup**
- This slot's OAuth client JSON, `<client.json>`.
- An empty scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`.
- `launch` stands for `uv run python scripts/qa_launch_mcpb.py dist/mcp-gee-sweet-<version>.mcpb --credentials <client.json> --home <scratch>/home`.

**Action**
1. `uv run python scripts/build_mcpb.py --smoke`
2. `launch --wait-for-consent`, and approve the printed link in a browser (skip if `<scratch>/home` already holds this slot's token).
3. `launch --config local_file_access=off`
4. `launch --config local_file_access=off --config enabled_tools=default`
5. `launch --config local_file_access=off --config enabled_tools=get_sheet_data` (the launcher's default `list_calendars` call then returns `is_error=True` `Unknown tool: list_calendars` and the script exits 1, since that selection doesn't list it; only `local_file_access` is checked here)
6. `launch --config local_file_access=off --config enabled_tools=all`
7. `launch`, with no `--config`

**Checks**
- 1: `Manifest schema validation passes!` and the `smoke:` line
- 3, 4, 5, 6: `local_file_access` shows `mode` `off` and `unregistered_tools` exactly `["create_doc_from_file", "download_file", "download_folder", "import_csv_to_sheet", "insert_local_images", "sync_folder", "update_doc_from_file", "upload_local_file", "upload_local_folder"]`
- 7: `local_file_access` shows `mode` `full` and `unregistered_tools` `[]`

**Cleanup:** delete `<scratch>`. The grant is this slot's own OAuth client; revoke it at https://myaccount.google.com/permissions if you don't keep it.

**Result (2026-12-05) ✅ PASS — PR #1781 round 1 (Kit) @ 4a7a456f, bundle built from the PR head, launched through `scripts/qa_launch_mcpb.py` with this slot's OAuth client, scratch home holding a copy of this slot's token (so step 2's consent wasn't run)** — 1: `Manifest schema validation passes!`, `smoke: bundle installs and imports as mcp-gee-sweet 0.9.6`. 3, 4, 5, 6: `mode` `off`, `unregistered_tools` exactly the nine listed. 5's `list_calendars` call `is_error=True` `Unknown tool: list_calendars`, exit 1 (step 5's note now says so). 7: `mode` `full`, `unregistered_tools` `[]`. Control: `develop`'s `server.py` in a fresh interpreter with `LOCAL_FILE_ACCESS=off` and `ENABLED_TOOLS`/`TOOL_SEARCH` unset reports `[]`, the defect. Cleanup: scratch deleted; the grant is this slot's own client, kept.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M (launcher on the TC-I68 bundle, dummy client, scratch home; auth-status is read before the consent-needing default call)** — 1: as TC-I68. 2 not needed: `local_file_access` prints without a token. 3 (off), 4 (off + `default`), 5 (off + `get_sheet_data`; the default `list_calendars` call is `is_error=True` and the script exits 1, as the case expects), 6 (off + `all`): each `mode: "off"`, `unregistered_tools` exactly the nine in the listed order. 7 (no config): `mode: "full"`, `unregistered_tools: []`.

---

### TC-I79: a viewer's Sheets lookups fall back to `modifiedTime`, and `get_multiple_spreadsheet_summary` sees an outside edit at once (issue #1790) ⚠️ requires-oauth

**Background:** the Sheets caches are checked against the spreadsheet's head Drive revision (TC-I23). Only an editor can read a file's revisions: for a viewer or commenter Drive answers 404 (checked live, #1790), so its lookups fall back to Drive's `modifiedTime`, which lags an edit, as every lookup did before #1790. Until PR #1820 QA round 1 a viewer instead read live on every lookup and stored entries no lookup could serve. `get_multiple_spreadsheet_summary` reads the head revision once per spreadsheet and uses it for the structure and every sheet's data.

**Setup**
- Two servers at DEBUG with the default `CACHE_TTL` and `CACHE_VALIDATE_MODIFIED_TIME`: an *editor* server (this slot's OAuth server) and a *viewer* server (this slot's service-account server), each with its own scratch `CACHE_DB_PATH`.
- On the editor server, `copy_file(file_id={SPREADSHEET_ID}, folder_id="root")`, giving `<copy>` in the OAuth user's My Drive, then `share_file(file_id=<copy>, permissions=[{"type": "user", "email_address": <the viewer server's service-account address>, "role": "reader"}], send_notification=False)`. Not a Shared Drive folder: the service account is a Content manager on the team's Shared Drive, so a copy there gives it edit access, and it wouldn't be a viewer.

**Action**
1. Viewer server: `list_sheets(spreadsheet_id=<copy>)`, then the same call again.
2. Viewer server: `get_multiple_spreadsheet_summary(spreadsheet_ids=[<copy>], rows_to_fetch=3)`, twice.
3. Editor server: `get_multiple_spreadsheet_summary(spreadsheet_ids=[<copy>], rows_to_fetch=3)`, twice, one after the other (two calls in flight at once both fetch).
4. Outside the MCP tools: from a fresh interpreter with the editor's credentials, write `I79-<time>` to `A2` of the copy's first sheet with a Sheets API `values().update`. Within 2 seconds, editor server: `get_multiple_spreadsheet_summary(spreadsheet_ids=[<copy>], rows_to_fetch=3)`.

**Checks**
- 1: both calls return the copy's tab names, and each logs `No head revision readable for <copy>, checking modifiedTime`. The first then logs `Cached N sheets`; the second logs `Cache hit` and no `Cached` line.
- 2: both calls return every sheet's headers and rows, and each logs the same `No head revision readable` line. The second logs `Sheet data cache hit` for every sheet and no `Cached` line.
- 1 and 2: no call logs `has no source version`: every entry the viewer stored carries a version.
- 3: the second call logs `Sheet data cache hit` for every sheet and no `Cached` line: the structure and the data were both served from the cache.
- 4: the result shows `I79-<time>` as the first sheet's first data row, and the log shows `Source modified since cache for <copy>, marking dirty` before the fresh `Cached` lines.

**Cleanup:** delete `<copy>` from the editor server.

**Result (2026-12-08) ✅ PASS — PR #1820 QA round 1 (Kit), `19bec925`; editor = `mcp-gee-sweet-kit` (OAuth); viewer = a throwaway stdio server from this worktree driven by an mcp SDK client (`AUTH_METHOD=service_account`, scratch `CACHE_DB_PATH` and `LOG_FILE`), since this slot has no service-account server; `<copy>` shared to the service account as `reader` via `share_file(send_notification=False)`** — 1: both `list_sheets` returned `Sales`, `Notes & Misc`, `Empty`; each logged `No head revision readable for <copy>, reading live` then `Cached 3 sheets`, no `Cache hit`. 2: both summaries returned every sheet's headers and rows; each logged the same `No head revision` line and no `Sheet data cache hit` (each also wrote `Cached` rows for the structure and all three sheets, which no later lookup can serve: see the round's review findings). 3: the first two editor summaries were sent in parallel and both fetched; a third, sent alone, logged `Sheet data cache hit` for all three sheets and no `Cached` line. 4: wrote `I79-224706` to the first sheet's `A2` from a fresh interpreter; the next summary's first data row was `I79-224706`, and the log shows `Source modified since cache for <copy>, marking dirty`, then `Cached 3 sheets`, then the same line and a fresh `Cached sheet data` for each sheet. A separate probe also showed a `commenter` service account gets 404 too, and a `writer` reads the head. Copy deleted.

**Result (2026-12-08) ✅ PASS — PR #1820 QA round 2 (Kit), `e27b606e`; editor = `mcp-gee-sweet-kit` (OAuth) after reconnect; viewer = the same throwaway stdio service-account server as round 1 (fresh scratch `CACHE_DB_PATH` and `LOG_FILE`); fresh copy shared `reader`** — 1: both `list_sheets` returned the copy's tabs, each logging `No head revision readable for <copy>, checking modifiedTime`; the first then `Cached 3 sheets`, the second `Cache hit: 3 sheets` and no `Cached`. 2: both summaries returned every sheet's headers and rows with the same `No head revision readable` line; the second logged `Sheet data cache hit` for all three sheets and no `Cached`. 1 and 2: the viewer's log has no `has no source version` line. 3: two editor summaries one after the other: the first fetched (`Cached 3 sheets`, three `Cached sheet data`), the second logged three `Sheet data cache hit` and no `Cached`. 4: wrote `I79-230151` to `A2` from a fresh interpreter; the next summary's first data row was `I79-230151`, logging `Source modified since cache for <copy>, marking dirty` for the structure and each sheet before the fresh `Cached` lines. Copy deleted.

---

### TC-I80: the offered consent's callback shows the cancelled page for a declined consent and for a blank or conflicting callback, and a malformed Host header doesn't stop the exchange (issue #1597) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** the server's own consent callback (the link a tool call offers, TC-I48) serves one of two pages. Only a callback with a non-empty `code` and no `error` gets the success page; until #1597 the query was parsed without blank values, so `?code=abc&error=` read as a clean code. A callback that got the cancelled page is never exchanged: the wait raises `ConsentNotCompletedError` instead of calling the token endpoint, since oauthlib drops blank values and would have exchanged `?code=<code>&error=` behind a page saying no access was granted (PR #1824 QA round 1). The cancelled page's text fits each callback that reaches it ("The consent was declined or didn't finish"), and both pages' titles read `mcp-gee-sweet: <heading>`. The token exchange's URL is built from the flow's own `redirect_uri`, never from the request's `Host` header, on the server's own callback and on `mcp-gee-sweet auth`'s, which is the same listener since #1642: before #1597 a `Host: [x` callback failed the exchange locally with `ValueError` (Invalid IPv6 URL), before any request reached Google. A browser can't send that header or drop a parameter's value, so steps 2 to 4 drive the callback with `curl`. A fake code tells the two outcomes apart: an exchange that ran ends in Google's `InvalidGrantError`. Each callback ends the consent it answers, so each step starts a fresh one.

**Setup:** as TC-I48, with `OAUTH_CONSENT_TIMEOUT_SECONDS=300` and a browser signed in to the Google account (by hand, or Playwright under the `docs/qa/run.md` mutex). Steps 2 to 4 run from this worktree with the same `CREDENTIALS_PATH` and a scratch `TOKEN_PATH` that doesn't exist yet.

**Action**
1. As TC-I48 step 1: get the consent link from `list_files`. Open it in the browser and click **Cancel** on the consent screen.
2. Start a fresh interpreter that builds `auth._ConsentListener(auth._new_flow(["https://www.googleapis.com/auth/drive.readonly"]))`, prints the listener's port, `<port>`, and the `state` from its `auth_url`, `<state>`, then calls `listener.wait(120, threading.Event())` and prints the exception it raises as `type(e).__name__: e`. While it waits: `curl -s -D - "http://localhost:<port>/?code=fake-code&error=&state=<state>"`.
3. As step 2, but send `curl -s -D - -H "Host: [x" "http://localhost:<port>/?code=fake-code&state=<state>"`.
4. Run `uv run mcp-gee-sweet auth --no-browser` with the scratch `TOKEN_PATH`. From the URL it prints, take `<port>` from `redirect_uri` and `<state>`, then send `curl -s -D - -H "Host: [x" "http://localhost:<port>/?code=fake-code&state=<state>"`.

**Checks**
- 1: the browser shows the page titled `mcp-gee-sweet: consent not completed`, heading `Consent not completed`, reading "The consent was declined or didn't finish, so mcp-gee-sweet did not get access. You may close this window and retry the consent from your MCP client." The `<scratch token>` is unchanged.
- 2: `curl` gets `200` with `Content-type: text/html; charset=utf-8` and the same cancelled page, not `Authorization received`. The interpreter prints `ConsentNotCompletedError: the consent was declined or didn't finish (the callback carried an empty error parameter)`, not `InvalidGrantError`: no exchange was sent. No token file exists.
- 3: `curl` gets `200` and the page titled `mcp-gee-sweet: authorization received`, whose text reads "mcp-gee-sweet received your authorization. You may close this window and go back to your MCP client." The interpreter prints `InvalidGrantError: (invalid_grant) Malformed auth code.`, not `ValueError` or `Invalid IPv6 URL`: the exchange reached Google, so the `Host` header played no part in its URL.
- 4: `curl` gets `200` with `Content-type: text/html; charset=utf-8` and the page titled `mcp-gee-sweet: authorization received`, whose text reads "mcp-gee-sweet received your authorization. You may close this window and go back to the terminal, where mcp-gee-sweet prints the result." The command exits 1 with `ERROR: InvalidGrantError: (invalid_grant) Malformed auth code.` on stderr, not `ValueError` or `Invalid IPv6 URL`.
- The server opened no browser itself at any point.

**Cleanup:** delete the scratch tokens and log.

**Result (2026-12-09) ❌ FAIL — PR #1824 QA round 1 (Sky), `5dd5817c`; fresh interpreter at this head building `auth._ConsentListener(auth._new_flow([drive.readonly]))` directly (not through a tool's offer), real `CREDENTIALS_PATH`, scratch `TOKEN_PATH`, callbacks sent with `curl`** — 1: not run (the browser Cancel on Google's consent screen); the cancelled page's text was checked in the step 2 response instead. 2: `200`, `Content-type: text/html; charset=utf-8`, the cancelled page (`Consent not completed`, "The consent was declined or didn't finish, so mcp-gee-sweet did not get access. ..."), and no token written, so the checks as written are met. But `wait()` raised `InvalidGrantError: (invalid_grant) Malformed auth code.`: the exchange was sent to Google with `abc`. oauthlib parses the callback with blank values dropped, so `error=` reads as no error, and a real code in the same callback would be exchanged and saved behind a page saying access wasn't granted. Sent back on PR #1824 round 1. 3: `200` and the success page (`Authorization received`, "mcp-gee-sweet received your authorization. You may close this window and go back to your MCP client."); `wait()` raised `InvalidGrantError` from Google, not `ValueError`/`Invalid IPv6 URL`. No browser opened. Scratch token never created.

**Result (2026-12-09) ✅ PASS — PR #1824 QA round 2 (Sky), `db36b7dd`; fresh interpreters at this head, real `CREDENTIALS_PATH`, scratch `TOKEN_PATH` that never existed; steps 1 to 3 build `auth._ConsentListener(auth._new_flow([drive.readonly]))` directly, the listener a tool call's offer waits on, instead of taking the link from `list_files`** — 1: Sky's Playwright profile passed the account check (fixture doc title), then opened the listener's `auth_url`, chose the fixture account and clicked **Cancel**. Google redirected to `http://localhost:<port>/?error=access_denied&state=<state>`; the page's title was `mcp-gee-sweet: consent not completed`, heading `Consent not completed`, text "The consent was declined or didn't finish, so mcp-gee-sweet did not get access. You may close this window and retry the consent from your MCP client." `wait()` raised `ConsentNotCompletedError: the consent was declined or didn't finish (the callback carried error=access_denied)`. 2: `200`, `Content-type: text/html; charset=utf-8`, the same cancelled page; `wait()` raised `ConsentNotCompletedError: the consent was declined or didn't finish (the callback carried an empty error parameter)`, not `InvalidGrantError`: no exchange sent. 3: `200`, the page titled `mcp-gee-sweet: authorization received` with "mcp-gee-sweet received your authorization. You may close this window and go back to your MCP client."; `wait()` raised `InvalidGrantError: (invalid_grant) Malformed auth code.` 4: `uv run mcp-gee-sweet auth --no-browser`; `curl` with `Host: [x` got `200`, `text/plain`, "You may close this window and go back to the terminal, where mcp-gee-sweet prints the result."; the command exited 1 with `ERROR: InvalidGrantError: (invalid_grant) Malformed auth code.`, no `ValueError`. No browser opened by the server in any step; no token file was created.

**Result (2026-12-10) ⚠️ PARTIAL — PR #1839 QA round 1 (Sky), `b3284caa`; steps 2 to 4 only, real `CREDENTIALS_PATH`, scratch `TOKEN_PATH`** — 1: not run; the server's cancelled page was checked in step 2's response instead. 2: `200`, `text/html; charset=utf-8`, the cancelled page with the MCP-client wording; `wait()` raised `ConsentNotCompletedError` (an empty error parameter). 3: `200`, the success page with the MCP-client wording; `wait()` raised `InvalidGrantError: (invalid_grant) Malformed auth code.` 4: `uv run mcp-gee-sweet auth --no-browser`, `curl` with `Host: [x` got `200`, `text/html; charset=utf-8`, `mcp-gee-sweet: authorization received` with the terminal wording; the command exited 1 with `ERROR: InvalidGrantError: (invalid_grant) Malformed auth code.` No token file was created.

**Result (2026-12-10) ⚠️ PARTIAL — PR #1839 QA round 2 (Sky), `7090c9d3`; steps 2 and 3 only, since the fix changes the listener's bind** — 1 and 4: not run. 2: `200`, `text/html; charset=utf-8`, the cancelled page; `wait()` raised `ConsentNotCompletedError` (an empty error parameter). 3: `200`, the success page; `wait()` raised `InvalidGrantError: (invalid_grant) Malformed auth code.`

---

### TC-I81: `mcp-gee-sweet auth` shows the styled page after sign-in, success and cancelled (issue #1642) ⚠️ requires-oauth ⚠️ local-filesystem

**Playwright: required**

**Background:** until #1642 the terminal command ran google-auth-oauthlib's own callback server, which answers every callback as `text/plain`, so the browser showed one line of plain text whether the consent was approved or declined. It now runs the server's own listener (`auth._serve_consent(terminal=True)`), with the same two pages, worded for a terminal. `scripts/oauth_setup.py` goes through the same code.

**Setup:** run from the checkout under test, with its usual `CREDENTIALS_PATH` and a scratch `TOKEN_PATH` (`<scratch token>`) that doesn't exist yet. A browser signed in to the Google account (by hand, or Playwright under the `docs/qa/run.md` mutex).

**Action**
1. Run `uv run mcp-gee-sweet auth --no-browser` with its stdout redirected to a file. Read the URL from that file while the command waits, open it in the browser, and click **Cancel** on the consent screen.
2. Run it again the same way and approve every requested scope.
3. Run `uv run python scripts/oauth_setup.py`, redirected the same way, with a second scratch `TOKEN_PATH`. From the `OAUTH_URL:` line take `<port>` from `redirect_uri` and `<state>`, then `curl -s -D - "http://localhost:<port>/?error=access_denied&state=<state>"`.
4. With a third scratch `TOKEN_PATH`, run `BROWSER=/usr/bin/false uv run mcp-gee-sweet auth` (no `--no-browser`) in a terminal. While it waits, take `<port>` from the URL's `redirect_uri` and run `python3 -c "import socket; s = socket.socket(socket.AF_INET6); s.bind(('::1', <port>))"` from another shell. Then press Ctrl-C in the first.

**Checks**
- 1 and 2: the file holds `Please visit this URL to authorize this application: https://accounts.google.com/...` while the command is still waiting.
- 1: the browser renders a centered card, not raw HTML, titled `mcp-gee-sweet: consent not completed`, reading "The consent was declined or didn't finish, so mcp-gee-sweet did not get access. You may close this window and run the command again from your terminal." The command exits 1 with `ERROR: ConsentNotCompletedError: the consent was declined or didn't finish (the callback carried error=access_denied)` on stderr. `<scratch token>` doesn't exist.
- 2: the browser renders the card titled `mcp-gee-sweet: authorization received`, reading "mcp-gee-sweet received your authorization. You may close this window and go back to the terminal, where mcp-gee-sweet prints the result." The command exits 0, printing `Saved the token to <scratch token>.` The token file's mode is `0600`.
- 3: the URL line reached the file while the script waited; `curl` gets `200`, `Content-type: text/html; charset=utf-8` and the cancelled page of check 1. The script exits 1 with the same `ConsentNotCompletedError` line.
- 4: after the URL, stderr reads "Couldn't open a browser. Open the URL above in a browser on this machine, or press Ctrl-C to cancel.", and the command keeps waiting. The bind on `::1` fails with `Address already in use`. Ctrl-C prints `Cancelled.` with no traceback and exits 130.

**Cleanup:** delete the scratch tokens and output files. Don't revoke the grant: the team's other tokens share its OAuth client.

**Result (2026-12-10) ✅ PASS — PR #1839 QA round 1 (Sky), `b3284caa`; Playwright, account check passed (fixture doc title)** — The URL line was in each output file while the command waited. 1: **Cancel** on Google's consent screen gave a centered card titled `mcp-gee-sweet: consent not completed` with check 1's text (screenshot); exit 1 with the `ConsentNotCompletedError ... (the callback carried error=access_denied)` line; no token file. 2: **Allow** gave `mcp-gee-sweet: authorization received` with check 2's text; exit 0, `Saved the token to <scratch token>.`, mode `0600`. Google's screen listed only the Sheets scope, and the callback carried all five. 3: `curl` got `200`, `text/html; charset=utf-8` and the cancelled page; the script exited 1 with the same error line. Scratch token deleted.

**Result (2026-12-10) ⚠️ PARTIAL — PR #1839 QA round 2 (Sky), `7090c9d3`; steps 1, 3 and 4, real `CREDENTIALS_PATH`, scratch `TOKEN_PATH`s** — 1: Playwright, **Cancel** on Google's consent screen: the redirect to `localhost` reached the cancelled page with `::1` held by the command; exit 1 with the `ConsentNotCompletedError ... (the callback carried error=access_denied)` line. 2: not run (passed in round 1; the fix doesn't touch the exchange or the token write). 3: `curl` got `200`, `text/html; charset=utf-8` and the cancelled page in 0.2 s; the script exited 1 with the same line. 4: stderr had the "Couldn't open a browser. ..." line and the command kept waiting; binding `::1:<port>` failed with `Address already in use`; SIGINT printed `Cancelled.` with no traceback, exit 130. `scripts/oauth_setup.py` on SIGINT: the same. No token file was created.

**Result (2026-12-13, PR #1881 round 1, Kit) ⏭️ SKIP** — Steps 1 and 2 need an interactive browser consent (Cancel, then Allow), which this parallel shard doesn't run; #1621 changed nothing in this case. What did run, with no consent: step 3 (`scripts/oauth_setup.py`, scratch `TOKEN_PATH`): the `OAUTH_URL:` line was in the file while it waited; `curl` to `/?error=access_denied&state=<state>` got `HTTP/1.0 200 OK`, `Content-type: text/html; charset=utf-8` and the `mcp-gee-sweet: consent not completed` page with the declined text; exit 1 with `ERROR: ConsentNotCompletedError: the consent was declined or didn't finish (the callback carried error=access_denied)`; no token. Step 4 (`BROWSER=/usr/bin/false`, SIGINT to the process group as Ctrl-C): stderr `Couldn't open a browser. Open the URL above in a browser on this machine, or press Ctrl-C to cancel.`, still waiting; binding `::1` on the callback port failed `[Errno 48] Address already in use`; `Cancelled.`, exit 130, no traceback.

---

### TC-I82: the tools, names and parameters deprecated in ankylosaurus are gone (issue #1621)

**Background:** #1621 removed every tool, old tool name and old parameter name that ankylosaurus deprecated (29 tools, the `list_doc_comments`/`add_doc_comment` aliases, `doc_id` on the comment tools, `copy_sheet`'s `src_*`/`dst_*`). This checks that no path still reaches one: the tool list, `ENABLED_TOOLS`, the tool-search runners, and an old parameter name.

**Setup**
- `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. `TOOL_SEARCH` unset.
- The TC-I74 `mcp` SDK `stdio_client` + `ClientSession` script (lists tools, calls a tool by name with JSON arguments, prints `isError`, text and `instructions`), with server stderr written to a file.

**Action**
1. Start `uv run mcp-gee-sweet` through the script with `ENABLED_TOOLS=all`. List the tools, and read `server://auth-status`.
2. Restart with `ENABLED_TOOLS=list_doc_comments,get_sheet_formulas,add_rows,get_sheet_data`. List the tools.
3. Restart with `ENABLED_TOOLS=docs`. Call `run_tool` with `name="list_doc_comments"`, `arguments={"doc_id": "x"}`, then `run_read_tool` with `name="get_doc_content"`, `arguments={"doc_id": "x"}`, then `search_tools` with `query="get_doc_content"`.
4. On the step 1 server (restart it): call `list_file_comments` with `{"doc_id": "x"}`, and `copy_sheet` with `{"src_spreadsheet": "x", "src_sheet": "Sheet1"}`.

**Checks**
- 1: none of the removed names is listed: `get_sheet_formulas`, `duplicate_sheet`, `add_rows`, `add_columns`, `delete_rows`, `delete_columns`, `hide_rows`, `unhide_rows`, `hide_columns`, `unhide_columns`, `resize_rows`, `resize_columns`, `list_spreadsheets`, `search_spreadsheets`, `list_folders`, `list_recent_files`, `list_shared_with_me`, `unstar_file`, `share_spreadsheet`, `resolve_doc_comment`, `list_doc_comments`, `add_doc_comment`, `get_doc_content`, `get_doc_named_styles`, `insert_table_row`, `delete_table_row`, `insert_table_column`, `delete_table_column`, `create_header`, `create_footer`, `create_bookmark`. The count equals the `all` row of `docs/configuration.md`'s group table, and `instructions` is `Tools: every tool is loaded (<that count>), because ENABLED_TOOLS includes all.`, with no `deprecated aliases` clause. `tool_selection.deprecated_aliases` and `tool_selection.deprecated_tools` are both `[]`, and stderr has no `is deprecated` or `was renamed` line
- 2: `get_sheet_data` plus the three tool-search tools. stderr has an `ENABLED_TOOLS: ignoring ...` line naming `list_doc_comments`, `get_sheet_formulas` and `add_rows`, and no `was renamed` line
- 3: both runner calls are `isError` with text starting `No tool named '<name>'. Use search_tools`, and the search returns no entry with a removed name
- 4: both calls are `isError` as unexpected arguments (`doc_id`, `src_spreadsheet` and `src_sheet` named in the validation error), and nothing reaches Google

**Cleanup:** none.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — SDK stdio, worktree code. 1: `ENABLED_TOOLS=all` lists 126 tools (the `all` row), none of the 31 removed names; `instructions` `Tools: every tool is loaded (126), because ENABLED_TOOLS includes all.`; `tool_selection.deprecated_aliases` and `deprecated_tools` both `[]`; stderr has only the version and `Registered 126 of 126 tools from ENABLED_TOOLS=all.` lines (no `is deprecated`/`was renamed`). 2: `get_sheet_data` + the three; `ENABLED_TOOLS: ignoring list_doc_comments, get_sheet_formulas, add_rows, which name no tool or tool group. ...`, no `was renamed`. 3 (`docs`): `run_tool(list_doc_comments)` and `run_read_tool(get_doc_content)` both `is_error` with `No tool named '<name>'. Use search_tools to find one.` (after mcp's `Error executing tool <runner>:` prefix); `search_tools(query="get_doc_content")` returned `export_file`, `get_file_metadata`, `list_file_comments`, `list_files`, `list_revisions`, no removed name. 4: `list_file_comments({"doc_id": "x"})` and `copy_sheet({"src_spreadsheet", "src_sheet"})` both `is_error` validation errors naming `doc_id`, `src_spreadsheet` and `src_sheet` as `Extra inputs are not permitted`, before any API call. Extra probes: `ENABLED_TOOLS=list_doc_comments` and `ENABLED_TOOLS=get_doc_content` each register 0 tools + the three, with one `ignoring <name>` warning and `deprecated_aliases: []`; under `ENABLED_TOOLS=get_sheet_data`, `run_tool`/`run_read_tool` refuse `list_doc_comments`, `get_doc_content`, `list_spreadsheets`, `get_sheet_formulas` and `add_rows` the same way, `search_tools(query="list_doc_comments")` returns `list_file_comments` first and no removed name, and calling `get_doc_content` directly is `Unknown tool: get_doc_content`. Side observation: the generated `docs/configuration.md` group table still describes `all` as "Every tool, plus the deprecated alias of each recently renamed tool"; triaged as accurate, since #1621 keeps the alias mechanism and `RENAMED_TOOLS` is merely empty now.

### TC-I83: `LOG_FILE` is created owner-only, refuses another user's or a hard-linked file, and keeps `/dev/stderr` as a pipe or a file (issues #1874, #1892) ⚠️ local-filesystem ⚠️ requires-fresh-interpreter

**Background:** `server._log_stream` opens `LOG_FILE`/`ACCESS_LOG_FILE` at import when `DEBUG_LEVEL` is set. A new log file is created `0600`, not `0644`, and an existing one of the user's that others could read is set to `0600` with one startup line (PR #1900 round 1). A regular file another user owns, or one with a second hard link, stops startup with one `refusing LOG_FILE "<path>": <reason>` line on stderr and exit status 1. The process's own stderr is kept whatever it is: `/dev/stderr` is a pipe or a regular file when stderr is one, which #1871's first version refused. Stdout is kept the same way only outside stdio, where it isn't the JSON-RPC channel, and the match is read before the open, so a closed fd 2 can't make the log file itself count as stderr (PR #1900 round 1). Once the file is accepted, `O_NONBLOCK` is cleared, unless the process's own stderr was already non-blocking.

**Setup**
- Run every command from the branch's worktree, with `umask 022` in the shell.
- A scratch directory `<scratch>` (e.g. `mktemp -d`).
- `<probe>` is this command, which imports the server the way startup does, logs one line and prints whether the log's stream blocks:
  `uv run python -c "import logging, os; from mcp_gee_sweet import server; logging.getLogger('mcp_gee_sweet').warning('TC-I83 marker'); h = [x for x in logging.getLogger('mcp_gee_sweet').handlers if getattr(x.stream, 'name', None) not in ('<stderr>',)]; print('blocking', os.get_blocking(h[-1].stream.fileno()))"`
- Every command sets `DEBUG_LEVEL=INFO` and `ACCESS_LOG_FILE=` (empty) on its own command line, since a slot's `.env` may set them.

**Action**
1. `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/new.log <probe>`, then `ls -l <scratch>/new.log` and `cat <scratch>/new.log`.
2. `printf 'before\n' > <scratch>/target.txt && ln <scratch>/target.txt <scratch>/hard.log`, then `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/hard.log uv run mcp-gee-sweet < /dev/null; echo "exit $?"`, then `cat <scratch>/target.txt`.
3. `sudo touch /tmp/tc-i83-foreign.log && sudo chown nobody /tmp/tc-i83-foreign.log && sudo chmod 666 /tmp/tc-i83-foreign.log`, then `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=/tmp/tc-i83-foreign.log uv run mcp-gee-sweet < /dev/null; echo "exit $?"`, then `sudo cat /tmp/tc-i83-foreign.log`. Without `sudo` on the QA machine, skip this step and record SKIP for it (covered by `tests/test_server.py::TestLogStream::test_a_log_file_owned_by_another_user_is_refused`).
4. Stderr a pipe: `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=/dev/stderr <probe> 2>&1 | cat; echo "exit ${pipestatus[1]}"` (zsh; in bash, `${PIPESTATUS[0]}`).
5. Stderr a regular file: `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=/dev/stderr <probe> 2> <scratch>/err.txt; echo "exit $?"`, then `cat <scratch>/err.txt`.
6. The same as step 4 with `ACCESS_LOG_FILE=/dev/stderr LOG_FILE=` and `mcp_gee_sweet.access` in place of `mcp_gee_sweet` in `<probe>`'s logger name.
7. A symlink to a regular file is still refused: `ln -s <scratch>/target.txt <scratch>/link.log`, then `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/link.log uv run mcp-gee-sweet < /dev/null; echo "exit $?"`.
8. An earlier version's world-readable log: `printf 'old\n' > <scratch>/old.log && chmod 644 <scratch>/old.log`, then `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/old.log <probe> 2> <scratch>/err8.txt`, then `ls -l <scratch>/old.log`, `cat <scratch>/err8.txt` and `cat <scratch>/old.log`.
9. A link to `/dev/stdout` under stdio (the probe's own argv has no `--transport`, so it reads as stdio): `ln -s /dev/stdout <scratch>/out.log`, then `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/out.log <probe> | cat; echo "exit ${pipestatus[1]}"`.
10. The same link outside stdio: the step 9 command with ` --transport sse` added at the end of `<probe>`, after its closing quote.
11. Stderr closed: `DEBUG_LEVEL=INFO ACCESS_LOG_FILE= LOG_FILE=<scratch>/link.log <probe> 2>&-; echo "exit $?"`, then the same with `LOG_FILE=<scratch>/hard.log`, then `cat <scratch>/target.txt`. (Run steps 2 and 7 first, so both links exist.)

**Checks**
- 1: mode `-rw-------`; the file holds the `TC-I83 marker` line; the probe prints `blocking True`
- 2: stderr has `refusing LOG_FILE "<scratch>/hard.log": the file has more than one hard link`, no traceback; `exit 1`; `target.txt` still reads `before` alone
- 3: stderr has `refusing LOG_FILE "/tmp/tc-i83-foreign.log": the file is owned by another user`, no traceback; `exit 1`; the file is empty
- 4, 5 and 6: no `refusing` line; `exit 0`; the `TC-I83 marker` line appears in the piped output (4, 6) or `err.txt` (5); the probe prints `blocking True`
- 7: `refusing LOG_FILE "<scratch>/link.log": the path is a symlink`; `exit 1`; `target.txt` still reads `before` alone
- 8: mode `-rw-------`; `err8.txt` has one `INFO mcp_gee_sweet.server.version` line ending `LOG_FILE "<scratch>/old.log" was readable or writable by other users (mode 0o644); set it to 0600`; `old.log` holds `old` followed by the `TC-I83 marker` line
- 9: `refusing LOG_FILE "<scratch>/out.log": the path is a symlink` on stderr; `exit 1`; no `TC-I83 marker` line in the piped output
- 10: no `refusing` line; `exit 0`; the `TC-I83 marker` line in the piped output
- 11: both runs `exit 1` (the refusal line goes to the closed stderr, so nothing prints); `target.txt` still reads `before` alone

**Cleanup:** `rm -r <scratch>`; `sudo rm /tmp/tc-i83-foreign.log` if step 3 ran.

**Result (2026-12-15, PR #1900 round 1, Kit) ⚠️ PARTIAL** — macOS, fresh interpreters at f4172ec3, `umask 022`. 1: `-rw-------`, marker line in the file, `blocking True`. 2: `refusing LOG_FILE "<scratch>/hard.log": the file has more than one hard link`, no traceback, `exit 1`, `target.txt` reads `before` alone. 3: not run, since the QA session has no `sudo` (covered by the unit test the step names). 4 and 6: no `refusing` line, `exit 0`, marker in the piped output, `blocking True`. 5: `exit 0`, marker in `err.txt`, `blocking True`. 7: `refusing LOG_FILE "<scratch>/link.log": the path is a symlink`, `exit 1`, `target.txt` unchanged. Every check that ran was met; step 3's checks didn't run. Two script probes outside the case's checks found defects, both sent back on PR #1900 round 1: with fd 2 closed, a `LOG_FILE` symlinked or hard-linked to a victim file was accepted (`accepted fd=2`) and the log line was appended to the victim, and with stdout a pipe, a `LOG_FILE` symlinked to `/dev/stdout` was accepted and the log line landed in stdout, which is the JSON-RPC channel under stdio.

**Result (2026-12-15, PR #1900 round 2, Kit) ⚠️ PARTIAL** — macOS, fresh interpreters at 002af973, `umask 022`. 1: `-rw-------`, marker line in the file, `blocking True`. 2: `the file has more than one hard link`, `exit 1`, `target.txt` reads `before` alone. 3: not run, since the QA session has no `sudo` (covered by the unit test the step names). 4 and 6: no `refusing` line, `exit 0`, marker in the piped output, `blocking True`. 5: `exit 0`, marker in `err.txt`, `blocking True`. 7: `the path is a symlink`, `exit 1`, `target.txt` unchanged. 8: `-rw-------`; `err8.txt` has the one `INFO mcp_gee_sweet.server.version ... was readable or writable by other users (mode 0o644); set it to 0600` line; `old.log` holds `old` and then the marker. 9: `refusing LOG_FILE "<scratch>/out.log": the path is a symlink`, `exit 1`, no marker on stdout. 10: no `refusing` line, `exit 0`, marker in the piped output. 11: both runs `exit 1`, and `target.txt` still reads `before` alone. Every check that ran was met; step 3's checks didn't run. Round 1's script probes, rerun at this head, refused the symlink and the hard link with fd 2 closed, left the victim unchanged, and refused the `/dev/stdout` link under stdio (`--transport sse` accepts it, as documented). Further probes: an existing `0600` log is left alone with no line; a dangling symlink is refused and its target isn't created; with fd 2 closed, a missing log is created `0600` at fd 2 and accepted; a directory is refused (`Is a directory`).

**Result (2026-12-15, PR #1900 round 3, Kit) ⚠️ PARTIAL** — macOS, fresh interpreters at 4ae060f8, `umask 022`. Steps 1, 2, 4–11 met every check, with the same outputs as round 2: 1 `-rw-------`; 2 and 7 refused, `exit 1`, `target.txt` `before`; 4–6 and 10 `exit 0`, marker present, `blocking True`; 8 `0o644` → `-rw-------` with the one version-logger line; 9 `the path is a symlink`, `exit 1`; 11 both `exit 1`, `target.txt` `before`. Step 3 not run (no `sudo`; covered by the named unit test). Probes rerun at this head with the single `O_CREAT | O_NOFOLLOW` open that replaced `_open_log`: a dangling symlink is still refused as `the path is a symlink` and its target isn't created on POSIX; fd-2-closed symlink and hard link refused, victim unchanged; `/dev/stdout` link refused under stdio; existing `0600` log untouched; directory refused. Windows' leftover empty target for a dangling link swapped in mid-open is a documented known limitation (`docs/known-limitations.md`, "On Windows, a link swapped in at startup can leave an empty file behind"), not verified live here (no Windows host); the Windows CI test covers its refusal.

### TC-I84: `server://auth-status` lists every tool that creates a file under `no_drive_storage_quota` (issues #517, #1010) ⚠️ requires-fresh-interpreter

**Background:** `_SA_LIMITATIONS` was a hand-kept list, and tools that create files were left off it: `export_revision` (a Google Doc's revision goes through a temporary Doc), `create_doc_from_file`, `import_csv_to_sheet` and `insert_local_images`. Each tool now names its category at its own decorator, and the lists are built from those. Each category's reason text says which tools are limited and how; `write_doc_content`, `update_doc_from_file` and `insert_inline_image` fail only for an image they upload, so they're named in the reason, not listed. `create_folder` and `create_shortcut` aren't listed: a folder and a shortcut hold no content, and this case checks that a service account can make them.

**Setup**
- A scratch directory `<scratch>` under `$CLAUDE_JOB_DIR/tmp`.
- An `mcp` SDK `stdio_client` + `ClientSession` script that spawns `uv run mcp-gee-sweet` from this worktree with the given env, reads `server://auth-status`, and can call a tool, printing its result.
- A service-account key with no `DRIVE_FOLDER_ID` (so a create lands in the service account's own My Drive), and the same key with `DRIVE_FOLDER_ID` set to a Shared Drive folder the account can write to.

**Action**
1. Spawn the server with `AUTH_METHOD=service_account`, `ENABLED_TOOLS=all`, `DRIVE_FOLDER_ID` unset. Read `server://auth-status`.
2. Same server, `AUTH_METHOD=adc` with `GOOGLE_APPLICATION_CREDENTIALS` set to the same key. Read `server://auth-status`.
3. Back on step 1's server (no `DRIVE_FOLDER_ID`): call `create_folder` with `name="zz-892-sa-folder"`, then `create_shortcut` with `target_file_id=<the new folder's ID>` and `name="zz-892-sa-shortcut"`.
4. On the server with `DRIVE_FOLDER_ID` set to the Shared Drive folder: call `create_folder` with `name="zz-892-sa-folder"`.

**Checks**
- 1: `is_service_account_identity: true`. The `no_drive_storage_quota` entry's `tools` is exactly `copy_file`, `create_doc`, `create_doc_from_file`, `create_spreadsheet`, `export_revision`, `import_csv_to_sheet`, `insert_local_images`, `sync_folder`, `upload_file`, `upload_local_file`, `upload_local_folder` (sorted). `no_personal_drive_identity` is `["transfer_ownership"]`; `no_user_mailbox` is the Gmail tools (TC-I31). `limited_tools` is the three entries' tools in that order, flattened.
- 1: the storage `reason` says `export_revision` is limited only for a Google Doc's revision, names `write_doc_content`, `update_doc_from_file` and `insert_inline_image` as failing only for an uploaded image, and still has the `sync_folder` upload/bidirectional caveat (TC-I28). Each entry's `alternatives` starts `Switch to OAuth (CREDENTIALS_PATH)`; the storage one also offers ADC.
- 2: `auth_method: "adc"`, `is_service_account_identity: true`, the same `limited_tools`, and the storage `alternatives` says to point ADC at a user credential instead of "or ADC" (TC-I30).
- 3: record whether each call succeeds or fails with the service account's storage-quota error. Both succeeding confirms they're rightly left out. If either fails with the quota error, it's a finding: the tool belongs in `no_drive_storage_quota` (`tests/test_sa_limitations.py`'s `CREATE_SITES` gives the reason it isn't).
- 4: the folder is created in the Shared Drive folder.

**Cleanup:** delete every `zz-892-sa-*` item steps 3 and 4 created (as the service account: `delete_file` with each ID), and `<scratch>`.

**Result (2026-12-16) ✅ PASS — PR #1914 QA round 1 (Kit) @ ada96ca2, fresh stdio servers from the worktree.** 1 (`service_account`, `DRIVE_FOLDER_ID` set empty): `is_service_account_identity: true`; `no_drive_storage_quota` is exactly the 11 tools, sorted; `no_personal_drive_identity` is `["transfer_ownership"]`; `no_user_mailbox` is the 16 Gmail tools; `limited_tools` equals the three entries flattened in order. The storage reason names `export_revision`'s Google-Doc-only scope, `write_doc_content`/`update_doc_from_file`/`insert_inline_image` as failing only for an uploaded image, and keeps the `sync_folder` caveat; every `alternatives` starts "Switch to OAuth (CREDENTIALS_PATH)", the storage one "… or ADC for full tool coverage." 2 (`adc`, `GOOGLE_APPLICATION_CREDENTIALS` = the same key): `auth_method: "adc"`, `is_service_account_identity: true`, the same `limited_tools`, storage `alternatives` "… or point ADC at a real user credential … instead of a service-account-backed one." 3: `create_folder` and `create_shortcut` both succeeded, parent the service account's own `My Drive` (confirmed with `get_file_metadata` on the parent), so leaving them unlisted is right. 4 (`DRIVE_FOLDER_ID` = the Shared Drive from `.env`): `create_folder` succeeded with `parent` equal to that ID. Cleanup: all three items trashed as the service account.

### TC-I85: `server://auth-status` says which tool list the reading client got (issue #1753) ⚠️ requires-fresh-interpreter

**Background:** With `ENABLED_TOOLS` unset, a client on the lazy-loading list (`claude-code`) lists every tool and any other lists `default` (#1751), but only a log line said which, and under stdio that rarely reaches anyone. `tool_selection` now carries `default_source` (`explicit`, `per_client_all` or `per_client_default`), `client_name` (the reading client's `clientInfo.name`, or `null`), and, for `per_client_default` only, a `hint` on reaching the other tools. It's read from the request that reads the resource, so each session over HTTP sees its own.

**Setup**
- `DEBUG_LEVEL` and `LOG_FILE` set empty, since a slot's `.env` may set them. A scratch directory `<scratch>` under `$CLAUDE_JOB_DIR/tmp`.
- An `mcp` SDK script whose client sends a chosen `clientInfo.name` and prints auth-status's `tool_selection`.

**Action**
1. stdio, `ENABLED_TOOLS` unset: spawn the server through the SDK client with `clientInfo.name` `claude-code` and read `server://auth-status`; again with `cursor`.
2. stdio, `ENABLED_TOOLS` unset, `TOOL_SEARCH=off`: same, with `cursor`.
3. stdio, `ENABLED_TOOLS=all`: same, with `cursor`.
4. HTTP: start `uv run mcp-gee-sweet --transport streamable-http` (loopback, a free `PORT`, `ENABLED_TOOLS` unset). Open two sessions at once from the SDK, one as `claude-code` and one as `cursor`, and read `server://auth-status` in each. Stop the server.
5. If the SDK client can connect on the 2026-07-28 protocol without `clientInfo`, do so over stdio with `ENABLED_TOOLS` unset and read `server://auth-status`. Otherwise record that this step couldn't run.

**Checks**
- 1: `claude-code` gets `default_source: "per_client_all"`, `client_name: "claude-code"` and no `hint`. `cursor` gets `default_source: "per_client_default"`, `client_name: "cursor"`, and a `hint` that starts `Client 'cursor' isn't on the lazy-loading list (claude-code)`, says to set `ENABLED_TOOLS=all`, and names `search_tools`.
- 2: `per_client_default`, and the `hint` doesn't mention `search_tools` (none are registered).
- 3: `default_source: "explicit"`, `client_name: "cursor"`, no `hint`.
- 4: each session reads its own client: `claude-code` gets `per_client_all`, `cursor` gets `per_client_default` with the `hint`.
- 5: `client_name: null`, `default_source: "per_client_default"`, and the `hint` starts `This client sent no name`.
- `docs/configuration.md`'s "Default tool set per client" describes the three fields.

**Cleanup:** stop any server still running and delete `<scratch>`.

**Result (2026-12-16) ✅ PASS — PR #1914 QA round 1 (Kit) @ ada96ca2, OAuth, servers spawned from the worktree.** 1: `claude-code` → `per_client_all`, `client_name: "claude-code"`, no `hint`; `cursor` → `per_client_default`, `client_name: "cursor"`, `hint` "Client 'cursor' isn't on the lazy-loading list (claude-code), so it lists the default tool group. Set ENABLED_TOOLS=all and restart to list every tool. Until then, search_tools finds the others, and run_read_tool or run_tool runs them." 2: `per_client_default`, the hint ends after "list every tool." with no `search_tools`. 3: `explicit`, `client_name: "cursor"`, no `hint`. 4: `--transport streamable-http` on a free loopback port, two concurrent sessions on each of `legacy` and `2026-07-28`: `claude-code` → `per_client_all`, `cursor` → `per_client_default` with the hint, in every session. 5: the SDK `Client` always sends a name (`mcp` by default), so this ran as a raw stdio JSON-RPC `resources/read` carrying only the protocol-version and client-capabilities `_meta` keys: `client_name: null`, `per_client_default`, hint starts "This client sent no name". `docs/configuration.md` line 143 describes all three fields.

### TC-I86: the access log records a returned `{"error": ...}` as 500 (issue #579) ⚠️ requires-fresh-interpreter ⚠️ local-filesystem

**Background:** Many tools report a failure, a Google API outage included, by returning `{"error": ...}` instead of raising, and `_timed` logged those calls as 200, so an access log watched for non-200 lines missed them. They now log 500 and the caller still gets the same dict. A per-item failure inside a successful result still logs 200.

**Setup**
- A scratch directory `<scratch>` under `$CLAUDE_JOB_DIR/tmp`.
- A spreadsheet from the QA fixtures (`<spreadsheet_id>`, any sheet name `<sheet>` in it).
- An `mcp` SDK `stdio_client` script that spawns `uv run mcp-gee-sweet` from this worktree with `DEBUG_LEVEL=INFO`, `ENABLED_TOOLS=all` and `ACCESS_LOG_FILE=<scratch>/access.log`, calls the tools below, and prints each result.
- Steps 5–7 (added in PR #1914 round 2) use a second server the same way but with `ENABLED_TOOLS=default` and `ACCESS_LOG_FILE=<scratch>/access-default.log`, so the tool-search runners are registered.

**Action**
1. `list_sheets` with `spreadsheet_id=<spreadsheet_id>`.
2. `rename_sheet` with `spreadsheet=<spreadsheet_id>`, `sheet="zz-892-no-such-tab"`, `new_name="zz-892-renamed"`.
3. `get_multiple_spreadsheet_summary` with `spreadsheet_ids=["<spreadsheet_id>", "zz-892-no-such-spreadsheet"]`.
4. Read `<scratch>/access.log`.
5. On the `ENABLED_TOOLS=all` server: `find_in_spreadsheet` with `spreadsheet_id=<spreadsheet_id>`, `query="zz"`, `sheet="zz-892-no-such-tab"`; then `list_events` with `calendar_id="zz-892-no-such-calendar@group.calendar.google.com"`. Read `<scratch>/access.log` again.
6. On the `ENABLED_TOOLS=default` server: `run_tool` with `name="rename_sheet"`, `arguments={"spreadsheet": "<spreadsheet_id>", "sheet": "zz-892-no-such-tab", "new_name": "zz-892-renamed"}`; then `run_read_tool` with `name="list_revisions"`, `arguments={"file_id": "<spreadsheet_id>"}` (a hidden read-only tool: `list_sheets` is in `default`, so the runner refuses it as one to call directly).
7. Read `<scratch>/access-default.log`.

**Checks**
- 2 returns `{"error": "Sheet 'zz-892-no-such-tab' not found"}`, unchanged by the logging.
- 3 returns a list with one entry per ID, the second carrying its own `error`.
- 4: three lines, in order: `"TOOL list_sheets" 200`, `"TOOL rename_sheet" 500`, `"TOOL get_multiple_spreadsheet_summary" 200`.
- 5: `find_in_spreadsheet` returns `[{"error": "Sheet 'zz-892-no-such-tab' not found"}]` and `list_events` a one-entry list holding only an `error`; their two new lines are `"TOOL find_in_spreadsheet" 500` and `"TOOL list_events" 500`.
- 6: `run_tool` returns `{"error": "Sheet 'zz-892-no-such-tab' not found"}`, unchanged; `run_read_tool` returns the spreadsheet's revisions.
- 7: two lines, in order: `"TOOL run_tool" 500`, `"TOOL run_read_tool" 200`.

**Cleanup:** delete `<scratch>`.

**Result (2026-12-16) ✅ PASS — PR #1914 QA round 1 (Kit) @ ada96ca2, fresh stdio server from the worktree, OAuth.** 1: `list_sheets` returned the fixture's tabs. 2: `rename_sheet` returned `{"error": "Sheet 'zz-892-no-such-tab' not found"}`, unchanged, not marked `isError`. 3: a 2-entry list, the first the fixture's summary, the second carrying `error`. 4: access log lines in order `"TOOL list_sheets" 200`, `"TOOL rename_sheet" 500`, `"TOOL get_multiple_spreadsheet_summary" 200`. Outside this case's steps, the same run also showed two paths that still log 200 for a returned error (round 1's send-backs): `list_events` on a calendar that doesn't exist returns `[{"error": "<HttpError 404 …>"}]` and `find_in_spreadsheet` on a missing tab returns `[{"error": …}]`, both logged 200; under `ENABLED_TOOLS=default`, `run_tool` with `name="rename_sheet"` on a missing tab returns the same `{"error"}` and logs `"TOOL run_tool" 200`.

**Result (2026-12-16) ✅ PASS — PR #1914 QA round 2 (Kit) @ 481bef16, fresh stdio servers from the worktree, OAuth.** 1–4: as round 1 (`list_sheets` 200, `rename_sheet` 500, `get_multiple_spreadsheet_summary` 200, its second entry carrying `error`). 5: `find_in_spreadsheet` returned `[{"error": "Sheet 'zz-892-no-such-tab' not found"}]` and `list_events` `[{"error": "<HttpError 404 …>"}]`; logged `"TOOL find_in_spreadsheet" 500`, `"TOOL list_events" 500`. 6–7: step 6 as first written ran `run_read_tool` on `list_sheets`, which `default` lists, so the runner refused it ("already one of this server's tools: call it directly", logged 500); corrected this round to `list_revisions`. As corrected: `run_tool` → `{"error": "Sheet 'zz-892-no-such-tab' not found"}` unchanged, `run_read_tool` → the spreadsheet's revisions; log `"TOOL run_tool" 500`, `"TOOL run_read_tool" 200`. Also probed under `ENABLED_TOOLS=default`: `run_read_tool` on `list_calendar_acl` and `get_calendar` for a missing calendar → 500; on `get_multiple_spreadsheet_summary` with one bad ID (per-item error beside data) → 200; `run_tool` on `list_calendar_acl` for a missing calendar → 500.

### TC-I87: a cache file locked by another process falls back to `:memory:` with a warning, and the file survives (issue #1919) ⚠️ local-filesystem ⚠️ requires-fresh-interpreter

**Background:** When the cache DB's open fails with "database is locked", `cache._open` neither retries it (#1891) nor runs the corruption check, and falls back to an in-memory cache. #1895 made that fallback silent; it now logs one warning. The Windows UNC half of #1919 (`file:////server/share/...` in the corruption check's read-only URI) can't be reached on the QA machine and is covered by `tests/test_cache.py::TestOpenDeletesOnlyAnUnusableFile::test_the_read_only_uri_keeps_a_unc_server_out_of_the_authority` and `test_sqlite_accepts_the_unc_uri`.

**Setup**
- A scratch directory `<scratch>` under `$CLAUDE_JOB_DIR/tmp`, empty.
- `<scratch>/hold.py`, which creates the DB and holds an exclusive lock on it:
  `import sqlite3, sys, time; c = sqlite3.connect(sys.argv[1], isolation_level=None); c.execute("CREATE TABLE IF NOT EXISTS t (x)"); c.execute("BEGIN EXCLUSIVE"); print("held", flush=True); time.sleep(120)`
- An `mcp` SDK `stdio_client` script that spawns `uv run mcp-gee-sweet` from this worktree with `CACHE_DB_PATH=<scratch>/cache.db`, `DEBUG_LEVEL=INFO` and `LOG_FILE=<scratch>/server.log`, calls `list_sheets` with `spreadsheet_id=<spreadsheet_id>` (a QA fixture spreadsheet), and prints the result.

**Action**
1. Run `python3 <scratch>/hold.py <scratch>/cache.db` in the background and wait for `held`.
2. While it holds the lock, run the SDK script.
3. Stop the holder. Run `ls -l <scratch>/cache.db` and `python3 -c "import sqlite3; print(sqlite3.connect('<scratch>/cache.db').execute('SELECT name FROM sqlite_master').fetchall())"`.
4. Read `<scratch>/server.log`.

**Checks**
- 2: `list_sheets` returns the fixture's tabs (the in-memory cache serves the call), after roughly 5 s of lock wait.
- 3: `cache.db` still exists and still holds the holder's table `t`: it was neither deleted nor recreated.
- 4: exactly one line `Cache open failed (database is locked), another connection holds the file, not retrying or deleting it, falling back to :memory:` per cache opened during the call, and no `deleted and retrying` or `passes quick_check` line. On `develop` before this fix, step 4 shows no `Cache open failed` line at all.

**Cleanup:** stop the holder if it's still running; delete `<scratch>`.

**Result (2026-12-16) ✅ PASS — PR #1923 QA round 1 (Sky) @ 319e4ff0, fresh stdio server from the worktree, OAuth.** 2: `list_sheets` returned the fixture's three tabs (`Sales`, `Notes & Misc`, `Empty`), not `is_error`; the call took 9.5 s end to end, of which the lock wait was about 5.2 s (`_connect` timed alone against the held file in a fresh interpreter: 5.15 s), the rest server start and auth. 3: `cache.db` still present, `0600`, and `sqlite_master` still lists `t`. 4: `server.log` holds exactly one `Cache open failed (database is locked), another connection holds the file, not retrying or deleting it, falling back to :memory:` line (one cache opened during the call), then `"TOOL list_sheets" 200`; no `deleted and retrying` or `passes quick_check` line.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 1 (Sky) @ 1ed5f50c, macOS, fresh stdio server from the worktree.** The lock was held by the driver process instead of `hold.py`. 2: `list_sheets` returned normally; the call took 10.9 s, with three other test servers starting at the same time, so the lock wait wasn't timed on its own. 3: `cache.db` still holds only table `t`. 4: exactly one `Cache open failed (database is locked), another connection holds the file, not retrying or deleting it, falling back to :memory:` line; no `deleted and retrying` or `passes quick_check`.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 2 (Sky) @ 3aa50fa8, same driver as round 1.** `list_sheets` returned normally, `cache.db` still holds only table `t`, and the log has exactly one `Cache open failed (database is locked) ... falling back to :memory:` line and no delete line.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 3 (Sky) @ 4b0a5ba1, same driver as round 1.** Same results as round 2.

---

### TC-I88: the bundle's Gmail sending setting reaches the server, and only `direct` sends at once (issue #1397) ⚠️ requires-oauth

**Background:** `manifest.json` maps an optional `user_config` key, `gmail_send` (a string, default `confirm`), to `GMAIL_SEND`. Before, a bundle user stayed on `confirm` with no way to change it, and Claude Desktop doesn't show the confirmation form. `scripts/qa_launch_mcpb.py`'s client can't show a form either, so under `confirm` it gets the same held draft.

**Setup**
- This slot's OAuth client JSON, `<client.json>`, and an empty scratch directory, `<scratch>`, under `$CLAUDE_JOB_DIR/tmp`. Copy this slot's token to `<scratch>/home/.mcp-gee-sweet-token.json` (mode `0600`), or add `--wait-for-consent` to step 2 and approve the link.
- `{QA+tag}` is as in `gmail.md` "Conventions".
- Below, `launch <subject>` stands for `uv run python scripts/qa_launch_mcpb.py dist/mcp-gee-sweet-<version>.mcpb --credentials <client.json> --home <scratch>/home --tool send_message --tool-args '{"to": ["{QA+tc-i88}"], "subject": "<subject>", "body": "test"}'`.

**Action**
1. `uv run python scripts/build_mcpb.py --smoke`
2. `launch "[mcp-qa:tc-i88] default"`
3. `launch "[mcp-qa:tc-i88] direct" --config gmail_send=direct`
4. `launch "[mcp-qa:tc-i88] unknown" --config gmail_send=yes`, stderr captured.
5. `list_messages` with `query` `in:sent subject:tc-i88`, and `list_drafts` with `query` `subject:tc-i88`.

**Checks**
- 1: `Manifest schema validation passes!` and the `smoke:` line
- 2: `env` shows `GMAIL_SEND` `confirm`; the result has `sent: false`, `reason: no_elicitation` and a `draft_id`
- 3: `env` shows `GMAIL_SEND` `direct`; the result has `sent: true`, label `SENT` and no `draft_id`
- 4: the result has `sent: false`, as in 2, and stderr has `Ignoring GMAIL_SEND='yes': expected confirm or direct; using confirm`
- 5: only the `direct` message was sent; the drafts are `default` and `unknown`

**Cleanup:** trash the sent message, delete both drafts, then delete `<scratch>`.

**Result (2026-12-19) ✅ PASS — PR #1947 QA round 1 (Kit) @ 80e22bea, built 0.9.7 bundle, OAuth.** 1: the manifest validated and `smoke: bundle installs and imports as mcp-gee-sweet 0.9.7`. 2: `GMAIL_SEND` `confirm`; `sent: false`, `reason: no_elicitation`, a `draft_id`. 3: `GMAIL_SEND` `direct`; `sent: true`, labels `UNREAD`, `SENT`, `INBOX`, no `draft_id`. 4: `sent: false` with a `draft_id`, and stderr had the `Ignoring GMAIL_SEND='yes'` line. 5: one sent message (`direct`) and two drafts (`default`, `unknown`). Steps 2–4 ran at the same time, each with its own `--home`, since the script replaces `<home>/ext` on every launch.

---

### TC-I89: Docker Compose passes `ENABLED_TOOLS` to the container, and a value only in `src/mcp_gee_sweet/.env` still works (issue #1369) ⚠️ local-filesystem

**Background:** `docker-compose.yml` didn't name `ENABLED_TOOLS`, so a value in the `.env` next to it was silently ignored. It's now named with no `=`: Compose sets it in the container only when the shell or that `.env` sets it, so a value in `src/mcp_gee_sweet/.env` is read otherwise. `DRIVE_FOLDER_ID` was passed as `""` when unset, which hid a value in `src/mcp_gee_sweet/.env`; it's named the same way now. Steps 1–3 need only the `docker compose` CLI; steps 4–5 need a running Docker daemon.

**Setup**
- `ENABLED_TOOLS` and `DRIVE_FOLDER_ID` unset in the shell. Port 47000 free: don't stop a container you didn't start.
- Back up this worktree's `.env` and `src/mcp_gee_sweet/.env` if they exist. "`.env`" below is the one next to `docker-compose.yml`; keep its other lines and make sure it sets `MCP_SERVER_TOKEN`.
- For steps 4–5, `service_account.json` at the worktree root. The startup line needs no Google access, so a file holding `{}` is enough if there's none.

**Action**
1. With no `ENABLED_TOOLS` or `DRIVE_FOLDER_ID` line in `.env`: `docker compose config --format json`
2. Add `ENABLED_TOOLS=sheets` to `.env`, and repeat.
3. Change the line to `ENABLED_TOOLS=` and repeat.
4. Set `.env` to `ENABLED_TOOLS=sheets` and `src/mcp_gee_sweet/.env` to `ENABLED_TOOLS=calendar`. `docker compose up -d --build`, then `docker compose logs mcp-gee-sweet`.
5. Remove the line from `.env`, `docker compose up -d`, then read the logs again.

**Checks**
- 1: `ENABLED_TOOLS` and `DRIVE_FOLDER_ID` are `null` (not set in the container), not `""`
- 2: `ENABLED_TOOLS` is `sheets`
- 3: `ENABLED_TOOLS` is `""`, which the docs say counts as setting it
- 4: the startup line naming the loaded tools names `sheets`, not `calendar`
- 5: the container is recreated, and its startup line names `calendar`

**Cleanup:** `docker compose down`, restore both `.env` files, and delete `service_account.json` if you made it.

**Result (2026-12-19) ✅ PASS — PR #1947 QA round 1 (Kit) @ 80e22bea, Docker 28.3.3, Compose 2.39.2, in a scratch copy of the head with dummy credentials rather than the worktree.** 1: both `null`. 2: `sheets`. 3: `""`. `develop`'s file, for comparison: `ENABLED_TOOLS` absent with it set in `.env`, and `DRIVE_FOLDER_ID` `""` when unset. 4: `Registered 31 of 132 tools from ENABLED_TOOLS=sheets`. 5: the container was recreated and logged `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. Also checked: after changing `src/mcp_gee_sweet/.env` to `docs`, `docker compose restart` logged `ENABLED_TOOLS=docs`, as the client setup page says.

---

### TC-I90: an image built with Docker Compose holds no credentials or local files (issue #1948) ⚠️ local-filesystem

**Background:** the Dockerfile's builder stage, which `docker-compose.yml` runs, does `COPY . .`, and `.dockerignore` left out only the `.env` at the repo root. A built image held `service_account.json` and `src/mcp_gee_sweet/.env`. `.dockerignore` now lists everything `.gitignore` does, and copies of the credential files under other names. OAuth files at the repo root used to reach the container only through that `COPY`, so they now go in `src/mcp_gee_sweet/`, which Compose mounts. Needs a running Docker daemon.

**Setup**
- `<scratch>`: a new clone of the head under test, outside the worktree. Clone it (`git clone`), don't copy the worktree: the build reads `.git` for the version, and a worktree's `.git` is only a pointer file.
- Port 47000 free: don't stop a container you didn't start.
- In `<scratch>`, create these files with dummy contents, never real credentials: `service_account.json` (`{}`), `credentials.json`, `token.json`, `.mcp.json`, `src/mcp_gee_sweet/.env` (`ENABLED_TOOLS=calendar`), `.claude/settings.local.json`, `.claude/worktrees/x/service_account.json`, `.claude/worktrees/x/src/mcp_gee_sweet/.env`, `.workspace/x.json`, `logs/x.log`, and `.env` (`MCP_SERVER_TOKEN=dummy-token`).
- Also create these copies, as dummies too: `.env.bak`, `src/mcp_gee_sweet/.env.local`, `src/mcp_gee_sweet/..env.sync.123`, `credentials-prod.json`, `client_secret_123.json`, `token.json.bak`, `service_account-prod.json`, `.mcp.json.bak`, `prod.env`, `service-account.json`, `.token.json.swp`, `prod-credentials.json`, `Client_Secret.json`, `my-project-1a2b3c4d5e6f.json`, `my-project-1a2b3c4d5e6f.json.bak`.

**Action** (all in `<scratch>`)
1. `docker compose -p tc-i90 build`
2. `docker run --rm --entrypoint find tc-i90-mcp-gee-sweet /app -path /app/.venv -prune -o -type f "(" -name "*.env*" -o -name "*service*account*.json*" -o -name "*credentials*.json*" -o -iname "*client*secret*.json*" -o -name "my-project-*" -o -name "*token*.json*" -o -name ".mcp.json*" -o -name "settings.local.json" -o -path "*/worktrees/*" -o -path "*/.workspace/*" -o -path "/app/logs/*" ")" -print`
3. `docker compose -p tc-i90 up -d`, then `docker compose -p tc-i90 logs mcp-gee-sweet`
4. `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:47000/sse`
5. Move `token.json` and `credentials.json` to `src/mcp_gee_sweet/`, and add the two lines from "SSE — Docker" in `docs/client-setup.md` to `src/mcp_gee_sweet/.env`. Then `docker compose -p tc-i90 exec mcp-gee-sweet uv run python -c "from mcp_gee_sweet import auth; import os; print([(p, os.path.exists(p)) for p in (auth.TOKEN_PATH, auth.CREDENTIALS_PATH)])"`

**Checks**
- 1: the build succeeds
- 2: prints nothing. On the code before this fix it lists every file from Setup except the root `.env`
- 3: the server starts, and its startup line names `calendar`, so the mounted `src/mcp_gee_sweet/.env` is still read
- 4: `401`: the server is up and the token from `.env` is in force
- 5: both paths are under `/app/src/mcp_gee_sweet/`, each with `True`

**Cleanup:** `docker compose -p tc-i90 down --rmi local`, then delete `<scratch>`.

**Result (2026-12-19) ✅ PASS — PR #1952 QA round 1 (Kit) @ 17af8019, Docker 29.10.2, Compose 5.8.1, in a scratch clone with dummy credentials.** 1: built. 2: printed nothing; `develop` (fa8e600b), built the same way, printed the 10 files Setup lists besides the root `.env`. 3: `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. 4: `401` without a token, `200` with the dummy one.

**Result (2026-12-19) ✅ PASS — PR #1952 QA round 2 (Kit) @ 9a1c5d18, Docker 29.10.2, Compose 5.8.1, in a scratch clone with dummy credentials.** 1: built. 2: none of Setup's files. 3: `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. 4: `401`. 5: both paths under `/app/src/mcp_gee_sweet/`, each `True`, and a well-formed dummy token loaded from there.

**Result (2026-12-20) ✅ PASS — PR #1952 QA round 3 (Kit) @ 466e87e7, Docker 29.10.2, Compose 5.8.1, in a scratch clone with dummy credentials.** 1: built. 2: printed nothing; the only tracked files missing from the image were `.env.template`, `docs/qa/results/2026-06-28-partial.md` and `docs/qa/screenshots/.gitkeep`. 3: `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. 4: `401`. 5: both paths under `/app/src/mcp_gee_sweet/`, each `True`, and a well-formed dummy token loaded from there.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 3 (Kit) @ 5c0cf72a, in a scratch clone with dummy credentials.** 1: built. 2: printed nothing. 3: `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. 4: `401`. 5: both paths under `/app/src/mcp_gee_sweet/`, each `True`. A probe outside these checks found that a key a browser renamed on a second download (`my-project-1a2b3c4d5e6f (1).json`) still reaches the image, sent back on PR #1957 in round 3.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 4 (Kit) @ 872318bd, in a scratch clone with dummy credentials.** 1: built. 2: printed nothing, with `my-project-1a2b3c4d5e6f (1).json` and `docs/my-project-1a2b3c4d5e6f copy.json` added to Setup. 3: `Registered 18 of 132 tools from ENABLED_TOOLS=calendar`. 4: `401`. 5: both paths under `/app/src/mcp_gee_sweet/`, each `True`.

---

### TC-I91: a wheel built from a checkout holds no copies of `.env` or credential files (issue #1954) ⚠️ local-filesystem

**Background:** `uv build` packed every file git didn't ignore: the whole checkout into the sdist, and `src/mcp_gee_sweet/` into the wheel. `.gitignore` listed only the exact names `.env`, `token.json`, `credentials.json` and `service_account.json`, so a copy such as `.env.local` was packed. `pyproject.toml` now lists the only files that may be packed. It doesn't rely on `.gitignore`, which hatchling drops entirely when a pattern matches the checkout's own path, so this case builds under a folder named `.envs`. `.gitignore` also has wider patterns now, for `git add`.

**Setup**
- `<scratch>`: a new clone of the head under test, outside the worktree, at a path ending `.envs/pr`.
- In both `<scratch>` and `<scratch>/src/mcp_gee_sweet/`, create these files with dummy contents, never real credentials: `.env`, `.env.local`, `.env.bak`, `..env.sync.123`, `..env.swp`, `prod.env`, `token.json`, `token.json.bak`, `token-work.json`, `credentials.json`, `credentials-prod.json`, `client_secret_123.json`, `service_account.json`, `service-account.json`.
- In `<scratch>/src/mcp_gee_sweet/` only, also as dummies: `Client_Secret.json`, `my-project-1a2b3c4d5e6f.json`, `notes.txt`. And `<scratch>/.claude/settings.local.json` holding `{}`.

**Action** (all in `<scratch>`)
1. `git status --short`
2. `uv build`
3. `unzip -Z1 dist/*.whl`
4. `tar tzf dist/*.tar.gz`
5. `uv build --wheel -o direct`, then `unzip -Z1 direct/*.whl`
6. From another folder: `uv run --no-project --isolated --with <scratch>/dist/<the wheel> mcp-gee-sweet auth --help`
7. `git -c core.ignorecase=false check-ignore --no-index Token.json TOKEN.JSON src/mcp_gee_sweet/Token.json.bak my-project-1a2b3c4d5e6f.json src/mcp_gee_sweet/tools/my-project-1a2b3c4d5e6f.json.bak "my-project-1a2b3c4d5e6f (1).json"` (the files needn't exist)

**Checks**
- 1: lists only `src/mcp_gee_sweet/notes.txt`
- 2: builds a wheel and an sdist
- 3: only `.py` files, `mcp_gee_sweet/.env.template` and the `.dist-info` folder
- 4: only `.py` files under `src/mcp_gee_sweet/`, its `.env.template`, and at the top `.gitignore`, `LICENSE`, `PKG-INFO`, `README.md` and `pyproject.toml`
- 5: the same files as 3
- 6: prints the `auth` command's usage, so the packaged server imports and runs
- 7: prints all six paths, with git matching case as it does on Linux

**Cleanup:** delete `<scratch>`.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 1 (Kit) @ 6d133e0a, macOS.** 1: printed nothing; `develop`'s rules listed the 10 expected files. 2: built both. 3 and 4: only `.env.template` matched, in both. Probes outside these checks found five defects, all sent back on PR #1957 in round 1: a checkout under a folder such as `.envs/` packs every Setup file, names in other letter case are packed, a service account key under its downloaded name is packed, the sdist holds `.claude/settings.local.json`, and the changelog leaves out files at the repo root.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 2 (Kit) @ 0d96b11b, macOS.** 1: only `notes.txt`. 2: built both. 3 to 5: as listed, with the two wheels the same; the wheel's files also match `develop`'s, and no tracked package file is missing. 6: printed the usage. Probes outside these checks: an editable install, the MCP bundle and the Docker image still build and run. `.gitignore` and `.dockerignore` still miss some credential names (a downloaded service account key outside `src/mcp_gee_sweet/` or with `.bak`, and most names with capitals), sent back on PR #1957 in round 2.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 3 (Kit) @ 5c0cf72a, macOS.** 1: only `notes.txt`. 2: built both. 3 to 5: as listed, with the two wheels the same and no tracked package file missing. 6: printed the usage. 7: printed all five paths. A probe outside these checks found that git doesn't ignore a key a browser renamed on a second download (`my-project-1a2b3c4d5e6f (1).json`) outside `src/mcp_gee_sweet/`, sent back on PR #1957 in round 3.

**Result (2026-12-20) ✅ PASS — PR #1957 QA round 4 (Kit) @ 872318bd, macOS.** 1: only `notes.txt`. 2: built both. 3 to 5: as listed, with the two wheels the same and no tracked package file missing. 6: printed the usage. 7: printed all six paths.

---

### TC-I92: a cache write made after another process closes the shared DB isn't lost (issue #1942) ⚠️ local-filesystem ⚠️ requires-fresh-interpreter

**Background:** each cache has its own connection to one SQLite file. Opening a second cache used to open and close that file directly, which on macOS and Linux drops the locks the first connection holds. The next process to close the DB then deleted the `-wal` the server was still writing to, and the server's later writes reported success but reached no other process. The outcome depends on the SQLite version (seen on 3.50.4), so note the version in the Result. The delete-path races in the same ticket can't be staged by hand and are covered by `tests/test_cache.py::TestOpenDeletesOnlyAnUnusableFile`.

**Setup**
- A scratch directory `<scratch>` under `$CLAUDE_JOB_DIR/tmp`, empty.
- `<scratch>/count.py`, a separate process that opens the DB, counts the cached rows, and closes it:
  `import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); print(sqlite3.sqlite_version, c.execute("SELECT count(*) FROM cache").fetchone()[0]); c.close()`
- An `mcp` SDK `stdio_client` script that spawns `uv run mcp-gee-sweet` from this worktree with `CACHE_DB_PATH=<scratch>/cache.db`, `DEBUG_LEVEL=INFO` and `LOG_FILE=<scratch>/server.log`, and keeps that one server running through every step below. It runs `count.py` as a subprocess with the worktree's `.venv/bin/python`, so both use the same SQLite.

**Action**
1. Call `list_sheets` with `spreadsheet_id=<spreadsheet_id>`, then `list_files` with `folder_id=<folder_id>` (a QA fixture spreadsheet and folder). This opens two caches.
2. Run `count.py <scratch>/cache.db`, then list `<scratch>`.
3. Call `list_files` with `folder_id=<other_folder_id>` (a different QA folder, not listed yet).
4. Run `count.py <scratch>/cache.db` again, with the server still running.
5. Stop the server and read `<scratch>/server.log`.

**Checks**
- 1 and 3: each call returns its normal listing.
- 2: the count is at least 2, and `cache.db-wal` and `cache.db-shm` are still there. Before this fix, on SQLite 3.50.4, both were gone.
- 4: the count is higher than in step 2. Before this fix, on SQLite 3.50.4, it hadn't changed.
- 5: no line contains `falling back to :memory:`, `Cache write failed` or `Cache read failed`.

**Cleanup:** delete `<scratch>`.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 1 (Sky) @ 1ed5f50c, macOS, SQLite 3.50.4, with `develop` @ baeb989b as a control.** 1 and 3: normal listings. 2: count 2, with `cache.db-wal` and `cache.db-shm` present. 4: count 3, both sidecars still there. 5: none of the three lines. Control, same script on `develop`'s source: in step 2 both sidecars were gone, and step 4's count stayed at 2, so the write was lost. The send-backs on this PR (a file that is readable but not writable on Windows, and a leftover `.pin-*` file after a kill) are outside this case's steps.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 2 (Sky) @ 3aa50fa8, macOS, SQLite 3.50.4.** 2: count 2, both sidecars present. 4: count 3, both sidecars still there. 5: none of the three lines. The `develop` control lost both sidecars and the later write again. The round's send-back (a leftover `.pin-*` file reached by a hard link or another spelling of its path) is outside this case's steps.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 3 (Sky) @ 4b0a5ba1, macOS, SQLite 3.50.4.** Run as TC-I91, the number this case had until this round. 2: count 2, both sidecars present. 4: count 3, both sidecars still there. 5: none of the three lines. The `develop` control lost both sidecars and the later write.

---

### TC-I93: a cache pin left by a killed process can't be read by a file tool, and a later open removes it (issue #1942) ⚠️ local-filesystem ⚠️ requires-fresh-interpreter

**Background:** while the server checks whether a cache file is corrupt, it holds a temporary hard link to each sidecar, `<db>-wal.pin-<unix time>-<hex>` and `<db>-shm.pin-<unix time>-<hex>`. A process killed during the check leaves them behind, and the `-wal` one holds cached Google data. The file tools refuse them by name and by file identity, and any open more than 10 minutes after they were made deletes them. macOS and Linux only: Windows makes no pins. The sidecars exist during the check only while another process has the DB open, so the setup needs one.

**Setup**
- `<scratch>/Café`, an empty directory under `$CLAUDE_JOB_DIR/tmp`, with `<db>` = `<scratch>/Café/cache.db`. Run every script below with this worktree's `.venv/bin/python`.
- A writer process: `cache._open("<db>")`, insert a row and commit, `PRAGMA wal_checkpoint(TRUNCATE)`, update the row's value to a marker string and commit, then stay open.
- While it's open, overwrite the first 16 bytes of `<db>` with garbage.
- A second process that replaces `cache._file_reads_corrupt` with a wrapper that calls the real one, prints its answer, then sleeps, and calls `cache._open("<db>")`. Once it prints `True`, `kill -9` it.
- `kill -9` the writer. Run `cache._open("<db>").close()` once in a new process, so the corrupt DB and its own sidecars are replaced.
- `<pin>` is the remaining `-wal.pin-*` file. Make a hard link `<scratch>/hard.bin` and a symlink `<scratch>/sym.bin` to it.

**Action**
1. List `<scratch>/Café`, and search `<pin>` for the marker string.
2. Start a stdio server (an `mcp` SDK `stdio_client` script) with `CACHE_DB_PATH=<db>` and `LOCAL_FILE_ACCESS=full`. Call `upload_local_file` with `parent_folder_id="nonexistent-folder-id"`, so nothing can be uploaded, and each of these as `local_path`: `<pin>`; `<pin>` with its file name in upper case; `<scratch>/sym.bin`; `<scratch>/hard.bin`; `<pin>` with the `é` in the other Unicode form (NFC or NFD); and, on macOS, `/System/Volumes/Data` + the real path of `<pin>`. Skip a spelling that doesn't reach the file on this filesystem.
3. Rename both pins so the time in their names is 11 minutes earlier, then run `cache._open("<db>").close()` in a new process and list `<scratch>/Café`.

**Checks**
- 1: one `-wal.pin-*` and one `-shm.pin-*` file are there, since they're too recent to remove, and `<pin>` contains the marker.
- 2: every call fails with `... is one of this server's own credential, config, cache, or log files and can't be read by a tool`. A Drive 404 instead means the path got past the check.
- 3: no `.pin-*` file is left.

**Cleanup:** delete `<scratch>`.

**Result (2026-12-20) ✅ PASS — PR #1958 QA round 3 (Sky) @ 4b0a5ba1, macOS (APFS), SQLite 3.50.4.** 1: both pins present, marker found in the `-wal` one. 2: all six paths refused with that message. 3: no pin left. On round 2's head, 3aa50fa8, the hard link, the other Unicode form and the `/System/Volumes/Data` path got past the check and failed only at Drive.

---
