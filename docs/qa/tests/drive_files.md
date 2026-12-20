# Drive Tools — Files & Folders — QA Test Cases

Source: `src/mcp_gee_sweet/tools/drive/files.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}`, `{DOC_ID}`, and `{FOLDER_ID}` from `fixtures.local.md`.

---

## `create_spreadsheet`

### TC-D01: Create in default folder ⚠️ requires-oauth
**Prompt**
> "Create a new spreadsheet called 'QA-Create-Test' in my default folder"

**Checks**
- Spreadsheet created with title 'QA-Create-Test'
- Response includes spreadsheet ID and a web link
- `drive_folder_cache.mark_dirty` called — next `list_files` for that folder re-fetches

**Result (2026-09-04) ❌ FAIL**
Spreadsheet 'QA-Create-Test' created, appears in list_spreadsheets(default) immediately (cache mark_dirty OK). BUT create_spreadsheet response = `{spreadsheetId,title,folder}` — no web link field. Check "Response includes ... a web link" not met. Minor response-shape gap (web_link retrievable via get_file_metadata). Ticket candidate: tool response vs TC.

**Result (2026-10-17) ❌ FAIL — v0.9.2 release pass**
create_spreadsheet response has no web link ({spreadsheetId,title,folder}); deterministic over 7 calls. Known: #693 (enhancement, v0.9.3).

**Result (2026-11-08) ❌ FAIL — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_spreadsheet('QA-Create-Test')` created it in the default folder (`folder` = the mcp-gee-sweet-shared Shared Drive root), but the response is `{spreadsheetId,title,folder}` with no web link, so "Response includes ... a web link" fails. Known limitation, tracked in open #693 (state OPEN). Cache check: covered by D05/D43 below (listing after create shows the new file).

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `create_spreadsheet('QA-Create-Test')` with no folder created it in the default folder (`folder` = Shared Drive root 0APf…PVA) and the next `list_files` on that folder listed it (cache invalidated). But the response is `{spreadsheetId,title,folder}` with no web link, so "Response includes ... a web link" fails. Known limitation, open #693 (state OPEN). Trashed.

---

### TC-D02: Create with explicit folder ID ⚠️ requires-oauth
**Prompt**
> "Create a new spreadsheet called 'QA-Create-Explicit' in folder {FOLDER_ID}"

**Checks**
- Spreadsheet appears in the specified folder
- Response includes the correct folder reference

**Result (2026-09-04) ✅ PASS**
Created 'QA-Create-Explicit' in FOLDER_ID; response `folder`=FOLDER_ID; appears in list_files/list_spreadsheets for that folder.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Created 'QA-Create-Explicit' with folder_id = run folder (a {FOLDER_ID} child, per rule 8); response `folder` = that ID, and `list_files` on it listed the sheet.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Created 'QA-Create-Explicit' with folder_id = run folder (a {FOLDER_ID} child, rule 8); response `folder` = that ID, and `list_files` on it listed the sheet.

---

### TC-D03: Create without a folder — falls back to the configured default folder ⚠️ requires-oauth
**Prompt**
> "Create a new spreadsheet called 'QA-Create-Root' with no folder specified"

**Checks**
- Spreadsheet created without error
- With `DRIVE_FOLDER_ID` set (it is now — the `mcp-gee-sweet-shared` Shared Drive root), the new file lands in that folder: `get_file_metadata` on the returned ID shows `parents` containing the server's `DRIVE_FOLDER_ID`, not personal My-Drive root
- 🔍 The "no parent → personal My-Drive root" behavior is only reachable on a `DRIVE_FOLDER_ID`-unset deployment; not testable in this run (#680)

**Cleanup:** trash 'QA-Create-Root'.

**Result (2026-09-04) ✅ PASS**
Created 'QA-Create-Root' with no folder; get_file_metadata parents=["{DRIVE_FOLDER_ID}"] = DRIVE_FOLDER_ID (Shared Drive root), not personal My-Drive. 🔍 unset-deployment path not testable (#680).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_spreadsheet('QA-Create-Root')` with no folder succeeded; `get_file_metadata` parents = ["0APf…PVA"], which `list_drives` shows is the mcp-gee-sweet-shared Shared Drive root (DRIVE_FOLDER_ID), not My Drive. 🔍 unset-deployment path not testable (#680). Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `create_spreadsheet('QA-Create-Root')` with no folder succeeded; `get_file_metadata` parents = ["0APf…PVA"], the Shared Drive root (DRIVE_FOLDER_ID), not My Drive. 🔍 unset-deployment path not testable (#680). Trashed.

---

### TC-D04: Service account Drive limitation

**Background (#680):** now that `DRIVE_FOLDER_ID` points at the Shared Drive (SA is Content manager there), the *default* `create_spreadsheet` path **succeeds** for the service account — the personal-Drive quota limit only fires when an explicit personal-Drive destination is given. The test must force that.

**Prompt**
> "Create a spreadsheet called 'QA-SA-Limit' in folder `{PERSONAL_DRIVE_FOLDER_ID}` — I want to verify whether the service account can create in personal Drive"

**Setup:** `{PERSONAL_DRIVE_FOLDER_ID}` = a folder in the OAuth user's personal My Drive that the service account has no write quota for (e.g. the pre-Shared-Drive `TEST_FOLDER_ID`, or any personal-Drive folder shared to the SA). If no such folder is available this run, record SKIP(environmental) — the unit-level equivalent (`tests/drive/test_files.py::TestQuotaErrors`) still covers the error path.

**Checks**
- Call fails with a tool error whose text is `_SA_QUOTA_ERROR`: "This service account has no My Drive storage, so it can create files only in a Shared Drive…". Since #1340 the server renders it; before that the tool returned it as `{"error": ...}`.
- Run the same prompt with **no** folder (default → `DRIVE_FOLDER_ID` Shared Drive) and confirm it now **succeeds** for the SA — trash the result

**Result (2026-09-04) ⏭️ SKIP**
needs SA prefix + personal-Drive folder; Aziz to run. On OAuth (sky), no personal-Drive folder the SA lacks quota for is available. Unit test TestQuotaErrors covers error path.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Environmental: needs the SA identity plus a personal-Drive folder / a Content-manager SA.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — environmental: no personal-Drive folder shared to the SA is available to force the quota error. (The SA did create spreadsheets in the Shared Drive run folder without error throughout this shard.)

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — environmental: no personal-Drive folder shared to the SA is available to force the quota error. (SA created spreadsheets in the Shared Drive run folder without error, e.g. QA-Trashed-1054.)

---

### TC-D05: Drive folder cache invalidated ⚠️ requires-oauth
**Prompt**
> "Create a spreadsheet called 'QA-Cache-Check' in {FOLDER_ID}, then list the files in that folder"

**Checks**
- `list_files` includes 'QA-Cache-Check'
- Confirms `drive_folder_cache.mark_dirty` fired after creation

**Cleanup:** trash 'QA-Cache-Check' (#886).

**Result (2026-09-04) ✅ PASS**
Created 'QA-Cache-Check' in FOLDER_ID; immediately visible in list_files(FOLDER_ID) with no manual refresh — folder cache mark_dirty confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): `create_spreadsheet("QA-Cache-Check")` logged `Marked drive folder cache dirty`; next `list_files` re-fetched (`Cached 8 files`) and listed it. File trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — With the run-folder listing already cached (3 files), created 'QA-Cache-Check' there; the next `list_files` listed it with no refresh_cache, so the folder listing was invalidated.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Run-folder listing cached first (1 file, then QA-Create-Explicit added); created 'QA-Cache-Check' in the run folder and the next `list_files` listed it (3 files) with no refresh_cache.

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — `create_spreadsheet` in FOLDER_ID; the next `list_files(FOLDER_ID)` included 'QA-Cache-Check'. New Cleanup run: trashed.

---

### TC-D06: Resulting spreadsheet has expected title ⚠️ requires-oauth
**Prompt**
> "Create a spreadsheet called 'Exact Title Test' and confirm the title in the response"

**Checks**
- Response title is exactly 'Exact Title Test' — no truncation or modification

**Result (2026-09-04) ✅ PASS**
create_spreadsheet('Exact Title Test') response title exactly 'Exact Title Test', no truncation/modification.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Response title exactly 'Exact Title Test'.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Response title exactly 'Exact Title Test' (created in the run folder rather than the default folder, per rule 9).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — on `mcp-gee-sweet-kit` (OAuth), `create_spreadsheet('Exact Title Test')` in a throwaway run folder under {FOLDER_ID}: response `title` exactly 'Exact Title Test'. Deleted with the run folder.

---

## `search_files` for spreadsheets (was `list_spreadsheets`, removed by #1621)

### TC-D13: (retired)

Retired by #1621: `list_spreadsheets` was removed. `search_files` never falls back to the configured `DRIVE_FOLDER_ID` folder, so a call with no folder searches every drive (TC-D15); a folder-scoped spreadsheet list is TC-D14. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
list_spreadsheets(default) returns a valid list, each entry has name+ID. BUT does NOT include 'mcp-gee-sweet-qa-fixtures': default folder resolves to Shared Drive root (DRIVE_FOLDER_ID) and the fixtures spreadsheet lives in the FOLDER_ID subfolder, not the root. Stale TC post-#305 Shared-Drive migration. Ticket candidate.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kai-sa`: `list_spreadsheets()` returned `[]` with no error, on the service account and on an OAuth server (kit): the default folder is the Shared Drive root, which holds no spreadsheets. Not checked: "each entry has a name and ID" (no entries).

**Result (2026-10-20) ⚠️ PARTIAL — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `list_spreadsheets()` → `[]`, no error (no spreadsheets in the Shared Drive root); per-entry checks had nothing to run on.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_spreadsheets()` returned `[]`, no error (Shared Drive root holds no spreadsheets; fixture correctly absent). Not run: "each entry has a name and ID" (no entries).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_spreadsheets()` returned `[]` with no error: the default folder is the Shared Drive root, which holds no spreadsheets, and the fixture (in {FOLDER_ID}) is correctly absent per the 🔍 check. Per-entry name/ID check had no entries to run on (see D14 for populated entries, each with id+title).

---

### TC-D14: List from explicit folder ID

Moved to `search_files` by #1621: `list_spreadsheets` was removed.

**Setup (#1054):**
1. `create_spreadsheet(title="QA-Trashed-1054", folder_id={FOLDER_ID})`; note its id.
2. Positive control: `search_files(mime_type="application/vnd.google-apps.spreadsheet", folder_id={FOLDER_ID}, max_results=100)` and `search_files(query="QA-Trashed-1054", mime_type="application/vnd.google-apps.spreadsheet")` must each return that id under `files`. Drive's search index can lag a new file, so retry until both do; a negative check run before this proves nothing.
3. `delete_file(file_id=<its id>, permanent=False)`. `get_file_metadata(file_id=<its id>)` must report `trashed: true` before you continue.

**Call**
`search_files(mime_type="application/vnd.google-apps.spreadsheet", folder_id={FOLDER_ID}, max_results=100)`

**Checks**
- Returns `{"files": [...], "exhaustive": true}`, with every entry a spreadsheet from that folder
- Results scoped to the given folder: every entry's `parent` is `{FOLDER_ID}`
- No entry has `QA-Trashed-1054`'s id (#1054: trashed files were returned), and `search_files(query="QA-Trashed-1054", mime_type="application/vnd.google-apps.spreadsheet")` has none either. Match by id, not by an empty result: fullText search also matches any live doc that mentions the name, such as a QA run log.

**Cleanup:** `delete_file(file_id=<QA-Trashed-1054 id>, permanent=True)`, or leave it in the trash for a later `empty_trash` run.

**Result (2026-09-04) ✅ PASS**
list_spreadsheets(FOLDER_ID) returns exactly the 3 spreadsheets in that folder (fixtures + QA-Cache-Check + QA-Create-Explicit), scoped correctly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-17) ✅ PASS — PR #1083 round 1 (Sky, `47db02a`)**
OAuth, fixture folder on the Shared Drive. Positive control first: before trashing, `list_spreadsheets({FOLDER_ID})` listed `QA-Trashed-1054` (plus `QA-Trashed-1054-Sheet` and the fixture). After `delete_file(permanent=False)`, with `get_file_metadata` reporting `trashed: true`, the same call returned only `mcp-gee-sweet-qa-fixtures`. Cleaned up with `delete_file(permanent=True)`.

**Result (2026-10-17) ✅ PASS — PR #1083 round 2 (Sky, `35a1839`)**
Ran the revised 3-step setup with fresh fixtures. Step 2 positive control: `list_spreadsheets({FOLDER_ID})` and `search_spreadsheets('QA-Trashed-1054')` both returned the new id on the first try. After trashing (`trashed: true`), no `list_spreadsheets({FOLDER_ID})` result had that id; only the fixture remained.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: Setup: `QA-Trashed-1054` created in the run folder. Positive controls returned its id on the first try: `list_spreadsheets(run folder)` and `search_spreadsheets("QA-Trashed-1054")`. It was then trashed (`trashed: true` confirmed). After trashing: `list_spreadsheets({FOLDER_ID})` returned only the fixture (scoped correctly), and `list_spreadsheets(run folder)` returned [], so the trashed id is absent.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — Setup in run folder: positive controls `list_spreadsheets(run folder)` and `search_spreadsheets("QA-Trashed-1054")` both returned the new id first try; trashed it (`trashed: true` confirmed). After: `list_spreadsheets({FOLDER_ID})` returned only the fixture; `list_spreadsheets(run folder)` returned only QA-G-share-probe — trashed id absent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Created QA-Trashed-1054 in the run folder; positive controls `list_spreadsheets(run folder)` and `search_spreadsheets("QA-Trashed-1054")` both returned its id first try. Trashed it (`get_file_metadata` trashed:true); then `list_spreadsheets({FOLDER_ID})` returned only the fixture and `list_spreadsheets(run folder)` returned only the share-probe copy — trashed id absent.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `QA-Trashed-1054` created in {FOLDER_ID}; both positive controls (`search_files` folder-scoped spreadsheet search and the name search) returned its id on the first try. After `delete_file(permanent=False)` with `get_file_metadata` showing `trashed: true`, the call returned `{files, exhaustive: true}` holding only the fixture spreadsheet, `parent` = {FOLDER_ID}; the name search returned `files: []`. Permanently deleted.

---

### TC-D15: List from root (no folder)

Moved to `search_files` by #1621: `list_spreadsheets` was removed.

**Call**
`search_files(mime_type="application/vnd.google-apps.spreadsheet", max_results=100)`, with no `folder_id`

**Checks**
- Returns `{"files": [...], "exhaustive": ...}` without error, every entry a spreadsheet
- Searches every drive the account can access, never the configured `DRIVE_FOLDER_ID` folder alone (`list_spreadsheets` fell back to that folder; `search_files` never does): the fixture `{SPREADSHEET_ID}`, which lives in `{FOLDER_ID}` rather than the `DRIVE_FOLDER_ID` root, is among the results (raise `max_results` if `exhaustive` is false and it's missing)

**Result (2026-09-04) ✅ PASS**
🔍 list_spreadsheets() with no folder → uses configured default folder (Shared Drive root), returning files there. No separate "root" vs "all accessible" mode — folder_id=None resolves to lc.folder_id.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 🔍 `list_spreadsheets()` resolves to the configured default folder (Shared Drive root) and returned `[]`; no separate root/all-accessible mode.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 🔍 `list_spreadsheets()` with no folder resolves to the configured default folder (Shared Drive root) and returned `[]` without error; no separate root/all-accessible mode on this deployment.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — returned `{files, exhaustive: true}`, 7 entries, all spreadsheets, from several folders across the drive (not only the `DRIVE_FOLDER_ID` root), with {SPREADSHEET_ID} (parent {FOLDER_ID}) first.

---

### TC-D16: Empty folder

Moved to `search_files` by #1621: `list_spreadsheets` was removed.

**Call**
`search_files(mime_type="application/vnd.google-apps.spreadsheet", folder_id=<a folder with only docs or no files>)`

**Checks**
- Returns `{"files": [], "exhaustive": true}` — not an error

**Result (2026-09-04) ✅ PASS**
list_spreadsheets(empty scratch folder) returned `[]`, not an error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_spreadsheets(G-empty folder)` returned `[]`, not an error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_spreadsheets` on an empty subfolder of the run folder returned `[]`, not an error.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — spreadsheet search on an empty throwaway subfolder returned `{"files": [], "exhaustive": true}`, no error.

---

### TC-D17: (retired)

Retired by #1621: `list_spreadsheets` was removed. `search_files` reports a truncated result itself through `exhaustive`, covered by TC-D305. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
🔍 list_spreadsheets(FOLDER_ID) returned 3 results; no nextPageToken/pagination field exposed in response. Known limitation acknowledged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 🔍 `list_spreadsheets({FOLDER_ID})` returned 1 (the fixture); no nextPageToken field exposed. Known limitation noted as a product decision.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 🔍 `list_spreadsheets({FOLDER_ID})` returned 1 result (the fixture); no nextPageToken field in the response. Documented behavior (max_results bounds a single page; docstring says list can be incomplete).

---

### TC-D342: (retired)

_Was TC-D249 until #1674, when another case kept that ID._

Retired by #1621: `list_spreadsheets` was removed. `search_files`' `max_results` is covered by TC-D305 (a cap of 1 gives `exhaustive: false`) and TC-D304 (`max_results=1000`); it has no folder fallback to bound. Don't reuse this ID.

**Result (2026-09-12) ✅ PASS** — `list_spreadsheets(max_results=2)` returned `[]`, no error (this deployment's `DRIVE_FOLDER_ID` is set, so the fallback resolves to the configured default folder rather than a true global My-Drive+shared-drives search — same caveat as TC-D27; that folder has 0 spreadsheets directly, so the returned-count check wasn't exercised by this fixture). Confirmed the tool's own live description text still shows the stale Args wording flagged by code review (`or searches 'My Drive'`) — filed as a blocking finding on the PR rather than closed here, since it's this PR's own regression, not a QA-doc issue. `pageSize`-level clamp/boundary behavior (25/1000/0→1) is exercised by `tests/drive/test_files.py::TestListSpreadsheets` (78-test suite passes) — not independently re-provable via this black-box MCP call without a fixture folder with >2 items.

**Result (2026-09-13) ✅ PASS (re-verification, fix `802b799`)** — Ash's fix updates both Args lines to match the summary text ("or searches 'My Drive' and every shared drive the account can access"), confirmed via `git show` against the source. Re-ran live post-`/mcp reconnect`: `list_spreadsheets(max_results=2)` unchanged behavior (`[]`, no error) — expected, since this is a docstring-only fix with no behavioral surface. Docstring text itself isn't independently re-observable through this black-box tool call (no MCP mechanism surfaces the served description back to the caller), so verification here rests on the confirmed source diff plus the unchanged, correct runtime behavior. `tests/drive/test_files.py` (78 tests) passes.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_spreadsheets(max_results=2)` returned `[]`, no error (DRIVE_FOLDER_ID set → Shared Drive root, no spreadsheets). Not run live: pageSize=2 / default 100 / clamp-to-1000 (no observable signal on an empty folder); docstring now names My Drive AND every shared drive (confirmed in served tool description).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_spreadsheets(max_results=2)` and `(folder={FOLDER_ID}, max_results=5000)` both returned without error. Source (files.py:910,924) clamps via `clamp_max_results(max_results, 1000)` and passes `pageSize=max_results`; default 100. Live docstring names 'My Drive' and every shared drive. The literal no-DRIVE_FOLDER_ID fallback isn't reachable on this deployment (DRIVE_FOLDER_ID set).

---

## `list_folders` (removed by #1621)

### TC-D26: (retired)

Retired by #1621: `list_folders` was removed. Listing the folders in one parent is TC-D304's second check (`search_files(mime_type="application/vnd.google-apps.folder", folder_id={FOLDER_ID})`). Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
list_folders(FOLDER_ID) returned `[]` — FOLDER_ID has no subfolders; no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_folders({FOLDER_ID})` returned 10 folders (QA run folders), each with id/name/parent, all folders.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_folders({FOLDER_ID})` returned 12 entries (the QA run folders), each a folder with id, name, parent={FOLDER_ID}.

---

### TC-D27: (retired)

Retired by #1621: `list_folders` was removed. Nothing replaces its fallback to `DRIVE_FOLDER_ID`: `search_files` never falls back to the configured folder, and its no-folder search is covered by TC-D15 and TC-D299. Don't reuse this ID.

**Result (2026-09-09) ✅ PASS**
`list_folders(parent_folder_id=None)` returned `[{"id": "{FIXTURES_FOLDER_ID}", "name": "mcp-gee-sweet-qa-fixtures", "parent": "{DRIVE_FOLDER_ID}"}]` — no error. `list_folders(parent_folder_id={DRIVE_FOLDER_ID})` returned byte-identical output, confirming the no-parent path now resolves to `lc.folder_id` (the configured Shared-Drive root) instead of the hardcoded `'root' in parents`. Explicit-parent form still overrides the default — `list_folders(parent_folder_id={FIXTURES_FOLDER_ID})` returned `[]` (fixtures folder has no subfolders). Unit tests: `tests/drive/test_files.py::TestListFolders` 4/4 pass; full suite 1339 passed / 3 skipped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_folders()` returned `[mcp-gee-sweet-qa-fixtures]` with parent = Shared Drive root (the configured DRIVE_FOLDER_ID), no error. Explicit form covered by TC-D26.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_folders()` returned `[mcp-gee-sweet-qa-fixtures (parent 0APf…PVA)]` without error, identical to `list_folders(parent_folder_id=<Shared Drive root 0APf…PVA>)`; explicit-parent form overrides it (D26).

---

### TC-D28: (retired)

Retired by #1621: `list_folders` was removed. An empty folder's `search_files` result is TC-D16, and truncation is reported through `exhaustive` (TC-D305). Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
list_folders(empty scratch folder) returned `[]` — not an error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_folders(G-empty)` returned `[]`; 🔍 no-continuation limitation noted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_folders(<empty subfolder>)` returned `[]`, not an error.

---

### TC-D343: (retired)

_Was TC-D250 until #1674, when another case kept that ID._

Retired by #1621: `list_folders` was removed. `search_files`' `max_results` is covered by TC-D305 and TC-D304; it has no folder fallback to bound. Don't reuse this ID.

**Result (2026-09-12) ✅ PASS** — `list_folders(max_results=2)` returned exactly 1 folder (`mcp-gee-sweet-qa-fixtures`), no error; fallback resolves to the configured `DRIVE_FOLDER_ID` on this deployment (same caveat as TC-D27/TC-D342). Confirmed the tool's own live description text still shows the stale Args wording flagged by code review — same blocking PR finding as TC-D342, not duplicated as a separate issue. `pageSize`-level clamp/boundary behavior is exercised by `tests/drive/test_files.py::TestListFolders` (78-test suite passes).

**Result (2026-09-13) ✅ PASS (re-verification, fix `802b799`)** — same fix commit as TC-D342. Re-ran live post-`/mcp reconnect`: `list_folders(max_results=2)` unchanged behavior (1 folder, no error). Verification rests on the confirmed source diff (`git show`) plus unchanged correct runtime behavior, same reasoning as TC-D342's re-verification note. `tests/drive/test_files.py` (78 tests) passes.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_folders(max_results=2)` returned 1 folder, no error; docstring names My Drive and every shared drive. Not run live: pageSize / default / clamp checks (only 1 folder exists at the default root, so the cap isn't observable).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_folders(max_results=2)` and `(parent={FOLDER_ID}, max_results=5000)` returned without error (5000 call returned all 12). Source (files.py:973,987) clamps to 1000 and passes pageSize; live docstring names My Drive and every shared drive.

---

## `search_files` by name or content, for spreadsheets (was `search_spreadsheets`, removed by #1621)

### TC-D29: (retired)

Retired by #1621: `search_spreadsheets` was removed. A name search through `search_files` and its exclusion of trashed files (#1054) are TC-D75, and a search filtered to one MIME type is TC-D76. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
search_spreadsheets('qa-fixtures') returned 1 result: 'mcp-gee-sweet-qa-fixtures' with id + name + metadata.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-17) ✅ PASS — PR #1083 round 1 (Sky, `47db02a`)**
`search_spreadsheets('qa-fixtures')` → the fixture. Positive control: before trashing, `search_spreadsheets('QA-Trashed-1054')` returned both new spreadsheets. After trashing (`trashed: true` confirmed), it returned `[]`.

**Result (2026-10-17) ✅ PASS — PR #1083 round 2 (Sky, `35a1839`)**
`search_spreadsheets('qa-fixtures')` → the fixture. With TC-D14's setup (positive control passed), no `search_spreadsheets('QA-Trashed-1054')` result had the trashed id after trashing (it returned `[]`).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `search_spreadsheets("qa-fixtures")` returned the fixture with id and name. After trashing, `search_spreadsheets("QA-Trashed-1054")` returned [], so no trashed id.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_spreadsheets("qa-fixtures")` returned the fixture with id and name. After trashing, `search_spreadsheets("QA-Trashed-1054")` returned `[]` (no trashed id).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_spreadsheets('qa-fixtures')` returned the fixture with id+name. With D14's setup (positive control passed), `search_spreadsheets('QA-Trashed-1054')` after trashing returned `[]` — trashed id absent.

---

### TC-D30: Content search

Moved to `search_files` by #1621: `search_spreadsheets` was removed.

**Call**
`search_files(query="Widget", mime_type="application/vnd.google-apps.spreadsheet")`

**Checks**
- Returns spreadsheets containing 'Widget' in their content, under `files`
- Includes {SPREADSHEET_ID} (Sales sheet has 'Widget' in A2)

**Result (2026-09-04) ✅ PASS**
search_spreadsheets('Widget') returned only 'mcp-gee-sweet-qa-fixtures' (= SPREADSHEET_ID) — content match on 'Widget' in Sales!A2.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_spreadsheets("Widget")` returned only {SPREADSHEET_ID}.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_spreadsheets('Widget')` returned {SPREADSHEET_ID} plus this shard's copy of it (QA-anky-E share probe), both content matches.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `search_files(query="Widget", mime_type=spreadsheet)` returned `{files: [{SPREADSHEET_ID}], exhaustive: true}`.

---

### TC-D31: (retired)

Retired by #1621: `search_spreadsheets` was removed. `search_files`' `max_results` is covered by TC-D305. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
search_spreadsheets('test', max_results=2) returned exactly 2 results.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_spreadsheets("test", max_results=2)` returned `[]` (nothing matches 'test' for the SA); to exercise the cap, `search_spreadsheets("", max_results=2)` returned exactly 2 where the uncapped call returned 3.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_spreadsheets('test', max_results=2)` returned `[]` (no matches visible to the SA), so also ran `search_spreadsheets('', max_results=2)` → exactly 2 (of 8 available) and `('Widget', max_results=1)` → exactly 1. Source clamps to 100 (files.py:1352).

---

### TC-D32: (retired)

Retired by #1621: `search_spreadsheets` was removed. A query with a single quote through `search_files` is TC-D78. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
search_spreadsheets("it's") returned `[]` cleanly — no Drive API syntax error. Single-quote injection fix confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_spreadsheets("it's")` returned `[]` cleanly, no syntax error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_spreadsheets("it's")` returned `[]` cleanly, no Drive syntax error.

---

### TC-D33: No results

Moved to `search_files` by #1621: `search_spreadsheets` was removed.

**Call**
`search_files(query="ZZZAbsolutelyNoMatch12345", mime_type="application/vnd.google-apps.spreadsheet")`

**Checks**
- Returns `{"files": [], "exhaustive": true}` — not an error

**Result (2026-09-04) ✅ PASS**
search_spreadsheets('ZZZAbsolutelyNoMatch12345') returned `[]` — not an error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — returned `[]`, not an error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — returned `[]`, not an error.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — returned `{"files": [], "exhaustive": true}`, no error.

---

### TC-D34: (retired)

Retired by #1621: `search_spreadsheets` was removed. An empty or blank `search_files` query is TC-D304's fourth check. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
🔍 search_spreadsheets("") returned all accessible spreadsheets (7), not an error. Behavior: empty query = list-all.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 🔍 `search_spreadsheets("")` returned all 3 accessible spreadsheets (list-all), not an error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 🔍 `search_spreadsheets("")` returned all 8 spreadsheets the SA can see, not an error (empty query = list all).

---

### TC-D261: (retired)

Retired by #1621: `search_spreadsheets` was removed. `search_files`' `starred` field is covered by TC-D260. Don't reuse this ID.

**Result:** PASS (2026-09-17) — `search_spreadsheets(query="qa-fixtures")` returned the fixture entry with `"starred": true` immediately after `star_file`, no cache step needed (uncached tool, as expected). Fixture left unstarred.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — Run on a run-folder copy named `G-copy-qa-fixtures-sheet` (fixture spreadsheet not touched): after `star_file` on the copy, `search_spreadsheets("qa-fixtures")` returned the copy with `"starred": true` (fixture itself `false`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Ran on this shard's copy of the fixture (rule 8) instead of {SPREADSHEET_ID}: `star_file` → starred:true; `search_spreadsheets('QA-anky-E share probe')` entry had `"starred": true`. Teardown `star_file(starred=False)` → false.

---

### TC-D35: (retired)

Retired by #1621: `search_spreadsheets` was removed. A failed `search_files` returning `{"error"}` rather than raising is TC-D304's last check. Don't reuse this ID.

**Result (2026-09-04) ⏭️ SKIP**
Cannot force an auth/API error on a live OAuth session. Error-dict-not-exception path covered by unit tests (test_api_error_returns_error_dict_not_raised family).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Can't force an auth error live.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — can't force an auth/API error on a live session; covered by unit tests.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — can't force an auth/API error on a live session; unit tests cover the error-dict path.

---

## `list_files`

### TC-D36: List all files in a folder (no MIME type filter)

**Prompt**
> "List all files in folder {FOLDER_ID}"

**Checks**
- Returns both spreadsheets and docs
- Each entry has a name, ID, and MIME type
- Trashed files not included

**Result (2026-09-04) ✅ PASS**
list_files(FOLDER_ID) unfiltered returned both spreadsheets and Google Docs (qa-fixtures-doc, qa-large-doc); each entry has id, name, mime_type, web_link; no trashed items.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `list_files({FOLDER_ID})` returned the spreadsheet, 2 docs and the run folder, each with id/name/mime_type. No trashed items.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `list_files(TEST_FOLDER_ID)` returned 6 entries with id/name/mime_type, no trashed items.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID})` returned 22 entries (spreadsheet, docs, folders), each with id/name/mime_type; no trashed items.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID})` returned 24 entries: spreadsheet, docs and folders, each with id/name/mime_type; no trashed items.

---

### TC-D37: Filter by MIME type

**Prompt**
> "List only Google Docs (not spreadsheets) in folder {FOLDER_ID}"

**Checks**
- Returns only items with `mimeType = application/vnd.google-apps.document`
- Spreadsheets excluded

**Result (2026-09-04) ✅ PASS**
list_files(FOLDER_ID, mime_type=document) returned only the 2 Google Docs; spreadsheets excluded.

**Result (2026-09-21) ✅ PASS** — PR #780 (issue #578, dedupe refactor)
list_files(FOLDER_ID, mime_type=document) returned only the 2 Google Docs (qa-fixtures-doc, qa-large-doc); spreadsheets excluded. Behavior unchanged after extracting the mime-type escaping into `_escape_drive_query_mime_type`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — mime_type=document returned 11 entries, all `application/vnd.google-apps.document`; spreadsheet excluded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID}, mime_type=document)` returned 12 entries, all `application/vnd.google-apps.document`; the spreadsheet and folders excluded.

