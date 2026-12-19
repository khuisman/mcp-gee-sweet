# Docs Tools — Tables — QA Test Cases

Source: `src/mcp_gee_sweet/tools/docs/tables.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute `{DOC_ID}` from `fixtures.local.md`.

These tools operate on document body indices. Use `get_doc_structure` first in any session to obtain current indices before calling insert/delete/style operations.

---

## `insert_doc_table`

### TC-DOC16: Insert a 2×3 table ⚠️ destructive
**Setup:** fetch structure; note a suitable insertion index (e.g. endIndex of a paragraph)

**Prompt**
**Playwright: required**
> "Insert a 2-row, 3-column table at index {N} in doc {DOC_ID}"

**Checks**
- Response includes `precedingParagraphIndex`, `tableStartIndex`, `tableEndIndex`, `rows: 2`, `columns: 3`
- `cells` list has 6 entries (rows × columns)
- Each cell has `row`, `col`, `startIndex`, `endIndex`, `paragraphStartIndex`
- `precedingParagraphIndex` = N, `tableStartIndex` = N + 1 (Docs API always inserts a required empty paragraph before the table; it cannot be deleted while the table exists)
- Re-fetch structure shows an empty paragraph at N, then the table at N + 1

**Cleanup:** delete `[precedingParagraphIndex, tableEndIndex]` in one range — this removes both the required preceding paragraph and the table body together

**Result (2026-06-20) ✅ PASS**
- Inserted 2×3 table at N=88. Response: `precedingParagraphIndex=88`, `tableStartIndex=89` (=N+1), `tableEndIndex=105`, `rows: 2`, `columns: 3`, 6 cells. All `paragraphStartIndex = startIndex + 1`. Re-fetch confirmed table at index 89.

**Result (2026-09-04) ✅ PASS**
insert 2x3 table at N=1: precedingParagraphIndex=1, tableStartIndex=2 (=N+1), tableEndIndex=18, rows:2, columns:3, 6 cells each with row/col/startIndex/endIndex/paragraphStartIndex. Re-fetch: empty para at 1, table at 2.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — On my fixture copy, `insert_doc_table(index=1, rows=2, columns=3)` returned precedingParagraphIndex=1, tableStartIndex=2, tableEndIndex=18, rows 2, columns 3, 6 cells each with row/col/startIndex/endIndex/paragraphStartIndex. Re-fetch: empty paragraph at 1 (inherits HEADING_1 from the paragraph it was split from, expected Docs behavior), table at 2. Screenshot `.playwright-mcp/S3/2026-11-08-tc-doc16.png` (URL-checked) shows a 2×3 table above "Test Document".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — On my fixture copy, `insert_doc_table(index=1, rows=2, columns=3)` → precedingParagraphIndex=1, tableStartIndex=2 (N+1), tableEndIndex=18, rows 2, columns 3, 6 cells each with row/col/startIndex/endIndex/paragraphStartIndex. Re-fetch: empty paragraph at 1 (inherits HEADING_1 from the split paragraph, Docs behavior), table at 2. Screenshot `L/shots/tc-doc16.png` (URL-verified) shows a 2×3 table above "Test Document".

---

### TC-DOC17: Cell indices usable for insert_doc_text ⚠️ destructive
**Setup:** insert a table (TC-DOC16); use the returned `cells[0].paragraphStartIndex`

**Prompt**
> "Insert text 'Cell content' at the paragraphStartIndex of cell [0,0] returned by the table insertion"

**Checks**
- Re-fetch shows 'Cell content' in row 0, col 0
- No index errors

**Cleanup:** delete table

**Result (2026-06-20) ✅ PASS**
- Used `cells[0].paragraphStartIndex = 92` from TC-DOC16. Inserted "Cell content" at index 92. Re-fetch: cell [0,0] `text: "Cell content"`. No index errors.

**Result (2026-09-04) ✅ PASS**
insert "Cell content" at cells[0].paragraphStartIndex=5; re-fetch cell[0,0] text "Cell content"; no index errors.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `insert_doc_text` at cells[0].paragraphStartIndex=5 → insertions 1; re-fetch cell [0,0] text "Cell content", other cells empty, no index error. Cleanup delete [1,30] succeeded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `insert_doc_text` at cells[0].paragraphStartIndex=5 → `{insertions: 1}`; re-fetch cell [0,0] text "Cell content", other cells empty, no index error. Cleanup `delete_doc_range [1,30]` succeeded.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `insert_doc_table` 2x2 at index 1, then `insert_doc_text` "Cell content" at the first cell's `paragraphStartIndex` returned `{insertions: 1}`; the re-fetch shows it in cell [0,0], no index errors.

---

## `insert_table_row_or_column` / `delete_table_row_or_column`: one side of a row or column (#146)

### TC-DOC61: (retired)

Retired by #1621: `insert_table_row` was removed. Inserting a row below an existing one is covered by TC-DOC262 step 2 (`insert_table_row_or_column` with `dimension="row"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Inserted 2×2 table; called `insert_table_row(row_index=0, insert_below=True)`. Response: `{docId, table_start_index, row_index: 0}`. Re-fetched structure showed 3 rows.

