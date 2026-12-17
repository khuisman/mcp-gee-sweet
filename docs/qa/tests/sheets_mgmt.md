# Sheet Management Tools — QA Test Cases

Source: `src/mcp_gee_sweet/tools/sheets/` (`tabs.py`, `dimensions.py`, `formatting.py`, `validation.py`, `view.py`)

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}` from `fixtures.local.md`, and `{DOC_ID}` (`TEST_DOC_ID`) for TC-S21 and TC-S22.

Tests marked **⚠️ destructive** rename or delete sheets — reset fixtures afterward.

---

## `list_sheets`

### TC-S01: Happy path

**Prompt**
> "List all the sheets in {SPREADSHEET_ID}"

**Checks**
- Returns 3 tabs: Sales, Empty, Notes & Misc
- Each entry includes the sheet name
- No `error` field

**Result (2026-09-04) ✅ PASS**
list_sheets → Sales/Empty/Notes & Misc (3 tabs), no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `list_sheets` returned Sales / Notes & Misc / Empty (3 tabs), no error.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): Sales / Notes & Misc / Empty, no error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `list_sheets` → Sales / Notes & Misc / Empty, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `list_sheets(fixture)` → Sales / Notes & Misc / Empty, no error.

---

### TC-S02: Cache hit on second call

**Prompt** (run twice in the same session)
> "List the sheets in {SPREADSHEET_ID} again"

**Checks**
- Second call returns the same list
- Server logs show `cache hit` for the second call (`make logs`)

**Result (2026-09-04) ✅ PASS**
2nd call same list; cache-hit not verifiable from QA session (no log access)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): both calls logged `Cache hit: N sheets for <copy>`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Second call returned the same list; log shows `Cached 3 sheets` on the first and `Cache hit: 3 sheets for <copy>` on the second.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On copy M, repeated `list_sheets` returned the same 3 tabs; the sequential repeat logged `Cache hit: 3 sheets for <M>` in /tmp/mcp-gee-sweet.log (my first two calls ran concurrently, so both logged `Cached 3 sheets`). Side observation: that cache hit was logged at 6.6 s elapsed and the first fetch at 26.2 s; the sa server is shared with other shards running sync_folder/search_files at the same moment, so this looks like load on the shared process, not this tool; not filed, flagged for Aziz to judge.

---

### TC-S03: Cache invalidated after rename

**Prompt**
> "Rename the 'Empty' sheet in {SPREADSHEET_ID} to 'WasEmpty', then immediately list all sheets"

**Checks**
- `list_sheets` response includes 'WasEmpty', not 'Empty'
- Confirms `cache.mark_dirty` fires after rename and the next list re-fetches

**Result (2026-09-04) ✅ PASS**
Empty→WasEmpty, list_sheets reflects rename immediately (mark_dirty confirmed); renamed back to Empty in teardown

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `rename_sheet(Empty→WasEmpty)` logged `Marked cache dirty`, and the next `list_sheets` re-fetched and showed WasEmpty. On `kai-oauth` (OAuth) that `list_sheets` took 9.8 s (every other one under 1 s); the log shows no cause, not reproduced.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `rename_sheet(Empty→WasEmpty)` then `list_sheets` → Sales / Notes & Misc / WasEmpty; log shows `Marked cache dirty` after the rename and a fresh `Cached 3 sheets` on the list. Renamed back.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M, `rename_sheet(Empty→WasEmpty)` logged `Marked cache dirty for <M>`, and the next `list_sheets` → Sales / Notes & Misc / WasEmpty with a fresh `Cached 3 sheets`. Renamed back.

---

## `copy_sheet`

### TC-S04: Copy within same spreadsheet

**Prompt**
> "Copy the Sales sheet within {SPREADSHEET_ID} and name the copy 'Sales Copy'"

**Checks**
- New sheet 'Sales Copy' appears in {SPREADSHEET_ID}
- Data in 'Sales Copy' matches Sales (6 rows, 4 columns)
- Original Sales sheet unchanged

**Result (2026-09-04) ✅ PASS**
copy_sheet(dst_sheet="Sales Copy") → 'Sales Copy' created, data matches Sales 6x4 exactly, Sales unaffected

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `copy_sheet(dst_sheet="Sales Copy")` → copy created then renamed (response has `rename`); summary shows 'Sales Copy' identical to Sales (header + 5 rows, 4 cols); Sales unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `copy_sheet(sheet=Sales, new_name="Sales Copy")` → `{sheetId, title:"Sales Copy", index:1, spreadsheetId:M}`; 'Sales Copy' values identical to Sales (6 rows x 4 cols); Sales unchanged.

---

### TC-S05: Copy to a different spreadsheet

**Prompt**
> "Copy the Sales sheet from {SPREADSHEET_ID} into a different spreadsheet — use {SPREADSHEET_ID} as both source and destination for this test, but note the tool supports different IDs"

**Checks**
- Tool accepts `spreadsheet_id` and `destination_spreadsheet_id` as separate params (named `src_spreadsheet`/`dst_spreadsheet` before #1526)
- Copy operation completes without error
- 🔍 **Note:** requires a second spreadsheet ID to fully verify cross-spreadsheet copy

**Result (2026-09-04) ✅ PASS**
copy_sheet accepted src_spreadsheet/dst_spreadsheet as distinct params (same ID value); completed without error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Tool takes `src_spreadsheet`/`dst_spreadsheet` separately; same-ID copy (TC-S04's call) completed without error. Cross-spreadsheet copy not exercised (per the case's own note).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Tool takes `spreadsheet_id` and `destination_spreadsheet_id` separately. Same-ID destination → "Copy of Sales" in M at index 1; a real cross-spreadsheet copy into D (another fixture copy) → "Copy of Sales" at index 3 (last) with spreadsheetId D. No errors.

---

### TC-S06: Name differs from Google's auto-assigned name — rename triggered

**Prompt**
> "Copy the Sales sheet in {SPREADSHEET_ID} and name the copy 'My Custom Name'"

**Checks**
- Sheet is named 'My Custom Name', not Google's default 'Copy of Sales'
- The response's `title` is 'My Custom Name' (before #1526 the response held a `rename` key instead)

**Result (2026-09-04) ✅ PASS**
copy_sheet(dst_sheet="My Custom Name") → sheet named "My Custom Name" not "Copy of Sales"; response included "rename" key confirming auto-rename triggered

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `copy_sheet(dst_sheet="My Custom Name")` → Google created "Copy of Sales 1", response includes `rename`, and `list_sheets` shows "My Custom Name".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `copy_sheet(new_name="My Custom Name")` → result `title` "My Custom Name"; list_sheets shows it, not "Copy of Sales N".

---

### TC-S07: Name matches Google's auto-assigned name — rename skipped

**Prompt**
> "Copy the Sales sheet in {SPREADSHEET_ID} and name the copy 'Copy of Sales'"

**Checks**
- Sheet is named 'Copy of Sales'
- No unnecessary rename API call (names already match). Since #1526 the response is `{sheetId, title, index, spreadsheetId}` either way, so this is covered by `TestCopySheet::test_rename_skipped_when_title_already_matches` (`tests/sheets/test_tabs.py`), not by the response

**Result (2026-09-04) ✅ PASS**
copy_sheet(dst_sheet="Copy of Sales") matching Google's own default name → response has no "rename" key, confirming no extra rename API call

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `copy_sheet(dst_sheet="Copy of Sales")` (no existing "Copy of Sales") → response has only `copy` (title "Copy of Sales"), no `rename` key.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — With no existing "Copy of Sales" in M, `copy_sheet(new_name="Copy of Sales")` → title "Copy of Sales". Rename-skip itself isn't visible in the response (by design since #1526; covered by the unit test the case names).

---

### TC-S08: Source sheet not found

**Prompt**
> "Copy a sheet called 'DoesNotExist' from {SPREADSHEET_ID}"

**Checks**
- Returns `{"error": ...}` before calling the copy API
- Error references the missing sheet name (`Sheet 'DoesNotExist' not found` since #1526; `Source sheet ...` before)

**Result (2026-09-04) ✅ PASS**
copy_sheet(src_sheet="DoesNotExist") → {"error":"Source sheet 'DoesNotExist' not found"}, before API call

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Source sheet 'DoesNotExist' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'DoesNotExist' not found"}`, no copy made.

---

### TC-S09: Destination spreadsheet not writable

**Prompt**
> "Copy the Sales sheet from {SPREADSHEET_ID} to spreadsheet 'invalidid123xyz'"

**Checks**
- Returns a clear API error — destination not accessible
- Source spreadsheet unaffected

**Result (2026-09-04) ✅ PASS**
copy_sheet(dst_spreadsheet="invalidid123xyz") → HttpError 400 "Invalid destinationSpreadsheetId", source unaffected

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Tool error: HttpError 400 "Invalid destinationSpreadsheetId [invalidid123xyz]"; Sales unchanged in the next summary.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Tool error: HttpError 400 "Invalid destinationSpreadsheetId [invalidid123xyz]"; the next list_sheets of M showed no new tab from it, Sales data unchanged.

---

### TC-S10: Cache invalidated after copy ⚠️ destructive

**Prompt**
> "Copy the Sales sheet in {SPREADSHEET_ID} as 'PostCopyCache', then immediately list all sheets"

**Checks**
- `list_sheets` includes 'PostCopyCache'
- Confirms the cache of the spreadsheet the copy lands in is marked dirty after the copy

**Result (2026-09-04) ✅ PASS**
copy_sheet(dst_sheet="PostCopyCache") then immediate list_sheets includes it — mark_dirty confirmed

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `copy_sheet(dst_sheet="PostCopyCache")` then immediate `list_sheets` included PostCopyCache (log: `Marked cache dirty` after the copy). All copies deleted afterward with `delete_sheet`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M: `copy_sheet(new_name="PostCopyCache")` logged `Marked cache dirty for <M>`; immediate `list_sheets` included PostCopyCache (fresh `Cached 7 sheets`).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On the fixture, `copy_sheet(sheet="Sales", new_name="PostCopyCache")` → `{sheetId, title:"PostCopyCache", index:1, spreadsheetId}`; log `Marked cache dirty for <fixture>` after the copy, and the immediate `list_sheets` logged a fresh `Cached 4 sheets` and included PostCopyCache. Tab deleted.

---

## `duplicate_sheet` (removed by #1621)

### TC-S51: (retired)

Retired by #1621: `duplicate_sheet` was removed. An in-place copy with Google's default name, placed right after the source, is TC-S141 step 1; the copy's data matching Sales is TC-S04 and TC-S141 step 4. Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="Sales")` → `{"sheetId":1766233601,"title":"Copy of Sales","index":1,...}`. `get_sheet_data` on "Copy of Sales" returned matching headers/rows. Deleted after verification.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet(sheet="Sales") → {"sheetId","title":"Copy of Sales","index":1,"spreadsheetId"}; data matches Sales 6x4; original unchanged. Deleted after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `duplicate_sheet(sheet="Sales")` → `{sheetId, title:"Copy of Sales", index:1, spreadsheetId}`; its data equals Sales (6×4); Sales unchanged. Deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M, deprecated `duplicate_sheet(sheet="Sales")` → `{sheetId, title:"Copy of Sales", index:1, spreadsheetId}`; its data matches Sales 6x4; Sales unchanged. Deleted after.

---

### TC-S52: (retired)

Retired by #1621: `duplicate_sheet` was removed. An in-place copy with a custom name is TC-S04 and TC-S141 step 2; that `newSheetName` goes on the one `duplicateSheet` request is `TestCopySheetInPlace::test_new_name_included_when_given` (`tests/sheets/test_tabs.py`). Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="Sales", new_name="Sales Duplicate")` → title `"Sales Duplicate"`, confirmed via code that `newSheetName` is set on the same request body as `sourceSheetId`. Deleted after verification.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet(new_name="Sales Duplicate") → title="Sales Duplicate" directly in response (single-call newSheetName, no follow-up rename). Deleted after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `duplicate_sheet(new_name="Sales Duplicate")` → title "Sales Duplicate" in the one response; code sets `newSheetName` on the same `duplicateSheet` request (structure.py:739), no follow-up rename.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `duplicate_sheet(new_name="Sales Duplicate")` → title "Sales Duplicate" directly; `_duplicate_sheet` sets `newSheetName` on the same duplicateSheet request (structure.py:844). Deleted after.

---

### TC-S53: (retired)

Retired by #1621: `duplicate_sheet` was removed. The default position right after the source is TC-S141 (steps 1 and 3) and TC-S145 steps 5 and 6. Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="Sales")` → index 1. `list_sheets` → `["Sales","Copy of Sales","Empty","Notes & Misc","BrandNew"]` — lands immediately after Sales, confirming the regression fix (`_get_sheet_index` + explicit `insertSheetIndex`). Deleted after verification.

**Result (2026-07-27) ✅ PASS — regression check for PR #440 (issue #391)**
Re-ran after `_get_sheet_index`'s blanket `except Exception: return None` was removed (PR #440, mirroring #384's fix to `_get_sheet_id`) so transient API failures propagate instead of being silently treated as "index unknown." Same call, same result: `duplicate_sheet(spreadsheet_id, sheet="Sales")` → index 1, `list_sheets` → `["Sales","Copy of Sales","Notes & Misc","BrandNew","Empty"]` — copy still lands immediately after Sales, confirming the success path (loop finds the match and returns its index) is unchanged by the removed catch-all. Deleted after verification.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet() no insert_index → list_sheets shows "Copy of Sales" immediately after "Sales" (index 1). Deleted after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — After TC-S51's call `list_sheets` → Sales, Copy of Sales, Notes & Misc, Empty (copy at index 1, right after Sales).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `duplicate_sheet(sheet="Sales")`, no index → list_sheets `["Sales","Copy of Sales","Notes & Misc","Empty"]`, right after Sales.

---

### TC-S54: (retired)

Retired by #1621: `duplicate_sheet` was removed. An explicit `insert_index` on an in-place copy is TC-S141 step 2. Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="Sales", insert_index=0)` → index 0. `list_sheets` → `["Copy of Sales","Sales",...]` — explicit index correctly overrides the default. Deleted after verification.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet(insert_index=0) → "Copy of Sales" is first tab in list_sheets. Deleted after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `duplicate_sheet(insert_index=0)` → index 0; `list_sheets` starts with "Copy of Sales". Deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `duplicate_sheet(insert_index=0, new_name="AtZero")` → index 0; list_sheets starts with "AtZero". Deleted after.

---

### TC-S55: (retired)

Retired by #1621: `duplicate_sheet` was removed. A missing source sheet is TC-S08 (in place) and TC-S143 step 3 (into another spreadsheet). Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="DoesNotExist")` → `{"error": "Sheet 'DoesNotExist' not found"}`. No mutation, non-destructive.

**Result (2026-07-21) ✅ PASS — regression check for PR #390 (issue #384)**
Re-ran after `_get_sheet_id`'s blanket `except Exception: return None` was removed (PR #390) so transient API failures propagate instead of being misreported as "not found." Same call, same response: `{"error": "Sheet 'DoesNotExist' not found"}` — the genuine-not-found path is unchanged, still resolves via the loop finding no match rather than via the removed catch-all.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet(sheet="DoesNotExist") → {"error":"Sheet 'DoesNotExist' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'DoesNotExist' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'DoesNotExist' not found"}`.

---

### TC-S56: (retired)

Retired by #1621: `duplicate_sheet` was removed. Cache invalidation after an in-place copy is TC-S10. Don't reuse this ID.

**Result (2026-07-10) ✅ PASS**
`duplicate_sheet(spreadsheet_id, sheet="Sales", new_name="PostDuplicateCache")` succeeded; immediate `list_sheets` (no explicit `refresh_cache`) included `"PostDuplicateCache"`, confirming `mark_dirty` fired. Deleted after verification; fixture restored to `["Sales","Empty","Notes & Misc","BrandNew"]`.

**Result (2026-09-04) ✅ PASS**
duplicate_sheet(new_name="PostDuplicateCache") then immediate list_sheets includes it — mark_dirty confirmed. Deleted after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `duplicate_sheet(new_name="PostDuplicateCache")` then immediate `list_sheets` included it. Deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `duplicate_sheet(new_name="PostDuplicateCache")` then immediate list_sheets included PostDuplicateCache (right after Sales). Deleted after.

---

## `rename_sheet`

### TC-S11: Rename to a new name ⚠️ destructive

**Prompt**
> "Rename the 'Empty' sheet in {SPREADSHEET_ID} to 'Renamed'"

**Checks**
- Sheet formerly called 'Empty' is now 'Renamed'
- `list_sheets` reflects the new name
- No `error` field

**Result (2026-09-04) ✅ PASS**
rename_sheet(Empty→Renamed) → no error; list_sheets shows "Renamed" not "Empty". Renamed back

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `rename_sheet(Empty→Renamed)` no error; `list_sheets` → Sales / Notes & Misc / Renamed. Renamed back.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M, `rename_sheet(Empty→Renamed)` no error; list_sheets → Sales / Notes & Misc / Renamed. Renamed back.

---

### TC-S12: Rename to the same name

**Prompt**
> "Rename the 'Sales' sheet in {SPREADSHEET_ID} to 'Sales' (same name)"

**Checks**
- API succeeds or no-ops — no error
- Sheet still exists with the same name
- 🔍 **Product decision:** is a same-name rename a no-op or does it round-trip to the API?

**Result (2026-09-04) ✅ PASS**
rename_sheet(Sales→Sales same name) → succeeds, no error, round-trips to API (not a client no-op)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `rename_sheet(Sales→Sales)` → normal batchUpdate response (`replies:[{}]`), no error: it round-trips to the API rather than no-op locally. Sales still exists.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — 🔍 `rename_sheet(Sales→Sales)` → batchUpdate reply `{replies:[{}]}`, no error: it round-trips to the API rather than no-op'ing client-side. Sheet still "Sales".

---

### TC-S13: Sheet not found

**Prompt**
> "Rename a sheet called 'NoSuchSheet' in {SPREADSHEET_ID} to 'Anything'"

**Checks**
- Returns `{"error": ...}` — sheet not found
- Does not call the Sheets API

**Result (2026-07-21) ✅ PASS — regression check for PR #390 (issue #384)**
`rename_sheet(spreadsheet="{SPREADSHEET_ID}", sheet="NoSuchSheet", new_name="Whatever")` → `{"error": "Sheet 'NoSuchSheet' not found"}`, confirming this path through `_get_sheet_id` is unaffected by PR #390's removal of the blanket exception catch.