---

### TC-D38: Cache hit on second call

**Prompt** (run twice)
> "List files in {FOLDER_ID} again"

**Checks**
- Second call returns same results
- Logs show `cache hit` for the second call

**Result (2026-09-04) ❌ FAIL**
Two consecutive list_files(FOLDER_ID) calls returned byte-identical results (cache hit). CAVEAT: see TC-D40 — folder cache key omits max_results, so a prior small-max_results fetch poisoned the cache and both calls returned a truncated 2-item list until refresh_cache.
**Corrected (2026-10-17, #1044 audit):** the CAVEAT records a real defect seen in this case: the folder cache served a truncated 2-item list. Fixed the next day by PR #697 (#688); see the 2026-09-05 result.

**Result (2026-09-05) ✅ PASS** — re-verified against PR #697 (issue #688)
Caveat resolved — see TC-D40. Two consecutive list_files(FOLDER_ID) calls with no intervening small-max_results fetch still return byte-identical results.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `Cached 6 files for folder …` then `Drive folder cache hit: …`. The OAuth server's first call missed although the service account had cached the same folder 45 s earlier: rows are now per identity (GHSA-8jqx).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — sequential `list_files({FOLDER_ID}, spreadsheet mime)` returned identical results; log: `Cached 1 files …` then `Drive folder cache hit: {FOLDER_ID} (mime=application/vnd.google-apps.spreadsheet)`. (Two parallel calls both fetched, as expected.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Run on the run folder (unique ID so the shared log is unambiguous): sequential calls → `Cached 2 files for folder …` then `Drive folder cache hit: …` with identical results. Note: two identical calls issued concurrently both fetched (no single-flight) — expected, not a defect.

---

### TC-D39: mime_type=None cache key

**Prompt**
> "List all files in {FOLDER_ID} with no MIME type filter, twice in a row"

**Checks**
- Both calls return the same results
- Cache key with `None` MIME type works correctly — no KeyError or cache miss

**Result (2026-09-04) ✅ PASS**
list_files(FOLDER_ID) with mime_type=None called twice returned identical results, no KeyError / cache miss.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — after `Cached 22 files … (mime=None)`, the next mime=None call logged `Drive folder cache hit … (mime=None)`; no KeyError, results consistent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — two default (mime=None) calls returned identical results; log shows `(mime=None)` cache hit, no KeyError.

---

### TC-D40: max_results clamped

**Prompt**
> "List files in {FOLDER_ID} with a max of 2 results"

**Checks**
- Returns at most 2 files
- Confirms `max_results` clamped to 1–1000

**Result (2026-09-04) ❌ FAIL**
On a FRESH fetch, list_files(FOLDER_ID, max_results=2) returns exactly 2 — clamp works. BUT the first attempt returned 5 items: the folder-listing cache key does NOT include max_results, so a cache hit from an earlier default-max_results call ignored max_results=2. Worse, a subsequent small-max_results fetch then stores a truncated list that later default-max_results calls receive in full. Reproduced twice. Bug: max_results absent from folder cache key -> silently ignored on cache hit + cache poisoning. Ticket candidate.

**Result (2026-09-05) ✅ PASS** — re-verified against PR #697 (issue #688)
Both scenarios re-tested against the real fixture folder (3 items): (1) fresh default fetch (3 items, cached), then max_results=2 -> correctly sliced to exactly 2 (not the prior bug's full 3), then default fetch again -> still 3 (no poisoning). (2) fresh max_results=1 fetch (cached), then default fetch -> correctly treated as a cache miss and returned all 3 (not truncated to 1). `DriveFolderCache` now tracks `rows_fetched` per entry and only serves a cache hit when the prior fetch size was >= the current request, mirroring `SheetDataCache`'s existing sufficiency check. 3 new unit tests added in `tests/test_cache.py`; all 84 cache tests pass.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID}, max_results=2)` returned exactly 2 (served from the complete 22-file cache entry, sliced). `max_results=5000` on another folder returned cleanly (no API error), consistent with the clamp.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — With a complete 2-item listing cached, `list_files(run folder, max_results=1)` returned exactly 1 (served from cache, sliced); a later default call still returned 2 (no poisoning). Source clamps to 1000 (files.py:1103).

---

### TC-D263: A complete listing serves a later, larger `max_results` from cache (issue #698)

**Background:** `list_files` now requests Drive's `nextPageToken` and `incompleteSearch`; a response with neither means the listing is complete, and the cache records it as satisfying *any* later `max_results`. Before #698 a small-`max_results` fetch of a folder with fewer items than requested still recorded only the requested count, so a later larger request always re-fetched. A response *with* a `nextPageToken` (a truncated listing) must still be treated as insufficient for a larger request — that half is TC-D40's scenario 2, re-checked here. The epoch guard (a concurrent mutation's `mark_dirty` not being overwritten by an in-flight `list_files`) and the keep-larger compare-and-set are concurrency races with no deterministic live trigger; they're covered by `tests/test_cache.py::TestSizedCacheRaces` and `tests/drive/test_files.py::TestListFiles::test_mark_dirty_during_fetch_is_not_overwritten`.

**Setup:** `DEBUG_LEVEL=DEBUG` with `LOG_FILE` set on the server under test (same log-based check as TC-D38). Note the fixture folder's item count `N` from a plain `list_files(folder_id={FOLDER_ID})`; this test needs `2 <= N < 50`.

**Steps / Checks**
1. `refresh_cache(folder_id={FOLDER_ID})`, then `list_files(folder_id={FOLDER_ID}, max_results=50)` → returns all `N` items.
2. `list_files(folder_id={FOLDER_ID}, max_results=1000)` → returns the same `N` items, byte-identical to step 1, and the log shows `Drive folder cache hit: {FOLDER_ID}` for this call (no fresh Drive `files.list`).
3. `refresh_cache(folder_id={FOLDER_ID})`, then `list_files(folder_id={FOLDER_ID}, max_results=1)` → exactly 1 item.
4. `list_files(folder_id={FOLDER_ID})` (default `max_results`) → all `N` items, not 1, and the log shows **no** cache hit for this call (the step-3 listing had a `nextPageToken`, so it isn't complete).

**Cleanup:** none (read-only).

**Result (2026-09-23, PR #788 round 1) ✅ PASS** — run against a throwaway folder (`N=2`, a spreadsheet plus a subfolder) instead of `{FOLDER_ID}`, per `run.md`'s fixture-pollution guidance. Run twice. On the second, strictly sequential run: step 1 fetched and logged `Cached 2 files`; step 2 returned the same 2 items with `Drive folder cache hit` and 0.000s; step 3 logged `Cached 1 files`; step 4 returned both items and logged `Cached 2 files` with no cache hit, so it was a fresh fetch. The first run sent some calls in parallel and they ran out of order, but it gave the same hit/miss pattern.

**Result (2026-09-23, PR #788 round 2, `ba3fbb9`) ✅ PASS** — rerun sequentially on the same throwaway folder after reconnecting to the fixed code, which now also requests `incompleteSearch`. The log matched round 1: step 1 `Cached 2 files`, step 2 `Drive folder cache hit`, step 3 `Cached 1 files`, step 4 `Cached 2 files` with no hit. Also re-checked the Sheets gap bug round 1 sent back. On a sheet with data in rows 1–2 and row 10 and rows 3–9 empty, `refresh_cache` → `get_multiple_spreadsheet_summary(rows_to_fetch=5)` → `(rows_to_fetch=20)` now fetches fresh and returns the rows through `["row10a","row10b"]`, where round 1 returned a cached result that hid row 10. A repeat `rows_to_fetch=20` call logged `Sheet data cache hit`. The throwaway fixture was trashed afterwards.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — run on the run folder (N=3), sequential. Step 1 `Cached 3 files`; step 2 (1000) same 3 items, `Drive folder cache hit`; step 3 after refresh `Cached 1 files`, 1 item; step 4 default returned all 3 with `Cached 3 files` and no hit.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Run on the run folder (N=2) for an unambiguous log. 1) refresh, max_results=50 → 2 items (`Cached 2 files`). 2) max_results=1000 → identical, log `Drive folder cache hit`. 3) refresh, max_results=1 → 1 item (`Cached 1 files`). 4) default → 2 items, log shows a fresh `Cached 2 files`, no cache hit.

---

### TC-D41: Pagination limit

**Prompt**
> "List files in a folder with many files"

**Checks**
- 🔍 **Known limitation:** >1000 files silently truncated — note count if relevant

**Result (2026-09-04) ✅ PASS**
🔍 FOLDER_ID has <1000 files (7); no truncation, no pagination token exposed. Known limitation acknowledged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 🔍 {FOLDER_ID} has 22 items, no truncation; limitation noted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 🔍 {FOLDER_ID} has 24 items (<1000); no truncation, no page token exposed. Documented limitation (docstring: one page, may be incomplete).

---

### TC-D42: Trashed files excluded

**Prompt**
> "List files in {FOLDER_ID}"

**Checks**
- Trashed files not in results
- Confirms `trashed=false` is in the Drive query

**Result (2026-09-04) ✅ PASS**
No trashed files appeared in any list_files(FOLDER_ID) result; trashed=false in query confirmed by absence. Re-confirmed in TC-D71.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — trashed QA-Trashed-1054 absent from every later `list_files(run folder)`; no trashed items in {FOLDER_ID} listing.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — trashed QA-Trashed-1054 never appeared in any run-folder `list_files`; no trashed items in {FOLDER_ID} listing.

---

### TC-D43: Cache invalidated after create ⚠️ requires-oauth
**Prompt**
> "Create a spreadsheet called 'QA-ListFilesCache' in {FOLDER_ID}, then list files in that folder"

**Checks**
- New spreadsheet appears in `list_files` results
- Confirms `drive_folder_cache.mark_dirty` fires after `create_spreadsheet`

**Cleanup:** trash 'QA-ListFilesCache' (#886).

**Result (2026-09-04) ✅ PASS**
Created 'QA-ListFilesCache' in FOLDER_ID; immediately present in list_files(FOLDER_ID) with no manual refresh — folder cache mark_dirty fired after create_spreadsheet.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth), throwaway folder under the Shared Drive.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): warm listing, then `create_spreadsheet` logged `Marked drive folder cache dirty`, and the next `list_files` re-fetched (`Cached 7 files`) with the new file listed. File trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Warm listing (4 files), then `create_spreadsheet('QA-ListFilesCache')` in the run folder; next `list_files` listed it (5 files) with no manual refresh.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Warm run-folder listing (3 files), then `create_spreadsheet('QA-ListFilesCache')` in the run folder; the next identical `list_files` listed it (4 files) with no manual refresh.

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — `create_spreadsheet` in FOLDER_ID; the next `list_files(FOLDER_ID)` included 'QA-ListFilesCache'. New Cleanup run: trashed.

---

### TC-D236: md5_checksum present for a binary file, null for a Google Workspace file (issue #274) ⚠️ local-filesystem

**Background:** `list_files` now surfaces Drive's `md5Checksum` field so callers can diff content directly instead of inferring change from `modifiedTime` alone, which upload paths like `upload_local_file` don't always keep in sync with actual content (see `drive_transfer.md` TC-D226's follow-up finding). `{FOLDER_ID}` already contains both `{SPREADSHEET_ID}` and `{DOC_ID}` (per `setup.md`), so no new Workspace fixture needs creating here.

**Prompt**
> Upload a small local file (e.g. `/tmp/qa-236.txt` containing "hello md5") to `{FOLDER_ID}` via `upload_local_file`. Then:
> "List files in {FOLDER_ID}"

**Checks**
- Call `list_files(folder_id="{FOLDER_ID}")`
- The uploaded `qa-236.txt` entry has a non-null `md5_checksum` — a 32-character hex string
- The `{DOC_ID}` fixture's entry (Google Doc, `mimeType: application/vnd.google-apps.document`) has `md5_checksum: null`

**Teardown**
Trash `qa-236.txt` from `{FOLDER_ID}`. Remove `/tmp/qa-236.txt`.

**Result (2026-07-31) ✅ PASS** — uploaded file's `md5_checksum` was `94988405d319a361bd6424b82ab6740d` (32-char hex); the Doc fixture's entry had `md5_checksum: null`.

**Result (2026-09-04) ✅ PASS**
Uploaded /tmp/qa-236.txt via upload_local_file. list_files(FOLDER_ID) shows qa-236.txt with md5_checksum "741fc6b1878e208346359af502dd11c5" (32-char hex, matches local `md5 -q`). DOC_ID fixture entry has md5_checksum: null.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — run in the run folder (not {FOLDER_ID}) with a copy of the fixture doc. Uploaded `qa-236.txt` ("hello md5"); `list_files` showed `md5_checksum: 741fc6b1878e208346359af502dd11c5` (matches local `md5 -q`), and the Doc copy's entry `md5_checksum: null`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Uploaded scratch `qa-236.txt` ("hello md5") to the run folder (substituted for {FOLDER_ID}); `list_files` shows `md5_checksum` "741fc6b1878e208346359af502dd11c5" = local `md5 -q`. {DOC_ID}'s entry in the {FOLDER_ID} listing has `md5_checksum: null`.

---

### TC-D248: Single-quote in MIME type is escaped

Third sibling of TC-D155/TC-D247 (#494, PR #577 QA round) — `list_files` had the
*worst* version of the same bug: `mime_type` was interpolated with **zero** escaping
(not even the broken quote-doubling the other two had), and the `.execute()` call plus
result mapping had no try/except around them at all. Live-reproduced during QA as an
uncaught `HttpError 400 "Invalid Value"`. Fixed with the same backslash-escape
convention and try/except-returns-`{"error": ...}` wrapping used for TC-D155/TC-D247.

**Prompt**
> "List files in {FOLDER_ID}, filtered to a MIME type containing an apostrophe like \"it's a test\""

**Checks**
- No Drive API syntax error and no uncaught exception (previously threw `HttpError 400 "Invalid Value"`)
- Returns `[]` (no real MIME type will match) rather than crashing
- Unit test `test_mime_type_single_quote_is_escaped` confirms `\'` appears in the constructed query string
- Unit test `test_api_error_returns_error_dict_not_raised` confirms a genuine API failure returns `[{"error": ...}]` rather than propagating
- Confirms the folder cache is not populated with a bad entry when the call errors (no `folder_cache.store` on the exception path)

**Result (2026-08-12) ✅** Live `list_files(folder_id=<fixture folder>, mime_type="it's a test")` returned `[]` cleanly, no uncaught exception. 64 unit tests in `tests/drive/test_files.py` pass. Code-inspection confirms `folder_cache.store` sits after the list comprehension inside the `try` block, so an exception path never reaches it — no cache pollution on error.

**Result (2026-09-04) ✅ PASS**
list_files(FOLDER_ID, mime_type="it's a test") returned `[]` cleanly — no HttpError 400 / uncaught exception. Backslash-escape + try/except wrapping confirmed.