**Result (2026-09-04) ✅ PASS**
insert_table_row row_index=0 insert_below=True on 2x2 -> {docId, table_start_index:2, row_index:0}; re-fetch 3 rows.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 2×2 table at tableStartIndex 2; `insert_table_row(row_index=0)` → `{docId, table_start_index: 2, row_index: 0}`, no error. Re-fetch: rows 3. Screenshot `2026-11-08-tc-doc61.png` (URL-checked) shows a 3-row × 2-col table.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 2×2 at tableStartIndex 2 with "orig0"/"orig1" in col 0; `insert_table_row(row_index=0)` (deprecated alias, still listed; called as the case names it) → `{docId, table_start_index: 2, row_index: 0}`, no error. Re-fetch: 3 rows (orig0, empty, orig1). Screenshot `tc-doc61.png` (URL-verified) shows 3×2 table. Table deleted after.

---

### TC-DOC62: Insert a row above an existing row ⚠️ destructive
Moved to `insert_table_row_or_column` by #1621: `insert_table_row` was removed.

**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Call `insert_table_row_or_column(doc_id={DOC_ID}, dimension="row", table_start_index={tableStartIndex}, index=1, after=False)`"

**Checks**
- Call succeeds with no API error
- Re-fetch shows the table has 3 rows
- New row appears at row 1 (between original rows 0 and 1)

**Cleanup:** delete the table

**Result (2026-06-22) ✅ PASS** Inserted 2×2 table; called `insert_table_row(row_index=1, insert_below=False)`. Re-fetched structure showed 3 rows.

**Result (2026-09-04) ✅ PASS**
insert_table_row row_index=1 insert_below=False on 2x2; re-fetch 3 rows.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — Fresh 2×2 with "orig0"/"orig1" in col 0; `insert_table_row(row_index=1, insert_below=False)` → no error. Re-fetch: 3 rows, row 0 "orig0", row 1 empty (new), row 2 "orig1". Screenshot `2026-11-08-tc-doc62.png` shows the empty row between orig0 and orig1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 2×2 with orig0/orig1; `insert_table_row(row_index=1, insert_below=False)` → `{docId, table_start_index: 2, row_index: 1}`, no error. Re-fetch: 3 rows, row 0 "orig0", row 1 empty (new), row 2 "orig1". Screenshot `tc-doc62.png` (URL-verified, different heading id from DOC61's table so it's the new state) shows the empty row between orig0 and orig1.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `insert_table_row_or_column(dimension="row", index=1)`, inserting before row 1, returned `{docId, table_start_index, dimension: "row", index: 1}`; the table now has three rows with the empty one between the two original rows (export and tc-doc62.png, URL-verified).

---

### TC-DOC63: (retired)

Retired by #1621: `delete_table_row` was removed. Deleting a row is covered by TC-DOC262 step 4 (`delete_table_row_or_column` with `dimension="row"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Inserted 3-row table; called `delete_table_row(row_index=1)`. Response: `{docId, table_start_index, row_index: 1}`. Re-fetched structure showed 2 rows.