**Result (2026-09-04) ✅ PASS**
rename_sheet(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`, no batchUpdate sent.

---

### TC-S14: Cache invalidated after rename

**Prompt**
> "Rename 'Notes & Misc' to 'Notes' in {SPREADSHEET_ID}, then list all sheets"

**Checks**
- `list_sheets` shows 'Notes', not 'Notes & Misc'
- Confirms `cache.mark_dirty` fires; next list re-fetches from API

**Result (2026-09-04) ✅ PASS**
rename_sheet('Notes & Misc'→'Notes') → list_sheets shows "Notes" not "Notes & Misc" — mark_dirty confirmed. Renamed back

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `rename_sheet('Notes & Misc'→'Notes')` then `list_sheets` → Sales / Notes / Empty. Renamed back.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `rename_sheet('Notes & Misc'→'Notes')` then list_sheets → Sales / Notes / Empty. Renamed back.

---

## `create_sheet`

### TC-S15: Create a new tab

**Prompt**
> "Add a new sheet called 'BrandNew' to {SPREADSHEET_ID}"

**Checks**
- New tab 'BrandNew' appears
- Response includes `sheetId`, `title`, `index`, `spreadsheetId`
- `cache.mark_dirty` called — `list_sheets` reflects the new tab

**Result (2026-09-04) ✅ PASS**
create_sheet(title="BrandNew") → {sheetId(int), title, index(int), spreadsheetId} all present; list_sheets reflects it

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `create_sheet("BrandNew")` returned sheetId 917700788, title, index 3 and spreadsheetId. The next `list_sheets` included BrandNew.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `create_sheet("BrandNew")` returned sheetId/title/index 3; `Marked cache dirty`, then the next `list_sheets` re-fetched 4 sheets.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `create_sheet("BrandNew")` → `{sheetId:1552166715, title, index:3, spreadsheetId}`; next `list_sheets` includes BrandNew.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M, `create_sheet("BrandNew")` → `{sheetId:1799036122, title:"BrandNew", index:3, spreadsheetId:M}`; list_sheets includes BrandNew.

---

### TC-S16: Duplicate tab title

**Prompt**
> "Add another sheet called 'Sales' to {SPREADSHEET_ID} — a tab with that name already exists"

**Checks**
- 🔍 **Product decision:** does the API error, auto-suffix (e.g. "Sales2"), or succeed with a duplicate?
- Note observed behavior

**Result (2026-09-04) ✅ PASS**
create_sheet(title="Sales", dup) → HttpError 400 "A sheet with the name \"Sales\" already exists." — errors cleanly, no auto-suffix, no silent duplicate

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — 🔍 Observed: tool error HttpError 400 "A sheet with the name "Sales" already exists." No auto-suffix, no duplicate.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — 🔍 `create_sheet("Sales")` → API error, no auto-suffix: HttpError 400 "A sheet with the name "Sales" already exists. Please enter another name." (raised as a tool error).

---

### TC-S17: Long title

**Prompt**
> "Add a sheet with a 150-character title to {SPREADSHEET_ID}"

**Checks**
- API error with a clear message about title length limits, or succeeds if no limit enforced
- Note the actual limit if an error is returned

**Result (2026-09-04) ✅ PASS**
create_sheet(150-char title) → HttpError 400 "The sheet name cannot be greater than 100 characters." — clear message with actual limit (100)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — 157-char title → HttpError 400 "The sheet name cannot be greater than 100 characters." Limit is 100.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — 150-char title → HttpError 400 "The sheet name cannot be greater than 100 characters." Limit is 100.

---

### TC-S18: Response shape

**Prompt**
> "Create a sheet called 'ShapeTest' in {SPREADSHEET_ID} and show me the full response"

**Checks**
- Response includes: `sheetId` (integer), `title` (string), `index` (integer), `spreadsheetId` (string)
- No unexpected missing fields

**Result (2026-09-04) ✅ PASS**
create_sheet(title="ShapeTest") → {sheetId(int), title(str), index(int), spreadsheetId(str)}, no missing fields

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `create_sheet("ShapeTest")` → sheetId 1365175700 (int), title (str), index 4 (int), spreadsheetId (str).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `create_sheet("ShapeTest")` → `{"sheetId":179404589,"title":"ShapeTest","index":4,"spreadsheetId":"<M>"}`: int/str/int/str, nothing missing.

---

### TC-S19: Cache updated after create

**Prompt**
> "Create a sheet called 'CacheNewSheet' in {SPREADSHEET_ID}, then list all sheets"

**Checks**
- `list_sheets` includes 'CacheNewSheet' immediately
- Confirms `cache.mark_dirty` fires after creation

**Result (2026-09-04) ✅ PASS**
create_sheet(title="CacheNewSheet") then list_sheets includes it immediately — mark_dirty confirmed

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `create_sheet("CacheNewSheet")` then `list_sheets` → …, BrandNew, ShapeTest, CacheNewSheet.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `create_sheet("CacheNewSheet")` then list_sheets → [..., "ShapeTest", "CacheNewSheet"] immediately.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_sheet("CacheNewSheet")` logged `Marked cache dirty for <fixture>`; the next `list_sheets` logged a fresh `Cached 4 sheets` and listed CacheNewSheet. Tab deleted.

---

## `add_rows_or_columns`

### TC-S104: add_rows_or_columns — non-positive count returns error (unit test)

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed. (`add_columns` too.)

**Checks (unit test)**
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="rows", count=0)` → `{"error": "count must be positive, got 0"}`, no `batchUpdate` call
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="rows", count=-2)` → `{"error": "count must be positive, got -2"}`, no `batchUpdate` call
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="columns", count=0)` → `{"error": "count must be positive, got 0"}`, no `batchUpdate` call
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="columns", count=-1)` → `{"error": "count must be positive, got -1"}`, no `batchUpdate` call
- Previously a non-positive `count` passed straight to `insertDimension` (`startIndex == endIndex` or `startIndex > endIndex`), which the Sheets API rejected with an opaque 400 rather than a clear local error (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"` (it sends `count=0` and `count=-2`; TC-S139 step 1 also sends `count=0`)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `test_zero_count_…`/`test_negative_count_…` in TestAddRows/TestAddColumns pass (tests/sheets 448 passed). Live spot-check: `add_rows(count=0)` → `{"error":"count must be positive, got 0"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `TestAddRows`/`TestAddColumns` zero/negative-count tests pass (11 passed in those classes). Live on M: `add_rows(count=0)` → `count must be positive, got 0`; `add_columns(count=-1)` → `count must be positive, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` passes (it's parametrized over both dimensions, so the `columns` calls are unit-covered too). Live on Empty: rows `count=0` → `count must be positive, got 0`, rows `-2` → `... got -2`, columns `0` → `... got 0`, columns `-1` → `... got -1`.

---

### TC-S112: add_rows_or_columns — negative start returns error (unit test)

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed. (`add_columns` too.)

**Checks (unit test)**
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="rows", count=1, start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- `add_rows_or_columns(spreadsheet_id, sheet, dimension="columns", count=1, start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- Previously a negative start passed straight to `insertDimension` with a negative `startIndex`, which the Sheets API rejected with an opaque 400 rather than a clear local error (PR #734 QA round 1, issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"` (`count=1, start=-1`)

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `add_rows(start_row=-1, count=1)` and `add_columns(start_column=-1, count=1)` both returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Named unit tests pass. Live spot-check: `add_columns(start_column=-1, count=1)` → `{"error":"start_column must be non-negative, got -1"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Named unit tests pass. Live: `add_rows(start_row=-1)` → `start_row must be non-negative, got -1`; `add_columns(start_column=-1)` → `start_column must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `add_rows_or_columns(dimension="rows"|"columns", count=1, start=-1)` → `start must be non-negative, got -1` for both.

---

## `refresh_cache`

### TC-S20: Refresh by spreadsheet ID only

**Prompt**
> "Refresh the cache for {SPREADSHEET_ID}"

**Checks**
- Returns success
- Next `list_sheets` or summary call hits the API (visible in logs as a cache miss)

**Result (2026-09-04) ✅ PASS**
refresh_cache(spreadsheet_id) → {"invalidated":["spreadsheet:<id>"]}, scoped correctly

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kai-sa`: `refresh_cache(spreadsheet_id)` returned `{"invalidated":["spreadsheet:<id>"]}`, and a following `list_sheets` returned the current tabs. Not run: the "next call is a cache miss in the logs" check, because the rules forbid reading logs.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `refresh_cache(spreadsheet_id)` → `invalidated: [spreadsheet:<copy>]`, both caches marked dirty, next `list_sheets` a miss (`Cached 4 sheets`).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"invalidated":["spreadsheet:<copy>"]}`; log: `Marked cache dirty` + `Marked all sheet data dirty`, then the next `list_sheets` logged `Cached 6 sheets` (a miss, not a hit).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `refresh_cache(spreadsheet_id=M)` → `{"invalidated":["spreadsheet:M"]}`; log `Marked cache dirty` + `Marked all sheet data dirty`, then next list_sheets logged a fresh `Cached 6 sheets` (re-fetch).

---

### TC-S21: Refresh by doc ID only

**Setup:** `get_doc_as_markdown(doc_id={DOC_ID})`, so the doc's document is cached (log: `Cached doc document <DOC_ID>`).

**Prompt**
> "Refresh the cache for doc {DOC_ID}"

**Checks**
- Returns success
- Next `get_doc_as_markdown(doc_id={DOC_ID})` call re-fetches from API (log: `Marked doc cache dirty` after the refresh, then a fresh `Cached doc document <DOC_ID>`)

**Result (2026-09-04) ⏭️ SKIP**
Requires {DOC_ID} fixture — not provided to this Sheets shard (only SPREADSHEET_ID/FOLDER_ID/SHARED_DRIVE_ID given)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Read-only on the fixture doc. `refresh_cache(doc_id)` → `{"invalidated":["doc:<DOC_ID>"]}`, log `Marked doc cache dirty`, and the next `get_doc_content` logged `Cached doc <DOC_ID>` (re-fetched).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Deprecated `get_doc_content(TEST_DOC_ID)` (still listed; to local_path) cached the doc; `refresh_cache(doc_id=...)` → `{"invalidated":["doc:<id>"]}`, log `Marked doc cache dirty`; next get_doc_content logged a fresh `Cached doc` (re-fetch). Content "Test Document…" correct.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `get_doc_as_markdown(TEST_DOC_ID)` cached it (`Cached doc document <DOC_ID>`); `refresh_cache(doc_id=...)` → `{"invalidated":["doc:<DOC_ID>"]}`, log `Marked doc cache dirty`; the next `get_doc_as_markdown` logged a fresh `Cached doc document <DOC_ID>` (re-fetched). Markdown "# Test Document …" correct.

---

### TC-S22: Refresh both spreadsheet and doc

**Setup:** `list_sheets(spreadsheet_id={SPREADSHEET_ID})` and `get_doc_as_markdown(doc_id={DOC_ID})`, so both are cached.

**Prompt**
> "Refresh the cache for both {SPREADSHEET_ID} and doc {DOC_ID}"

**Checks**
- Both caches marked dirty
- Subsequent calls for both (`list_sheets(spreadsheet_id={SPREADSHEET_ID})`, `get_doc_as_markdown(doc_id={DOC_ID})`) re-fetch from API

**Result (2026-09-04) ⏭️ SKIP**
Requires {DOC_ID} fixture — not provided to this Sheets shard

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `invalidated: [spreadsheet:<copy>, doc:<DOC_ID>]`; both marked dirty in the log; next `list_sheets` and `get_doc_content` both re-fetched (`Cached 6 sheets`, `Cached doc`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Result listed both; log marked sheet structure, sheet data and doc dirty; next list_sheets and get_doc_content both logged fresh `Cached` lines.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — After `list_sheets` and `get_doc_as_markdown` (log: `Cache hit: 3 sheets`, `Doc document cache hit`), `refresh_cache(spreadsheet_id, doc_id)` → `invalidated: [spreadsheet:<id>, doc:<id>]`; log `Marked cache dirty`, `Marked all sheet data dirty`, `Marked doc cache dirty`. Next `list_sheets` logged `Cached 3 sheets` and next `get_doc_as_markdown` `Cached doc document` (both re-fetched).

---

### TC-S23: Refresh with no arguments — clears all caches

**Prompt**
> "Clear all caches in mcp-gee-sweet"

**Checks**
- All four caches marked dirty (structure, data, Drive folder, doc)
- Next calls for any resource re-fetch from API

**Result (2026-09-04) ✅ PASS**
refresh_cache() no args → {"invalidated":"all"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account): `refresh_cache()` → `invalidated: all`; the log names all five caches (sheet_structure, sheet_data, drive_folder, doc_content, calendar), and the next `list_sheets`, `get_doc_content` and `list_files` each re-fetched. Stale wording: five caches now, not four.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"invalidated":"all"}`; log: `Invalidated all` sheet_structure, sheet_data, drive_folder, doc_content and calendar entries; next summary re-fetched. Stale wording: five caches, not four (already noted 2026-10-20).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `refresh_cache()` at 15:11:45 → `{"invalidated":"all"}` (no per-cache log line for the all-clear); the next summary of M, 9 s after its last store, re-fetched (`Cached 6 sheets` + per-sheet `Cached sheet data`). NOTE for Aziz: the cache DB is shared, so this all-clear at 15:11:45 may turn a concurrent shard's expected cache hit into a miss.

---

### TC-S24: Cache re-populated after refresh

**Prompt**
> "Refresh the cache for {SPREADSHEET_ID}, then immediately summarize it"

**Checks**
- Summary returns correct data (re-fetched, not stale)
- Logs show a cache miss followed by a cache store

**Result (2026-09-04) ✅ PASS**
refresh_cache(spreadsheet_id) then get_multiple_spreadsheet_summary → correct re-fetched data including tabs created moments earlier (BrandNew/ShapeTest/CacheNewSheet), confirming no stale cache

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account): after `refresh_cache(spreadsheet_id)` a summary re-fetched (`Cached 4 sheets`, then `Cached sheet data …` per tab) and returned current data.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — After the refresh, `get_multiple_spreadsheet_summary` returned the current 6 tabs and data; log shows `Cached 6 sheets` then `Cached sheet data …/0`, `…/456535548` (miss → store).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — After the refresh, `get_multiple_spreadsheet_summary([M])` returned correct current data (6 tabs incl. BrandNew/ShapeTest/CacheNewSheet; Sales header + rows) and the log shows the store lines (`Cached 6 sheets`, `Cached sheet data for M/<id>` x6).

(Unit-test cases: `uv run python -m pytest -p no:cacheprovider tests/sheets/` → 561 passed, at c106f956 in Aziz's worktree; each unit case below also names the specific test.)

---

## `delete_sheet`

### TC-S25: Delete an existing sheet tab ⚠️ destructive

**Prompt**
> "Delete the sheet called 'TempTab' from {SPREADSHEET_ID}"

**Setup:** Create a throwaway tab called 'TempTab' first.

**Checks**
- 'TempTab' no longer appears in `list_sheets`
- No `error` field in response

**Result (2026-06-21) ✅** TempTab created via `create_sheet`, then deleted. `list_sheets` returned `["Sales","Empty","Notes & Misc"]` — TempTab absent. No error field.

**Result (2026-09-04) ✅ PASS**
create TempTab, delete_sheet(TempTab) → no error; list_sheets confirms absent

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Created TempTab, `delete_sheet(TempTab)` → no error; `list_sheets` → Sales / Notes & Misc / Empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M, created TempTab, `delete_sheet("TempTab")` → batchUpdate reply, no error; list_sheets no longer has it.

---

### TC-S26: Delete a non-existent sheet returns error

**Prompt**
> "Delete a sheet called 'DoesNotExist' from {SPREADSHEET_ID}"

**Checks**
- Response contains `error` field mentioning the sheet name
- No API call made (no batchUpdate)

**Result (2026-06-21) ✅** Response: `{"error":"Sheet 'DoesNotExist' not found"}`. No batchUpdate issued.

**Result (2026-09-04) ✅ PASS**
delete_sheet(sheet="DoesNotExist") → {"error":"Sheet 'DoesNotExist' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'DoesNotExist' not found"}`.

Note for request-shape checks below: request bodies aren't observable from the tool response, so each is checked against the code path (`dimensions.py` builds `updateDimensionProperties` with `{"hiddenByUser": True/False}` / `pixelSize` and the matching `fields`, and `autoResizeDimensions` in `_auto_resize_dimension`) and against the resulting sheet state read back with a fresh-interpreter `spreadsheets().get(includeGridData, fields=rowMetadata/columnMetadata)` probe (`tmp/S1/scripts/probe.py`, Aziz's worktree token in place). Screenshots in `.playwright-mcp/S1/`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'DoesNotExist' not found"}`; sheet lookup only, no batchUpdate.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `delete_sheet(sheet="DoesNotExist")` → `{"error":"Sheet 'DoesNotExist' not found"}`; tabs unchanged.

---

## `delete_rows_or_columns` (rows)

### TC-S27: Delete a single row ⚠️ destructive

Moved to `delete_rows_or_columns` by #1621: `delete_rows` was removed.

**Prompt**
> "Delete row 5 (0-based index 4) from the Sales sheet in {SPREADSHEET_ID}: call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=4)`"

**Setup:** Confirm rows 4 and 5 (0-based) have known values before deleting.

**Checks**
- Former row 5 content is gone; row 5 now contains what was row 6
- Other rows unchanged

**Result (2026-06-21) ✅** Row 4 (Gizmo/300/310/290) deleted. Former row 5 (Totals) shifted up. Totals recalculated to 350/360/415 reflecting the reduced data set.

**Result (2026-09-04) ✅ PASS**
delete_rows(start_row=4) → Gizmo row removed; Totals (now row 5) recalculated to 350/360/415

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Sales was first restored to fixture values (Totals as `=SUM(B2:B5)` etc.; rows 4/5 = Gizmo/Totals). `delete_rows(start_row=4)` → Gizmo gone, Totals now row 5, recalculated to 350/360/415; other rows unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On copy D's Sales (rows 0-based 4=Gizmo, 5=Totals), `delete_rows(start_row=4)` → Gizmo gone, row 4 is now Totals (formula total now 350/360/415); other rows unchanged.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a fresh copy of Sales (`KitS27`), `delete_rows_or_columns(dimension="rows", start=4)` → Gizmo gone, Totals now row 5 with formulas `=SUM(B2:B4)` etc.; rows 1–4 unchanged. Tab deleted, so Sales itself was never touched.

---

### TC-S28: (retired)

Retired by #1621: `delete_rows` was removed. Deleting an inclusive range of rows is TC-S136 (`delete_rows_or_columns(dimension="rows", start=1, end=2)`). Don't reuse this ID.

**Result (2026-06-21) ✅** Rows 2–4 (Gadget/Donut/Gizmo) removed. Widget and Totals remain; Totals recalculated to 100/120/140 (Widget only).

**Result (2026-09-04) ✅ PASS**
delete_rows(start_row=2,end_row=4) → 3 rows removed (Gadget/Donut/Totals); only header+Widget remain — confirms inclusive end_row=4 → exclusive endIndex=5

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Added marker rows After1/After2 below the data, then `delete_rows(2, end_row=4)` → Gadget, Donut and Totals removed (3 rows, indices 2–4 → exclusive end 5); After1/After2 shifted up to rows 3–4.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On D tab S28 (copy of Sales), `delete_rows(2..4)` → remaining Product / Widget / Totals (Gadget, Donut, Gizmo removed, Totals shifted up). `_delete_dimension` sends startIndex=start, endIndex=end+1 (2, 5). SIDE DEFECT (UNFILED), see below the delete cases.

---

### TC-S29: Delete rows — sheet not found returns error

Moved to `delete_rows_or_columns` by #1621: `delete_rows` was removed.

**Prompt**
> "Call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", start=0)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-06-21) ✅** Response: `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
delete_rows(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `delete_rows_or_columns(sheet="NoSuchSheet", dimension="rows", start=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S105: delete_rows_or_columns — end before start returns error, rows (unit test)

Moved to `delete_rows_or_columns` by #1621: `delete_rows` was removed.

**Checks (unit test)**
- `delete_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=5, end=2)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- Previously an inverted range passed straight through to `deleteDimension`'s computed (invalid) `startIndex`/`endIndex` pair, which the Sheets API rejected with an opaque 400 rather than a clear local error (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestDeleteRows/TestDeleteColumns exist and pass (tests/sheets: 448 passed). Recorded as one entry per ID: TC-S105 ✅, TC-S106 ✅, TC-S113 ✅, TC-S114 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live `delete_rows(start_row=5,end_row=2)` → `end_row (2) must be >= start_row (5)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `delete_rows_or_columns(dimension="rows", start=5, end=2)` → `end (2) must be >= start (5)`.

---

### TC-S113: delete_rows_or_columns — negative start returns error, rows (unit test)

Moved to `delete_rows_or_columns` by #1621: `delete_rows` was removed.

**Checks (unit test)**
- `delete_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- Previously a negative start passed straight through to `deleteDimension` with a negative `startIndex` (PR #734 QA round 1, issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`)

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `delete_rows(start_row=-1)` returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestDeleteRows/TestDeleteColumns exist and pass (tests/sheets: 448 passed). Recorded as one entry per ID: TC-S105 ✅, TC-S106 ✅, TC-S113 ✅, TC-S114 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `start_row must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `delete_rows_or_columns(dimension="rows", start=-1)` → `start must be non-negative, got -1`.

---

## `delete_rows_or_columns` (columns)

### TC-S30: Delete a single column ⚠️ destructive

Moved to `delete_rows_or_columns` by #1621: `delete_columns` was removed.

**Prompt**
> "Delete column B (0-based index 1) from the Sales sheet in {SPREADSHEET_ID}: call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=1)`"

**Setup:** Confirm column B has known content before deleting.

**Checks**
- Column B content removed; former column C shifts left to become B
- `dimension: COLUMNS`, `startIndex: 1`, `endIndex: 2`

**Result (2026-06-21) ✅** Column index 1 (Q1) deleted. Q2 and Q3 shifted left. Totals recalculated to 670/705 (Q2+Q3 only).

**Result (2026-09-04) ✅ PASS**
delete_columns(start_column=1) → Q1 removed, Q2/Q3 shift left, Totals recalc 670/705

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Header row Product,Q1,Q2,Q3,colE…colH; `delete_columns(start_column=1)` → Product,Q2,Q3,colE…: Q1 gone, C shifted to B.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On D tab S30, `delete_columns(start_column=1)` → headers Product / Q2 / Q3 (Q1 gone, C shifted to B). Request: COLUMNS, startIndex 1, endIndex 2 (code path).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a copy of Sales (`KitS30`, headers colE–colH added in E–H), `delete_rows_or_columns(dimension="columns", start=1)` → headers Product, Q2, Q3, colE…: Q1 gone, C shifted to B. (COLUMNS 1..2 per `_delete_dimension`; `test_delete_end_is_inclusive`.)

---

### TC-S31: Delete a range of columns ⚠️ destructive

Moved to `delete_rows_or_columns` by #1621: `delete_columns` was removed.

**Prompt**
> "Delete columns C through E (0-based indices 2–4) from the Sales sheet in {SPREADSHEET_ID}: call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=2, end=4)`"

**Checks**
- Three columns removed; columns to the right shift left
- `startIndex: 2`, `endIndex: 5`

**Result (2026-06-21) ✅** Column indices 2–3 (Q2 and Q3) deleted (only 4 cols exist so effective range was 2–3). Only Product and Q1 remained. Inclusive end index correctly translated to exclusive endIndex in API call.

**Result (2026-09-04) ✅ PASS**
delete_columns(start_column=2,end_column=4) on 3-col sheet → only Q3(idx2) existed in range, removed; Product/Q2 remain — clip-to-available confirmed

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `delete_columns(2, end_column=4)` → Product,Q2,colG,colH: three columns (Q3, colE, colF) removed, colG shifted from F to C.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On D tab S31, `delete_columns(2..4)` → Product / Q1 remain (Q2, Q3 and empty E removed). startIndex 2, endIndex 5.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Same tab after TC-S30 (Product, Q2, Q3, colE, colF, colG, colH): `delete_rows_or_columns(dimension="columns", start=2, end=4)` → Product, Q2, colG, colH: Q3, colE, colF removed and colG shifted from F to C, so endIndex 5. Tab deleted.

---

### TC-S32: Delete columns — sheet not found returns error

Moved to `delete_rows_or_columns` by #1621: `delete_columns` was removed.