**Result (2026-09-21) ✅ PASS** — PR #780 (issue #578, dedupe of the escaping logic into `_escape_drive_query_mime_type`)
list_files(FOLDER_ID, mime_type="it's a test") → `[]` cleanly, no HttpError 400. Regression fix survives the extraction into a shared helper.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID}, mime_type="it's a test")` returned `[]` cleanly, no HttpError. Unit tests `test_mime_type_single_quote_is_escaped` and `test_api_error_returns_error_dict_not_raised` (8 matches in tests/drive/test_files.py) pass at f98c67b7.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_files({FOLDER_ID}, mime_type="it's a test")` returned `[]` cleanly, no HttpError. Unit-test checks not re-run here (unit suite is Aziz's gate).

---

## `create_folder`

### TC-D58: Create in default folder ⚠️ requires-oauth

**Prompt**
> "Create a new folder called 'QA-Folder-Test' in my default folder"

**Checks**
- Response includes a `folderId` and `name: 'QA-Folder-Test'`
- `parent` matches the server's configured `DRIVE_FOLDER_ID` (the `mcp-gee-sweet-shared` Shared Drive root, `{SHARED_DRIVE_ID}`) — **not** `{FOLDER_ID}` (#680: `DRIVE_FOLDER_ID` and `TEST_FOLDER_ID` used to be the same value; they no longer are — the tool resolves "default folder" from `lc.folder_id` = `DRIVE_FOLDER_ID`)
- Folder visible in Drive

**Cleanup:** trash 'QA-Folder-Test'.

**Result (2026-09-04) ✅ PASS**
create_folder('QA-Folder-Test', no parent) → `{folderId, name, parent:"{DRIVE_FOLDER_ID}"}` = DRIVE_FOLDER_ID (Shared Drive root), NOT FOLDER_ID. Visible in list_files.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_folder('QA-Folder-Test')` → `{folderId, name:'QA-Folder-Test', parent:'0APf…PVA'}` = Shared Drive root (DRIVE_FOLDER_ID), not {FOLDER_ID}; listed in `list_files(<shared root>, folder mime)`. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `create_folder('QA-Folder-Test')` → `{folderId, name:'QA-Folder-Test', parent:'0APf…PVA'}` = Shared Drive root (DRIVE_FOLDER_ID), not {FOLDER_ID}; listed in `list_files(<shared root>, folder mime)`. Trashed.

---

### TC-D59: Create with no parent — falls back to the configured default folder ⚠️ requires-oauth

**Prompt**
> "Create a folder called 'QA-Folder-Root' with no parent folder specified"

**Checks**
- Folder created without error
- With `DRIVE_FOLDER_ID` set (it is), `parent` matches the server's `DRIVE_FOLDER_ID` (`{SHARED_DRIVE_ID}`) — `create_folder` uses `parent_folder_id or lc.folder_id`, so "no parent" resolves to the configured default, not personal My-Drive root (#680)
- 🔍 "no parent → personal My-Drive root" is only reachable on a `DRIVE_FOLDER_ID`-unset deployment; not testable in this run

**Cleanup:** trash 'QA-Folder-Root'.

**Result (2026-09-04) ✅ PASS**
create_folder('QA-Folder-Root', no parent) → parent = "{DRIVE_FOLDER_ID}" = DRIVE_FOLDER_ID. Resolves to configured default, not personal My-Drive root.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_folder('QA-Folder-Root')` → parent = Shared Drive root (DRIVE_FOLDER_ID), not My Drive. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `create_folder('QA-Folder-Root')` → parent = Shared Drive root (DRIVE_FOLDER_ID), not My Drive. 🔍 unset path not testable. Trashed.

---

### TC-D60: Cache invalidated after create ⚠️ requires-oauth

**Prompt**
> "Create a folder called 'QA-Folder-Cache' in {FOLDER_ID}, then list files in that folder"

**Checks**
- `list_files` result includes 'QA-Folder-Cache' with `mimeType: application/vnd.google-apps.folder`
- Confirms `drive_folder_cache.mark_dirty` fired for the parent

**Result (2026-09-04) ✅ PASS**
create_folder('QA-Folder-Cache', parent=FOLDER_ID); immediately present in list_files(FOLDER_ID, mime_type=folder) with folder mimeType, no manual refresh — cache mark_dirty fired.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_folder('QA-Folder-Cache', parent=run folder)`; the previously cached unfiltered listing of the run folder then included it with mime `application/vnd.google-apps.folder`, no manual refresh.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — With the run folder's default listing warm (4 files), `create_folder('QA-Folder-Cache', parent=run folder)`; the next identical `list_files` included it with mime `application/vnd.google-apps.folder`, no manual refresh.

---

## `move_file`

### TC-D61: Move a file between two folders ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to move — do not use the fixture spreadsheet. Create two throwaway child folders (`QA-Move-Src`, `QA-Move-Dst`) under `{FOLDER_ID}` for the move endpoints — #680: moving "to the root of My Drive" forced cross-drive-move semantics (ownership transfer, the org's "members can move to My Drive" setting) now that fixtures live in a Shared Drive; the test only cares that the parent changes and both caches invalidate, so move between two ordinary folders instead.

**Prompt**
> "Create a new spreadsheet called 'QA-Move-Test' in folder `{QA_MOVE_SRC_ID}`, then move it to folder `{QA_MOVE_DST_ID}`, then confirm its new parent"

**Checks**
- Response includes `fileId`, `name`, and updated `parent` = `{QA_MOVE_DST_ID}`, no longer `{QA_MOVE_SRC_ID}`
- Both old and new parent caches invalidated — subsequent `list_files` on each folder reflects the change

**Cleanup:** Trash 'QA-Move-Test' and both throwaway folders after the test.

**Result (2026-09-04) ✅ PASS**
Created QA-Move-Src/QA-Move-Dst child folders + 'QA-Move-Test' spreadsheet in Src. move_file → response parent = QA-Move-Dst, no longer Src. list_files(Src)=[] and list_files(Dst)=[QA-Move-Test] with no manual refresh — both parent caches invalidated.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — QA-Move-Src/QA-Move-Dst under the run folder; 'QA-Move-Test' created in Src, both listings warmed (Src=[sheet], Dst=[]). `move_file` → `{fileId,name,parent: Dst}`. Next listings with no refresh: Src=[], Dst=[QA-Move-Test], so both parent caches were invalidated.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — QA-Move-Src/QA-Move-Dst under the run folder; 'QA-Move-Test' created in Src; listings warmed (Src=[sheet], Dst=[]). `move_file` → `{fileId,name,mimeType,parent: Dst}`. Next listings with no refresh: Src=[], Dst=[QA-Move-Test].

---

### TC-D62: Move a folder

**Prompt**
> "Move the folder created in TC-D58 ('QA-Folder-Test') into {FOLDER_ID} — use its folder ID"

**Checks**
- Folder now nested inside `{FOLDER_ID}`
- `mimeType` in response is `application/vnd.google-apps.folder`

**Result (2026-09-04) ✅ PASS**
move_file(QA-Folder-Test → FOLDER_ID) → `{fileId, name:'QA-Folder-Test', mimeType:'application/vnd.google-apps.folder', parent:FOLDER_ID}`. Nested correctly; appears in list_files(FOLDER_ID).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — TC-D58 skipped, so used a run-folder `QA-Folder-Test` created in G-empty and moved it into the run folder (not {FOLDER_ID}): response `{mimeType: application/vnd.google-apps.folder, parent: run folder}`; `list_folders` shows it in the run folder and gone from G-empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — D58 skipped, so created my own 'QA-Folder-Test' in the run folder and moved it into a run-folder subfolder (stand-in for {FOLDER_ID}, rule 8): response `{fileId, name, mimeType: application/vnd.google-apps.folder, parent: <dest>}`; `list_folders(dest)` lists it, and the source no longer does.

---

### TC-D63: Non-existent file ID

**Prompt**
> "Move file 'invalidid123xyz' to {FOLDER_ID}"

**Checks**
- API error propagates cleanly — not a server crash
- Error message identifies the bad file ID

**Result (2026-09-04) ✅ PASS**
move_file('invalidid123xyz', FOLDER_ID) → HttpError 404 "File not found: invalidid123xyz." surfaced cleanly via tool-error channel, names the bad ID, no crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `move_file('invalidid123xyz', …)` → HttpError 404 "File not found: invalidid123xyz." via the tool-error channel; no crash.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — clean tool error: HttpError 404 "File not found: invalidid123xyz.", names the ID, no crash.

---

## `rename_file`

### TC-D64: Rename a file ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to rename.

**Prompt**
> "Create a new spreadsheet called 'QA-Rename-Test' in folder {FOLDER_ID}, then rename it to 'QA-Renamed-File'"

**Checks**
- Response `name` is 'QA-Renamed-File'
- File appears with new name in Drive
- Parent folder cache invalidated — `list_files` reflects the new name

**Cleanup:** Trash 'QA-Renamed-File' after the test.

**Result (2026-09-04) ✅ PASS**
Created 'QA-Rename-Test' in FOLDER_ID, rename_file → response name 'QA-Renamed-File'. list_files(FOLDER_ID) shows 'QA-Renamed-File', no stale 'QA-Rename-Test' — parent cache invalidated.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Created 'QA-Rename-Test' in the run folder and cached a listing showing it; `rename_file` → `name:'QA-Renamed-File'`, parent = run folder; the next `list_files` (same cached query, no refresh) showed 'QA-Renamed-File' and no stale old name. (A stray rename call with a wrong ID I'd typed returned a clean 404; my error, not a defect.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — 'QA-Rename-Test' created in the run folder, spreadsheet listing warmed (showed QA-Rename-Test); `rename_file` → `{fileId, name:'QA-Renamed-File', parent: run folder}`; the next identical listing showed 'QA-Renamed-File' with no refresh.

---

### TC-D65: Rename a folder

**Prompt**
> "Rename the 'QA-Folder-Cache' folder (from TC-D60) to 'QA-Folder-Renamed'"

**Checks**
- Folder name updated in Drive
- Response `name` is 'QA-Folder-Renamed'

**Result (2026-09-04) ✅ PASS**
rename_file(QA-Folder-Cache → 'QA-Folder-Renamed') → response name 'QA-Folder-Renamed'; list_files reflects new name.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — TC-D60 skipped; renamed the run-folder `QA-Folder-Test` to `QA-Folder-Renamed`: response name matches, `list_folders(run folder)` shows the new name.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — own 'QA-Folder-Cache' (D60 skipped) renamed: response name 'QA-Folder-Renamed'; `list_folders(run folder)` shows the new name.

---

### TC-D66: Non-existent file ID

**Prompt**
> "Rename file 'invalidid123xyz' to 'SomeName'"

**Checks**
- API error propagates — not a crash or silent failure

**Result (2026-09-04) ✅ PASS**
rename_file('invalidid123xyz', 'SomeName') → HttpError 404 propagates cleanly, no crash/silent failure.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 naming the ID, surfaced cleanly.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz." propagated cleanly.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — tool error `HttpError 404 ... "File not found: invalidid123xyz."`, propagated cleanly.

---

## `star_file` (issue #139; `unstar_file` deprecated by #1528 and removed by #1621)

**Note:** TC-D202/TC-D203 below predate #388 — at the time they were run, neither `get_file_metadata` nor `list_files` exposed a `starred` field, so verification was round-trip only (the tool's own response was the only readable signal). #388 (TC-D260 below) fixed that; `get_file_metadata`/`list_files`/`search_files` all now surface `starred`.

### TC-D202: `star_file` marks an existing file as starred
**Prompt**
> "Star the spreadsheet {SPREADSHEET_ID}"

**Checks**
- Response has no `error`
- Response `starred` is `true`
- Response `fileId` matches `{SPREADSHEET_ID}` and `name` matches the fixture's actual name

**Cleanup:** `star_file(file_id={SPREADSHEET_ID}, starred=False)` to restore fixture state

**Result:** PASS (2026-07-21) — `star_file` on the fixture spreadsheet returned `{"fileId": "<matches>", "name": "mcp-gee-sweet-qa-fixtures", "starred": true}`, no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on a throwaway spreadsheet; starred state visible in metadata, list_files and search_files.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — run on the run-folder copy `G-copy-qa-fixtures-sheet` (fixture spreadsheet not touched), from an unstarred state: response `{fileId: <copy>, name: "G-copy-qa-fixtures-sheet", starred: true}`, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — run on throwaway QA-Star-1528 (run folder) instead of the fixture (rule 8): no error, `starred: true`, fileId and name match.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — run on throwaway 'Exact Title Test' in the run folder instead of the fixture: `star_file` → `{fileId: <matches>, name: "Exact Title Test", starred: true}`, no error. Unstarred with `star_file(starred=False)` → `starred: false`.

---

### TC-D203: (retired)

Retired by #1621: `unstar_file` was removed. Unstarring through `star_file(starred=False)` is TC-D309. Don't reuse this ID.

**Result:** PASS (2026-07-21) — `unstar_file` on the same fixture spreadsheet (already starred from TC-D202) returned `{"fileId": "<matches>", "name": "mcp-gee-sweet-qa-fixtures", "starred": false}`, no error. Fixture left in its normal unstarred state.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on a throwaway spreadsheet; starred state visible in metadata, list_files and search_files.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — same copy, starred first: `unstar_file` → `starred: false`, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — on QA-Star-1528 after `star_file`: deprecated `unstar_file` returned no error, `starred: false`.

---

### TC-D260: `get_file_metadata`/`list_files`/`search_files` surface the `starred` field (issue #388)

**Background:** TC-D202/TC-D203 above could only verify `star_file`/`unstar_file` round-trip via the mutating tool's own response — there was no way to independently read a file's starred state. #388 adds `starred` to `get_file_metadata`'s, `list_files`'s, and `search_files`'s response fields.

**Setup**
Star {SPREADSHEET_ID} first (`star_file`), so this test starts from a known `starred=true` state. As of this issue's QA round 2 fix, `star_file` (either direction) marks the file's parent folder(s) dirty in `drive_folder_cache`, so `list_files({FOLDER_ID})` reflects the new state immediately with no manual cache step (confirmed live 2026-09-17, both directions). The explicit `refresh_cache(folder_id={FOLDER_ID})` step below is kept anyway — harmless once the fix is in, and it's what round 1's QA pass used to catch the gap before the fix landed.

**Prompt**
> "Get metadata for {SPREADSHEET_ID}, then refresh the folder cache for {FOLDER_ID}, then list files in {FOLDER_ID}, then search for it by name"

**Checks**
- `get_file_metadata({SPREADSHEET_ID})` response includes `"starred": true`
- `refresh_cache(folder_id={FOLDER_ID})` before the next check
- `list_files({FOLDER_ID})` includes an entry for {SPREADSHEET_ID} with `"starred": true`
- `search_files` (matching the fixture's name) includes an entry for {SPREADSHEET_ID} with `"starred": true` (uncached, so no refresh needed here)
- Unstar {SPREADSHEET_ID} (`star_file(file_id={SPREADSHEET_ID}, starred=False)`), then re-run `get_file_metadata` — `"starred": false`

**Teardown**
Ensure {SPREADSHEET_ID} ends unstarred (matches TC-D202/TC-D203's own convention of restoring fixture state).

**Result:** PASS (round 1, 2026-09-17, with the `refresh_cache` step above included). `get_file_metadata` → `starred: true`; `refresh_cache(folder_id=...)`; `list_files` → `starred: true` for the fixture entry; `search_files` → `starred: true` for the fixture entry; `unstar_file` → `starred: false`; `get_file_metadata` re-check → `starred: false`. Round 1 separately confirmed the underlying gap this step existed for: repeating the same sequence *without* `refresh_cache` reproduced a stale `list_files` result (`starred: false`) immediately after starring, while `get_file_metadata` on the same file correctly showed `starred: true`. Sent back to the Dev as a blocking finding (PR #760 comment).

**Result:** PASS (round 2, 2026-09-17, commit `6bad917`) — re-ran the round-1 gap repro *without* any manual `refresh_cache` call: `list_files({FOLDER_ID})` warmed cold, `star_file`, then `list_files({FOLDER_ID})` again with no cache call in between → correctly returned `starred: true` for the fixture entry. Repeated for `unstar_file` → correctly returned `starred: false`, no manual cache call either time. The fix (`star_file`/`unstar_file` now fetch `parents` and call `drive_folder_cache.mark_dirty()` per parent) works as intended. Fixture left unstarred.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on a throwaway spreadsheet; starred state visible in metadata, list_files and search_files.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — on the copy: after star, `get_file_metadata` `starred: true`; `refresh_cache(run folder)`; `list_files(run folder)` entry `starred: true`; `search_files("G-copy-qa-fixtures-sheet")` `starred: true`; `unstar_file` then `get_file_metadata` `starred: false`. Also: the warm `list_files` with no refresh showed `starred: false` right after unstar (parent marked dirty).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — on QA-Star-1528 (run folder) after starring: `get_file_metadata` starred:true, `list_files(run folder)` entry starred:true, `search_files('QA-Star-1528')` entry starred:true; after unstarring, `get_file_metadata` starred:false. (Skipped the redundant refresh_cache step; D309 shows no refresh is needed.)

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — on the same throwaway after starring: `get_file_metadata` `starred: true`; `list_files(run folder)` (warm cache, before any refresh) entry `starred: true`; `search_files(query="Exact Title Test")` entry `starred: true`. After `star_file(starred=False)`, `get_file_metadata` `starred: false`. `refresh_cache(folder_id=<run folder>)` ran after the list check rather than before it; the warm listing was already correct.

---

### TC-D309: `star_file(starred=False)` unstars, and `list_files` shows it with no refresh (#1528)

**Setup:** `create_spreadsheet(title="QA-Star-1528", folder_id={FOLDER_ID})`; note its id. `list_files({FOLDER_ID})` once, so the folder listing is cached.

**Checks**
- `star_file(file_id=<id>)` (no `starred`) returns `starred: true`; `list_files({FOLDER_ID})` with no `refresh_cache` shows the entry `starred: true`.
- `star_file(file_id=<id>, starred=False)` returns `starred: false`; `list_files({FOLDER_ID})`, again with no refresh, shows `starred: false`; `get_file_metadata(<id>)` shows `starred: false`.

**Cleanup:** `delete_file(file_id=<id>, permanent=True)`.

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth). {FOLDER_ID} was a scratch folder on the Shared Drive, listed once before the first star. Spreadsheet `QA-Finder-1528-A` stood in for `QA-Star-1528`. `star_file(id)` returned `starred: true`, and `list_files` with no refresh showed `starred: true`. `star_file(id, starred=False)` returned `starred: false`, and both `list_files` with no refresh and `get_file_metadata` showed `starred: false`. `star_file(id)` then `unstar_file(id)` returned `starred: false`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — QA-Star-1528 created in the run folder (substituted for {FOLDER_ID}), listing cached. `star_file` → true; next `list_files` (no refresh) shows true. `star_file(starred=False)` → false; `list_files` (no refresh) false; `get_file_metadata` false. `star_file` then `unstar_file` → false. Cleanup: `permanent=True` isn't available to the SA (Content manager, see D280), so it goes with the run-folder trash.

---

## `copy_file`

### TC-D67: Copy with auto-assigned name ⚠️ requires-oauth
**Prompt**
> "Copy the spreadsheet {SPREADSHEET_ID} without specifying a new name"

**Checks**
- New file created with name like 'Copy of <original>'
- Response includes a new `fileId` different from `{SPREADSHEET_ID}`
- `web_link` is present and different from the original

**Result (2026-09-04) ✅ PASS**
copy_file(SPREADSHEET_ID) no name → new fileId, name 'Copy of mcp-gee-sweet-qa-fixtures', web_link present and different from original. Parent defaults to source folder (FOLDER_ID).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Run on a throwaway sheet (QA-Create-Explicit) instead of {SPREADSHEET_ID}, per rule 7. `copy_file` no name → 'Copy of QA-Create-Explicit', new fileId, web_link present and different, parent = source's folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Run on a throwaway sheet (QA-Create-Explicit, run folder) instead of {SPREADSHEET_ID}, so the copy lands in the run folder. `copy_file` no name → 'Copy of QA-Create-Explicit', new fileId, web_link present and different, parent = the source's folder.

---

### TC-D68: Copy with explicit name and destination folder ⚠️ requires-oauth
**Prompt**
> "Copy {SPREADSHEET_ID} into {FOLDER_ID} and name the copy 'QA-Copy-Explicit'"

**Checks**
- New file named 'QA-Copy-Explicit' appears in `{FOLDER_ID}`
- Destination folder cache invalidated — `list_files` includes the copy
- Original `{SPREADSHEET_ID}` is unchanged

**Result (2026-09-04) ✅ PASS**
copy_file(SPREADSHEET_ID → FOLDER_ID, 'QA-Copy-Explicit') → appears in list_files(FOLDER_ID) with no manual refresh (dest cache invalidated). Original SPREADSHEET_ID metadata unchanged (name, trashed=false).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Source the same throwaway sheet (rule 7), destination QA-Move-Dst (listing cached). Copy 'QA-Copy-Explicit' appeared in the next `list_files(Dst)` without refresh; source metadata unchanged (name, parents, modified_time, trashed=false).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Source {SPREADSHEET_ID} (read only), destination QA-Move-Dst (listing warm, 1 file) instead of {FOLDER_ID}. 'QA-Copy-Explicit' appeared in the next `list_files(Dst)` without refresh; fixture metadata before/after identical (name, parents, modified_time 18:37:38.499Z, trashed=false).

---

### TC-D69: Copy a Google Doc ⚠️ requires-oauth
**Prompt**
> "Copy {DOC_ID} and name it 'QA-Doc-Copy'"

**Checks**
- New doc created independently of the original
- `mimeType` is `application/vnd.google-apps.document`
- Edits to the copy do not affect the original

**Result (2026-09-04) ✅ PASS**
copy_file(DOC_ID, 'QA-Doc-Copy') → new independent fileId, mimeType application/vnd.google-apps.document.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `copy_file(DOC_ID, 'QA-Doc-Copy', folder_id=run folder)` (folder given so the copy lands in the run folder) → new fileId, mimeType `application/vnd.google-apps.document`. Inserted 'SHARDH-COPY-EDIT' into the copy: `find_in_doc` finds it in the copy, not in the original.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `copy_file(DOC_ID, 'QA-Doc-Copy', folder_id=run folder)` → new fileId, mimeType `application/vnd.google-apps.document`. Inserted 'SHARDG-COPY-EDIT' into the copy: `find_in_doc` finds it in the copy (1 match), none in the original.

---

### TC-D70: Attempt to copy a folder ⚠️ requires-oauth

**Prompt**
> "Copy the folder from TC-D65 ('QA-Folder-Renamed') to see if folder copy is supported"

**Checks**
- 🔍 **Known API limitation:** Drive API does not support copying folders — expect an API error
- Error message should be clear, not a server crash

**Result (2026-09-04) ✅ PASS**
🔍 copy_file on folder 'QA-Folder-Renamed' → HttpError 403 "This file cannot be copied by the user." (reason cannotCopyFile) — clean API error, no crash. Known Drive API limitation confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — 🔍 Used QA-Folder-Cache (TC-D65's folder isn't this shard's). `copy_file` → HttpError 403 "This file cannot be copied by the user." (cannotCopyFile), clean tool error, no crash. Drive API limitation as documented.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — 🔍 Used QA-Folder-Cache (TC-D65's folder isn't this shard's). `copy_file` → HttpError 403 "This file cannot be copied by the user." (cannotCopyFile) as a clean tool error, no crash. Drive API limitation as documented.

---

## `delete_file`

### TC-D71: Trash a file (default — recoverable) ⚠️ destructive

**Prompt**
> "Trash the file 'QA-Renamed-File' from TC-D64 — use permanent=False"

**Checks**
- Response: `{"fileId": ..., "action": "trashed"}`
- File no longer appears in `list_files` for its folder (trashed files excluded)
- File is recoverable from Drive Trash

**Result (2026-09-04) ✅ PASS**
delete_file('QA-Renamed-File', permanent=False) → `{fileId, action:"trashed"}`. No longer in list_files(FOLDER_ID) (trashed excluded). Recoverable from Trash. Re-confirms TC-D42.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — TC-D64 skipped, so created `QA-Renamed-File` in the run folder; `delete_file(permanent=False)` → `{fileId, action: "trashed"}`; absent from the next `list_files(run folder)`. Recoverability shown by TC-D269 on the same path.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — D64's file skipped, so trashed QA-Star-1528: `{fileId, action: "trashed"}`; next `list_files(run folder)` no longer lists it; recoverable (restored in D269).

---

### TC-D72: Permanently delete a file ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to permanently delete.

**Prompt**
> "Create a new spreadsheet called 'QA-Delete-Permanent' in folder {FOLDER_ID}, then permanently delete it using permanent=True"

**Checks**
- Response: `{"fileId": ..., "action": "deleted"}`
- File is completely gone — not in Trash, not in any folder
- Parent folder cache invalidated

**Result (2026-09-04) ✅ PASS**
Created 'QA-Delete-Permanent' in FOLDER_ID; delete_file(permanent=True) → `{fileId, action:"deleted"}`. Absent from list_files afterward — folder cache invalidated.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Created 'QA-Delete-Permanent' in QA-Move-Src (listing cached showing it); `delete_file(permanent=True)` → `{fileId, action:"deleted"}`; next `list_files` = [] without refresh; `get_file_metadata` → 404 File not found (gone, not in trash).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Created 'QA-Delete-Permanent' in QA-Move-Src (listing showed it); `delete_file(permanent=True)` → `{fileId, action:"deleted"}`; next `list_files` = [] without refresh; `get_file_metadata` → 404 File not found (gone, not in trash).

---

### TC-D73: Trash a folder ⚠️ destructive

**Prompt**
> "Trash the 'QA-Folder-Renamed' folder from TC-D65"

**Checks**
- Folder and its contents moved to Trash
- `search_files(mime_type="application/vnd.google-apps.folder", folder_id=<its parent>, max_results=100)` no longer includes its id

**Result (2026-09-04) ✅ PASS**
delete_file('QA-Folder-Renamed', permanent=False) → `{fileId, action:"trashed"}`. list_folders(FOLDER_ID) no longer lists it (only QA-Folder-Test, QA-Move-Src, QA-Move-Dst remain).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — trashed run-folder `QA-Folder-Renamed` (holding spreadsheet `QA-Folder-Content`): `{action: "trashed"}`; `list_folders(run folder)` no longer shows it; the child's metadata reads `trashed: true`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `delete_file(QA-Folder-Renamed)` → `{action: "trashed"}`; `list_folders(run folder)` no longer shows it.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — in a throwaway run folder, a folder renamed to 'QA-Folder-Renamed' holding spreadsheet 'QA-Folder-Content': `delete_file` → `{action: "trashed"}`; `search_files(mime_type=folder, folder_id=<run folder>, max_results=100)` no longer lists its id, and the child's metadata reads `trashed: true`. Permanently deleted with the run folder.

---

### TC-D74: Non-existent file ID

**Prompt**
> "Delete file 'invalidid123xyz'"

**Checks**
- API error propagates — not a crash
- No cache mutation occurs for a non-existent file

**Result (2026-09-04) ✅ PASS**
delete_file('invalidid123xyz') → HttpError 404 propagates cleanly, no crash. No cache mutation (parents fetch fails before any mutation).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 from the pre-flight `parents,driveId,capabilities` get, before any mutation; clean tool error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 from the pre-flight `files.get` (parents,driveId,capabilities), so no delete and no cache mutation; clean error.

---

### TC-D280: Permanent delete without permanent-delete permission — clear error, file kept (issue #876) ⚠️ destructive

**Requires:** an identity with the **Content manager** role (not Manager) on the `mcp-gee-sweet-shared` Shared Drive. The QA service account is added at exactly that role (`setup.md` Step 1), so run this on a service-account server (`mcp-gee-sweet-sa`, or the lane's own server relaunched with `AUTH_METHOD=service_account`). An OAuth identity that manages the Shared Drive gets `canDelete: true` and can't reproduce this.

**Setup:** `upload_file(name="QA-876-Delete-Denied.txt", content="x", folder_id={FOLDER_ID})` as the Content-manager identity. Note the returned file ID.

**Steps**
1. `delete_file(file_id=<id>, permanent=True)`
2. `get_file_metadata(file_id=<id>)`
3. `delete_file(file_id=<id>, permanent=False)`

**Checks**
- Step 1 fails with a `ValueError` saying the identity lacks permanent-delete permission, noting that on a Shared Drive this usually requires the Manager role, and suggesting `permanent=False`. It is **not** Drive's `HttpError 404 "File not found"`.
- Step 2 returns the file with `trashed: false`: nothing was deleted.
- Step 3 returns `{"fileId": <id>, "action": "trashed"}`.

**Cleanup:** step 3 leaves the file in the Shared Drive's trash. Purge it with `delete_file(file_id=<id>, permanent=True)` from an identity with the Manager role (e.g. the lane's OAuth server), or leave it for a later `empty_trash(drive_id={SHARED_DRIVE_ID})` run.

**Result (2026-10-04) ✅ PASS**
Run as the QA service account (Content manager) from a fresh interpreter in the kit worktree driving PR #888's `delete_file` (kit's server is OAuth/Manager). Pre-check: `capabilities={canDelete: false, canTrash: true}`, file on the Shared Drive. Step 1 raised `ValueError` naming missing permanent-delete permission + `permanent=False` hint; no `files().delete` sent. Step 2 `trashed: false`. Baseline: a raw `files().delete` as the same SA still returns Drive's `404 "File not found"`, so the pre-flight check is what fixes it. Step 3 `{"action": "trashed"}`, then `trashed: true`. Cleanup: `delete_file(permanent=True)` via kit's OAuth (Manager) server returned `{"action": "deleted"}`, which also covers the `canDelete: true` path live.

**Result (2026-10-04, round 2) ✅ PASS**
Re-run the same way against `255512b` (Shared Drive note scoped to `driveId`). Step 1's `ValueError` now reads "...lacks permanent-delete permission on it. On a Shared Drive this usually requires the Manager role. Use permanent=False to move it to the trash instead." Steps 2–3 and the raw-delete 404 baseline as in round 1. Cleanup via kit's reconnected OAuth server: `{"action": "deleted"}`. The My Drive (no `driveId`) wording isn't live-tested: it needs a file owned by someone else, where a wrong result would be a real permanent delete. Unit test `test_delete_file_permanent_without_can_delete_on_my_drive_omits_shared_drive_note` covers it.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Environmental: needs the SA identity plus a personal-Drive folder / a Content-manager SA.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — SA (Content manager), file uploaded to the run folder. Step 1: error "Cannot permanently delete file …: the authenticated identity lacks permanent-delete permission on it. On a Shared Drive this usually requires the Manager role. Use permanent=False to move it to the trash instead." (not a 404). Step 2: `trashed: false`. Step 3: `{action: "trashed"}`. Left in the Shared Drive trash.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — SA (Content manager). `upload_file('QA-876-Delete-Denied.txt', 'x', run folder)`. Step 1 `delete_file(permanent=True)` → error "Cannot permanently delete file …: the authenticated identity lacks permanent-delete permission on it. On a Shared Drive this usually requires the Manager role. Use permanent=False to move it to the trash instead." (not a 404). Step 2 `trashed: false`. Step 3 → `{action: "trashed"}`. Left in the Shared Drive trash.

---

## `restore_file`

### TC-D269: Restore a trashed file ⚠️ destructive

*Formerly TC-D202, which collided with `star_file`'s own TC-D202 above; renumbered per #590.*

**Setup:** Create a throwaway spreadsheet in {FOLDER_ID}, then trash it (`delete_file` with `permanent=False`).

**Prompt**
> "Restore file 'QA-Restore-Test' back from the trash"

**Checks**
- Response: `{"fileId": ..., "action": "restored"}`
- File reappears in `list_files` for {FOLDER_ID} (no longer trashed)
- Parent folder cache invalidated

**Result (2026-07-21) ✅** — Created "QA-Restore-Test" in {FOLDER_ID}, trashed it, then `restore_file` returned `{"fileId": "12GPwkr-...", "action": "restored"}`. Follow-up `list_files` on {FOLDER_ID} showed the file present with no manual `refresh_cache` needed, confirming the parent-folder cache was invalidated by the tool itself. Cleaned up (permanently deleted) after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
restore_file restored; bad ID gives 404.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — created `QA-Restore-Test` in the run folder, trashed, `restore_file` → `{action: "restored"}`; it reappears in `list_files(run folder)` with no manual refresh.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — restored the trashed QA-Star-1528: `{fileId, action: "restored"}`; next `list_files(run folder, spreadsheet)` lists it again with no refresh (parent cache invalidated).

---

### TC-D270: Restore a non-existent file ID

*Formerly TC-D203, which collided with `unstar_file`'s own TC-D203 above; renumbered per #590.*

**Prompt**
> "Restore file 'invalidid123xyz'"

**Checks**
- Returns an API error (404 "File not found") — not a crash, and not a silent no-op
- No cache mutation occurs for a non-existent file

**Result (2026-07-21) ✅ (behavior) / ⚠️ docstring gap** — Returned `HttpError 404: "File not found: invalidid123xyz."` — propagates cleanly, no crash. This also live-confirms a code-review finding: the tool's own docstring says it "has no effect on a file that was permanently deleted," which reads as a silent no-op, but the actual behavior for any non-existent file_id (including a permanently-deleted one) is this same 404 error, not a no-op. See PR comment.

**Update (2026-07-21, post-fix):** docstring corrected (123884a) to state the API-error behavior explicitly instead of "has no effect." Behavior itself was already correct pre-fix (this was a documentation-only gap) — no re-run needed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
restore_file restored; bad ID gives 404.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz." from the parents lookup; not a silent no-op, no mutation.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz.", raised before any update, so no cache mutation.

---

## `empty_trash`

### TC-D204: Empty trash (default) — My Drive only ⚠️ destructive

**⚠️ This empties every file in the caller's My Drive trash, not just files created by this QA run.** Before running live, confirm with the operator that nothing else in My Drive's trash needs to survive. Shared Drive trash is untouched by a default call (no `drive_id`) — see TC-D205 for the Shared-Drive-scoped case.

**Setup:** Create a throwaway spreadsheet in {FOLDER_ID} and trash it (`delete_file` with `permanent=False`).

**Prompt**
> "Empty the Drive trash"

**Checks**
- Response: `{"action": "trash_emptied", "drive_id": None}`
- The throwaway spreadsheet from Setup is now permanently gone — `restore_file` on it returns an API error, not a success
- Any other file already in My Drive's trash before this test ran is also now permanently gone (confirm this is expected before running)
- A file that was, at the time of this call, sitting in a Shared Drive's trash (if one exists) is unaffected

**Note (2026-07-21):** the original single `empty_trash` test case was held, not run, during code review — `empty_trash` omitted Shared Drive scoping (`driveId`) entirely, so QA held off live-testing an implementation expected to be redesigned rather than exercise it against the account's real trash (see PR comment). That gap is what led to this case being split into TC-D204 (My Drive, now the explicit default) and TC-D205 (Shared Drive, new). Neither has a live pass yet against the fixed implementation.

**Result (2026-07-21) skipped, by operator decision** — unit tests (`test_empty_trash_defaults_to_my_drive_no_drive_id`, `test_empty_trash_api_error_propagates`) confirm the code path via mocks; operator chose to verify the real destructive My-Drive-wide effect through a different means rather than live here.

**Result (2026-09-04) ⏭️ SKIP**
destructive — `empty_trash()` (no drive_id) permanently empties the OAuth user's ENTIRE personal My Drive trash (qa-owner@example.com), far beyond the QA fixture set. TC itself mandates operator confirmation; historic runs skipped by operator decision. Unit tests (test_empty_trash_defaults_to_my_drive_no_drive_id, test_empty_trash_api_error_propagates) cover the path. NON-PRE-APPROVED SKIP — operator decision needed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
empty_trash on a whole trash; not run during a shared pass.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — destructive outside the run folder (empties a whole trash); deferred to Aziz per shard assignment.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — empties a whole trash beyond this shard's run folder; not covered by rule 10's run-folder approval and not run during a shared pass. Deferred to Aziz.

---

### TC-D205: Empty trash scoped to a specific Shared Drive ⚠️ destructive

**Requires a Shared Drive fixture** — use `SHARED_DRIVE_ID` from `.env` (the `mcp-gee-sweet-shared` Shared Drive, provisioned 2026-09-02). If for some reason no Shared Drive is available, skip this case and note it as such rather than fabricating a result.

**⚠️ This empties every file in the *named Shared Drive's* trash**, not just files created by this QA run, and does not touch My Drive's trash.

**Setup:** In the target Shared Drive, create a throwaway file and trash it.

**Prompt**
> "Empty the trash for Shared Drive {SHARED_DRIVE_ID}"

**Checks**
- Response: `{"action": "trash_emptied", "drive_id": "{SHARED_DRIVE_ID}"}`
- The throwaway file from Setup is now permanently gone from that Shared Drive
- My Drive's own trash (if it has unrelated trashed files) is unaffected

**Result (2026-07-21) skipped** — `list_drives` returned no Shared Drives accessible to this QA account. Unit test `test_empty_trash_with_drive_id_scopes_to_shared_drive` confirms the `driveId` passthrough via mock; no live Shared Drive fixture existed to verify end-to-end.

**2026-09-02:** blocker resolved — the `mcp-gee-sweet-shared` Shared Drive (`SHARED_DRIVE_ID`) now exists and the QA identity has full write access. This case is runnable; still needs a live destructive run against the fixed implementation.

**Result (2026-09-04) ⏭️ SKIP**
`empty_trash(drive_id=SHARED_DRIVE_ID)` was BLOCKED by the Claude Code auto-mode permission classifier (not a tool error — harness-level denial of the destructive action). Could not execute or work around. Setup (create+trash 'QA-D205-trash-victim' in Shared Drive) completed, then the victim was cleaned up via delete_file(permanent=True). NON-PRE-APPROVED SKIP — needs operator to permit empty_trash or run it manually. Also note: with parallel shards active, an unscoped Shared-Drive trash purge would also drop other shards' pending-verification trashed fixtures.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
empty_trash on a whole trash; not run during a shared pass.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — would purge the whole Shared Drive trash including other shards' trashed files; deferred to Aziz per shard assignment.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — would purge other shards' trashed files in the shared Shared Drive mid-pass; deferred to Aziz.

---

## `search_files`

### TC-D75: Search by name across all MIME types

**Setup (#1054):**
1. `create_spreadsheet(title="QA-Trashed-1054-Sheet", folder_id={FOLDER_ID})` and `create_folder(name="QA-Trashed-1054-Folder", parent_folder_id={FOLDER_ID})`; note both ids.
2. Positive control: `search_files(query="QA-Trashed-1054")`, `search_files(query="QA-Trashed-1054", mime_type="application/vnd.google-apps.folder")`, and `search_files(query="QA-Trashed-1054", folder_id={FOLDER_ID})` must each return the ids they should (both; the folder; both). Drive's search index can lag a new file, so retry until they do; a negative check run before this proves nothing.
3. `delete_file(file_id=<id>, permanent=False)` on each. `get_file_metadata` must report `trashed: true` for both before you continue.

**Prompt**
> "Search files for 'QA' — no MIME type filter"

**Checks**
- Returns a mix of docs, spreadsheets, and folders created during QA
- Each result has `id`, `name`, `mimeType`, `modified_time`, and `web_link`
- No result of `search_files(query="QA-Trashed-1054")` or `search_files(query="QA-Trashed-1054", mime_type="application/vnd.google-apps.folder")` has either trashed fixture's id (#1054). Match by id, not by an empty result: fullText search also matches any live doc that mentions the name, such as a QA run log.

**Cleanup:** `delete_file(file_id=<id>, permanent=True)` on both, or leave them in the trash for a later `empty_trash` run. TC-D77 reuses them if run in the same pass, so clean up after TC-D77.

**Result (2026-09-04) ✅ PASS**
search_files('QA') no filter → mix of spreadsheets, docs, folders, text/plain; each entry has id, name, mimeType, modified_time, web_link (also owners=[], parent).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-10-17) ✅ PASS — PR #1083 round 1 (Sky, `47db02a`)**
`search_files('QA')` → a mix of spreadsheets, docs, and a folder, each with id/name/mimeType/modified_time/web_link. Positive control: before trashing, `search_files('QA-Trashed-1054', folder_id={FOLDER_ID})` returned the sheet, the folder, and TC-D14's sheet. After trashing, `search_files('QA-Trashed-1054')` (unscoped) and the same call with `mime_type='application/vnd.google-apps.folder'` both returned `[]`.

**Result (2026-10-17) ✅ PASS — PR #1083 round 2 (Sky, `35a1839`)**
Revised setup with fresh fixtures. Step 2 positive controls returned the expected ids on the first try: unscoped → both (plus TC-D14's sheet), `mime_type=folder` → the folder, `folder_id={FOLDER_ID}` → both. After trashing (`trashed: true` on both), no result of the unscoped or `mime_type=folder` search had either id.

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`kai-sa`: The #1054 checks pass: positive controls found both QA-Trashed-1054 fixtures, and after trashing neither appears in `search_files("QA-Trashed-1054")` (also with mime_type=folder). Failing check: "Returns a mix of docs, spreadsheets, and folders": under the service account, unscoped `search_files("QA")` returned only the fixture spreadsheet; the folder-scoped search finds them all, and an OAuth server finds them unscoped. Not a regression (no `corpora` before or after #1054). Tracked in #1127.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — Setup in the run folder: positive controls returned the right ids first try (unscoped → both, mime=folder → the folder, folder_id=run folder → both); both trashed (`trashed: true`). Unscoped `search_files("QA", max_results=100)` under the SA returned ~100 results across docs, spreadsheets, folders, text/csv/png/gzip from many folders (the #1127 failure from v0.9.3 is gone), each with id/name/mimeType/modified_time/web_link. After trashing, unscoped and mime=folder `QA-Trashed-1054` searches returned `[]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Setup in the run folder (substituted for {FOLDER_ID}): QA-Trashed-1054-Sheet + -Folder; positive controls first try (unscoped → both, mime=folder → folder, folder-scoped → both). Trashed both (trashed:true). `search_files('QA', max_results=40)` → docs, spreadsheets, folders, PNG/txt, each with id/name/mimeType/modified_time/web_link; `exhaustive:false` (more exist). After trashing, unscoped and mime=folder `QA-Trashed-1054` searches returned `[]` — neither id.

---

### TC-D76: Search with MIME type filter

**Prompt**
> "Search for files named 'QA' that are Google Docs only"

**Checks**
- All results have `mimeType: application/vnd.google-apps.document`
- Spreadsheets and folders excluded

**Result (2026-09-04) ✅ PASS**
search_files('QA', mime_type=document) → all results mimeType application/vnd.google-apps.document; no spreadsheets/folders.

**Result (2026-09-21) ✅ PASS** — PR #780 (issue #578, dedupe refactor)
search_files('QA', mime_type=document) → all 20 results mimeType application/vnd.google-apps.document; no spreadsheets/folders. Behavior unchanged after switching this call site to the shared `_escape_drive_query_mime_type` helper.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_files("QA", mime_type=document, max_results=8)` → 8 results, all `application/vnd.google-apps.document`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_files('QA', mime_type=document, max_results=6)` → 6 entries, all `application/vnd.google-apps.document`.

---

### TC-D77: Search with folder filter

**Setup (#1054):** the trashed `QA-Trashed-1054-Sheet` and `QA-Trashed-1054-Folder` from TC-D75's setup, whose positive control already covers the `folder_id` search. If TC-D75 didn't run in this pass, run its setup (all three steps).

**Prompt**
> "Search for files with 'QA' in the name, but only in {FOLDER_ID}"

**Checks**
- All results have `parent` matching `{FOLDER_ID}`
- Files from other folders excluded
- No result of `search_files(query="QA-Trashed-1054", folder_id={FOLDER_ID})` has either trashed fixture's id (#1054: trashed files were returned)
- A quote in `folder_id` can't reopen the query (#1054 round 1): `search_files(query="QA-Trashed-1054", folder_id="x' in parents or trashed=true or 'y")` returns either `[]` or an `{"error": ...}` item, and no result has either trashed fixture's id. Before the fix, the raw `'` closed the folder string and the `or trashed=true` brought the trashed fixtures back.

**Cleanup:** `delete_file(file_id=<id>, permanent=True)` on both, or leave them in the trash for a later `empty_trash` run.

**Result (2026-09-04) ✅ PASS**
search_files('QA', folder_id=FOLDER_ID) → every result has parent = FOLDER_ID; files from other folders excluded.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-10-17) ✅ PASS — PR #1083 round 1 (Sky, `47db02a`)**
`search_files('QA', folder_id={FOLDER_ID})` → 3 results, all with `parent` = `{FOLDER_ID}`. `search_files('QA-Trashed-1054', folder_id={FOLDER_ID})` returned all 3 fixtures before trashing and `[]` after.

**Result (2026-10-17) ✅ PASS — PR #1083 round 2 (Sky, `35a1839`)**
`search_files('QA', folder_id={FOLDER_ID})` → 3 results, all with `parent` = `{FOLDER_ID}`. No result of the `folder_id` search for `QA-Trashed-1054` had either trashed id. Injection check: `folder_id="x' in parents or trashed=true or 'y"` returned a single `{"error": "Search failed: <HttpError 404 … File not found: .>"}` item. The request URL shows the escaped query (`'x\' in parents or trashed=true or \'y' in parents`), so Drive read the whole value as one folder ID, and no trashed fixture came back. `list_spreadsheets` with the same `folder_id` raised the same 404 as a tool error (that tool has no try/except, which is pre-existing).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `search_files("QA", folder_id={FOLDER_ID})` returned 4 results, all with parent = FOLDER_ID. `search_files("QA-Trashed-1054", folder_id=run folder)` returned [] after trashing. The injection `folder_id="x' in parents or trashed=true or 'y"` returned one `{"error": "Search failed: HttpError 404 File not found"}` item. The URL shows the escaped query, and no trashed id came back.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_files("QA", folder_id={FOLDER_ID})` → 13 results, every `parent` = {FOLDER_ID}. `search_files("QA-Trashed-1054", folder_id=run folder)` → `[]` after trashing. Injection `folder_id="x' in parents or trashed=true or 'y"` → one `{"error": "Search failed: <HttpError 404 … File not found: .>"}` item; URL shows the escaped query; no trashed id.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_files('QA', folder_id=<run folder>)` → 3 results, all `parent` = run folder. Folder-scoped `QA-Trashed-1054` after trashing → `[]`. Injection `folder_id="x' in parents or trashed=true or 'y"` → `{"error": "Search failed: … 404 File not found: ."}`; request URL shows the quote escaped (`'x\' in parents … \'y' in parents`), no trashed id returned.

---

### TC-D78: Query with single quote

**Prompt**
> "Search files for \"it's a test\""

**Checks**
- No Drive API syntax error
- Returns results (possibly empty) — confirms `'` is safely escaped

**Result (2026-09-04) ✅ PASS**
search_files("it's a test") → `[]` cleanly, no Drive API syntax error. Single-quote escaped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-10-24) ✅ PASS — PR #1200 (#1127), QA round 1 (Sky)**
OAuth (`mcp-gee-sweet-sky`, on the PR head): positive controls found both #1054 fixtures (all three searches), then after trashing both (`trashed: true` confirmed), `search_files('QA', max_results=100)` returned docs, spreadsheets and folders, each entry with id/name/mimeType/modified_time/web_link, and neither trashed id in either `QA-Trashed-1054` search. Service account (fresh interpreter in the QA worktree, this branch's registered `search_files` with a `service_account.Credentials` Drive client, run twice): `search_files('QA', max_results=100)` → 16 results spanning docs, spreadsheets and folders (the check that failed before #1127).