**Result (2026-09-04) ✅ PASS**
delete_table_row row_index=1 on 3-row -> {docId, table_start_index:2, row_index:1}; re-fetch 2 rows.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 3×2 table labeled r0/r1/r2; `delete_table_row(row_index=1)` → `{docId, table_start_index: 2, row_index: 1}`. Re-fetch: 2 rows, "r0" and "r2". Screenshot `2026-11-08-tc-doc63.png` shows r0/r2 only.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — 3×2 table labeled r0/r1/r2; `delete_table_row(row_index=1)` (deprecated alias) → `{docId, table_start_index: 2, row_index: 1}`. Re-fetch: 2 rows, "r0" and "r2". Screenshot `tc-doc63.png` (URL-verified) shows r0/r2 only.

---

### TC-DOC64: Insert a column to the right ⚠️ destructive
Moved to `insert_table_row_or_column` by #1621: `insert_table_column` was removed.

**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Call `insert_table_row_or_column(doc_id={DOC_ID}, dimension="column", table_start_index={tableStartIndex}, index=0)` (default `after=True`, to the right)"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, `table_start_index`, `dimension: "column"`, `index: 0`
- Re-fetch shows the table has 3 columns, the new empty one at column 1

**Cleanup:** delete the table

**Result (2026-06-22) ✅ PASS** Inserted 2×2 table; called `insert_table_column(column_index=0, insert_right=True)`. Response: `{docId, table_start_index, column_index: 0}`. Re-fetched structure showed 3 columns.

**Result (2026-09-04) ✅ PASS**
insert_table_column column_index=0 insert_right=True on 2x2 -> {docId, table_start_index:2, column_index:0}; re-fetch 3 columns.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 2×2 labeled c0/c1 in row 0; `insert_table_column(column_index=0)` → `{docId, table_start_index: 2, column_index: 0}`. Re-fetch: 3 columns, row 0 = c0, (new empty), c1. Screenshot `2026-11-08-tc-doc64.png` matches.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 2×2 labeled c0/c1 in row 0; `insert_table_column(column_index=0)` (deprecated alias) → `{docId, table_start_index: 2, column_index: 0}`. Re-fetch: 3 columns, row 0 = c0, (new empty), c1. Screenshot `tc-doc64.png` (URL-verified) matches.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Setup through a Markdown 2x2 table (c0|c1 over x|y). Column insert at index 0 returned `{docId, table_start_index, dimension: "column", index: 0}`; three columns, c0 | empty | c1 (export and tc-doc64.png, URL-verified).

---

### TC-DOC65: (retired)

Retired by #1621: `insert_table_column` was removed. Inserting a column to the left (`after=False`) is covered by TC-DOC262 step 3 (`insert_table_row_or_column` with `dimension="column"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Inserted 2×2 table; called `insert_table_column(column_index=1, insert_right=False)`. Re-fetched structure showed 3 columns.

**Result (2026-09-04) ✅ PASS**
insert_table_column column_index=1 insert_right=False on 2x2; re-fetch 3 columns.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 2×2 labeled c0/c1; `insert_table_column(column_index=1, insert_right=False)` → no error. Re-fetch: 3 columns, row 0 = c0, (new empty), c1. Screenshot `2026-11-08-tc-doc65.png` matches.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 2×2 labeled c0/c1; `insert_table_column(column_index=1, insert_right=False)` → `{docId, table_start_index: 2, column_index: 1}`, no error. Re-fetch: 3 columns, row 0 = c0, (new empty), c1. Screenshot `tc-doc65.png` (URL-verified; heading id h.fxpy1fdgofiv differs from DOC64's, so it's the new table) matches.

---

### TC-DOC66: (retired)

Retired by #1621: `delete_table_column` was removed. Deleting a column is covered by TC-DOC262 step 5 (`delete_table_row_or_column` with `dimension="column"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Inserted 2×3 table; called `delete_table_column(column_index=1)`. Response: `{docId, table_start_index, column_index: 1}`. Re-fetched structure showed 2 columns.

**Result (2026-09-04) ✅ PASS**
delete_table_column column_index=1 on 2x3 -> {docId, table_start_index:2, column_index:1}; re-fetch 2 columns.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 2×3 labeled c0/c1/c2; `delete_table_column(column_index=1)` → `{docId, table_start_index: 2, column_index: 1}`. Re-fetch: 2 columns, row 0 = c0, c2. Screenshot `2026-11-08-tc-doc66.png` matches.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — 2×3 labeled c0/c1/c2; `delete_table_column(column_index=1)` (deprecated alias) → `{docId, table_start_index: 2, column_index: 1}`. Re-fetch: 2 columns, row 0 = c0, c2. Screenshot `tc-doc66.png` (URL-verified) matches.