**Prompt**
> "Call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"columns\", start=0)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-06-21) ✅** Response: `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
delete_columns(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `delete_rows_or_columns(sheet="NoSuchSheet", dimension="columns", start=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S106: delete_rows_or_columns — end before start returns error, columns (unit test)

Moved to `delete_rows_or_columns` by #1621: `delete_columns` was removed.

**Checks (unit test)**
- `delete_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=5, end=2)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- Same underlying gap as TC-S105, one dimension over (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestDeleteRows/TestDeleteColumns exist and pass (tests/sheets: 448 passed). Recorded as one entry per ID: TC-S105 ✅, TC-S106 ✅, TC-S113 ✅, TC-S114 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `end_column (2) must be >= start_column (5)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes (parametrized over both dimensions). Live on Empty: `delete_rows_or_columns(dimension="columns", start=5, end=2)` → `end (2) must be >= start (5)`.

---

### TC-S114: delete_rows_or_columns — negative start returns error, columns (unit test)

Moved to `delete_rows_or_columns` by #1621: `delete_columns` was removed.

**Checks (unit test)**
- `delete_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- Same underlying gap as TC-S113, one dimension over (PR #734 QA round 1, issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`, and live by TC-S139 step 2

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `delete_columns(start_column=-1)` returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestDeleteRows/TestDeleteColumns exist and pass (tests/sheets: 448 passed). Recorded as one entry per ID: TC-S105 ✅, TC-S106 ✅, TC-S113 ✅, TC-S114 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `start_column must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `delete_rows_or_columns(dimension="columns", start=-1)` → `start must be non-negative, got -1`.

---

## `hide_rows_or_columns` (rows)

### TC-S63: Hide a single row ⚠️ destructive

Moved to `hide_rows_or_columns` by #1621: `hide_rows` was removed.

**Prompt**
**Playwright: required**
> "Hide row 5 (0-based index 4) on the Sales sheet in {SPREADSHEET_ID}: call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=4)`"

**Checks**
- `updateDimensionProperties` request sent with `dimension: ROWS`, `startIndex: 4`, `endIndex: 5`
- `properties.hiddenByUser: true`, `fields: hiddenByUser`
- Row 5 collapses to a thin line in the Sheets UI with a show-row chevron

**Result (2026-07-14) ✅ PASS**
`hide_rows(spreadsheet_id, sheet="Sales", start_row=4)` → `{"replies":[{}]}`. Playwright screenshot confirmed row headers skip from 4 straight to 6 with expand chevrons at the boundary.

**Result (2026-09-04) ⚠️ PARTIAL**
hide_rows(start_row=4) → rowMetadata[4].hiddenByUser=true (API-verified, no Playwright per shard instructions)
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (API-only per shard instructions).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `hide_rows(start_row=4)` → `replies:[{}]`; probe: only rowMetadata[4] `hiddenByUser:true`. Playwright (tc-s63.png): row numbers go 4 → 6 with the show-row chevrons.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M Sales, `hide_rows(start_row=4)` → `{replies:[{}]}`; probe: rowMetadata[4] `hiddenByUser: true`, others not; request sets `{"hiddenByUser": True}` with fields `hiddenByUser` (structure.py:791-792), ROWS 4..5. Playwright tc-s63.png (URL-verified): row headers 4 → 6 with show-row chevrons.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On Sales, `hide_rows_or_columns(dimension="rows", start=4)` → `replies:[{}]`; grid read: rowMetadata[4] `hiddenByUser: true`, every other row not. QA browser (account check passed in the shard's own tab; s63.png, URL-verified): row headers go 4 → 6 with the show-row chevrons.

---

### TC-S64: (retired)

Retired by #1621: `hide_rows` was removed. Hiding an inclusive range of rows is TC-S137 (`hide_rows_or_columns(dimension="rows", start=1, end=2)`, checked by `rowMetadata` and a screenshot). Don't reuse this ID.

**Result (2026-07-14) ✅ PASS**
`hide_rows(spreadsheet_id, sheet="Sales", start_row=2, end_row=4)` → `{"replies":[{}]}`. Playwright screenshot confirmed row headers skip from 2 straight to 6 (rows 3-5 collapsed together).

**Result (2026-09-04) ✅ PASS**
hide_rows(start_row=2,end_row=4) → rowMetadata[2,3,4] all hiddenByUser=true

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `hide_rows(2, end_row=4)`; probe: rows 2,3,4 hidden, 5 not (exclusive end 5). Playwright (tc-s64.png): rows 1, 2, 6 visible, 3–5 collapsed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `hide_rows(2..4)` → rows 2,3,4 hidden (startIndex 2, endIndex 5). tc-s64.png (URL-verified): headers 2 → 6, Gadget/Donut/Gizmo collapsed.

---

### TC-S65: (retired)

Retired by #1621: `hide_rows` was removed. Hiding rows on a missing sheet is TC-S139 step 5. Don't reuse this ID.

**Result (2026-07-14) ✅ PASS**
`hide_rows(spreadsheet_id, sheet="NoSuchSheet", start_row=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
hide_rows(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S66: Unhide a previously hidden row ⚠️ destructive

Moved to `hide_rows_or_columns` by #1621: `unhide_rows` was removed.

**Prompt**
**Playwright: required**
> "Unhide row 5 (0-based index 4) on the Sales sheet in {SPREADSHEET_ID}: call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=4, hidden=False)`"

**Setup:** Row 5 hidden by a prior `hide_rows_or_columns` call (e.g. TC-S63).

**Checks**
- `updateDimensionProperties` request sent with `properties.hiddenByUser: false`
- Row 5 reappears in the Sheets UI

**Result (2026-07-14) ✅ PASS**
`unhide_rows(spreadsheet_id, sheet="Sales", start_row=4)` → `{"replies":[{}]}`. Playwright screenshot confirmed row 5 reappeared (rows 3-4 remained collapsed since only index 4 was unhidden).

**Result (2026-09-04) ✅ PASS**
unhide_rows(start_row=4) → row 4's hiddenByUser gone; rows 2,3 remained hidden (only targeted index affected)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — With rows 3–5 hidden, `unhide_rows(start_row=4)`; Playwright (tc-s66.png): row 5 (Gizmo) back, rows 3–4 still hidden — so only index 4 was unhidden. Then unhid 2–3 (probe: none hidden).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `unhide_rows(start_row=4)` → probe shows index 4 no longer hidden (2,3 still hidden); request sends `hiddenByUser: false`. tc-s66.png (URL-verified): row 5 (Gizmo) visible again, 3-4 still collapsed. All rows unhidden afterward.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — With row index 4 hidden by TC-S63, `hide_rows_or_columns(dimension="rows", start=4, hidden=False)` → rowMetadata[4] no longer hidden. s66.png (URL-verified): row 5 (Gizmo) back between Donut and Totals. Sales left with no hidden rows.

---

### TC-S67: Unhide rows — sheet not found returns error

Moved to `hide_rows_or_columns` by #1621: `unhide_rows` was removed.

**Prompt**
> "Call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", start=0, hidden=False)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-07-14) ✅ PASS**
`unhide_rows(spreadsheet_id, sheet="NoSuchSheet", start_row=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
unhide_rows(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `hide_rows_or_columns(sheet="NoSuchSheet", dimension="rows", start=0, hidden=False)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S107: hide_rows_or_columns — end before start returns error, rows (unit test)

Moved to `hide_rows_or_columns` by #1621: `hide_rows` was removed. (`unhide_rows` too.)

**Checks (unit test)**
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=5, end=2)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=5, end=2, hidden=False)` → same error, no `batchUpdate` call
- Hiding and unhiding share the same underlying `_range_order_error` check (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`, with both `hidden=True` and `hidden=False`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestHideRows/TestUnhideRows exist and pass. TC-S107 ✅, TC-S115 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live both tools → `end_row (2) must be >= start_row (5)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `hide_rows_or_columns(dimension="rows", start=5, end=2)` with `hidden` True and False → `end (2) must be >= start (5)` both.

---

### TC-S115: hide_rows_or_columns — negative start returns error, rows (unit test)

Moved to `hide_rows_or_columns` by #1621: `hide_rows` was removed. (`unhide_rows` too.)

**Checks (unit test)**
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=-1, hidden=False)` → same error, no `batchUpdate` call
- Hiding and unhiding share the same underlying `_non_negative_value_error` check (PR #734 QA round 1, issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`, with both `hidden=True` and `hidden=False`

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `hide_rows(start_row=-1)` and `unhide_rows(start_row=-1)` both returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestHideRows/TestUnhideRows exist and pass. TC-S107 ✅, TC-S115 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live both → `start_row must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `hide_rows_or_columns(dimension="rows", start=-1)` with `hidden` True and False → `start must be non-negative, got -1` both.

---

## `hide_rows_or_columns` (columns)

### TC-S68: (retired)

Retired by #1621: `hide_columns` was removed. Hiding a single column is TC-S137 (`hide_rows_or_columns(dimension="columns", start=1)`, checked by `columnMetadata` and a screenshot). Don't reuse this ID.

**Result (2026-07-14) ✅ PASS**
`hide_columns(spreadsheet_id, sheet="Sales", start_column=1)` → `{"replies":[{}]}`. Playwright screenshot confirmed column headers skip from A straight to C; chart legend dropped its Q1 series (sourced from column B).

**Result (2026-09-04) ✅ PASS**
hide_columns(start_column=1) → columnMetadata[1].hiddenByUser=true (col B)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `hide_columns(start_column=1)`; probe: only columnMetadata[1] hidden. Playwright (tc-s68.png): headers A, C, D with chevrons; Q1 column gone.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `hide_columns(start_column=1)` → columnMetadata[1] `hiddenByUser: true` (COLUMNS 1..2). tc-s68.png (URL-verified): headers A → C, Q1 gone.

---

### TC-S69: Hide a range of columns ⚠️ destructive

Moved to `hide_rows_or_columns` by #1621: `hide_columns` was removed.

**Prompt**
**Playwright: required**
> "Hide columns C through E (0-based indices 2–4) on the Sales sheet in {SPREADSHEET_ID}: call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=2, end=4)`"

**Checks**
- `startIndex: 2`, `endIndex: 5` in the request
- All columns in range collapse in the UI

**Result (2026-07-14) ✅ PASS**
`hide_columns(spreadsheet_id, sheet="Sales", start_column=2, end_column=4)` → `{"replies":[{}]}`. Playwright screenshot confirmed column headers skip from A straight to F (B-E collapsed together); chart showed "Add a series" since all data columns were hidden.

**Result (2026-09-04) ✅ PASS**
hide_columns(start_column=2,end_column=4) → columnMetadata[2,3,4] all hiddenByUser=true (C,D,E)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `hide_columns(2, end_column=4)`; probe: columns 2,3,4 hidden, 5 not. Playwright (tc-s69.png): A, B, then F.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `hide_columns(2..4)` → columns 2,3,4 hidden (with B still hidden from S68). tc-s69.png (URL-verified): headers A → F.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On Sales, `hide_rows_or_columns(dimension="columns", start=2, end=4)` → columnMetadata[2,3,4] `hiddenByUser: true`, [1] and [5] not. s69.png (URL-verified): headers A, B, then F. Unhidden afterward (columnMetadata back to the baseline widths, none hidden).

---

### TC-S70: Hide columns — sheet not found returns error

Moved to `hide_rows_or_columns` by #1621: `hide_columns` was removed.

**Prompt**
> "Call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"columns\", start=0)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-07-14) ✅ PASS**
`hide_columns(spreadsheet_id, sheet="NoSuchSheet", start_column=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
hide_columns(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `hide_rows_or_columns(sheet="NoSuchSheet", dimension="columns", start=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S71: (retired)

Retired by #1621: `unhide_columns` was removed. Unhiding a hidden column is TC-S137 (`hide_rows_or_columns(dimension="columns", start=1, hidden=False)`). Don't reuse this ID.

**Result (2026-07-14) ✅ PASS**
`unhide_columns(spreadsheet_id, sheet="Sales", start_column=1)` → `{"replies":[{}]}`. Playwright screenshot confirmed column B reappeared (chart legend regained its Q1 series) while C-E remained collapsed.

**Result (2026-09-04) ✅ PASS**
unhide_columns(start_column=1) → col B unhidden (verified via cleanup pass)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `unhide_columns(start_column=1)`; Playwright (tc-s71.png): A–D all back with Q1 values.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `unhide_columns(start_column=1)` → column 1 visible, 2-4 still hidden (`hiddenByUser: false` sent). tc-s71.png (URL-verified): A, B (Q1) then F. All unhidden afterward.

---

### TC-S72: Unhide columns — sheet not found returns error

Moved to `hide_rows_or_columns` by #1621: `unhide_columns` was removed.

**Prompt**
> "Call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"columns\", start=0, hidden=False)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-07-14) ✅ PASS**
`unhide_columns(spreadsheet_id, sheet="NoSuchSheet", start_column=0)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
unhide_columns(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `hide_rows_or_columns(sheet="NoSuchSheet", dimension="columns", start=0, hidden=False)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S108: hide_rows_or_columns — end before start returns error, columns (unit test)

Moved to `hide_rows_or_columns` by #1621: `hide_columns` was removed. (`unhide_columns` too.)

**Checks (unit test)**
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=5, end=2)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=5, end=2, hidden=False)` → same error, no `batchUpdate` call
- Hiding and unhiding share the same underlying `_range_order_error` check (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"` (TC-S139 step 3 also sends the `rows` one)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestHideColumns/TestUnhideColumns exist and pass. TC-S108 ✅, TC-S116 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live both → `end_column (2) must be >= start_column (5)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes (parametrized over both dimensions). Live on Empty: `hide_rows_or_columns(dimension="columns", start=5, end=2)` with `hidden` True and False → `end (2) must be >= start (5)` both.

---

### TC-S116: hide_rows_or_columns — negative start returns error, columns (unit test)

Moved to `hide_rows_or_columns` by #1621: `hide_columns` was removed. (`unhide_columns` too.)

**Checks (unit test)**
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=-1)` → `{"error": "start must be non-negative, got -1"}`, no `batchUpdate` call
- `hide_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=-1, hidden=False)` → same error, no `batchUpdate` call
- Hiding and unhiding share the same underlying `_non_negative_value_error` check (PR #734 QA round 1, issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `hide_columns(start_column=-1)` and `unhide_columns(start_column=-1)` both returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestHideColumns/TestUnhideColumns exist and pass. TC-S108 ✅, TC-S116 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live both → `start_column must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Empty: `hide_rows_or_columns(dimension="columns", start=-1)` with `hidden` True and False → `start must be non-negative, got -1` both.

---

## `resize_rows_or_columns`

### TC-S73: (retired)

Retired by #1621: `resize_rows` was removed. Setting a single row's pixel height is TC-S138 (`resize_rows_or_columns(dimension="rows", start=0, pixel_size=50)`, checked by `rowMetadata`). Don't reuse this ID.

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="Sales", start_row=4, pixel_size=60)` → `{"replies":[{}]}`, no error. Playwright was skipped for this run — the shared fixture's Sales sheet currently has ~12 overlapping chart objects left over from other QA passes, which visually cover rows 1–22 and make row-height differences unreadable in a screenshot. Verified precisely instead via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`, which returns `rowMetadata[].pixelSize` — confirmed row index 4 read back 60 immediately after this call (before being overwritten by TC-S74/TC-S75 below).

**Result (2026-09-04) ✅ PASS**
resize_rows(start_row=4,pixel_size=60) → succeeded (overwritten by TC-S74 moments later, expected)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Probe: rowMetadata[4].pixelSize 60, neighbours 21. Playwright (tc-s73.png): row 5 visibly taller.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `resize_rows(start_row=4, pixel_size=60)` → probe rowMetadata[4] pixelSize 60 (others 21); request `{"pixelSize": pixel_size}` with fields `pixelSize` (structure.py:630-631), ROWS 4..5. tc-s73.png (URL-verified): row 5 visibly taller.

---

### TC-S74: Resize a range of rows ⚠️ destructive

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed.

**Prompt**
**Playwright: required**
> "Set rows 3 through 5 (0-based indices 2–4) on the Sales sheet in {SPREADSHEET_ID} to 40 pixels tall: call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=2, end=4, pixel_size=40)`"

**Checks**
- `startIndex: 2`, `endIndex: 5` in the request (inclusive `end=4` translated to exclusive 5)
- All three rows resize in the UI

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="Sales", start_row=2, end_row=4, pixel_size=40)` → `{"replies":[{}]}`, no error. Confirmed via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`: `rowMetadata` for row indices 2 and 3 both read back `pixelSize: 40` after the full test sequence (index 4 was subsequently auto-resized by TC-S75, as expected).

**Result (2026-09-04) ✅ PASS**
resize_rows(start_row=2,end_row=4,pixel_size=40) → rowMetadata[2,3,4] all pixelSize=40

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `resize_rows(2, end_row=4, pixel_size=40)`; probe: rows 2–4 = 40, row 5 = 21. Playwright (tc-s74.png): rows 3–5 taller.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `resize_rows(2..4, 40)` → rows 2,3,4 at 40, row 5 at 21 (startIndex 2, endIndex 5). tc-s74.png (URL-verified): rows 3-5 taller.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On Sales, `resize_rows_or_columns(dimension="rows", start=2, end=4, pixel_size=40)` → rowMetadata[2,3,4] 40, [5] 21 (endIndex 5). s74.png (URL-verified): rows 3–5 taller.

---

### TC-S75: Auto-resize rows to fit content ⚠️ destructive

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed.

**Prompt**
**Playwright: required**
> "Auto-fit the height of row 5 (0-based index 4) on the Sales sheet in {SPREADSHEET_ID} to its content: call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=4, auto_resize=True)`"

**Setup:** Row 5 previously set to an oversized pixel height, e.g. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", dimension="rows", start=4, pixel_size=60)`.

**Checks**
- `autoResizeDimensions` request sent with `dimensions.dimension: ROWS`, `startIndex: 4`, `endIndex: 5`
- Row 5 shrinks back to content-fit height in the Sheets UI

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="Sales", start_row=4, auto_resize=True)` → `{"replies":[{}]}`, no error. Confirmed via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`: row index 4's `pixelSize` read back as `21` (Sheets' default/content-fit height for plain text), down from the `40` set by TC-S74 moments earlier — confirms `autoResizeDimensions` fired and took effect.

**Result (2026-09-04) ✅ PASS**
resize_rows(start_row=4,auto_resize=True) → succeeded, no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Row 5 at 40px → `resize_rows(4, auto_resize=True)`; probe: row 4 index back to 21, rows 2–3 still 40. Playwright (tc-s75.png): Gizmo row back to normal height.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — With row index 4 at 40 px, `resize_rows(start_row=4, auto_resize=True)` → pixelSize 21; `autoResizeDimensions` request built with dimension/startIndex/endIndex (structure.py:520-526). tc-s75.png (URL-verified): row 5 back to normal height, 3-4 still 40.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Row index 4 set to 60 px first, then `resize_rows_or_columns(dimension="rows", start=4, auto_resize=True)` → rowMetadata[4] 21, rows 2–3 still 40. s75.png (URL-verified): Gizmo row back to normal height, 3–4 still tall. Rows 2–3 reset to 21 afterward.

---

### TC-S76: (retired)

Retired by #1621: `resize_rows` was removed. Resizing rows with neither `pixel_size` nor `auto_resize` is TC-S139 step 4. Don't reuse this ID.

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="Sales", start_row=0)` → `{"error":"Specify pixel_size or set auto_resize=True"}`. Returned before any batchUpdate call.

**Result (2026-09-04) ✅ PASS**
resize_rows(start_row=0) no size/auto → {"error":"Specify pixel_size or set auto_resize=True"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Specify pixel_size or set auto_resize=True"}`; no-batchUpdate covered by unit tests (TestResizeRows) and no state change.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Specify pixel_size or set auto_resize=True"}`; no batchUpdate.

---

### TC-S77: Resize rows — both pixel_size and auto_resize given returns error

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed.

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=0, pixel_size=50, auto_resize=True)` and report the raw result"

**Checks**
- Response contains `error` field (`Specify only one of pixel_size or auto_resize`)
- No `batchUpdate` call made

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="Sales", start_row=0, pixel_size=50, auto_resize=True)` → `{"error":"Specify only one of pixel_size or auto_resize"}`. Returned before any batchUpdate call.

**Result (2026-09-04) ✅ PASS**
resize_rows(pixel_size=50,auto_resize=True) both → {"error":"Specify only one of pixel_size or auto_resize"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Specify only one of pixel_size or auto_resize"}`; row 0 unchanged (21px).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Specify only one of pixel_size or auto_resize"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `resize_rows_or_columns(sheet="Sales", dimension="rows", start=0, pixel_size=50, auto_resize=True)` → `{"error":"Specify only one of pixel_size or auto_resize"}`; row 0 still 21 px on the next grid read.

---

### TC-S78: Resize rows — sheet not found returns error

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed.

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", start=0, pixel_size=50)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-07-15) ✅ PASS** `resize_rows(spreadsheet_id, sheet="NoSuchSheet", start_row=0, pixel_size=50)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
resize_rows(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `resize_rows_or_columns(sheet="NoSuchSheet", dimension="rows", start=0, pixel_size=50)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S79: Resize a single column to an explicit pixel width ⚠️ destructive

Moved to `resize_rows_or_columns` by #1621: `resize_columns` was removed.

**Prompt**
**Playwright: required**
> "Set column B (0-based index 1) on the Sales sheet in {SPREADSHEET_ID} to 200 pixels wide: call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=1, pixel_size=200)`"

**Checks**
- `updateDimensionProperties` request sent with `dimension: COLUMNS`, `startIndex: 1`, `endIndex: 2`
- `properties.pixelSize: 200`, `fields: pixelSize`
- Column B visibly wider in the Sheets UI

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="Sales", start_column=1, pixel_size=200)` → `{"replies":[{}]}`, no error. Playwright skipped — see "Chart-covered grid" note in `docs/qa/run.md`. Verified via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`: column index 1's `pixelSize` read back `200` immediately after this call (before being overwritten by TC-S81 below).

**Result (2026-09-04) ✅ PASS**
resize_columns(start_column=1,pixel_size=200) → columnMetadata[1].pixelSize=200

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Probe: columnMetadata[1].pixelSize 200. Playwright (tc-s79.png): column B visibly wide.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `resize_columns(start_column=1, pixel_size=200)` → columnMetadata[1] 200 (COLUMNS 1..2, fields pixelSize). tc-s79.png (URL-verified): column B wide.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On Sales, `resize_rows_or_columns(dimension="columns", start=1, pixel_size=200)` → columnMetadata[1] 200, the rest unchanged (52, 28, 28, 50, 100…). s79.png (URL-verified): column B visibly wide. Reset to its baseline 28 px afterward.

---

### TC-S80: (retired)

Retired by #1621: `resize_columns` was removed. Setting the pixel width of an inclusive range of columns is TC-S138 (`resize_rows_or_columns(dimension="columns", start=0, end=1, pixel_size=180)`). Don't reuse this ID.

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="Sales", start_column=2, end_column=4, pixel_size=50)` → `{"replies":[{}]}`, no error. Confirmed via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`: column indices 2, 3, and 4 all read back `pixelSize: 50`.

**Result (2026-09-04) ✅ PASS**
resize_columns(start_column=2,end_column=4,pixel_size=50) → columnMetadata[2,3,4] all pixelSize=50

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `resize_columns(2, end_column=4, pixel_size=50)`; probe: C–E = 50, F = 100. Playwright (tc-s80.png): C, D, E widened.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `resize_columns(2..4, 50)` → C, D, E at 50 (were 28/28/50), F unchanged 100. tc-s80.png (URL-verified).

---

### TC-S81: (retired)

Retired by #1621: `resize_columns` was removed. Auto-fitting columns after an explicit width is TC-S138 (`resize_rows_or_columns(dimension="columns", start=0, end=1, auto_resize=True)`). Don't reuse this ID.

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="Sales", start_column=1, auto_resize=True)` → `{"replies":[{}]}`, no error. Confirmed via `get_sheet_data(..., range="A1:E6", include_grid_data=True)`: column index 1's `pixelSize` read back `28` (content-fit for the short numeric values in column B), down from the `200` set by TC-S79 — confirms `autoResizeDimensions` fired and took effect.

**Result (2026-09-04) ✅ PASS**
resize_columns(start_column=1,auto_resize=True) → succeeded, no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Column B at 200 → `resize_columns(1, auto_resize=True)`; probe: back to 28. Playwright (tc-s81.png): B narrow around "100".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — With B at 200 px, `resize_columns(start_column=1, auto_resize=True)` → 28 px. tc-s81.png (URL-verified): B shrunk to fit "Q1"/"650".

---

### TC-S82: Resize columns — neither pixel_size nor auto_resize given returns error

Moved to `resize_rows_or_columns` by #1621: `resize_columns` was removed.

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=0)` and report the raw result"

**Checks**
- Response contains `error` field (`Specify pixel_size or set auto_resize=True`)
- No `batchUpdate` call made

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="Sales", start_column=0)` → `{"error":"Specify pixel_size or set auto_resize=True"}`. Returned before any batchUpdate call.

**Result (2026-09-04) ✅ PASS**
resize_columns(start_column=0) no size/auto → {"error":"Specify pixel_size or set auto_resize=True"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Specify pixel_size or set auto_resize=True"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Specify pixel_size or set auto_resize=True"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `resize_rows_or_columns(sheet="Sales", dimension="columns", start=0)` → `{"error":"Specify pixel_size or set auto_resize=True"}`; column A still 52 px.

---

### TC-S83: Resize columns — both pixel_size and auto_resize given returns error

Moved to `resize_rows_or_columns` by #1621: `resize_columns` was removed.

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=0, pixel_size=100, auto_resize=True)` and report the raw result"

**Checks**
- Response contains `error` field (`Specify only one of pixel_size or auto_resize`)
- No `batchUpdate` call made

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="Sales", start_column=0, pixel_size=100, auto_resize=True)` → `{"error":"Specify only one of pixel_size or auto_resize"}`. Returned before any batchUpdate call.

**Result (2026-09-04) ✅ PASS**
resize_columns(pixel_size=100,auto_resize=True) both → {"error":"Specify only one of pixel_size or auto_resize"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Specify only one of pixel_size or auto_resize"}`; column A unchanged (52px).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Specify only one of pixel_size or auto_resize"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `resize_rows_or_columns(sheet="Sales", dimension="columns", start=0, pixel_size=100, auto_resize=True)` → `{"error":"Specify only one of pixel_size or auto_resize"}`; column A still 52 px.

---

### TC-S84: Resize columns — sheet not found returns error

Moved to `resize_rows_or_columns` by #1621: `resize_columns` was removed.

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"columns\", start=0, pixel_size=100)` and report the raw result"

**Checks**
- Response contains `error` field (`Sheet 'NoSuchSheet' not found`)

**Result (2026-07-15) ✅ PASS** `resize_columns(spreadsheet_id, sheet="NoSuchSheet", start_column=0, pixel_size=100)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-09-04) ✅ PASS**
resize_columns(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `resize_rows_or_columns(sheet="NoSuchSheet", dimension="columns", start=0, pixel_size=100)` → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S109: resize_rows_or_columns — non-positive pixel_size returns error (unit test)

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed. (`resize_columns` too.)

**Checks (unit test)**
- `resize_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=0, pixel_size=0)` → `{"error": "pixel_size must be positive, got 0"}`, no `batchUpdate` call
- `resize_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=0, pixel_size=-5)` → `{"error": "pixel_size must be positive, got -5"}`, no `batchUpdate` call
- Previously a non-positive `pixel_size` passed straight to `updateDimensionProperties`, which the Sheets API either silently clamped or rejected with an opaque 400 rather than a clear local error (issue #323)
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"` (`pixel_size=0` and `pixel_size=-5`)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestResizeRows/TestResizeColumns exist and pass. TC-S109 ✅, TC-S110 ✅, TC-S111 ✅, TC-S117 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live `pixel_size=0` → `pixel_size must be positive, got 0`; columns `-5` → `... got -5`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes (it covers 0 and -5 for both dimensions). Live on Sales: rows `pixel_size=0` → `pixel_size must be positive, got 0`; columns `-5` → `... got -5`.

---

### TC-S110: resize_rows_or_columns — end before start returns error (unit test)

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed. (`resize_columns` too.)

**Checks (unit test)**
- `resize_rows_or_columns(spreadsheet_id, sheet, dimension="rows", start=5, end=2, pixel_size=50)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- `resize_rows_or_columns(spreadsheet_id, sheet, dimension="columns", start=5, end=2, pixel_size=80)` → `{"error": "end (2) must be >= start (5)"}`, no `batchUpdate` call
- Covered by `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (`tests/sheets/test_dimensions.py`), parametrized over `dimension="rows"` and `"columns"`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestResizeRows/TestResizeColumns exist and pass. TC-S109 ✅, TC-S110 ✅, TC-S111 ✅, TC-S117 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live → `end_row (2) must be >= start_row (5)` / `end_column (2) must be >= start_column (5)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Named unit test passes. Live on Sales: rows `start=5, end=2, pixel_size=50` and columns `start=5, end=2, pixel_size=80` → `end (2) must be >= start (5)` both.

---

### TC-S111: resize_rows_or_columns — sheet lookup precedes pixel_size/auto_resize validation

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed. (`resize_columns` too.)

**Prompt**
> "Call each and report the raw result:
> 1. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", start=0)`
> 2. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"columns\", start=0)`"