**Result (2026-10-24) ✅ PASS — PR #1200 QA round 2 (Sky) @ 0073914c**
Service account (fresh interpreter, this head): `search_files('QA', max_results=100)` → 16 results spanning docs, spreadsheets and folders, each with id/name/mimeType/modified_time/web_link. The round-2 commit doesn't touch `search_files`' query or trashed filter, so the OAuth trashed-fixture checks from round 1 weren't rerun.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `search_files("it's a test")` → 19 fullText matches, no syntax error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `search_files("it's a test", max_results=3)` → 3 results, no syntax error.

---

### TC-D299: Unscoped search under a service account finds Shared Drive files it never opened (#1127)

**Servers:** an OAuth server for setup and cleanup, and a service-account server (e.g. `mcp-gee-sweet-kai-sa`) for every check. Run on an OAuth server only, this case proves nothing: the bug was that Drive's default `user` corpus leaves out Shared Drive files the *service account* hasn't created or opened.

**Setup:**
1. On the OAuth server: `create_doc(title="QA-Untouched-1127-Doc", folder_id={FOLDER_ID})` and `create_spreadsheet(title="QA-Untouched-1127-Sheet", folder_id={FOLDER_ID})`; note both ids. From here until cleanup, call nothing on the service-account server that reads either file by id (`get_file_metadata`, `get_doc_as_markdown`, `get_sheet_data`, ...). Once the service account opens a file, the file enters its `user` corpus and the case stops reproducing the bug. Listing and search calls don't count as opening.
2. Positive control, on the service-account server: `search_files(query="QA-Untouched-1127", folder_id={FOLDER_ID})` must return both ids. Drive's search index can lag a new file, so retry until it does; an unscoped check run before this proves nothing.

**Checks** (all on the service-account server, none with a folder):
- `search_files(query="QA-Untouched-1127")` returns both ids.
- `search_files(query="QA-Untouched-1127", mime_type="application/vnd.google-apps.spreadsheet")` returns the spreadsheet's id.
- `search_files(modified_within_days=1, mime_type="application/vnd.google-apps.spreadsheet", max_results=100)` includes the spreadsheet's id, and `search_files(modified_within_days=1, mime_type="application/vnd.google-apps.document", max_results=100)` includes the doc's id.
- Before the fix, each of these returned neither id while the step-2 control found both.

**Cleanup:** on the OAuth server, `delete_file(file_id=<id>, permanent=True)` on both.

**Result (2026-10-24) ✅ PASS — PR #1200 (#1127), QA round 1 (Sky)**
Setup on `mcp-gee-sweet-sky` (OAuth); every check in a fresh interpreter in the QA worktree, calling this branch's registered tool functions with a `service_account.Credentials` Drive client (no live server runs this branch as a service account). The fixtures were never read by id from the service account. Positive control (folder-scoped `search_files`) found both on the first try. Bug reproduced first: the same raw `files().list` query without `corpora` returned neither id, and with `corpora="allDrives"` returned both (`incompleteSearch=False` both ways). Checks, run twice with identical results: unscoped `search_files` → both ids; `search_spreadsheets` → the spreadsheet; `list_recent_files(days=1, …spreadsheet, 100)` → the spreadsheet; `list_recent_files(days=1, …document, 100)` → the doc. Cleanup: both permanently deleted from OAuth.

**Result (2026-10-24) ✅ PASS — PR #1200 QA round 2 (Sky) @ 0073914c**
Rerun from scratch on the new head, because it moves the all-drives flags into `_list_drive_files`, which `list_recent_files` uses. Fresh fixtures, same method as round 1. Positive control found both. The raw query without `corpora` again returned neither, and with `allDrives` returned both. Unscoped `search_files` → both ids; `search_spreadsheets` → the spreadsheet; `list_recent_files` (spreadsheet / document, `days=1`, 100) → each id. Under OAuth, `list_recent_files(max_results=100)` → 41 results, no error. Cleanup: both permanently deleted.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Every check has to run as the service account. This shard may call only the OAuth `ash` prefix, and rule 4 bars borrowing an SA key for a fresh-interpreter run, since Aziz's worktree config has no SA credentials of its own. Without the SA checks the OAuth setup proves nothing, so I didn't create the fixtures. Needs SA identity, deferred to Aziz (setup on an OAuth server, checks on kai-sa/sa).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on `mcp-gee-sweet-sa`** — Setup substitute: no OAuth server in this shard, so instead of creating two fixtures I picked two existing Shared Drive files another identity created today and the SA never read by id: doc `qa-959-rev` and spreadsheet `QA TC-D328 wide`. A scratch script (SA key in place, listing calls only) confirmed both are outside the SA's default `user` corpus: the same `files().list` by name without `corpora` returned neither, with `corpora="allDrives"` both (the case's own bug reproduction, standing in for the folder-scoped control). Checks, no folder: `search_files(query="QA TC-D328 wide")` → the spreadsheet; `search_files(query="qa-959-rev")` → the doc; `search_spreadsheets(query="QA TC-D328 wide")` → the spreadsheet; `list_recent_files(days=1, mime_type=spreadsheet, max_results=100)` includes the spreadsheet; `list_recent_files(days=1, mime_type=document, max_results=100)` includes the doc. Deprecated `search_spreadsheets`/`list_recent_files` called by their listed names (the server lists them). No cleanup: the files aren't this shard's.

**Result (2026-12-13, PR #1881 round 1, Kit) ⏭️ SKIP** — every check has to run as the service account. This shard may not call the `-sa` server, and neither the worktree's `.env` nor `src/mcp_gee_sweet/.env` names service-account credentials (`CREDENTIALS_CONFIG`/`SERVICE_ACCOUNT_PATH`), so a fresh `AUTH_METHOD=service_account` subprocess couldn't authenticate. Setup fixtures not created.

---

### TC-D304: `search_files` finds without a query, and returns `{files, exhaustive}` (#1528)

**Setup:** `create_spreadsheet(title="QA-Finder-1528-Sheet", folder_id={FOLDER_ID})` and `create_folder(name="QA-Finder-1528-Folder", parent_folder_id={FOLDER_ID})`; note both ids.

**Checks**
- `search_files(mime_type="application/vnd.google-apps.spreadsheet", folder_id={FOLDER_ID}, max_results=1000)` (no `query`) returns a dict with exactly the keys `files` and `exhaustive`; `files` includes the spreadsheet's id and no entry whose `mimeType` isn't a spreadsheet; `exhaustive` is `true`.
- `search_files(mime_type="application/vnd.google-apps.folder", folder_id={FOLDER_ID}, max_results=1000)` includes the folder's id and no non-folder entry.
- Every entry in both calls has `id`, `name`, `mimeType`, `created_time`, `modified_time`, `owners`, `parent`, `web_link` and `starred`, and `parent` is `{FOLDER_ID}`.
- `search_files(query="")` and `search_files(query="   ")` return `{files, exhaustive}`, not an error.
- A failure is a dict: `search_files(folder_id="x' in parents or trashed=true or 'y")` returns `{"error": "Search failed: ..."}`, not a list.

**Cleanup:** `delete_file(file_id=<id>, permanent=True)` on both.

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth). {FOLDER_ID} was a scratch folder on the Shared Drive. Its fixtures were two spreadsheets (TC-D306's `-A` and `-B`) and `QA-Finder-1528-Folder`. The spreadsheet search returned exactly `{files, exhaustive}` with both sheets, no other type, and `exhaustive: true`. The folder search returned only the folder, the same ids as `list_folders(parent_folder_id={FOLDER_ID})`. Every entry carried all nine fields, with `parent` = {FOLDER_ID}. `owners` is `[]` on a Shared Drive, since Shared Drive files have no owner. `query=""` and `query="   "` each returned all three entries in `{files, exhaustive}`. The injection-shaped `folder_id` returned `{"error": "Search failed: <HttpError 404 … File not found …>"}`: the quotes were escaped, and the query stayed one `in parents` clause.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — run folder substituted for {FOLDER_ID}. mime=spreadsheet, max 1000: dict with exactly `files`/`exhaustive`, includes QA-Finder-1528-Sheet, only spreadsheets, `exhaustive:true`. mime=folder: QA-Finder-1528-Folder + 'empty', same ids as `list_folders(run folder)`. Every entry has id,name,mimeType,created_time,modified_time,owners,parent,web_link,starred, parent = run folder. `query=""` and `"   "` → `{files, exhaustive}`. Quote-injection folder_id → `{"error": "Search failed: …"}` dict.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — throwaway run folder under {FOLDER_ID} substituted for {FOLDER_ID}. Spreadsheet search: exactly `files`/`exhaustive`, `QA-Finder-1528-Sheet` included, only spreadsheets, `exhaustive: true`. Folder search: `QA-Finder-1528-Folder` (plus the run folder's other subfolder), only folders. Every entry has all nine fields with `parent` = the run folder. `query=""` and `query="   "` each returned `{files, exhaustive}` (20 files, `exhaustive: false`). Injection-shaped `folder_id` → `{"error": "Search failed: <HttpError 404 ... File not found ...>"}` with the quotes backslash-escaped. Permanently deleted with the run folder.