---

### TC-DOC67: API error returned gracefully (out of bounds row)
Moved to `delete_table_row_or_column` by #1621: `delete_table_row` was removed.

**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
> "Call `delete_table_row_or_column(doc_id={DOC_ID}, dimension="row", table_start_index={tableStartIndex}, index=99)`"

**Checks**
- Returns `{"error": "..."}` — does not raise an exception
- Error message references an API failure

**Result (2026-06-22) ✅ PASS** Called `delete_table_row(row_index=99)` on a 2×2 table. Returned `{"error": "..."}` with an API error message referencing an invalid row index. No exception raised.

**Result (2026-09-04) ✅ PASS**
delete_table_row row_index=99 -> {"error":"<HttpError 400 ... row index 99 should be less than the total number of rows 2>"}; no exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — On a 2×2 table, `delete_table_row(row_index=99)` returned `{"error": "<HttpError 400 ... deleteTableRow: The row index 99 should be less than the total number of rows 2.>"}`; no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — On the 2×2 left by DOC63, `delete_table_row(row_index=99)` returned `{"error": "<HttpError 400 ... deleteTableRow: The row index 99 should be less than the total number of rows 2.>"}`; no exception.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `delete_table_row_or_column(dimension="row", index=99)` on a 2-row table returned `{"error": "<HttpError 400 … The row index 99 should be less than the total number of rows 2.>"}`, no exception.

---

## `merge_table_cells` (#150)