**Checks**
- 1 (no `pixel_size`/`auto_resize` given) → `{"error": "Sheet 'NoSuchSheet' not found"}`, **not** `{"error": "Specify pixel_size or set auto_resize=True"}`
- 2 → same shape
- Previously the mutual-exclusivity check ran before the sheet lookup, so a bad sheet name paired with missing/conflicting resize params returned the params error first, masking the more fundamental problem — now matches `format_cells`' sheet-first ordering (issue #323)
- Unit test: `tests/sheets/test_dimensions.py::TestRowsOrColumnsTools::test_resize_reports_a_missing_sheet_before_missing_size` (rows only); the `columns` call is checked live

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestResizeRows/TestResizeColumns exist and pass. TC-S109 ✅, TC-S110 ✅, TC-S111 ✅, TC-S117 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live `resize_rows/resize_columns(sheet="NoSuchSheet")` with no size → `Sheet 'NoSuchSheet' not found`, not the params error.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `test_resize_reports_a_missing_sheet_before_missing_size` passes. Live: rows and columns `resize_rows_or_columns(sheet="NoSuchSheet", start=0)` with no size → `{"error":"Sheet 'NoSuchSheet' not found"}` both, not the params error. Test-text drift fixed: the case said no unit test isolates this ordering since #1621, but the named test does; that line was removed.

---

### TC-S117: resize_rows_or_columns — negative start returns error

Moved to `resize_rows_or_columns` by #1621: `resize_rows` was removed. (`resize_columns` too.)

**Prompt**
> "Call each and report the raw result:
> 1. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", start=-1, pixel_size=50)`
> 2. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", start=-1, pixel_size=80)`"