---

### TC-D305: `search_files`' `exhaustive` is false when Drive has more (#1528, #1202)

**Setup:** `{FOLDER_ID}` holds at least two non-trashed files (TC-D304's fixtures do, if it ran first).

**Checks**
- `search_files(folder_id={FOLDER_ID}, max_results=1)` returns one file and `exhaustive: false`.
- `search_files(folder_id={FOLDER_ID}, max_results=1000)` returns every file `list_files({FOLDER_ID}, max_results=1000)` does (compare ids) and `exhaustive: true`.

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth), using TC-D304's scratch folder with three entries. `max_results=1` returned one file (the folder, newest) with `exhaustive: false`. With no `query` and the default `max_results=20`, the search returned all three ids with `exhaustive: true`, the same ids as `list_files({FOLDER_ID}, max_results=1000)`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — run folder: `max_results=1` → 1 file, `exhaustive:false`; `max_results=1000` → 6 files, `exhaustive:true`, same 6 ids as `list_files(run folder, 1000)`.

---

### TC-D306: `search_files`' `modified_within_days` and `order_by` (#1528)

**Setup:** `create_spreadsheet(title="QA-Finder-1528-A", folder_id={FOLDER_ID})`, then `create_spreadsheet(title="QA-Finder-1528-B", folder_id={FOLDER_ID})`, in that order; note both ids.

**Checks**
- `search_files(modified_within_days=1, mime_type="application/vnd.google-apps.spreadsheet", max_results=1000)` includes both ids, and every `modified_time` is within the last 24 hours.
- `search_files(mime_type="application/vnd.google-apps.spreadsheet", folder_id={FOLDER_ID})` (default `order_by='modified'`, newest first) lists `-B` before `-A`; the same call with `order_by="name"` lists `-A` before `-B`.
- `search_files(query="QA-Finder-1528", folder_id={FOLDER_ID}, order_by="name")` returns `{"error": ...}` naming `order_by='name'` and `query`, not a Drive 403: Drive refuses any sort but newest-first on a `fullText` query. The same call with the default `order_by` returns both.
- `search_files(modified_within_days=0)` and `search_files(modified_within_days=1000000)` each return `{"error": ...}` naming `modified_within_days` (the second used to crash the call with a bare `Error executing tool`, PR #1558 QA round 1); `search_files(modified_within_days=36500, max_results=2)` returns two files with no error (its window reaches before 1970, where Drive refuses a `modifiedTime` cutoff, so it adds no date clause); `search_files(order_by="size")` is refused before the tool runs (schema) or returns an error naming `order_by`.

**Cleanup:** `delete_file(file_id=<id>, permanent=True)` on both.

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth), in a scratch folder on the Shared Drive. `modified_within_days=1` with the spreadsheet type and no folder returned both ids, each modified a few minutes earlier, with `exhaustive: true`. The default sort put `-B` before `-A`, and `order_by="name"` put `-A` before `-B`. `query` with `order_by="name"` returned the tool's own error, naming both, with no Drive call. With the default `order_by`, it returned both sheets plus the folder. `modified_within_days=0` returned `{"error": "modified_within_days must be at least 1."}`. `order_by="size"` was refused by schema validation (`Input should be 'modified' or 'name'`).

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 2 (Sky) @ 631ff599** — Re-ran the changed bounds check on `mcp-gee-sweet-sky` (OAuth) after the reconnect. `modified_within_days=1000000` and `modified_within_days=0` each returned `{"error": "modified_within_days must be from 1 to 36500, not <N>."}`. Round 1 got a bare `Error executing tool` for the first. `modified_within_days=36500, max_results=2` returned two files with `exhaustive: false` and no Drive error, since the pre-1970 window sends no date clause. `20000` (cutoff in 1972, so the clause is sent) did the same. `2` with the spreadsheet type returned one file modified the day before. `order_by="size"` was still refused by the schema. The injection-shaped `folder_id` still returned `{"error": "Search failed: …404…"}`, now from the mapping inside the `try`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — -A then -B created in run folder. `modified_within_days=1, mime=spreadsheet, 1000` → includes both, all modified 2026-12-05. Folder-scoped default order: B before A; `order_by='name'`: A before B. `query + order_by='name'` → `{"error": "order_by='name' can't be combined with query: …"}`; default order returns both. `modified_within_days=0` and `=1000000` → `{"error": "modified_within_days must be from 1 to 36500, …"}`; `36500, max 2` → 2 files, no error. `order_by='size'` refused by schema validation (literal_error).

---

### TC-D307: (retired)

Retired by #1621: `list_shared_with_me` was removed, so there's nothing to compare `search_files(shared_with_me=True)` with. Its own behavior is TC-D152 to TC-D155. Don't reuse this ID.

**Result (2026-11-20) ⚠️ PARTIAL — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth). The two calls agree only on empty. `search_files(shared_with_me=True, max_results=200)` returned `{"files": [], "exhaustive": true}`, and `list_shared_with_me(max_results=200)` returned `[]`. They also agreed with the spreadsheet `mime_type` filter. The OAuth QA account has nothing shared with it directly, so the same-ids-same-order check wasn't exercised on real data, and neither was a service account's view.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — on the SA both `search_files(shared_with_me=True, 200)` and `list_shared_with_me(200)` returned no files, and both none with the spreadsheet filter: they agree only on empty. Not run: id/order agreement on a non-empty set (needs an identity with files shared to it — deferred to Aziz on OAuth).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — As the OAuth user: `search_files(shared_with_me=True, max_results=200)` → `{"files": [], "exhaustive": true}`, `list_shared_with_me(max_results=200)` → `[]`; with mime=spreadsheet both again empty. They agree only on empty: the OAuth QA account has nothing shared with it directly either, so the same-ids-same-order check didn't run on real data. Seeding a share needs a second identity (deferred to Aziz).

---

### TC-D308: (retired)

Retired by #1621: the deprecated finders (`search_spreadsheets`, `list_spreadsheets`, `list_folders`, `list_recent_files`, `list_shared_with_me`) and `unstar_file` were removed. Nothing replaces it. Don't reuse this ID.

**Result (2026-11-20) ✅ PASS — PR #1558 QA round 1 (Sky) @ f52134dc** — On `mcp-gee-sweet-sky` (OAuth), reading the deferred-tool schemas after the reconnect. Each of the six descriptions starts `Deprecated: use` and names `search_files`, or `star_file` for `unstar_file`. The five finders each returned a bare list with no error: `search_spreadsheets(query="QA-Finder-1528")` and `list_spreadsheets(folder_id=<scratch>)` returned the two sheets, `list_folders` returned the one folder, `list_recent_files(max_results=5)` returned five entries, and `list_shared_with_me` returned `[]`. `search_spreadsheets`' description has no "special case", `list_spreadsheets`' opens "List spreadsheets in", and `search_files`' has no "convenience wrapper".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Deferred-tool schemas: search_spreadsheets, list_spreadsheets, list_folders, list_recent_files, list_shared_with_me all start "Deprecated: use `search_files`…"; unstar_file "Deprecated: use `star_file` with `starred=False`". `search_spreadsheets('QA',2)`, `list_spreadsheets({FOLDER_ID})`, `list_folders({FOLDER_ID})`, `list_recent_files(5)`, `list_shared_with_me(3)` each return a bare list (MCP-wrapped as `result`), no error. search_spreadsheets' description has no "special case"; list_spreadsheets opens "List spreadsheets in a Google Drive folder"; search_files' has no "convenience wrapper".

---

## `get_file_metadata`

### TC-D79: Metadata for a Google Spreadsheet

**Prompt**
> "Get the metadata for {SPREADSHEET_ID}"

**Checks**
- `mimeType` is `application/vnd.google-apps.spreadsheet`
- `name`, `parents`, `created_time`, `modified_time`, `owners`, `web_link` all present
- `size` is absent (Google Workspace files have no size field)
- `trashed` is `false`

**Result (2026-09-04) ✅ PASS**
get_file_metadata(SPREADSHEET_ID): mimeType spreadsheet; name/parents/created_time/modified_time/owners/web_link all present; no `size` key; trashed=false. Note: owners=[] (Shared Drive files report no owners) — key present, empty list.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `get_file_metadata(fixture)`: mimeType is spreadsheet. name, parents, created_time, modified_time, owners ([] on the Shared Drive) and web_link are all present. No `size`; `trashed` is false.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): spreadsheet metadata with name, parents, created/modified time, owners `[]` (Shared Drive), web_link; no `size`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — mimeType spreadsheet; name/parents/created_time/modified_time/owners (`[]`, Shared Drive)/web_link present; no `size`; `trashed: false`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — mimeType spreadsheet; name, parents, created_time, modified_time, owners (`[]`, Shared Drive file), web_link present; no `size`; trashed false.

---

### TC-D80: Metadata for a Google Doc

**Prompt**
> "Get the metadata for {DOC_ID}"

**Checks**
- `mimeType` is `application/vnd.google-apps.document`
- `web_link` is present and opens the doc

**Result (2026-09-04) ✅ PASS**
get_file_metadata(DOC_ID): mimeType application/vnd.google-apps.document; web_link present.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — mimeType document; web_link present (docs.google.com/document/d/{DOC_ID}/edit). Not opened in a browser.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — mimeType document; web_link `https://docs.google.com/document/d/<DOC_ID>/edit?usp=drivesdk`.

---

### TC-D81: Metadata for a folder

**Prompt**
> "Get the metadata for {FOLDER_ID}"

**Checks**
- `mimeType` is `application/vnd.google-apps.folder`
- `web_link` may be absent or point to Drive folder URL

**Result (2026-09-04) ✅ PASS**
get_file_metadata(FOLDER_ID): mimeType application/vnd.google-apps.folder; web_link present (Drive folder URL).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — mimeType folder; web_link is the Drive folder URL.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — mimeType folder; web_link is the Drive folder URL; parent = Shared Drive root.

---

### TC-D82: Non-existent file ID

**Prompt**
> "Get metadata for file 'invalidid123xyz'"

**Checks**
- API error propagates — not a silent empty result or crash

**Result (2026-09-04) ✅ PASS**
get_file_metadata('invalidid123xyz') → HttpError 404 propagates cleanly — not a silent empty result or crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth); folder/move/rename/copy/delete checks matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 propagates cleanly.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz." propagates as a tool error.

---

### TC-D237: md5_checksum present for a binary file, null for a Google Workspace file (issue #274)

**Background:** Mirrors TC-D236 for `get_file_metadata` — same `md5Checksum` field, same Workspace-files-have-none caveat, added alongside `size`'s existing conditional-presence handling.

**Prompt**
> "Get the metadata for {BINARY_FILE_ID}" *(the PNG from `drive_transfer.md` TC-D93)*, then "Get the metadata for {SPREADSHEET_ID}"

**Checks**
- Call `get_file_metadata(file_id="{BINARY_FILE_ID}")` — `md5_checksum` is present, a 32-character hex string
- Call `get_file_metadata(file_id="{SPREADSHEET_ID}")` — `md5_checksum` is `null` (Google Workspace file)
- `{BINARY_FILE_ID}`'s `md5_checksum` matches the value `list_files` reports for the same file (TC-D236) — same field, same source

**Result (2026-07-31) ✅ PASS** — no persistent PNG fixture from `drive_transfer.md` TC-D93 currently exists in `{FOLDER_ID}` (checked live via `list_files`), so a PNG was uploaded fresh for this run instead and trashed afterward. `get_file_metadata` returned `md5_checksum: "bf2b97d8351aa217100ec405ede9d512"` for the PNG (matched `list_files`'s value for the same file) and `md5_checksum: null` for `{SPREADSHEET_ID}`.

**Result (2026-09-04) ✅ PASS**
Substituted qa-236.txt (text/plain, no persistent PNG in FOLDER_ID). get_file_metadata: md5_checksum "741fc6b1878e208346359af502dd11c5" present (32-char hex), also size "9"; matches list_files value (TC-D236). get_file_metadata(SPREADSHEET_ID): md5_checksum null (Workspace file).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — binary substitute qa-236.txt (no PNG fixture): `md5_checksum: 741fc6b1878e208346359af502dd11c5`, size "9", matching list_files (TC-D236); {SPREADSHEET_ID} `md5_checksum: null`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — Substituted qa-236.txt (no persistent PNG fixture): `md5_checksum` "741fc6b1878e208346359af502dd11c5" (32 hex, `size` "9"), same as `list_files` (D236). {SPREADSHEET_ID}: `md5_checksum: null`.

---

## `list_drives`

### TC-D120: List all shared drives

**Prompt**
> "List all shared drives I have access to"

**Checks**
- Returns a list; each item has `id`, `name`, `created_time`, `capabilities`
- `capabilities` is a non-empty dict (e.g. contains `canAddChildren`)
- No error if zero shared drives accessible — returns `[]`

**Result (2026-09-04) ✅ PASS**
list_drives() → 1 drive 'mcp-gee-sweet-shared' (id {DRIVE_FOLDER_ID} = SHARED_DRIVE_ID) with id, name, created_time, and non-empty capabilities dict (canAddChildren:true present).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 1 drive `mcp-gee-sweet-shared` with id, name, created_time and a non-empty capabilities dict (canAddChildren true).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 1 drive (mcp-gee-sweet-shared) with id, name, created_time and a non-empty capabilities dict.

---

### TC-D121: Filter by name

**Fixture:** the QA environment's Shared Drives include `SHARED_DRIVE_ID`
("mcp-gee-sweet-shared"), and none of them has "Marketing" in its name. A
`name contains "Marketing"` filter should therefore return `[]`. Run a second call with
`name contains "mcp-gee"` and confirm that it returns the fixture drive. Other drives whose
names contain "mcp-gee" may also be returned; the check doesn't depend on how many exist.

**Prompt**
> "List shared drives whose name contains 'Marketing'", then "List shared drives whose name contains 'mcp-gee'"

**Checks**
- `query='name contains "Marketing"'` passed to API; result is `[]`
- `query='name contains "mcp-gee"'` includes the `SHARED_DRIVE_ID` fixture drive, and every drive returned has "mcp-gee" in its name
- A drive not matching the name is absent from results (compare against an unfiltered `list_drives()`)

**Result (2026-09-02) ✅ PASS** — live via `mcp-gee-sweet-sky` (OAuth). `list_drives(query='name contains "Marketing"')` returned `[]`; `list_drives(query='name contains "mcp-gee"')` returned exactly one drive, `mcp-gee-sweet-shared`, whose `id` matches `.env`'s `SHARED_DRIVE_ID`. Unfiltered `list_drives()` returns that same single drive.

**Result (2026-09-04) ✅ PASS**
list_drives(query='name contains "Marketing"') → `[]`; list_drives(query='name contains "mcp-gee"') → exactly the SHARED_DRIVE_ID fixture drive.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Filter correct; "exactly one drive" wording is stale (a second mcp-gee* drive exists).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — "Marketing" → `[]`; "mcp-gee" → the shared fixture drive only. The SA sees only one drive, so the "non-matching drive absent" comparison has no non-matching drive to compare against.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `name contains "Marketing"` → `[]` while unfiltered returns mcp-gee-sweet-shared (a non-matching drive excluded); `name contains "mcp-gee"` → mcp-gee-sweet-shared only. The SA is a member of just this one drive.

---

### TC-D122: max_results clamping

**Fixture:** the environment has at least one Shared Drive (`SHARED_DRIVE_ID`); more than
one is fine. `max_results=0` exercises the clamp-to-1 path (returns one drive, not zero). The
clamp-to-200 ceiling can't be exercised live with fewer than 200 drives; `list_drives` clamps
with `clamp_max_results(max_results, 200)` (`tools/response_limits.py`) and trims the result
to that count.

**Prompt**
> "List shared drives with max_results=0" then "List shared drives with max_results=300"

**Checks**
- `max_results=0` clamped to 1; exactly 1 drive returned (not `[]`), even when more exist
- `max_results=300` clamped to 200 in the API call; returns every available drive

**Result (2026-09-02) ✅ PASS** — live via `mcp-gee-sweet-sky` (OAuth). `list_drives(max_results=0)` returned 1 drive (`mcp-gee-sweet-shared`), not `[]` — clamp-to-1 path confirmed. `list_drives(max_results=300)` returned the 1 available drive; the clamp-to-200 ceiling isn't directly observable with a single drive (matches this case's own note).