### TC-DOC91: Merge a horizontal range of cells (colspan) ⚠️ destructive
**Setup:** insert a 2×3 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Merge cells in the table at index {tableStartIndex} in doc {DOC_ID} starting at row 0, column 0, spanning 1 row and 2 columns"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, `table_start_index`, `row_index: 0`, `column_index: 0`, `row_span: 1`, `column_span: 2`
- 🔍 Visual check in Google Docs: row 0's first two columns render as one wide cell; row 1 is unaffected
- Re-fetch `get_doc_structure` still reports 3 physical columns in row 0 (merge doesn't delete the covered cell, it only changes rendering)

**Cleanup:** delete the table

**Result (2026-07-14) ✅ PASS** Inserted a 2×3 table, called `merge_table_cells(table_start_index, row_index=0, column_index=0, row_span=1, column_span=2)`. Response matched exactly: `{"docId", "table_start_index", "row_index": 0, "column_index": 0, "row_span": 1, "column_span": 2}`. Playwright screenshot confirmed row 0's first two columns render as one wide cell while row 1 kept three separate cells. Re-fetched `get_doc_structure`: table still reported 3 physical columns in row 0 (cells at col 0, 1, 2 all present with distinct indices). Table deleted via `delete_doc_range`.


**Result (2026-09-04) ⚠️ PARTIAL**
merge_table_cells row0/col0 span 1x2 on 2x3 -> response matches exactly; re-fetch row 0 still 3 physical cells (distinct indices). Visual 🔍 not verified (browser unauth).
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 2×3 table; `merge_table_cells(0,0,row_span=1,column_span=2)` → exactly `{docId, table_start_index: 2, row_index: 0, column_index: 0, row_span: 1, column_span: 2}`. Screenshot `2026-11-08-tc-doc91.png`: row 0's first two columns render as one wide cell, row 1 keeps three cells. Re-fetch still reports 3 physical cells in row 0 (indices 4/6/8).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 2×3; `merge_table_cells(0,0,row_span=1,column_span=2)` → exactly `{docId, table_start_index: 2, row_index: 0, column_index: 0, row_span: 1, column_span: 2}`. Screenshot `tc-doc91.png` (URL-verified): row 0's first two columns render as one wide cell, row 1 keeps three cells. Re-fetch still reports 3 physical cells in row 0 (indices 4/6/8).

### TC-DOC92: Merge a vertical range of cells (rowspan) ⚠️ destructive
**Setup:** insert a 3×2 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Merge cells in the table at index {tableStartIndex} in doc {DOC_ID} starting at row 0, column 0, spanning 2 rows and 1 column"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, `table_start_index`, `row_index: 0`, `column_index: 0`, `row_span: 2`, `column_span: 1`
- 🔍 Visual check in Google Docs: column 0's first two rows render as one tall cell; column 1 is unaffected in both rows

**Cleanup:** delete the table

**Result (2026-07-14) ✅ PASS** Inserted a 3×2 table, called `merge_table_cells(table_start_index, row_index=0, column_index=0, row_span=2, column_span=1)`. Response matched exactly: `{"docId", "table_start_index", "row_index": 0, "column_index": 0, "row_span": 2, "column_span": 1}`. Playwright screenshot confirmed column 0's first two rows render as one tall cell while column 1 kept two separate cells across the same rows; row 2 unaffected. Table deleted via `delete_doc_range`.


**Result (2026-09-04) ⚠️ PARTIAL**
merge_table_cells row0/col0 span 2x1 on 3x2 -> response matches exactly. Visual 🔍 not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — 3×2 table; `merge_table_cells(0,0,row_span=2,column_span=1)` → exactly `{..., row_span: 2, column_span: 1}`. Screenshot `2026-11-08-tc-doc92.png`: column 0 rows 0–1 render as one tall cell, column 1 keeps two separate cells, row 2 unaffected. Table deleted after.

Layout cases ran on "S3 layout copy" (<copy doc id>: DOC68/70/74) and a second fixture copy "S3 layout content copy" (<copy doc id>: DOC69/71/72/73), so the content variants exercise the fresh-create path, not the "already exists" fallback.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Fresh 3×2; `merge_table_cells(0,0,row_span=2,column_span=1)` → exactly `{docId, table_start_index: 2, row_index: 0, column_index: 0, row_span: 2, column_span: 1}`. Screenshot `tc-doc92.png` (URL-verified): column 0 rows 0–1 render as one tall cell, column 1 keeps two separate cells, row 2 unaffected. Table deleted after.

### TC-DOC93: API error returned gracefully (merge range exceeds table bounds)
**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
> "Merge cells in the table at index {tableStartIndex} in doc {DOC_ID} starting at row 0, column 0, spanning 1 row and 99 columns"

**Checks**
- Returns `{"error": "..."}` — does not raise an exception
- Error message references an API failure

**Cleanup:** delete the table

**Result (2026-07-14) ✅ PASS** Inserted a 2×2 table, called `merge_table_cells(row_index=0, column_index=0, row_span=1, column_span=99)`. Returned `{"error": "<HttpError 400 ... Invalid requests[0].mergeTableCells: The table range extends outside the bounds of the table.>"}`. No exception raised. Table deleted via `delete_doc_range`.

**Result (2026-09-04) ✅ PASS**
merge_table_cells span 1x99 -> {"error":"<HttpError 400 ... table range extends outside the bounds of the table>"}; no exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — Same 2×2 table, `merge_table_cells(0,0,row_span=1,column_span=99)` returned `{"error": "<HttpError 400 ... mergeTableCells: The table range extends outside the bounds of the table.>"}`; no exception. Table deleted afterwards. (Run before DOC91/92 to reuse the 2×2.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — (Run early, on the same 2×2.) `merge_table_cells(0,0,row_span=1,column_span=99)` returned `{"error": "<HttpError 400 ... mergeTableCells: The table range extends outside the bounds of the table.>"}`; no exception. Table deleted afterwards.

---

## `insert_table_row_or_column` / `delete_table_row_or_column` (#1527)

### TC-DOC262: Insert and delete a row and a column with the merged tools ⚠️ destructive

**Purpose:** The four row-only and column-only table tools merge into `insert_table_row_or_column` and `delete_table_row_or_column`, where `dimension` picks a row or a column. #1621 removed the old names, so their steps (the old step 6, and step 8's deprecation notes) are gone.

**Steps**
1. `create_doc(title="TC-DOC262", folder_id={FOLDER_ID}, content_format="markdown", content="| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure(doc_id={DOC})` → the table's `startIndex` `{T}`
2. `insert_table_row_or_column(doc_id={DOC}, dimension="row", table_start_index={T}, index=0)`, then `get_doc_structure`
3. `insert_table_row_or_column(doc_id={DOC}, dimension="column", table_start_index={T}, index=0, after=False)`, then `get_doc_structure`
4. `delete_table_row_or_column(doc_id={DOC}, dimension="row", table_start_index={T}, index=1)`, then `get_doc_structure`
5. `delete_table_row_or_column(doc_id={DOC}, dimension="column", table_start_index={T}, index=0)`, then `get_doc_structure`
6. `insert_table_row_or_column(doc_id={DOC}, dimension="cell", table_start_index={T}, index=0)`

**Checks**
- Step 2: `{docId, table_start_index: {T}, dimension: "row", index: 0}`; the table has 3 rows, and row 1 is the new empty one (cells `a`, `b` stay in row 0)
- Step 3: the table has 3 columns, and column 0 is the new empty one (`a` is now in column 1)
- Step 4: back to 2 rows: `a`/`b` and `1`/`2`, with the empty column still first
- Step 5: back to 2 columns, `a | b` over `1 | 2`
- Step 6: the call is refused with an input validation error naming `dimension` (`Input should be 'row' or 'column'`): `dimension` is a `Literal`, so the MCP argument check rejects it before the tool's own check runs. The table is unchanged (still 2×2)

**Cleanup:** `delete_file` the doc

**Result (2026-11-19) ✅ PASS — Kit, PR #1548 round 1 @ 1f5fd10b**
`mcp-gee-sweet-kit`, reconnected after the reset. `{T}` = 2. Step 2: 3×2, row 1 empty, `a`/`b` in row 0. Step 3: 3×3, column 0 empty, `a` in column 1. Step 4: 2×3, `a`/`b` over `1`/`2` with the empty column first. Step 5: 2×2, `a | b` over `1 | 2`. Step 6: `{docId, table_start_index: 2, row_index: 0}` and `{docId, table_start_index: 2, column_index: 1}`; the table ends 3×1 holding `a`, an empty cell, `1`. Step 7: refused with `Input should be 'row' or 'column'` from the argument check (check corrected this round: it expected the tool's own `{"error"}`, which a `Literal` parameter never reaches). Step 8: all four descriptions start `Deprecated: use` and name the merged tool with the matching `dimension`. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `{T}`=2. Step 2: `{docId, table_start_index: 2, dimension: "row", index: 0}`; 3×2, row 1 empty, a/b in row 0. Step 3: 3×3, column 0 empty, `a` in column 1. Step 4: 2×3, empty col first, a/b over 1/2. Step 5: 2×2, `a | b` over `1 | 2`. Step 6: `insert_table_row` → `{docId, table_start_index: 2, row_index: 0}`, `delete_table_column` → `{docId, table_start_index: 2, column_index: 1}` (no `dimension`); table ends 3×1 holding a, empty, 1. Step 7: refused by the argument check, `Input should be 'row' or 'column'` naming `dimension`; re-fetch shows table unchanged (3×1). Step 8: the four deprecated tools' descriptions (from ToolSearch schemas) each start `Deprecated: use` and name `insert_table_row_or_column`/`delete_table_row_or_column` with the matching `dimension`. Doc trashed.

Layout copies: "L layout copy" ({DOC_A}: DOC68/70/74) and "L layout content copy" ({DOC_B}: DOC69/71/72/73), both fresh copies of the fixture doc with no header/footer.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Steps 2–5 returned `{docId, table_start_index, dimension, index}` each: an empty row 0, then an empty column first, then both deleted back to a|b over 1|2. Step 6 `dimension="cell"` refused by validation ("Input should be 'row' or 'column'"), table unchanged. Doc trashed.

---

## `set_doc_table_column_widths` (#809)

### TC-DOC320: Set column widths on two tables and copy them to a third ⚠️ destructive
**Playwright: required**

**Purpose:** Column widths can be set on existing tables, several per call, and `get_doc_structure`'s `columnWidths` reads them back in the form the tool takes.

**Steps**
1. `create_doc(title="TC-DOC320", folder_id={FOLDER_ID}, content_format="markdown", content="| Label | Value |\n|---|---|\n| one | first |\n\nMiddle\n\n| Label | Value |\n|---|---|\n| two | second |\n\nEnd\n\n| Label | Value |\n|---|---|\n| three | third |\n")` → `{DOC}`; `get_doc_structure(doc_id={DOC})` → the tables' `startIndex` values `{T1}`, `{T2}`, `{T3}`
2. `set_doc_table_column_widths(doc_id={DOC}, table_start_index=[{T1}, {T2}], columns=[{"column_index": 0, "width_pt": 100}, {"column_index": 1, "evenly_distributed": true}])`, then `get_doc_structure`
3. `set_doc_table_column_widths(doc_id={DOC}, table_start_index={T3}, columns=<{T1}'s columnWidths from step 2>)`, then `get_doc_structure`
4. Open `{DOC}` in the browser and look at the three tables
5. `set_doc_table_column_widths(doc_id={DOC}, table_start_index={T1}, columns=[{"column_index": 0, "evenly_distributed": true}])`, then `get_doc_structure`

**Checks**
- Step 1: every table's `columnWidths` is `[{"column_index": 0, "evenly_distributed": true}, {"column_index": 1, "evenly_distributed": true}]`
- Step 2: `{docId, table_start_indices: [{T1}, {T2}], columns}` with the columns passed; `{T1}` and `{T2}` report `[{"column_index": 0, "width_pt": 100}, {"column_index": 1, "evenly_distributed": true}]`, `{T3}` is unchanged, and no table's `startIndex` moved
- Step 3: `{T3}` reports the same `columnWidths` as `{T1}`
- Step 4: each table has a narrow first column and a wide second one, and still spans the full text width
- Step 5: `{T1}` is back to both columns evenly distributed; `{T2}` and `{T3}` keep their widths

**Cleanup:** `delete_file` the doc

**Result (2026-12-18, PR #1939 round 1, Kit) ✅ PASS** — Tables at 2, 40, 76, all evenly distributed at first. Step 2 returned `{docId, table_start_indices: [2, 40], columns}`; tables 1 and 2 read back 100 pt + evenly distributed, table 3 unchanged, no `startIndex` moved. Step 3: table 3 reads the same as table 1. Step 4 (screenshot, URL-verified): all three have a narrow label column and span the full text width. Step 5: table 1 back to even, the other two unchanged. Doc trashed.

### TC-DOC321: A bad column or table changes nothing
**Setup:** `create_doc(title="TC-DOC321", folder_id={FOLDER_ID}, content_format="markdown", content="| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure` → the table's `startIndex` `{T}`

**Steps**
1. `set_doc_table_column_widths(doc_id={DOC}, table_start_index={T}, columns=[{"column_index": 0, "width_pt": 100}, {"column_index": 9, "width_pt": 100}])`
2. `set_doc_table_column_widths(doc_id={DOC}, table_start_index=[{T}, 9999], columns=[{"column_index": 0, "width_pt": 100}])`
3. `set_doc_table_column_widths(doc_id={DOC}, table_start_index={T}, columns=[{"column_index": 0, "width_pt": 4}])`
4. `set_doc_table_column_widths(doc_id={DOC}, table_start_index={T}, columns=[{"column_index": 0}])`
5. `get_doc_structure(doc_id={DOC})`

**Checks**
- Step 1: `{"error"}` holding Docs' `Invalid column index 9`
- Step 2: `{"error"}` holding a Docs error about the second table's start location or index
- Step 3: `{"error"}` naming the minimum column width, 5
- Step 4: `{"error": "columns[0]: give either width_pt or evenly_distributed: true, and not both"}`
- Step 5: both columns are still evenly distributed

**Cleanup:** `delete_file` the doc

**Result (2026-12-18, PR #1939 round 1, Kit) ✅ PASS** — Step 1 `Invalid column index 9`; step 2 `Index 9999 must be less than the end index of the referenced segment, 19`; step 3 `Column width must not be less than minimum column width: 5`; step 4 the exact message. Step 5: both columns still evenly distributed. Also, on a second tab with `tab_id`: 72.5 pt on column 2 of a 3-column table at index 2 read back there, and the first tab's table, also at index 2, was unchanged. Doc trashed.

---