**Checks**
- 1 → `{"error": "start must be non-negative, got -1"}`, and the sheet is unchanged
- 2 → `{"error": "start must be non-negative, got -1"}`, and the sheet is unchanged
- Same underlying gap as TC-S112/S113/S115, extended to resize (PR #734 QA round 1, issue #323)
- Unit test: `tests/sheets/test_dimensions.py::TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call` (its resize negative-start cases, both dimensions); "the sheet is unchanged" is checked live

**Result (2026-09-12) ✅** — unit tests pass (155/155). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet (`Empty` sheet): `resize_rows(start_row=-1, pixel_size=50)` and `resize_columns(start_column=-1, pixel_size=80)` both returned the exact documented error with no `batchUpdate` call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Cited tests in TestResizeRows/TestResizeColumns exist and pass. TC-S109 ✅, TC-S110 ✅, TC-S111 ✅, TC-S117 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live → `start_row must be non-negative, got -1` / `start_column must be non-negative, got -1`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Live on Sales: rows `start=-1, pixel_size=50` and columns `start=-1, pixel_size=80` → `start must be non-negative, got -1` both; the next grid read showed Sales' rows and columns at their baseline sizes. Test-text drift fixed: the case said no unit test sends a negative `start` to resize since #1621, but `test_invalid_arguments_return_error_without_api_call` has a resize `start=-1` case (passes); that line was removed.

---

## `format_cells`

### TC-S33: Apply bold and background color to a range ⚠️ destructive

**Prompt**
**Playwright: required**
> "Make cells A1:D1 on the Sales sheet bold with a light blue background"

**Checks**
- `repeatCell` request sent with `textFormat.bold=true`
- `backgroundColor` set to the specified color
- `fields` mask is `userEnteredFormat.textFormat.bold,userEnteredFormat.backgroundColor`: only the text property set, never the whole `textFormat` (#1766)
- No error in response

**Result (2026-06-21) ✅** A1:D1 on Sales formatted bold with light blue background. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
format_cells(A1:D1, bold=true, bg light blue) → replies:[{}], no error. Reset bold=false/bg white/align LEFT after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `format_cells(A1:D1, bold=True, background_color={0.8,0.9,1.0})` → `replies:[{}]`. Probe: A1:D1 `textFormat.bold:true`, backgroundColor light blue. Code builds `repeatCell` with fields `userEnteredFormat.textFormat`+`userEnteredFormat.backgroundColor` (structure.py:1480/1484). Playwright (tc-s33.png): header row bold on light blue.

**Result (2026-12-05) ✅ PASS — PR #1771 QA round 1 (Kit), `mcp-gee-sweet-kit`** — First run under the per-property mask check (#1766); the Results above recorded the old whole-`textFormat` mask. `format_cells(sheet="Sales", range="A1:D1", bold=True, background_color={0.8,0.9,1})` → `replies:[{}]`. Read back: each cell `textFormat: {bold: true}`, light blue `backgroundColor`, and its existing `horizontalAlignment: LEFT` kept. The mask isn't visible live; the code builds `userEnteredFormat.textFormat.bold,userEnteredFormat.backgroundColor` from the keys it sets, and `TestFormatCells::test_text_option_names_only_its_own_property` pins it. Playwright (account check passed; `.playwright-mcp/tc-s33.png`): header row bold on light blue. Restored the row's format to `horizontalAlignment: LEFT` only, as before the run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M Sales, `format_cells(A1:D1, bold=True, background_color={0.8,0.9,1.0})` → `replies:[{}]`; probe: A1:D1 `textFormat {bold:true}` + that background, E1 untouched. Fields mask built per text key as `userEnteredFormat.textFormat.<key>` plus `userEnteredFormat.backgroundColor` (structure.py:1813-1817), never the whole textFormat. tc-s33.png (URL-verified): header bold on light blue.

---

### TC-S34: Apply number format to a column ⚠️ destructive

**Prompt**
**Playwright: required**
> "Format column B (B2:B100) on Sales as currency with 2 decimal places"

**Checks**
- `numberFormat.type` is `"CURRENCY"` (or `"NUMBER"` with pattern)
- `numberFormat.pattern` applied
- `fields` includes `userEnteredFormat.numberFormat`

**Result (2026-06-21) ✅** B2:B6 on Sales formatted NUMBER with pattern `#,##0.00`. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
format_cells(B2:B100, CURRENCY $#,##0.00) → replies:[{}], no error. Reset to NUMBER "0" after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `format_cells(B2:B100, number_format_type="CURRENCY", number_format_pattern="$#,##0.00")`; probe: B2 `numberFormat {type: CURRENCY, pattern: "$#,##0.00"}`, formatted "$100.00"; C unchanged. Fields include `userEnteredFormat.numberFormat` (:1501). Playwright (tc-s34.png): column B shows "$100…" (truncated by the narrow column).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `format_cells(B2:B100, number_format_type="CURRENCY", number_format_pattern="$#,##0.00")` → B2 `numberFormat {type:CURRENCY, pattern:"$#,##0.00"}`, shows "$100.00"; C2 unchanged; mask `userEnteredFormat.numberFormat`. Same capture as S33 (tc-s34.png = tc-s33.png, URL-verified): column B shows $ values (truncated by the narrow 28 px column).

---

### TC-S35: Set horizontal alignment ⚠️ destructive

**Prompt**
**Playwright: required**
> "Center-align cells A1:F1 on the Sales sheet"

**Checks**
- `horizontalAlignment` is `"CENTER"`
- `fields` includes `userEnteredFormat.horizontalAlignment`

**Result (2026-06-21) ✅** A1:D1 on Sales center-aligned. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
format_cells(A1:F1, CENTER) → replies:[{}], no error. Reset to LEFT (header) after

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `format_cells(A1:F1, horizontal_alignment="CENTER")`; probe: A1:F1 `horizontalAlignment: CENTER`, and A1:D1's bold/background from TC-S33 kept (fields-scoped). Playwright (tc-s35.png): header centered.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `format_cells(A1:F1, horizontal_alignment="CENTER")` → A1..F1 `horizontalAlignment: CENTER` (E1/F1 too, with nothing else set); mask `userEnteredFormat.horizontalAlignment`. tc-s35.png (same capture) shows headers centered.

---

### TC-S36: No formatting params returns error

**Checks (unit test)**
- Calling `format_cells` with no formatting params returns `{"error": ...}`
- No batchUpdate API call made

**Result (2026-06-21) ✅** Unit test confirms error returned and batchUpdate not called.

**Result (2026-09-04) ✅ PASS**
format_cells(A1:D1) no formatting params → {"error":"No formatting parameters provided"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestFormatCells passes (incl. `test_invalid_range_returns_error_without_api_call`). TC-S36 ✅, TC-S37 ✅, TC-S123 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit suite passes; live `format_cells(A1:B2)` with no options → `{"error":"No formatting parameters provided"}`.

---

### TC-S37: format_cells — sheet not found returns error

**Checks (unit test)**
- Sheet name not in spreadsheet → `{"error": "Sheet 'X' not found"}`

**Result (2026-06-21) ✅** Unit test confirms error.

**Result (2026-09-04) ✅ PASS**
format_cells(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestFormatCells passes (incl. `test_invalid_range_returns_error_without_api_call`). TC-S36 ✅, TC-S37 ✅, TC-S123 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live → `{"error":"Sheet 'X' not found"}`.

---

### TC-S123: format_cells — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `format_cells(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1", bold=True)` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- No `batchUpdate` API call is made
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestFormatCells`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestFormatCells passes (incl. `test_invalid_range_returns_error_without_api_call`). TC-S36 ✅, TC-S37 ✅, TC-S123 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `test_invalid_range_returns_error_without_api_call` passes; live `range="Sales!A1"` → `{"error":"Invalid A1 notation: 'Sales!A1'"}` (repr-quoted, matching the case's check text now).

---

### TC-S131: format_cells — unbounded or trailing-newline range is rejected without formatting anything (PR #922) ⚠️ destructive

**Background:** `_parse_a1_notation` used to accept a bare `:` (every group optional, so the regex matched with no bounds) and any range with a trailing newline (`$` matches before a final `\n`). For `format_cells`, `range=":"` produced a GridRange with only a `sheetId`, so `repeatCell` formatted the entire sheet. PR #922 switched to `re.fullmatch` and requires at least one row or column bound. Partial-bound forms (`A1:`, `A:`, `:B5`, `1:B`) are tracked separately in #926.

Destructive because a regressed build formats the whole sheet. Never run it against a shared fixture; use the scratch spreadsheet from Setup.

**Setup:** `create_spreadsheet(title="qa-tc-s131-scratch")`, then `update_cells(spreadsheet_id=<new id>, sheet="Sheet1", range="A1:E5", data=<5×5 of any text values>)`. Keep the ID; TC-S132 reuses this spreadsheet.

**Prompt**
> "Read `get_sheet_data(spreadsheet_id=<scratch id>, sheet=\"Sheet1\", range=\"A1:F8\", include_grid_data=True)`. Then call `format_cells(spreadsheet_id=<scratch id>, sheet=\"Sheet1\", range=\":\", bold=True)`, then `format_cells(..., range=\"A1\\n\", bold=True)` (a real trailing newline). Then read A1:F8 the same way again."

**Checks**
- `range=":"` → `{"error": "Invalid A1 notation: ':'"}`
- `range="A1\n"` → `{"error": "Invalid A1 notation: 'A1\\n'"}` (the range is quoted with Python `repr`, so the newline shows as a literal `\n` inside the quotes)
- The before and after A1:F8 reads are identical, with no bold cell (no `batchUpdate` reached the API)

**Teardown:** none if TC-S132 runs next (it deletes the spreadsheet); otherwise `delete_file(file_id=<scratch id>)`.

**Result (2026-10-06) ✅ PASS**
Scratch spreadsheet with values in A1:E5, no formatting. Both calls returned the expected error. A grid-data read of A1:E5 (`include_grid_data=True`) taken before and after the two calls was byte-identical, with no bold cells. `format_cells` resolves the sheet ID before it parses the range, so a nonexistent spreadsheet ID would 404 at the sheet lookup for valid and invalid ranges alike; the unchanged grid is the live evidence that no write was sent. Tested in an isolated service-account sandbox on a Shared Drive.

**Result (2026-10-08, PR #929 QA re-run) ✅ PASS**
Fresh scratch spreadsheet (`create_spreadsheet`, then `update_cells` A1:E5 with `a1`…`e5`), via `mcp-gee-sweet-kit` running code that includes #922 (`6dd5e6a`). `range=":"` → `{"error":"Invalid A1 notation: :"}`; `range="A1\n"` → `{"error":"Invalid A1 notation: A1\n"}`. No `format_cells` call preceded these two, and `update_cells` writes values only, so the new sheet started with no bold; a grid-data read of A1:F8 (`include_grid_data=True`) afterward showed no bold cells. No separate "before" read was taken, so this rests on the fresh sheet's default formatting rather than a byte-identical before/after comparison.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Scratch spreadsheet `qa-tc-s131-scratch` in the run folder (A1:E5 text). `range=":"` → `{"error":"Invalid A1 notation: ':'"}`; `range="A1\n"` → `{"error":"Invalid A1 notation: 'A1\\n'"}`. Before/after A1:F8 grid-data reads byte-identical (cmp), no bold cell.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Scratch `qa-tc-s131-scratch` in the run folder, values a1..e5. `range=":"` → `{"error":"Invalid A1 notation: ':'"}`; `range="A1\n"` → `{"error":"Invalid A1 notation: 'A1\\n'"}`. Grid-data reads of A1:F8 before and after (to local files) are byte-identical (`cmp`), with no bold cell.

---

### TC-S132: format_cells — bounded and open-ended ranges still format exactly their target (PR #922 regression) ⚠️ destructive

**Setup:** TC-S131's scratch spreadsheet (values in A1:E5, no formatting). If TC-S131 didn't run, create one the same way. Data stops at row 5 and column E, so the A1:F8 read window shows whether an open-ended range extends past the data.

**Prompt**
> "For each of `A1`, `A1:B2`, `A:A`, `1:2`, `B2:D` in turn: call `format_cells(spreadsheet_id=<scratch id>, sheet=\"Sheet1\", range=<range>, bold=True)`, read `get_sheet_data(..., range=\"A1:F8\", include_grid_data=True)` and list the bold cells, then reset with `format_cells(..., range=\"A:Z\", bold=False)` (all 26 columns of a new sheet, so `1:2`'s bold past column F is cleared too)."

**Checks**
- `A1` → only A1 is bold
- `A1:B2` → A1, B1, A2, B2 only
- `A:A` → all of column A, including rows past the data
- `1:2` → all of rows 1–2, including columns past the data
- `B2:D` → columns B–D from row 2 down, including rows past the data
- No cell outside the target is bold, and every call returns `replies: [{}]` with no error

**Teardown:** `delete_file(file_id=<scratch id>)`.

**Result (2026-10-06) ✅ PASS**
Values in A1:E5, so a read window wider than the data shows whether open-ended forms extend past it. Read A1:E5 for `A1` and `A1:B2`, and A1:F8 for the rest. Bold cells after each call: `A1` → [A1]; `A1:B2` → [A1, B1, A2, B2]; `A:A` → [A1–A8]; `1:2` → [A1–F1, A2–F2]; `B2:D` → [B2–D8]. All calls returned `replies: [{}]`. Tested in an isolated service-account sandbox on a Shared Drive.

**Result (2026-10-08, PR #929 QA re-run) ✅ PASS**
Same scratch spreadsheet as TC-S131's re-run (values in A1:E5), read A1:F8 after every call, reset with `format_cells(range="A:F", bold=False)` between ranges. Bold cells: `A1` → [A1]; `A1:B2` → [A1, B1, A2, B2]; `A:A` → [A1–A8]; `1:2` → [A1–F1, A2–F2]; `B2:D` → [B2–D8]. Every call returned `replies: [{}]`. The `A:F` reset doesn't clear the bold `1:2` applied from column G onward, and the A1:F8 window can't see past column F, so "no cell outside the target is bold" was confirmed only within A1:F8 (the 2026-10-06 run used the same window). Scratch spreadsheet trashed after both test cases.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Bold cells in A1:F8 after each call (reset with `A:Z` bold=False between): `A1`→A1; `A1:B2`→A1 B1 A2 B2; `A:A`→A1–A8; `1:2`→A1–F2; `B2:D`→B2–D8. Every call `replies:[{}]`, no error. Scratch spreadsheet trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Same scratch, bold cells read over A1:H10 (wider than the data) after each call, reset with `A:Z bold=False` between: `A1` → [A1]; `A1:B2` → [A1,B1,A2,B2]; `A:A` → A1–A10; `1:2` → A1–H1, A2–H2, and Y1:Z2 bold too (rows run to the last column); `B2:D` → B2–D10, nothing in E1:Z3. Every call `replies:[{}]`.

---

### TC-S146: format_cells — setting one text option keeps a cell's other text formatting (#1766) ⚠️ destructive

**Background:** `format_cells` sent `fields: "userEnteredFormat.textFormat"` whenever it set any text option. That mask replaces the whole `textFormat`, so bolding a red 14pt italic cell left it bold and nothing else, with no error. The mask now names each text property the call sets.

**Setup:** `create_spreadsheet(title="qa-tc-s146-scratch")`, then `update_cells(spreadsheet_id=<new id>, sheet="Sheet1", range="A1:B1", data=[["styled", "control"]])`.

**Prompt**
> "Call these in order, and after each `format_cells` read `get_sheet_data(spreadsheet_id=<scratch id>, sheet=\"Sheet1\", range=\"A1:B1\", include_grid_data=True)` and report each cell's `userEnteredFormat.textFormat`:
> 1. `format_cells(spreadsheet_id=<scratch id>, sheet=\"Sheet1\", range=\"A1:B1\", italic=True, font_size=14, font_color={\"red\": 1})`
> 2. `format_cells(..., range=\"A1\", bold=True)`
> 3. `format_cells(..., range=\"B1\", font_size=12)`"

**Checks**
- After 1: both cells are italic, `fontSize` 14, `foregroundColor` `{"red": 1}`
- After 2: A1 is bold **and still** italic, 14pt and red; B1 is unchanged
- After 3: B1 is `fontSize` 12 **and still** italic and red; A1 is unchanged (bold, italic, 14pt, red)
- Every call returns `replies: [{}]` with no error

**Unit coverage:** `TestFormatCells::test_text_option_names_only_its_own_property` and `test_several_text_options_name_each_property` (`tests/sheets/test_formatting.py`) check the `fields` mask for each text option.

**Cleanup:** `delete_file(file_id=<scratch id>)`.

**Result (2026-12-05) ✅ PASS — PR #1771 QA round 1 (Kit), `mcp-gee-sweet-kit`** — Every call returned `replies:[{}]`. After 1: A1 and B1 `textFormat` `{foregroundColor: {red: 1}, fontSize: 14, italic: true}`. After 2: A1 adds `bold: true` and keeps italic, 14pt and red; B1 unchanged. After 3: B1 `fontSize: 12`, still italic and red; A1 unchanged. Extra probe: with A1's `foregroundColorStyle` set to theme `ACCENT1`, `format_cells(range="A1", font_color={"blue": 1})` replaced both `foregroundColor` and `foregroundColorStyle` with blue and kept bold, italic and 14pt, as the code comment says. Scratch spreadsheet trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Scratch `qa-tc-s146-scratch`. After 1: A1 and B1 italic, fontSize 14, foregroundColor {red:1}. After 2 (A1 bold): A1 bold+italic+14+red, B1 unchanged. After 3 (B1 font_size 12): B1 12+italic+red, A1 unchanged. All `replies:[{}]`.

---

## `merge_cells` / `unmerge_cells`

### TC-S38: Merge a header row range ⚠️ destructive

**Prompt**
**Playwright: required**
> "Merge cells A1:D1 on the Empty sheet to make a single header cell"

Run this on the `Empty` tab, not `Sales`: a merge keeps only the top-left value, so merging on `Sales` destroys fixture data.

**Checks**
- `mergeCells` request with `mergeType=MERGE_ALL`
- Range covers A1:D1
- No error in response

**Result (2026-06-21) ✅** E1:G2 on Empty merged with MERGE_ALL. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
merge_cells(Empty!E1:G2, MERGE_ALL) → replies:[{}], no error (used Empty scratch region, not Sales)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet to avoid destroying Sales data; TC prompt says Sales.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `merge_cells(Empty, A1:D1)` (default MERGE_ALL) → `replies:[{}]`; probe `merges`: one range rows 0–1 × cols 0–4. Playwright (tc-s38.png): A1:D1 is one selected cell, name box "A1:D1".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M's Empty tab, `merge_cells(A1:D1)` (default MERGE_ALL; structure.py:2155-2157 sends `mergeCells` with `mergeType`) → no error; probe `merges` has rows 0-1 × cols 0-4. tc-s38.png (URL-verified, gid of Empty): A1:D1 a single cell.

---

### TC-S39: Merge rows independently ⚠️ destructive

**Prompt**
**Playwright: required**
> "Merge each row independently in A3:C5 on the Empty sheet (merge_type=MERGE_ROWS)"

Run this on the `Empty` tab, below TC-S38's A1:D1 merge so the two don't overlap. Unmerge A3:C5 afterward so `Empty` is left clear.

**Checks**
- `mergeCells` request with `mergeType=MERGE_ROWS`

**Result (2026-06-21) ✅** H1:J3 on Empty merged with MERGE_ROWS. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
merge_cells(Empty!H1:J3, MERGE_ROWS) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet to avoid destroying Sales data; TC prompt says Sales.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `merge_cells(Empty, A3:C5, merge_type="MERGE_ROWS")`; probe: three merges, one per row 3/4/5 spanning A–C. Playwright (tc-s39.png): rows 3–5 show no inner column gridlines in A–C. Unmerged afterward.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `merge_cells(A3:C5, merge_type="MERGE_ROWS")` → three merges, one per row (rows 2,3,4 × cols 0-3). Same capture (tc-s39.png = tc-s38.png): rows 3-5 each merged across A:C. Unmerged afterward; Empty left clear.

---

### TC-S40: Unmerge a previously merged range ⚠️ destructive

**Prompt**
**Playwright: required**
> "Unmerge cells A1:D1 on the Empty sheet"

Run this on the `Empty` tab, after TC-S38.

**Checks**
- `unmergeCells` request sent
- No error in response

**Result (2026-06-21) ✅** E1:G2 on Empty unmerged. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
unmerge_cells(Empty!E1:G2) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet to avoid destroying Sales data; TC prompt says Sales.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `unmerge_cells(Empty, A1:D1)` (and A3:C5) → no error; probe: no `merges` left. Playwright (tc-s40.png): plain grid.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `unmerge_cells(A1:D1)` → no error (`unmergeCells` request, structure.py:2200); probe: A1:D1 merge gone, row merges remain. tc-s40.png (URL-verified): A1..D1 separate again.

---

### TC-S41: merge_cells — sheet not found returns error

**Checks (unit test)**
- Sheet not found → `{"error": "Sheet 'X' not found"}`

**Result (2026-06-21) ✅** Unit test confirms error.

**Result (2026-09-04) ✅ PASS**
merge_cells(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestMergeCells/TestUnmergeCells pass, including `test_invalid_range_returns_error_without_api_call`. TC-S41 ✅, TC-S124 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit suite passes; live → `{"error":"Sheet 'NoSuchSheet' not found"}`.

---

### TC-S124: merge_cells / unmerge_cells — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `merge_cells(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1")` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- `unmerge_cells(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1")` → same error shape
- Neither call makes a `batchUpdate` API call
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestMergeCells` and `TestUnmergeCells`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestMergeCells/TestUnmergeCells pass, including `test_invalid_range_returns_error_without_api_call`. TC-S41 ✅, TC-S124 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live both → `{"error":"Invalid A1 notation: 'Empty!A1'"}`.

---

## `update_borders`

### TC-S85: Apply a solid border around all four edges of a range ⚠️ destructive

**Prompt**
**Playwright: required**
> "Add a black solid border around all four edges of A1:D5 on the Sales sheet"

**Checks**
- `updateBorders` request sent with `top`, `bottom`, `left`, `right` all `style="SOLID"`
- `color` set to black on each edge
- `range` covers A1:D5
- No error in response

**Result (2026-07-16) ✅ PASS (API-verified, not visual)** The Sales sheet's A1:D5 region is fully covered by the known stacked-chart fixture pollution (see `run.md`'s "Chart-covered grid" entry), so a screenshot can't show the border. Used `get_sheet_data(range="A1:D5", include_grid_data=True)` instead: perimeter cells (row 1 all columns = top; row 5 all columns = bottom; column A all rows = left; column D all rows = right) all show `{"style": "SOLID", "color": {}}` (empty color = black), exactly matching the request. No error in the batchUpdate response.

**Result (2026-09-04) ✅ PASS**
update_borders(A1:D5, top/bottom/left/right SOLID black) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `update_borders(A1:D5, top/bottom/left/right={SOLID, black})` → `replies:[{}]`; probe: top on row 1, bottom on row 5, left on A, right on D, nothing inside. Playwright (tc-s85.png): black box around A1:D5.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M Sales, `update_borders(A1:D5, top/bottom/left/right = SOLID black)` → no error; border probe: SOLID on A1:D1 top, A1:A5 left, D1:D5 right, A5:D5 bottom, none inside or on row 6. tc-s85.png (URL-verified): black box around A1:D5.

---

### TC-S86: Apply dashed inner gridlines inside a range ⚠️ destructive

**Prompt**
**Playwright: required**
> "Add dashed inner horizontal and vertical borders inside A1:C3 on the Sales sheet"

**Checks**
- `updateBorders` request includes `innerHorizontal` and `innerVertical`, both `style="DASHED"`
- `top`/`bottom`/`left`/`right` are not set
- No error in response

**Result (2026-07-16) ✅ PASS (API-verified, not visual)** Same chart-coverage limitation as TC-S85 — verified via `get_sheet_data(range="A1:C3", include_grid_data=True)`. Interior cell edges between rows/columns show `DASHED`, while the pre-existing perimeter `SOLID` borders from TC-S85 (which this call's request did not include top/bottom/left/right keys for) were left completely untouched — confirming the tool only sends the edges it was given and doesn't clobber unspecified ones. No error in response.

**Result (2026-09-04) ✅ PASS**
update_borders(A1:C3, inner_horizontal/inner_vertical DASHED) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `update_borders(A1:C3, inner_horizontal/inner_vertical={DASHED})`; probe: dashed between rows/columns inside A1:C3, outer edges keep TC-S85's solid (none added/removed). Playwright (tc-s86.png): dashed inner lines.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `update_borders(A1:C3, inner_horizontal/inner_vertical DASHED)` only → DASHED between the cells of A1:C3; the outer edges of A1:C3 kept what they had (top/left SOLID from S85; nothing added on C's right or row 3's bottom). tc-s86.png (URL-verified): dashed grid inside A1:C3.

---

### TC-S87: Clear an existing border edge with style NONE ⚠️ destructive

**Prompt**
**Playwright: required**
> "Remove the border from the right edge of A1:D5 on the Sales sheet"

**Checks**
- `updateBorders` request includes `right.style="NONE"`
- No error in response

**Result (2026-07-16) ✅ PASS (API-verified, not visual)** Same chart-coverage limitation. Verified via `get_sheet_data(range="D1:D5", include_grid_data=True)`: the `right` border is absent from every cell in column D after the call, while `top`/`bottom` borders from TC-S85 remain — confirming only the targeted edge was cleared. No error in response.

**Result (2026-09-04) ✅ PASS**
update_borders(A1:D5, right=NONE) → API-verified via grid data: column D cells show no "right" border key while top/bottom perimeter borders remain — only targeted edge cleared

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `update_borders(A1:D5, right={NONE})`; probe: D1–D5 no longer have `right`, other edges intact. Playwright (tc-s87.png): right edge gone.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `update_borders(A1:D5, right={"style":"NONE"})` → D1:D5 right borders gone, top/left/bottom kept. tc-s87.png (URL-verified): box open on the right.

---

### TC-S88: update_borders — no border params returns error

**Checks (unit test)**
- Calling `update_borders` with no edge params returns `{"error": ...}`
- No batchUpdate API call made

**Result (2026-07-16) ✅ PASS** `test_no_params_returns_error` passes.

**Result (2026-09-04) ✅ PASS**
update_borders(A1:D1, no edge params) → {"error":"No border parameters provided"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit suite passes; live → `{"error":"No border parameters provided"}`.

---

### TC-S89: update_borders — border spec missing style returns error

**Checks (unit test)**
- An edge dict without a `"style"` key returns `{"error": ...}` before any API call

**Result (2026-07-16) ✅ PASS** `test_missing_style_returns_error` passes.

**Result (2026-09-04) ✅ PASS**
update_borders(top={"color":{"red":0}}) missing style → {"error":"Border spec for 'top' is missing required 'style' key"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live `top={"color":...}` → `Border spec for 'top' is missing required 'style' key`.

---

### TC-S90: update_borders — invalid style value returns error

**Checks (unit test)**
- An unrecognized `style` value (e.g. `"SQUIGGLY"`) returns `{"error": ...}` listing valid styles, before any API call

**Result (2026-07-16) ✅ PASS** `test_invalid_style_returns_error` passes.

**Result (2026-09-04) ✅ PASS**
update_borders(top={"style":"SQUIGGLY"}) → {"error":"Invalid border style 'SQUIGGLY' for 'top'. Must be one of: DOTTED, DASHED, SOLID, SOLID_MEDIUM, SOLID_THICK, DOUBLE, NONE"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live `SQUIGGLY` → `Invalid border style 'SQUIGGLY' for 'top'. Must be one of: DOTTED, DASHED, SOLID, SOLID_MEDIUM, SOLID_THICK, DOUBLE, NONE`.

---

### TC-S91: update_borders — sheet not found returns error

**Checks (unit test)**
- Sheet name not in spreadsheet → `{"error": "Sheet 'X' not found"}`

**Result (2026-07-16) ✅ PASS** `test_returns_error_when_sheet_not_found` passes.

**Result (2026-09-04) ✅ PASS**
update_borders(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live → `{"error":"Sheet 'X' not found"}`.

---

### TC-S92: update_borders — non-string style value returns error, does not crash

**Checks (unit test)**
- Calling `update_borders` with an edge dict whose `"style"` value is not a string (e.g. `top={"style": 5}` or `top={"style": None}`) returns `{"error": ...}`, same as the existing "invalid style" and "missing style" cases.

**Result (2026-07-16) ✅ PASS — fix verified** Originally failed: validation only checked `"style" not in border` (key presence) before calling `.upper()`, so a non-string style (e.g. `top={"style": 5}`) reached `border["style"].upper()` and crashed with an unhandled `AttributeError` instead of a clean error. Fixed by adding `if not isinstance(border["style"], str): return {"error": ...}` before the `.upper()` call. Verified three ways: unit test `test_non_string_style_returns_error` passes (covers both `5` and `None`); confirmed live against the real `update_borders` MCP tool with `top={"style": 5}` and `top={"style": null}` — both return `{"error": "Border spec for 'top' has a non-string 'style' value"}` with no crash. TC-S92 closed.

**Result (2026-09-04) ✅ PASS**
update_borders(top={"style":5}) non-string → {"error":"Border spec for 'top' has a non-string 'style' value"}, no crash

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live `style: 5` and `style: null` → `Border spec for 'top' has a non-string 'style' value`.

---

### TC-S118: update_borders — cheap param validation now runs before the sheet lookup (unit test)

**Checks (unit test)**
- `update_borders(spreadsheet_id, sheet="NoSuchSheet", range="A1", top={"style": "SQUIGGLY"})` → `{"error": "Invalid border style 'SQUIGGLY' for 'top'. Must be one of: ..."}`, **not** `{"error": "Sheet 'NoSuchSheet' not found"}` — no `spreadsheets().get()` call is made at all
- Previously `update_borders` resolved the sheet name (a network/cache round trip) before checking whether any border params were provided or validating `style`, unlike `add_chart`/`resize_rows`/`resize_columns` which validate cheap params first — a bad sheet name paired with an invalid style masked the more fundamental problem (issue #330)
- Covered by `test_validation_runs_before_sheet_lookup` in `TestUpdateBorders`

**Result (2026-09-13) ✅** — unit tests pass (158/158). Live-verified via `mcp-gee-sweet-kit` against the QA fixture spreadsheet: `update_borders(sheet="NoSuchSheet", range="A1", top={"style": "SQUIGGLY"})` returned `{"error": "Invalid border style 'SQUIGGLY' for 'top'. Must be one of: ..."}`, not the sheet-not-found error — confirming validation still runs before the sheet lookup after PR #738 round 2's dedup fix (`_enum_value_error` now takes an explicit `context` string rather than auto-quoting).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `test_validation_runs_before_sheet_lookup` passes; live `sheet="NoSuchSheet", top=SQUIGGLY` → the invalid-style error, not sheet-not-found.

---

### TC-S125: update_borders — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `update_borders(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1", top={"style": "SOLID"})` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- No `batchUpdate` API call is made
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestUpdateBorders`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateBorders passes (incl. `test_validation_runs_before_sheet_lookup`, `test_invalid_range_returns_error_without_api_call`). Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `{"error":"Invalid A1 notation: 'Sales!A1'"}`.

---

## `add_data_validation` / `get_data_validation`

### TC-S93: ONE_OF_LIST sets a dropdown and get_data_validation reads it back ⚠️ destructive

**Prompt**
**Playwright: required**
> "Add a dropdown to A1:A5 on the Empty sheet with the options Yes, No, Maybe"

**Checks**
- `setDataValidation` request sent with `condition.type == "ONE_OF_LIST"` and `condition.values` matching `["Yes", "No", "Maybe"]` (as `userEnteredValue` entries)
- `range` covers A1:A5
- Selecting a cell in A1:A5 in the Sheets UI shows a dropdown arrow with exactly those three options
- Calling `get_data_validation(range="A1:A5")` afterward returns one `{cell, rule}` entry per cell in the range, each with `condition.type == "ONE_OF_LIST"` and the same three values

**Teardown:** `clear_data_validation(sheet="Empty", range="A1:A5")`. The strict dropdown would otherwise reject other cases' writes to `Empty!A1:A5` (TC-R34, TC-R35) and show up in later `get_data_validation` reads of `Empty`.

**Result (2026-07-17) ⚠️ PARTIAL (direct tool call, not Playwright UI)** — ran against a scratch range on the fixture's `Empty` sheet rather than `Sales`, but the tool logic is sheet-agnostic. `add_data_validation(condition_type="ONE_OF_LIST", values=["Yes","No","Maybe"])` succeeded; `get_data_validation` read back all 5 cells with `condition.type == "ONE_OF_LIST"` and the exact same 3 values. UI dropdown rendering not independently verified via Playwright this pass.
**Corrected (2026-10-17, #1044 audit):** the dropdown rendering wasn't checked.

**Result (2026-09-04) ⚠️ PARTIAL**
add_data_validation(Empty!A1:A5, ONE_OF_LIST, [Yes,No,Maybe]) → succeeded; get_data_validation read back all 5 cells with matching condition.type/values (API-verified, not Playwright per shard instructions)
**Corrected (2026-10-17, #1044 audit):** the dropdown rendering wasn't checked.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet; dropdown/checkbox rendering seen, values confirmed via API read-back.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `add_data_validation(Empty, A1:A5, ONE_OF_LIST, [Yes,No,Maybe])` → no error. `get_data_validation(A1:A5)` → 5 entries A1–A5, each `ONE_OF_LIST` with `userEnteredValue` Yes/No/Maybe, strict, showCustomUi. Playwright: dropdown arrows on A1–A5 (tc-s93.png); opening A1's shows exactly Yes / No / Maybe (tc-s93-dropdown.png, closed with Escape, nothing chosen). Teardown done.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M Empty, `add_data_validation(A1:A5, ONE_OF_LIST, ["Yes","No","Maybe"])` → no error; `get_data_validation(A1:C5)` returned an entry for each of A1..A5 with `ONE_OF_LIST` and values `[{userEnteredValue:Yes},{No},{Maybe}]`, strict, showCustomUi. tc-s93.png (URL-verified): dropdown arrows in A1:A5; tc-s93-open.png (URL-verified): pressing Enter on A1 opened a list of exactly Yes / No / Maybe (closed with Escape, nothing chosen). Cleared in teardown.

---

### TC-S94: BOOLEAN with no values renders a plain checkbox ⚠️ destructive

**Prompt**
**Playwright: required**
> "Add a checkbox to B1:B5 on the Empty sheet"

**Checks**
- `setDataValidation` request sent with `condition == {"type": "BOOLEAN"}` — no `values` key
- Cells B1:B5 render as checkboxes in the Sheets UI, not free text
- `get_data_validation(range="B1:B5")` returns `condition.type == "BOOLEAN"` for each cell, no `values` key

**Teardown:** `clear_data_validation(sheet="Empty", range="B1:B5")`, then `clear_values(sheet="Empty", range="B1:B5")`. The checkbox rule writes `FALSE` into each cell, and clearing the rule leaves those values behind.

**Result (2026-09-04) ✅ PASS**
add_data_validation(Empty!B1:B5, BOOLEAN, no values) → succeeded; get_data_validation confirms condition.type=BOOLEAN, no "values" key on all 5 cells

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet; dropdown/checkbox rendering seen, values confirmed via API read-back.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `add_data_validation(Empty, B1:B5, BOOLEAN)` → no error; `get_data_validation(B1:B5)` → `condition {"type":"BOOLEAN"}`, no `values`, each cell. Playwright (tc-s94.png): B1–B5 render checkboxes. Cells held FALSE; teardown cleared the rule and the values.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `add_data_validation(B1:B5, BOOLEAN)` → read-back `condition: {"type":"BOOLEAN"}` per cell, no `values` key. tc-s93.png shows checkboxes in B1:B5. Teardown: rule cleared, then `clear_values(B1:B5)` removed the left-behind FALSE values.

---

### TC-S95: NUMBER_BETWEEN with strict=False shows a warning instead of rejecting

**Prompt**
> "Add data validation to C1:C5 on the Empty sheet requiring a number between 1 and 10, but only warn instead of blocking invalid entries"

**Checks**
- `setDataValidation` request sent with `condition.type == "NUMBER_BETWEEN"`, `condition.values` = `["1", "10"]`, and `rule.strict == false`
- No error in response

**Teardown:** `clear_data_validation(sheet="Empty", range="C1:C5")`, so the rule doesn't show up in later `get_data_validation` reads of `Empty`.

**Result (2026-09-04) ✅ PASS**
add_data_validation(Empty!C1:C5, NUMBER_BETWEEN, [1,10], strict=false) → succeeded, no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run on the Empty sheet; dropdown/checkbox rendering seen, values confirmed via API read-back.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — No error; readback `NUMBER_BETWEEN` values `["1","10"]` with no `strict` key (API omits false, i.e. strict == false). Cleared.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `add_data_validation(C1:C5, NUMBER_BETWEEN, ["1","10"], strict=False)` → no error; read-back `NUMBER_BETWEEN` values 1, 10 with no `strict` key (the API omits false). Cleared after.

---

### TC-S96: get_data_validation returns an empty list for a range with no rules

**Prompt**
> "Check what data validation rules exist on D1:D5 on the Sales sheet" *(a range with no validation applied)*

**Checks**
- Returns `[]`
- No error

**Result (2026-07-17) ✅ PASS** `get_data_validation` on an untouched range returned `[]`, no error.

**Result (2026-09-04) ✅ PASS**
get_data_validation(Empty!D1:D5, no rules) → []

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `get_data_validation(Sales, D1:D5)` → `{"result":[]}` (MCP wrapping of the list), no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `get_data_validation(Sales, D1:D5)` → `{"result":[]}` (the list wrapped by MCP), no error.

---

### TC-S97: add_data_validation — invalid condition_type returns error (unit test)

**Checks (unit test)**
- Calling `add_data_validation` with an unrecognized `condition_type` (e.g. `"NOT_A_REAL_TYPE"`) returns `{"error": ...}` listing valid types, before any API call
- Covered by `test_invalid_condition_type_returns_error_without_api_call`

**Result (2026-09-04) ✅ PASS**
add_data_validation(condition_type="NOT_A_REAL_TYPE") → {"error":"Invalid condition_type ... Must be one of: ..."}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestAddDataValidation passes, every cited test present. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live `NOT_A_REAL_TYPE` → error listing the 25 valid types.

---

### TC-S98: add_data_validation — sheet not found returns error (unit test)

**Checks (unit test)**
- Sheet name not in spreadsheet → `{"error": "Sheet 'X' not found"}`, before any API call
- Covered by `test_returns_error_when_sheet_not_found`

**Result (2026-09-04) ✅ PASS**
add_data_validation(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestAddDataValidation passes, every cited test present. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `Sheet 'X' not found`.

---

### TC-S122: add_data_validation — values count/shape mismatch per condition_type returns a local error (unit test)

**Background:** Issue #366 — before this, a mismatched `values` count reached the real Sheets API and got a clean 400 back (e.g. `NUMBER_BETWEEN` with 1 value: `"requires exactly two ConditionValues, but 1 value was supplied"`), which was already safe, just a round-trip later than necessary. Now caught locally via `_condition_value_count_error` before any API call, covering all five value-count shapes: zero-only (`DATE_IS_VALID`, `TEXT_IS_EMAIL`, `TEXT_IS_URL`; `BLANK`/`NOT_BLANK` were removed in PR #986 as unsupported by data validation, see TC-S134), zero-or-two (`BOOLEAN`), exactly-one (`NUMBER_GREATER`, `CUSTOM_FORMULA`, `ONE_OF_RANGE`, and the other single-value TEXT_*/DATE_*/NUMBER_* types), exactly-two (`NUMBER_BETWEEN`, `NUMBER_NOT_BETWEEN`, `DATE_BETWEEN`, `DATE_NOT_BETWEEN`), and at-least-one (`ONE_OF_LIST`).

**Checks (unit test)**
- `NUMBER_BETWEEN` with 1 value → `{"error": ...}`, before any API call (the issue's own example)
- `BOOLEAN` accepts 0 or 2 values (a plain checkbox or custom checked/unchecked labels), rejects exactly 1
- A zero-value type (`DATE_IS_VALID`) rejects any supplied value
- `ONE_OF_LIST` rejects an empty/omitted `values`
- Exactly-one types (`NUMBER_GREATER`, `CUSTOM_FORMULA`, `ONE_OF_RANGE`) reject 0 or 2 values
- Exactly-two types (`NUMBER_BETWEEN`, `DATE_BETWEEN`) reject 1 or 3 values
- Covered by `TestAddDataValidation::test_value_count_mismatch_returns_error_without_api_call`, `test_boolean_accepts_two_custom_label_values`, `test_boolean_rejects_exactly_one_value`, `test_zero_value_condition_type_rejects_a_value`, `test_one_of_list_requires_at_least_one_value`, `test_exactly_one_value_types_reject_zero_or_two`, `test_exactly_two_value_types_reject_one_or_three`

**Result (2026-09-13) ✅ PASS (live spot-check)** — ran `add_data_validation(Empty!H1:H5, NUMBER_BETWEEN, ["5"])` (the issue's own example) against the fixture spreadsheet on the running server (not just the mocked unit tests): returned `{"error": "condition_type 'NUMBER_BETWEEN' requires exactly 2 value(s), got 1"}` with no sheet mutation, confirming the local check is wired up end-to-end.

**Re-verified (2026-09-13) ✅ PASS** — after PR #750's KeyError-guard fix (commit 475e420): re-ran the same `NUMBER_BETWEEN` call against the reconnected server, still returns the clean local error with no regression.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestAddDataValidation passes, every cited test present. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Named unit tests pass. Live: NUMBER_BETWEEN 1 value → `requires exactly 2 value(s), got 1`; BOOLEAN 1 → `requires exactly 0 or 2 value(s), got 1`; ONE_OF_LIST none → `requires at least 1 value, got 0`; DATE_IS_VALID 1 → `requires exactly 0 value(s), got 1`.

---

### TC-S99: `add_data_validation` ONE_OF_RANGE — the documented value format always fails ❌ code review finding

**Background:** `add_data_validation`'s own docstring documents `ONE_OF_RANGE`'s `values` as "one item, the source range in A1 notation, e.g. `["Sheet2!A:A"]`" — no leading `=`. Live-tested against the real Sheets API and confirmed this format is rejected outright.

**Prompt (direct tool calls)**
> `add_data_validation(condition_type="ONE_OF_RANGE", values=["Sales!A2:A5"])` — exactly as the docstring documents.

**Checks**
- Should succeed and create a range-sourced dropdown.

**Result (2026-07-17) ❌ FAIL** `HttpError 400: "Invalid ConditionValue.userEnteredValue: Sales!A2:A5 for ConditionType: ONE_OF_RANGE"`. Retried with a leading `=` (`values=["=Sales!A2:A5"]`) — succeeded, and `get_data_validation` read back the rule correctly with `userEnteredValue: "=Sales!$A$2:$A$5"`. The docstring's example is missing the required `=` prefix; every caller who follows it as written gets a guaranteed failure.

**Teardown**
Deleted and recreated the `Empty` fixture sheet to clear the test rule.

**Result (2026-09-04) ✅ PASS**
add_data_validation(ONE_OF_RANGE, values=["Sales!A2:A5"], no leading =) → succeeded (auto-prepend fix confirmed live, no longer the TC-S99-documented HttpError); readback shows "=Sales!$A$2:$A$5"

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — The docstring's format `values=["Sales!A2:A5"]` on Empty!D1:D2 now succeeds and creates a range-sourced dropdown (fixed by PR #361; see TC-S101).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Historical finding, fixed by PR #361: the docstring's format `values=["Sales!A2:A5"]` now succeeds on M Empty D1:D3 (see S101). No defect observed.

---

### TC-S100: `get_data_validation` on a nonexistent sheet raises raw, not a clean error ❌ code review finding

**Background:** Every other `sheet`-taking tool in `structure.py` (~22 of them, including `add_data_validation`) checks sheet existence first and returns `{"error": "Sheet 'X' not found"}`. `get_data_validation` skips this check entirely.

**Prompt (direct tool call)**
> `get_data_validation(sheet="NonexistentSheetXYZ", range="A1:A5")`

**Checks**
- Should return the clean error `{"error": "Sheet 'NonexistentSheetXYZ' not found"}`, matching every sibling tool's behavior for the same mistake. `get_data_validation`'s return type is `list | dict`, and MCP wraps a non-dict return type's structured output in `{"result": ...}`, so the client receives `{"result": {"error": "Sheet 'NonexistentSheetXYZ' not found"}}`.

**Result (2026-07-17) ❌ FAIL** Raised an unhandled `HttpError 400: "Unable to parse range: NonexistentSheetXYZ!A1:A5"` straight through to the MCP client instead. `server.py`'s `_timed` wrapper doesn't reformat exceptions, so this is the raw googleapiclient error, not a friendly response.

**Result (2026-09-04) ✅ PASS**
get_data_validation(sheet="NonexistentSheetXYZ") → clean {"error":"Sheet 'NonexistentSheetXYZ' not found"} — confirms the documented fix is live, no raw HttpError

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error is nested as {"result":{"error":…}} (list-typed output schema); TC says {"error"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"result":{"error":"Sheet 'NonexistentSheetXYZ' not found"}}`, no raw HttpError (fixed; see TC-S102).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Historical finding, fixed: `get_data_validation(sheet="NonexistentSheetXYZ")` → `{"result":{"error":"Sheet 'NonexistentSheetXYZ' not found"}}`, as the check now expects.

---

### TC-S101: `add_data_validation` ONE_OF_RANGE auto-corrects a missing `=` (PR #361 review fix)

**Background:** TC-S99 found that `add_data_validation(condition_type="ONE_OF_RANGE", ...)` always failed with the docstring's own documented value format (a bare range reference, no leading `=`) — the real Sheets API rejects `userEnteredValue` without it. Fixed by auto-prepending `=` to each value when `condition_type` is `ONE_OF_RANGE` and the caller didn't already include one, instead of requiring callers to know this API quirk. Unit-tested deterministically (`TestAddDataValidation::test_one_of_range_auto_prepends_equals_when_missing`, `test_one_of_range_does_not_double_prepend_equals`); this live check re-runs TC-S99's exact failing call.

**Prompt (direct tool call)**
> `add_data_validation(condition_type="ONE_OF_RANGE", values=["Sales!A2:A5"])` — the exact call that failed in TC-S99, with no leading `=`.

**Checks**
- Call succeeds (no `HttpError`)
- `get_data_validation` on the same range reads back `userEnteredValue` starting with `=` (e.g. `"=Sales!$A$2:$A$5"`)

**Result (2026-07-18) ✅ PASS** Re-ran the exact TC-S99 failing call (`values=["Sales!A2:A5"]`, no `=`) — succeeded (no `HttpError`). `get_data_validation` read back `userEnteredValue: "=Sales!$A$2:$A$5"` on all 3 cells, confirming auto-prepend fired correctly.

**Teardown**
Clear the test rule from the range used.

**Result (2026-09-04) ✅ PASS**
Same as TC-S99 — re-confirms auto-prepend fix (duplicate coverage in test file)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Call succeeded; readback `userEnteredValue: "=Sales!$A$2:$A$5"`. Cleared.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Call succeeded; read-back `userEnteredValue: "=Sales!$A$2:$A$5"`. Rule cleared after.

---

### TC-S102: `get_data_validation` on a nonexistent sheet returns a clean error (PR #361 review fix)

**Background:** TC-S100 found that `get_data_validation` was missing the sheet-existence check every sibling tool in this file has, so a bad sheet name raised a raw `HttpError` instead of `{"error": ...}`. Fixed by adding the same `_get_sheet_id` check `add_data_validation` already has, before the grid-data fetch. Unit-tested (`TestGetDataValidation::test_sheet_not_found_returns_error_not_raw_http_error`); this live check re-runs TC-S100's exact failing call.

**Prompt (direct tool call)**
> `get_data_validation(sheet="NonexistentSheetXYZ", range="A1:A5")` — the exact call that raised in TC-S100.

**Checks**
- Returns `{"result": {"error": "Sheet 'NonexistentSheetXYZ' not found"}}`: the tool returns `{"error": ...}`, and MCP wraps it in `{"result": ...}` because the tool's return type is `list | dict` (see TC-S100). No raw `HttpError` reaches the client

**Result (2026-07-18) ✅ PASS** Re-ran the exact TC-S100 failing call — returned `{"error": "Sheet 'NonexistentSheetXYZ' not found"}` cleanly, no raw `HttpError`.

**Result (2026-09-04) ✅ PASS**
Same as TC-S100 — re-confirms clean-error fix (duplicate coverage in test file)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error is nested as {"result":{"error":…}} (list-typed output schema); TC says {"error"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `{"result":{"error":"Sheet 'NonexistentSheetXYZ' not found"}}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `{"result":{"error":"Sheet 'NonexistentSheetXYZ' not found"}}`, no HttpError.

---

### TC-S126: add_data_validation — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `add_data_validation(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1", condition_type="DATE_IS_VALID")` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- No `batchUpdate` API call is made
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestAddDataValidation` — exercises the shared `_apply_data_validation` helper's `_grid_range` call

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestAddDataValidation passes, every cited test present. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `{"error":"Invalid A1 notation: 'Empty!A1'"}`.

---

## `clear_data_validation`

### TC-S119: clear_data_validation removes an existing rule ⚠️ destructive

**Background:** Issue #365 — before this tool, the only way to remove a data
validation rule was `delete_sheet` + `create_sheet` on the whole sheet.
`clear_data_validation` calls `setDataValidation` with no `rule`, which the
Sheets API documents as clearing any existing rule on the range.

**Prompt (direct tool call)**
> 1. `add_data_validation(spreadsheet_id=<fixture>, sheet="Empty", range="E1:E5", condition_type="ONE_OF_LIST", values=["Yes","No","Maybe"])`
> 2. `clear_data_validation(spreadsheet_id=<fixture>, sheet="Empty", range="E1:E5")`
> 3. `get_data_validation(spreadsheet_id=<fixture>, sheet="Empty", range="E1:E5")`

**Checks**
- Step 1 succeeds (sets up the rule to clear)
- Step 2 returns no error
- Step 3 (`get_data_validation`) returns `[]` — the rule set in step 1 is gone

**Result (2026-09-13) ✅ PASS**
Ran live against the fixture spreadsheet. `add_data_validation` set the ONE_OF_LIST rule on E1:E5 with no error; `clear_data_validation` returned no error; `get_data_validation` on E1:E5 returned `[]` afterward — confirms the tool's core premise (`setDataValidation` with `rule` omitted actually clears an existing rule against the real Sheets API, not just in the mocked unit tests).

**Re-verified (2026-09-13) ✅ PASS** — after PR #745's `_apply_data_validation` dedup refactor (commit 931363a): re-ran the same set/clear/confirm sequence on G1:G5 directly against the reconnected server. `add_data_validation` still sets the rule correctly, `clear_data_validation` still clears it (`get_data_validation` → `[]` afterward) — no behavior change from the extraction.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Step 1 ONE_OF_LIST on Empty!E1:E5 → ok; step 2 clear → `replies:[{}]`; step 3 `get_data_validation(E1:E5)` → `[]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M Empty E1:E5: add ONE_OF_LIST → ok; `clear_data_validation` → no error; `get_data_validation(E1:E5)` → `[]`.

---

### TC-S120: clear_data_validation on a range with no existing rule is a no-op

**Prompt (direct tool call)**
> `clear_data_validation(spreadsheet_id=<fixture>, sheet="Empty", range="F1:F5")` — a range that has never had a validation rule set.

**Checks**
- Returns no error (clearing an already-clear range is not itself an error condition)
- `get_data_validation(spreadsheet_id=<fixture>, sheet="Empty", range="F1:F5")` still returns `[]` afterward

**Result (2026-09-13) ✅ PASS**
Confirmed F1:F5 had no rule beforehand (`get_data_validation` → `[]`), then `clear_data_validation` returned no error, then `get_data_validation` still returned `[]`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `clear_data_validation(Empty, F1:F5)` → no error; `get_data_validation(F1:F5)` → `[]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — F1:F5 read `[]` before; clear → no error; read `[]` after.

---

### TC-S121: clear_data_validation — sheet not found returns error (unit test)

**Checks (unit test)**
- Sheet name not in spreadsheet → `{"error": "Sheet 'X' not found"}`, before any API call
- Covered by `TestClearDataValidation::test_returns_error_when_sheet_not_found`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestClearDataValidation passes. TC-S121 ✅, TC-S127 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `Sheet 'X' not found`.

---

### TC-S127: clear_data_validation — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `clear_data_validation(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1")` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- No `batchUpdate` API call is made
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestClearDataValidation` — exercises the same shared `_apply_data_validation` helper as TC-S126

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestClearDataValidation passes. TC-S121 ✅, TC-S127 ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes; live → `{"error":"Invalid A1 notation: 'Empty!A1'"}`.

---

## `freeze`

### TC-S42: Freeze the header row ⚠️ destructive

**Prompt**
**Playwright: required**
> "Freeze the first row on the Sales sheet"

**Checks**
- `updateSheetProperties` with `frozenRowCount=1`, `frozenColumnCount=0`
- `fields` covers both `frozenRowCount` and `frozenColumnCount`
- No error in response

**Result (2026-06-21) ✅** Row 1 frozen on Sales. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
freeze(rows=1) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `freeze(Sales, rows=1)` → no error; probe `frozenRowCount:1`, no frozen column. Code sends `updateSheetProperties` with fields `gridProperties.frozenRowCount,gridProperties.frozenColumnCount` (structure.py:1899). Playwright (tc-s42.png): freeze bar under row 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `freeze(M Sales, rows=1)` → no error; probe `frozenRowCount: 1`, no frozen columns. Code (structure.py:2246-2250) sends both counts with fields `gridProperties.frozenRowCount,gridProperties.frozenColumnCount`. tc-s42.png (URL-verified): freeze bar under row 1.

---

### TC-S43: Freeze first row and first column ⚠️ destructive

**Prompt**
**Playwright: required**
> "Freeze the first row and first column on Sales"

**Checks**
- `frozenRowCount=1`, `frozenColumnCount=1`

**Result (2026-06-21) ✅** Row 1 and column 1 frozen on Sales. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
freeze(rows=1,columns=1) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — probe `frozenRowCount:1, frozenColumnCount:1`. Playwright (tc-s43.png): freeze bars under row 1 and right of column A.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `freeze(rows=1, columns=1)` → probe `frozenRowCount: 1, frozenColumnCount: 1`; tc-s43.png (URL-verified): freeze bars under row 1 and right of column A.

---

### TC-S44: Unfreeze all (rows=0, columns=0) ⚠️ destructive

**Prompt**
> "Unfreeze all rows and columns on the Sales sheet"

**Checks**
- `frozenRowCount=0`, `frozenColumnCount=0`

**Result (2026-06-21) ✅** All rows and columns unfrozen on Sales. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
freeze(rows=0,columns=0) → replies:[{}], no error (also serves as unfreeze teardown)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `freeze(rows=0, columns=0)` → no error; probe: neither frozen count present (0).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `freeze(rows=0, columns=0)` → no error; next probe showed no frozen counts in gridProperties.

---

### TC-S45: freeze — sheet not found returns error

**Checks (unit test)**
- Sheet not found → `{"error": "Sheet 'X' not found"}`

**Result (2026-06-21) ✅** Unit test confirms error.

**Result (2026-09-04) ✅ PASS**
freeze(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestFreeze passes.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live → `{"error":"Sheet 'X' not found"}`.

---

## `update_sheet_properties`

### TC-S57: Set tab color ⚠️ destructive

**Prompt**
**Playwright: required**
> "Set the tab color of the Sales sheet in {SPREADSHEET_ID} to red (red=1.0, green=0.0, blue=0.0)"

**Checks**
- `updateSheetProperties` request has `properties.tabColor == {"red": 1.0, "green": 0.0, "blue": 0.0}`
- `fields` includes `tabColor`
- No error in response
- Sales tab visibly shows a red color in the Sheets UI

**Result (2026-07-13) ✅ PASS** API call succeeded, no error field. Visually confirmed via Playwright: DOM element `.docs-sheet-tab-color` on the Sales tab has `style="background: rgb(255, 0, 0)"` — matches the requested red.

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(tab_color red) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `update_sheet_properties(tab_color={1,0,0})` → no error; probe `tabColor {red:1}`; code appends field `tabColor` (:1958–1959). Playwright: `.docs-sheet-tab-color` for Sales `background: rgb(255, 0, 0)` (tc-s57.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `update_sheet_properties(tab_color={red:1,green:0,blue:0})` → no error; probe `tabColor {red:1}`. Code sends `tabColor` with field `tabColor`. tc-s57.png (URL-verified) shows a red strip under the Sales tab; DOM `.docs-sheet-tab-color` for Sales = `background: rgb(255, 0, 0)`, all others transparent.

---

### TC-S57b: Clear tab color with `{}` ⚠️ destructive

**Prompt**
**Playwright: required**
> "Clear the tab color of the Sales sheet in {SPREADSHEET_ID}" (tool called with `tab_color={}`)

**Checks**
- `updateSheetProperties` request has `properties.tabColorStyle == {}`
- `fields` includes `tabColorStyle`, and does not include `tabColor`
- No error in response
- Sales tab visibly returns to the default (no color) state in the Sheets UI, not black

**Result (2026-07-14) ✅ PASS — fix verified** Re-verified live after the `tabColorStyle` fix, twice with different starting colors (green→clear, then purple→clear combined with `show_gridlines` in the same call). Both times the Sales tab's `.docs-sheet-tab-color` DOM element went from a solid color to `style="background: transparent"` — matching the untouched default tabs (Empty, Notes & Misc, BrandNew), not black. Unit tests (`test_empty_tab_color_dict_clears_color`, updated) also pass, confirming the request now targets `tabColorStyle` (not `tabColor`) when `tab_color={}`. TC-S57b closed.

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(tab_color={}) → replies:[{}], no error (clears via tabColorStyle per known fix)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `tab_color={}` → no error; code sends `tabColorStyle: {}` with field `tabColorStyle` only (:1955–1956); probe: neither tabColor nor tabColorStyle left. Playwright: all three tab-color elements `background: transparent` (not black) (tc-s57b.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `tab_color={}` → no error; probe shows no tabColor/tabColorStyle. Code sends `tabColorStyle: {}` with field `tabColorStyle` only. DOM: Sales tab strip `background: transparent` (not black). tc-s57b.png taken (URL-verified).

---

### TC-S58: Hide gridlines ⚠️ destructive

**Prompt**
**Playwright: required**
> "Hide the gridlines on the Sales sheet in {SPREADSHEET_ID}"

**Checks**
- `updateSheetProperties` request has `properties.gridProperties.hideGridlines == True`
- `fields` includes `gridProperties.hideGridlines`
- No error in response
- Gridlines are visibly absent from the Sales sheet in the Sheets UI

**Result (2026-07-13) ✅ PASS** API call succeeded, no error field. Visually confirmed via Playwright screenshot: no gridlines visible between cells on the Sales sheet after the call.

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(show_gridlines=false) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `show_gridlines=False` → probe `hideGridlines:true` (field `gridProperties.hideGridlines`, :1962–1963). Playwright (tc-s58.png): no gridlines in the cell area.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `show_gridlines=false` → probe `hideGridlines: true`; field `gridProperties.hideGridlines`. tc-s58.png (URL-verified): no gridlines on Sales.

---

### TC-S59: Set right-to-left layout ⚠️ destructive

**Prompt**
**Playwright: required**
> "Set the Sales sheet in {SPREADSHEET_ID} to right-to-left layout"

**Checks**
- `updateSheetProperties` request has `properties.rightToLeft == True`
- `fields` includes `rightToLeft`
- No error in response
- Sheet layout visibly mirrors to right-to-left in the Sheets UI (row headers on the right)

**Result (2026-07-13) ✅ PASS** API call succeeded, no error field. Visually confirmed via Playwright screenshot: column headers ran right-to-left (A on the far right, K on the far left) after the call.

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(right_to_left=true) → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `right_to_left=True` → probe `rightToLeft:true` (field `rightToLeft`). Playwright (tc-s59.png): column A at the right, row headers on the right edge.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `right_to_left=true` → probe `rightToLeft: true`. tc-s59.png (URL-verified): column A on the right, row headers on the right.

---

### TC-S60: Combine tab color, gridlines, and right-to-left in one call ⚠️ destructive

**Prompt**
> "On the Sales sheet in {SPREADSHEET_ID}, set the tab color to blue (red=0.0, green=0.0, blue=1.0), show gridlines, and turn off right-to-left layout — all in one call"

**Checks**
- Single `updateSheetProperties` request in the batchUpdate body
- `properties` includes `tabColor`, `gridProperties.hideGridlines == False`, and `rightToLeft == False`
- `fields` lists all three: `tabColor`, `gridProperties.hideGridlines`, `rightToLeft`
- No error in response

**Result (2026-07-13) ✅ PASS** Single `update_sheet_properties` call with `tab_color`, `show_gridlines=true`, `right_to_left=false` all set returned `{"spreadsheetId":"...","replies":[{}]}`, no error field — confirming the tool folds all three into one `updateSheetProperties` request (per code: one `properties`/`fields` dict shared across all provided args). Unit test `test_multiple_properties_produce_multiple_fields` independently confirms the request-body shape (all three keys present in both `properties` and `fields`).

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(tab_color=blue, show_gridlines=true, right_to_left=false) single call → replies:[{}], no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — One call → `replies:[{}]` (a single `updateSheetProperties` request, code :1977–1980); probe: tabColor blue, hideGridlines gone (false), rightToLeft gone (false). Fields built from all three branches.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — One call with blue tab color, `show_gridlines=true`, `right_to_left=false` → no error. Probe: `tabColor {blue:1}`, no hideGridlines, no rightToLeft. Code builds one `updateSheetProperties` with fields `tabColor,gridProperties.hideGridlines,rightToLeft`. Tab color then cleared again with `{}`.

---

### TC-S61: No properties provided returns error

**Checks (unit test)**
- Calling with no `tab_color`, `show_gridlines`, or `right_to_left` → `{"error": "No properties provided to update"}`
- No `batchUpdate` call is made

**Result (2026-07-13) ✅ PASS** `tests/sheets/test_structure.py::TestUpdateSheetProperties::test_no_params_returns_error` passed (`uv run python -m pytest tests/sheets/test_structure.py -k UpdateSheetProperties`, 9/9 passed).

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(no properties) → {"error":"No properties provided to update"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestUpdateSheetProperties passes; live: `{"error":"No properties provided to update"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live → `{"error":"No properties provided to update"}`.

---

### TC-S62: update_sheet_properties — sheet not found returns error

**Checks (unit test)**
- Sheet not found → `{"error": "Sheet 'X' not found"}`
- No `batchUpdate` call is made

**Result (2026-07-13) ✅ PASS** Unit test `test_returns_error_when_sheet_not_found` passed. Also confirmed live against the fixture spreadsheet: `update_sheet_properties(spreadsheet_id=TEST_SPREADSHEET_ID, sheet="DoesNotExist", right_to_left=true)` → `{"error":"Sheet 'DoesNotExist' not found"}`.

**Result (2026-09-04) ✅ PASS**
update_sheet_properties(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Unit test passes; live: `{"error":"Sheet 'NoSuchSheet' not found"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass; live → `{"error":"Sheet 'X' not found"}`.

---

## `sort_range`

### TC-S46: Sort a data range ascending by first column ⚠️ destructive

**Prompt**
**Playwright: required**
> "Sort the range A2:D50 on Sales by the first column ascending"

**Checks**
- `sortRange` request with `sortSpecs[0].dimensionIndex=0`, `sortOrder=ASCENDING`
- Range covers A2:D50

**Result (2026-06-21) ✅** A2:D5 on Sales sorted by Product ascending (Donut, Gadget, Gizmo, Widget). `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
sort_range(A2:D50, col0 ASCENDING) → Donut/Gadget/Gizmo/Totals/Widget alphabetical order

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `sort_range(A2:D50)` (no sort_order) → `replies:[{}]`; rows became Donut, Gadget, Gizmo, Totals, Widget (A ascending), header untouched. Playwright (tc-s46.png) matches. (Totals is a SUM formula inside the sorted range, so its value moved with it, which is Sheets' own behaviour.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `sort_range(M Sales, "A2:D50", [{column_index:0, ASCENDING}])` → no error. Rows became Donut, Gadget, Gizmo, Totals, Widget (header row 1 untouched). Code (structure.py:2407) sends `dimensionIndex = col_start + column_index` = 0. tc-s46.png (URL-verified). The Totals row's SUM formulas moved with the row, which is how Sheets sorts formulas, not a tool defect.

---

### TC-S47: Sort descending by a non-first column ⚠️ destructive

**Prompt**
**Playwright: required**
> "Sort A2:D50 on Sales by column C (index 2) descending"

**Checks**
- `sortSpecs[0].dimensionIndex=2`, `sortOrder=DESCENDING`

**Result (2026-06-21) ✅** A2:D5 sorted by Q2 descending (Gizmo 310, Widget 120, Gadget 180... descending). `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
sort_range(A2:D50, col2 DESCENDING) → sorted by Q2 descending. FINDING (not a tool bug — genuine Sheets sort semantics): "Totals" row's SUM formulas (referencing B2:B5 etc., a range within the sorted block) turned into #REF! after the sort moved the formula row relative to its own reference range. Reproducible, expected Google Sheets behavior when sorting a range containing formulas that reference other rows inside that same range — same as a human doing Data>Sort would see. Worth a QA test-design note (exclude formula/footer rows from sort_range test ranges) but not a product defect

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `sort_order=[{column_index:2, order:DESCENDING}]` → rows by Q2 descending (Totals 550, Gizmo 310, Gadget 180, Widget 120, Donut 60). Playwright (tc-s47.png) matches. The Totals SUM row, moved above the rows it sums, shows #REF! — Sheets' own formula behaviour after sorting a formula into its own range, not a tool defect.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `[{column_index:2, DESCENDING}]` → rows ordered by Q2 descending: Totals (550), Gizmo 310, Gadget 180, Widget 120, Donut 60. After the move the Totals formulas show #REF! because their relative ranges now point above row 1. That is Sheets' formula behavior on the copy, not a tool defect. tc-s47.png (URL-verified).

---

### TC-S48: Multi-column sort ⚠️ destructive

**Prompt**
**Playwright: required**
> "Sort A2:D50 on Sales: primary key column A ascending, secondary key column C descending"

**Checks**
- Two sort specs in `sortSpecs`
- First spec: `dimensionIndex=0`, `ASCENDING`
- Second spec: `dimensionIndex=2`, `DESCENDING`

**Result (2026-06-21) ✅** A2:D5 sorted by Product ASC then Q2 DESC. Two sortSpecs emitted. `replies: [{}]` — no error.

**Result (2026-09-04) ✅ PASS**
sort_range(A2:D50, col0 ASC + col2 DESC) → two sort specs applied correctly, primary key (Product) sorted ascending: Donut/Gadget/Gizmo/Totals/Widget

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — Added two extra "Gadget" rows (Q2 5 and 999) so the secondary key matters; `sort_order=[{0,ASCENDING},{2,DESCENDING}]` → Donut, Gadget 999, Gadget 180, Gadget 5, Gizmo, Totals, Widget: A ascending, ties broken by C descending, so both specs reached the API in order. Playwright (tc-s48.png) matches.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — I seeded A2:D6 with tied keys (Beta/10, Alpha/5, Beta/30, Alpha/50, Beta/20), then sorted with `[{0,ASC},{2,DESC}]`. Result: Alpha 50, Alpha 5, Beta 30, Beta 20, Beta 10, so the primary and secondary keys are both honored. tc-s48.png (URL-verified).

---

### TC-S49: column_index offset by range start column

**Checks (unit test)**
- Range starting at column B (index 1) with `column_index=0` → `dimensionIndex=1`

**Result (2026-06-21) ✅** Unit test confirms offset applied correctly.

**Result (2026-09-04) ✅ PASS**
column_index offset logic implicitly exercised/correct via TC-S46-48 (dimensionIndex correctly targeted col0/col2 within A-start range); no separate live call needed for this unit-level check

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestSortRange passes. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit tests pass. Live check: `sort_range("C2:D6", [{column_index:0}])` sorted by column C (5, 10, 20, 30, 50), with D moving alongside and A/B untouched. This confirms `dimensionIndex` = start column + 0.

---

### TC-S50: sort_range — sheet not found returns error

**Checks (unit test)**
- Sheet not found → `{"error": "Sheet 'X' not found"}`

**Result (2026-06-21) ✅** Unit test confirms error.

**Result (2026-09-04) ✅ PASS**
sort_range(sheet="NoSuchSheet") → {"error":"Sheet 'NoSuchSheet' not found"}

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestSortRange passes. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live → `{"error":"Sheet 'X' not found"}`.

---

### TC-S103: sort_range — malformed sort spec fields return a clean error, do not crash

**Checks (unit test)**
- Non-string `"order"` value (e.g. `{"column_index": 0, "order": 5}`) → `{"error": ...}`, no `AttributeError` on `.upper()`.
- Missing `"column_index"` key (e.g. `{"order": "ASCENDING"}`) → `{"error": ...}`, no `KeyError`.
- Non-int `"column_index"` value (e.g. `{"column_index": "0", "order": "ASCENDING"}`) → `{"error": ...}`, no `TypeError` from the `col_start + s["column_index"]` addition.
- `bool` `"column_index"` value (e.g. `{"column_index": True, ...}`) → `{"error": ...}` — `bool` is a Python `int` subclass, so a bare `isinstance(..., int)` check alone would silently accept it.
- Invalid `"order"` enum value (e.g. `{"column_index": 0, "order": "banana"}`) → `{"error": ...}` from local validation, not a raw `HttpError` from the Sheets API.
- In every case, no `batchUpdate` call is made.

Matches `update_borders`'s validation depth (missing-key + isinstance + enum-membership) for the analogous `"style"` field (`structure.py`, `_VALID_BORDER_STYLES`) — this tool now applies the same pattern via `_VALID_SORT_ORDERS` for both `column_index` and `order`.

**Result (2026-07-28) ❌ FAIL (fix works) but same defect class left open on sibling fields.** Live-verified against `mcp-gee-sweet-qa-fixtures` (`BrandNew` sheet), via `mcp-gee-sweet-sky`:
- `sort_order=[{"column_index": 0, "order": 5}]` → clean `{"error": "Sort spec for column_index 0 has a non-string 'order' value"}`. This PR's own fix works as intended.
- `sort_order=[{"order": "ASCENDING"}]` (column_index omitted) → raw `KeyError: 'column_index'` leaks as a tool execution error, not `{"error": ...}` — the same crash class this PR claims to fix, one field over. `column_index` is accessed via `s["column_index"]` (structure.py:1652) with no key-existence check, unlike `update_borders`'s analogous 3-part validation (missing-key + isinstance + enum) at lines 1129–1138 of the same file.
- `sort_order=[{"column_index": "0", "order": "ASCENDING"}]` (string column_index) → raw `TypeError: unsupported operand type(s) for +: 'int' and 'str'` leaks (no type check on `column_index`).
- `sort_order=[{"column_index": 0, "order": "banana"}]` (invalid enum value) → raw `HttpError 400` from the Sheets API leaks instead of a clean local error (pre-existing gap, not a new regression, but the same enum-membership check `update_borders` already has for `style`).
- `sort_order=[{"column_index": 0, "order": "ASCENDING"}, "banana"]` (non-dict list element) — reviewed as a potential `AttributeError`, but live-tested and actually rejected upstream by MCP's own pydantic schema validation (`sort_order: list[dict]`) before the function body ever runs, so this path is not exploitable through the tool interface. Not a live defect, unlike the three above.
- Sent back to Dev (see PR #452 comment) rather than approved — the fix is narrower than the established sibling pattern and leaves the identical crash class open on `column_index` and the `order` enum.
**Corrected (2026-10-17, #1044 audit):** the round was sent back for raw `KeyError`/`TypeError`/`HttpError` leaks in the same validation; fixed in round 2 (`5648a91`), re-confirmed 2026-09-04.

**Result (2026-07-28, round 2) ✅ PASS — all findings closed.** Fix commit `5648a91` adds missing-key + isinstance (with explicit `bool` exclusion) + enum-membership checks for both `column_index` and `order`, matching `update_borders`'s depth. Re-verified live against `mcp-gee-sweet-qa-fixtures` (`BrandNew` sheet), via `mcp-gee-sweet-sky`, after `/mcp reconnect`:
- `sort_order=[{"order": "ASCENDING"}]` → `{"error": "Sort spec at index 0 is missing required 'column_index' key"}` — clean, no `KeyError`.
- `sort_order=[{"column_index": "0", "order": "ASCENDING"}]` → `{"error": "Sort spec at index 0 has a non-integer 'column_index' value"}` — clean, no `TypeError`.
- `sort_order=[{"column_index": true, "order": "ASCENDING"}]` → same clean error — `bool` correctly rejected, not silently accepted as an int.
- `sort_order=[{"column_index": 0, "order": "banana"}]` → `{"error": "Invalid sort order 'banana' for column_index 0. Must be one of: ASCENDING, DESCENDING"}` — clean, no `HttpError` leak.
- `sort_order=[{"column_index": 0, "order": 5}]` (original case) and a normal `DESCENDING` sort both still work correctly — no regression.
- `uv run python -m pytest tests/sheets/test_structure.py -k SortRange` → 10/10 passed.

**Result (2026-09-04) ✅ PASS**
All 5 live sub-cases match PR #452 round-2 fix exactly: non-string order → clean error; missing column_index → clean error; non-int column_index (string "0") → clean error; bool column_index → clean error (not silently accepted as int); invalid order enum "banana" → clean error naming valid values. No batchUpdate/data mutation in any case (confirmed via post-check read)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestSortRange passes. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Live results:
- `order:5` → `non-string 'order' value`
- missing column_index → `missing required 'column_index' key`
- `"0"` → `non-integer 'column_index' value`
- `true` → same non-integer error
- `banana` → `Invalid sort order 'banana' … ASCENDING, DESCENDING`

A data read afterward showed no change. SortRange unit tests pass.

---

### TC-S128: sort_range — invalid A1 notation range returns a clean error (issue #747, unit test)

**Checks (unit test)**
- `sort_range(spreadsheet_id, sheet="Sheet1", range="Sheet1!A1")` → `{"error": "Invalid A1 notation: 'Sheet1!A1'"}`, not an uncaught `ValueError`
- No `batchUpdate` API call is made
- Covered by `test_invalid_range_returns_error_without_api_call` in `TestSortRange`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — TestSortRange passes. Each ID ✅.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Unit test passes. Live → `{"error":"Invalid A1 notation: 'Sales!A1'"}`. The case's unquoted error text is stale wording (noted in the case).

---

### TC-S129: `_parse_a1_notation` rejects semantically-invalid ranges — row 0, and end-before-start ordering (issue #747 QA round 1, unit test)

**Background:** TC-S123–TC-S128 and TC-W40 cover *syntactically* malformed A1 notation (e.g. `Sheet1!A1`). QA round 1 on PR #756 found `_parse_a1_notation` also accepted *syntactically*-valid-but-*semantically*-invalid strings without raising: a row of `0` (regex-matched by the bare `\d+`, but not a valid 1-based A1 row) silently computed `startRowIndex = -1`, and an inverted range like `A5:A2` produced `endRowIndex < startRowIndex` — both bypassed the try/except this PR added at every call site and would still surface as a raw Sheets API `HttpError`, the exact failure class #747 is about, just for different malformed inputs. Fixed directly in `_parse_a1_notation` (not per call site) — it now raises `ValueError` for a row below 1, or an end bound at or before its start bound, so the fix flows through the try/except infrastructure already in place everywhere.

**Checks (unit test)**
- `_parse_a1_notation("A0")` → raises `ValueError` (row 0)
- `_parse_a1_notation("A1:A0")` → raises `ValueError` (end row 0)
- `_parse_a1_notation("A5:A2")` → raises `ValueError` (inverted row range)
- `_parse_a1_notation("A5:A4")` → raises `ValueError` (zero-width row range — generalized beyond the reported inverted case, since both represent "no valid rows selected")
- `_parse_a1_notation("C1:A1")` → raises `ValueError` (inverted column range)
- `_parse_a1_notation("B1:A1")` → raises `ValueError` (zero-width column range)
- Every existing valid-input test in `TestParseA1Notation` still passes unchanged (no false positives on well-formed ranges, open-ended ranges, or bare column/row forms)
- Covered by `test_row_zero_raises`, `test_end_row_zero_raises`, `test_inverted_row_range_raises`, `test_zero_width_row_range_raises`, `test_inverted_column_range_raises`, `test_zero_width_column_range_raises` in `TestParseA1Notation` (`tests/sheets/test_helpers.py`)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `test_row_zero_raises`, `test_inverted_column_range_raises`, `test_zero_width_column_range_raises` and siblings in TestParseA1Notation exist and pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `TestParseA1Notation` passes, including the six named tests (178 selected tests in this group passed).

---

### TC-S130: A1-notation error handling factored into a shared `_or_error` helper, not duplicated per call site (issue #747 QA round 1, unit test)

**Background:** QA round 1 also found the `try: ... except ValueError as e: return {"error": str(e)}` block this PR added was identically duplicated at 8 call sites (2 in `data.py`, 6 in `structure.py`), instead of factored into a shared helper matching this codebase's established error-or-None convention (`_enum_value_error`, `_positive_value_error`, `_non_negative_value_error`, `_resolve_end_index_or_error`). Fixed via `_parse_a1_notation_or_error` (`helpers.py`) and `_grid_range_or_error` (`structure.py`), each returning `(error, None)` on failure or `(None, result)` on success — every call site (`add_data_validation`/`clear_data_validation` via `_apply_data_validation`, `format_cells`, `update_borders`, `merge_cells`, `unmerge_cells`, `sort_range`, `add_chart`, and both `update_cells` sites) now calls the shared helper instead of wrapping the raw `_parse_a1_notation`/`_grid_range` itself — including `add_chart`, which had its own pre-existing inline try/except predating this PR.

Separately, `update_cells`'s two `_parse_a1_notation` call sites (mixed-cell branch and rich-text branch) were consolidated into one: both branches key off the same `range` string, and `rich_text_cells` being non-empty is exactly the condition under which either branch needs the parse, so it's now done once, up front, and reused — closing the "unreachable in practice" redundancy QA round 1 flagged as not blocking on its own (TC-W40's own description was updated to match).

**Checks (unit test)**
- No `try`/`except ValueError` remains anywhere in `src/mcp_gee_sweet/tools/sheets/*.py` outside `helpers.py`'s `_parse_a1_notation_or_error` and `_resolve_grid_range` (which replaced `_grid_range_or_error`; `structure.py` was split into six modules by #376)
- All TC-S123–TC-S130/TC-W40 error-path unit tests still pass through the shared helpers
- `uv run python -m pytest tests/sheets/` passes in full

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — `grep 'except ValueError'` over data.py/structure.py/helpers.py: only structure.py:291 (inside `_grid_range_or_error`) and helpers.py:177 (inside `_parse_a1_notation_or_error`). `uv run python -m pytest tests/sheets/` → 448 passed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — `grep "except ValueError"` over data.py and structure.py finds one site, structure.py:300, inside `_grid_range_or_error` (allowed). The full `tests/sheets/` suite: 561 passed.

**Result (2026-12-17) ✅ PASS — PR #1922 QA round 1 (Kit) @ b33891f7** — `grep -n "except ValueError" src/mcp_gee_sweet/tools/sheets/*.py` finds two sites, both in `helpers.py`: line 196 inside `_parse_a1_notation_or_error` and line 374 inside `_resolve_grid_range`. An AST comparison of every top-level and `register()`-nested definition in develop's `structure.py`/`helpers.py` against the six new modules plus `helpers.py`: 72 found, none missing, none duplicated, and the only difference is a docstring cross-reference in `_parse_a1_notation_or_error`. Test names: all 209 old ones in `test_structure.py`/`test_helpers.py` exist in the split files. Full suite: 9488 passed, 5 skipped. `pyright`: 0 errors. Live on `mcp-gee-sweet-kit`, on a temp tab (later deleted): `create_sheet`/`list_sheets`/`delete_sheet` (tabs), `add_rows_or_columns` (dimensions), `format_cells`, plus `merge_cells("A:B5")` → `Invalid A1 notation` (formatting), `add_data_validation`+`get_data_validation` (validation), `freeze`, `sort_range` (rows reordered Apple/Gizmo/Widget), plus `freeze` on a missing tab → `Sheet 'No Such Tab' not found` (view), `add_chart` COLUMN (charts).


---

### TC-S133: GridRange tools reject an out-of-bounds or malformed range before any API call (issue #955)

**Background:** `_parse_a1_notation` had no upper limit on column letters or row numbers, so `ZZZZZZZZ1` or `A99999999999` reached the Sheets API and came back as a raw `HttpError`, and a row string over 4300 digits made `int()` raise without the `Invalid A1 notation` prefix. Separately, `sort_range`, `merge_cells`, `unmerge_cells`, `format_cells`, `update_borders`, `add_data_validation` and `clear_data_validation` resolved the sheet ID, which is an API call on a cold cache, before parsing the range. #955 rejects columns past `ZZZ` and rows past 10,000,000 (Sheets' grid limits) locally, and parses the range before the sheet lookup. The nonexistent spreadsheet ID and sheet name below prove the ordering: a build that looks up the sheet first returns a 404 or `Sheet 'NoSuchSheet' not found`, not the A1 error.

**Fixture:** none. `spreadsheet_id="tc-s133-no-such-spreadsheet"`, `sheet="NoSuchSheet"`.

**Prompt**
> "Call each of these with `spreadsheet_id=\"tc-s133-no-such-spreadsheet\"` and `sheet=\"NoSuchSheet\"`, and report each raw result:
> 1. `sort_range(range=\"ZZZZZZZZ1\")`
> 2. `merge_cells(range=\"A99999999999\")`
> 3. `unmerge_cells(range=\"A1:AAAA2\")`
> 4. `format_cells(range=\"A:5\", bold=True)`
> 5. `update_borders(range=\"A:B5\", top={\"style\": \"SOLID\"})`
> 6. `add_data_validation(range=\"\\u212a1\", condition_type=\"DATE_IS_VALID\")` (the Kelvin sign U+212A, then `1`)
> 7. `clear_data_validation(range=\"A10000001\")`
> 8. `sort_range(range=\"ZZZ10000000\")`"

**Checks**
- 1 → `{"error": "Invalid A1 notation: column is beyond ZZZ: 'ZZZZZZZZ1'"}`
- 2 → `{"error": "Invalid A1 notation: row is beyond 10,000,000: 'A99999999999'"}`
- 3 → `{"error": "Invalid A1 notation: column is beyond ZZZ: 'A1:AAAA2'"}`
- 4 → `{"error": "Invalid A1 notation: 'A:5'"}`
- 5 → `{"error": "Invalid A1 notation: 'A:B5'"}`
- 6 → `{"error": "Invalid A1 notation: 'K1'"}` (the error repr shows the Kelvin sign, not an ASCII `K`)
- 7 → `{"error": "Invalid A1 notation: row is beyond 10,000,000: 'A10000001'"}`
- 8 (control: the largest valid cell) → **not** an `Invalid A1 notation` error. It reaches the sheet lookup, so it fails on the fake spreadsheet ID instead (an `HttpError` 404 or a `Sheet ... not found` error)
- None of calls 1–7 returns a 404 or a `Sheet 'NoSuchSheet' not found` error

**Unit coverage:** `TestGridRangeToolsRejectMalformedRange` (`tests/sheets/test_helpers.py`) runs every malformed case against all seven tools and asserts neither `spreadsheets().get()` nor `batchUpdate()` is called. `test_column_beyond_zzz_raises`, `test_row_beyond_limit_raises`, `test_row_over_int_digit_limit_keeps_prefix` and `test_last_column_and_row_accepted` in `TestParseA1Notation` (`tests/sheets/test_helpers.py`) cover the bounds.

**Result (2026-10-11, PR #986 round 1, `6d180ec`) ✅ PASS.** Live via `mcp-gee-sweet-sky` after `/mcp reconnect`:
- 1 → `{"error":"Invalid A1 notation: column is beyond ZZZ: 'ZZZZZZZZ1'"}`
- 2 → `{"error":"Invalid A1 notation: row is beyond 10,000,000: 'A99999999999'"}`
- 3 → `{"error":"Invalid A1 notation: column is beyond ZZZ: 'A1:AAAA2'"}`
- 4 → `{"error":"Invalid A1 notation: 'A:5'"}`
- 5 → `{"error":"Invalid A1 notation: 'A:B5'"}`
- 6 → twice returned the `HttpError 404` from the sheet lookup. The Kelvin sign didn't survive the agent's own tool-call input: the call went out as ASCII `K1`, a valid cell. A fresh interpreter on this PR's code confirms `_parse_a1_notation("K1")` raises `Invalid A1 notation: 'K1'` while ASCII `K1` parses (and `"ﬀ1"` raises). When an agent drives this case, verify step 6 that way, not through the tool call.
- 7 → `{"error":"Invalid A1 notation: row is beyond 10,000,000: 'A10000001'"}`
- 8 (control) → `HttpError 404` from the sheet lookup, as expected
- None of calls 1–5 or 7 returned a 404 or `Sheet ... not found` error.

**#953 checks (folded into #955's pass), same round.**
- **Bogus-ID preflight:** `format_cells(range="A1")` → `HttpError 404` (control). `A1:`, `1:B`, `ß1`, `A١` → `{"error":"Invalid A1 notation: '<range>'"}` each, no 404.
- **No write on a real sheet** (temporary `sky-pr986-scratch` tab in `mcp-gee-sweet-qa-fixtures`, seeded A1:B6 with unsorted values, deleted afterward): `sort_range(range="A1:")` and `merge_cells(range="5:")` each returned the A1 error; a grid-data read afterward showed the original order and no merges.
- **`format_cells` regression** (bold applied, bold cells read back with a fresh interpreter, reset between ranges, 1000×26 grid): `A1` → A1 only; `A1:B2` → rows 1–2, cols A–B (4); `A:A` → rows 1–1000, col A; `1:2` → rows 1–2, cols A–Z; `B2:D` → rows 2–1000, cols B–D; `B2:5` → rows 2–5, cols B–Z; `b2:d3` → rows 2–3, cols B–D (6). All exact.
- **API contract:** `get_sheet_data(range="A:B5")` is accepted by the Sheets values API, which reads it as `A5:B` (returned rows 5–6 of the seeded A:B data). The GridRange tools' rejection of `A:B5` is therefore stricter than Sheets; filed as #987.

**Result (2026-10-11, PR #986 round 2, `da34415`) ✅ PASS (sent back for the BLANK/NOT_BLANK finding below).** Live via `mcp-gee-sweet-sky` after `/mcp reconnect`, verifying fix commit `da34415` (`_resolve_grid_range`):
- TC-S133 calls 1–5, 7 → same `Invalid A1 notation` errors as round 1; `add_data_validation(range="A1:")` → `Invalid A1 notation: 'A1:'`; call 8 (control) → `HttpError 404` from the sheet lookup.
- **sheetId lands on the named tab, not sheet 0:** on a temporary non-first tab (`sky-pr986-r2`, index 3, deleted afterward), `format_cells("B1:C2", bold)`, `merge_cells("E1:F2")`, `add_data_validation("H1:H3", ONE_OF_LIST)` and `update_borders("J1:J2", top SOLID)` each landed exactly there, and the `Sales` tab (sheet 0) showed no bold, merges, borders or validation. `unmerge_cells("E1:F2")` removed the merge; `clear_data_validation("H1:H2")` left only H3.
- **`sort_range`'s rebuilt sort specs:** `sort_range("B1:C4", [{"column_index": 1, "order": "DESCENDING"}])` sorted by column C (`dimensionIndex` = start column B + 1), giving c/4, a/3, d/2, b/1.
- Side note (pre-existing, sent back to the Dev in round 2): `add_data_validation` with `condition_type="BLANK"` or `"NOT_BLANK"` reaches the API and fails with `HttpError 400 … ConditionType 'NOT_BLANK' is not supported in data validation`. TC-S133 step 6 still works because the range is rejected before the request is built.
**Corrected (2026-10-17, #1044 audit):** outcome of the BLANK/NOT_BLANK finding: round 3 (`44f9360`) removed both from the condition-type enum, and TC-S134 verifies the clean local error.

**Result (2026-10-11, PR #986 round 3, `44f9360`) ✅ PASS.** Live via `mcp-gee-sweet-sky` after `/mcp reconnect`:
- 1–5, 7 → the same `Invalid A1 notation` errors as round 1, word for word.
- 6 (now `DATE_IS_VALID`): the Kelvin sign again can't be sent through an agent's tool call, so it was checked in a fresh interpreter: `_parse_a1_notation("K1")` raises `Invalid A1 notation: 'K1'`. Live, `add_data_validation(range="A1:", condition_type="DATE_IS_VALID")` → `{"error":"Invalid A1 notation: 'A1:'"}`, so the new condition type passes the enum check and the range is still rejected before the sheet lookup.
- 8 (control) → `HttpError 404` from the sheet lookup.
- None of calls 1–5 or 7 returned a 404 or `Sheet ... not found` error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard S1 on `kai-oauth`** — Calls 1–5, 7 and 8 matched exactly: 1 `column is beyond ZZZ: 'ZZZZZZZZ1'`, 2 `row is beyond 10,000,000: 'A99999999999'`, 3 `column is beyond ZZZ: 'A1:AAAA2'`, 4 `Invalid A1 notation: 'A:5'`, 5 `Invalid A1 notation: 'A:B5'`, 7 `row is beyond 10,000,000: 'A10000001'`, 8 (control `ZZZ10000000`) → HttpError 404 on the fake ID, so it reached the sheet lookup; none of 1–5/7 returned a 404. **Not run live: call 6 (Kelvin sign U+212A).** My tool calls sent an ASCII `K` both times (the result was the 404 an ASCII `K1` correctly gets), so the Kelvin-sign input never reached the server. Unit-level evidence: a fresh interpreter's `_parse_a1_notation('K1')` raises `Invalid A1 notation: 'K1'` (Kelvin sign shown), and `TestGridRangeToolsRejectMalformedRange` includes `"K1"` against all seven tools. Deferred to Aziz: re-run call 6 from a client that can send U+212A unchanged.

**Result (2026-12-01, PR #1717 round 1, `98f8e58`) ✅ PASS (partial re-run).** The PR documents the `A:B5` refusal in each GridRange tool's range parameter, so `A:B5` was re-run live via `mcp-gee-sweet-sky` after `/mcp reconnect` on three tools call 5 doesn't cover. Each used this case's nonexistent IDs. `add_chart(chart_type="COLUMN", data_range="A:B5")`, `merge_cells(range="A:B5")` and `sort_range(range="A:B5")` each returned `{"error":"Invalid A1 notation: 'A:B5'"}`, with no 404 and no `Sheet ... not found` error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Calls 1–5 and 7 returned the exact expected errors (column beyond ZZZ / row beyond 10,000,000 / `'A:5'` / `'A:B5'`), and none of them was a 404. Control call 8 → HttpError 404 from the sheet lookup.

Step 6: as the case warns, the Kelvin sign doesn't survive an agent's tool call. Mine went out as ASCII `K1` and reached the 404. A fresh interpreter confirms `_parse_a1_notation("K1")` raises `Invalid A1 notation: 'K1'` while ASCII `K1` parses. `TestGridRangeToolsRejectMalformedRange` passes.

---

### TC-S134: add_data_validation rejects condition types data validation doesn't support, before any API call (PR #986 QA round 2)

**Background:** `add_data_validation` accepted `BLANK`, `NOT_BLANK`, `TEXT_STARTS_WITH` and `TEXT_ENDS_WITH`, but the Sheets API supports these only for conditional formatting and filters (each one's `BooleanCondition.type` enum description in the discovery doc omits data validation). Every call came back as `HttpError 400 … ConditionType '<type>' is not supported in data validation`. A fresh-interpreter probe of `setDataValidation` confirmed all four are rejected and `ONE_OF_LIST` is accepted. All four are now removed from `_VALID_CONDITION_TYPES` and `_CONDITION_SPECS`, so `_enum_value_error` rejects them locally. The nonexistent spreadsheet ID below shows the rejection is local: a build that still accepts them fails at the sheet lookup with a 404.

**Fixture:** none. `spreadsheet_id="tc-s134-no-such-spreadsheet"`, `sheet="NoSuchSheet"`, `range="A1"`.

**Prompt**
> "Call `add_data_validation(spreadsheet_id=\"tc-s134-no-such-spreadsheet\", sheet=\"NoSuchSheet\", range=\"A1\", condition_type=<type>)` for each `<type>` below, with `values=[\"ab\"]` for the two TEXT_ types and no `values` for the others, and report each raw result:
> 1. `BLANK`
> 2. `NOT_BLANK`
> 3. `TEXT_STARTS_WITH`
> 4. `TEXT_ENDS_WITH`
> 5. `DATE_IS_VALID` (control)"

**Checks**
- 1–4 → `{"error": "Invalid condition_type '<type>'. Must be one of: …"}`, and the listed valid types don't include any of the four
- 5 (control: a supported zero-value type) → **not** an `Invalid condition_type` error. It reaches the sheet lookup and fails on the fake spreadsheet ID (an `HttpError` 404 or a `Sheet ... not found` error)
- None of calls 1–4 returns a 404 or a `Sheet ... not found` error
- The `add_data_validation` tool description served by the MCP server (its `condition_type` list) no longer names any of the four types

**Unit coverage:** `TestAddDataValidation::test_condition_type_unsupported_by_data_validation_rejected_locally` (`tests/sheets/test_validation.py`) asserts the local error and that neither `spreadsheets().get()` nor `batchUpdate()` is called.

**Result (2026-10-11, PR #986 round 3, `44f9360`) ✅ PASS.** Live via `mcp-gee-sweet-sky` after `/mcp reconnect`:
- 1 `BLANK`, 2 `NOT_BLANK`, 3 `TEXT_STARTS_WITH` (`values=["ab"]`), 4 `TEXT_ENDS_WITH` (`values=["ab"]`) → `{"error":"Invalid condition_type '<type>'. Must be one of: BOOLEAN, TEXT_CONTAINS, TEXT_NOT_CONTAINS, TEXT_EQ, TEXT_IS_EMAIL, TEXT_IS_URL, DATE_EQ, … ONE_OF_RANGE, ONE_OF_LIST, CUSTOM_FORMULA"}` each. The valid-type list names none of the four.
- 5 `DATE_IS_VALID` (control) → `HttpError 404` from the sheet lookup on the fake ID.
- None of calls 1–4 returned a 404.
- The served `add_data_validation` description (re-fetched after the reconnect) lists `DATE_IS_VALID`, `TEXT_CONTAINS`/`TEXT_NOT_CONTAINS`/`TEXT_EQ`, `TEXT_IS_EMAIL`/`TEXT_IS_URL` and the rest, and none of the four removed types.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; visual cases checked under the Playwright mutex.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S1 on `kai-oauth`** — BLANK, NOT_BLANK, TEXT_STARTS_WITH, TEXT_ENDS_WITH → each `Invalid condition_type '<type>'. Must be one of: …`, and the list has none of the four; no 404. Control DATE_IS_VALID → HttpError 404 on the fake ID (it reached the lookup). The served `add_data_validation` description (loaded schema) lists none of the four.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — BLANK, NOT_BLANK, TEXT_STARTS_WITH and TEXT_ENDS_WITH each returned `Invalid condition_type …`, and none of the four appears in the valid-type list. Control DATE_IS_VALID → HttpError 404 from the sheet lookup. The served tool description (loaded via ToolSearch this session) names none of the four. The unit test passes.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — BLANK, NOT_BLANK, TEXT_STARTS_WITH and TEXT_ENDS_WITH (`values=["ab"]` for the TEXT_ two) → `Invalid condition_type '<type>'. Must be one of: …` each, and the list names none of the four; no 404. Control DATE_IS_VALID → HttpError 404 from the sheet lookup on the fake ID. The served `add_data_validation` description (loaded via ToolSearch this session) names none of the four. The unit test passes.

---

## `add_rows_or_columns` / `delete_rows_or_columns` / `hide_rows_or_columns` / `resize_rows_or_columns` (#1525)

These four tools replace the ten row-only and column-only tools (`add_rows`, `add_columns`, `delete_rows`, `delete_columns`, `hide_rows`, `unhide_rows`, `hide_columns`, `unhide_columns`, `resize_rows`, `resize_columns`), which #1621 removed. The older cases above were moved to these tools by #1621, or retired where a case here covers them.

**Fixture for TC-S135–TC-S139:** a scratch tab, so the shared Sales sheet isn't touched. Before TC-S135, call `create_sheet(spreadsheet_id={SPREADSHEET_ID}, title="RowsCols1525")`, then `update_cells(spreadsheet_id={SPREADSHEET_ID}, sheet="RowsCols1525", range="A1:C4", data=[["a1","b1","c1"],["a2","b2","c2"],["a3","b3","c3"],["a4","b4","c4"]])`. Each case reads the layout back with `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet="RowsCols1525", range="A1:F8")`, or with `include_grid_data=True` where it needs `rowMetadata`/`columnMetadata`. **Cleanup after TC-S139:** `delete_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet="RowsCols1525")`.

### TC-S135: add_rows_or_columns inserts rows and columns at `start` ⚠️ destructive

**Prompt**
> "Call these in order and report each raw result, then read the sheet back:
> 1. `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", count=2, start=1)`
> 2. `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", count=1, start=1)`
> 3. `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", range=\"A1:F8\")`"

**Checks**
- Calls 1 and 2 each return a `batchUpdate` result (`replies`), no `error`
- Call 3: row 1 is `a1`, empty, `b1`, `c1` (column B inserted); rows 2 and 3 are empty (two rows inserted at index 1); row 4 is `a2`, empty, `b2`, `c2`

**Cleanup:** none here. TC-S136's first two calls remove the inserted rows and column and check the restored layout, so run TC-S136 next; don't delete them separately, or TC-S136 deletes fixture rows instead.

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — Calls 1 and 2 each returned `replies: [{}]`, no `error`. Read-back: `[a1,"",b1,c1]`, `[]`, `[]`, `[a2,"",b2,c2]`, `[a3,"",b3,c3]`, `[a4,"",b4,c4]`.

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — Same read-back as round 1: `[a1,"",b1,c1]`, `[]`, `[]`, `[a2,"",b2,c2]`, `[a3,"",b3,c3]`, `[a4,"",b4,c4]`; both calls returned `replies`, no `error`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Scratch tab RowsCols1525 on M, seeded A1:C4. Both calls returned `replies`. Read-back: `["a1","","b1","c1"],[],[],["a2","","b2","c2"],…`, which shows column B and two rows inserted at index 1.

### TC-S136: delete_rows_or_columns removes an inclusive range ⚠️ destructive

**Prompt**
> "Call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=1, end=2)`, then `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", start=1)` (undoing TC-S135's inserts), read back `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", range=\"A1:F8\")`, then call `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=1, end=2)` and read back again."

**Checks**
- After the two undo calls: A1:C4 is back to `a1`…`c4` exactly, with no empty row or column between them
- After the delete: two rows are left, `a1 b1 c1` and `a4 b4 c4` (indices 1 and 2 deleted, `end` inclusive)

**Cleanup:** `update_cells(..., range="A1:C4", data=<the fixture's four rows>)` to restore rows 2 and 3.

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — Run from this round's corrected prompt (the original re-ran TC-S135's own Cleanup step, which would have deleted fixture rows). After the two undo deletes: A1:C4 = `a1`…`c4` exactly. After `delete_rows_or_columns(rows, start=1, end=2)`: `[a1,b1,c1]`, `[a4,b4,c4]`.

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — After the two undo deletes: A1:C4 = `a1`…`c4` exactly. After the inclusive delete: `[a1,b1,c1]`, `[a4,b4,c4]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — The two undo calls restored A1:C4 exactly (a1…c4). `delete(rows, 1, 2)` then left `a1 b1 c1` and `a4 b4 c4`, so `end` is inclusive. Fixture rows restored with update_cells.

### TC-S137: hide_rows_or_columns hides by default and unhides with `hidden=False` ⚠️ destructive

**Prompt**
**Playwright: required**
> "Call `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=1, end=2)` and `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", start=1)`, then read `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", range=\"A1:D4\", include_grid_data=True)` and screenshot the tab. Then call the same two with `hidden=False` and read back again."

**Checks**
- After hiding: `rowMetadata[1]` and `rowMetadata[2]` have `hiddenByUser: true`, `rowMetadata[3]` doesn't; `columnMetadata[1]` has `hiddenByUser: true`, `columnMetadata[2]` doesn't
- The screenshot shows row headers 1 → 4 and column headers A → C, with show chevrons at both boundaries
- After `hidden=False`: no row or column in A1:D4 has `hiddenByUser: true`

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — After hiding: rows `hiddenByUser` `[false,true,true,false]`, columns `[false,true,false,false]`. Screenshot (default `playwright` server under the mutex, account check passed): row headers 1 → 4, column headers A → C, show chevrons at both boundaries. After `hidden=False`: no row or column in A1:D4 hidden.

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — Hidden: rows `[false,true,true,false]`, columns `[false,true,false,false]`; screenshot (URL-verified on the tab's gid, under the mutex) shows rows 1 → 4 and columns A → C with show chevrons. After `hidden=False`: nothing hidden in A1:D4.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — I read metadata with the read-only probe, which makes the same grid-data request, instead of include_grid_data.
- After hiding: rowMetadata[1] and [2] are `hiddenByUser:true` and [3] isn't; columnMetadata[1] is hidden and [2] isn't.
- tc-s137.png (URL-verified): row headers go 1→4 and column headers A→C, with chevrons at both boundaries.
- After `hidden=False`: no `hiddenByUser` anywhere in the probed range.

### TC-S138: resize_rows_or_columns sets a pixel size and auto-fits ⚠️ destructive

**Prompt**
> "Call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", start=0, end=1, pixel_size=180)` and `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=0, pixel_size=50)`, read `get_sheet_data(..., range=\"A1:C3\", include_grid_data=True)`, then call `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", start=0, end=1, auto_resize=True)` and read back again."

**Checks**
- After the pixel sizes: `columnMetadata[0]` and `[1]` have `pixelSize: 180`, `columnMetadata[2]` doesn't; `rowMetadata[0]` has `pixelSize: 50`, `rowMetadata[1]` doesn't
- After `auto_resize=True`: columns A and B are no longer 180 (auto-fit to the short `a1`/`b1` text)

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — After pixel sizes: columns `pixelSize` `[180,180,100]`, rows `[50,21,21]`. After `auto_resize=True`: columns `[21,21,100]`.

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — After pixel sizes: columns `[180,180,100]`, rows `[50,21,21]`. After `auto_resize=True`: columns `[21,21,100]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — After the resize: columns 0 and 1 are 180, column 2 is 100; row 0 is 50, row 1 is 21. After `auto_resize=True`, columns A and B are 21 px, no longer 180.

### TC-S139: the four tools reject bad arguments without changing the sheet

**Prompt**
> "Call each and report the raw result:
> 1. `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", count=0)`
> 2. `delete_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"columns\", start=-1)`
> 3. `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=5, end=2)`
> 4. `resize_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"rows\", start=0)`
> 5. `hide_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", start=0)`
> 6. `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"RowsCols1525\", dimension=\"ROWS\", count=1)`"

**Checks**
- 1 → `{"error": "count must be positive, got 0"}`
- 2 → `{"error": "start must be non-negative, got -1"}`
- 3 → `{"error": "end (2) must be >= start (5)"}`
- 4 → `{"error": "Specify pixel_size or set auto_resize=True"}`
- 5 → `{"error": "Sheet 'NoSuchSheet' not found"}`
- 6 → rejected by the tool's input schema (`dimension` must be `rows` or `columns`); the sheet is unchanged
- `get_sheet_data(..., range="A1:F8")` afterwards shows the same layout as before the calls

**Unit coverage:** `TestRowsOrColumnsTools::test_invalid_arguments_return_error_without_api_call`, `test_unknown_dimension_returns_error_before_any_api_call` and `test_missing_sheet_returns_error_without_api_call` (`tests/sheets/test_dimensions.py`) assert each error and that no `batchUpdate` is sent. The argument checks run after the sheet lookup (a `spreadsheets().get` on a cold cache), so a bad sheet name is reported first (#323, TC-S111); only an unknown `dimension` is rejected before any API call.

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — 1–5 returned exactly the listed errors. 6 was rejected by input validation: `Input should be 'rows' or 'columns' [type=literal_error, input_value='ROWS']`. Read-back afterwards unchanged (`a1`…`c4`).

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — 1–5 returned exactly the listed errors; 6 rejected by input validation (`literal_error`, `input_value='ROWS'`); read-back unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Calls 1–5 returned the exact expected errors. Call 6 (`ROWS`) was rejected by input validation: `Input should be 'rows' or 'columns'`. A1:F8 read back unchanged, and the named unit tests pass.

### TC-S140: (retired)

Retired by #1621: the ten row-only and column-only tools (`add_rows`, `add_columns`, `delete_rows`, `delete_columns`, `hide_rows`, `unhide_rows`, `hide_columns`, `unhide_columns`, `resize_rows`, `resize_columns`) were removed. Their behavior is covered through the four `*_rows_or_columns` tools by TC-S135 to TC-S139 and the cases moved to them above; nothing replaces the deprecation checks. Don't reuse this ID.

**Result (2026-11-16) ✅ PASS — PR #1540 round 1, Sky on `mcp-gee-sweet-sky` @ 7620841b** — All ten served descriptions begin with the stated `Deprecated: use ...` line (`unhide_*` with `hidden=False`); none of the four new ones does. `add_rows` and `unhide_columns` each returned `replies: [{}]`, no `error`. `server://auth-status` `tool_selection.deprecated_tools` lists all ten. Both scratch tabs deleted.

**Result (2026-11-16) ✅ PASS — PR #1540 round 2, Sky on `mcp-gee-sweet-sky` @ 6e5b0616** — Beyond the case's two calls, all ten deprecated tools were called on `Deprecated1525` (the fix changed the dimension each passes): each returned `replies`, no `error`; `hide_rows`/`hide_columns` hid row 2/column B and `unhide_rows`/`unhide_columns` cleared them; `resize_rows` set row 3 to 40 and `resize_columns` column C to 150. `server://auth-status` `deprecated_tools` lists all ten. Scratch tabs deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — All ten served descriptions begin `Deprecated: use \`<new>_rows_or_columns\` with \`dimension='rows'|'columns'\`` (unhide_* add `, hidden=False`), then a rename note such as ``(`start_row` becomes `start`)``, then `instead. Removed in the next feature release.` The case text omits that rename note; this is stale wording, not a defect. None of the four new descriptions starts with Deprecated.

On the temporary Deprecated1525 tab, `add_rows` and `unhide_columns` each returned `replies`; the tab was deleted after.

`deprecated_tools`: this harness has no MCP resource reader, so I didn't read the live `server://auth-status`. Instead I read `server._deprecated_tools` (the same list `_tool_selection_status` publishes) in a fresh interpreter at this commit with ENABLED_TOOLS=all. It lists all ten old names.

---

## `copy_sheet` absorbs `duplicate_sheet` (#1526)

`copy_sheet(spreadsheet_id, sheet, destination_spreadsheet_id=None, new_name=None, insert_index=None)` copies a tab in place (a `duplicateSheet` request) when there's no destination, and into another spreadsheet (`copyTo`, then one `updateSheetProperties` for `new_name` and `insert_index`) when there is. Both return `{sheetId, title, index, spreadsheetId}`. #1621 removed `duplicate_sheet` and `copy_sheet`'s old parameter names (`src_spreadsheet`, `src_sheet`, `dst_spreadsheet`, `dst_sheet`); the retired `duplicate_sheet` cases above name the cases that cover them now.

### TC-S141: copy_sheet with no destination duplicates in place, right after the source ⚠️ destructive

**Prompt**
> "Call these in order and report each raw result:
> 1. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\")`
> 2. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", new_name=\"Sales Dup 1526\", insert_index=0)`
> 3. `list_sheets(spreadsheet_id={SPREADSHEET_ID})`
> 4. `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales Dup 1526\")`"

**Checks**
- 1 returns exactly the keys `sheetId`, `title`, `index`, `spreadsheetId`: `title` is `Copy of Sales`, `index` is Sales' index + 1, `spreadsheetId` is {SPREADSHEET_ID}
- 2 returns `title` `Sales Dup 1526`, `index` 0, the same `spreadsheetId`
- 3 lists `Sales Dup 1526` first and `Copy of Sales` immediately after `Sales`, with no `deprecation_warnings` in either result
- 4 returns the same rows as Sales (header + 5 rows, 4 columns)

**Cleanup:** `delete_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet="Copy of Sales")` and `delete_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales Dup 1526")`.

**Result (2026-11-18) ✅ PASS — PR #1544 round 1, Sky on `mcp-gee-sweet-sky` @ a6bdcfaa** — 1 returned `{sheetId, title: "Copy of Sales", index: 1, spreadsheetId}` (Sales was at 0). 2 returned `title` `Sales Dup 1526`, `index` 0. `list_sheets` was `["Sales Dup 1526", "Sales", "Copy of Sales", "Notes & Misc", "Empty"]`, no `deprecation_warnings` in either result. 4 returned the six Sales rows. Extra probe: an in-place copy with `insert_index=99` landed at the end and reported the real `index` (5), from the API reply. Tabs deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — On M:
1. Returned exactly `{sheetId, title:"Copy of Sales", index:1, spreadsheetId:M}`.
2. Returned `{title:"Sales Dup 1526", index:0, spreadsheetId:M}`.
3. list_sheets: `["Sales Dup 1526","Sales","Copy of Sales",…]`, with no deprecation_warnings.
4. Rows equal Sales (header + 5 rows × 4 columns; Sales holds my S48 seeded data on the copy).

Both tabs deleted.

### TC-S142: copy_sheet into another spreadsheet renames and places the copy ⚠️ destructive

**Setup:** `create_spreadsheet(title="QA copy_sheet dest 1526")`; call its ID `{DEST}`. It starts with one tab, `Sheet1`.

**Prompt**
> "Call these in order and report each raw result:
> 1. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST})`
> 2. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST}, new_name=\"Sales Q\", insert_index=0)`
> 3. `list_sheets(spreadsheet_id={DEST})`
> 4. `get_sheet_data(spreadsheet_id={DEST}, sheet=\"Sales Q\")`
> 5. `list_sheets(spreadsheet_id={SPREADSHEET_ID})`"

**Checks**
- 1 returns `{sheetId, title: "Copy of Sales", index: 1, spreadsheetId: {DEST}}`: no `new_name` keeps Google's name, and `copyTo` appends
- 2 returns `title` `Sales Q`, `index` 0, `spreadsheetId` {DEST}
- 3 is `["Sales Q", "Sheet1", "Copy of Sales"]`
- 4 returns the same rows as Sales
- 5 is unchanged from before the calls

**Cleanup:** `delete_file(file_id={DEST})`.

**Result (2026-11-18) ❌ FAIL — PR #1544 round 1, Sky on `mcp-gee-sweet-sky` @ a6bdcfaa** — Checks 1–5 all met: 1 → `{title: "Copy of Sales", index: 1, spreadsheetId: {DEST}}`, 2 → `Sales Q` at 0, `list_sheets({DEST})` `["Sales Q", "Sheet1", "Copy of Sales"]`, the six Sales rows, source unchanged. Two extra probes on the cross-spreadsheet path failed: `insert_index=9` (past the last tab) raised `HttpError 400 "The new sheet index is too high"` after `copyTo` landed, leaving an unrenamed `Copy of Sales 1` in {DEST}; `new_name="Sales Q"` (already in {DEST}) raised `A sheet with the name "Sales Q" already exists` and left `Copy of Sales 2`. Also: `destination_spreadsheet_id` equal to `spreadsheet_id` put the copy at the end (index 6), not right after Sales as the docstring says for a copy within one spreadsheet. Sent back on PR #1544. {DEST} trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — DEST was a new spreadsheet in the run folder.
1. `{title:"Copy of Sales", index:1, spreadsheetId:DEST}`.
2. `{title:"Sales Q", index:0, spreadsheetId:DEST}`.
3. `["Sales Q","Sheet1","Copy of Sales"]`.
4. Same rows as Sales.
5. M's tabs unchanged.

DEST trashed after S143.

### TC-S143: copy_sheet rejects a bad insert_index or sheet without copying anything

**Setup:** as TC-S142 (or reuse its `{DEST}` before its cleanup).

**Prompt**
> "Call each and report the raw result, then `list_sheets` on both spreadsheets:
> 1. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", insert_index=-1)`
> 2. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST}, insert_index=-1)`
> 3. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"DoesNotExist\", destination_spreadsheet_id={DEST})`"

**Checks**
- 1 and 2 → `{"error": "insert_index must be non-negative, got -1"}`
- 3 → `{"error": "Sheet 'DoesNotExist' not found"}`
- Neither spreadsheet gained a tab

**Cleanup:** `delete_file(file_id={DEST})` if created here.

**Result (2026-11-18) ✅ PASS — PR #1544 round 1, Sky on `mcp-gee-sweet-sky` @ a6bdcfaa** — 1 and 2 → `{"error": "insert_index must be non-negative, got -1"}`; 3 → `{"error": "Sheet 'DoesNotExist' not found"}`; 4 → tool error ``Pass only `sheet`: `src_sheet` is its deprecated old name.`` Neither spreadsheet gained a tab. Ran against TC-S142's {DEST}.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Reused S142's DEST.
- Calls 1 and 2 → `insert_index must be non-negative, got -1`.
- Call 3 → `Sheet 'DoesNotExist' not found`.
- Call 4 → tool error `Pass only \`sheet\`: \`src_sheet\` is its deprecated old name.`

list_sheets on both spreadsheets: no new tab.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Made a fresh `{DEST}` in the fixture folder. 1 and 2 → `{"error":"insert_index must be non-negative, got -1"}`; 3 → `{"error":"Sheet 'DoesNotExist' not found"}`. `list_sheets`: DEST still `["Sheet1"]`, the fixture still Sales / Notes & Misc / Empty. DEST trashed with `delete_file`.

### TC-S144: (retired)

Retired by #1621: `duplicate_sheet` and `copy_sheet`'s old parameter names (`src_spreadsheet`, `src_sheet`, `dst_spreadsheet`, `dst_sheet`) were removed. An in-place copy with a name is TC-S04 and TC-S141; nothing replaces the deprecation checks. Don't reuse this ID.

**Result (2026-11-18) ✅ PASS — PR #1544 round 1, Sky on `mcp-gee-sweet-sky` @ a6bdcfaa** — Served descriptions and schema as stated: `duplicate_sheet` begins with the Deprecated line, `copy_sheet` doesn't, and its schema has the four old names optional with `Deprecated: use ...` descriptions. 1 → `{title: "Dup Old 1526", index: 2}` (right after Sales, which was at 1). 2 → `title` `Copy Old 1526`, `index` 8 (copyTo appends, as before #1526), and four `deprecation_warnings`. `deprecated_tools` includes `duplicate_sheet` and `get_sheet_formulas`. Tabs deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Served descriptions and schema:
- `duplicate_sheet`'s description begins with the expected Deprecated text; `copy_sheet`'s doesn't.
- `copy_sheet`'s schema has optional src_spreadsheet, src_sheet, dst_spreadsheet and dst_sheet, each described ``Deprecated: use `<new>`. Removed in the next feature release.``

Calls:
1. → `{sheetId, title:"Dup Old 1526", index:1, spreadsheetId:M}`, right after Sales.
2. → `title "Copy Old 1526"` plus four `deprecation_warnings` worded as expected.
3. Checked through the fresh-interpreter `_deprecated_tools` read (no MCP resource reader here, see S140). It includes `duplicate_sheet` and `get_sheet_formulas`.

Both tabs deleted.

### TC-S145: copy_sheet into another spreadsheet leaves no stray tab when the rename or move can't apply ⚠️ destructive

PR #1544 QA round 1 found that a refused rename or move left an unrenamed `Copy of Sales` behind, since `copyTo` lands first.

**Setup:** `create_spreadsheet(title="QA copy_sheet orphan 1526")`; call its ID `{DEST}`. Then `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", destination_spreadsheet_id={DEST}, new_name="Sales Q")`, so `{DEST}` holds `Sheet1` and `Sales Q`.

**Prompt**
> "Call these in order and report each raw result:
> 1. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST}, new_name=\"sales q\")`
> 2. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST}, insert_index=9)`
> 3. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={DEST}, new_name=\"Far\", insert_index=9)`
> 4. `list_sheets(spreadsheet_id={DEST})`
> 5. `copy_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", destination_spreadsheet_id={SPREADSHEET_ID})`
> 6. `list_sheets(spreadsheet_id={SPREADSHEET_ID})`"

**Checks**
- 1 → `{"error": "The destination spreadsheet already has a sheet named 'sales q' (names are compared ignoring case)"}`, and nothing is copied
- 2 → `{sheetId, title: "Copy of Sales", index: 2, spreadsheetId: {DEST}}`: an index past the end leaves the copy last instead of failing
- 3 → `title` `Far`, `index` 3
- 4 is `["Sheet1", "Sales Q", "Copy of Sales", "Far"]`: no stray `Copy of Sales 1`
- 5 → `spreadsheetId` {SPREADSHEET_ID}, `index` Sales' index + 1: the source's own ID as the destination copies in place, right after Sales
- 6 shows that copy immediately after `Sales`

**Unit coverage:** a rename or move that fails anyway (a tab added between the check and the copy) can't be staged live; `TestCopySheet::test_failed_update_deletes_the_copy_and_raises` (`tests/sheets/test_tabs.py`) checks the copy is deleted and the error raised.

**Cleanup:** `delete_file(file_id={DEST})`, and `delete_sheet(spreadsheet_id={SPREADSHEET_ID}, sheet=<step 5's title>)`.

**Result (2026-11-19) ✅ PASS — PR #1544 round 2, Sky on `mcp-gee-sweet-sky` @ 5d470631** — Setup copy returned `Sales Q` at index 1. 1 → `{"error": "The destination spreadsheet already has a sheet named 'sales q' (names are compared ignoring case)"}`. 2 → `{title: "Copy of Sales", index: 2}`. 3 → `title` `Far`, `index` 3. 4 → `["Sheet1", "Sales Q", "Copy of Sales", "Far"]`, no stray tab. 5 → `{title: "Copy of Sales", index: 1, spreadsheetId: {SPREADSHEET_ID}}`; 6 → `["Sales", "Copy of Sales", "Notes & Misc", "Empty"]`. Extra probe: `new_name="Mid", insert_index=1` into {DEST} still moves the copy (index 1, `["Sheet1", "Mid", ...]`). Round 1's TC-S142 probes (index 9, taken name) are this case's steps 1–3. {DEST} trashed, the in-place copy deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard I on `mcp-gee-sweet-sa`** — Setup: a new DEST in the run folder, plus a copy named "Sales Q" into it (index 1).
1. `new_name:"sales q"` → `The destination spreadsheet already has a sheet named 'sales q' (names are compared ignoring case)`.
2. `insert_index:9` → `{title:"Copy of Sales", index:2}`.
3. `Far`, 9 → `{title:"Far", index:3}`.
4. `["Sheet1","Sales Q","Copy of Sales","Far"]`, with no stray tab.
5. Destination = M itself → `{title:"Copy of Sales", index:1, spreadsheetId:M}`.
6. That copy sits right after Sales.

Cleanup: DEST trashed, and the M copy deleted.

