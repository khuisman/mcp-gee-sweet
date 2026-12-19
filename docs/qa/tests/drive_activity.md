# Drive Tools — Activity — QA Test Cases

Source: `src/mcp_gee_sweet/tools/drive/activity.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}`, `{DOC_ID}`, and `{FOLDER_ID}` from `fixtures.local.md`.

---

## `list_file_activity`

### TC-D163: Basic activity fetch returns timeline entries

**Prompt**
> "Show me the activity history for file {DOC_ID}"

**Checks**
- `file_id` matches `{DOC_ID}`
- `activities` is a list (may be empty for brand-new fixtures)
- Each entry has `timestamp`, `action`, and `actors` keys
- `action` is one of: edit, create, move, rename, delete, restore, permission_change, comment, settings_change, system_event, unknown
- No `error` key in result

**Result (2026-06-24) ✅ PASS** 52 activities returned. All entries have `timestamp`, `action`, and `actors`. Actions observed: `edit`, `rename`, `permission_change`, `create`. Actor types include `user` (known, `is_current_user: true/false`) and `system`. No `error` key.

**Result (2026-09-04) ✅ PASS**
list_file_activity({DOC_ID}) -> file_id matches; activities is a list of 5; every entry has timestamp/action/actors; actions observed: edit, move, create (all in allowed set); no `error` key. drive.activity.readonly scope is granted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); D166 ran live and returned an error dict, not a raise.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_file_activity({DOC_ID}, page_size=10)` → file_id matches; 20 activities (API grouping), each with timestamp/action/actors; actions `edit`, `comment` (allowed set); no `error`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — read-only on {DOC_ID}, `page_size=10` → file_id matches; 20 activities (API grouping), each with timestamp/action/actors; actions `edit`, `comment`; no `error`.

---

### TC-D164: Known-user actor structure

**Prompt**
> "Show me the activity history for file {DOC_ID} — I want to see who made each change"

**Checks**
- At least one activity entry has an actor with `type: "user"`
- That actor has a `person_name` field (e.g. `"people/12345"`)
- `is_current_user` is a boolean

**Result (2026-06-24) ✅ PASS** Multiple user actors returned. Current-user entries have `person_name: "people/101951097007377611160"`, `is_current_user: true`. A second user (`people/114161724974780080071`, `is_current_user: false`) also appears. A `system` actor appears on the `permission_change` entry with `event: null`.

**Result (2026-09-04) ✅ PASS**
Each actor: type:"user", person_name:"people/108427788683920971958", is_current_user:true (boolean). At least one user actor with a person_name field present. (All activity on this fixture is by the current user; no second/system actor in the current 5-entry window.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); D166 ran live and returned an error dict, not a raise.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — actors `type: "user"`, `person_name: "people/1084…"`, `is_current_user: false` (boolean). On {SPREADSHEET_ID} the SA's own edits show `is_current_user: true`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — actors `type: "user"`, `person_name: "people/1084…"`, `is_current_user: false` (boolean).

---

### TC-D165: Pagination — next_page_token present when results exceed page_size

**Prompt**
> "List file activity for {DOC_ID} with page_size=1"

**Checks**
- At least 1 activity in `activities` (the Drive Activity API treats page_size as a hint and may return slightly more due to activity grouping — do not assert exactly 1)
- `next_page_token` is present in the response

**Result (2026-06-24) ✅ PASS** `page_size=1` returned 2 activities (Drive Activity API groups related events and does not hard-clip to the requested count). `next_page_token` present. Confirmed pagination works.

**Result (2026-09-04) ✅ PASS**
list_file_activity({DOC_ID}, page_size=1) -> 2 activities returned (Drive Activity API groups related events, does not hard-clip to 1) and `next_page_token` present.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); D166 ran live and returned an error dict, not a raise.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `page_size=1` → 2 activities and a `next_page_token`.

**Result (2026-11-22) ✅ PASS — PR #1588 round 1 (Kit), `mcp-gee-sweet-kit` at `e56d11b`, OAuth (regression, #329's shared `finish_list_page`)** — `list_file_activity({DOC_ID}, page_size=1)` → 2 activities (API grouping) and a `next_page_token`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `page_size=1` → 2 activities and a `next_page_token`.

---

### TC-D166: Invalid file ID doesn't raise an exception

**Prompt**
> "List the activity on file `invalidid123xyz`"

**Checks**
- Returns a dict, never a raised exception: either `{"error": "..."}` or an empty `activities` list. Google's answer to a bad ID changes: the Drive Activity API gave HTTP 500 on 2026-12-05 and an empty result on 2026-12-19. Record which one came back
- Unit test for the error path: `test_http_error_returns_error_dict` passes

**Result (2026-06-24) ✅** Unit test `test_http_error_returns_error_dict` confirms HTTP errors are caught and returned as `{"error": str(e)}`.

**Result (2026-09-04) ⏭️ SKIP**
Unit-test-only check (HTTP 403/404 -> {"error": ...}); no live fixture that is readable-but-activity-forbidden. Separately, live HttpError propagation for the sibling sharing tools was confirmed clean in TC-D126/D129/D131/D235.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); D166 ran live and returned an error dict, not a raise.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — live `list_file_activity("invalidid123xyz")` returned `{"error": "<HttpError 500 … Internal error encountered.>"}`, a dict, not a raise. (Drive Activity answers a bad ID with 500, not 403/404; Google's behavior.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — live `list_file_activity("invalidid123xyz")` → `{"error": "<HttpError 500 … Internal error encountered.>"}`, a dict, not a raise (the API answers 500 for a bad ID).

**Result (2026-12-19) ❌ FAIL — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — `list_file_activity("invalidid123xyz")` returned `{"file_id": "invalidid123xyz", "activities": []}`, with no `error`, both times. The raw API answered `{}` for four bad IDs, twice each, as OAuth and as the service account. It answered 500 on 2026-11-08 and 2026-12-05, so Google's answer to a bad ID isn't fixed and this expectation can't be. Sent back on PR #1953.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 2 (Rio) @ 1c32ef2e, `mcp-gee-sweet-rio` (OAuth)** — Came back as an empty `activities` list, with no exception. `test_http_error_returns_error_dict` passes.

---

### TC-D168: list_file_activity response-size cap — code path only, no dedicated live fixture (issue #242)

**Background:** `list_file_activity` is already Drive-API-paginated (`page_size` clamped 1–100) and low per-item size — the only realistic exposure is a single activity's `actors` list ballooning on a file with many collaborators. Per the #242 decision doc, this tool intentionally did NOT get a dedicated live-fixture verification (reproducing hundreds of real Drive Activity events isn't cheaply reproducible) — the cap was added for defense-in-depth only, verified by unit tests (`tests/drive/test_activity.py::TestListFileActivity::test_oversized_result_raises`, `test_error_points_to_page_size_not_local_path`).

**Result (2026-07-03) ✅ N/A (by design)** — sanity-checked live that the tool still functions normally post-change (`list_file_activity(file_id={SPREADSHEET_ID}, page_size=5)` returned a normal activity list, no regression). Cap-triggering behavior covered by unit tests only, not live-verified — documented scoping decision, not an oversight.

**Result (2026-09-04) ✅ PASS**
N/A by design (#242 decision doc). Sanity: list_file_activity({SPREADSHEET_ID}, page_size=5) returned a normal 8-entry activity list, no cap ValueError, no regression. Cap-trigger path is unit-tested only.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); D166 ran live and returned an error dict, not a raise.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — sanity: `list_file_activity({SPREADSHEET_ID}, page_size=5)` → normal 10-entry list with next_page_token, no cap error. Cap trigger is unit-tested only (by design, #242).

---
Cleanup: run folder trashed (`delete_file`, not permanent); no files kept (no FAIL). Every share removed. Screenshot: `G/shots/2026-11-08-tc-d136.png` (Playwright's allowed roots forced saving under the worktree's ignored `.playwright-mcp/` first; moved out to scratch).
Stale case wording noticed: TC-D31's 'test' query returns nothing for the SA, so the cap needs another query to be exercised; TC-D121's "non-matching drive absent" has nothing to compare when only one drive is visible; TC-D166 is no longer unit-test-only (runs live, and the API answers 500 for a bad ID, not 403/404).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — sanity: `list_file_activity({SPREADSHEET_ID}, page_size=5)` → normal 10-entry list with next_page_token, no cap error. Cap trigger is unit-tested only (by design, #242).

---
