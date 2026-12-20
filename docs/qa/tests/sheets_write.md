# Write Tools — QA Test Cases

Source: `src/mcp_gee_sweet/tools/write.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}` from `fixtures.local.md`.

Many write tests mutate the fixture spreadsheet. Tests marked **⚠️ destructive** should be run last or followed by a fixture reset.

---

## `update_cells`

### TC-W01: Write simple values

**Prompt**
> "Write the values 'Test', 'A', 'B', 'C' into row 7 of the Sales sheet in {SPREADSHEET_ID}, starting at column A"

**Checks**
- Row 7 in Sales now contains: Test, A, B, C
- Existing rows 1–6 unchanged
- No `error` field

**Result (2026-09-04) ✅ PASS**
Row 7 A–D = Test/A/B/C; 4 cells; rows 1–6 unchanged; no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `update_cells(Sales, A7:D7, [[Test,A,B,C]])` updated 4 cells with no error. Re-read: row 7 = Test/A/B/C, rows 1–6 unchanged.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): `update_cells(Sales, A7:D7)` updated 4 cells, rows 1–6 unchanged, `Marked all sheet data dirty` logged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — On copy W, `update_cells(Sales, A7:D7, [[Test,A,B,C]])` updated 4 cells, no error. Re-read: row 7 = Test/A/B/C, rows 1–6 unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — On copy W, `update_cells(Sales, A7:D7, [[Test,A,B,C]])` updated 4 cells, no error. Re-read: row 7 Test/A/B/C, rows 1–6 unchanged.

---

### TC-W02: Write a formula via USER_ENTERED ⚠️ destructive

**Prompt**
> "Write the formula =A2&\" \"&A3 into cell E2 of the Sales sheet in {SPREADSHEET_ID}"

**Note (v0.9.0, TC-W02):** the prompt previously used single-quote string delimiters (`=A2&' '&A3`), which Google Sheets rejects (`#ERROR!` — Sheets formulas require double quotes for string literals). Fixed to the correct double-quote form; not a tool defect — `USER_ENTERED` mode itself was independently confirmed correct.

**Checks**
- E2 shows computed value "Widget Gadget" (formula evaluated, not stored as string)
- Confirms `USER_ENTERED` input mode

**Result (2026-09-04) ❌ FAIL**
Prompt formula `=A2&' '&A3` (single-quote string delims) → E2 = `#ERROR!` "Formula parse error"; expected computed "Widget Gadget". Root cause = test-case bug: Google Sheets requires DOUBLE quotes for string literals. USER_ENTERED mode itself IS confirmed (userEnteredValue.formulaValue stored, not stringValue); re-ran with corrected `=A2&" "&A3` → E2 = "Widget Gadget". Recommend fixing the test prompt to use double quotes

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — On copy W, `update_cells(Sales, E2, [['=A2&" "&A3']])`; E2 reads "Widget Gadget" and `get_sheet_formulas` returns the formula `=A2&" "&A3` (stored as a formula, so USER_ENTERED).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `update_cells(Sales, E2, [['=A2&" "&A3']])`: E2 reads "Widget Gadget"; grid read-back `userEnteredValue.formulaValue` `=A2&" "&A3` (stored as formula → USER_ENTERED).

---

### TC-W03: Range smaller than data provided

**Background:** Exercises `update_cells`' plain-only fast path (`values().update()`, issue #757) — the same call site TC-W05 covers, via an oversized `data` array instead of an invalid `sheet` name. Same fix (`try/except HttpError`, now `_execute_or_error`) applies; the dated Result below predates the fix and shows the pre-fix raw-`HttpError` behavior.

**Prompt**
> "Write these four values — Alpha, Beta, Gamma, Delta — into just cells A8:A9 of the Sales sheet in {SPREADSHEET_ID}"

**Checks**
- Returns an error — the API rejects an oversized array with a 400 "tried writing to row [N]" error
- No values are written
- 🔍 **Product decision:** should the tool pre-truncate the data to fit the range instead of letting the API error?

**Result (2026-09-04) ✅ PASS**
4 values into A8:A9 → HttpError 400 "tried writing to row [10]"; no partial write. Tool passes to API rather than pre-truncating

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — 4 values into A8:A9 returned `{"error": "<HttpError 400 ... Requested writing within range [Sales!A8:A9], but tried writing to row [10]>"}` (clean error dict). Re-read: A8:A9 empty, nothing written. Product decision: tool passes through to the API rather than truncating.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — 4 values into A8:A9 → `{"error": "<HttpError 400 … Requested writing within range [Sales!A8:A9], but tried writing to row [10]>"}`. Re-read A1:G10: rows 8–9 empty. 🔍 Tool passes through to the API rather than truncating.

---

### TC-W04: Cache invalidated after write

**Prompt** (run TC-R16 or TC-R17 first to warm the cache, then run this)
> "Update cell A7 in the Sales sheet of {SPREADSHEET_ID} to 'CacheTest', then immediately summarize that spreadsheet with `rows_to_fetch=10`" *(the default, 5, doesn't reach row 7; use the same value when warming the cache)*

**Checks**
- Summary reflects the new value in A7 — not stale cached data
- Confirms `sheet_data_cache.mark_dirty` fired after the write

**Result (2026-09-04) ✅ PASS**
A7→"CacheTest" then summary shows "CacheTest" in first_rows — cache invalidated

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): after a warm summary, `update_cells(A7)` logged `Marked all sheet data dirty`, and the next summary re-fetched (`Cached sheet data …`) and showed the new value. Stale wording: the summary needs `rows_to_fetch` ≥ 7 to reach A7 (10 used); the default 5 doesn't.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Warmed with `get_multiple_spreadsheet_summary(rows_to_fetch=10)` (row 7 = "Test"), then `update_cells(A7, CacheTest)`, then the same summary showed row 7 = "CacheTest", not stale. mark_dirty inferred from the fresh read (server log not inspected).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — Warm summary (rows_to_fetch=10) showed row 7 "Test"; `update_cells(A7, CacheTest)`; same summary then showed "CacheTest". Log: `Marked all sheet data dirty for <copy W>` at 14:56:35, then fresh `Cached sheet data …/0, /456535548, /547522895` at 14:56:38 for the re-fetch. (Stale wording, as noted before: default rows_to_fetch=5 doesn't reach A7.)

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — On a copy of the fixture: warmed with `rows_to_fetch=10`, wrote A7, and the next summary with `rows_to_fetch=10` shows "CacheTest". With the default 5, row 7 isn't returned. Copy trashed.

---

### TC-W05: Non-existent sheet name

**Background:** The 2026-09-04 result below found `update_cells`' plain-only branch leaked a raw `HttpError` instead of the `{"error": ...}` shape every other validation failure in these tools returns — this is `update_cells`' own instance of issue #757 (no local validation on the raw range string handed to the plain-cells `values().update()` call). Fixed via `try/except HttpError` around that call — see TC-W41 for the sibling `clear_values` fix. The Checks below describe the post-fix expected behavior; the dated Result above predates the fix.

**Prompt**
> "Write 'Hello' into cell A1 of a sheet called 'NoSuchSheet' in {SPREADSHEET_ID}"

**Checks**
- Returns `{"error": "<HttpError text, e.g. ...Unable to parse range: NoSuchSheet!A1...>"}` — a clean `{"error": ...}` dict, not a raw exception
- Does not silently succeed or create the sheet