**Result (2026-09-04) ✅ PASS**
list_drives(max_results=0) → 1 drive (clamp-to-1, not []); list_drives(max_results=300) → 1 drive (clamp-to-200 ceiling not observable with a single drive — matches TC note).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `max_results=0` → 1 drive (not `[]`); `max_results=300` → the 1 available drive, no error (ceiling not observable with one drive, per the case's note).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `max_results=0` → exactly 1 drive (not `[]`); `max_results=300` → every drive (1), no error. "Even when more exist" not distinguishable on the SA (it sees one drive); clamp to 200 in source (files.py:1027).

---

### TC-D123: Pagination across multiple pages — ⏭️ permanently skipped

**Not run live, by decision (#305).** `list_drives` pagination only engages past 100
Shared Drives; provisioning 100+ Shared Drives purely to exercise `nextPageToken` is not
feasible for this project's QA account, and there is no way to force a smaller page size
through the tool. Pagination is covered by unit test
`TestListDrives::test_follows_next_page_token_across_pages` in `tests/drive/test_files.py`
(mocked two-page `nextPageToken` response). Do not mark this SKIP-for-environment on each
run — it is a standing decision, not a transient gap.

**Result (2026-09-04) ⏭️ SKIP**
env — TEST_FOLDER_2_ID retired per #305. Standing decision (not a transient gap); pagination covered by unit test TestListDrives::test_follows_next_page_token_across_pages.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Standing unit-test-only (docs/qa/runs/README.md pre-approved list).

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — standing unit-test-only decision (#305).

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — standing decision (#305), unit-test-only.

**Result (2026-12-13, PR #1881 round 1, Kit) ⏭️ SKIP** — standing decision (#305), unit-test-only. Case text checked: it names only `list_drives` and `TestListDrives::test_follows_next_page_token_across_pages`, which still exists in `tests/drive/test_files.py`; nothing removed by #1621 is referenced.

---

## `search_files(shared_with_me=True)` (was `list_shared_with_me`, removed by #1621)

### TC-D152: List all files shared with me

Moved to `search_files` by #1621: `list_shared_with_me` was removed.

**Call**
`search_files(shared_with_me=True, max_results=50)`

**Checks**
- Returns `{"files": [...], "exhaustive": ...}` (`files` is empty for service accounts — `sharedWithMe` is a user-identity concept)
- Each entry has `id`, `name`, `mimeType`, `modified_time`
- Query includes `sharedWithMe=true` and `trashed=false`
- `owners` field is a flat list of email strings

**Result (2026-06-21) ✅** OAuth: 50 files returned across types (spreadsheets, folders, docs, PDFs, images, videos). All have `id`, `name`, `mime_type`, `modified_time`, `owners` (flat email list), `web_link`. Ordered by `modifiedTime desc`. SA: 5 files returned — files explicitly shared with the service account (Budget & Savings spreadsheet plus 4 folders).

**Result (2026-09-04) ⚠️ PARTIAL**
list_shared_with_me() → `[]` cleanly, no error. The OAuth identity here is a Workspace-org QA account (qa-workspace-user@example.org, per get_storage_quota), which has no files shared directly with it — [] is a valid result, not a tool fault. Field/ordering checks vacuous. Aziz may want to seed a shared file to exercise the non-empty path.
**Corrected (2026-10-17, #1044 audit):** the fixture had no shared files, so the field and ordering checks weren't exercised.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kai-sa`: `list_shared_with_me()` returned [] with no error, which is expected for a service account. With nothing returned, the field and owners checks had nothing to check. The "query includes sharedWithMe/trashed" check can't be seen from the tool surface.

**Result (2026-10-20) ⚠️ PARTIAL — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `list_shared_with_me()` → `[]`, no error; per-entry checks had nothing to run on.

**Result (2026-10-24) ⚠️ PARTIAL — PR #1200 (#1127) QA round 2 (Sky) @ 0073914c**
This head adds `includeItemsFromAllDrives`/`supportsAllDrives` to `list_shared_with_me`. Run in a fresh interpreter on this branch's registered tool, under a service account and under OAuth (sky's credentials): `list_shared_with_me(max_results=200)` → `[]` with no error both times. A raw `sharedWithMe=true` list with and without the flags also returned 0 files under OAuth. Neither identity has a file shared with it directly, so the new non-member Shared Drive path and the per-entry checks weren't exercised.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `list_shared_with_me()` → `[]`, no error (expected for the SA). Not run: per-entry field and owners checks (no entries); query clauses not visible from the tool surface. Non-empty path needs OAuth with a seeded share — deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_shared_with_me(200)` → `[]` with no error, as expected for the SA. Not run: per-entry fields and `owners` format (nothing shared with the SA) — needs a user identity with shared files, deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — OAuth: `list_shared_with_me()` → `[]`, no error. Not run: per-entry field and flat-owners checks (no entries); query clauses aren't visible from the tool surface. Needs a share seeded to the OAuth user from another identity.

**Result (2026-12-13, PR #1881 round 1, Kit) ⚠️ PARTIAL** — OAuth: `search_files(shared_with_me=True, max_results=50)` → `{"files": [], "exhaustive": true}`, no error. Not run: per-entry field and flat-`owners` checks (nothing is shared directly with this account); the query clauses aren't visible from the tool surface.

---

### TC-D153: Filter shared files by MIME type

Moved to `search_files` by #1621: `list_shared_with_me` was removed.

**Call**
`search_files(shared_with_me=True, mime_type="application/vnd.google-apps.spreadsheet", max_results=50)`

**Checks**
- All returned files have `mimeType` of `application/vnd.google-apps.spreadsheet`
- No Docs or other types in result
- `files` is empty for service accounts (expected)

**Result (2026-06-21) ✅** OAuth: 8 spreadsheets returned, all `application/vnd.google-apps.spreadsheet`. No other MIME types present.

**Result (2026-09-04) ⚠️ PARTIAL**
list_shared_with_me(mime_type=spreadsheet) → `[]` cleanly. Same env characteristic as TC-D152.
**Corrected (2026-10-17, #1044 audit):** the fixture had no shared files, so the filter check wasn't exercised.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — mime=spreadsheet → `[]`, no error (expected for the SA). Not run: filter check (no entries).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_shared_with_me(mime=spreadsheet)` → `[]`, no error (SA expectation). Not run: the filter on a non-empty set; deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — OAuth: mime=spreadsheet → `[]`, no error. Not run: filter check (no entries).

**Result (2026-12-13, PR #1881 round 1, Kit) ⚠️ PARTIAL** — OAuth: mime=spreadsheet → `{"files": [], "exhaustive": true}`, no error. Not run: the filter on a non-empty set (nothing shared with this account).

---

### TC-D154: Limit shared files with max_results

Moved to `search_files` by #1621: `list_shared_with_me` was removed.

**Call**
`search_files(shared_with_me=True, max_results=3)`

**Checks**
- `files` contains at most 3 items
- Files ordered by `modified_time` descending (the default `order_by='modified'`)
- `files` is empty for service accounts (expected)

**Result (2026-06-21) ✅** OAuth: exactly 3 items returned — Budget & Savings, 2025 medical expenses, Tax Documents folder. Correct top-3 by `modifiedTime desc`.

**Result (2026-09-04) ⚠️ PARTIAL**
list_shared_with_me(max_results=3) → `[]` cleanly (≤3 trivially). Same env characteristic as TC-D152.
**Corrected (2026-10-17, #1044 audit):** the fixture had no shared files, so the cap check wasn't exercised.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — max_results=3 → `[]`, no error. Not run: cap and ordering checks (no entries).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_shared_with_me(max_results=3)` → `[]`, no error. Not run: cap and ordering on a non-empty set; deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — OAuth: max_results=3 → `[]`, no error. Not run: cap and ordering checks (no entries).

**Result (2026-12-13, PR #1881 round 1, Kit) ⚠️ PARTIAL** — OAuth: `max_results=3` → `{"files": [], "exhaustive": true}`, no error. Not run: cap and newest-first order on a non-empty set (nothing shared with this account).

---

### TC-D155: Single-quote in MIME type is escaped

Moved to `search_files` by #1621: `list_shared_with_me` was removed.

Regression test for #494: the original implementation escaped `mime_type` by doubling
the quote (`''`, SQL-style) instead of backslash-escaping it (`\'`) like
`search_files`/`search_spreadsheets` do — Drive's query grammar doesn't recognize the
doubled form, so a `mime_type` containing an apostrophe live-crashed with an uncaught
`HttpError 400 "Invalid Value"` rather than returning a clean result. Fixed by switching
to the same backslash-escape convention as the sibling search tools, plus wrapping the
call in the same try/except-returns-`{"error": ...}` pattern those tools already use.

**Call**
`search_files(shared_with_me=True, mime_type="it's a test")`

**Checks**
- No Drive API syntax error and no uncaught exception (previously threw `HttpError 400 "Invalid Value"`)
- Returns `{"files": [], "exhaustive": true}` (no real MIME type will match) rather than crashing
- `tests/drive/test_drive_query_literal.py` confirms `_drive_query_literal`, which builds every value a Drive query compares (`mime_type` included), backslash-escapes `'` rather than doubling it
- A genuine API failure returns `{"error": ...}` rather than propagating (TC-D304's last check)

**Result (2026-08-11) ✅** Live `list_shared_with_me(mime_type="it's a test")` returned `[]` cleanly, no uncaught exception. 62 unit tests in `tests/drive/test_files.py` pass. Note: `list_files` (a third sibling, same file) has the identical bug — reported as a blocking finding on PR #577, not covered by this test case.

**Result (2026-09-04) ✅ PASS**
list_shared_with_me(mime_type="it's a test") → `[]` cleanly, no HttpError 400. Backslash-escape + try/except regression fix (#494) confirmed.

**Result (2026-09-21) ✅ PASS** — PR #780 (issue #578, extracted into shared `_list_drive_files` helper)
list_shared_with_me(mime_type="it's a test") → `[]` cleanly, no HttpError 400. Regression fix survives the extraction.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `mime_type="it's a test"` → `[]` cleanly, no HttpError 400. Named unit tests pass (see TC-D248).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_shared_with_me(mime_type="it's a test")` → `[]`, no HttpError. Unit-test checks are Aziz's suite gate.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `search_files(shared_with_me=True, mime_type="it's a test")` → `{"files": [], "exhaustive": true}`, no HttpError. `tests/drive/test_drive_query_literal.py`: 11 passed. The failure-as-dict check: TC-D304's injection-shaped `folder_id` returned `{"error": "Search failed: ..."}` in this run.

---

## `list_recent_files` (removed by #1621)

### TC-D156: (retired)

Retired by #1621: `list_recent_files` was removed. `search_files`' newest-first default order is TC-D306, and its search across every drive is TC-D299. Don't reuse this ID.

**Result (2026-06-21) ✅** Returned 10 files ordered by `modifiedTime desc`. Top item was `mcp-gee-sweet-qa-fixtures` (modified 2026-06-21T16:49). All entries have `id`, `name`, `mime_type`, `modified_time`, `owners`, `web_link`.

**Result (2026-09-04) ✅ PASS**
list_recent_files(max_results=10) → 10 items ordered by modified_time desc; each has id, name, mime_type, modified_time, web_link. Includes Shared Drive items.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-10-24, PR #1222 round 1 @ 5a30c76, Sky) ✅ PASS**
`mcp-gee-sweet-sky` (OAuth). `list_recent_files(max_results=10)` returned 10 items ordered by `modified_time` desc, each with id, name, mime_type, modified_time, web_link.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — run as the SA (all drives): `list_recent_files(max_results=10)` → 10 items, modified_time descending, each with id/name/mime_type/modified_time/web_link; items from the Shared Drive (other shards' folders).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_recent_files(max_results=10)` → 10 items newest first (22:37:48Z → 22:36:57Z) from several shards' folders, each with id, name, mime_type, modified_time (snake_case keys, as documented).

---

### TC-D157: (retired)

Retired by #1621: `list_recent_files` was removed. `search_files(modified_within_days=)` is TC-D306. Don't reuse this ID.

**Result (2026-06-21) ✅** All returned files have `modifiedTime` of 2026-06-15 or later (within 7 days of 2026-06-21). `modifiedTime >` constraint confirmed in query.

**Result (2026-09-04) ✅ PASS**
list_recent_files(days=7) → all results modified 2026-09-04 (within 7 days), ordered desc.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-10-24, PR #1222 round 1 @ 5a30c76, Sky) ✅ PASS**
`mcp-gee-sweet-sky` (OAuth), exercising the `datetime.now(UTC)` cutoff (#1212). `days=7` returned only items modified 2026-10-24. `days=1, max_results=100` at about 2026-10-25T06:00Z returned 11 items, all modified between 2026-10-24T15:15Z and 19:29Z, inside the 24-hour window, ordered desc.

**Result (2026-10-25, PR #1222 round 2 @ 7690b8c, Sky) ✅ PASS**
After the pydantic 2.14.1 re-lock, reconnected. `days=1, max_results=3` at about 16:08Z returned 3 items modified 2026-10-24T19:05Z–19:29Z, inside the window, ordered desc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `days=7` (with a folder mime filter to keep output small, max 100) → 51 folders, all modified 2026-11-08; `QA-MD-2026-10-31-pr1316-run1` (modified 2026-11-01T03:32Z, just over 7 days) correctly excluded; ordered desc.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `days=7, max 5` → 5 items all modified 2026-12-05, desc.

---

### TC-D158: (retired)

Retired by #1621: `list_recent_files` was removed. `modified_within_days` combined with a MIME type filter is TC-D306's first check. Don't reuse this ID.

**Result (2026-06-21) ✅** All 14 returned files are `application/vnd.google-apps.spreadsheet`. All have `modifiedTime` within 14 days of 2026-06-21.

**Result (2026-09-04) ✅ PASS**
list_recent_files(days=14, mime_type=spreadsheet) → all 10 results are application/vnd.google-apps.spreadsheet, all modified within 14 days.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `days=14, mime=spreadsheet` → 6 results, all spreadsheets, all modified 2026-11-08.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `days=14, mime=spreadsheet, max 5` → 5 spreadsheets, all modified 2026-12-05.

---

### TC-D159: (retired)

Retired by #1621: `list_recent_files` was removed. `search_files` caps `max_results` at 1000 (TC-D304 calls it at that cap); nothing replaces this unit-test-only check. Don't reuse this ID.

**Result (2026-06-21) ✅** Unit test confirms `pageSize=100` when `max_results=500`.

**Result (2026-09-04) ⏭️ SKIP**
unit-test-only ("Checks (unit test)"): max_results=500 → pageSize=100. Covered by tests/drive/test_files.py; not live-runnable.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Standing unit-test-only (docs/qa/runs/README.md pre-approved list).

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — standing unit-test-only.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — unit-test-only (standing).

---

### TC-D247: (retired)

Retired by #1621: `list_recent_files` was removed. A MIME type holding a single quote through `search_files` is TC-D155. Don't reuse this ID.

**Result (2026-08-11) ✅** Live `list_recent_files(mime_type="it's a test")` returned `[]` cleanly, no uncaught exception. 62 unit tests in `tests/drive/test_files.py` pass.

**Result (2026-09-04) ✅ PASS**
list_recent_files(mime_type="it's a test") → `[]` cleanly, no HttpError 400. Backslash-escape + try/except regression fix (#494 sibling) confirmed.

**Result (2026-09-21) ✅ PASS** — PR #780 (issue #578, extracted into shared `_list_drive_files` helper)
list_recent_files(mime_type="it's a test") → `[]` cleanly, no HttpError 400. Regression fix survives the extraction.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `mime_type="it's a test"` → `[]` cleanly; named unit tests pass (see TC-D248).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `list_recent_files(mime_type="it's a test")` → `[]`, no HttpError.

---

## `get_storage_quota`

### TC-D160: Get storage quota

**Prompt**
> "How much Google Drive storage am I using?"

**Checks**
- Returns `email`, `usage_bytes`, `usage_in_drive_bytes`, `usage_in_trash_bytes`
- `limit_bytes` is `0` for service accounts (API returns `"0"` — no personal storage quota) or `None` if the key is absent
- `usage_bytes` and `usage_in_drive_bytes` are integers, not strings
- `display_name` matches the authenticated account

**Result (2026-06-21) ✅** OAuth: `limit_bytes=16106127360` (15 GB), `usage_bytes=13760121856`, `usage_in_drive_bytes=875136784`, `usage_in_trash_bytes=93860012`. All integers. SA: `limit_bytes=0` (API returned `"0"` — expected for service accounts), all usage fields 0, `display_name` is the service account email. Note: docstring corrected — SA returns `0` not `None`.

**Result (2026-09-04) ✅ PASS**
get_storage_quota() → email "qa-workspace-user@example.org", display_name "<QA user>", limit_bytes 32212254720 (int), usage_bytes 103061 (int), usage_in_drive_bytes 0 (int), usage_in_trash_bytes 0 (int). All byte fields integers; all keys present.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `get_storage_quota()` returned email and display_name as the SA address, `limit_bytes` 0, and the usage fields as the int 0. All keys present.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account): SA address, all byte fields int 0. `kai-oauth` (OAuth): the fixture account, limit 32212254720, usage fields int.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — SA: email and display_name are the SA address, `limit_bytes: 0`, usage fields int 0; all keys present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — SA: email and display_name = the SA's address, `limit_bytes: 0`, usage_bytes / usage_in_drive_bytes / usage_in_trash_bytes all integer 0. (Personal-quota view is the OAuth case.)

---

### TC-D161: Fields requested include storageQuota and user

**Checks (unit test)**
- API is called with `fields` including both `storageQuota` and `user`
- No extra API calls needed to get user info

**Result (2026-06-21) ✅** Unit test confirms `fields` arg includes both `storageQuota` and `user`.

**Result (2026-09-04) ⏭️ SKIP**
unit-test-only ("Checks (unit test)"): fields arg includes storageQuota + user. Covered by unit test.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Standing unit-test-only (docs/qa/runs/README.md pre-approved list).

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — standing unit-test-only.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — unit-test-only (standing). Integers observed incidentally in D160.

---

### TC-D162: Byte values are integers not strings

**Checks (unit test)**
- `usage_bytes`, `usage_in_drive_bytes`, `usage_in_trash_bytes` are Python `int`
- API returns these as strings (e.g. `"1073741824"`) — tool must cast them

**Result (2026-06-21) ✅** Unit test confirms all byte values are `int` after cast from API string response.

**Result (2026-09-04) ⏭️ SKIP**
unit-test-only ("Checks (unit test)"): byte values cast to int. Covered by unit test (and observed incidentally in TC-D160).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Standing unit-test-only (docs/qa/runs/README.md pre-approved list).

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — standing unit-test-only (ints observed incidentally in TC-D160).

---

## `import_csv_to_sheet` (issue #187)

### TC-D169: Basic import creates a populated spreadsheet ⚠️ requires-oauth ⚠️ local-filesystem
**Prompt**
> "Import the CSV at `/tmp/qa-import.csv` into a new spreadsheet called 'QA-CSV-Import' in {FOLDER_ID}" *(create `/tmp/qa-import.csv` first with a header row and 3-4 data rows, e.g. `name,age\nAlice,30\nBob,25`)*

**Checks**
- Response includes `spreadsheetId`, `title` exactly 'QA-CSV-Import', `web_link`, and `rows_written` matching the CSV's row count (including header)
- `get_sheet_data` on the new spreadsheet's default sheet returns the same rows, in order
- `drive_folder_cache.mark_dirty` fired — `list_files` on {FOLDER_ID} shows the new spreadsheet without a manual refresh

**Result (2026-07-05) ✅ PASS** Created spreadsheet with `rows_written: 4`, exact title, and a `web_link`. `get_sheet_data` returned `[["name","age"],["Alice","30"],["Bob","25"],["Carol","42"]]` — matches the source CSV exactly. `list_files` on `{FOLDER_ID}` showed the new spreadsheet immediately, confirming the folder cache invalidation.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet(/tmp/qa-import.csv → 'QA-CSV-Import' in FOLDER_ID) → spreadsheetId, exact title, web_link, rows_written=4. get_sheet_data returned `[["name","age"],["Alice","30"],["Bob","25"],["Carol","42"]]` — exact. Appears in list_files(FOLDER_ID) with no manual refresh — folder cache invalidated.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `import_csv_to_sheet(<scratch>/qa-import.csv → 'QA-CSV-Import', run folder)` → spreadsheetId, exact title, web_link, rows_written=4. `get_sheet_data` = `[["name","age"],["Alice","30"],["Bob","25"],["Carol","42"]]`. The run folder's cached listing showed the new sheet with no manual refresh.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `import_csv_to_sheet(<scratch>/qa-import.csv → 'QA-CSV-Import', run folder)` → spreadsheetId, exact title, web_link, rows_written=4. `get_sheet_data` = `[["name","age"],["Alice","30"],["Bob","25"],["Carol","42"]]`. The run folder's cached spreadsheet listing showed the new sheet with no manual refresh.

---

### TC-D170: Custom sheet_name renames the default sheet ⚠️ requires-oauth ⚠️ local-filesystem
**Prompt**
> "Import `/tmp/qa-import.csv` into a new spreadsheet called 'QA-CSV-SheetName', writing to a sheet named 'Imported Data'"

**Checks**
- `list_sheets` on the new spreadsheet shows exactly one sheet, named 'Imported Data' (not the default 'Sheet1')
- Data is present on that sheet via `get_sheet_data`

**Result (2026-07-05) ✅ PASS** `list_sheets` returned exactly `["Imported Data"]` — the default 'Sheet1' was renamed, not left as a second sheet. `get_sheet_data(sheet="Imported Data")` returned all 4 rows intact.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet(..., sheet_name="Imported Data") → list_sheets returned exactly `["Imported Data"]` — default 'Sheet1' renamed, not a 2nd sheet. Data present (rows_written=4).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — sheet_name='Imported Data' → `list_sheets` = `["Imported Data"]` (one sheet, no Sheet1); its data matches the 4 CSV rows.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — sheet_name='Imported Data' → `list_sheets` = `["Imported Data"]` (one sheet, no Sheet1); its data matches the 4 CSV rows.

---

### TC-D171: Grid auto-expands beyond the default 1000-row limit ⚠️ requires-oauth ⚠️ local-filesystem
**Prompt**
> "Import `/tmp/qa-import-large.csv` into a new spreadsheet called 'QA-CSV-Large'" *(generate a CSV with 1500+ rows first, e.g. a header plus 1500 numbered rows)*

**Checks**
- Call succeeds without a grid-limit error (the documented pre-fix failure mode from the issue)
- `rows_written` matches the CSV's row count
- `get_sheet_data` confirms the last row of data is present and readable (not silently truncated at row 1000)

**Result (2026-07-05) ✅ PASS** Imported a 1501-row CSV (header + 1500 numbered rows) with no grid-limit error — `rows_written: 1501`. Fetched `A999:B1501` and confirmed rows 998–1500 are all present and correctly ordered, including the final row `["1500","row-1500"]` — no truncation at the default 1000-row boundary.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet(1501-row CSV → 'QA-CSV-Large') → rows_written=1501, no grid-limit error. A1499:B1501 → rows 1498/1499/1500 present with correct labels; final data row (1500) not truncated at the 1000-row boundary.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — 1501-row CSV → rows_written=1501, no grid error. A998:B1503 read rows 997…1500 continuously across the 1000 boundary; last data row (1500,row-1500) at sheet row 1501, nothing after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — 1501-row CSV → rows_written=1501, no grid error. A998:B1503 (read to a scratch file) = 504 rows, 997…1500 contiguous across the 1000 boundary; last row `["1500","row-1500"]`, nothing after.

---

### TC-D172: Ragged rows padded to a common width ⚠️ requires-oauth ⚠️ local-filesystem
**Prompt**
> "Import `/tmp/qa-import-ragged.csv` into a new spreadsheet called 'QA-CSV-Ragged'" *(create a CSV where some rows have fewer columns than others, e.g. `a,b,c\n1,2\n`)*

**Checks**
- No dropped or misaligned rows in `get_sheet_data` — short rows are padded with empty cells rather than shifted
- `rows_written` counts every row, including the short one

**Result (2026-07-05) ✅ PASS** CSV `a,b,c / 1,2 / 4,5,6` (middle row missing column `c`) imported with `rows_written: 3`. `get_sheet_data` returned `[["a","b","c"],["1","2"],["4","5","6"]]` — the short row landed under columns a/b with no shift, and the third row wasn't dropped. (Sheets' values.get omits the trailing empty string we pad with, which is expected — the important signal is correct alignment, not a literal empty-string round-trip.)

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet(ragged CSV a,b,c / 1,2 / 4,5,6) → rows_written=3. get_sheet_data `[["a","b","c"],["1","2"],["4","5","6"]]` — short middle row landed under a/b with no shift; third row not dropped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `a,b,c / 1,2 / 4,5,6` → rows_written=3; `get_sheet_data` `[["a","b","c"],["1","2"],["4","5","6"]]`, short row under a/b with no shift, nothing dropped.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `a,b,c / 1,2 / 4,5,6` → rows_written=3; `get_sheet_data` `[["a","b","c"],["1","2"],["4","5","6"]]`, short row under a/b, nothing dropped.

---

### TC-D322: A UTF-8 byte-order mark doesn't reach cell A1 (#1575) ⚠️ requires-oauth ⚠️ local-filesystem
**Background:** Excel's "CSV UTF-8" export starts the file with the bytes `EF BB BF`. Read as plain UTF-8, they became a U+FEFF character at the start of A1, so the header read `"\ufeffcase"`, the call still succeeded, and nothing in the sheet showed it.

**Setup:** in a scratch directory, write `qa-import-bom.csv` with its bytes exactly `EF BB BF` followed by `case,value\nx,1\n`, e.g. `printf '\xef\xbb\xbfcase,value\nx,1\n' > <scratch>/qa-import-bom.csv`. Confirm with `xxd <scratch>/qa-import-bom.csv | head -1` that it starts `efbb bf63`.

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-import-bom.csv", title="QA TC-D322 BOM", folder_id={FOLDER_ID})`
2. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A1:B2")`
3. The new grid is exactly 2x2 (#1573), so add columns C and D: `add_rows_or_columns(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", dimension="columns", count=2, start=2)`. Then `update_cells(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="C1:D1", data=[["=LEN(A1)", "=A1=\"case\""]])`
4. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="C1:D1")`

**Checks**
- Step 1 returns `rows_written: 2` and no `error`
- Step 2's `valueRanges[0].values` is `[["case","value"],["x","1"]]`. U+FEFF is invisible, so this alone doesn't rule it out; step 4 does
- Step 4's `valueRanges[0].values` is `[["4","TRUE"]]`. Before the fix it was `[["5","FALSE"]]`: A1 held the BOM as a fifth character

**Cleanup:** `delete_file(file_id=<step 1's spreadsheetId>, permanent=True)`; remove the local file.

**Result (2026-11-21) ✅ PASS — PR #1580 round 1 on `mcp-gee-sweet-sky`** — fixture bytes confirmed `efbb bf63`. Step 1: `rows_written: 2`, no `error`, created in the Shared Drive root. Step 2: `valueRanges[0].values` `[["case","value"],["x","1"]]`. Step 4: `[["4","TRUE"]]`, so A1 is exactly `case`. Cleanup done (deleted permanently, local file removed). Checks reworded this round: `get_sheet_data` returns `{spreadsheetId, valueRanges:[{range, values}]}`, not a bare list.

**Result (2026-11-21) ✅ PASS — PR #1580 round 2 on `mcp-gee-sweet-sky`** — re-run after the read-error handling fix (ac41c5d5). `rows_written: 2`; `A1:D2` values `[["case","value","4","TRUE"],["x","1"]]`. Cleanup done.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Bytes confirmed `efbb bf63`. Step 1: rows_written=2, no error. Step 2: `[["case","value"],["x","1"]]`. Step 3 as written failed: `HttpError 400 "Range (Sheet1!C1:D1) exceeds grid limits. Max rows: 2, max columns: 2"`, because since #1573 the grid is sized exactly to the data (correct behavior; stale case wording). Added 2 columns at index 2 with `add_rows_or_columns`, reran step 3, and step 4 = `[["4","TRUE"]]`: A1 is exactly `case`.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Bytes start `efbb bf63`. Step 1 `rows_written: 2`; step 2 `[["case","value"],["x","1"]]`; step 3 as now written works; step 4 `[["4","TRUE"]]`. Spreadsheet trashed, not permanently deleted.

---

### TC-D323: A non-UTF-8 CSV or a directory named `.csv` returns an error, creating nothing (PR #1580) ⚠️ local-filesystem
**Background:** a CSV saved in Excel's plain "CSV" format is cp1252, not UTF-8. Reading one raised `UnicodeDecodeError` out of the tool (`Error executing tool import_csv_to_sheet: 'utf-8' codec can't decode byte 0xe9 ...`), and a directory named `x.csv` passed the existence and suffix checks and raised `IsADirectoryError`, instead of returning `{"error": ...}`.

**Setup:** in a scratch directory, write `qa-import-cp1252.csv` with its bytes exactly `caf` `E9` `,1\n`, e.g. `printf 'caf\xe9,1\n' > <scratch>/qa-import-cp1252.csv`, and confirm with `xxd` that byte 3 is `e9`. Create a directory `<scratch>/qa-dir.csv` (`mkdir`).

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-import-cp1252.csv", title="QA TC-D323 cp1252", folder_id={FOLDER_ID})`
2. `import_csv_to_sheet(local_path="<scratch>/qa-dir.csv", title="QA TC-D323 dir", folder_id={FOLDER_ID})`
3. `search_files(query="QA TC-D323", folder_id={FOLDER_ID})`

**Checks**
- Step 1 returns a result whose only key is `error`, starting `File is not valid UTF-8: <scratch>/qa-import-cp1252.csv` and naming `"CSV UTF-8"`. It is a tool result, not a protocol error (`Error executing tool ...`)
- Step 2 returns only `error`: `Not a regular file: <scratch>/qa-dir.csv`
- Step 3 finds no file: neither call created a spreadsheet

**Cleanup:** remove the local file and directory.

**Result (2026-11-21) ✅ PASS — PR #1580 round 2 on `mcp-gee-sweet-sky`** — fixture bytes `6361 66e9 2c31 0a`. Step 1: `{"error": "File is not valid UTF-8: <scratch>/qa-import-cp1252.csv (invalid continuation byte). Save it as UTF-8 (in Excel, \"CSV UTF-8\") and import again."}`, a tool result, not `Error executing tool`. Step 2: `{"error": "Not a regular file: <scratch>/qa-dir.csv"}`. Step 3: `{"files": [], "exhaustive": true}`. Local fixtures removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — fixture bytes `6361 66e9 2c31 0a`. Step 1 → only `{"error": "File is not valid UTF-8: <scratch>/qa-import-cp1252.csv (invalid continuation byte). Save it as UTF-8 (in Excel, \"CSV UTF-8\") and import again."}` as a tool result. Step 2 → only `{"error": "Not a regular file: <scratch>/qa-dir.csv"}`. Step 3 `search_files("QA TC-D32", run folder)` → `{files: [], exhaustive: true}`.

---

### TC-D346: The grid is sized to exactly the data, not padded to 1000x26 (#1573) ⚠️ requires-oauth ⚠️ local-filesystem

_Was TC-D324 until #1674, when another case kept that ID._

**Background:** the grid was `max(rows, 1000)` × `max(columns, 26)`. The padding counts against the workbook's 20M-cell limit, so a 1-column file over ~769k rows was refused as 26 cells a row. The grid now matches the data on both axes.

**Setup:** in a scratch directory write `qa-grid-short.csv` as `a,b\n1,2\n`, and `qa-grid-narrow.csv` as a header plus 1500 rows of one column: `(echo h; seq 1 1500) > <scratch>/qa-grid-narrow.csv`.

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-grid-short.csv", title="QA TC-D346 short", folder_id={FOLDER_ID})`
2. Read the resource `spreadsheet://<step 1's spreadsheetId>/info`
3. `import_csv_to_sheet(local_path="<scratch>/qa-grid-narrow.csv", title="QA TC-D346 narrow", folder_id={FOLDER_ID})`
4. Read the resource `spreadsheet://<step 3's spreadsheetId>/info`
5. `get_sheet_data(spreadsheet_id=<step 3's spreadsheetId>, sheet="Sheet1", range="A1499:A1501")`

**Checks**
- Step 1 returns `rows_written: 2`, no `error`
- Step 2's `sheets[0].gridProperties` has `rowCount: 2` and `columnCount: 2`. Before the fix it was 1000 and 26
- Step 3 returns `rows_written: 1501`, no `error`
- Step 4's `sheets[0].gridProperties` has `rowCount: 1501` and `columnCount: 1`. Before the fix: 1501 and 26
- Step 5's `valueRanges[0].values` is `[["1498"],["1499"],["1500"]]`

**Cleanup:** `delete_file(file_id=<step 1's spreadsheetId>, permanent=True)` and the same for step 3's; remove the local files.

**Result (2026-11-22) ✅ PASS — PR #1589 QA round 1 (Sky) @ e5112546**
Ran from the `sky` checkout on `mcp-gee-sweet-sky` (OAuth), into the Shared Drive fixture folder. Step 1: `rows_written: 2`. Step 2: `rowCount: 2`, `columnCount: 2`. Step 3: `rows_written: 1501`. Step 4: `rowCount: 1501`, `columnCount: 1`. Step 5: `[["1498"],["1499"],["1500"]]`. Extra probe: a 3x1 CSV whose last cell is `=SPLIT("x y z"," ")` returned `x, y, z` in row 3, and the grid grew to 13 columns by itself. Sheets expands an exact-size grid to fit a spilled result, so sizing the grid to the data doesn't break array formulas.

**Result (2026-11-23) ✅ PASS — PR #1589 QA round 2 (Sky) @ 44875ab5**
Re-ran on `mcp-gee-sweet-sky` after a reconnect, with the fix that routes the rename-and-resize `batchUpdate` through the same rate-limit pause. Step 1: `rows_written: 2`, grid 2 x 2. Step 3: `rows_written: 1501`, grid 1501 x 1. Step 5: `[["1498"],["1499"],["1500"]]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Step 1 rows_written=2; step 3 rows_written=1501; step 5 `[["1498"],["1499"],["1500"]]`. Steps 2/4: this client has no MCP resource reader, so gridProperties were read with a read-only `spreadsheets.get` scratch script from Aziz's worktree instead of `spreadsheet://…/info`: short = rowCount 2 / columnCount 2, narrow = rowCount 1501 / columnCount 1.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — `rows_written` 2 and 1501, no error. The info resource gives 2×2 and 1501×1. `A1499:A1501` is `[["1498"],["1499"],["1500"]]`.

---

### TC-D325: A CSV wider than Sheets' 18,278 columns returns an error, creating nothing (#1573) ⚠️ local-filesystem
**Background:** a file over Sheets' limits (18,278 columns, or 20,000,000 cells) is refused before the spreadsheet is created. The 20M-cell check needs a file of about 40 MB, so the cell limit is covered by unit tests (`test_grid_limit_error_allows_exactly_the_limits`, `test_csv_over_cell_limit_errors_before_create`) and this case covers the column limit, which a one-line file reaches.

**Setup:** write a one-row CSV of 18,279 columns: `python3 -c "print(','.join(['x'] * 18279))" > <scratch>/qa-wide.csv`.

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-wide.csv", title="QA TC-D325 wide", folder_id={FOLDER_ID})`
2. `search_files(query="QA TC-D325", folder_id={FOLDER_ID})`

**Checks**
- Step 1 returns a result whose only key is `error`: `CSV <scratch>/qa-wide.csv has 18,279 columns; a Google Sheet holds at most 18,278. Nothing was created.`
- Step 2 finds no file

**Cleanup:** remove the local file.

**Result (2026-11-22) ✅ PASS — PR #1589 QA round 1 (Sky) @ e5112546**
Step 1 returned only `error`: `CSV <scratch>/qa-wide.csv has 18,279 columns; a Google Sheet holds at most 18,278. Nothing was created.` Step 2: `{"files": [], "exhaustive": true}`.

**Result (2026-11-23) ✅ PASS — PR #1589 QA round 2 (Sky) @ 44875ab5**
Same error text as round 1, and step 2 found no file. The limit check now runs before the rows are padded, and the result is unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — only `{"error": "CSV <scratch>/qa-wide.csv has 18,279 columns; a Google Sheet holds at most 18,278. Nothing was created."}`; search in the run folder found no file.

---

### TC-D326: An 800,000-row import waits out Sheets' write quota and lands every row (#1573) ⚠️ requires-oauth ⚠️ local-filesystem
**Background:** the ticket's own failing file. Its grid was refused outright before the fix; with the grid fixed, 93 of its 160 chunk writes were refused with `429 RATE_LIMIT_EXCEEDED`, since Sheets allows 60 writes a minute per user and every chunk went at once. A 429 now pauses every chunk of the import and resends it. Since #1577 a chunk closes at 200,000 cells, so this file is 4 writes, not 160, and no longer reaches the quota; the case now checks that a large narrow file lands whole across chunk boundaries, and unit tests (`TestRateLimitPause`, `TestCsvImportWriteConcurrency`) cover the pause.

**Setup:** `seq -f "row-%.0f" 1 800000 > <scratch>/qa-800k.csv` (800,000 lines, one column, about 8 MB). Don't run this case alongside another Sheets-writing case on the same account: they share the quota.

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-800k.csv", title="QA TC-D326 800k", folder_id={FOLDER_ID})`. Expect it to take a few minutes
2. Read the resource `spreadsheet://<step 1's spreadsheetId>/info`
3. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A799999:A800000")`
4. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A200000:A200001")`

**Checks**
- Step 1 returns `rows_written: 800000` and no `error`, `failed_ranges`, or `written_ranges`
- Step 2's `sheets[0].gridProperties` has `rowCount: 800000` and `columnCount: 1`
- Step 3's values are `[["row-799999"],["row-800000"]]`
- Step 4's values are `[["row-200000"],["row-200001"]]`, across a chunk boundary (200,000 cells a chunk since #1577; the two results below predate it and read `A335000:A335001`, the boundary of 5,000-row chunks)

**Cleanup:** `delete_file(file_id=<step 1's spreadsheetId>, permanent=True)`; remove the local file.

**Result (2026-11-22) ✅ PASS — PR #1589 QA round 1 (Sky) @ e5112546**
The import took about 3 to 4 minutes (the client moved it to the background after 120 s) and returned `rows_written: 800000` with no `error`, `failed_ranges`, or `written_ranges`. Step 2: `rowCount: 800000`, `columnCount: 1`. Step 3: `[["row-799999"],["row-800000"]]`. Step 4: `[["row-335000"],["row-335001"]]`. Landing every row doesn't show that the shared pause holds back chunks already queued for a worker thread. Round 1's review found it doesn't, and that finding was sent back.

**Result (2026-11-23) ✅ PASS — PR #1589 QA round 2 (Sky) @ 44875ab5**
With writes capped at 4 in flight (`_CSV_WRITE_CONCURRENCY`), the import ran past the client's 120 s foreground limit and returned `rows_written: 800000` with no `error`, `failed_ranges`, or `written_ranges`. Step 2: `rowCount: 800000`, `columnCount: 1`. Step 3: `[["row-799999"],["row-800000"]]`. Step 4: `[["row-335000"],["row-335001"]]`. Unit tests cover the pause's ordering (`TestCsvImportWriteConcurrency`, `test_a_success_sent_before_the_pause_keeps_the_delay`, `test_no_pause_runs_past_the_deadline`). This case shows only that the capped import still lands every row.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 1 (Sky) @ e74c274f**
OAuth (`mcp-gee-sweet-sky`), same folder, 200,000-cell chunks (4 writes). Returned in the foreground, under 120 s: `rows_written: 800000`, no `error`, `failed_ranges`, or `written_ranges`. Step 2: `rowCount: 800000`, `columnCount: 1`. Step 3: `[["row-799999"],["row-800000"]]`. Step 4 (`A200000:A200001`): `[["row-200000"],["row-200001"]]`. Deleted after.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 2 (Sky) @ 71689fe2**
OAuth (`mcp-gee-sweet-sky`), same folder, after reconnecting to this head. 800,000 rows is past `_CSV_PLAN_PROGRESS_ROWS`, so the planning progress update ran; this client doesn't show progress notifications. Returned in the foreground: `rows_written: 800000`, no `error`, `failed_ranges`, or `written_ranges`. Step 2: `rowCount: 800000`, `columnCount: 1`. Step 3: `[["row-799999"],["row-800000"]]`. Step 4: `[["row-200000"],["row-200001"]]`. Deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Returned in the foreground: `rows_written: 800000`, no `error`/`failed_ranges`/`written_ranges`. Step 2 (read via read-only `spreadsheets.get` scratch script, no resource reader here): rowCount 800000, columnCount 1. Step 3: `[["row-799999"],["row-800000"]]`. Step 4: `[["row-200000"],["row-200001"]]`. Deleted permanently; local file removed.

---

### TC-D347: An import that fails before any row lands leaves no spreadsheet behind (#1574) ⚠️ requires-oauth ⚠️ local-filesystem

_Was TC-D327 until #1674, when another case kept that ID._

**Background:** the spreadsheet is created first, then its sheet is renamed and resized, then the rows are written. A failure in the rename or resize raised a raw `HttpError` out of the tool (`Error executing tool ...`) and left an empty spreadsheet in the folder, with no ID to find it by. A file whose every row write Sheets refused returned `failed_ranges` and also left the empty spreadsheet. Now both remove it: deleted, or moved to the trash when the identity can't delete it (a service account that is a Content manager on a Shared Drive). A chunk that may have landed (a 5xx, a timeout) still keeps the spreadsheet and returns `failed_ranges`, which unit tests cover.

**Setup:** in a scratch directory write `qa-1574-ok.csv` as `a,b\n1,2\n`, and `qa-1574-cell.csv` as a single row of one cell of 50,001 characters, over Sheets' 50,000-character cell limit: `python3 -c "print('x' * 50001)" > <scratch>/qa-1574-cell.csv`. One row only: since PR #1615 a refused chunk of several rows is split and resent, so a header row would land on its own and the import would keep the spreadsheet (TC-D349 covers that).

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-1574-ok.csv", title="QA TC-D347 setup", folder_id={FOLDER_ID}, sheet_name="<101 characters, e.g. 's' repeated 101 times>")`
2. `import_csv_to_sheet(local_path="<scratch>/qa-1574-cell.csv", title="QA TC-D347 cell", folder_id={FOLDER_ID})`
3. `search_files(query="QA TC-D347", folder_id={FOLDER_ID})`

**Checks**
- Step 1 returns a tool result, not a protocol error, whose only key is `error`. It starts `Setting up the sheet failed (`, names Sheets' `The sheet name cannot be greater than 100 characters.` inside the parentheses, and ends `No rows were written, and the new spreadsheet was deleted.`
- Step 2 returns only `error`: it starts `The row write was refused (`, names `more than the maximum of 50000 characters in a single cell` inside the parentheses, and ends with the same sentence as step 1. No `failed_ranges`
- Neither error has a period straight after the quoted API error (`">.`): the cause closes with `">).`
- Step 3 finds no file in the folder. `search_files` doesn't list trashed files, so this check alone doesn't tell deleted from trashed. Each error's request URL names the spreadsheet's ID (`/spreadsheets/<id>/`). Under OAuth, `get_file_metadata` on each ID returns a 404 (`File not found`), which shows both were deleted outright, not trashed. The trash path (`canDelete` false) isn't reachable under this case's identity, and unit tests cover it.

**Cleanup:** remove the local files.

**Result (2026-11-23) ✅ PASS — PR #1599 QA round 1 (Sky) @ dbdaf1bf**
OAuth (`mcp-gee-sweet-sky`), {FOLDER_ID} = the Shared Drive test folder. Step 1 returned only `error`: `Setting up the sheet failed: <HttpError 400 … "Invalid requests[0].updateSheetProperties: The sheet name cannot be greater than 100 characters." …>. No rows were written, and the new spreadsheet was deleted.` Step 2 returned only `error`: `The row write was refused: <HttpError 400 … "Your input contains more than the maximum of 50000 characters in a single cell." …>. No rows were written, and the new spreadsheet was deleted.`, with no `failed_ranges`. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs taken from the error URLs returned 404 `File not found`, so both were deleted, not trashed. A happy-path import of `qa-1574-ok.csv` (default sheet name) returned `rows_written: 2` with the new create `fields`; it was then deleted. Both messages end `">.`, which round 1 sent back as a formatting finding. The trash path wasn't exercised live.

**Result (2026-11-23) ✅ PASS — PR #1599 QA round 2 (Sky) @ cc047fe2**
OAuth (`mcp-gee-sweet-sky`), same folder. Step 1 returned only `error`: `Setting up the sheet failed (<HttpError 400 … "Invalid requests[0].updateSheetProperties: The sheet name cannot be greater than 100 characters." …>). No rows were written, and the new spreadsheet was deleted.` Step 2 returned only `error`: `The row write was refused (<HttpError 400 … "Your input contains more than the maximum of 50000 characters in a single cell." …>). No rows were written, and the new spreadsheet was deleted.`, with no `failed_ranges`. Neither has `">.`; both close `">).`. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs returned 404 `File not found`. The cleanup retry path (a 5xx on the delete) can't be produced live; unit tests cover it.

**Result (2026-11-23) ✅ PASS — PR #1599 QA round 3 (Sky) @ 057cc034**
OAuth (`mcp-gee-sweet-sky`), same folder, after reconnecting to this head. Step 1 and step 2 returned the same `error`-only results as round 2, closing `">). No rows were written, and the new spreadsheet was deleted.`, with no `failed_ranges` on step 2. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs returned 404 `File not found`. This round's fix (the folder is invalidated when a retried delete gets a 404) can't be produced live; `test_404_after_a_retried_delete_counts_as_deleted` covers it.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 1 (Sky) @ e74c274f**
OAuth (`mcp-gee-sweet-sky`), same folder, a regression check with chunks now sized by cells and bytes. Step 1 and step 2 returned the same `error`-only results as round 3 of PR #1599, closing `">). No rows were written, and the new spreadsheet was deleted.`, with no `failed_ranges` on step 2. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs returned 404 `File not found`.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 2 (Sky) @ 71689fe2**
OAuth (`mcp-gee-sweet-sky`), same folder. **First run, with the old Setup's header-plus-bad-cell file:** step 2 returned `failed_ranges` (row 2) and `written_ranges` (row 1) and kept the spreadsheet: this head splits a refused chunk, so the header landed on its own. That is the fix working, not a defect; the Setup now writes the bad cell as the only row, and the run was repeated with it (the kept spreadsheet was deleted). **With the one-row file:** step 1 returned only `error`, `Setting up the sheet failed (` … `The sheet name cannot be greater than 100 characters.` … `). No rows were written, and the new spreadsheet was deleted.` Step 2 returned only `error`, `The row write was refused (` … `more than the maximum of 50000 characters in a single cell` … `). No rows were written, and the new spreadsheet was deleted.`, no `failed_ranges`. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs returned 404 `File not found`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Step 1 (101-char sheet_name) returned only `error`: `Setting up the sheet failed (<HttpError 400 … "The sheet name cannot be greater than 100 characters." …>). No rows were written, and the new spreadsheet was deleted.` Step 2 (one 50,001-char cell) returned only `error`: `The row write was refused (<HttpError 400 … "more than the maximum of 50000 characters in a single cell." …>). No rows were written, and the new spreadsheet was deleted.`, no `failed_ranges`. Both close `">).`. Step 3: `{"files": [], "exhaustive": true}`; `get_file_metadata` on both IDs from the error URLs → 404 File not found (deleted, not trashed).

**Result (2026-12-18) ✅ PASS — PR #1930 QA round 1 (Sky) @ c60a64f7**
OAuth (`mcp-gee-sweet-sky`), same folder, a regression check of the all-refused path with the timeout resend added (a 400 isn't resent, and stays `rejected`). Step 1 returned only `error`: `Setting up the sheet failed (` … `The sheet name cannot be greater than 100 characters.` … `). No rows were written, and the new spreadsheet was deleted.` Step 2 returned only `error`: `The row write was refused (` … `more than the maximum of 50000 characters in a single cell.` … `). No rows were written, and the new spreadsheet was deleted.`, no `failed_ranges`. Both close `">).`. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs returned 404 `File not found`.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Steps 1 and 2 each returned only `error`, with the expected start, quoted cause closing `">).`, and ending. Step 3: `{"files": [], "exhaustive": true}`. `get_file_metadata` on both IDs from the error URLs: 404.

---

### TC-D328: A CSV of long cells goes in requests small enough to finish, and lands every row (#1577) ⚠️ requires-oauth ⚠️ local-filesystem
**Background:** chunks were a fixed 5,000 rows whatever their size, so 3,000 rows of 40,000-character cells (120 MB) went as one request, which timed out at 60 s with nothing written (#1529). A chunk now closes at 5 MB of its `values` array or 200,000 cells, whichever comes first, so this file goes in about 25 requests of about 124 rows each.

**Setup:** `python3 -c "[print(f'{i:010d}' + 'w' * 39990) for i in range(3000)]" > <scratch>/qa-1577-wide.csv` (3,000 lines, one column, 120 MB). Don't run this case alongside another Sheets-writing case on the same account: they share the quota.

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-1577-wide.csv", title="QA TC-D328 wide", folder_id={FOLDER_ID})`. Expect it to take about 3 minutes
2. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A3000")`
3. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A1")`

**Checks**
- Step 1 returns `rows_written: 3000` and no `error`, `failed_ranges`, or `written_ranges`
- Step 2's one cell starts `0000002999` and is 40,000 characters long: the last row landed whole
- Step 3's one cell starts `0000000000`. (Read single cells only: a wider range of 40,000-character cells is quickly over the response cap.)

**Cleanup:** `delete_file(file_id=<step 1's spreadsheetId>, permanent=True)`; remove the local file.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 1 (Sky) @ e74c274f**
OAuth (`mcp-gee-sweet-sky`), same folder. Step 1 ran past the client's 120 s foreground limit, finished in the background in about 3 minutes, and returned `rows_written: 3000` with no `error`, `failed_ranges`, or `written_ranges`. Steps 2 and 3, read to a scratch file through `local_path`: A3000 is one cell, 40,000 characters long, starting `0000002999`; A1 is one cell, 40,000 characters long, starting `0000000000`. Deleted after.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 2 (Sky) @ 71689fe2**
OAuth (`mcp-gee-sweet-sky`), same folder, after reconnecting to this head (bytes now counted by `_row_json_bytes`'s arithmetic path, since this file has no escaped character). Step 1 finished in the background in about 3 minutes and returned `rows_written: 3000` with no `error`, `failed_ranges`, or `written_ranges`. Steps 2 and 3, read through `local_path`: A3000 is one 40,000-character cell starting `0000002999`; A1 is one 40,000-character cell starting `0000000000`. Deleted after.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Run 1: step 1 returned `error` "2 of 25 row-range write(s) failed", `failed_ranges` rows 1-124 and 745-868, each "Google API request timed out: no data from Google for 60 s. This was a write…", `written_ranges` 125-744 and 869-3000. Those writes never landed: A1, A124, A868 read empty, A1 still empty a few minutes later; A3000 = 40,000 chars starting `0000002999`. Run 2 (same file, new spreadsheet, right after): `rows_written: 3000`, no error; A1 = 40,000 chars starting `0000000000`, A3000 starts `0000002999`. So the ~124-row / ~5 MB chunks don't reliably finish inside the 60 s request timeout (with 4 writes in flight; other shards may have been loading the same OAuth account at the time). UNFILED (no open issue found; #1529/#1577 closed). Run-1 spreadsheet `QA TC-D328 wide` ({SHEET_D328}) kept as evidence; run 2 deleted; local file removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard Q on `mcp-gee-sweet-kai-oauth`** — The case ran three times back to back, without the load shard G saw: each attempt returned `rows_written: 3000` with no `error`, `failed_ranges` or `written_ranges` in 82.4 s, 72.7 s and 86.8 s (25 planned chunks of ≤124 rows). Each sheet is exactly 3000x1. A1 and A3000 are single 40,000-character cells starting `0000000000` and `0000002999`, identical to the CSV's first and last lines. G's two 60 s chunk timeouts didn't recur, which fits #1616 (still OPEN: "a Google-side stall times out chunk writes, which are never resent") being an intermittent stall rather than chunks too large to finish. G's FAIL stands as evidence for #1616. Spreadsheets deleted, CSV removed.

---

### TC-D349: One cell over Sheets' 50,000-character limit fails only its own row (PR #1615) ⚠️ requires-oauth ⚠️ local-filesystem

_Was TC-D329 until #1674, when another case kept that ID._

**Background:** Sheets refuses a whole `values.update` with a 400, writing nothing, when any one cell is over 50,000 characters. With chunks of up to 200,000 cells, a 10,000-row one-column file is a single chunk, so one such cell refused every row, and the import deleted the spreadsheet as if nothing could be written (PR #1615 QA round 1). A refused chunk is now split and resent until the refused row stands alone.

**Setup:** `python3 -c "[print('x' * 50001 if r == 9000 else f'row-{r}') for r in range(1, 10001)]" > <scratch>/qa-1577-badcell.csv` (10,000 lines, one column; row 9,000 is 50,001 characters).

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-1577-badcell.csv", title="QA TC-D349 bad cell", folder_id={FOLDER_ID})`
2. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A8999:A9001")`
3. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A10000")`

**Checks**
- Step 1 returns `error`, `spreadsheetId`, `failed_ranges` and `written_ranges`; the spreadsheet is kept
- `failed_ranges` is exactly one entry, `start_row: 9000`, `end_row: 9000`, whose `error` names Sheets' `more than the maximum of 50000 characters in a single cell`
- `written_ranges` is exactly `[{"start_row": 1, "end_row": 8999}, {"start_row": 9001, "end_row": 10000}]`
- Step 2's values are `row-8999`, an empty row 9,000, then `row-9001` (the empty row may come back as `[]`)
- Step 3's value is `row-10000`

**Cleanup:** `delete_file(file_id=<step 1's spreadsheetId>, permanent=True)`; remove the local file.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 2 (Sky) @ 71689fe2**
OAuth (`mcp-gee-sweet-sky`), same folder. Step 1 returned `error` (`1 of 14 row-range write(s) failed. ...`), `spreadsheetId`, `rows_attempted: 10000`, `failed_ranges` of exactly one entry, `start_row: 9000`, `end_row: 9000`, whose error names `Your input contains more than the maximum of 50000 characters in a single cell.`, and `written_ranges` exactly `[{"start_row": 1, "end_row": 8999}, {"start_row": 9001, "end_row": 10000}]`. The spreadsheet was kept. Step 2: `[["row-8999"],[],["row-9001"]]`. Step 3: `[["row-10000"]]`. Deleted after. The 14 in the error counts the split writes, not the file's one chunk.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Step 1 returned `error` (`1 of 14 row-range write(s) failed. …`), `spreadsheetId`, `rows_attempted: 10000`, `failed_ranges` of exactly one entry `start_row: 9000, end_row: 9000` naming `more than the maximum of 50000 characters in a single cell`, and `written_ranges` exactly `[{1,8999},{9001,10000}]`; spreadsheet kept. Step 2: `[["row-8999"],[],["row-9001"]]`. Step 3: `[["row-10000"]]`.

**Result (2026-12-18) ✅ PASS — PR #1930 QA round 1 (Sky) @ c60a64f7**
OAuth (`mcp-gee-sweet-sky`), same folder, a regression check of the 400 split with the timeout resend added. Step 1 returned `error` (`1 of 14 row-range write(s) failed. …`, now ending `Writing a failed range's rows again overwrites the same cells, so it can't duplicate rows, even where the failed write landed.`), `spreadsheetId`, `rows_attempted: 10000`, `failed_ranges` of exactly one entry `start_row: 9000, end_row: 9000` naming `more than the maximum of 50000 characters in a single cell`, with no `resend` key, and `written_ranges` exactly `[{1,8999},{9001,10000}]`; spreadsheet kept. Step 2: `[["row-8999"],[],["row-9001"]]`. Step 3: `[["row-10000"]]`. Deleted after.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — One `failed_ranges` entry, row 9000, naming the 50000-character limit; `written_ranges` 1–8999 and 9001–10000; spreadsheet kept. Step 2: `[["row-8999"],[],["row-9001"]]`. Step 3: `[["row-10000"]]`.

---

### TC-D336: A chunk write that lands and times out is resent once, and the sheet matches the CSV (#1616) ⚠️ requires-oauth ⚠️ local-filesystem
**Background:** a stall at Google timed out 10 consecutive chunk writes of a 20M-row import, and they came back in `failed_ranges`, never resent (#1616; TC-D328's 2026-12-05 shard G FAIL is the same thing). A timed-out chunk write is now resent once, in a pass after every chunk's first attempt, and the pass stops at the first resend that times out too (`docs/decisions/decision-csv-chunk-write-timeout-resend.md`). A stall can't be produced through the tool surface, so `scripts/qa_csv_timeout_resend.py` runs the branch's own `import_csv_to_sheet` in a fresh interpreter with each `values.update`'s socket timeout lowered below a normal chunk's time. The write lands at Google, and the client times out first.

**Setup:** `python3 -c "[print(f'r{i:07d}') for i in range(1200000)]" > <scratch>/qa-1616.csv` (1,200,000 lines, one column: 6 chunks of 200,000 rows). Run from the PR branch's checkout with `TOKEN_PATH`/`CREDENTIALS_PATH` pointing at the OAuth token, and `DRIVE_FOLDER_ID` set or `--folder-id {FOLDER_ID}`. Don't run alongside another Sheets-writing case on the same account. The `TimeoutError` text in the output says "60 s" whatever `--low` is: the script changes the socket timeout without changing the transport's setting, which the message reads.

**Steps**
1. `uv run python scripts/qa_csv_timeout_resend.py resend <scratch>/qa-1616.csv`. Only each range's first write gets the 3 s timeout.
2. `uv run python scripts/qa_csv_timeout_resend.py stall <scratch>/qa-1616.csv`. Every write keeps the 3 s timeout, so the resends time out too.

**Checks**
- Step 1: six `PUT #1 ... timeout=3.0` lines, then `progress 6/6: Resending 6 row write(s) that timed out`, then six `PUT #2 ... timeout=60.0` lines, each preceded by `before resend of A<n>: <count> rows already present`. At least one count is 200000, so a resend went out over a write that had landed. If every count is 0, raise `--low` (for example to 3.5) and run again.
- Step 1's `RESULT` is `spreadsheetId`, `title`, `web_link` and `rows_written: 1200000`, with no `error` or `failed_ranges`. With `DEBUG_LEVEL=INFO` (or `DEBUG`), one `INFO` line per range says `rows <a>-<b> of spreadsheet <id> timed out and were resent`. `GRID` is `{'rowCount': 1200000, 'columnCount': 1}` and the last line is `ROWS read 1200000 expected 1200000 equal True`. So the second write over a landed one left exactly the CSV's values.
- Step 2: six `PUT #1` lines and exactly four `PUT #2` lines. The pass stops at the first resend that times out, with at most 4 in flight.
- Step 2's `RESULT` keeps the spreadsheet (`spreadsheetId` present, no "deleted"). Its `failed_ranges` has six entries: four whose `error` starts `Timed out, and its one resend timed out too:` and two that start `Timed out; not resent, since another resend timed out:`. The top-level `error` ends `Writing a failed range's rows again overwrites the same cells, so it can't duplicate rows, even where the failed write landed.`

**Cleanup:** `delete_file(file_id=<each step's spreadsheetId>, permanent=True)`; remove the local file.

**Result (2026-12-18) ✅ PASS — PR #1930 QA round 1 (Sky) @ c60a64f7**
OAuth (the sky slot's token), {FOLDER_ID} = the Shared Drive test folder (`DRIVE_FOLDER_ID`), `--low` 3.0, `DEBUG_LEVEL=INFO`. Step 1: six `PUT #1 ... timeout=3.0`, `progress 6/6: Resending 6 row write(s) that timed out`, then six `PUT #2 ... timeout=60.0`, each preceded by `before resend of A<n>: 200000 rows already present`, so every first write had landed and every resend went out over it. Six `INFO` lines `rows <a>-<b> of spreadsheet <id> timed out and were resent`. `RESULT` was `spreadsheetId`, `title`, `web_link`, `rows_written: 1200000`, with no `error` or `failed_ranges`. `GRID {'rowCount': 1200000, 'columnCount': 1}`, `ROWS read 1200000 expected 1200000 equal True`. Step 2: six `PUT #1` and exactly four `PUT #2` lines, all at 3.0. `RESULT` kept the spreadsheet, with `failed_ranges` of six entries: rows 1–800000 (four) `Timed out, and its one resend timed out too: …`, rows 800001–1200000 (two) `Timed out; not resent, since another resend timed out: …`, `written_ranges: []`, and the top-level `error` ending with the new overwrite sentence. Its grid also read back equal to the CSV, since every timed-out write had landed. Both spreadsheets deleted, CSV removed.

---

### TC-D173: Non-existent local path (unit test)

**Checks (unit test)**
- Missing `local_path` returns `{"error": "..."}` mentioning the path — no Drive API call made

**Result:** ✅ Unit test `test_file_not_found_returns_error` confirms this — no live Drive call needed since the function returns before touching `ctx`.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet('/tmp/does-not-exist-qa.csv') → `{"error":"File not found: /tmp/does-not-exist-qa.csv"}` — mentions the path, returns before any Drive API call. (Ran live; unit-test equivalent test_file_not_found_returns_error.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — live: `{"error": "File not found: <scratch>/does-not-exist-qa.csv"}`, names the path, nothing created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — live: `{"error": "File not found: <scratch>/does-not-exist-qa.csv"}`, nothing created.

---

### TC-D174: Non-.csv extension rejected (unit test)

**Checks (unit test)**
- A `.txt` (or other non-.csv) file returns `{"error": "..."}` mentioning `.csv`, without calling the Drive API

**Result:** ✅ Unit test `test_unsupported_extension_returns_error` confirms this.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet('/tmp/qa-not-csv.txt') → `{"error":"Unsupported file extension '.txt'. Use .csv"}` — mentions .csv, no Drive API call. (Ran live; unit-test equivalent test_unsupported_extension_returns_error.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — live on a scratch `.txt`: `{"error": "Unsupported file extension '.txt'. Use .csv"}`, nothing created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — live on a scratch `.txt`: `{"error": "Unsupported file extension '.txt'. Use .csv"}`.

---

### TC-D175: Service account Drive limitation

**Background (#680):** as with TC-D04, the default create path now succeeds for the SA (destination is the Shared Drive). Force a personal-Drive destination to still see the quota error.

**Prompt**
> "Import `/tmp/qa-import.csv` into a new spreadsheet called 'QA-CSV-SA-Limit' in folder `{PERSONAL_DRIVE_FOLDER_ID}` — I want to verify whether the service account can create in personal Drive"

**Setup:** `{PERSONAL_DRIVE_FOLDER_ID}` as in TC-D04. If unavailable this run, record SKIP(environmental) — `test_storage_quota_error_is_a_tool_error_with_helpful_text` covers the error path at unit level.

**Checks**
- 🔍 **Known limitation:** same as `create_spreadsheet` (TC-D04) — service account cannot create in personal Drive, only Shared Drives / shared folders it has access to
- Call fails with a tool error whose text is `_SA_QUOTA_ERROR` (since #1340; before, the tool returned it as `{"error": ...}`)

**Result (2026-07-05) ✅ PASS — superseded (#680), re-run under the personal-Drive-destination method above.** _Prior run, when the default path still targeted personal Drive:_ against `mcp-gee-sweet-sa` the call returned `{"error": "Service accounts cannot create or copy files in personal Drive (no storage quota). Use OAuth or ADC auth for full Drive write access, or use a Shared Drive destination. Check server://auth-status for your current auth method and affected tools."}` — the shared `_SA_QUOTA_ERROR` path. Not valid for v0.9.0: the default destination is now a Shared Drive where the SA succeeds.

**Result (2026-09-04) ⏭️ SKIP**
needs SA prefix + personal-Drive destination folder; Aziz to run. On OAuth (sky) with no personal-Drive folder the SA lacks quota for. Unit test test_storage_quota_error_returns_helpful_message covers the error path.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Environmental: needs the SA identity plus a personal-Drive folder / a Content-manager SA.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — environmental: no personal-Drive folder available to force the quota error.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — environmental: no personal-Drive folder shared to the SA to force the quota error.

---

### TC-D179: Large CSV split across concurrent chunk writes lands correctly ⚠️ requires-oauth ⚠️ local-filesystem (issue #183)

**Background:** #183 parallelized `import_csv_to_sheet`'s chunked row-writing loop via `asyncio.gather()` — each chunk writes a disjoint row range of the same sheet concurrently instead of sequentially. Mocked unit tests confirm the request shapes are correct but can't catch a genuine race against the real Sheets API (e.g. a chunk's write landing at the wrong row offset, or two chunks' writes overlapping). This forces at least 3 concurrent chunks with distinctly identifiable content per chunk.

**Setup**
Generate a local CSV with a header row plus 12,000 data rows of 50 columns each, where each data row's first cell is its own row number (row 1's cell reads `"row-1"`) and its other 49 cells read `x`: `python3 -c "print(','.join(['h'] * 50)); [print(','.join([f'row-{i}'] + ['x'] * 49)) for i in range(1, 12001)]" > <scratch>/qa-import-183.csv`. A chunk closes at 200,000 cells (#1577), 4,000 rows of 50 columns, so this produces 4 chunks: sheet rows 1-4000, 4001-8000, 8001-12000, and 12001. (Before #1577 a chunk was a fixed 5,000 rows, and this case used one column; 12,000 one-column rows are now a single chunk.)

**Steps**
1. `import_csv_to_sheet(local_path="<scratch>/qa-import-183.csv", title="QA-CSV-Concurrent-183", folder_id={FOLDER_ID})`
2. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A3999:A4002")`
3. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A7999:A8002")`
4. `get_sheet_data(spreadsheet_id=<step 1's spreadsheetId>, sheet="Sheet1", range="A11999:AX12001")`

**Checks**
- Step 1 returns `rows_written: 12001` (header + 12,000 data rows) and no `error`
- Step 2's values are `[["row-3998"],["row-3999"],["row-4000"],["row-4001"]]`, across the first chunk boundary (sheet row 4000 is `row-3999`, since the header is sheet row 1)
- Step 3's values are `[["row-7998"],["row-7999"],["row-8000"],["row-8001"]]`
- Step 4's three rows start `row-11998`, `row-11999`, `row-12000`, and each has 50 cells, the last one `x`: the last chunk is the single row 12001

**Teardown**
Delete the `QA-CSV-Concurrent-183` spreadsheet.

**Result (2026-09-04) ✅ PASS**
import_csv_to_sheet(12001-row CSV → 'QA-CSV-Concurrent-183') → rows_written=12001, no error. Boundary spot-checks: A2=row-1; A5000..A5003=row-4999/5000/5001/5002; A10000..A10003=row-9999/10000/10001/10002; A12001=row-12000. Every marker matches its expected row number — no chunk landed at a wrong offset, no overlap, no gaps across the 3 concurrent 5000/5000/2000-row chunks.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
import_csv_to_sheet; 12k-row import verified at every chunk boundary.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — 12,000-row CSV → rows_written=12001, no error. Boundary reads (rows 1-2, 4998-5002, 9998-10002, 11998-12000) all match. Full read of A1:B12010 to a scratch file: 12,001 rows, data rows equal exactly `row-1..row-12000` in order (no gaps, overlap or duplicates).

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 1 (Sky) @ e74c274f**
OAuth (`mcp-gee-sweet-sky`), the Shared Drive test folder, with the 50-column file the case's new Setup writes. Step 1 returned `rows_written: 12001` and no `error`. Step 2: `[["row-3998"],["row-3999"],["row-4000"],["row-4001"]]`. Step 3: `[["row-7998"],["row-7999"],["row-8000"],["row-8001"]]`. Step 4: three rows starting `row-11998`, `row-11999`, `row-12000`, 50 cells each, the last `x`. Deleted after.

**Result (2026-11-25) ✅ PASS — PR #1615 QA round 2 (Sky) @ 71689fe2**
OAuth (`mcp-gee-sweet-sky`), same folder, after reconnecting to this head. Step 1 returned `rows_written: 12001` and no `error`. Step 2: `[["row-3998"],["row-3999"],["row-4000"],["row-4001"]]`. Step 3: `[["row-7998"],["row-7999"],["row-8000"],["row-8001"]]`. Step 4 (read to a scratch file): three rows starting `row-11998`, `row-11999`, `row-12000`, 50 cells each, the last `x`. Deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — 50-column, 12,000-row file → rows_written=12001, no error. Step 2: `[["row-3998"],["row-3999"],["row-4000"],["row-4001"]]`. Step 3: `[["row-7998"],["row-7999"],["row-8000"],["row-8001"]]`. Step 4 (to a scratch file): rows `row-11998`, `row-11999`, `row-12000`, 50 cells each, last `x`.

---

### TC-D257: `import_csv_to_sheet` emits `notifications/progress` updates as each row chunk completes ⚠️ requires-oauth ⚠️ local-filesystem (issue #355)

**Background:** #355 extends #316/#319's per-item `ctx.report_progress()` pattern (originally added to `download_folder`/`sync_folder` — see TC-D199) to `import_csv_to_sheet`'s concurrent chunk writes (the same concurrent loop TC-D179 stress-tests for correctness): `ctx.report_progress(completed, total_chunks, f"rows {start}-{end}: {outcome}")` fires from inside each chunk's own coroutine as its write finishes, wrapped in try/except so a broken notification channel can't demote an already-successful write. Unit-tested against a mocked `ctx` in `tests/drive/test_files.py::TestImportCsvToSheet::test_reports_progress_per_chunk`/`test_report_progress_failure_does_not_demote_a_successful_chunk`.

**Note:** Same protocol-level caveat as TC-D199 — `notifications/progress` isn't part of the tool's JSON response, so visibility depends on whether this QA client sets a `progressToken`. If it doesn't, this check can only confirm the call still completes normally with the new `ctx.report_progress(...)` call path in place.

**Prompt**
> "Import `/tmp/qa-import-355.csv` into a new spreadsheet called 'QA-CSV-Progress-355'" *(a small CSV, e.g. header + 3 rows, is enough — this checks that progress reporting doesn't break the call, not chunk-boundary correctness, already covered by TC-D179)*

**Checks**
- Call completes normally, `rows_written` matches the CSV's row count, no error
- If progress notifications are visible in the client: at least one discrete update appears per chunk written

**Teardown**
Delete the `QA-CSV-Progress-355` spreadsheet.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (kai-oauth).

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Header+3-row CSV → rows_written=4, no error, so the progress-reporting path doesn't break the call. Not run: "at least one discrete update per chunk", since this subagent client shows no `notifications/progress` messages.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Header+3-row CSV → rows_written=4, no error, so the progress path doesn't break the call. Not run: "at least one discrete update per chunk", since this subagent client shows no `notifications/progress` messages.

---

## `create_shortcut` (issue #141)

### TC-D206: Create a shortcut with explicit name and folder ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to be the shortcut's target — do not use the fixture spreadsheet.

**Prompt**
> "Create a new spreadsheet called 'QA-Shortcut-Target' in folder {FOLDER_ID}, then create a shortcut to it named 'QA-Shortcut-Explicit' in the same folder {FOLDER_ID}"

**Checks**
- Response has no `error`
- Response includes `shortcutId`, `name: 'QA-Shortcut-Explicit'`, `parent` matching `{FOLDER_ID}`
- `targetId` matches the target spreadsheet's `spreadsheetId`
- `targetMimeType` is `application/vnd.google-apps.spreadsheet`
- Shortcut visible in Drive at `{FOLDER_ID}`, distinguishable from the target by its shortcut icon

**Cleanup:** Trash both 'QA-Shortcut-Target' and 'QA-Shortcut-Explicit' after the test.

**Result (2026-07-22) ✅** — Created target spreadsheet, then `create_shortcut` returned `{"shortcutId": "1AOWbwtAbR9mzTtoYhNEGxOQkjSMoY7tY", "name": "QA-Shortcut-Explicit", "parent": "{FOLDER_ID}", "targetId": "<matches target spreadsheetId>", "targetMimeType": "application/vnd.google-apps.spreadsheet"}`, no error. Follow-up `list_files(folder_id={FOLDER_ID}, mime_type="application/vnd.google-apps.shortcut")` showed the shortcut present — the Drive UI's shortcut icon is derived directly from this mimeType, so this was used in place of a Playwright screenshot. Both files trashed after the test.

**Result (2026-09-04) ✅ PASS**
Created 'QA-Shortcut-Target' spreadsheet in FOLDER_ID; create_shortcut('QA-Shortcut-Explicit', folder=FOLDER_ID) → `{shortcutId, name:'QA-Shortcut-Explicit', parent:FOLDER_ID, targetId matches target, targetMimeType:'application/vnd.google-apps.spreadsheet'}`, no error. list_files(FOLDER_ID, mime_type=shortcut) shows it.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
create_shortcut cases matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Target sheet in the run folder (substituted for {FOLDER_ID}); `create_shortcut(name='QA-Shortcut-Explicit', folder=run folder)` → no error, shortcutId, parent = run folder, targetId = target, targetMimeType spreadsheet. Drive UI (playwright-4, screenshot `.playwright-mcp/shardH-tc-d206.png`) labels it "Shortcut to Google Sheets", unlike the target ("Google Sheets").

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Target sheet in the run folder (for {FOLDER_ID}); `create_shortcut(name='QA-Shortcut-Explicit', folder=run folder)` → no error, shortcutId, parent = run folder, targetId = target, targetMimeType spreadsheet. `list_files(run folder, mime=shortcut)` shows it with `application/vnd.google-apps.shortcut` (the mimeType the Drive icon comes from; no UI capture, the case doesn't require Playwright).

---

### TC-D207: Omitted name defaults to the target file's own name ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to be the shortcut's target.

**Prompt**
> "Create a new spreadsheet called 'QA-Shortcut-NameSource' in folder {FOLDER_ID}, then create a shortcut to it in {FOLDER_ID} without specifying a name"

**Checks**
- Response has no `error`
- Response `name` is `'QA-Shortcut-NameSource'` (matches the target, not 'Untitled' or blank)
- `targetId` matches the target spreadsheet's `spreadsheetId`

**Cleanup:** Trash both 'QA-Shortcut-NameSource' and the shortcut created from it.

**Result (2026-07-22) ✅** — `create_shortcut` with no `name` returned `{"name": "QA-Shortcut-NameSource", "targetId": "<matches target spreadsheetId>", ...}`, matching the target's own name exactly, not 'Untitled' or blank. Both files trashed after the test.

**Result (2026-09-04) ✅ PASS**
create_shortcut(target='QA-Shortcut-NameSource', no name) → `{name:'QA-Shortcut-NameSource', targetId matches, ...}` — defaults to the target's own name, not 'Untitled'/blank.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
create_shortcut cases matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — `create_shortcut` with no name → `name:'QA-Shortcut-NameSource'`, targetId matches, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — `create_shortcut` with no name → `name:'QA-Shortcut-NameSource'`, targetId matches, no error.

---

### TC-D208: Omitted folder_id falls back to the configured default folder ⚠️ requires-oauth ⚠️ destructive

**Setup:** Create a throwaway spreadsheet to be the shortcut's target, in {FOLDER_ID}.

The default folder is the server's `DRIVE_FOLDER_ID`, which `setup.md` sets to the Shared Drive's root (the same value as `SHARED_DRIVE_ID`). It is not `{FOLDER_ID}` (`TEST_FOLDER_ID`), so the shortcut lands in the Shared Drive root, not next to its target. With `DRIVE_FOLDER_ID` unset, the default is My Drive root.

**Prompt**
> "Create a new spreadsheet called 'QA-Shortcut-DefaultFolder' in folder {FOLDER_ID}, then create a shortcut to it named 'QA-Shortcut-Default' with no folder specified"

**Checks**
- Response `parent` matches the server's configured default folder, `DRIVE_FOLDER_ID`
- `list_files` on `DRIVE_FOLDER_ID` includes 'QA-Shortcut-Default' with `mimeType: application/vnd.google-apps.shortcut`
- Confirms `drive_folder_cache.mark_dirty` fired for the parent (cache reflects the new shortcut without a manual refresh)

**Cleanup:** Trash both 'QA-Shortcut-DefaultFolder' and 'QA-Shortcut-Default'.

**Result (2026-07-22) ✅ (behavior) / environment note** — This live server has no `DRIVE_FOLDER_ID` configured, so its "configured default folder" is `My Drive` root, not `{FOLDER_ID}` — confirmed by comparison: `create_spreadsheet` with no `folder_id` also lands in the same root (`<My Drive root>`). `create_shortcut`'s fallback is consistent with this established sibling pattern, so this is an environment/config difference, not a `create_shortcut` defect — the parenthetical `({FOLDER_ID} in this fixture setup)` only holds when the server's `DRIVE_FOLDER_ID` is actually set to the fixture folder. Cache-invalidation bullet already confirmed via TC-D206's `list_files` call, which showed the new shortcut with no manual `refresh_cache`. All three probe files trashed after the test.

**Result (2026-09-04) ✅ PASS**
create_shortcut(target in FOLDER_ID, no folder_id) → `{parent:"{DRIVE_FOLDER_ID}", ...}` = DRIVE_FOLDER_ID (Shared Drive root) = the server's actual configured default folder. TC parenthetical "({FOLDER_ID} in this fixture setup)" is stale post-#680/#305 — behavior is correct and consistent with create_folder/create_spreadsheet (TC-D58/D59). Shortcut is in the root, not FOLDER_ID.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Parent is DRIVE_FOLDER_ID; the "({FOLDER_ID})" parenthetical is stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Warmed `list_files(<shared root>, shortcut mime)` = []; `create_shortcut('QA-Shortcut-Default', no folder)` → parent = mcp-gee-sweet-shared root (DRIVE_FOLDER_ID). The next listing of the same query (no refresh) showed QA-Shortcut-Default with `application/vnd.google-apps.shortcut`, so the parent's cache was invalidated. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — Warmed `list_files(<shared root>, shortcut mime)` = []; `create_shortcut('QA-Shortcut-Default', no folder)` → parent = Shared Drive root (DRIVE_FOLDER_ID). The next identical listing (no refresh) showed QA-Shortcut-Default with `application/vnd.google-apps.shortcut`. Trashed.

---

### TC-D209: Non-existent target file ID

**Prompt**
> "Create a shortcut named 'QA-Shortcut-Bad' pointing to file ID 'invalidid123xyz' in folder {FOLDER_ID}"

**Checks**
- API error propagates cleanly — not a server crash
- Error message identifies the bad target file ID
- No shortcut left behind in `{FOLDER_ID}`

**Result (2026-07-22) ✅** — Returned `HttpError 404: "File not found: invalidid123xyz."` — propagates cleanly, no crash, names the bad ID. Follow-up `list_files(folder_id={FOLDER_ID}, mime_type="application/vnd.google-apps.shortcut")` returned an empty list — no shortcut left behind.

**Result (2026-09-04) ✅ PASS**
create_shortcut(target='invalidid123xyz', folder=FOLDER_ID, name='QA-Shortcut-Bad') → HttpError 404 "File not found: invalidid123xyz." propagates cleanly, names the bad ID, no crash. list_files(FOLDER_ID, mime_type=shortcut) shows no 'QA-Shortcut-Bad' — nothing left behind.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
create_shortcut cases matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — run with the run folder as destination: HttpError 404 "File not found: invalidid123xyz." surfaced cleanly; `list_files(run folder, mime=shortcut)` → `[]`, nothing left behind.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — run folder as destination: HttpError 404 "File not found: invalidid123xyz." surfaced cleanly; `list_files(run folder, mime=shortcut)` → `[]`.

---

### TC-D301: A Drive write cancelled while in flight still lands, and the folder listing is invalidated on the cancel and again once it lands (#1030) ⚠️ requires-oauth ⚠️ destructive ⚠️ local-filesystem

**Background:** No MCP client can cancel a tool call at a chosen point, so `scripts/qa_cancel_inflight_write.py` runs the checkout's own tool against the real APIs and cancels it while its first write request is held on its worker thread. The thread can't be stopped, so the write lands after the cancellation. The script prints every folder-cache invalidation as `folder cache marked dirty for <id>` or `folder cache: every folder marked dirty`, each with `(write landed: yes|no)`, then waits for the held write to finish. Run it from the checkout under test with that checkout's OAuth token (`TOKEN_PATH`).

**Setup:**
1. `create_folder(name="TC-D301", parent_folder_id={FOLDER_ID})`. Record `folderId` as `{SCRATCH}`.
2. `create_doc(title="TC-D301 doc", folder_id={SCRATCH})`. Record `docId` as `{FILE_ID}`.
3. A local directory `<dir>` holding one file, `a.txt`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps**
1. `uv run python scripts/qa_cancel_inflight_write.py create_folder --folder-id {SCRATCH}`
2. `uv run python scripts/qa_cancel_inflight_write.py rename_file --file-id {FILE_ID}`
3. `list_files(folder_id={SCRATCH})`. Record the `TC-D1030 folder` entry's ID as `{SUB}`.
4. `uv run python scripts/qa_cancel_inflight_write.py move_file --file-id {FILE_ID} --folder-id {SUB}`
5. `uv run python scripts/qa_cancel_inflight_write.py sync_folder --folder-id {SUB} --local-path <dir>`

**Checks**
- Every step prints `cancelled <tool> while its write was in flight; the tool returned nothing` and ends with `writes sent: 1; landed: 1`
- Step 1 prints `folder cache marked dirty for {SCRATCH} (write landed: no)`, then the same line with `(write landed: yes)`. Before #1030, neither line was printed
- Step 2 prints `folder cache: every folder marked dirty (write landed: no)`, then the same with `(write landed: yes)`. A rename's folder comes only from its response, which a cancelled call never reads
- Step 4 prints a `(write landed: no)` line for both `{SCRATCH}` and `{SUB}`, then a `(write landed: yes)` line for both
- Step 5 prints `folder cache marked dirty for {SUB} (write landed: no)`, then `(write landed: yes)`
- After `refresh_cache(folder_id={SCRATCH})` and `refresh_cache(folder_id={SUB})`: `list_files(folder_id={SCRATCH})` shows `TC-D1030 folder` and no `TC-D301 doc`; `list_files(folder_id={SUB})` shows `TC-D1030 renamed` and `a.txt` (every cancelled write landed). Drive's `in parents` index can lag the move by a few seconds, so if `{SCRATCH}` still lists `TC-D1030 renamed`, check that `get_file_metadata(file_id={FILE_ID})` shows `{SUB}` as its only parent, then refresh and list again
- If a step shows only `(write landed: yes)` lines, the write finished before the cancel reached the tool; re-run that step

**Cleanup:** trash `{SCRATCH}`.

**Result (2026-10-26) ✅ PASS — PR #1264 QA round 1 (Kit) @ 46b3ba07**
Ran the script from the `kit` checkout with its own `TOKEN_PATH`, against a scratch folder on the Shared Drive. Every step printed the expected `(write landed: no)` line(s), then `cancelled <tool> …`, then the matching `(write landed: yes)` line(s), and ended `writes sent: 1; landed: 1`. Step 2 printed `folder cache: every folder marked dirty` both times. Step 4 printed lines for both `{SCRATCH}` and `{SUB}`. Final listings: `{SUB}` held `a.txt` and `TC-D1030 renamed`, and `{SCRATCH}` held only `TC-D1030 folder`. Note: the first `list_files({SCRATCH})` right after `refresh_cache` still showed the moved doc, though `get_file_metadata` already reported `{SUB}` as its only parent. A second refresh-and-list a few seconds later was correct. That points to lag in Drive's `in parents` index, not to the cache, so if the doc still shows up, wait a few seconds and list again.

**Result (2026-10-27) ✅ PASS — PR #1264 QA round 2 (Kit) @ 0ca267f3**
Re-ran all five steps on a fresh scratch folder from the `kit` checkout at the fix commit. Every step printed the same lines as round 1: step 2 printed `every folder marked dirty` on both sides (the cancelled rename gets no response), and step 4 printed lines for both folders. The final listings were correct once Drive's index caught up; the same `in parents` lag appeared after the move and cleared on the next refresh-and-list. Extra round-2 checks in a fresh interpreter, against the real API with mocked caches: `rename_file` on a nonexistent ID raised `HttpError` (404) and marked nothing, and `mark_all_dirty` wasn't called. A successful `rename_file` marked only the parent named in its response, again without `mark_all_dirty`.

**Result (2026-10-27) ✅ PASS — PR #1264 QA round 3 (Kit) @ 51bc64f1**
After the `develop` merge (1cdde06b, which brought in #1261's paged `transfer.py` listings), I re-ran steps 1 and 5 on a fresh scratch folder from the `kit` checkout, since those are the steps the merged `transfer.py` code runs. Both printed `(write landed: no)` and then `(write landed: yes)` for `{SCRATCH}`, and ended `writes sent: 1; landed: 1`. I didn't re-run steps 2–4: the merge doesn't touch `files.py`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Setup on ash: {SCRATCH} = folder TC-D301 in the run folder, {FILE_ID} = 'TC-D301 doc', local dir with a.txt in shard scratch. Script run from Aziz's worktree (f98c67b7) with that worktree's own OAuth token. Each step printed `cancelled <tool> while its write was in flight; the tool returned nothing` and `writes sent: 1; landed: 1`. Steps 1 and 5: `marked dirty for <folder> (write landed: no)` then `(… yes)`. Step 2: `every folder marked dirty` no/yes. Step 4: no/yes lines for both {SCRATCH} and {SUB}. After refresh_cache on both: {SCRATCH} = [TC-D1030 folder] only; {SUB} = [a.txt, TC-D1030 renamed]. No `in parents` lag seen this time.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — {SCRATCH} = TC-D301 in the run folder, {FILE_ID} = 'TC-D301 doc', local dir with a.txt in shard scratch; script run from Aziz's worktree (c106f956) with its own OAuth token. Every step printed `cancelled <tool> while its write was in flight; the tool returned nothing` and `writes sent: 1; landed: 1`. Steps 1/5: `marked dirty for <folder> (write landed: no)` then `(… yes)`. Step 2: `every folder marked dirty` no/yes. Step 4: no/yes lines for both {SCRATCH} and {SUB}. After refresh_cache on both: {SCRATCH} = [TC-D1030 folder]; {SUB} = [a.txt, TC-D1030 renamed]. No `in parents` lag seen.

---