**Result (2026-09-04) ✅ PASS**
Sheet "NoSuchSheet" → HttpError 400 "Unable to parse range: NoSuchSheet!A1"; no silent success, no sheet created

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Returned a clean `{"error": "<HttpError 400 ... Unable to parse range: NoSuchSheet!A1>"}`; no sheet created (list_sheets still Sales / Notes & Misc / Empty).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"error": "<HttpError 400 … Unable to parse range: NoSuchSheet!A1>"}`; list_sheets still Sales / Notes & Misc / Empty.

---

### TC-W33: Partial (rich-text) hyperlink in a single cell ⚠️ destructive

**Prompt**
**Playwright: required**
> "In the Sales sheet of {SPREADSHEET_ID}, write cell F2 using `update_cells` so it reads 'See the docs' where only the 'the docs' part is a hyperlink to https://example.com — pass F2's value as a two-run list: {\"text\": \"See \"} then {\"text\": \"the docs\", \"hyperlink\": \"https://example.com\"}"

**Checks**
- `get_sheet_data` with `include_grid_data=True` on F2 shows `userEnteredValue.stringValue` = "See the docs"
- `textFormatRuns` has two entries: first with no `startIndex` (implicit 0) and an empty `format`, second with `startIndex: 4` and `format.link.uri` = "https://example.com"
- `userEnteredFormat.hyperlinkDisplayType` = "LINKED"
- 🔍 Visual check: only "the docs" renders underlined/blue and is clickable; "See " renders as plain text

**Result (2026-07-19) ✅** — `get_sheet_data(include_grid_data=True)` on F2 confirmed `userEnteredValue.stringValue` = "See the docs", `textFormatRuns` = `[{"format":{}}, {"startIndex":4,"format":{"link":{"uri":"https://example.com"},...}}]`, `userEnteredFormat.hyperlinkDisplayType` = "LINKED". 🔍 Visual check blocked by the documented "Chart-covered grid (Sales sheet)" limitation (`docs/qa/run.md`) — a floating chart from earlier `add_chart` runs covers rows 1–22 including F2; API response used as the confirmation source per that doc's guidance instead.

**Result (2026-09-04) ⚠️ PARTIAL**
F2 stringValue "See the docs"; textFormatRuns [{format:{}}, {startIndex:4, link.uri "https://example.com"}]; hyperlinkDisplayType LINKED. Visual check blocked by documented Chart-covered-grid limitation → API used as confirmation source
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (chart-covered grid).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — F2 stringValue "See the docs"; textFormatRuns `[{"format":{}}, {"startIndex":4, format.link.uri "https://example.com"}]`; userEnteredFormat.hyperlinkDisplayType LINKED. Playwright (copy W, Sales, URL ID checked) `.playwright-mcp/S4/2026-11-08-tc-w33.png`: only "the docs" is blue/underlined, "See " plain (copy has no chart, so the grid was visible).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — F2 stringValue "See the docs"; textFormatRuns `[{"format":{}}, {"startIndex":4, format.link.uri "https://example.com"}]`; hyperlinkDisplayType LINKED. Playwright (copy W Sales, URL-verified before/after) `F/shots/tc-w33.png`: only "the docs" blue/underlined, "See " plain.

---

### TC-W34: Mixed plain and rich-text cells in the same call ⚠️ destructive

**Prompt**
**Playwright: required**
> "In the Sales sheet of {SPREADSHEET_ID}, use `update_cells` on range F3:G3 to write 'PlainValue' into F3 and, into G3, a hyperlinked cell reading 'Link' that links to https://example.com/g3"

**Checks**
- F3 = "PlainValue" (written via a per-cell `values.batchUpdate` scoped to just F3, not a whole-range `values.update` — the whole-range write was retired because it required blanking G3 to "" first and relying on the rich-text pass to overwrite it back, losing G3's content for good if that second call failed)
- G3 shows "Link" with `userEnteredFormat.hyperlinkDisplayType` = "LINKED" and the cell's `hyperlink` = https://example.com/g3. The tool sends the link as a text run, but a link that covers the cell's whole text is stored on the cell itself, so a `get_sheet_data(include_grid_data=True)` read-back may show no `textFormatRuns` link entry
- Both cells are correct in a single tool call — confirms the plain-cell pass and the rich-text `batchUpdate` pass compose correctly over the same range
- The tool's own return value is `{"values_update": {...}, "rich_text_update": {...}}` — both results present, not just the plain-cell one (previously the rich-text result was silently dropped whenever plain cells were also present in the same call)
- 🔍 Visual check: G3 renders underlined/blue and clickable; F3 renders as plain text

**Result (2026-07-19) ✅ (write) / ⚠️ tool-response gap** — `get_sheet_data(include_grid_data=True)` on F3:G3 confirmed both cells correct: F3 `userEnteredValue.stringValue` = "PlainValue" (`hyperlinkDisplayType: PLAIN_TEXT`); G3 `userEnteredValue.stringValue` = "Link", `hyperlinkDisplayType: LINKED`, `textFormatRuns[0].format.link.uri` = "https://example.com/g3" — the two passes do compose correctly on the sheet. However the tool's own return value was `{"updatedRange":"Sales!F3:G3","updatedRows":1,"updatedColumns":2,"updatedCells":2}` — only the plain `values().update()` response; the `batchUpdate` reply for G3's rich-text write is silently dropped from what the caller sees, even though the write itself succeeded. Matches code-review finding (data.py:687, `result = batch_result` only fires `if not has_plain_cells`) — real, live-confirmed, not just a code-reading inference. 🔍 Visual check blocked by the same chart-pollution limitation as TC-W33.

**Note (2026-07-20):** the tool-response gap above was addressed post-review — mixed writes now return `{"values_update": ..., "rich_text_update": ...}` (both results present) instead of only the plain-cell response, and the plain-cell write is now a per-cell `values().batchUpdate()` rather than a whole-range `values().update()`. The Result entry above reflects pre-fix behavior and is left as-is for history; needs a fresh live pass to confirm the fixed return shape.

**Result (2026-07-20, post-fix re-verification) ✅** — Re-ran against c368ce1. Return value was `{"values_update": {"spreadsheetId":"...","totalUpdatedRows":1,"totalUpdatedColumns":1,"totalUpdatedCells":1,"totalUpdatedSheets":1,"responses":[{"updatedRange":"Sales!F3",...}]}, "rich_text_update": {"spreadsheetId":"...","replies":[{}]}}` — both results now present, confirming the fix. `get_sheet_data(include_grid_data=True)` on F3:G3 confirmed F3 `userEnteredValue.stringValue` = "PlainValue" and G3 `userEnteredValue.stringValue` = "Link" with `hyperlinkDisplayType: LINKED` and `hyperlink` = "https://example.com/g3" — both cells still correct with the new per-cell `values.batchUpdate` write path. 🔍 Visual check still blocked by the chart-pollution limitation.

**Result (2026-09-04) ✅ PASS**
Return = {values_update:{...responses:[{updatedRange:"Sales!F3"}]}, rich_text_update:{...}} — both present; F3 "PlainValue"/PLAIN_TEXT via per-cell values.batchUpdate; G3 "Link"/LINKED, link.uri "https://example.com/g3". Visual blocked by chart pollution

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — One call returned `{"values_update": {...responses:[{updatedRange:"Sales!F3"}]}, "rich_text_update": {replies:[{}]}}`, both present; plain write scoped to F3 only. Read-back: F3 "PlainValue" (PLAIN_TEXT); G3 "Link", hyperlinkDisplayType LINKED, hyperlink https://example.com/g3. Same screenshot (tc-w33.png): G3 blue/underlined, F3 plain.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — One call returned `{"values_update": {…responses:[{updatedRange:"Sales!F3"}]}, "rich_text_update": {replies:[{}]}}`; plain write scoped to F3. Read-back: F3 "PlainValue"; G3 "Link", hyperlinkDisplayType LINKED, `hyperlink` https://example.com/g3. Same screenshot (tc-w33.png, URL-verified): G3 blue/underlined, F3 plain.

---

### TC-W35: Rich-text run missing "text" key returns an error

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range F4, with a malformed rich-text cell: a run list containing only `{\"hyperlink\": \"https://example.com\"}` with no `text` key"

**Checks**
- Returns `{"error": ...}` naming the missing `text` key
- No write occurs — F4 is unchanged (neither the plain-value pass nor the batchUpdate pass fires)

**Result (2026-07-19) ✅** — Returned `{"error": "Rich-text cell runs must be dicts with a 'text' key, e.g. {'text': ..., 'hyperlink': ...}"}`. Follow-up `get_sheet_data` on F4 confirmed no write occurred (empty). Note: this test only covers a *missing* `text` key — it does not cover a *present-but-wrong-type* `text` value (e.g. `{"text": None, ...}` or `{"text": 123, ...}`), which code review found crashes with an unhandled `TypeError` instead of returning this same graceful error (see PR comment).

**Result (2026-09-04) ✅ PASS**
Run `{"hyperlink":...}` no text → {"error":"Rich-text cell runs must be dicts with a string 'text' key..."}; F4 not written (came back as empty cell entry)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Returned `{"error": "Rich-text cell runs must be dicts with a string 'text' key, ..."}`; F4 empty on read-back.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"error": "Rich-text cell runs must be dicts with a string 'text' key, …"}`; F4 empty on read-back.

---

### TC-W36: Rich-text run offsets after an astral-plane character (emoji) ⚠️ destructive

**Background:** Sheets API `TextFormatRun.startIndex` counts UTF-16 code units, not Python characters — an emoji outside the Basic Multilingual Plane is 2 units. A run offset computed with plain `len()` would land the hyperlink one character early.

**Prompt**
**Playwright: required**
> "In the Sales sheet of {SPREADSHEET_ID}, write cell F5 using `update_cells` with a two-run rich-text cell: first run text is a single 🚀 emoji with no hyperlink, second run text is 'link' hyperlinked to https://example.com"

**Checks**
- `textFormatRuns`'s second entry has `startIndex: 2` (the emoji occupies 2 UTF-16 units), not `1`
- 🔍 Visual check: the hyperlink underline/color starts exactly at "link", not one character into the emoji

**Result (2026-07-19) ✅** — `get_sheet_data(include_grid_data=True)` on F5 confirmed `userEnteredValue.stringValue` = "🚀link", `textFormatRuns[1].startIndex` = 2 (not 1) with `format.link.uri` = "https://example.com". `_utf16_len` correctly accounts for the emoji's UTF-16 surrogate pair. 🔍 Visual check blocked by the same chart-pollution limitation as TC-W33.

**Result (2026-09-04) ✅ PASS**
F5 stringValue "🚀link"; textFormatRuns[1].startIndex = 2 (emoji = 2 UTF-16 units), not 1; link.uri present. Visual blocked by chart pollution

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Spot-check after the `_utf16_len` refactor** (moved from `docs_content.md`, #1060): `sheets/helpers.py`'s `_utf16_len` now delegates to the same shared `utf16_len` helper (behavior-preserving, no logic change) rather than duplicating it. A regression spot-check of this case was skipped in the round that made the refactor: the live sandbox's `ENABLED_TOOLS` included `update_cells` but not `get_sheet_data`, so a rich-text write couldn't be read back to confirm `textFormatRuns[1].startIndex`. Worth a real spot-check next time a sandbox with read-back access is available; low risk given the change is a pure delegation.

**Result (2026-10-17) ⏳ pending — v0.9.2 release pass**
The spot-check was recorded as pending in `docs_content.md`'s v0.9.2 record. TC-W36 itself passed in the same pass (Run 2, kai-oauth, above), and the 2026-10-19 result below covers the spot-check.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Run in a throwaway spreadsheet in the run folder, not the fixture. `update_cells` F5 [🚀, link→example.com]; `get_sheet_data(include_grid_data)` showed stringValue "🚀link" and textFormatRuns[1].startIndex 2 with link.uri set. Visual check not done. Sheet trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — F5 stringValue "🚀link"; textFormatRuns[1].startIndex 2 with link.uri https://example.com. Same screenshot (tc-w33.png): the underline starts at "link", the 🚀 is not underlined.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — F5 stringValue "🚀link"; textFormatRuns[1].startIndex 2, link.uri https://example.com. Same screenshot (tc-w33.png, URL-verified): underline starts at "link"; 🚀 not underlined.

---

### TC-W37: Rich-text run with a wrong-typed "text" value returns an error, not a crash

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range F6, with a malformed rich-text cell: a run list containing `{\"text\": null, \"hyperlink\": \"https://example.com\"}`"

**Checks**
- Returns `{"error": ...}` — does not raise/crash (a prior version only checked `"text"` was present, not that it was a string, and crashed with an unhandled `TypeError` on a non-string value)
- No write occurs — F6 is unchanged

**Result (2026-07-20) ✅** — Returned `{"error": "Rich-text cell runs must be dicts with a string 'text' key, e.g. {'text': ..., 'hyperlink': ...}"}`, no crash. Follow-up `get_sheet_data` on F6 confirmed no write occurred (absent from the response entirely, same as an untouched row).

**Result (2026-09-04) ✅ PASS**
`{"text": null,...}` → {"error":"...string 'text' key..."}; no crash; F6 untouched

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `{"text": null, ...}` → `{"error": "...string 'text' key..."}`, no crash; F6 empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"text": null, …}` → `{"error": "…string 'text' key…"}`, no crash; F6 empty.

---

### TC-W38: Empty rich-text run list returns an error, not a silent blank

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range F7, passing `[]` (an empty list) as F7's cell value"

**Checks**
- Returns `{"error": ...}` — an empty run list is rejected up front
- No write occurs — F7 is unchanged (a prior version treated `[]` as a valid zero-run rich-text cell and silently blanked it)

**Result (2026-07-20) ✅** — Returned `{"error": "Rich-text cell runs list cannot be empty"}`. Follow-up `get_sheet_data` on F7 confirmed no write occurred.

**Result (2026-09-04) ✅ PASS**
`[]` as cell value → {"error":"Rich-text cell runs list cannot be empty"}; F7 untouched

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `[[[]]]` → `{"error": "Rich-text cell runs list cannot be empty"}`; F7 empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `[[[]]]` → `{"error": "Rich-text cell runs list cannot be empty"}`; F7 empty.

---

### TC-W39: Empty `data` returns an error, not a silent no-op

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range F8, with `data` set to an empty list `[]`"

**Checks**
- Returns `{"error": "data cannot be empty"}`
- No API call is made and the spreadsheet is unchanged

**Result (2026-07-20) ✅** — Returned `{"error": "data cannot be empty"}`. Follow-up `get_sheet_data` on F8 confirmed no write occurred.

**Result (2026-09-04) ✅ PASS**
data=[] → {"error":"data cannot be empty"}; no write

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `data=[]` → `{"error": "data cannot be empty"}`; F8 empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `data=[]` → `{"error": "data cannot be empty"}`; F8 empty.

---

### TC-W40: Invalid A1 notation range returns a clean error, not a raw exception (issue #747)

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range `Sheet1!F9`, with `data` set to `[[\"plain\", [{\"text\": \"link\", \"hyperlink\": \"https://example.com\"}]]]` (a mixed plain + rich-text call)"

**Checks**
- Returns `{"error": "Invalid A1 notation: 'Sheet1!F9'"}` (the range is quoted in the message) — a sheet-qualified range isn't valid A1 notation for the `range` param, which expects only the cell range (the `sheet` param already supplies the sheet name)
- No `values().batchUpdate()` or `spreadsheets().batchUpdate()` call is made — F9 is unchanged
- Before this fix, `_parse_a1_notation`'s `ValueError` propagated uncaught through the async tool to the MCP client instead of this `{"error": ...}` shape
- QA round 1 found `update_cells` parsed `range` twice (once in the mixed-cell branch, once again in the rich-text branch) whenever both cell kinds were present in the same call — harmless but redundant, since the first parse already returns on failure before the second is ever reached. Fixed by parsing once, up front, whenever `rich_text_cells` is non-empty (the exact condition under which either branch needs it), and reusing the result — `update_cells` now has exactly one `_parse_a1_notation_or_error` call site, not two.

**Cleanup:** none — no write occurred.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Error text now repr-quotes the range ('Sheet1!F9'); TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `range="Sheet1!F9"` mixed call → `{"error": "Invalid A1 notation: 'Sheet1!F9'"}`; F9 empty. (Check text shows the range quoted, which now matches.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `range="Sheet1!F9"` mixed call → `{"error": "Invalid A1 notation: 'Sheet1!F9'"}`; F9 empty.

---

### TC-W43: Out-of-bounds rich-text index returns a clean error, not a raw exception (issue #757)

**Background:** `_parse_a1_notation_or_error` (TC-W40) only validates A1 *syntax* — it can't know the sheet's real grid bounds. Unlike the values API (which auto-expands the grid on write), `updateCells`' `range` request field doesn't, so a syntactically-valid but out-of-bounds row/column still reaches the API raw. QA round 1 on PR #764 found this branch's `spreadsheets().batchUpdate()` call was left unwrapped.

**Prompt**
> "Call `update_cells` on {SPREADSHEET_ID}'s Sales sheet, range F10000000 (10 million), with `data` set to `[[[{\"text\": \"x\"}]]]` (a single rich-text cell)"

**Checks**
- Returns `{"error": "<HttpError text>"}` — not a raw exception
- No values are written (F10000000 is well beyond the sheet's actual grid — adjust the row number upward if the fixture sheet's grid has been resized since this was written, the point is triggering the API's own out-of-bounds rejection)

**Cleanup:** none — no write occurred.

**Result (2026-09-18) ✅ PASS** — `update_cells(spreadsheet_id, sheet="Sales", range="F10000000", data=[[[{"text": "x"}]]])` returned `{"error": "<HttpError 400 ... Range (Sales!F10000000) exceeds grid limits. Max rows: 996, max columns: 28 ...>"}`, not a raw exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — F10000000 → `{"error": "<HttpError 400 ... Range (Sales!F10000000) exceeds grid limits. Max rows: 996, max columns: 28>"}`; nothing written.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — F10000000 → `{"error": "<HttpError 400 … Range (Sales!F10000000) exceeds grid limits. Max rows: 996, max columns: 28>"}`; nothing written.

---

### TC-W44: Mixed call — one branch's HttpError doesn't drop the other branch's result (issue #757, unit test)

**Background:** A mixed call makes two independent API calls (issue #380's own design — neither result should be silently dropped if the other fails). QA round 1 on PR #764 flagged that a naive fix wrapping each branch (returning the failing branch's error immediately) would have violated that exact contract by dropping the *other* branch's already-successful result. Fixed by storing each branch's outcome under its own `values_update`/`rich_text_update` key instead of short-circuiting — the plain-cell batchUpdate and rich-text `updateCells` batchUpdate are now each independently caught, and the branch that follows still runs regardless of whether the one before it failed.

Not written as a live prompt: reliably forcing one specific branch to fail while the other succeeds in a *live* mixed call (e.g. via an out-of-bounds index) isn't something this pass could confirm reproduces deterministically for both directions without risking an inaccurate Checks section — see `test_mixed_cells_rich_text_httperror_preserves_plain_success` and `test_mixed_cells_plain_httperror_still_attempts_rich_text` (`tests/sheets/test_data.py::TestUpdateCells`) for both directions, mocked.

**Checks (unit test)**
- Rich-text branch raises `HttpError`, plain branch already succeeded → response is `{"values_update": <plain success>, "rich_text_update": {"error": ...}}`, not a bare error that drops the plain result
- Plain branch raises `HttpError` → the rich-text `spreadsheets().batchUpdate()` call is still made (not skipped) and its own success is preserved under `rich_text_update`; response is `{"values_update": {"error": ...}, "rich_text_update": <rich-text success>}`
- Covered by `test_mixed_cells_rich_text_httperror_preserves_plain_success`, `test_mixed_cells_plain_httperror_still_attempts_rich_text` in `TestUpdateCells`

**Result (2026-09-18) ✅ PASS** — `uv run python -m pytest tests/sheets/test_data.py -q`: both unit tests pass, confirming neither branch's result is dropped in either direction.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Unit-level: `uv run python -m pytest tests/sheets/test_data.py -k "mixed_cells_rich_text_httperror_preserves_plain_success or mixed_cells_plain_httperror_still_attempts_rich_text"` in Aziz's worktree: 2 passed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `uv run python -m pytest tests/sheets/test_data.py -k "mixed_cells_rich_text_httperror_preserves_plain_success or mixed_cells_plain_httperror_still_attempts_rich_text"` in Aziz's worktree @ c106f956: 2 passed.

---

## `batch_update_cells`

### TC-W06: Multiple ranges in one call

**Prompt**
> "In {SPREADSHEET_ID}, update two ranges at once: write 'Batch1' into Sales!A8 and 'Batch2' into Sales!A9"

**Checks**
- Both cells updated in a single operation
- A8 = Batch1, A9 = Batch2

**Result (2026-09-04) ✅ PASS**
batch_update_cells A8=Batch1, A9=Batch2 in one op

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: One `batch_update_cells(Sales, {A8:[[Batch1]], A9:[[Batch2]]})` call updated both cells (totalUpdatedCells 2). Re-read: A8=Batch1, A9=Batch2.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): one `batch_update_cells` call wrote A8=Batch1, A9=Batch2 (totalUpdatedCells 2).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — One `batch_update_cells({A8:[[Batch1]], A9:[[Batch2]]})` call, totalUpdatedCells 2; summary read showed A8=Batch1, A9=Batch2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — One `batch_update_cells({A8:[[Batch1]], A9:[[Batch2]]})`, totalUpdatedCells 2; re-read A8=Batch1, A9=Batch2.

---

### TC-W07: Ranges on the same sheet

**Prompt**
> "Update Sales!B8 to 999 and Sales!C8 to 888 in {SPREADSHEET_ID} in one batch call"

**Checks**
- Both cells updated correctly
- No conflict from writing multiple ranges to the same sheet

**Result (2026-09-04) ✅ PASS**
B8=999, C8=888 in one batch; no same-sheet conflict

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — One call B8=999, C8=888 (totalUpdatedCells 2); re-read shows both, no conflict.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — One call B8=999, C8=888 (totalUpdatedCells 2); re-read shows both.

---

### TC-W08: Empty ranges dict returns an error (issue #32)

**Background:** Sheets answers a `values().batchUpdate()` with no cells as a success that wrote nothing, so an empty call used to read as a write. Decided 2026-10-18 (#32): return `{"error": ...}`. The results below dated before that fix checked the old no-op behavior.

**Tool calls**
1. `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", range="A20:B20")` (baseline)
2. `batch_update_cells(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", ranges={})`
3. `batch_update_cells(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", ranges={"A20": [], "B20": [[]]})`
4. `get_sheet_data(spreadsheet_id={SPREADSHEET_ID}, sheet="Sales", range="A20:B20")`

**Checks**
- Calls 2 and 3 each return exactly `{"error": "ranges holds no cells to write"}`, not a bare `{"spreadsheetId": ...}`
- Call 4 returns the same values as call 1

**Cleanup:** none (no write occurred).

**Result (2026-09-04) ✅ PASS**
Empty ranges {} → {"spreadsheetId":"..."} bare, no error, no values write (no-op)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `ranges={}` → `{"spreadsheetId": "..."}`, no error (no-op). Product decision: no-op, not error. *(Superseded: #32 decided on 2026-10-18 that empty input returns an error.)*

**Result (2026-12-01) ❌ FAIL — PR #1708 QA round 1 (Sky), head `d9851855`, mcp-gee-sweet-sky** — Baseline `get_sheet_data(Sales, A20:D21)` → `values: []`. Call 1 (`ranges={}`) → `{"error": "ranges cannot be empty"}`. Call 2 (`{"A20": [], "B20": [[]]}`) → `{"error": "ranges cannot be empty"}`. Call 3: A20:B20 still empty, so nothing was written. Both refusals happen before any write, but call 2's message is wrong: that dict has two keys, so it isn't empty. Sent back on PR #1708 to reword the message. Probe beyond the checks: `{"D20": [], "D21": [["qa-probe"]]}` wrote D21 (`totalUpdatedCells: 1`). Sheets accepted the empty D20 ValueRange and listed it in `responses` with no counts. D21 was then cleared, and A20:D21 read back empty.

**Result (2026-12-01) ✅ PASS — PR #1708 QA round 2 (Sky), head `33310b3a`, mcp-gee-sweet-sky** — Call 1 (baseline) → `values: []`. Call 2 (`ranges={}`) → `{"error": "ranges holds no cells to write"}`. Call 3 (`{"A20": [], "B20": [[]]}`) → `{"error": "ranges holds no cells to write"}`. Call 4 → `values: []`, the same as call 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — Call 1 baseline A20:B20 `values: []`. Call 2 `ranges={}` → `{"error": "ranges holds no cells to write"}`. Call 3 `{"A20": [], "B20": [[]]}` → same error. Call 4 `values: []`, same as call 1.

---

### TC-W09: Cache invalidated after batch write

**Prompt**
> "Batch update Sales!A8 to 'dirty' in {SPREADSHEET_ID}, then immediately summarize the spreadsheet"

**Checks**
- Summary reflects A8 = 'dirty'
- Confirms `sheet_data_cache.mark_dirty` is called for `batch_update_cells`


**Result (2026-09-04) ✅ PASS**
batch A8="dirty" then summary reflects "dirty" — mark_dirty fired

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Warmed summary showed A8 "Batch1"; `batch_update_cells(A8=dirty)`; next summary showed "dirty". mark_dirty inferred from the fresh read.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — Warm summary (rows_to_fetch=10) showed A8 "Batch1"; `batch_update_cells(A8=dirty)`; next summary showed "dirty".

### TC-W47: Trailing empty-array rows are normalized

_Was TC-W10 until #1674, when another case kept that ID._

**Prompt**
> "In {SPREADSHEET_ID}, batch update Sales!A8:B10 with these values: row 1 is ['hello', 'world'], rows 2 and 3 are empty (no data). Check that updatedRange in the response covers all three rows (A8:B10), not just the first."

**Checks**
- `updatedRange` in the response is `Sales!A8:B10`, not `Sales!A8:B8`
- Rows A9 and A10 are cleared (blank) in the sheet
- No duplicate row appended after the write

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"A8:B10": [["hello","world"],[],[]]}` → updatedRange `Sales!A8:B10`, updatedCells 6. Re-read A7:D12: row 8 hello/world, A9 (was "Batch2") and A10 blank, no appended duplicate row.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — On a copy of the fixture spreadsheet, with A9:B10 filled first: `updatedRange` `Sales!A8:B10`, 6 cells. Re-read: row 8 is `hello`/`world`, rows 9 and 10 are blank, and nothing was appended.

---

### TC-W42: Malformed range key returns a clean error, not a raw exception (issue #757)

**Background:** QA round 1 on PR #764 found `batch_update_cells` had the identical unvalidated-raw-range-string gap as the rest of `data.py` — the ranges dict's own keys are handed straight to `values().batchUpdate()` with no local validation, left unwrapped by the PR's first pass since the issue's own list didn't name this tool explicitly.

**Prompt**
> "Batch update {SPREADSHEET_ID}'s Sales sheet with ranges `{\"!!!BadRange!!!\": [[\"x\"]]}`"

**Checks**
- Returns `{"error": "<HttpError text>"}` — not a raw exception propagating to the client
- No values are written (call fails before the API mutates anything)

**Cleanup:** none — no write occurred.

**Result (2026-09-18) ✅ PASS** — `batch_update_cells(spreadsheet_id, sheet="Sales", ranges={"!!!BadRange!!!": [["x"]]})` returned `{"error": "<HttpError 400 ... Unable to parse range: Sales!!!!BadRange!!! ...>"}`, not a raw exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `{"!!!BadRange!!!": [["x"]]}` → `{"error": "<HttpError 400 ... Unable to parse range: Sales!!!!BadRange!!!>"}`; sheet data unchanged on re-read.

(Between add_rows/add_columns cases the inserted rows/columns were removed with a raw deleteDimension so each case started from the canonical layout.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"!!!BadRange!!!": [["x"]]}` → `{"error": "<HttpError 400 … Invalid data[0]: Unable to parse range: Sales!!!!BadRange!!!>"}`; no write.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `batch_update_cells(sheet="Sales", ranges={"!!!BadRange!!!": [["x"]]})` → `{"error":"<HttpError 400 … Invalid data[0]: Unable to parse range: 'Sales'!!!!BadRange!!!>"}`, not a raw exception; Sales re-read unchanged.

---

## `add_rows_or_columns` (rows)

### TC-W10: Add row at beginning (no position specified)

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 1 row at the very beginning of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=1)`"

**Checks**
- New blank row appears above the current row 1 (headers pushed to row 2)
- `inheritFromBefore=False` (inserting at index 0 — no row above to inherit from; `TestRowsOrColumnsTools::test_add_defaults_to_the_beginning_without_inheriting`)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_rows(Sales, 1)` → row 1 blank, "Product" header now row 2. inheritFromBefore=False per code (structure.py:896, `start_row is not None and start_row > 0`); not separately observable live.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `add_rows(Sales, 1)` (deprecated alias, still listed) → row 1 blank, "Product" header in row 2. inheritFromBefore=False is code-level (index 0 has no row above), not separately observable.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a copy of Sales (`KitW`), `add_rows_or_columns(dimension="rows", count=1)` → row 1 blank, Product header in row 2, data below it unchanged. `inheritFromBefore=False`: the new row's cells took the header's LEFT alignment (the row after it), and `test_add_defaults_to_the_beginning_without_inheriting` passes. Row removed after.

---

### TC-W11: Add row at explicit position ⚠️ destructive

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 1 row after row 3 of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=1, start=3)`"

**Checks**
- New blank row at position 4
- Existing rows 4–6 shifted down

**Result (2026-09-04) ✅ PASS**
add 1 row start_row=3 → inserted, data shifted, formulas auto-adjusted; rowCount +1

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_rows(count=1, start_row=3)` → row 4 blank, Donut/Gizmo/Totals shifted to rows 5–7.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — (layout restored first) `add_rows(count=1, start_row=3)` → row 4 blank; Donut/Gizmo/Totals shifted to rows 5–7; Totals formulas auto-adjusted to `=SUM(B2:B6)`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On `KitW` (layout restored), `start=3` → row 4 blank; Donut/Gizmo/Totals shifted to rows 5–7, Totals formulas auto-adjusted to `=SUM(B2:B6)`. Row removed after.

---

### TC-W12: start=0 — inheritFromBefore=False

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 1 row at position 0 (the very first row) of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=1, start=0)`"

**Checks**
- Row inserted at the top
- `inheritFromBefore` is False (0 is not > 0)
- 🔍 **Product decision:** is `start=0` meaningfully different from `start=None`?

**Result (2026-09-04) ✅ PASS**
add 1 row start_row=0 → inserted at top, same as no-position. inheritFromBefore request shape unit-level

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `start_row=0` → blank row 1, header to row 2: same result as no position. inheritFromBefore=False per code (structure.py:896). Product decision: start_row=0 and None behave identically.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `start_row=0` inserted another blank row at the top (header moved from row 2 to row 3): same as no position. 🔍 start_row=0 and None behave identically.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `start=0` → blank row 1, header to row 2: the same result as no position. Its cells took the header's LEFT alignment, from the row after (inheritFromBefore False). 🔍 `start=0` and `None` behave identically.

---

### TC-W13: start=1 — inheritFromBefore=True

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 1 row at position 1 in the Sales sheet of {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=1, start=1)`"

**Checks**
- Row inserted at index 1 (after the first row)
- `inheritFromBefore=True` — new row inherits formatting from row above

**Result (2026-09-04) ✅ PASS**
add 1 row start_row=1 → inserted at index 1; inheritFromBefore=True request shape unit-level (reply is {replies:[{}]})

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `start_row=1` → blank row 2. Live evidence of inheritance: new B2 has userEnteredFormat horizontalAlignment LEFT (from header B1), while the Widget row's B has RIGHT + number format, so the row inherited from the row above.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `start_row=1` → blank row 2. New row's cells have userEnteredFormat horizontalAlignment LEFT (from header row 1); the Widget row's B–D have RIGHT + NUMBER, so it inherited from the row above.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `start=1` → blank row 2 whose cells have LEFT alignment from the header row above, while Widget's B–D are RIGHT, so it inherited from the row before. Row removed after.

---

### TC-W14: Add multiple rows at once

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 5 blank rows at the end of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=5, start=<the sheet's current row count>)`"

**Checks**
- 5 new rows appear
- Existing data unchanged

**Result (2026-09-04) ✅ PASS**
add 5 rows start_row=1004 (end) → rowCount 1004→1009; existing data unshifted

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_rows(count=5, start_row=996)` (end) → rowCount 996→1001; data rows unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `add_rows(count=5, start_row=996)` (end) succeeded; with TC-W16 after it rowCount went 996→2001 (996+5+1000). Data rows 1–6 unchanged.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `count=5, start=996` (KitW's row count) → used range grew to A1:AB1001; data rows 1–6 unchanged.

---

### TC-W15: Invalid sheet name

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"NoSuchSheet\", dimension=\"rows\", count=1)` and report the raw result"

**Checks**
- Returns `{"error": ...}` without calling the Sheets API
- Does not throw an unhandled exception

**Result (2026-09-04) ✅ PASS**
add row to "NoSuchSheet" → {"error":"Sheet 'NoSuchSheet' not found"}, no API call, no exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `{"error": "Sheet 'NoSuchSheet' not found"}`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"error": "Sheet 'NoSuchSheet' not found"}`, no exception.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `add_rows_or_columns(sheet="NoSuchSheet", dimension="rows", count=1)` → `{"error":"Sheet 'NoSuchSheet' not found"}`, no exception.

---

### TC-W16: Large count value

Moved to `add_rows_or_columns` by #1621: `add_rows` was removed.

**Prompt**
> "Add 1000 rows to the Sales sheet in {SPREADSHEET_ID}, at the end so the copy stays usable: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"rows\", count=1000, start=<the sheet's current row count>)`"

**Checks**
- Succeeds or returns a clear API limit error
- 🔍 **Product decision:** should the tool cap `count` to prevent accidental large inserts?

**Result (2026-09-04) ✅ PASS**
add 1000 rows → succeeds, no cap enforced, no API-limit error. Tool does not cap count

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_rows(count=1000, start_row=1001)` succeeded (rowCount → 2001), no cap, no API error. Inserted at the end rather than the default top to keep the copy usable. Product decision: tool doesn't cap count.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `add_rows(count=1000, start_row=1001)` succeeded (rowCount → 2001), no cap, no API error. Inserted at the end to keep the copy usable. 🔍 Tool doesn't cap count.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `count=1000, start=1001` on KitW → succeeded, grid now A1:AB2001, data rows unchanged; no cap and no API error. 🔍 The tool doesn't cap `count`. KitW deleted after.

---

## `add_rows_or_columns` (columns)

### TC-W17: Add column at beginning (no position specified)

Moved to `add_rows_or_columns` by #1621: `add_columns` was removed.

**Prompt**
> "Add 1 column at the very beginning of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", count=1)`"

**Checks**
- New blank column A; existing columns shift right (Product moves to B)
- `inheritFromBefore=False`

**Result (2026-09-04) ✅ PASS**
add 1 col, no position → blank col A; Product shifted to B

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_columns(Sales, 1)` → A blank, Product in B.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `add_columns(Sales, 1)` (deprecated alias) → A blank, Product in B.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a fresh copy (`KitWC`), `add_rows_or_columns(dimension="columns", count=1)` → A blank, Product in B.

---

### TC-W18: start=0 — inheritFromBefore=False

Moved to `add_rows_or_columns` by #1621: `add_columns` was removed.

**Prompt**
> "Add 1 column at position 0 of the Sales sheet in {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", count=1, start=0)`"

**Checks**
- Column inserted at the leftmost position
- `inheritFromBefore` is False

**Result (2026-09-04) ✅ PASS**
add 1 col start_column=0 → inserted leftmost

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `start_column=0` → another blank leftmost column (Product moved to C). inheritFromBefore=False per code (structure.py:962).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `start_column=0` → another blank leftmost column (Product moved to C). inheritFromBefore=False is code-level.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `start=0` → another blank leftmost column, Product moved to C. inheritFromBefore False is in the request builder (`test_add_defaults_to_the_beginning_without_inheriting` covers the `start=None` form; 0 takes the same branch). Columns removed after.

---

### TC-W19: start=1 — inheritFromBefore=True

Moved to `add_rows_or_columns` by #1621: `add_columns` was removed.

**Prompt**
> "Add 1 column at position 1 in the Sales sheet of {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", count=1, start=1)`"

**Checks**
- Column inserted after column A
- `inheritFromBefore=True`

**Result (2026-09-04) ✅ PASS**
add 1 col start_column=1 → inserted after A; inheritFromBefore request shape unit-level

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — (after restoring) `start_column=1` → blank B, Q1 in C. Live evidence: new B2 has no number format/RIGHT alignment (C2 "100" has both) and B's width is 52 px like A's, so it inherited from the column before.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — (after restoring) `start_column=1` → blank B, Q1 in C. New B2 has no number format/alignment (like A2) while C2 "100" has RIGHT + NUMBER, and B's width is 52 px like A's: inherited from the column before.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `start=1` → blank B, Q1 in C. New B has width 52 px like A (C is 28), B2 has no number format or alignment like A2 while C2 has RIGHT + NUMBER: inherited from the column before. Column removed after.

---

### TC-W20: Add multiple columns

Moved to `add_rows_or_columns` by #1621: `add_columns` was removed.

**Prompt**
> "Add 3 columns at position 2 in the Sales sheet of {SPREADSHEET_ID}: call `add_rows_or_columns(spreadsheet_id={SPREADSHEET_ID}, sheet=\"Sales\", dimension=\"columns\", count=3, start=2)`"

**Checks**
- 3 new blank columns inserted at the correct position
- Existing columns shifted right

**Result (2026-09-04) ✅ PASS**
add 3 cols start_column=2 → 3 blank cols inserted, data shifted right (Product ended at col G after W17–W20)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `add_columns(count=3, start_column=2)` → C, D, E blank; Q1/Q2/Q3 moved to F/G/H.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — (after restoring) `add_columns(count=3, start_column=2)` → C, D, E blank; Q2/Q3 moved to F/G (Product/Q1 stay A/B). Columns removed afterward.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `count=3, start=2` → Product, Q1, then C–E blank, Q2/Q3 moved to F/G. KitWC deleted after.

---

## `batch_update` (raw passthrough)

### TC-W21: Add a sheet via raw request

**Prompt**
> "Use a raw batch update on {SPREADSHEET_ID} to add a new sheet called 'RawAdded'"

**Checks**
- New sheet 'RawAdded' appears in the spreadsheet
- Response includes the new sheet's properties

**Result (2026-09-04) ✅ PASS**
raw addSheet "RawAdded" → created; reply has full properties (sheetId 914226533, title, index)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — raw addSheet "RawAdded" → reply carries full properties (sheetId 334791919, title, index 3, gridProperties); list_sheets includes it.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — raw addSheet "RawAdded" → reply has full properties (sheetId 1062928309, title, index 3, gridProperties); list_sheets includes it.

---

### TC-W22: Rename a sheet via raw request

**Prompt**
> "Use a raw batch update to rename the 'Empty' sheet to 'RawRenamed' in {SPREADSHEET_ID}"

**Checks**
- Sheet formerly called 'Empty' is now 'RawRenamed'
- `list_sheets` reflects the new name

**Result (2026-09-04) ✅ PASS**
raw updateSheetProperties rename Empty(sheetId 1225372232)→RawRenamed; list_sheets reflects it

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — raw updateSheetProperties (sheetId 547522895, fields title) Empty → RawRenamed; list_sheets right after shows "RawRenamed" (structure cache invalidated).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — raw updateSheetProperties (sheetId 547522895, fields title) Empty → RawRenamed; list_sheets right after (structure cache warm from W21) shows "RawRenamed".

---

### TC-W23: Insert dimension via raw request

**Prompt**
> "Use a raw batch update on {SPREADSHEET_ID} to insert 2 rows at index 1 in the Sales sheet"

**Checks**
- 2 new rows appear at index 1
- Existing data shifts down

**Result (2026-09-04) ✅ PASS**
raw insertDimension 2 ROWS at index 1 in Sales → replies [{}]; data shifted down

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — raw insertDimension ROWS 1–3 → rows 2–3 blank, Widget moved to row 4. Rows removed again afterwards.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — raw insertDimension ROWS 1–3 → rows 2–3 blank, Widget moved to row 4. Rows removed afterward.

---

### TC-W24: Delete dimension — structure cache invalidated ⚠️ destructive

**Prompt**
> "Use a raw batch update to delete row 7 from the Sales sheet in {SPREADSHEET_ID}, then list the sheets"

**Checks**
- Row 7 deleted
- `list_sheets` call after reflects current state — not stale cache
- Confirms the structure cache bug fix: both `cache.mark_dirty` and `sheet_data_cache.mark_dirty` are called

**Result (2026-09-04) ✅ PASS**
raw deleteDimension row 7 (ROWS 6:7) → replies [{}]; subsequent list_sheets returns current state (no stale cache)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — After a warm summary (row 7 = CacheTest), raw deleteDimension ROWS 6–7 → replies [{}]; list_sheets returned the current sheet list and the next summary no longer had CacheTest (row 7 now "hello/world"), so the data cache was invalidated too. Cache-call confirmation inferred from fresh reads; server log not inspected.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — After a warm summary (row 7 = CacheTest), raw deleteDimension ROWS 6–7 → replies [{}]. Log at 14:59:23: `Marked cache dirty for <copy W>` and `Marked all sheet data dirty for <copy W>` (both caches). list_sheets returned current state; next summary no longer had CacheTest (row 7 now hello/world).

---

### TC-W25: Empty requests list

**Prompt**
> "Send a raw batch update to {SPREADSHEET_ID} with an empty requests list"

**Checks**
- Returns `{"error": "requests list cannot be empty"}` or similar
- Does not call the Sheets API

**Result (2026-09-04) ✅ PASS**
requests=[] → {"error":"requests list cannot be empty"}, no API call

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `{"error": "requests list cannot be empty"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"error": "requests list cannot be empty"}` (0.000 s in the access log: no API call).

---

### TC-W26: Non-dict item in requests

**Prompt**
> "Send a raw batch update to {SPREADSHEET_ID} with a requests list containing the string 'notadict'"

**Checks**
- Returns an `error` field
- Does not forward the malformed request to the API

**Result (2026-09-04) ✅ PASS**
requests=["notadict"] → MCP pydantic schema validation error ("Input should be a valid dictionary"); not forwarded to API. Caught at schema layer, not tool body

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `requests=["notadict"]` refused by the MCP schema layer ("Input should be a valid dictionary"); not forwarded to the API. (A tool error rather than an `error` field, same as prior passes.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `requests=["notadict"]` refused by the schema layer ("Input should be a valid dictionary"); not forwarded to the API (tool error, not an `error` field, as in prior passes).

---

### TC-W27: Invalid request structure

**Prompt**
> "Send a raw batch update to {SPREADSHEET_ID} with requests: [{\"unknownKey\": {}}]"

**Checks**
- API error propagates back — not a server crash
- Error message is from the Sheets API (unknown request type)

**Result (2026-09-04) ✅ PASS**
requests=[{"unknownKey":{}}] → HttpError 400 from Sheets API "Unknown name 'unknownKey'"; propagates, no server crash

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `[{"unknownKey": {}}]` → Sheets API HttpError 400 `Unknown name "unknownKey" at 'requests[0]': Cannot find field.` propagated as a tool error; server kept serving. Note: unlike the #757 tools in data.py, `batch_update` raises the HttpError rather than returning `{"error": ...}`; the case's checks accept that.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `[{"unknownKey": {}}]` → Sheets HttpError 400 `Unknown name "unknownKey" at 'requests[0]': Cannot find field.` propagated as a tool error; server kept serving. No cache invalidation logged for it (4xx skips). Side note: the access log records this call as status 500 although Google answered 400 (raised exception → 500); cosmetic, not a defect of the tool.

---

### TC-W28: Both caches marked dirty

**Prompt**
> "Use a raw batch update to add a sheet called 'CacheCheck' to {SPREADSHEET_ID}, then immediately list all sheets and summarize the spreadsheet"

**Checks**
- `list_sheets` includes 'CacheCheck' — structure cache was invalidated
- Summary reflects the new sheet — data cache was invalidated
- Confirms both `cache.mark_dirty` and `sheet_data_cache.mark_dirty` are called

**Result (2026-09-04) ✅ PASS**
raw addSheet "CacheCheck" then list_sheets includes it AND summary reflects it — both structure + data caches invalidated

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — raw addSheet "CacheCheck", then list_sheets includes CacheCheck and the summary lists a CacheCheck sheet (both caches were warm beforehand).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — With both caches warm, raw addSheet "CacheCheck"; list_sheets then included CacheCheck and the summary listed a CacheCheck sheet.

---

## `clear_values`

### TC-W29: Clear a specific range ⚠️ destructive

**Prompt**
> "Clear the values in cells A1:C5 of the Sales sheet in {SPREADSHEET_ID}, leaving formatting intact"

**Setup:** Confirm A1:C5 has values and formatting before clearing.

**Checks**
- Cells A1:C5 are empty (no values)
- Cell formatting (background color, borders, number format) is unchanged
- No `error` field

**Result (2026-06-21) ✅** A1:C5 cleared. `get_sheet_data` confirmed columns A–C rows 1–5 empty; column D (Q3) and row 6 (Totals) untouched. SUM formulas recalculated to 0 for cleared columns.

**Result (2026-09-04) ✅ PASS**
clear A1:C5 of Sales → A1:C5 empty; col D + row 6 untouched; B6/C6 SUM formulas recalc to 0, D6 still 705

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — Before: B2 = 100 with numberFormat NUMBER "0" + RIGHT alignment. `clear_values(Sales, A1:C5)` → clearedRange "Sales!A1:C5", no error. After: A1:C5 empty, column D and row 6 intact (B6/C6 SUMs now 0, D6 705); B2 keeps numberFormat "0" and RIGHT alignment.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — Before: B2 = 100 with numberFormat NUMBER "0" + RIGHT. `clear_values(Sales, A1:C5)` → clearedRange "Sales!A1:C5", no error. After: A1:C5 empty, column D and row 6 intact (B6/C6 now 0, D6 705); B2 keeps NUMBER "0" and RIGHT.

---

### TC-W30: Clear entire sheet ⚠️ destructive

**Prompt**
> "Clear all values from the Notes sheet in {SPREADSHEET_ID}"

**Checks**
- Sheet is empty (all cells blank)
- No `error` field
- Formatting preserved (not a full delete)

**Result (2026-06-21) ✅** `clear_values` called with no range on Notes & Misc. `get_sheet_data` returned `values: []`. No error field. `clearedRange: "'Notes & Misc'!A1:Z1000"`.

**Result (2026-09-04) ✅ PASS**
Full-sheet clear of 'Notes & Misc' via explicit range A1:Z1000 (no-range form blocked by Claude Code's local auto-mode classifier — harness gate, not the MCP tool). clearedRange returned, no error, formatting preserved

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `clear_values("Notes & Misc")` with no range → clearedRange "'Notes & Misc'!A1:Z1000", no error; sheet now has no values. The sheet and its grid/column widths remain (not deleted); it had no explicit cell formatting to preserve (compared against the untouched charts copy), so format preservation rests on TC-W29.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `clear_values("Notes & Misc")` with no range → clearedRange "'Notes & Misc'!A1:Z1000", no error; re-read `values: []`; tab still listed (not deleted). The tab has no explicit cell formatting to preserve; format preservation rests on TC-W29.

---

### TC-W31: Clear values — sheet name with spaces

**Prompt**
> "Clear cells B2:D4 from the 'Notes & Misc' sheet in {SPREADSHEET_ID}"

**Checks**
- Range string sent to API is `'Notes & Misc'!B2:D4` (sheet name single-quoted)
- Values cleared successfully

**Result (2026-06-21) ✅** `clearedRange` in response was `'Notes & Misc'!B2:D4` — single-quoting applied correctly. No error.

**Result (2026-09-04) ✅ PASS**
clear B2:D4 of 'Notes & Misc' → clearedRange "'Notes & Misc'!B2:D4" (sheet name single-quoted correctly)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — clearedRange "'Notes & Misc'!B2:D4" (quoted); "Setup complete" in B2 cleared, A2 kept.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — clearedRange "'Notes & Misc'!B2:D4" (quoted), no error. (Run before TC-W30.)

---

### TC-W32: Clear non-existent range — API behaviour

**Prompt**
> "Clear cells Z100:Z200 from the Sales sheet in {SPREADSHEET_ID}"

**Checks**
- API returns a `clearedRange` with an adjusted or empty range (no error — the API accepts out-of-bounds ranges)

**Result (2026-06-21) ✅** Response: `{"clearedRange":"Sales!Z100:Z200"}` — API accepted the out-of-bounds range and returned it as-is with no error.

**Result (2026-09-04) ✅ PASS**
clear Z100:Z200 of Sales → {"clearedRange":"Sales!Z100:Z200"} — out-of-bounds accepted, no error

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — `{"clearedRange": "Sales!Z100:Z200"}`, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"clearedRange": "Sales!Z100:Z200"}`, no error.

---

### TC-W41: Malformed range returns a clean error, not a raw exception (issue #757)

**Background:** `clear_values` had the same gap as TC-W05 — no local validation on the raw caller-supplied `range` string before handing it to `values().clear()`.

**Prompt**
> "Clear cells '!!!BadRange!!!' from the Sales sheet in {SPREADSHEET_ID}"

**Checks**
- Returns `{"error": "<HttpError text>"}` — not a raw exception propagating to the client
- No values are cleared (call fails before the API mutates anything)

**Cleanup:** none — no write occurred.

**Result (2026-09-18) ✅ PASS** — `clear_values(spreadsheet_id, sheet="Sales", range="!!!BadRange!!!")` returned `{"error": "<HttpError 400 ... Unable to parse range: Sales!!!!BadRange!!! ...>"}`, not a raw exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-oauth): every check matched; no classifier denials or timeouts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S4 on `jay`** — clean `{"error": "<HttpError 400 ... Unable to parse range ... BadRange ...>"}`, not a raw exception; nothing cleared.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard F on `mcp-gee-sweet-sa`** — `{"error": "<HttpError 400 … :clear … Unable to parse range: Sales!!!!BadRange!!!>"}`; nothing cleared.

---

## Cache invalidation for cancelled writes

### TC-W45: A Sheets write cancelled while in flight still lands, and its cache is invalidated on the cancel and again once it lands (#1265) ⚠️ requires-oauth ⚠️ destructive

**Background:** Same mechanism as `drive_files.md`'s TC-D301. No MCP client can cancel a tool call at a chosen point, so `scripts/qa_cancel_inflight_write.py` runs the checkout's own tool against the real APIs and cancels it while its first write request is held on its worker thread. The thread can't be stopped, so the write lands after the cancellation. The script prints every Sheets cache invalidation as `sheet data cache marked dirty for <id>` (headers and first rows, read by `get_multiple_spreadsheet_summary`) or `sheet structure cache marked dirty for <id>` (the tab list), each with `(write landed: yes|no)`, then waits for the held write to finish. Run it from the checkout under test with that checkout's OAuth token (`TOKEN_PATH`).

**Setup:**
1. `create_spreadsheet(title="TC-W45", folder_id={FOLDER_ID})`. Record `spreadsheetId` as `{SCRATCH}`. Its one tab is `Sheet1`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps**
1. `uv run python scripts/qa_cancel_inflight_write.py update_cells --spreadsheet-id {SCRATCH} --sheet Sheet1`
2. `uv run python scripts/qa_cancel_inflight_write.py create_sheet --spreadsheet-id {SCRATCH}`
3. `get_sheet_data(spreadsheet_id={SCRATCH}, sheet="Sheet1", range="A1")` and `list_sheets(spreadsheet_id={SCRATCH})`

**Checks**
- Both script steps print `cancelled <tool> while its write was in flight; the tool returned nothing` and end with `writes sent: 1; landed: 1`
- Step 1 prints `sheet data cache marked dirty for {SCRATCH} (write landed: no)`, then the same line with `(write landed: yes)`. Before #1265, neither line was printed
- Step 2 prints `sheet structure cache marked dirty for {SCRATCH} (write landed: no)`, then the same line with `(write landed: yes)`
- Step 3: `A1` holds `INFLIGHT1265` and the tab list includes `TC-1265 sheet` (both cancelled writes landed)
- If a step shows only `(write landed: yes)` lines, the write finished before the cancel reached the tool; re-run that step

**Cleanup:** `delete_file(file_id={SCRATCH})`.

**Result (2026-11-14) ✅ PASS — PR #1492 round 1 (Kit) @ 520a3830, OAuth on `mcp-gee-sweet-kit`, scratch spreadsheet on the Shared Drive** — step 1: `sheet data cache marked dirty … (write landed: no)`, `cancelled update_cells while its write was in flight; the tool returned nothing`, then `(write landed: yes)`, `writes sent: 1; landed: 1`. Step 2: the same sequence with `sheet structure cache marked dirty` and `create_sheet`. Step 3: `A1` = `INFLIGHT1265`; `list_sheets` → `["Sheet1", "TC-1265 sheet"]`. Each step passed on its first run. Scratch spreadsheet trashed.

**Result (2026-11-14) ✅ PASS — PR #1492 round 2 (Kit) @ 29d6297c, OAuth on `mcp-gee-sweet-kit`, scratch spreadsheet on the Shared Drive** — re-run after the `invalidating`/`execute_in_thread` change. Both script steps printed the same sequence as round 1 on their first run, ending `writes sent: 1; landed: 1`. Step 3: `A1` = `INFLIGHT1265`; `list_sheets` → `["Sheet1", "TC-1265 sheet"]`. Scratch spreadsheet trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Scratch spreadsheet `TC-W45` in the run folder (Shared Drive); script run from Aziz's worktree with its own OAuth token. Step 1: `sheet data cache marked dirty … (write landed: no)`, `cancelled update_cells while its write was in flight; the tool returned nothing`, then `(write landed: yes)`, `writes sent: 1; landed: 1`. Step 2: same sequence with `sheet structure cache marked dirty` and `create_sheet`. Step 3: A1 = `INFLIGHT1265`; list_sheets → `["Sheet1", "TC-1265 sheet"]`. Both steps passed on the first run.

---

## Tab names

### TC-W46: clear_values on a tab named like a cell reference clears that tab, not a cell of the first sheet (#1792)

**Background:** Before #1792, `clear_values(sheet="Q1")` with no `range` sent the bare range `Q1`, which Sheets reads as cell `Q1` of the first sheet: it returned `clearedRange: "Sheet1!Q1"`, erased that cell, and left the `Q1` tab untouched. Every tab name is now sent quoted.

**Setup:**
1. `create_spreadsheet(title="TC-W46", folder_id={FOLDER_ID})`. Record `spreadsheetId` as `{SCRATCH}`. Its one tab is `Sheet1`.
2. `create_sheet(spreadsheet_id={SCRATCH}, title="Q1")`
3. `update_cells(spreadsheet_id={SCRATCH}, sheet="Q1", range="A1:B2", data=[["q1-a", "q1-b"], ["q1-c", "q1-d"]])`
4. `update_cells(spreadsheet_id={SCRATCH}, sheet="Sheet1", range="Q1", data=[["marker-Sheet1-Q1"]])` (the cell a bare `Q1` names)

**Steps**
1. `clear_values(spreadsheet_id={SCRATCH}, sheet="Q1")`
2. `get_sheet_data(spreadsheet_id={SCRATCH}, sheet="Q1", range="A1:B2")`
3. `get_sheet_data(spreadsheet_id={SCRATCH}, sheet="Sheet1", range="Q1")`

**Checks**
- 1 returns `clearedRange` `'Q1'!A1:Z1000`, not `Sheet1!Q1`
- 2 returns no values: the `Q1` tab was cleared
- 3 still returns `[["marker-Sheet1-Q1"]]`: the first sheet's cell was not touched

**Cleanup:** `delete_file(file_id={SCRATCH})`.

**Result (2026-12-06) ✅ PASS — PR #1798 round 1 (Kit) @ 61501329, OAuth on `mcp-gee-sweet-kit`** — run on TC-R48's scratch spreadsheet, which already held this case's setup state. 1 → `clearedRange` `'Q1'!A1:Z1000`. 2 → `values: []`. 3 → `[["marker-Sheet1-Q1"]]`. Scratch spreadsheet trashed.

**Result (2026-12-06) ✅ PASS — PR #1798 round 2 (Kit) @ 9049ad3a, OAuth on `mcp-gee-sweet-kit`** — run on TC-R48's scratch spreadsheet. 1 → `clearedRange` `'Q1'!A1:Z1000`. 2 → `values: []`. 3 → range `Sheet1!Q1`, `[["marker-Sheet1-Q1"]]`. Scratch spreadsheet trashed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1792 re-check by Aziz @ e97e1ec5, same server and scratch spreadsheet as TC-R48** — 1 → `clearedRange` `'Q1'!A1:Z1000`. 2 → `'Q1'!A1:B2`, `values: []`. 3 → `Sheet1!Q1`, `[["marker-Sheet1-Q1"]]` still there. Scratch spreadsheet trashed.

**Result (2026-12-07) ✅ PASS — PR #1806 round 1 (Rio) @ 638967f4, on `mcp-gee-sweet-rio`, its own scratch spreadsheet on the Shared Drive, setup run as written** — 1 → `clearedRange` `'Q1'!A1:Z1000`. 2 → `'Q1'!A1:B2`, `values: []`. 3 → `Sheet1!Q1`, `[["marker-Sheet1-Q1"]]`. Scratch spreadsheet trashed.
