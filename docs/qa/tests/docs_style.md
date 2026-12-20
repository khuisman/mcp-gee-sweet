# Docs Tools — Style & Theming — QA Test Cases

Source: `src/mcp_gee_sweet/tools/docs/style.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute `{DOC_ID}` from `fixtures.local.md`.

These tools operate on document body indices. Use `get_doc_structure` first in any session to obtain current indices before calling insert/delete/style operations.

---

## `style_doc_range`

### TC-DOC12: Apply named style type ⚠️ destructive
**Setup:** insert a normal paragraph; note its index range

**Prompt**
**Playwright: required**
> "Style the range from index {start} to {end} in doc {DOC_ID} as HEADING_2"

**Checks**
- Re-fetch shows `namedStyleType: "HEADING_2"` for that paragraph
- `requests: 1` in response

**Cleanup:** re-style as NORMAL_TEXT

**Result (2026-06-20) ✅ PASS**
- Inserted "Style test paragraph.\n" at 88. Styled [88, 110] as HEADING_2. Re-fetch confirmed `namedStyleType: "HEADING_2"`. `requests: 1`.

**Result (2026-09-04) ⚠️ PARTIAL**
Styled [1,23] HEADING_2; re-fetch namedStyleType HEADING_2; requests:1. Visual not verified (browser unauth). Restyled NORMAL_TEXT.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — "P12 style test" [88,103] styled HEADING_2 → `requests: 1`; re-fetch `namedStyleType: HEADING_2` with a headingId. Playwright: renders as a Heading 2 and appears in the outline (shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — On doc "H-style-basic" (own run folder), "P12 style test" [13,28] styled HEADING_2 → `requests: 1`; re-fetch `namedStyleType: HEADING_2` with headingId. Playwright (URL-verified, tc-doc12.png): renders as Heading 2 and appears in the outline.

---

### TC-DOC13: Apply text styles (bold, italic, foreground color) ⚠️ destructive
**Setup:** insert a normal paragraph; note its index range

**Prompt**
**Playwright: required**
> "Make the range from index {start} to {end} in doc {DOC_ID} bold, italic, and red (foreground_color red=1 green=0 blue=0)"

**Checks**
- Re-fetch shows `bold: true`, `italic: true` on runs in that range
- `requests: 1` in response (paragraph style skipped, only updateTextStyle emitted)

**Cleanup:** delete the test paragraph

**Result (2026-06-20) ✅ PASS**
- Applied bold+italic+red foreground to [88, 110]. Re-fetch: run `bold: true`, `italic: true`. `requests: 1` (only updateTextStyle; no paragraph style change).

**Result (2026-09-04) ✅ PASS**
bold+italic+red on [1,23]; run bold:true italic:true; requests:1 (updateTextStyle only).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [103,116] bold+italic+red → `requests: 1`; run `bold: true, italic: true`, paragraph still NORMAL_TEXT. Playwright: "P13 bold test" renders bold italic red (shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [28,41] bold+italic+red → `requests: 1`; run `bold: true, italic: true`, paragraph still NORMAL_TEXT. Playwright (tc-doc12.png, URL-verified): "P13 bold test" bold italic red.

---

### TC-DOC14: Apply both paragraph and text style in one range ⚠️ destructive
**Prompt**
> "Style range {start}–{end} in doc {DOC_ID} as HEADING_3 and bold"

**Checks**
- `requests: 2` (one updateParagraphStyle + one updateTextStyle)
- Both applied correctly on re-fetch

**Result (2026-06-20) ✅ PASS**
- Applied HEADING_3 + bold to same paragraph. `requests: 2` (one updateParagraphStyle + one updateTextStyle).

**Result (2026-09-04) ✅ PASS**
HEADING_3 + bold on [1,24]; requests:2; both applied on re-fetch.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [117,128] HEADING_3 + bold → `requests: 2`; re-fetch HEADING_3 and run `bold: true`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [42,56] HEADING_3 + bold → `requests: 2`; re-fetch HEADING_3, run `bold: true`.

---

### TC-DOC15: No recognised style fields returns error
**Prompt**
> "Call style_doc_range on doc {DOC_ID} with a range that has no style fields"

**Checks**
- Returns `{"error": "no recognised style fields in any range"}`

**Result (2026-06-20) ✅ PASS**
- Returned `{"error": "no recognised style fields in any range"}`.

**Result (2026-09-04) ✅ PASS**
Range with no style fields -> {"error":"no recognised style fields in any range"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — range [117,128] with no style fields → `{"error":"no recognised style fields in any range"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — range [42,56] with no style fields → `{"error":"no recognised style fields in any range"}`.

---

## `style_doc_table_cells`

### TC-DOC18: Apply grey header row background ⚠️ destructive
**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Style row 0 of the table at index {tableStartIndex} in doc {DOC_ID} with background_color red=0.953 green=0.953 blue=0.953, column_span 2"

**Checks**
- `requests: 1` in response
- 🔍 Visual check in Google Docs: header row has grey background

**Cleanup:** delete table

**Result (2026-06-20) ✅ PASS**
- Styled row 0 with `background_color {red:0.953, green:0.953, blue:0.953}`, `column_span: 2`. `requests: 1`.

**Result (2026-09-04) ✅ PASS**
grey background visible

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — 2×2 table, row 0 background 0.953 with column_span 2 → `requests: 1`. Playwright: header row grey across both cells; raw read shows both row-0 cells backgroundColor 0.953.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — 2×2 table @5, row 0 background 0.953 with column_span 2 → `requests: 1`. Raw: both row-0 cells backgroundColor 0.953; row 1 none. Playwright: header row light grey across both cells.

---

### TC-DOC19: Apply borders and padding ⚠️ destructive
**Setup:** insert a 2×2 table; note its `tableStartIndex`

**Prompt**
**Playwright: required**
> "Style all cells in the table at index {tableStartIndex} in doc {DOC_ID} with border_color black (0,0,0), border_width 0.5, border_dash_style SOLID, padding 3.6pt on all sides"

**Checks**
- Call succeeds for each cell
- 🔍 Visual check: table has visible borders and reasonable padding

**Result (2026-06-20) ✅ PASS**
- Applied black border (0.5pt) + 3.6pt padding to all 4 cells of a 2×2 table. `requests: 4` (one per cell). Call succeeded for each.

**Result (2026-09-04) ✅ PASS**
borders visible on all 4 cells; padding not independently visible (empty cells) but no rendering issue

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — all 4 cells black 0.5pt SOLID + 3.6pt padding → `requests: 4`, no error. Raw read: every cell has all four borders at 0.5pt SOLID and 3.6pt padding (untouched tables show 5pt). Playwright: thin black borders visible.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — all 4 cells black 0.5pt SOLID + 3.6pt padding → `requests: 4`, no error. Raw: every cell has all four borders 0.5pt SOLID black and 3.6pt padding (untouched tables 5pt). Playwright: thin black borders.

---

### TC-DOC20: Empty cells list returns error
**Prompt**
> "Call style_doc_table_cells on doc {DOC_ID} with table_start_index {N} and an empty cells list"

**Checks**
- Returns `{"error": "cells list is empty"}`

**Result (2026-06-20) ✅ PASS**
- Returned `{"error": "cells list is empty"}`.

**Result (2026-09-04) ✅ PASS**
Empty cells list -> {"error":"cells list is empty"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — `cells=[]` → `{"error":"cells list is empty"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `cells=[]` → `{"error":"cells list is empty"}`.

---

### TC-DOC21: Cell with no style fields is skipped
**Setup:** insert a table; pass one valid cell and one cell with no style fields

**Prompt**
> "Style the table at index {N}: cell [0,0] with background red=1, and cell [0,1] with no style fields"

**Checks**
- Only one request emitted (the no-style cell is silently skipped)
- `requests: 1` in response

**Result (2026-06-20) ✅ PASS**
- Passed cell [0,0] with `background_color red=1` and cell [0,1] with no style fields. `requests: 1` — no-style cell silently skipped.

**Result (2026-09-04) ✅ PASS**
One styled cell + one no-style cell; requests:1 (no-style cell skipped).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [0,0] background red + [0,1] with no fields → `requests: 1`. Raw read: only [0,0] has a background; Playwright shows one red cell.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [0,0] red + [0,1] no fields → `requests: 1`. Raw: only [0,0] has background red=1. Playwright: one red cell.

---

### TC-DOC25: style_doc_table_cells post-fix live verification ⚠️ destructive
**Purpose:** `style_doc_table_cells` was fixed (removed top-level `tableStartLocation` that conflicted with the `tableRange` oneof) but the fix was **never re-tested live**. This is the confirmation test.

**Setup:** insert a 2×2 table; record its `tableStartIndex` from the response

**Prompt**
**Playwright: required**
> "Style cell [0,0] of the table at index {tableStartIndex} in doc {DOC_ID} with background_color red=0.8 green=0.9 blue=1.0"

**Checks**
- Response succeeds (no API 400 error about `oneof field 'cells' is already set`)
- `requests: 1` in response
- 🔍 Visual check in Google Docs: cell [0,0] has light blue background

**Cleanup:** delete the table

**Result (2026-06-20) ✅ PASS**
- Inserted 2×2 table; styled cell [0,0] with `background_color {red:0.8, green:0.9, blue:1.0}`. No API 400 error. `requests: 1`. Fix (removal of top-level `tableStartLocation` conflicting with `tableRange` oneof) confirmed working.

**Result (2026-09-04) ✅ PASS**
light blue background visible, distinct from TC-DOC18's grey

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [0,0] background 0.8/0.9/1.0 → `requests: 1`, no oneof 400. Playwright: cell [0,0] light blue, clearly distinct from TC-DOC18's grey.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [0,0] background 0.8/0.9/1.0 → `requests: 1`, no oneof 400. Raw matches; Playwright: [0,0] light blue, distinct from the grey of TC-DOC18.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `style_doc_table_cells` on cell [0,0] of a fresh 2x2 table with a background of 0.8/0.9/1.0 returned `{requests: 1}`, no oneof 400; the cell is light blue on screen (tc-doc25.png, URL-verified). Doc trashed.

---

## `get_doc_theme` / `apply_theme`

### TC-DOC75: (retired)

Retired by #1621: `get_doc_named_styles` was removed. Reading named styles is covered by TC-DOC264 step 3 (`get_doc_theme` with `source="named_styles"`). Don't reuse this ID.

**Result (2026-06-20) ✅ PASS** Called on a doc that had `apply_theme` previously applied (Georgia HEADING_1/H2, Roboto NORMAL_TEXT). Returned 9 entries: NORMAL_TEXT (Roboto 11pt, line_spacing 115), HEADING_1 (Georgia 24pt bold, space_above 20), HEADING_2 (Georgia 18pt, space_above 18), HEADING_3–6 (Google defaults with font sizes and colors), TITLE, SUBTITLE. Confirms `apply_theme` default mode successfully writes to named styles, and `get_doc_named_styles` reads them back correctly. No error.

**Result (2026-09-04) ✅ PASS**
get_doc_named_styles returned Google default entries (9 keys), no error key — expected for standard doc.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Read-only on the fixture doc: returned 9 entries (NORMAL_TEXT Arial 11, HEADING_1–6, TITLE, SUBTITLE at Google defaults), no `error` key.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Deprecated `get_doc_named_styles` on the fixture doc (read-only) → 9 Google-default entries (NORMAL_TEXT Arial 11, HEADING_1..6, TITLE, SUBTITLE), no `error` key. Expected for a standard doc. (Deprecated name still listed; new path is `get_doc_theme(source="named_styles")`, covered by TC-DOC264.)

---

### TC-DOC52: `get_doc_theme` scans body paragraph styles
**Note:** `get_doc_theme` reads explicit per-paragraph and per-run styles from the document body. It returns data for AI-generated docs (where styles are set explicitly on runs); for standard docs whose styles are fully inherited from named style defaults it returns an empty dict.

**Prompt**
> "Call `get_doc_theme` on doc {DOC_ID} and show me the result."

**Checks**
- No `error` key in result
- For a doc with explicit paragraph styles: returns a dict with at least one named style type key; each entry has at least one of font_family, font_size, bold, italic, color, line_spacing, space_above, space_below
- For a doc with purely inherited styles: result is an empty dict `{}` (expected, not an error)

**Result (2026-06-20) ✅ PASS** Called on a test doc created with `create_doc` (markdown content — inherited styles): returned `{}`. Called on the same doc after `apply_theme overwrite=True` (Georgia HEADING_1, Roboto NORMAL_TEXT): returned `{"HEADING_1": {"font_family": "Georgia"}, "NORMAL_TEXT": {"font_family": "Roboto"}}`. `font_size` and `bold` are not returned because the Docs API normalises explicit overrides that match the named style default back to inherited. No error key in either case.

**Result (2026-09-04) ✅ PASS**
get_doc_theme on inherited-style doc returned {} — expected, no error.

**Result (2026-11-07, PR #1388 QA round 4 @ e6dabe3e, Sky) ✅ PASS** Inherited-style Markdown Doc returned `{}`, no error. After `apply_theme overwrite=True` (Georgia HEADING_1, Roboto NORMAL_TEXT) it returned both entries. The first paragraph of a style now decides, so a Doc with an unstyled first paragraph reports nothing for that style even if later ones are hand-styled.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Fixture doc (inherited styles) → `{}`, no error. On a doc after `apply_theme overwrite=True` (TC-DOC56's doc) it returned `{"HEADING_1":{"font_family":"Georgia"},"NORMAL_TEXT":{"font_family":"Verdana"}}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `get_doc_theme` on the fixture doc (inherited styles) → `{}`, no error, as the check allows. The explicit-style branch is covered by TC-DOC56 below (non-empty dict).

---

### TC-DOC53: `apply_theme` updates named style definitions ⚠️ destructive
**Note:** Default mode (`overwrite=False`) emits `updateNamedStyle` requests — one per named style key — updating the document's style defaults. Existing paragraphs with explicit overrides are unaffected. No doc fetch is needed. Use `overwrite=True` to also apply directly to all existing paragraphs.

**Prompt**
> "Apply theme `{"HEADING_1": {"font_family": "Georgia", "font_size": 22}, "NORMAL_TEXT": {"font_family": "Verdana", "font_size": 11}}` to doc {DOC_ID}"

**Checks**
- Result contains `docId` and `requests > 0`
- No `error` key
- `requests` equals the number of named style keys in the theme (one `updateNamedStyle` per key)

**Result (2026-06-20) ✅ PASS** Called with HEADING_1 + HEADING_2 + NORMAL_TEXT → `{"docId": "...", "requests": 3}`. Each emitted one `updateNamedStyle` request with snake_case field mask (`named_style_type,text_style.weighted_font_family,text_style.font_size`). No error. Live API accepted all three requests.

**Result (2026-09-04) ✅ PASS**
apply_theme HEADING_1+NORMAL_TEXT -> {docId, requests:2} = key count; no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc "QA-orn-D theme53" (h1 + p); theme HEADING_1 + NORMAL_TEXT → `{"docId", "requests": 2}` = key count, no error.

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — On a fixture copy, the HEADING_1 + NORMAL_TEXT theme returned `requests: 2`, equal to the key count, with no error; a raw read shows NORMAL_TEXT Verdana/11 and HEADING_1 Georgia/22.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — On a copy of the fixture doc (H-fixture-copy-theme), HEADING_1 Georgia 22 + NORMAL_TEXT Verdana 11 → `{docId, requests: 2}` = key count, no error. Raw read: namedStyles HEADING_1 Georgia 22pt, NORMAL_TEXT Verdana 11pt.

---

### TC-DOC54: `apply_theme` with `overwrite=True` also patches existing paragraphs ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write `<h1>Heading One</h1><p>Normal body text.</p>` to doc {DOC_ID}, then apply theme `{"HEADING_1": {"font_family": "Georgia", "font_size": 22}, "NORMAL_TEXT": {"font_family": "Verdana", "font_size": 11}}` with overwrite=True"

**Checks**
- Result contains `docId` and `requests > 0`
- `requests` > number of named style keys (named style updates + per-paragraph updates)
- No `error` key
- 🔍 Visual check: HEADING_1 paragraph visually in Georgia 22pt, body in Verdana 11pt

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS** Called with HEADING_1 + NORMAL_TEXT on a doc with HEADING_1, HEADING_2 (×2), HEADING_3, NORMAL_TEXT (×4) paragraphs → `{"docId": "...", "requests": 7}` (2 `updateNamedStyle` + 5 `updateTextStyle` for matching paragraphs). No error.

**Result (2026-09-04) ✅ PASS**
Georgia 22pt heading / Verdana body confirmed both visually and via toolbar readout

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc "QA-orn-D theme54": wrote `<h1>Heading One</h1><p>Normal body text.</p>`, applied the theme with overwrite=True → `requests: 5` (> 2 keys), no error. Raw read: heading run Georgia, body runs Verdana. Playwright: heading shows Georgia/22 in the toolbar; body renders in Verdana (shot tc-doc54).

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — With `overwrite=True` the theme returned `requests: 5`, no error. The heading run reads Georgia and the body run Verdana; on screen the toolbar shows Georgia/22 and the body renders in Verdana.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Same copy: wrote `<h1>Heading One</h1><p>Normal body text.</p>`, then the theme with overwrite=True → `requests: 5` (> 2 keys), no error. Raw: heading run Georgia, body runs Verdana. Playwright (tc-doc54.png / tc-doc54b.png, URL-verified): toolbar reads Heading 1 / Georgia / 22 in the heading and Normal text / Verdana / 11 in the body.

---

### TC-DOC55: `apply_theme` with table styling ⚠️ destructive
**Prerequisite:** doc must contain at least one table (write one with `write_doc_content` first if needed)

**Prompt**
**Playwright: required**
> "Apply this theme to doc {DOC_ID}: `{"table": {"border_color": {"red": 0, "green": 0, "blue": 0}, "border_width": 0.5, "border_dash_style": "SOLID", "cell_padding": 3.6, "header_background": {"red": 0.953, "green": 0.953, "blue": 0.953}}}`"

**Checks**
- Result contains `docId` and `requests > 0`
- 🔍 Visual check: table cells have thin black border, 3.6pt padding, first row has light grey background

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS** Wrote 2-row table, applied table theme → `requests: 2` (one updateTableCellStyle per row; row 0 got header_background + padding + borders, row 1 got padding + borders). No error. Fixture restored.

**Result (2026-09-04) ✅ PASS**
grey header row, black borders, visible padding

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc with a 2-row table; table theme → `requests: 2`, no error. Raw read: all cells 0.5pt SOLID black borders and 3.6pt padding, row 0 background 0.953. Playwright: thin black borders, grey header row (shot tc-doc55).

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — `requests: 2`, no error; every cell has 0.5pt solid black borders and 3.6pt padding, and the header row is grey, in the raw read and on screen. Extra #1427 check: a table-only theme kept the paragraph gaps on both sides of the table; a later `apply_theme({"NORMAL_TEXT": {"space_below": 4}})` cleared the gap below the paragraph before the table and kept the gap above the paragraph after it.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Same copy rewritten with a 3×2 Markdown table; table theme → `requests: 3`. Raw: every cell all four borders 0.5pt SOLID black, padding 3.6pt, row 0 background 0.953. Playwright (tc-doc55.png, URL-verified): thin black borders, grey header row, visible padding.

---

### TC-DOC56: `get_doc_theme` → `apply_theme` round-trip on an AI-generated doc ⚠️ destructive
**Note:** Round-trip only produces meaningful output on docs where styles are explicit (AI-generated). For standard inherited-style docs, `get_doc_theme` returns `{}` and `apply_theme` with an empty theme returns an error.

**Prompt**
> "Write styled content to doc {DOC_ID} with explicit font overrides, then read the theme with `get_doc_theme`, then apply it back with `apply_theme overwrite=True`. Show me both results."

**Checks**
- `get_doc_theme` returns a non-empty dict (at least one named style key with at least one field)
- `apply_theme` returns `requests > 0`
- No `error` in either result

**Result (2026-06-20) ✅ PASS** After `apply_theme overwrite=True` (Georgia HEADING_1, Roboto NORMAL_TEXT) on the test doc, `get_doc_theme` returned `{"HEADING_1": {"font_family": "Georgia"}, "NORMAL_TEXT": {"font_family": "Roboto"}}`. Applying that theme back → `requests: 2` (one `updateNamedStyle` per key). No error. (font_size/bold not in round-trip because API normalises them to inherited when they match the named style default.)

**Result (2026-09-04) ✅ PASS**
round-tripped Georgia/Roboto fonts render distinctly

**Result (2026-11-07, PR #1388 QA round 4 @ e6dabe3e, Sky) ✅ PASS** `get_doc_theme` returned `{"HEADING_1": {"font_family": "Georgia"}, "NORMAL_TEXT": {"font_family": "Roboto"}}`; applying it back with `overwrite=True` returned `requests > 0` and no error. Not checked on screen.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — On TC-DOC54's doc (explicit Georgia/Verdana run fonts): `get_doc_theme` → `{"HEADING_1":{"font_family":"Georgia"},"NORMAL_TEXT":{"font_family":"Verdana"}}`; applying it back with overwrite=True → `requests: 5`, no error in either.

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — `get_doc_theme` returned Georgia/Verdana; applying it back with `overwrite=True` returned `requests: 5`; neither call errored.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Doc H-roundtrip-56 (H1 + 2 paragraphs) with explicit fonts via style_doc_range (Georgia heading, Roboto 12 body). `get_doc_theme` → `{"HEADING_1":{"font_family":"Georgia"},"NORMAL_TEXT":{"font_family":"Roboto","font_size":12}}`; applying exactly that with overwrite=True → `requests: 6`, no error in either.

---

## `style_doc_table_cells` / `apply_theme` — per-edge table border override (issue #403)

### TC-DOC146: `style_doc_table_cells` per-edge border override — signature-line (bottom-only border) ⚠️ destructive

**Purpose:** #403 — `style_doc_table_cells` previously only supported a single uniform border applied to all four cell edges. This confirms the new `border_top`/`border_right`/`border_bottom`/`border_left` per-edge overrides, using the signature-line use case from the issue (bottom border only, no other edges touched).

**Setup:** insert a 2×1 table; record its `tableStartIndex` from the response

**Prompt**
**Playwright: required**
> "Style cell [0,0] of the table at index {tableStartIndex} in doc {DOC_ID} with only a bottom border: color red, width 1.5"

Tool call: `style_doc_table_cells(doc_id=DOC_ID, table_start_index=<tableStartIndex>, cells=[{"row_index": 0, "column_index": 0, "border_bottom": {"color": {"red": 1, "green": 0, "blue": 0}, "width": 1.5}}])`

Use a non-default color and width. A black 1pt border equals the table's default border, so the API omits it from the cell's `tableCellStyle` and the check below can't see it.

**Checks**
- Response succeeds, no `error` key, `requests: 1`
- Docs tables render onto a canvas with no accessible `<table>` DOM, and a brand-new table already shows default borders on every cell — a screenshot can't distinguish "our applied border" from "the table's own default," so the visual check below is unreliable (see `run.md`'s "Docs table cell borders" limitation). Verify instead via a raw `documents().get()` read: cell [0,0]'s `tableCellStyle.borderBottom` should be present with the requested red color and 1.5pt width; `borderTop`/`borderLeft`/`borderRight` should be absent (or default) since they were never targeted

**Result:** PASS (2026-07-30, PR #462 re-verification round). Verified live via raw `documents().get()` read against the QA fixture doc rather than a screenshot (see note above) — a fresh table's untouched cell showed no `tableCellStyle` border keys at all; after `style_doc_table_cells` with only `border_bottom` set, the cell showed a `borderBottom` entry with the requested color/width and no `borderTop`/`borderLeft`/`borderRight` keys. Confirmed with two distinct rows/widths for reproducibility.

**Cleanup:** delete the table

**Result (2026-09-04) ⚠️ PARTIAL**
style_doc_table_cells cell[0,0] border_bottom only (black, 1.0) on 2x1 table; no error, requests:1. Per-edge border struct not independently verifiable via MCP tools (no raw documents().get() access; browser unauth) — response-level checks pass.
**Corrected (2026-10-17, #1044 audit):** the per-edge border wasn't checked by any means.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Black 1pt equals the default border, so the API omits it; verified with a non-default red 1.5pt border. TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — 2×1 table, [0,0] `border_bottom` red 1.5 → `requests: 1`, no error. Raw read: [0,0] has `borderBottom` red, 1.5pt SOLID, with no borderTop/Left/Right ([1,0] reports the same shared edge as its `borderTop`). Playwright: red line between the two rows.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — 2×1 table @74, cell [0,0] `border_bottom` red 1.5 → `requests: 1`, no error. Raw: [0,0] borderBottom red 1.5pt SOLID, no borderTop/Left/Right (row 1 shows the shared edge as borderTop, expected). Playwright: red line between the two rows only.

---

### TC-DOC147: `apply_theme` table styling with per-edge border override ⚠️ destructive

**Purpose:** #403 — `apply_theme`'s `table` key had the same uniform-border-only limitation as `style_doc_table_cells`. Confirms `border_top`/`border_right`/`border_bottom`/`border_left` overrides on the theme's table styling, combined with the existing uniform `border_width` for the untouched edges.

**Prerequisite:** doc must contain at least one table (write one with `write_doc_content` first if needed)

**Prompt**
**Playwright: required**
> "Apply this theme to doc {DOC_ID}: `{"table": {"border_color": {"red": 0, "green": 0, "blue": 0}, "border_width": 0.5, "border_bottom": {"width": 2.0}}}`"

**Checks**
- Result contains `docId` and `requests > 0`
- No `error` key
- Same canvas-rendering limitation as TC-DOC146 — screenshot verification is unreliable here. Verify instead via a raw `documents().get()` read: interior rows' cells should show `borderTop`/`borderRight`/`borderBottom`/`borderLeft` all at the uniform width/color, and the *last* row's `borderBottom` should show the overridden width while still inheriting the uniform color (this is the core #403-follow-up fix: a width-only per-edge override must inherit color from the uniform spec, since the Docs API rejects a non-zero-width border with no color as "transparent")

**Result:** PASS (2026-07-30, PR #462 re-verification round). Verified live via raw `documents().get()` read: applying `{"border_color": <uniform>, "border_width": 0.5, "border_bottom": {"width": <override>}}` produced a `borderBottom` on the outer edge with the overridden width and the *uniform* color correctly inherited (confirmed unambiguously using a non-default color, since the Docs API omits zero-valued RGB components from its response — a pure-black test color would round-trip as `{}` and couldn't distinguish "inherited" from "absent"). Also confirmed `{"border_bottom": null}` returns a clean `{"error": ...}` instead of raising.

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
apply_theme table {border_color, border_width:0.5, border_bottom:{width:2}} -> {docId, requests:3}; no error. Also verified {"border_bottom":null} -> clean {"error":...}, no raise. Raw struct read unavailable via MCP.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc with a 2×2 table; the exact theme → `requests: 2`, no error. Raw read: row 0 all edges 0.5pt; row 1 top/left/right 0.5pt and borderBottom 2pt. Black reads back as `{}`, so I repeated it with uniform color blue: every edge, including the 2pt last-row bottom, carried blue (inherited). Playwright shows the thick blue bottom edge (shot tc-doc147, blue probe state).

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — `requests: 2`, no error; the last row's bottom border is 2pt and every other edge 0.5pt, inheriting the uniform colour (confirmed with a blue probe, since black reads back as `{}`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `{"table": {border_color black, border_width 0.5, border_bottom {width 2.0}}}` → `requests: 3`, no error. Raw: rows 0–1 all edges 0.5pt black SOLID; last row borderBottom 2pt with the uniform black color inherited, its other edges 0.5pt. Screenshot tc-doc147.png taken (visual not relied on, per case).

---

## `style_doc_range` — additional coverage

### TC-DOC28: Apply strikethrough ⚠️ destructive
**Setup:** insert a paragraph; note its range

**Prompt**
> "Apply strikethrough to range {start}–{end} in doc {DOC_ID}"

**Checks**
- Response `requests: 1`
- `get_doc_structure` shows run with `strikethrough: true`

**Result (2026-06-20) ✅ PASS**
- Inserted "Strikethrough test.\n"; applied strikethrough to [88, 108]. `requests: 1`. Re-fetch: run `strikethrough: true`.

**Result (2026-09-04) ✅ PASS**
strikethrough on [1,20]; requests:1; run strikethrough:true on re-fetch.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [129,144] strikethrough → `requests: 1`; run `strikethrough: true` (also visibly struck through in shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [56,71] strikethrough → `requests: 1`; run `strikethrough: true`.

---

### TC-DOC29: Apply font_size ⚠️ destructive
**Setup:** insert a paragraph; note its range

**Prompt**
**Playwright: required**
> "Set font size to 18pt for range {start}–{end} in doc {DOC_ID}"

**Checks**
- Response `requests: 1`
- 🔍 Visual check: text is visibly larger

**Result (2026-06-20) ✅ PASS**
- Applied `font_size: 18` to [88, 104]. `requests: 1`. (Visual check only — `get_doc_structure` does not expose `font_size` from effectiveFormat.)

**Result (2026-09-04) ✅ PASS**
font_size 18 on [1,15]; requests:1; re-fetch run shows font_size:18.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [145,158] font_size 18 → `requests: 1`; run `font_size: 18`. Playwright: "P29 size test" is visibly larger than the body text (shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — [72,85] font_size 18 → `requests: 1`; run `font_size: 18`. Playwright (tc-doc12.png, URL-verified): "P29 size test" visibly larger.

---

### TC-DOC30: Apply link_url ⚠️ destructive
**Setup:** insert a paragraph 'Visit example\n'; note the range covering 'example'

**Prompt**
**Playwright: required**
> "Apply link_url 'https://example.com' to range {start}–{end} in doc {DOC_ID}"

**Checks**
- Response `requests: 1`
- `get_doc_structure` shows run split at the link boundary: linked run has `link_url: "https://example.com"`, non-linked run has `link_url: null`
- 🔍 **Note:** Google Docs automatically adds `underline: true` to the linked run — expected API behaviour, not a tool bug
- 🔍 Visual check: text appears as a hyperlink

**Result (2026-06-20) ✅ PASS**
- Inserted "Visit example\n"; applied `link_url: "https://example.com"` to "example" (indices 94–101). `requests: 1`. Re-fetch: run split into "Visit " (`link_url: null`), "example" (`link_url: "https://example.com"`, `underline: true`), "\n" (`link_url: null`). Auto-underline is expected API behaviour.

**Result (2026-09-04) ✅ PASS**
link_url https://example.com on "example" [7,14]; requests:1; run split — "Visit "(null), "example"(link_url set, underline:true auto), "\n"(null).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — "example" [165,172] linked → `requests: 1`; runs split "Visit "(null) / "example"(https://example.com, underline auto-added) / "\n"(null). Playwright: blue underlined hyperlink (shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Paragraph "P30 link test", link on "link" [90,94] → `requests: 1`; runs split "P30 " (null) / "link" (`https://example.com`, auto `underline: true`) / " test\n" (null). Playwright (tc-doc12.png): "link" renders as a blue underlined hyperlink. (Used "P30 link test" instead of "Visit example".)

---

### TC-DOC23: style_doc_range round-trip — heading confirmed in get_doc_structure ⚠️ destructive
**Purpose:** `style_doc_range` was never called live during initial testing. This is the first live verification.

**Setup:** insert a paragraph 'Style-test heading\n'; note its `startIndex`/`endIndex`

**Prompt**
> "Style the range {start}–{end} in doc {DOC_ID} as HEADING_1"

**Checks**
- Response contains `requests: 1`
- Call `get_doc_structure` — the paragraph at that index shows `namedStyleType: "HEADING_1"`
- Text content is unchanged ('Style-test heading')

**Cleanup:** style back to NORMAL_TEXT, then delete the paragraph

**Result (2026-06-20) ✅ PASS**
- Inserted "Style-test heading\n" at 88; styled [88, 107] as HEADING_1. `requests: 1`. Re-fetch: `namedStyleType: "HEADING_1"`, `text: "Style-test heading\n"` unchanged.

**Result (2026-09-04) ✅ PASS**
style [1,19] HEADING_1; requests:1; namedStyleType HEADING_1; text "Style-test heading\n" unchanged. Restyled NORMAL_TEXT + deleted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: On the fresh doc: inserted "Style-test heading\n" at [1,20], then `style_doc_range` HEADING_1 returned `requests: 1`. `get_doc_structure`: HEADING_1 (headingId set), text unchanged. Cleanup done (restyled NORMAL_TEXT, deleted).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — "Style-test heading" [187,206] HEADING_1 → `requests: 1`; re-fetch HEADING_1 with headingId, text unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — "Intro line." [1,13] HEADING_1 → `requests: 1`; get_doc_structure HEADING_1 (headingId set), text unchanged. (Used the existing paragraph rather than inserting "Style-test heading".)

---

### TC-DOC24: style_doc_range text styles round-trip ⚠️ destructive
**Purpose:** verify bold/italic/underline are readable back via get_doc_structure runs.

**Setup:** insert a paragraph 'Bold-italic test\n'; note its index range

**Prompt**
> "Make the range {start}–{end} in doc {DOC_ID} bold and italic"

**Checks**
- Response contains `requests: 1`
- `get_doc_structure` shows a run in that paragraph with `bold: true` and `italic: true`
- `namedStyleType` is unchanged (updateTextStyle only, no updateParagraphStyle)

**Cleanup:** delete the test paragraph

**Result (2026-06-20) ✅ PASS**
- Inserted "Bold-italic test\n" at 88; applied bold+italic to [88, 105]. `requests: 1`. Re-fetch: run `bold: true`, `italic: true`; `namedStyleType: "NORMAL_TEXT"` unchanged.

**Result (2026-09-04) ✅ PASS**
style [1,17] bold+italic; requests:1; run bold:true italic:true; namedStyleType NORMAL_TEXT unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: Inserted "Bold-italic test\n" at [1,18], then `style_doc_range([1,17], bold, italic)` returned `requests: 1`. The run reads `bold: true, italic: true`, and namedStyleType stayed NORMAL_TEXT. Paragraph deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — [206,222] bold+italic → `requests: 1`; run `bold: true, italic: true`; namedStyleType stayed NORMAL_TEXT.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — inserted "Bold-italic test\n" at 100, styled [100,116] bold+italic → `requests: 1`; run `bold: true, italic: true`, namedStyleType NORMAL_TEXT unchanged.

---

### TC-DOC230: `font_family` sets the font through `style_doc_range` and `insert_softbreak_paragraph` (#720) ⚠️ destructive
**Purpose:** the first live check of `font_family` (#720, PR #1026). Both tools build run styles through the shared `_text_style_and_fields`, so both take the field. `get_doc_structure` doesn't report a run's font, so the font box in the Docs toolbar is the check.

**Prompt**
**Playwright: required**

**Setup:** `create_doc(title="QA-TC-DOC230", folder_id={FOLDER_ID})`, then `insert_doc_text(doc_id=<it>, index=1, text="Alpha Beta Gamma\n")`. "Alpha" is [1, 6), "Beta" [7, 11), "Gamma" [12, 17).

1. `style_doc_range(doc_id=<it>, ranges=[{"start_index": 1, "end_index": 6, "font_family": "Georgia"}, {"start_index": 7, "end_index": 11, "font_family": "Courier New", "bold": true}, {"start_index": 12, "end_index": 17, "italic": true}])`
2. `insert_softbreak_paragraph(doc_id=<it>, index=18, lines=[{"text": "Line one", "font_family": "Georgia"}, {"text": "Line two"}])`

**Checks**
- Step 1 returns no `error` and `requests: 3`.
- Playwright, clicking into each word and reading the toolbar's font box: "Alpha" is Georgia; "Beta" is Courier New and bold; "Gamma" is italic in the document's default font (Arial), not Georgia or Courier New.
- `get_doc_as_markdown`: "Beta" exports as inline code (a Courier New run); "Alpha" and "Gamma" don't.
- Step 2 returns no `error`. Playwright: "Line one" is Georgia and "Line two" is the default font, and the two lines are one paragraph (no paragraph spacing between them).

**Cleanup:** `delete_file` the doc.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: Step 1 returned `requests: 3`, no error. Step 2 returned line_ranges [18,26] and [27,35], no error. Playwright, reading the toolbar after clicking into each word: Alpha=Georgia; Beta=Courier New + bold; Gamma=Arial + italic; Line one=Georgia; Line two=Arial. `get_doc_as_markdown` gives "Alpha \`Beta\` *Gamma*\n\nLine one<br>Line two", so only Beta is inline code. Structure shows "Line one\vLine two" as one paragraph [18,36]. Screenshot `2026-10-19-tc-doc230.png`. Doc trashed. Side note: `insert_softbreak_paragraph`'s docstring still doesn't list `font_family` (tracked, #1037).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Setup as written (doc in run folder). Step 1 → `requests: 3`, no error; step 2 → line_ranges [18,26] and [27,35], no error. Playwright, mouse-clicking into each word and reading the toolbar: Alpha=Georgia; Beta=Courier New + bold; Gamma=Arial + italic; Line one=Georgia; Line two=Arial, shown on adjacent lines with no paragraph gap (shot tc-doc230). Raw read: "Line one\vLine two" is one paragraph. `get_doc_as_markdown` gives "Alpha \`Beta\` *Gamma*\n\nLine one<br>Line two", so only Beta is inline code. (Keyboard ArrowRight didn't move the Docs cursor in the shared browser; mouse clicks did.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 1 → `requests: 3`, no error; step 2 → line_ranges [18,26] and [27,35], no error. Playwright, cursor in each word, toolbar (tc-doc230-alpha.png, s.png, tc-doc230-strip.png; URL-verified): Alpha=Georgia; Beta=Courier New + B active; Gamma=Arial + I active; Line one=Georgia; Line two=Arial. Raw: "Line one\vLine two" one paragraph. `get_doc_as_markdown` → "Alpha `Beta` *Gamma*\n\nLine one<br>Line two" (only Beta inline code).

### TC-DOC238: `font_family` keeps the range's other text styles, and a call without it keeps the font (#720) ⚠️ destructive
**Purpose:** TC-DOC230 checks that the font lands. This case checks what a `font_family` call leaves alone: bold already on the range, the other fields in the same call, and an existing font when a later call omits `font_family`. `get_doc_structure` doesn't report a run's font, so the checks read the raw `documents().get()` `textStyle`.

**Setup:** `create_doc(title="QA-TC-DOC238", folder_id={FOLDER_ID})`, then `insert_doc_text(doc_id=<it>, insertions=[{"index": 1, "text": "Alpha Beta Gamma Delta\n"}])`. "Alpha" is [1, 6), "Beta" [7, 11), "Gamma" [12, 17), "Delta" [18, 23).

1. `style_doc_range(doc_id=<it>, ranges=[{"start_index": 7, "end_index": 11, "bold": true}, {"start_index": 18, "end_index": 23, "font_family": "Courier New"}])`
2. `style_doc_range(doc_id=<it>, ranges=[{"start_index": 1, "end_index": 6, "font_family": "Roboto Mono"}, {"start_index": 7, "end_index": 11, "font_family": "Georgia"}, {"start_index": 12, "end_index": 17, "font_family": "Georgia", "bold": true, "font_size": 18}, {"start_index": 18, "end_index": 23, "italic": true}])`

**Checks**
- Steps 1 and 2 return no `error`, with `requests: 2` and `requests: 5` (the fifth restores Beta's bold after its font change, #1273).
- Raw read after step 2: "Alpha" has `weightedFontFamily.fontFamily` "Roboto Mono", and the spaces on either side have no `weightedFontFamily`.
- "Beta" is Georgia and still `bold: true`. The `font_family`-only call must not clear the bold step 1 set.
- "Gamma" has `bold: true`, `fontSize` 18pt and Georgia.
- "Delta" is `italic: true` and still Courier New.

**Cleanup:** `delete_file` the doc.

**Result (2026-10-27) ❌ FAIL — Beta loses its bold (#1273)**
Run against PR #1026's merge in an isolated service-account sandbox on a Shared Drive. Steps 1 and 2 returned `requests: 2` and `requests: 4`, no error. Raw read: Alpha `{"weightedFontFamily": {"fontFamily": "Roboto Mono", "weight": 400}}`, with plain spaces around it. Gamma `bold: true`, `fontSize` 18pt, Georgia. Delta `italic: true`, Courier New. **Beta** is `{"weightedFontFamily": {"fontFamily": "Georgia", "weight": 400}}` with no `bold`. Re-bolding Beta and then sending `font_family: "Courier New"` alone cleared it again. The request's field mask is only `weightedFontFamily`, so the Docs API clears `bold` on its own. Docs UI rendering wasn't checked here (TC-DOC230 covers the font on screen). Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Step 1 → `requests: 2`; step 2 → **`requests: 5`** (the case says 4). The fifth is the #1273 fix's bold-restore `updateTextStyle` on Beta (`style.py` ~L541, PR #1279), so the case's count is stale wording, not a defect. Raw read: Alpha Roboto Mono, with plain spaces on each side; Beta Georgia **and `bold: true`** (the 2026-10-27 FAIL is fixed; #1273 closed 2026-10-31); Gamma bold + 18pt + Georgia; Delta italic + Courier New.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 1 `requests: 2`; step 2 `requests: 5` (the case says 4: the extra request is #1338's bold/weight restore, see stale note). Raw after step 2: Alpha Roboto Mono with plain spaces around it; **Beta Georgia and still `bold: true`** (the defect recorded in earlier passes is gone); Gamma bold, 18pt, Georgia; Delta italic, still Courier New.

Bullet cases DOC155/156/157/191/234 each ran on their own throwaway doc in the run folder (create_doc markdown with the case's content, in place of write_doc_content on the fixture). Raw reads via H/scripts/summ.py.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Step 1 `requests: 2`, step 2 `requests: 5`. Raw read: Alpha Roboto Mono, Beta Georgia and still bold, Gamma bold 18pt Georgia, Delta italic Courier New. Doc trashed.

---

## `style_doc_range`: `link_url: null` now actually clears a link (issue #408)

**Background:** TC-DOC30 above covers *setting* a link. Clearing one (`link_url: null`, documented in the tool's own docstring as the way to do it) always failed with `HttpError 400 ... "Invalid requests[0].updateTextStyle: Links must include at least one type."` instead. `_text_style_and_fields` (`style.py`, shared with `insert_softbreak_paragraph` in `editing.py`) built the clearing request as `textStyle.link = {}` — the Docs API rejects an empty `Link` object outright, confirmed live via a direct API call reproducing the exact reported error. Fixed by omitting the `link` key from `textStyle` entirely while still naming `"link"` in the `fields` mask — the correct way to reset a nested message field to its Docs API default (no link) — confirmed live this actually clears an existing link without error. Both call sites' own `if text_style: requests.append(...)` guard also had to change to `if fields:`: a link-clear-only call now legitimately produces an empty `text_style` dict alongside a non-empty `fields` list (`["link"]`), and the old guard would have silently dropped the request rather than sending it.

### TC-DOC139: Clearing a link via `link_url: null` removes it instead of erroring ⚠️ destructive

**Setup:** insert a paragraph "Visit example\n" in `{DOC_ID}`; apply `link_url: "https://example.com"` to the range covering "example" (same setup as TC-DOC30); note that range.

**Prompt**
**Playwright: required**
> "Clear the hyperlink on range {start}–{end} in doc {DOC_ID} by setting link_url to null."

**Checks**
- Tool completes without error (no `HttpError 400` / "Links must include at least one type")
- Response `requests: 1`
- `get_doc_structure` shows the run over that range now has `link_url: null` (not still `"https://example.com"`)
- 🔍 Visual check: the text no longer renders as a hyperlink (no blue/underline hyperlink styling). The request names only the `link` field, but Docs removes the underline it auto-added with the link (TC-DOC30) when the link is cleared, so `get_doc_structure` shows the run without `underline: true` as well (observed in the v0.9.2 pass)

**Cleanup:** delete the test paragraph

**Result:** ⚠️ PARTIAL (2026-07-27, live via `mcp-gee-sweet-kit`, `mcp-gee-sweet-qa-fixtures-doc` `{DOC_ID}`). Inserted "Visit example\n", linked "example" (indices 94–101) to `https://example.com`, then cleared it via `style_doc_range(..., link_url=null)` — no `HttpError 400`, `requests: 1`. `get_doc_structure` confirmed "example" split into its own run with `link_url: null` (previously carried the link). Visual/Playwright check not performed (no browser session in this pass); cleared status confirmed via the API's own structural response instead. Test paragraph deleted after.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run.

**Result (2026-09-04) ⚠️ PARTIAL**
link_url:null clear on [7,14]; no HttpError 400; requests:1; "example" run link_url:null on re-fetch. Visual not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Clearing the link also cleared the auto-added underline; TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Second "Visit example": linked [179,186], then `link_url: null` → `requests: 1`, no HttpError. Re-fetch: "example" run `link_url: null`, `underline: null`. Playwright: second line renders as plain black text, not a link (shot tc-doc12).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `link_url: null` on [90,94] → `requests: 1`, no 400; re-fetch run "link" `link_url: null`, `underline: null` (auto underline removed too). Playwright (tc-doc139.png, URL-verified): "P30 link test" plain black text, no hyperlink styling.

---

### TC-DOC140: `insert_softbreak_paragraph`'s `link_url: null` also clears rather than erroring (shared helper)

**Setup:** none — the line is inserted fresh by the call under test.

**Prompt**
> "Insert a soft-break paragraph at index 1 in doc {DOC_ID} with one line: text 'plain text, no link' and link_url null."

**Checks**
- Tool completes without error
- Response includes `line_ranges` with one entry
- `get_doc_structure` shows the inserted run has `link_url: null`

**Cleanup:** delete the inserted paragraph

**Result:** PASS (2026-07-27, live via `mcp-gee-sweet-kit`, same fixture doc). `insert_softbreak_paragraph(index=1, lines=[{"text": "plain text, no link", "link_url": null}])` completed without error, returned `line_ranges: [{"start_index": 1, "end_index": 20}]`. `get_doc_structure` confirmed the inserted run's `link_url: null`. Note: since `named_style_type` wasn't passed, the call's documented "covers the entire paragraph touched by the insert" behavior downgraded the existing "Test Document" HEADING_1 paragraph to NORMAL_TEXT (expected, not a defect) — restored via an explicit `style_doc_range` call after cleanup, fixture doc left in its original state.

**Result (2026-09-04) ✅ PASS**
insert_softbreak_paragraph index 1, line link_url:null; no error; line_ranges 1 entry; inserted run link_url:null.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — index 1, one line, link_url null → no error, `line_ranges: [{1,20}]`; the run's `link_url: null`. As in the 2026-07-27 note, the text joined the "Test Document" paragraph and the default NORMAL_TEXT restyled it (documented behaviour, throwaway copy).

Table cases DOC18/19/20/21/25/146 ran on one fresh doc "QA-orn-D tables" (1wN9rY...), one table per case, top-to-bottom 18, 19, 21, 25, 146; shared screenshot `shardD-2026-11-08-tc-doc18.png`, plus a raw `documents().get()` read (scratch script `tmp/D/rawget.py`, run from Aziz's worktree with its own token, read-only).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — line "plain text, no link" with `link_url: null` at index 1 → no error, `line_ranges` one entry [1,20]; run `link_url: null`. (The text joined the existing first paragraph, as the docstring's "the paragraph the inserted block ends up in" describes.)

Table cases DOC18/19/20/21/25/146 ran on one doc "H-tables" (5 tables via insert_doc_table, top-to-bottom 18, 19, 21, 25, 146), shared screenshot tc-doc18.png (URL-verified), plus raw documents().get() read (scratch script H/scripts/rawdoc.py from Aziz's worktree, read-only).

---

## Paragraph bullet inspection and repair — `get_doc_structure`'s `bullet` field, `create_paragraph_bullets`/`delete_paragraph_bullets` (issue #334)

### TC-DOC155: `get_doc_structure` surfaces `bullet.listId`/`bullet.nestingLevel` for list paragraphs ⚠️ destructive

**Setup:** none — list created fresh by the call under test.

**Prompt**
> "Write this Markdown to doc {DOC_ID}: '- Top level item\n    - Nested item\n', then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="- Top level item\n    - Nested item\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})`.

**Checks**
- Both list-item elements have a non-null `bullet` field, and both share the SAME `listId`
- "Top level item"'s `bullet.nestingLevel` is `0`
- "Nested item"'s `bullet.nestingLevel` is `1`

**Cleanup:** write fixture content back

**Result (2026-08-06) ❌ FAIL as originally written, ✅ PASS after test-case fix — run live against PR #524 (issue #334).** The prompt originally used a 2-space indent (`"- Top level item\n  - Nested item\n"`), which this codebase's `_md_to_html` (`sane_lists` extension, same as plain `python-markdown`) does not recognize as nested — both items render as a single flat `<ul>` with no nesting, so "Nested item" correctly reported `nestingLevel: 0` given that input; not a product bug, a test-case bug (`sane_lists`/`markdown` requires 4-space indent to nest a list). Fixed the prompt above to 4-space indent and re-ran: both items share one `listId`, "Top level item" is `nestingLevel: 0`, "Nested item" is `nestingLevel: 1` — PASS.
**Corrected (2026-10-17, #1044 audit):** the original FAIL was a product defect, not a test-case bug: 2-space nested Markdown should nest (TC-DOC105, TC-MD106). The PASS stands only for the rewritten 4-space prompt. Tracked in #1071.

**Result (2026-09-04) ✅ PASS**
write md (4-space nested); both list items bullet non-null, share listId kix.io6il1p3p40e; "Top level" nestingLevel 0, "Nested" nestingLevel 1.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc, `write_doc_content` with the 4-space Markdown: both items share listId `kix.m8npadf4rly`; "Top level item" nestingLevel 0, "Nested item" nestingLevel 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — "- Top level item\n    - Nested item\n" → both items `bullet` non-null with one listId (kix.844bc5b3645w); Top level nestingLevel 0, Nested 1.

---

### TC-DOC156: `create_paragraph_bullets` repairs a flat list by promoting specific paragraphs to a deeper nesting level (#334) ⚠️ destructive

**Background:** issue #334: `create_doc`'s Markdown conversion used to flatten an indented sub-list under a numbered item into the same single-level list, and there was no way to fix that after the fact short of delete-and-retype. Since #1228 (markdown-it, plan rule D1) that sub-list nests correctly, so #334's own repro no longer produces a flat list. This case builds the flat list directly instead, writing the three settings as top-level numbered items, and exercises the repair: `get_doc_structure`'s `bullet` field to see the flat list, then `create_paragraph_bullets` to nest the settings.

**Prompt**
**Playwright: required**
> "Write this Markdown to doc {DOC_ID}: '1. Select the snapshot\n2. Configure the instance:\n3. Instance identifier\n4. Instance class\n5. Storage encryption\n6. Click Restore\n', then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="1. Select the snapshot\n2. Configure the instance:\n3. Instance identifier\n4. Instance class\n5. Storage encryption\n6. Click Restore\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})` — note the `start_index`/`end_index` of the "Instance identifier" and "Storage encryption" paragraphs from this call's output.

Then: "Now nest the three settings paragraphs (Instance identifier through Storage encryption) one level deeper under item 2, and show me the structure again."

Tool calls: `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Instance identifier para start_index>, "end_index": <Storage encryption para end_index>, "nesting_level": 1}])` (one range spanning all three contiguous settings paragraphs), then `get_doc_structure(doc_id={DOC_ID})` again.

**Checks**
- First `get_doc_structure` call: all 6 items ("Select the snapshot" through "Click Restore") share one `listId`, all at `nestingLevel: 0`: the flat list #334 describes, with the three settings numbered 3–5 like their siblings
- `create_paragraph_bullets` call succeeds with no API error
- Second `get_doc_structure` call: "Select the snapshot", "Configure the instance", and "Click Restore" are still `nestingLevel: 0`; "Instance identifier", "Instance class", "Storage encryption" are now `nestingLevel: 1`, still sharing the same `listId` as their siblings
- The three promoted paragraphs' own text is unchanged (`"Instance identifier\n"` and so on) — no tab character leaked into `text` (confirms the Docs API fully consumes the leading tab characters used to signal nesting depth)
- 🔍 Visual check: the three settings render as a visually indented `a.`/`b.`/`c.` sub-list under "Configure the instance", and "Click Restore" now numbers as item 3 (not item 6)

**Cleanup:** write fixture content back

**Result (2026-08-06) ❌ FAIL — run live against PR #524 (issue #334).** First `get_doc_structure` call matches expectations (all 6 items share one `listId` at `nestingLevel: 0`, confirming the flattening). The repair step fails: after `create_paragraph_bullets(ranges=[{"start_index": 45, "end_index": 114, "nesting_level": 1}])` (single range spanning all three contiguous settings paragraphs — the tool's own documented "safe" pattern), a second `get_doc_structure` shows **all three settings paragraphs still at `nestingLevel: 0`** — the promotion had no effect. Worse, the leading tab character the tool inserts to signal depth was never consumed by the Docs API: "Instance identifier"'s own `text` field literally reads `"\t   - Instance identifier\n"`, tab included — contradicting this test's own third check ("no visible tab character leaked into text") and the tool's docstring claim that the API "consumes (removing)" the tab once applied. This is the PR's own flagship, headline use case (#334's original repro) and it does not work at all as implemented. Sent back to Dev (PR #524 comment) rather than approved.

**Result (2026-08-06, round 2) ❌ FAIL — re-verified live against fix commit `a36f1c7`.** The `nestingLevel`/tab-leak failure from round 1 is fixed: the second `get_doc_structure` call now shows "Instance identifier"/"Instance class"/"Storage encryption" correctly at `nestingLevel: 1` sharing the sibling `listId`, with no leaked tab in `text`. However, this test's own 🔍 visual check now fails for a new reason: a Playwright screenshot of the result shows the **entire list rendered as unordered bullets (●/○) instead of numbers** — "Click Restore" is a bullet, not "3.". Confirmed via a control doc (identical markdown, no `create_paragraph_bullets` call) that the pre-repair list renders correctly numbered 1–6, so the repair call itself is what strips the numbering. Root cause: the fix's fixed algorithm applies one `bullet_preset` to the entire merged run (the requested paragraphs plus every already-listed neighbor it sweeps in as context) — since this test's own documented tool call doesn't pass `bullet_preset` (defaults to `BULLET_DISC_CIRCLE_SQUARE`), it silently overwrites the numbering of "Select the snapshot"/"Configure the instance"/"Click Restore" even though the caller never asked to touch those paragraphs' preset. The round 1 code-review's two non-blocking findings (uncaught `KeyError` on a malformed range, unvalidated negative `nesting_level`) are both fixed and confirmed live; the original multi-range-fragmentation finding is also fixed and confirmed live (3 single-paragraph ranges at depths 0/1/0 now correctly share one `listId`). Sent back to Dev (PR #524 comment) rather than approved.

**Result (2026-08-06, round 3) ✅ PASS — re-verified live against fix commit `9ae16ee`.** Round 2's numbering regression is fixed: `create_paragraph_bullets` now reads the existing list's own glyph info from the document's `lists` map (`infer_preset`) when the caller doesn't pass `bullet_preset` explicitly, instead of defaulting to unordered bullets. Re-ran this test's exact documented call (no `bullet_preset`) — a Playwright screenshot confirms the list renders correctly: "1./2./3." for the top-level items, "a./b./c." for the promoted settings paragraphs, "Click Restore" still "3." All of this test's own checks pass. Also spot-checked the fix's new conflicting-preset validation: two directly-adjacent ranges with different explicit `bullet_preset`s split cleanly into two separate lists (no error, reasonable default); a mediated 3-paragraph case (two explicit, conflicting presets bridged by an already-listed paragraph with no explicit preset) correctly returns `{"error": "conflicting bullet_preset values among contiguous paragraphs..."}` as the docstring describes — the docstring's phrasing ("two explicitly-requested contiguous paragraphs") is a little imprecise about requiring same-run membership rather than literal adjacency in the caller's `ranges` list, but the behavior itself is correct and safe; noted as a non-blocking documentation nit, not filed as a ticket. Re-confirmed no regression on the original multi-range-fragmentation repro (3 single-paragraph ranges at depths 0/1/0 still land in one shared `listId` with correct depths). `qa-approved` applied.

**Result (2026-09-04) ✅ PASS**
1./2./3. + nested a./b./c., "Click Restore" still "3." — #334 fix holds

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc. First structure: all 6 items share one listId at level 0. `create_paragraph_bullets([45,99] nesting 1)` → `requests: 6`, no error. Second structure: Select/Configure/Click Restore at 0; the three settings at 1; one shared listId; text unchanged, no tab leaked. Playwright: 1./2. with a./b./c. nested under Configure, and "Click Restore" is 3. (shot tc-doc156).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — First structure: all 6 items one listId, level 0. `create_paragraph_bullets([45,99], nesting_level 1)` → `requests: 6`, no error. After: Select/Configure/Click Restore L0, the three settings L1, all one listId; texts unchanged, no tab. Playwright (tc-doc156.png, URL-verified): 1., 2., a./b./c. indented, "3. Click Restore".

---

### TC-DOC157: `delete_paragraph_bullets` removes list membership from a range, leaving paragraph text untouched ⚠️ destructive

**Setup:** none — list created fresh by the call under test.

**Prompt**
> "Write this Markdown to doc {DOC_ID}: '- First item\n- Second item\n- Third item\n', then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="- First item\n- Second item\n- Third item\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})` — note "Second item"'s `start_index`/`end_index`.

Then: "Remove the bullet from just the second item, and show me the structure again."

Tool calls: `delete_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Second item start_index>, "end_index": <Second item end_index>}])`, then `get_doc_structure(doc_id={DOC_ID})` again.

**Checks**
- After the call: "First item" and "Third item" still have non-null `bullet` fields (unaffected)
- "Second item"'s `bullet` field is now `null`
- "Second item"'s `text` is still exactly "Second item\n" (unchanged)

**Cleanup:** write fixture content back

**Result (2026-08-06) ✅ PASS — run live against PR #524 (issue #334).** All three checks confirmed exactly as specified: "First item"/"Third item" kept their `bullet` field and shared `listId`, "Second item"'s `bullet` became `null`, and its `text` was unchanged.

**Result (2026-09-04) ✅ PASS**
3-item list; delete_paragraph_bullets "Second item" [12,24] -> requests:1; First/Third keep bullet, Second bullet:null, Second text "Second item\n" unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc. Deleting [12,24] → `requests: 1`. First/Third keep listId `kix.f9edw1oie4w`; Second `bullet: null`, text "Second item\n" unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — delete on "Second item" [12,24] → `requests: 1`; First/Third keep their bullet, Second `bullet: null`, text "Second item\n" unchanged.

---

### TC-DOC331: `create_paragraph_bullets` — an all-`nesting_level>=1` run renders the correct nested glyph, not the disc (#713) ⚠️ destructive

_Was TC-DOC191 until #1674, when another case kept that ID._

**Background:** issue #713 — `create_paragraph_bullets` (`style.py`) has the same collapse-to-`nestingLevel 0` bug that `emitter.py` had under #439 (fixed in PR #711, covered by `docs_content.md` TC-DOC190). `createParagraphBullets` assigns each covered paragraph `nestingLevel = (its leading-tab count) − (the minimum leading-tab count across the whole call's range)`, so a formed run in which every paragraph sits at `nesting_level >= 1` — no level-0 member to anchor the inference — collapsed entirely to `nestingLevel 0`: the per-level indent was bumped so it *looked* nested, but the rendered glyph was the depth-0 disc (●) instead of the depth-1 circle (○). Reachable either by passing only `nesting_level >= 1` ranges, or when the same-`listId` contiguous-neighbour expansion pulls in only paragraphs already at level >= 1. Fixed by wrapping such a run with a throwaway 0-tab anchor paragraph (`insertText "\n"` at `run_start` → `createParagraphBullets` over the range extended by 1 → `deleteContentRange` the anchor), mirroring `emitter.py`'s #439 fix — the insert (+1) and delete (−1) cancel, so positions outside the run are unaffected.

**Prompt**
**Playwright: required**
> "Write this Markdown to doc {DOC_ID}: '- Alpha\n- Beta\n- Gamma\n', then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="- Alpha\n- Beta\n- Gamma\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})` — note the `start_index` of "Alpha" and the `end_index` of "Gamma".

Then: "Now indent all three items one level deeper, and show me the structure again."

Tool calls: `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Alpha start_index>, "end_index": <Gamma end_index>, "nesting_level": 1}])` (one range covering all three items — the formed run has no level-0 member), then `get_doc_structure(doc_id={DOC_ID})` again.

**Checks**
- First `get_doc_structure`: "Alpha"/"Beta"/"Gamma" share one `listId`, all at `nestingLevel: 0`.
- `create_paragraph_bullets` call succeeds with no API error.
- Second `get_doc_structure`: all three paragraphs' `bullet.nestingLevel` is now `1` (not `0`), still sharing the same `listId`; no leaked tab or stray anchor `"\n"` in any `text` field; no extra empty list paragraph left behind.
- Precise structural confirmation (`get_doc_structure` doesn't expose the glyph): a script-driven `documents().get()` shows each of the three paragraphs with `bullet.nestingLevel == 1`, and that list's `listProperties.nestingLevels[1].glyphSymbol` is the circle (○), not `nestingLevels[0]`'s disc (●).
- 🔍 Visual check: a Playwright screenshot shows all three items rendered with the depth-1 circle glyph (○) at a single indented level — not the depth-0 disc (●).

**Result (2026-09-11) ✅ PASS** — run live against PR #723 (commit `9bd4ca1`), script-driven `documents().get()` + Playwright visual check.
First `get_doc_structure`: "Alpha"(1-7)/"Beta"(7-12)/"Gamma"(12-18) share one `listId`, all `nestingLevel: 0`. `create_paragraph_bullets(ranges=[{start_index:1, end_index:18, nesting_level:1}])` → no error, 7 requests (delete + 3 tab inserts + anchor insert + create + anchor delete — the isolated-run anchor-wrap shape). Second `get_doc_structure`: all three still share one `listId` (new list, as expected — delete+recreate always spawns a fresh one), now `nestingLevel: 1`, indices and text unchanged ("Alpha\n"/"Beta\n"/"Gamma\n", no leaked tab or stray anchor `\n`), trailing empty paragraph still `bullet: null`. Raw `documents().get()` on that `listId`: `nestingLevels[1].glyphSymbol == '○'` vs. `nestingLevels[0] == '●'` — the fix confirmed structurally, matching TC-DOC190's own `emitter.py` result. Playwright screenshot: Alpha/Beta/Gamma render the hollow-circle (○) glyph at one indented level, not the disc (●).

Note: sharing the fixture doc to the Playwright browser's own Google identity (TC-DOC190's mechanism) was blocked by the Claude Code auto-mode classifier this round; navigated directly instead once the human logged the Playwright browser into an account that already has access to the fixture — no share/revoke needed. Record which approach worked for the next run rather than assuming TC-DOC190's share-based one still does.

**Result (2026-09-12) ✅ PASS (regression check, PR #735/#727)** — PR #727 extracted this fix's insert/createParagraphBullets/deleteContentRange triple into a shared `isolated_bullet_run_wrap_requests` helper (`indices.py`), reused by both `style.py` (here) and `emitter.py`. Re-ran the tool-call steps above (not the full Playwright/glyph pass, since the underlying mechanism is unchanged from the 2026-09-11 PASS — only its call site moved): `create_paragraph_bullets(ranges=[{start_index:1, end_index:18, nesting_level:1}])` → no error, 7 requests. Second `get_doc_structure`: all three share one new `listId`, `nestingLevel: 1`, text/indices unchanged, no leaked tab or anchor artifact, trailing paragraph still `bullet: null` — confirms the extraction is behavior-preserving. `tests/test_docs_indices.py`/`tests/test_docs_style.py` (79 tests) pass. Fixture restored to baseline.

**Result (2026-09-12) ✅ PASS (re-verification, fix `31d5dd2`, PR #735)** — Ash's fix drops the redundant `min_nesting` seed, computing it once via `min(u["nesting_level"] for u in run)`. Re-ran the tool-call steps: `create_paragraph_bullets` → 7 requests, no error; second `get_doc_structure` shows all three items sharing one new `listId`, `nestingLevel: 1`, text/indices unchanged, no leaked artifacts — identical outcome to the pre-fix run. `tests/test_docs_style.py`/`tests/test_docs_indices.py` (79 tests) pass. Fixture restored.

**Cleanup:** write fixture content back to the documented baseline (`docs/qa/setup.md`), NOT the Alpha/Beta/Gamma test content used above — an earlier version of this line told the next run to restore Alpha/Beta/Gamma itself, which would have permanently overwritten the real fixture baseline: `write_doc_content(doc_id={DOC_ID}, content='<h1>Test Document</h1><p>This document is used for QA testing of mcp-gee-sweet.</p><ul><li>Item one</li><li>Item two</li></ul>')`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc; Playwright visual checks plus raw documents().get() reads.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc. Alpha/Beta/Gamma started on one listId at level 0. `create_paragraph_bullets([1,18] nesting 1)` → `requests: 8`, no error (one more than the 7 recorded earlier, consistent with #1069's indent reset). After: all three on one new listId at nestingLevel 1, text/indices unchanged, no anchor left behind, trailing paragraph `bullet: null`. Raw read: nestingLevels[1] glyph ○ vs [0] ●, and indents 72/54. Playwright: three ○ items at one indented level (shot tc-doc191).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Before: one listId, all L0. `create_paragraph_bullets([1,18], nesting_level 1)` → `requests: 8`, no error. Raw: all three L1 in one (new) list, level-1 glyph '○', texts "Alpha\n"/"Beta\n"/"Gamma\n" with no tab/anchor, trailing empty paragraph unlisted. Playwright (tc-doc191.png, URL-verified): three hollow-circle bullets at one indented level.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Throwaway doc. Before: one `listId`, all level 0. `create_paragraph_bullets([1,18], nesting_level 1)` → `requests: 8`, no error. Raw read: all three at level 1 on one new `listId`, its level-1 glyph `○`, text and indices unchanged, trailing empty paragraph unlisted. Playwright (URL-verified): three hollow-circle bullets at one indented level.

---

### TC-DOC328: `create_paragraph_bullets` sets `nesting_level` absolutely on already-listed paragraphs (#1069) ⚠️ destructive

_Was TC-DOC234 until #1674, when another case kept that ID._

**Background:** issue #1069. `deleteParagraphBullets` leaves a level-N item indented 36pt × N, and `createParagraphBullets` counts that leftover indent as depth on top of the tabs the tool inserts. So on a paragraph that was already a list item, the tool added the requested level to the current one: re-running the same 0/1/2 call gave 0/2/4, and a call naming one paragraph moved its untouched expanded neighbours too. Fixed by zeroing `indentStart`/`indentFirstLine` over each run after its `deleteParagraphBullets` and before the tab inserts, so the tabs alone set the level.

**Prompt**
> "Write three plain paragraphs Alpha, Beta, Gamma to doc {DOC_ID}, then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="Alpha\n\nBeta\n\nGamma\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})`. Note each paragraph's `start_index`/`end_index`.

Then: "Make them a numbered list at levels 0, 1 and 2."

Tool calls: `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Alpha start>, "end_index": <Alpha end>, "nesting_level": 0, "bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"}, {"start_index": <Beta start>, "end_index": <Beta end>, "nesting_level": 1, "bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"}, {"start_index": <Gamma start>, "end_index": <Gamma end>, "nesting_level": 2, "bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"}])`, then `get_doc_structure(doc_id={DOC_ID})`.

Then: "Run exactly the same call again." Repeat the same `create_paragraph_bullets` call with the indices from the latest `get_doc_structure`, then `get_doc_structure(doc_id={DOC_ID})`.

Then: "Set only Beta to level 1." Tool calls: `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Beta start>, "end_index": <Beta end>, "nesting_level": 1}])`, then `get_doc_structure(doc_id={DOC_ID})`.

Then: "Flatten Gamma to level 1, then put it back at level 2." Tool calls: `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Gamma start>, "end_index": <Gamma end>, "nesting_level": 1}])`, `get_doc_structure(doc_id={DOC_ID})`, `create_paragraph_bullets(doc_id={DOC_ID}, ranges=[{"start_index": <Gamma start>, "end_index": <Gamma end>, "nesting_level": 2}])`, `get_doc_structure(doc_id={DOC_ID})`.

**Checks**
- After the first bullet call: Alpha/Beta/Gamma share one `listId` at `nestingLevel` 0/1/2.
- After the repeated call: still 0/1/2, not 0/2/4.
- After the Beta-only call: still 0/1/2; Gamma, pulled in as a neighbour, keeps level 2.
- After flattening Gamma: 0/1/1. After putting it back: 0/1/2, not 3.
- Every `create_paragraph_bullets` call returns no error, and after each one all three paragraphs share one `listId`, with no leaked tab in any `text` field and no extra empty paragraph.

**Cleanup:** write fixture content back to the documented baseline (`docs/qa/setup.md`): `write_doc_content(doc_id={DOC_ID}, content='<h1>Test Document</h1><p>This document is used for QA testing of mcp-gee-sweet.</p><ul><li>Item one</li><li>Item two</li></ul>')`.

**Result (2026-10-24) ✅ PASS (PR #1216 round 1, head `5de64c4`, Sky)** — Run on a throwaway doc (created via `create_doc`, trashed afterward) instead of the shared fixture, so no fixture cleanup was needed. All steps as written: the first numbered call gave 0/1/2 on one `listId`; the repeated call gave 0/1/2 (not 0/2/4); the Beta-only call gave 0/1/2 with Gamma kept at 2; flattening Gamma gave 0/1/1, and putting it back gave 0/1/2 (not 3). Every call returned 5 requests and no error. No tab leaked into any `text`, and no paragraph was added: the trailing empty paragraph came from the markdown write and was there before the first call. Extra probes: (a) an emitter-written 0/1/2 list (`- pa` / 4-space `- pb` / 8-space `- pc`), re-bulleting only `pb` at level 1, gave 0/1/2, and a raw `documents().get()` showed the preset indents 36/18, 72/54, 108/90, so the explicit 0pt reset doesn't survive the bullet. (b) `delete_paragraph_bullets` over the three left `pa` with no indent and `pb`/`pc` at 36/36 and 72/72, as the new docstring says. Then `create_paragraph_bullets` on `pb`@1 + `pc`@2 (the #713 anchor path, starting from leftover indent) gave 1/2, with the anchor removed (7 requests), and the same result again on a repeat. (c) A quoted list item (72/54 + `borderLeft`) came out at 36/18 with the border kept; that's the pre-existing #1090, not this PR. `get_doc_as_markdown` still printed the `>`. Note for the next run: this markdown parser needs 4-space list nesting, and a 2-space nested item is written flat at level 0, quoted or not.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard D on `mcp-gee-sweet-ash`** — Throwaway doc. First numbered call → 0/1/2 on one listId; the repeat stays 0/1/2 (indents 36/72/108, not doubled); Beta-only → 0/1/2 with Gamma kept at 2; flattening Gamma → 0/1/1, back to 2 → 0/1/2. Every call returned `requests: 5` and no error, with one shared listId each time, no leaked tab and no extra paragraph. Intermediate states read through a raw `documents().get()`, the last two through `get_doc_structure`.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Throwaway doc. Levels 0/1/2 after the first call's repeat and after the Beta-only call, 0/1/1 after flattening Gamma, 0/1/2 after putting it back. The levels right after the first call weren't read separately. Every call returned `requests: 5` with no error, and each read showed one shared `listId`, no leaked tab and no extra paragraph.

---
Cleanup: run folder QA-orn-D-2026-11-08 trashed (not permanent), along with every doc in it. No case failed, so nothing was kept. The fixture doc was only read. Totals: 31 PASS, 0 FAIL, 0 PARTIAL, 0 SKIP.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Levels after each step (all `requests: 5`, no error, one listId each time, no leaked tab, no extra paragraph): first call 0/1/2; repeat 0/1/2; Beta-only 0/1/2; Gamma→1 0/1/1; Gamma→2 0/1/2. Indents 36/72/108 matched levels throughout.

---

## `create_paragraph_bullets`/`delete_paragraph_bullets`: what sits inside an item, adjacent lists, quotes (#1339)

Each case runs on a throwaway doc made with `create_doc(content_format="markdown")` and trashed afterward. Read `nestingLevel`, `listId` and the indents through a raw `documents().get()` (`get_doc_structure` has no indents), or through `get_doc_structure` where only levels and `listId`s are checked.

### TC-DOC280: Re-bulleting an item after a nested list of the other type keeps the numbering (#1288) ⚠️ destructive ⚠️ requires-oauth

**Background:** #1288. The converter writes `1. A` / `- a1` / `2. B` / `3. C` as one numbered list (A, B, C share a `listId`) with a bullet list (a1) inside A. The tool's same-list expansion stopped at a1, so re-bulleting B made B and C a new list showing 1., 2. It now takes in everything inside the item (a1), bullets A..C in one call, and takes a1 back out as its own bullet list.

**Prompt**
**Playwright: required**
> "Make a doc with this Markdown: '1. A\n    - a1\n2. B\n3. C\n'. Then re-bullet B without changing anything."

Tool calls: `create_doc(title="TC-DOC280", content="1. A\n    - a1\n2. B\n3. C\n", content_format="markdown")`, `get_doc_structure(doc_id=<id>)` (note B's indices and every `listId`), `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <B start>, "end_index": <B end>}])`, `get_doc_structure(doc_id=<id>)`, `get_doc_as_markdown(doc_id=<id>)`.

**Checks**
- Before and after: A, B and C share one `listId` at level 0; a1 has a different `listId` at level 1.
- `get_doc_as_markdown` reads `1. A`, `   - a1`, `2. B`, `3. C`.
- On screen: the doc shows 1. A, ○ a1, 2. B, 3. C.
- Repeat the call on C, then on A: the same structure after each.

**Cleanup:** trash the doc.

**Result (2026-11-28) 🟡 PARTIAL — Kit, QA round 1 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `9201ff8c`, reconnected after the reset**
Before: A, B, C on one `listId` at level 0 and a1 on its own at level 1, at (18, 36) / (54, 72). After re-bulleting B, then C, then A (a raw `documents().get()` after each): the same grouping, levels and indents each time. `get_doc_as_markdown`: `1. A` / `   - a1` / `2. B` / `3. C`. Not run: the on-screen check (Playwright not connected). Doc trashed.
Extra probes: (1) a native checklist (`BULLET_CHECKBOX`, made with this tool) nested under A comes back a decimal numbered list when B is re-bulleted; before this PR a nested list wasn't touched. (2) A list item whose `borderLeft` was set to width 0 (Docs keeps the key, `width: {unit: PT}`) moves from (18, 36) to (54, 72) when a neighbour is re-bulleted. (3) `1. A1` / `- B1` / `- B2` / `- B3` / `2. A2`, requesting A1 and B2 (level 1) in one call: B2 moves into A's numbered list (export `1. B2`) and B1 and B3 become two lists. All three sent back.

**Result (2026-11-28) 🟡 PARTIAL — Kit, QA round 2 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `32e4d53e`, reconnected after the reset**
Re-bulleting B, then C, then A: A, B, C on one `listId` at level 0 after each, and a1 on its own at level 1 (the converter's bullet list passes `_exact_preset`). `get_doc_as_markdown`: `1. A` / `   - a1` / `2. B` / `3. C`. Not run: the on-screen check (Playwright not connected). Round 1's probes are TC-DOC284 now. Doc trashed.

**Result (2026-11-28) ✅ PASS — Kit, QA round 4 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `b98ebab0`, reconnected after the reset; Playwright account check passed on this doc's title**
Re-bulleting B, then C, then A. On screen (URL-verified, title "TC-DOC280"): 1. A, ○ a1, 2. B, 3. C. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Before: A, B, C one listId L0 (18,36); a1 own listId L1 (54,72). Re-bulleted B (`requests: 10`), then C, then A: after each raw read the same grouping, levels and indents. `get_doc_as_markdown` → `1. A` / `   - a1` / `2. B` / `3. C`. Playwright (tc-doc280.png, URL-verified, title TC-DOC280): 1. A, ○ a1, 2. B, 3. C.

### TC-DOC281: Re-bulleting an item after a paragraph inside the item above keeps the numbering (#1339) ⚠️ destructive ⚠️ requires-oauth

**Background:** found while fixing #1288 (live, 2026-11-28): the expansion also stopped at an unlisted paragraph inside an item (#1094's block in an item, indented to the item's text), with the same restart. It now takes the block in and gives it back: bullet removed, its own indents restored.

**Prompt**
**Playwright: required**
> "Make a doc with this Markdown: '1. A\n\n   inside A\n\n2. B\n    - b1\n\n    inside b1\n\n    - b2\n3. C\n'. Then re-bullet C without changing anything."

Tool calls: `create_doc(title="TC-DOC281", content=<above>, content_format="markdown")`, raw `documents().get()` (note every paragraph's `listId`, level and indents), `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <C start>, "end_index": <C end>}])`, raw `documents().get()`, `get_doc_as_markdown(doc_id=<id>)`.

**Checks**
- After: A, B and C share one `listId`; b1 and b2 each keep a list of their own at level 1; "inside A" and "inside b1" have no bullet and keep the indents they had before (36/36).
- `get_doc_as_markdown` matches its output before the call.
- On screen: C shows 3.

**Cleanup:** trash the doc.

**Result (2026-11-28) 🟡 PARTIAL — Kit, QA round 1 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `9201ff8c`, reconnected after the reset**
After re-bulleting C: A, B, C share one `listId`; b1 and b2 keep their own lists at level 1; "inside A" and "inside b1" are unlisted at (36, 36), as before. `get_doc_as_markdown` reads the input back. Not run: the on-screen check (Playwright not connected). Doc trashed.
Extra probe, a block inside a *nested* item: `1. A` / `    - b1` / `      inside b1` (72, 72) / `2. B`. Re-bulleting A gave A a new `listId` and left B on the old one, so B restarts at 1: the walk stops at a block inside the sublist's item. Sent back.

**Result (2026-11-28) 🟡 PARTIAL — Kit, QA round 2 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `32e4d53e`, reconnected after the reset**
After re-bulleting C: A, B, C on one `listId`; b1 and b2 on lists of their own at level 1; "inside A" and "inside b1" unlisted at (36, 36). Not run: the on-screen check (Playwright not connected). The nested-item block probe from round 1 is TC-DOC284 step 4 now, which passed. Doc trashed.

**Result (2026-11-28) ✅ PASS — Kit, QA round 4 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `b98ebab0`, reconnected after the reset; Playwright signed in**
After re-bulleting C: A, B, C on one `listId`; b1 and b2 on their own lists at level 1; "inside A" and "inside b1" unlisted at (36, 36). On screen (URL-verified, title "TC-DOC281"): 1. A / inside A / 2. B / ○ b1 / inside b1 / ○ b2 / 3. C. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Re-bulleted C (`requests: 21`). Raw before and after identical in shape: A, B, C one listId; b1 and b2 own lists at L1; "inside A" and "inside b1" unlisted at (36,36). Export after: `1. A\n\n   inside A\n\n2. B\n   - b1\n\n   inside b1\n\n   - b2\n3. C`, which reads the input back (the pre-call export wasn't captured; the raw structure before/after is identical). Playwright (tc-doc281.png, URL-verified): 1. A / inside A / 2. B / ○ b1 / inside b1 / ○ b2 / 3. C.

### TC-DOC282: A paragraph bulleted right after a same-style list starts its own list, at the requested level (#1297) ⚠️ destructive ⚠️ requires-oauth

**Background:** #1297, option B (maintainer, 2026-11-01). `createParagraphBullets` joins a range to the list of the paragraph just before it when the presets match, counting levels from that paragraph's. So a level-1 numbered Z after `1. P` / `1. a` landed in P's list at level 2, and re-bulleting "Paren one" (its own numbered list, right after another) moved it into the list above as 3. Every span after a listed paragraph now goes through the anchor wrap with a barrier.

**Prompt**
**Playwright: required**
> "Make a doc with this Markdown: '1. P\n    1. a\n\nZ\n\n1. Dot one\n2. Dot two\n\n1) Paren one\n'. Re-bullet 'Paren one' without changing anything, then make Z a numbered item at level 1."

Tool calls: `create_doc(title="TC-DOC282", content=<above>, content_format="markdown")`, `get_doc_structure(doc_id=<id>)`, `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <Paren one start>, "end_index": <Paren one end>}])`, `get_doc_structure(doc_id=<id>)`, `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <Z start>, "end_index": <Z end>, "nesting_level": 1, "bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"}])`, `get_doc_structure(doc_id=<id>)`.

**Checks**
- After the first call: "Paren one" has a `listId` of its own, not Dot one's, at level 0.
- After the second: Z has a `listId` of its own, not P's, at `nestingLevel` 1. Dot one's list is unchanged.
- No leaked tab or extra empty paragraph anywhere.
- On screen: "Paren one" shows 1.; Z shows a. indented one level.

**Cleanup:** trash the doc.

**Result (2026-11-28) 🟡 PARTIAL — Kit, QA round 1 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `9201ff8c`, reconnected after the reset**
After the first call: "Paren one" on a `listId` of its own at level 0, Dot one's list unchanged. After the second: Z on a `listId` of its own at level 1, (54, 72); P's and Dot one's lists unchanged. No leaked tab or extra paragraph. Not run: the on-screen check (Playwright didn't connect in this session: `npx` not on PATH). Doc trashed.

**Result (2026-11-28) ✅ PASS — Kit, QA round 4 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `b98ebab0`, reconnected after the reset; Playwright signed in**
After the first call: "Paren one" on a `listId` of its own at level 0. After the second: Z on a `listId` of its own at level 1, (54, 72); P's and Dot one's lists unchanged, with no leaked tab or extra paragraph. On screen (URL-verified, title "TC-DOC282"): 1. P / a. a / a. Z / 1. Dot one / 2. Dot two / 1. Paren one. "Paren one" shows 1., and Z shows a., indented one level. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — After re-bulleting "Paren one" (`requests: 5`): own new listId at L0, Dot list unchanged. After Z at level 1 numbered (`requests: 6`): Z own listId at L1 (54,72), P's and Dot's lists unchanged; no leaked tab or extra paragraph. Playwright (tc-doc282.png, URL-verified): 1. P / a. a / a. Z / 1. Dot one / 2. Dot two / 1. Paren one.

### TC-DOC283: Quoted paragraphs keep their quote's indent through both bullet tools (#1090) ⚠️ destructive ⚠️ requires-oauth

**Background:** #1090. `createParagraphBullets` sets a list level's own indents and `deleteParagraphBullets` sets 36pt per level (both confirmed live), so a quoted paragraph lost its quote's 36pt: it kept the gray bar but sat where an unquoted one would, and after a delete the export dropped the `>`. Both tools now read each paragraph's quote depth before their requests and put the quote's indent back on top.

**Prompt**
> "Make a doc with this Markdown: '> - Quoted item one\n>     - Quoted nested\n> - Quoted item two\n\nPlain\n\n> Quoted plain\n\n> 1. QA\n>     - qa1\n> 2. QB\n'. Re-bullet 'Quoted item one', bullet 'Quoted plain', re-bullet QB, then remove the bullets from 'Quoted item one' and 'Quoted nested'."

Tool calls: `create_doc(title="TC-DOC283", content=<above>, content_format="markdown")`, raw `documents().get()`, then `create_paragraph_bullets` on each of "Quoted item one", "Quoted plain" and QB in turn (no level or preset), raw `documents().get()` after each, then `delete_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <Quoted item one start>, "end_index": <Quoted nested end>}])`, raw `documents().get()`, `get_doc_as_markdown(doc_id=<id>)`.

**Checks**
- After each `create_paragraph_bullets`: every quoted item reads (`indentFirstLine`, `indentStart`) = (54, 72) at level 0 and (90, 108) at level 1, with its `borderLeft`; "Quoted plain" is a level-0 item at (54, 72). qa1 keeps a bullet list of its own between QA and QB.
- After the delete: "Quoted item one" and "Quoted nested" are both at (36, 36), their quote's indent alone, unlisted, with their `borderLeft`. `get_doc_as_markdown` writes both as `> ` one quote deep, not `> > Quoted nested` (PR #1662 QA round 1).
- Then re-bullet both in one call (`create_paragraph_bullets` with "Quoted item one" at `nesting_level` 0 and "Quoted nested" at 1): (54, 72) and (90, 108) again, not (126, 144).

**Cleanup:** trash the doc.

**Result (2026-11-28) ✅ PASS — Kit, QA round 1 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `9201ff8c`, reconnected after the reset**
Before: quoted items at (54, 72) / (90, 108), "Quoted plain" unlisted at (36, 36), all with a 3pt `borderLeft`. After each `create_paragraph_bullets`: "Quoted item one" (54, 72), "Quoted nested" (90, 108), "Quoted plain" a level-0 item at (54, 72), QB (54, 72) with qa1 still on its own bullet list at (90, 108), every border kept. After the delete: (36, 36) and (72, 72), unlisted, borders kept; the export writes `> Quoted item one` and `> > Quoted nested`. Doc trashed.
Extra probe, re-bulleting the two deleted items in one call (item one at level 0, nested at level 1): "Quoted nested" lands at (126, 144), not (90, 108). Its leftover 36pt level indent reads as a second quote level. Sent back.

**Result (2026-11-28) ✅ PASS — Kit, QA round 2 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `32e4d53e`, reconnected after the reset**
After each `create_paragraph_bullets`: "Quoted item one" (54, 72), "Quoted nested" (90, 108), "Quoted plain" a level-0 item at (54, 72), QB (54, 72) with qa1 on its own bullet list at (90, 108), every border kept. After the delete: both items unlisted at (36, 36) with their borders; the export writes `> Quoted item one` / `>` / `> Quoted nested`, one quote deep. The re-bullet round trip gives (54, 72) and (90, 108). Doc trashed.
Extra probes, a quoted paragraph beside a list: (1) `- A` / `> x` (x at (36, 36), touching A) and `1. N1` / `    1. n2` / `> y`: `create_paragraph_bullets` on x, then on y, leaves each at (18, 36) with its border, the #1090 symptom (expected (54, 72), which round 1's head gave). `_item_holding` reads each as a block inside the item above it and takes that item's quote depth of 0. (2) `- A` / `  > q` (72, 72) / `- B`, bulleting q: (90, 108), a quote two deep, not (54, 72). (3) `1. A` / `   > q` / `2. B`, re-bulleting B: B on a new `listId`, and the export reads `1. B`; the walk doesn't take in a quoted block inside an unquoted item. All three sent back.

**Result (2026-11-28) ✅ PASS — Kit, QA round 3 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `313de8e5`, reconnected after the reset**
The same calls as round 2, with the same results: every quoted item at (54, 72) / (90, 108) with its border, "Quoted plain" a level-0 item at (54, 72), qa1 on its own list, both deleted items at (36, 36), and the round trip back at (54, 72) / (90, 108). Round 2's probes are TC-DOC285 now, which passed. Doc trashed.

**Result (2026-11-28) ✅ PASS — Kit, QA round 4 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `b98ebab0`, reconnected after the reset**
The same calls, with the same results as round 3: quoted items at (54, 72) / (90, 108) with their borders, "Quoted plain" a level-0 item at (54, 72), qa1 on its own list, and the delete-then-re-bullet round trip back at (54, 72) / (90, 108). Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Before: quoted items (54,72)/(90,108), "Quoted plain" unlisted (36,36), all 3pt borderLeft. After "Quoted item one" (`requests: 7`), "Quoted plain" (4), QB (13): items (54,72)/(90,108), "Quoted plain" L0 at (54,72), QB (54,72) with qa1 still its own list at (90,108), every border kept. Delete over item one + nested (`requests: 3`): both unlisted at (36,36) with borders; export `> Quoted item one\n>\n> Quoted nested` (one quote deep). Re-bullet both in one call (L0/L1): (54,72)/(90,108).

### TC-DOC284: What the walk keeps out, and what it keeps in its own list (PR #1662 QA round 1) ⚠️ destructive ⚠️ requires-oauth

**Background:** PR #1662's QA round 1. The walk past what sits inside an item re-created a nested list with one of the two presets, so a nested checklist came back numbered; it stopped at a block inside a nested item; it moved a requested paragraph of a nested list into the outer list, splitting its own; and a zero-width left border read as a quote. Now a nested list goes back out only when a preset remakes it exactly (else the walk stops, as before #1288's fix), a block is checked against the listed paragraph just before it, a requested paragraph kept deeper than its item stays in its own list, and a quote needs a border with a width.

**Prompt**
> "Make a doc with this Markdown: '1. A\n    - a1\n2. B\n\nX\n\n1. A1\n    - B1\n    - B2\n    - B3\n2. A2\n\nY\n\n1. P\n    - p1\n\n      inside p1\n\n2. Q\n\nZ\n\n- edge\n'. Make a1 a checklist item, then work on each list."

Tool calls: `create_doc(title="TC-DOC284", content=<above>, content_format="markdown")`, raw `documents().get()`. Make a1 a checklist with a raw `batchUpdate`: `deleteParagraphBullets` over a1, zero its `indentStart`/`indentFirstLine`, insert `"\t"` then `"\n\n"` at its start, `createParagraphBullets` with `BULLET_CHECKBOX` from its start + 1 to its end + 3, `deleteContentRange` the two inserted newlines. Set "edge"'s `borderLeft` to width 0 with a raw `updateParagraphStyle` (`fields: "borderLeft"`). Then, each followed by a raw `documents().get()`:
1. `create_paragraph_bullets` on B.
2. `create_paragraph_bullets` on A1 and on B2 with `nesting_level` 1, in one call.
3. The same call with B2's range also given `"bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"`.
4. `create_paragraph_bullets` on Q.
5. `create_paragraph_bullets` on "edge".

**Checks**
- 1: a1 is still a checklist item (its level's `glyphType` `GLYPH_TYPE_UNSPECIFIED`) on its own `listId`. B is on a new `listId`, apart from A's: the walk stopped at the checklist, as before #1288's fix.
- 2: A1 and A2 share one `listId`; B1, B2 and B3 share another, all at level 1 with the ○ glyph.
- 3: returns `{"error"}` and changes nothing.
- 4: P and Q share one `listId`; p1 keeps a list of its own; "inside p1" has no bullet and keeps (72, 72).
- 5: "edge" stays at (18, 36).

**Cleanup:** trash the doc.

**Result (2026-11-28) ✅ PASS — Kit, QA round 2 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `32e4d53e`, reconnected after the reset**
Setup as written: a1 became a checklist item (`GLYPH_TYPE_UNSPECIFIED` at every level) on its own `listId`, and "edge" kept a `borderLeft` with `width: {unit: PT}`. 1: a1 kept its checklist and its `listId`; B moved to a new `listId`, apart from A's. 2: A1 and A2 on one new `listId`; B1, B2 and B3 on another at level 1, ● / ○ bullet list. 3: `{"error": "the paragraph at index 16 is in a list nested in another list's item; …"}`, with the `listId`s from step 2 unchanged. 4: P and Q on one `listId`, p1 on its own, "inside p1" unlisted at (72, 72). 5: "edge" at (18, 36). Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Setup by raw batchUpdate (H/r284a.json, r284b.json): a1 a checklist (`GLYPH_TYPE_UNSPECIFIED`) on its own listId; "edge" borderLeft `width: {unit: PT}`. 1 (B, `requests: 5`): a1 still checklist on its own listId; B on a new listId apart from A's. 2 (A1 + B2 L1, `requests: 14`): A1/A2 one listId; B1/B2/B3 another at L1 '○'. 3 (with B2 preset): `{"error": "the paragraph at index 16 is in a list nested in another list's item; …"}`, listIds unchanged. 4 (Q, `requests: 12`): P and Q one listId, p1 own, "inside p1" unlisted (72,72). 5 (edge, `requests: 3`): (18,36).

### TC-DOC285: A quote beside a list reads its depth as `get_doc_as_markdown` does (PR #1662 QA round 2) ⚠️ destructive ⚠️ requires-oauth

**Background:** PR #1662's QA round 2. A quote right after a list, at an item's text indent, was read as a block inside the item and lost its quote indent when bulleted (a regression from round 1's fix). A quoted block inside an unquoted item was read one quote too deep, and stopped the walk, so re-bulleting the next item restarted the list. Now a block's own quote levels count on top of its item's text indent, and a quote counts as inside the item only when the list goes on after it, as `doc_to_ast` reads it.

**Prompt**
> "Make a doc with this Markdown: '- A\n> x\n\nGap\n\n1. N1\n    1. n2\n> y\n\nGap\n\n- QA\n  > q\n- QB\n\nGap\n\n1. RA\n   > r\n2. RB\n'. Re-bullet RB, then bullet q, y and x, in that order."

Tool calls: `create_doc(title="TC-DOC285", content=<above>, content_format="markdown")`, raw `documents().get()` (x and y at (36, 36), q and r at (72, 72), all with a `borderLeft`). Then `create_paragraph_bullets` on RB, then on q, then on y, then on x, each alone with no level or preset, and a raw `documents().get()` after each.

**Checks**
- After RB: RA and RB share one `listId`; r has no bullet and keeps (72, 72). `get_doc_as_markdown` writes RB as `2.`.
- q, y and x each become a level-0 item at (54, 72), one quote deep, with their `borderLeft`.
- Round 3 probe: make a doc with `- A\n    - b\n      > q\n- C\n` (q at (108, 108)). Bulleting q gives a level-0 item at (54, 72), one quote deep, not (90, 108). Re-bulleting C first keeps A, b and C on one `listId` and q unlisted at (108, 108) (PR #1662 QA round 3).

**Cleanup:** trash the doc.

**Result (2026-11-28) ✅ PASS — Kit, QA round 3 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `313de8e5`, reconnected after the reset**
Before: x and y at (36, 36), q and r at (72, 72), all bordered. After RB: RA and RB on one `listId`, r unlisted at (72, 72), and the export writes `2. RB`. q, y and x each became a level-0 item at (54, 72) with their border, each on a `listId` of its own. Doc trashed.
Extra probe, a quoted block inside a *nested* item: `- A` / `    - b` / `      > q` (q at (108, 108)) / `- C`. `get_doc_as_markdown` reads q as one quote deep inside b. `create_paragraph_bullets` on q gives (90, 108), two deep: `_block_quote_depth` tries the level text indents shallowest first and matches level 0 at two quote levels, where `doc_to_ast._ListItemContext` tries the deepest first. Sent back.

**Result (2026-11-28) ✅ PASS — Kit, QA round 4 of PR #1662, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `b98ebab0`, reconnected after the reset**
The same calls, with the same results as round 3: RA and RB on one `listId`, with the export writing `2. RB`; r unlisted at (72, 72); q, y and x each a level-0 item at (54, 72) with their borders. Round 3's probe (`- A` / `    - b` / `      > q` / `- C`): re-bulleting C keeps A, b and C on one `listId`, and bulleting q gives (54, 72), one quote deep, as the export reads it. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Before: x, y (36,36); q, r (72,72), all bordered. After RB: RA/RB one listId, r unlisted (72,72), export writes `2. RB`. q, y, x (in order) each a L0 item at (54,72) with border, each its own listId. Round-3 probe doc (`- A` / `    - b` / `      > q` / `- C`, q at (108,108)): re-bulleting C kept A, b, C on one listId with q unlisted (108,108); then bulleting q gave L0 (54,72), one quote deep.

---

## `get_doc_theme(source=)` (#1527)

### TC-DOC264: `get_doc_theme` reads the body, the named styles, or both ⚠️ destructive

**Purpose:** `get_doc_theme(source="named_styles")` reads the named styles (it replaced `get_doc_named_styles`, which #1621 removed); `source="both"` returns the body and the named styles side by side. `get_doc_theme` is now marked read-only.

**Steps**
1. `create_doc(title="TC-DOC264", folder_id={FOLDER_ID}, content_format="markdown", content="# Heading\n\nBody text\n")` → `{DOC}`
2. `apply_theme(doc_id={DOC}, theme={"HEADING_1": {"font_family": "Georgia"}})` (named styles only, so the body's heading keeps its own style)
3. `get_doc_theme(doc_id={DOC})`, `get_doc_theme(doc_id={DOC}, source="named_styles")`, and `get_doc_theme(doc_id={DOC}, source="both")`
4. `get_doc_theme(doc_id={DOC}, source="theme")`
5. In the client's tool list, read `get_doc_theme`'s annotations

**Checks**
- Step 3: the default call returns the same dict as `source="body"` would (keyed by named style type, no `body`/`named_styles` keys). `source="named_styles"` returns a dict keyed by named style type, with `HEADING_1.font_family` `Georgia`. `source="both"` is `{"body": <the default call's dict>, "named_styles": <the named_styles call's dict>}`
- Step 4: the call is refused with an input validation error naming `source` (`Input should be 'body', 'named_styles' or 'both'`): `source` is a `Literal`, so the MCP argument check rejects it before the tool's own check runs
- Step 5: `get_doc_theme` has `readOnlyHint: true`

**Cleanup:** `delete_file` the doc

**Result (2026-11-19) ✅ PASS — Kit, PR #1548 round 1 @ 1f5fd10b**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 2: `{requests: 1}`. Step 3: the default call returned `{}` (the Markdown write sets no explicit body styles), and `source="both"` returned `{"body": {}, "named_styles": …}`; `source="named_styles"` and `get_doc_named_styles` returned identical dicts with `HEADING_1.font_family` `Georgia`. Step 4: refused with `Input should be 'body', 'named_styles' or 'both'` from the argument check (check corrected this round: it expected the tool's own `{"error"}`, which a `Literal` parameter never reaches). Step 5: `readOnlyHint=True` on `get_doc_theme`'s decorator; `get_doc_named_styles`' description starts `Deprecated: use \`get_doc_theme\` with \`source='named_styles'\``. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 2 `requests: 1`. Step 3: default `{}` equals `source="body"` `{}`; `source="named_styles"` and `get_doc_named_styles` returned identical dicts with `HEADING_1.font_family` Georgia; `source="both"` = `{"body": {}, "named_styles": <same>}`. Step 4: `source="theme"` refused by argument validation: `Input should be 'body', 'named_styles' or 'both'`. Step 5: this client's tool list doesn't show annotations, so read from source: `get_doc_theme` decorator `readOnlyHint=True`; the listed `get_doc_named_styles` description starts "Deprecated: use `get_doc_theme` with `source='named_styles'` instead."

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `apply_theme` HEADING_1 Georgia returned `requests: 1`. `get_doc_theme` default and `source="body"` both return `{}` (the body has no explicit styles); `named_styles` shows HEADING_1 Georgia; `both` returns `{body, named_styles}` with the same two. `source="theme"` is refused: "Input should be 'body', 'named_styles' or 'both'". `tools/list` from a fresh stdio subprocess shows `read_only_hint=True`. Doc trashed.

---

## Paragraph spacing after a doc's final table (#1439)

### TC-DOC274: `insert_doc_text` after a final table doesn't overprint it, and `style_doc_range` sets and clears paragraph spacing ⚠️ destructive

**Purpose:** a doc written from content that ends in a table has its last, empty paragraph collapsed to 1% line spacing (#1100). Text `insert_doc_text` writes there gets the doc's normal spacing back, so it no longer overprints the table, while the collapsed blank paragraph before the table stays collapsed. `style_doc_range` takes `line_spacing`, `space_above` and `space_below`, and `null` clears each one.

`get_doc_structure` doesn't report paragraph spacing. Read each paragraph's `paragraphStyle` (`lineSpacing`, `spaceAbove`, `spaceBelow`) from a fresh-interpreter `documents().get()`, as `CLAUDE.md`'s "MCP restart" section describes. The API omits a zero `magnitude`, so `{"unit": "PT"}` is 0pt.

**Playwright: required** (step 4: the inserted lines sit clear of the table's last row in the editor, as well as in the PDF)

**Steps**
1. `create_doc(title="TC-DOC274", folder_id={FOLDER_ID}, content_format="markdown", content="Intro **bold** text\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`
2. `get_doc_structure(doc_id={DOC})`: note the last paragraph's `startIndex` as `{END}` (the empty paragraph after the table)
3. `insert_doc_text(doc_id={DOC}, insertions=[{"index": {END}, "text": "After 🙂 one\nAfter two"}, {"index": 1, "text": "Lead "}])`
4. Read the paragraph styles; `download_file(file_id={DOC}, local_path=<scratch dir>, export_format="pdf")` and open the PDF
5. `insert_doc_text(doc_id={DOC}, insertions=[{"index": <last paragraph's endIndex − 1>, "text": " more"}])`
6. `get_doc_structure`, then `style_doc_range(doc_id={DOC}, ranges=[{"start_index": <Intro paragraph's start>, "end_index": <its end − 1>, "line_spacing": 150, "space_above": 0, "space_below": 12}])`; read the paragraph styles and the Intro paragraph's text runs
7. Same range: `style_doc_range(..., ranges=[{..., "named_style_type": "HEADING_2", "line_spacing": 200, "space_below": 3}])`; read the paragraph styles
8. Same range: `style_doc_range(..., ranges=[{..., "line_spacing": null, "space_above": null, "space_below": null}])`; read the paragraph styles
9. Same range: `style_doc_range(..., ranges=[{..., "line_spacing": 0}])`, then `style_doc_range(..., ranges=[{..., "space_above": -1}])`

**Checks**
- Step 2: the paragraph after the table, and the empty one before it, have `lineSpacing` 1 and 0pt above and below
- Step 3: the result is `{"docId": {DOC}, "insertions": 2, "trailingParagraphReset": true}`
- Step 4: "After 🙂 one" and "After two" are two paragraphs after the table with no `lineSpacing`, `spaceAbove` or `spaceBelow` of their own. The empty paragraph before the table still has `lineSpacing` 1. "Lead " starts the first paragraph. In the PDF, both lines sit below the table on their own lines, overlapping neither the table nor each other
- Step 5: the result has no `trailingParagraphReset` key (that paragraph is no longer collapsed)
- Step 6: the result is `{"requests": 1}`; the Intro paragraph has `lineSpacing` 150, 0pt above and `spaceBelow` 12, and "bold" is still bold
- Step 7: the result is `{"requests": 1}`; the paragraph is `HEADING_2` with `lineSpacing` 200 and `spaceBelow` 3
- Step 8: the paragraph has no `lineSpacing`, `spaceAbove` or `spaceBelow` of its own and is still `HEADING_2`
- Step 9: both are refused with `{"error"}` before any write: `ranges[0]: line_spacing must be greater than zero, got 0` and `ranges[0]: space_above must be zero or more, got -1`

**Cleanup:** `delete_file` the doc and the scratch PDF

**Result (2026-11-26) ✅ PASS — Sky, PR #1631 round 1 @ 7e85ab8e**
`mcp-gee-sweet-sky`, reconnected after the reset; doc created in the server's default Shared Drive folder. Step 2: `{END}` = 34; the paragraph after the table (34–35) and the empty one before it (17–18) both had `lineSpacing` 1 and `{"unit": "PT"}` above and below. Step 3: `{"docId", "insertions": 2, "trailingParagraphReset": true}`. Step 4: "After 🙂 one" (39–52) and "After two" (52–62) had an empty `paragraphStyle` spacing; 22–23 kept `lineSpacing` 1; "Lead Intro bold text" was the first paragraph. The PDF and the editor (Playwright, URL-verified, title "TC-DOC274") both show the two lines below the table on their own lines, with no overlap. Step 5: `{"insertions": 1}` with no `trailingParagraphReset`. Step 6: `{requests: 1}`; `lineSpacing` 150, `spaceAbove` 0pt, `spaceBelow` 12pt, "bold" still bold. Step 7: `HEADING_2`, `lineSpacing` 200, `spaceBelow` 3pt (step 6's `spaceAbove` was cleared, as the docstring says). Step 8: `HEADING_2` with no spacing of its own. Step 9: both refused with the exact messages. Extra probes, both failed and sent back: (a) two lines raw-inserted after the table (as Enter in the editor makes them), then `insert_doc_text` into the second, got no reset; the text kept `lineSpacing` 1. (b) `insert_doc_text` at the collapsed paragraph with `segment_id: ""` landed in the body with no reset and `lineSpacing` 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 2: `{END}`=34; 34–35 and 17–18 both `lineSpacing` 1, 0pt above/below. Step 3: `{"docId", "insertions": 2, "trailingParagraphReset": true}`. Step 4: "After 🙂 one" (39–52) and "After two" (52–62) no spacing of their own; 22–23 kept `lineSpacing` 1; "Lead Intro bold text" first paragraph. PDF (H/pdf/p274c.png) and editor (tc-doc274.png, URL-verified, title "TC-DOC274"): both lines below the table on their own lines, no overlap. Step 5: `{"insertions": 1}`, no `trailingParagraphReset`. Step 6: `requests: 1`; `lineSpacing` 150, 0pt above, 12pt below, "bold" still bold. Step 7: `requests: 1`; HEADING_2, `lineSpacing` 200, 3pt below. Step 8: HEADING_2, no spacing of its own. Step 9: exact errors `ranges[0]: line_spacing must be greater than zero, got 0` and `ranges[0]: space_above must be zero or more, got -1`.

### TC-DOC275: The reset covers several collapsed paragraphs after the table, an empty `segment_id`, and refuses NaN (PR #1631 QA round 1) ⚠️ destructive

**Purpose:** text added after a final table with a `"\n"` before #1439 (or by Enter in the editor) leaves several paragraphs, each with the collapse, and an insert into any of them resets them all. An empty or null `segment_id` is the body, as Docs reads it. A non-finite spacing value gets the tool's own error, not Google's 400.

Read paragraph styles as in TC-DOC274.

**Steps**
1. `create_doc(title="TC-DOC275", folder_id={FOLDER_ID}, content_format="markdown", content="Intro text\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure`: the last paragraph's `startIndex` is `{END}`
2. From a fresh interpreter, one raw `batchUpdate` with `insertText` of `"old one\nold two"` at `{END}` (this reproduces a pre-#1439 insert); read the paragraph styles
3. `get_doc_structure`; `insert_doc_text(doc_id={DOC}, insertions=[{"index": <"old two" paragraph's endIndex − 1>, "text": " more"}])`; read the paragraph styles
4. `create_doc` a second doc `{DOC2}` from the same content; `insert_doc_text(doc_id={DOC2}, insertions=[{"index": <its {END}>, "text": "tail", "segment_id": ""}])`; read the paragraph styles
5. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 3, "font_family": "Georgia"}, {"start_index": 1, "end_index": 3, "line_spacing": NaN}])`, sending NaN as the JSON token if the client allows it, else as `float("nan")` from a fresh interpreter calling the tool function

**Checks**
- Step 2: "old one" and "old two" both have `lineSpacing` 1
- Step 3: the result has `trailingParagraphReset: true`; "old one" and "old two more" have no `lineSpacing`, `spaceAbove` or `spaceBelow` of their own; the empty paragraph before the table still has `lineSpacing` 1. In the editor neither line overlaps the table or the other
- Step 4: the result has `trailingParagraphReset: true`; "tail" is in the body after the table with no `lineSpacing` of its own
- Step 5: `{"error": "ranges[1]: line_spacing must be a number or null, got nan"}`, and no write landed

**Playwright: required** (step 3: the lines sit clear of the table and of each other)

**Cleanup:** `delete_file` both docs

**Result (2026-11-26) ✅ PASS — Sky, PR #1631 round 2 @ 6701d30f**
`mcp-gee-sweet-sky`, reconnected after the reset. Step 1: `{END}` = 29. Step 2: "old one" (29–37) and "old two" (37–45) both `lineSpacing` 1 with 0pt above and below. Step 3: `{"insertions": 1, "trailingParagraphReset": true}`; "old one" and "old two more" have no spacing of their own, and the empty paragraph before the table (12–13) kept `lineSpacing` 1. Editor (Playwright, URL-verified, title "TC-DOC275"): both lines sit below the table on their own lines, no overlap. Step 4: `{"insertions": 1, "trailingParagraphReset": true}`; "tail" (29–34) in the body with no spacing of its own. Step 5: run from a fresh interpreter calling the registered `style_doc_range` with a docs service that raises on any attribute access: NaN gave `{"error": "ranges[1]: line_spacing must be a number or null, got nan"}` and inf `... got inf`, with no API touched, so the check now runs before the `font_family` bold-restore read. Also re-ran TC-DOC274 step 3 on a fresh doc against the `targetRevisionId` change: same result as round 1 (`trailingParagraphReset: true`, both lines with no spacing of their own, "Lead " in the first paragraph).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `{END}`=29. Step 2 (raw insertText): "old one" (29–37), "old two" (37–45) both `lineSpacing` 1, 0pt above/below. Step 3: `{"insertions": 1, "trailingParagraphReset": true}`; "old one" and "old two more" no spacing of their own; 12–13 kept `lineSpacing` 1. Editor (tc-doc275.png, URL-verified, title "TC-DOC275"): both lines below the table, no overlap. Step 4 (second doc, `segment_id: ""`): `{"insertions": 1, "trailingParagraphReset": true}`; "tail" (29–34) in the body with no spacing of its own. Step 5: the client can't send a JSON NaN, so ran the registered `style_doc_range` function from a fresh interpreter with a lifespan context that raises on any attribute access (H/scripts/nan275.py): NaN → `{"error": "ranges[1]: line_spacing must be a number or null, got nan"}`, inf → `... got inf`, no API touched.

---

## `get_doc_theme` after a doc's final table (#1440)

### TC-DOC276: `get_doc_theme` doesn't read collapsed text after a final table as the body style ⚠️ destructive

**Purpose:** text added after a final table in the Docs editor keeps the collapse #1100 leaves there (`lineSpacing` 1, 0pt above and below). In a doc whose only body text before the table is a heading, `get_doc_theme` read that text as NORMAL_TEXT and reported `line_spacing: 1`, which `apply_theme` would set on every body paragraph, so their lines overprint. It's now a block: its font is still read, but not its line spacing or spacing.

`insert_doc_text` resets the collapse on what it writes (#1439), so step 2 adds the text with a raw `insertText` from a fresh interpreter, as typing in the editor does. Read paragraph styles as in TC-DOC274.

**Steps**
1. `create_doc(title="TC-DOC276", folder_id={FOLDER_ID}, content_format="markdown", content="# Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure`: the last paragraph's `startIndex` is `{END}`
2. From a fresh interpreter, one raw `batchUpdate` with `insertText` of `"added later"` at `{END}`; read the last paragraph's style
3. `get_doc_theme(doc_id={DOC})`
4. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": {END}, "end_index": <{END} + 11>, "font_family": "Georgia"}])`, then `get_doc_theme(doc_id={DOC})`

**Checks**
- Step 2: "added later" has `lineSpacing` 1 and 0pt above and below
- Step 3: the result has no `NORMAL_TEXT` key and no `line_spacing` of 1 anywhere (before #1440: `{"NORMAL_TEXT": {"line_spacing": 1}}`)
- Step 4: `NORMAL_TEXT` is exactly `{"font_family": "Georgia"}`: the font of the doc's only body text, with no `line_spacing`, `space_above` or `space_below`

**Cleanup:** `delete_file` the doc

**Result (2026-11-27) ✅ PASS — Kit, PR #1647 round 1 @ 73fad873**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 1: `{END}` = 24; the empty paragraph before the table (7–8) is collapsed (`lineSpacing` 1, 0pt above and below). Step 2: "added later" (24–36) has `lineSpacing` 1 with 0pt above and below. Step 3: `{}`, no `NORMAL_TEXT` and no `line_spacing` anywhere. Step 4: `{"NORMAL_TEXT": {"font_family": "Georgia"}}`. Extra probe, not part of the case: `apply_theme(theme={"NORMAL_TEXT": {"line_spacing": 115, "space_below": 6}}, overwrite=True)` then gave the collapsed empty paragraph before the table `lineSpacing` 115 and 6pt below (send-back on the PR).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `{END}`=24. Step 2 (raw insert): "added later" (24–36) `lineSpacing` 1, 0pt above/below. Step 3: `{}`. Step 4: style_doc_range font Georgia (`requests: 1`), then `{"NORMAL_TEXT": {"font_family": "Georgia"}}` exactly.

---

### TC-DOC277: `apply_theme(overwrite=True)` keeps empty collapsed lines collapsed, and a collapsed heading doesn't hide a real one (PR #1647 QA round 1) ⚠️ destructive

**Purpose:** the overwrite pass wrote the theme's spacing onto the emitter's empty collapsed paragraphs too, giving the 1pt line before a table its full height and the line after a final table back the height #1100 took away. It now leaves an empty collapsed paragraph's spacing alone, and a 1pt font where the collapse set one. On the read side, collapsed text set to a heading was the first paragraph of that heading's style, so a later real heading's spacing never reached the theme.

Read paragraph and text styles as in TC-DOC274.

**Steps**
1. `create_doc(title="TC-DOC277", folder_id={FOLDER_ID}, content_format="markdown", content="Intro\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure`: the empty paragraph before the table is `{BEFORE}`, the last paragraph's `startIndex` is `{END}`
2. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"line_spacing": 115, "space_below": 6, "font_size": 11}}, overwrite=True)`; read the paragraph styles and each paragraph's `fontSize`
3. From a fresh interpreter, one raw `batchUpdate` with `insertText` of `"added\nReal"` at `{END}`; read the paragraph styles
4. `get_doc_structure`; `style_doc_range(doc_id={DOC}, ranges=[{"start_index": <"added" start>, "end_index": <its end − 1>, "named_style_type": "HEADING_2"}, {"start_index": <"Real" start>, "end_index": <its end − 1>, "named_style_type": "HEADING_2", "line_spacing": null, "space_above": 18, "space_below": null}])`; read the paragraph styles
5. `get_doc_theme(doc_id={DOC})`

**Checks**
- Step 2: "Intro" has `lineSpacing` 115 and 6pt below. `{BEFORE}` still has `lineSpacing` 1, 0pt above and below, and a 1pt font. The paragraph at `{END}` still has `lineSpacing` 1 and 0pt above and below. (The 11pt font matches the NORMAL_TEXT style the same call sets, so the API may report no `fontSize` on "Intro" or at `{END}`.)
- Step 3: "added" and "Real" both have `lineSpacing` 1 and 0pt above and below
- Step 4: both are `HEADING_2`; "added" still has `lineSpacing` 1 and no space above or below of its own (the style change may drop `spaceAbove`, which still reads as 0; if `lineSpacing` 1 is gone, the case no longer reaches the read-side check: note it in the Result); "Real" has no `lineSpacing` of its own and 18pt above
- Step 5: `HEADING_2` is exactly `{"space_above": 18}` (before the fix: `{}` or no `HEADING_2` key, from "added")

**Cleanup:** `delete_file` the doc

**Result (2026-11-27) ✅ PASS — Kit, PR #1647 round 2 @ 78611d13**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 1: `{BEFORE}` = 7 (`lineSpacing` 1, 0pt above and below, 1pt font), `{END}` = 24 (`lineSpacing` 1, 0pt above and below, no font size). Step 2: `requests: 5`; "Intro" `lineSpacing` 115, 6pt below; 7–8 unchanged with its 1pt font; 24–25 unchanged. Step 3: "added" (24–30) and "Real" (30–35) both `lineSpacing` 1, 0pt above and below. Step 4: both `HEADING_2`; "added" kept `lineSpacing` 1 and 0pt below, `spaceAbove` dropped (reads as 0); "Real" no `lineSpacing`, 18pt above. Step 5: `{"NORMAL_TEXT": {"line_spacing": 115, "space_below": 6}, "HEADING_2": {"space_above": 18}}`. Extra probe, not part of the case: on a second doc of the same content, a raw `insertInlineImage` at `{END}` left a paragraph holding only the image at `lineSpacing` 1, 0pt above and below; the same `apply_theme(overwrite=True)` left it there (`_is_kept_collapse` reads a paragraph with no text runs as empty), and the PDF export shows the image overlapping the table's bottom border (send-back on the PR).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — `{BEFORE}`=7, `{END}`=24. Step 2: `requests: 5`; "Intro" `lineSpacing` 115, 6pt below; 7–8 unchanged (`lineSpacing` 1, 0pt, 1pt font); 24–25 unchanged. Step 3: "added" (24–30) and "Real" (30–35) `lineSpacing` 1, 0pt. Step 4 (`requests: 2`): both HEADING_2; "added" kept `lineSpacing` 1, 0pt below, spaceAbove dropped (reads 0); "Real" no `lineSpacing`, 18pt above. Step 5: `{"NORMAL_TEXT": {"line_spacing": 115, "space_below": 6}, "HEADING_2": {"space_above": 18}}`.

---

### TC-DOC278: `apply_theme(overwrite=True)` gives an image after a final table the theme's spacing (PR #1647 QA round 2) ⚠️ destructive

**Purpose:** an image put after a doc's final table (the editor's Insert > Image) lands in the collapsed paragraph there and keeps its 1% line spacing, so it overlaps the table. The overwrite pass leaves only a collapsed paragraph whose only content is its newline alone; one holding an image, or any text, whitespace included, gets the theme's spacing.

Read paragraph styles as in TC-DOC274.

**Playwright: required** (step 4: the image sits below the table, not over its bottom border)

**Steps**
1. `create_doc(title="TC-DOC278", folder_id={FOLDER_ID}, content_format="markdown", content="Intro\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`; `get_doc_structure`: the empty paragraph before the table is `{BEFORE}`, the last paragraph's `startIndex` is `{END}`
2. From a fresh interpreter, one raw `batchUpdate` with `insertInlineImage` of a public PNG (e.g. `https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png`) at `{END}`; read the paragraph styles
3. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"line_spacing": 115, "space_below": 6}}, overwrite=True)`; read the paragraph styles
4. `download_file(file_id={DOC}, local_path=<scratch dir>, export_format="pdf")` and open the PDF; open the doc in the editor

**Checks**
- Step 2: the image's paragraph has `lineSpacing` 1 and 0pt above and below
- Step 3: the image's paragraph has `lineSpacing` 115 and 6pt below; `{BEFORE}` still has `lineSpacing` 1 and 0pt above and below
- Step 4: in the PDF and the editor, the image sits below the table, clear of its bottom border

**Cleanup:** `delete_file` the doc and the scratch PDF

**Result (2026-11-27) ✅ PASS — Kit, PR #1647 round 3 @ 66eda21a**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 1: `{BEFORE}` = 7 (`lineSpacing` 1, 0pt above and below, 1pt font), `{END}` = 24. Step 2: the image's paragraph (24–26, `inlineObjectElement` then the newline) has `lineSpacing` 1, 0pt above and below. Step 3: `requests: 4`; the image's paragraph has `lineSpacing` 115 and 6pt below; 7–8 still `lineSpacing` 1, 0pt above and below, 1pt font; "Intro" `lineSpacing` 115, 6pt below. Step 4: the PDF shows the image below the table, clear of its bottom border. Editor (Playwright, account check passed on the fixture doc, URL-verified, title "TC-DOC278"): the image sits below the table's bottom row, not over its border.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 2 (raw insertInlineImage at 24): image paragraph 24–26 `lineSpacing` 1, 0pt. Step 3: `requests: 4`; image paragraph `lineSpacing` 115, 6pt below; 7–8 still `lineSpacing` 1, 0pt, 1pt font. Step 4: PDF (H/pdf/p278-1.png) and editor (tc-doc278.png, URL-verified, title "TC-DOC278"): the image sits below the table, clear of its bottom border.

---

### TC-DOC279: A `font_family` range keeps the bold of a directly bold inline image inside it (#1635) ⚠️ destructive

**Purpose:** a `weightedFontFamily` update with no `bold` clears the direct bold of every element in its range, an inline image included (checked live while fixing #1635). `style_doc_range` restores the bold it read first, and that read now counts every element that carries a text style, not only text. `insert_softbreak_paragraph`'s restore uses the same read: TC-DOC272 steps 4 and 5 cover it.

Read element styles with `get_doc_structure`, which reports an inline image's own bold since #1657, or from a fresh interpreter with a raw `documents().get()`.

**Steps**
1. `create_doc(title="TC-DOC279", folder_id={FOLDER_ID}, content="<p>aa bb</p>")` → `{DOC}`
2. `insert_inline_image(doc_id={DOC}, index=3, uri="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png", width=40)`
3. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 3, "end_index": 4, "bold": true}])`; raw read
4. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 6, "font_family": "Georgia"}])`; raw read
5. `insert_softbreak_paragraph(doc_id={DOC}, index=4, lines=[{"text": "x"}])`; raw read

**Checks**
- Step 3: the `inlineObjectElement` at [3, 4) has `textStyle.bold: true`
- Step 4: `requests: 2`. The image still has `bold: true`, now with `weightedFontFamily` Georgia; `aa` and ` b` are Georgia and not bold
- Step 5: the inserted `x` (no font, so no restore) is bold, inherited from the image, which shows the image's bold survived where text typed after it would read it

**Cleanup:** `delete_file` the doc

**Result (2026-11-28) ✅ PASS — Kit, QA round 1 of PR #1655, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `d07df3b0`, reconnected after the reset**
Step 3: `inlineObjectElement` [3, 4) `bold: true`. Step 4: `requests: 2`; the image `bold: true` with Georgia 400; `aa` [1, 3) and ` b` [4, 6) Georgia, not bold. Step 5: `x` [4, 5) bold (and Georgia, from the image). Doc trashed.
Extra probe, the other element kinds (raw `batchUpdate` from a fresh interpreter, one doc per kind holding `aaa bbb` / `ccc ddd`): for each of `footnoteReference` (`createFootnote`), `pageBreak` (`insertPageBreak`), `person` (`insertPerson`), `dateElement` (`insertDate`), `richLink` (`insertRichLink`, the doc's own URL) and `dropdown` (`createDropdownDefinition` + `insertDropdown`; IDs need the `kix.` and `dropdownItem.` prefixes and two or more options), the element bolded on its own. A control `insertText` right after it comes out bold, so Docs inherits from every one. A `weightedFontFamily` update with no `bold` over the second paragraph's element clears its bold. Then through the tools: `insert_softbreak_paragraph` with a Courier New line right after the element comes out bold and Courier New, and `style_doc_range(font_family="Georgia")` over [1, 5) returns `requests: 2` and leaves the element `bold: true`. No request inserts `autoText`, `columnBreak` or `horizontalRule`, so those three weren't checked. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 3: image [3,4) `bold: true`. Step 4: `requests: 2`; image `bold: true` + Georgia 400; "aa" [1,3) and " b" [4,6) Georgia, not bold. Step 5: "x" [4,5) bold (and Georgia, inherited from the image).

---

## `create_paragraph_bullets` keeps each list marker's look (#1405)

### TC-DOC289: Re-bulleting one item leaves every neighbour's marker as it was ⚠️ destructive ⚠️ requires-oauth

**Background:** #1405. `createParagraphBullets` gives a marker every style its paragraph's whole text shares (`docs/design/markdown-support.md`, #1383), and `create_paragraph_bullets` deletes and remakes the bullets of the requested item's whole list. So after a call on one plain item of a converted list, the neighbours whose whole text was bold, italic, code or strikethrough got markers in that style. The tool now puts each remade marker back to its own `bullet.textStyle` (plain for a paragraph that wasn't listed) and each element's own style back over the same fields. An element that is the paragraph's whole text is guarded with a throwaway zero-width space, as the converter does.

**Prompt**
**Playwright: required**
> "Make a doc from the list marker styles fixture, then re-bullet its 'plain' item without changing anything."

Tool calls: `create_doc_from_file(local_path="docs/qa/fixtures/md/syntax/md-list-marker-styles.md", title="TC-DOC289")`, `get_doc_structure(doc_id=<id>)` (note the indices of item 4 (`plain`) in the first list, of `plain child`, and of `quoted plain`). Then, from a fresh interpreter, read every list paragraph's `paragraph.bullet.textStyle` and each `textRun.textStyle` through a raw `documents().get()`, and save `get_doc_as_markdown(doc_id=<id>)`'s output. Then `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <plain start>, "end_index": <plain end>}])`, and read the same fields again. Then `get_doc_structure(doc_id=<id>)` for fresh indices, `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <plain child start>, "end_index": <plain child end>, "nesting_level": 1}, {"start_index": <quoted plain start>, "end_index": <quoted plain end>}])`, and read them a third time.

**Checks**
- After each call, every list paragraph's `bullet.textStyle` holds no `bold`, `italic`, `strikethrough` or `weightedFontFamily`, as before the calls. A plain marker reads `{"underline": false}` before and after: a plain item whose text sets no style gets no restore, so its marker isn't rewritten (round 1 saw `{}` after one, from a restore it didn't need).
- After each call, every `textRun.textStyle` is the same as before the calls (bold stays bold, the code item stays Courier New, the link item keeps its link, color and underline), and no item's text holds a `​`.
- Every `nestingLevel` and `listId` is the same as before the calls.
- On screen: every marker in the doc is regular weight, roman and black, and the heading item's marker is heading-sized.
- `get_doc_as_markdown(doc_id=<id>)` after the last call matches the output saved before the calls.

Then, for a neighbour whose text opens with a literal tab: `create_doc(title="TC-DOC289b", content="- alpha\n- beta\n- gamma\n", content_format="markdown")`, `get_doc_structure(doc_id=<id>)`, `insert_doc_text(doc_id=<id>, insertions=[{"index": <beta start>, "text": "\t"}])`, `get_doc_structure(doc_id=<id>)` (fresh indices), `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <alpha start>, "end_index": <alpha end>}])`, `get_doc_structure(doc_id=<id>)`.

- Beta stays at `nestingLevel` 0 in the same list as alpha and gamma. Before this PR it went to 1, since `createParagraphBullets` counted its tab as a level (checked live).
- Beta's text reads `beta`, its tab gone, as the converter drops one.

Then, for a tab after an image: `insert_inline_image(doc_id=<id>, index=<gamma start>, uri="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png")`, `insert_doc_text(doc_id=<id>, insertions=[{"index": <gamma start + 1>, "text": "\t"}])`, `get_doc_structure(doc_id=<id>)`, `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <alpha start>, "end_index": <alpha end>}])`, then read gamma through a raw `documents().get()`.

- Gamma still opens with its inline image, then `\tgamma`: the image is kept and so is the tab, which isn't leading (Docs neither counts it as depth nor consumes it, checked live).
- Gamma stays at `nestingLevel` 0 in alpha's list.

Then, for a `false` that overrides a named style (PR #1665 QA round 2): `create_doc(title="TC-DOC289c", content="1. one\n2. two\n3. three\n", content_format="markdown")`. From a fresh interpreter, make `two` a `HEADING_6` item with an upright marker and no italic of its own, in one raw `batchUpdate`: `updateParagraphStyle` `namedStyleType: HEADING_6` over `two`, `updateTextStyle` `{"italic": false}` (fields `italic`) over `two`'s text, `insertText` `"​"` at its end, `updateTextStyle` `{}` (fields `italic`) over its text, then `deleteContentRange` over the `​`. Read `two`'s `bullet.textStyle` (`{"italic": false}`). Then `create_paragraph_bullets(doc_id=<id>, ranges=[{"start_index": <one start>, "end_index": <one end>}])`, and read it again.

- `two`'s marker still reads `{"italic": false}`, and its text still sets no italic of its own.
- On screen: `2.` is upright before and after the call.

**Cleanup:** trash all three docs.

**Result (2026-11-29) ⚠️ PARTIAL — Kit, QA round 1 of PR #1665, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `91ff1b66`, reconnected after the reset**
First call (`plain`, 171–177): `requests: 45`. Second call (`plain child` level 1 + `quoted plain`): `requests: 51`. After each, a raw `documents().get()` compared paragraph by paragraph with the read before the calls: every marker holds no `bold`, `italic`, `strikethrough` or `weightedFontFamily`; every `textRun.textStyle` is unchanged (the link item keeps its link and underline, the code item Courier New); no text changed, so no zero-width space was left; every `nestingLevel` and the paragraph-to-list grouping are unchanged. 7 markers after the first call and 15 after the second read `{}` where they read `{"underline": false}`. `get_doc_as_markdown` after the second call is byte-identical to the output saved before. TC-DOC289b: beta stays at `nestingLevel` 0 in alpha's list, text `beta`. On-screen check not run: the account check on the fixture doc redirected to `accounts.google.com` (this slot's Playwright profile isn't signed in). Extra probe on TC-DOC289b: an inline image inserted at gamma's start, before a literal tab (`[image]["\tgamma\n"]`), then `create_paragraph_bullets` on alpha: the image was deleted and gamma went to `nestingLevel` 1 (sent back, finding 1). The first TC-DOC289b call, with three plain items whose markers read `{"underline": false}`, sent 16 requests; the probe's call, with the same items' markers reading `{}`, sent 4. Both docs trashed.

**Result (2026-11-29) ❌ FAIL — Kit, QA round 2 of PR #1665, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `25bc0856`, reconnected after the reset**
First call (`plain`, 171–177): `requests: 38`. Second call (`plain child` level 1 + `quoted plain`): `requests: 35`. After each, the raw `documents().get()` comparison with the read before the calls shows no change at all: every marker still reads `{"underline": false}`, every `textRun.textStyle`, `nestingLevel` and list grouping is unchanged, and no text changed. `get_doc_as_markdown` after the second call is byte-identical to the output saved before. On screen (Playwright, account check passed on the fixture doc, URL-verified, title "TC-DOC289"): every marker is regular weight, roman and black, and the heading item's marker is heading-sized. TC-DOC289b: beta stays at `nestingLevel` 0 in alpha's list, text `beta` (`requests: 4`). The image step: gamma still opens with its inline image, then `\tgamma`, at `nestingLevel` 0 in alpha's list (`requests: 3`). Extra probe (fails): a three-item list whose middle item is `HEADING_6` (italic in the default named style) with a marker reading `{"italic": false}` and text that sets no italic, built through a raw `batchUpdate`. `create_paragraph_bullets` on the first item left that marker reading `{"underline": false}`, so it took Heading 6's italic: on a numbered list the editor showed `2.` upright before the call and italic after (sent back). All four docs trashed.

**Result (2026-11-29) ✅ PASS — Kit, QA round 3 of PR #1665, on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `dfa7e021`, reconnected after the reset**
First call (`plain`, 171–177): `requests: 38`. Second call (`plain child` level 1 + `quoted plain`): `requests: 35`. After each, the raw `documents().get()` comparison with the read before the calls shows no change: every marker still reads `{"underline": false}`, and every `textRun.textStyle`, `nestingLevel`, list grouping and text is unchanged. `get_doc_as_markdown` after the second call is byte-identical to the output saved before. On screen (Playwright, URL-verified, title "TC-DOC289"): every marker is regular weight, roman and black, and the heading item's marker is heading-sized. TC-DOC289b: beta stays at `nestingLevel` 0 in alpha's list, text `beta` (`requests: 4`). The image step: gamma still opens with its inline image, then `\tgamma`, at `nestingLevel` 0 in alpha's list (`requests: 3`). TC-DOC289c: before the call, `two`'s marker reads `{"italic": false}` and its text run `{}`; `create_paragraph_bullets` on `one` sent 7 requests, and the marker still reads `{"italic": false}` with the run still `{}`. On screen (URL-verified, title "TC-DOC289c"): `2.` is upright both before and after the call. All three docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Doc from `md-list-marker-styles.md` (35 paragraphs, 25 listed). First call (`plain`, 171–177): `requests: 38`. Second call (`plain child` 335–347 level 1 + `quoted plain` 409–422): `requests: 35`. After each, a raw `documents().get()` snapshot (text, list grouping, `nestingLevel`, marker `textStyle`, every run's `textStyle`; H/scripts/snap.py) is byte-identical to the one before the calls: every marker still `{"underline": false}`, no zero-width space. `get_doc_as_markdown` after the second call is byte-identical (cmp) to the output saved before. On screen (URL-verified, title "TC-DOC289", tc-doc289.png / tc-doc289b.png): every marker regular weight, roman, black; the heading item's bullet is heading-sized. TC-DOC289b: tab before beta, `create_paragraph_bullets` on alpha (`requests: 4`): beta `nestingLevel` 0 in alpha's list, text `beta`. Image step: image at gamma's start + `\t` after it, call on alpha (`requests: 3`): gamma reads `[IMG]\tgamma`, `nestingLevel` 0 in alpha's list. TC-DOC289c: after the raw batch, `two` is HEADING_6, marker `{"italic": false}`, run `{}`; call on `one` `requests: 7`; marker still `{"italic": false}`, run still `{}`. On screen (title "TC-DOC289c", URL-verified): `2.` upright before and after (tc-doc289c-before/after.png).

---


## A font change keeps each run's own bold and weight (#1338)

### TC-DOC291: `font_family` keeps inherited bold, explicit unbold, a light weight and a cell's bold, and refuses an empty font ⚠️ destructive

**Background:** #1338 (#1038, #1300, #1289). A `weightedFontFamily` update sends weight 400 unless it names one, takes away a run's own `bold: true`, and writes `bold: false` over bold the run takes from its named style (all checked live). `style_doc_range`, `insert_softbreak_paragraph` and `apply_theme(overwrite=True)` now read each run's own bold and weight first (a masked read), send the font with `bold` cleared, and then give each run its own bold or weight back, in a batch sent with the read's revision as `requiredRevisionId`.

**Playwright: required** (step 3: inherited bold and a light weight on screen)

Read text styles from a fresh interpreter with a raw `documents().get()`: no tool reports a run's font or weight. Set the light weights and the bold named style with raw `batchUpdate` requests, since no tool sets a font weight or a named style's bold alone.

**Steps**
1. `create_doc(title="TC-DOC291", folder_id={FOLDER_ID}, content="<h1>Alpha Beta Gamma</h1><p>One Two Three Four</p><table><tr><td>Cell Strong</td></tr></table>")` → `{DOC}`
2. Raw `batchUpdate`: `updateNamedStyle` HEADING_1 `textStyle.bold: true` (fields `named_style_type,text_style.bold`); `updateTextStyle` "Gamma" `bold: false`; "One" `bold: true`; "Two" `weightedFontFamily {Roboto, 300}`; "Three" `weightedFontFamily {Roboto, 600}`; "Strong" `bold: true`. Raw read: record each word's `textStyle`.
3. `get_doc_structure(doc_id={DOC})` for the heading's, the paragraph's and the cell paragraph's ranges. `style_doc_range(doc_id={DOC}, ranges=[{heading's [start, end - 1)}, "font_family": "Georgia"}, {paragraph's [start, end - 1), "font_family": " Georgia "}, {cell paragraph's [start, end - 1), "font_family": "Georgia"}])`; raw read
4. `insert_softbreak_paragraph(doc_id={DOC}, index=<end of "One">, lines=[{"text": "XB", "font_family": "Courier New"}])`, then the same at the end of "Two" with text `XL`, and at the end of "Beta" with text `XH`; raw read
5. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"font_family": "Merriweather"}}, overwrite=True)`; raw read
6. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 3, "font_family": ""}])`, then with `"font_family": "  "`, then `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"font_family": null}})`
7. `style_doc_range(doc_id={DOC}, ranges=[{<"One">, "font_family": null}])`; raw read

**Checks**
- Step 3: no `error`. "Alpha" and "Beta" have no `bold` field (they render bold from Heading 1, not `bold: false`); "Gamma" keeps `bold: false`; "One" keeps `bold: true`; "Two" is Georgia at weight 300 and "Three" Georgia at 600; "Four" is Georgia with no `bold`; "Strong" in the cell keeps `bold: true`. Every changed word's family is `Georgia`, with no surrounding spaces.
- Step 3, on screen (Playwright, URL-verified): the heading words other than "Gamma" are bold; "Two" is visibly lighter than "Four".
- Step 4: `XB` is Courier New and `bold: true`; `XL` is Courier New at weight 300; `XH` is Courier New with no `bold` field.
- Step 5: no `error`. "One" keeps `bold: true`, "Two" weight 300 and "Three" weight 600, all now Merriweather.
- Step 6: each call returns an `error` naming `font_family` (`must be a non-empty string or null` for the first two, `must be a non-empty string` for the theme) and changes nothing; the doc's revision is the same before and after.
- Step 7: no `error`. "One" has no `weightedFontFamily` and keeps `bold: true`.

**Cleanup:** `delete_file` the doc.

**Result (2026-11-29) ⚠️ PARTIAL — Kit, QA round 1 of PR #1681, on `mcp-gee-sweet-kit` (OAuth, Shared Drive test folder) at `e054b48f`, reconnected after the reset**

Raw reads from a fresh interpreter. Step 3 (`requests: 8`): "Alpha Beta " has `weightedFontFamily {Georgia, 400}` and no `bold` field; "Gamma" keeps `bold: false`; "One" keeps `bold: true`; "Two" is Georgia 300 and "Three" Georgia 600; " Four" is Georgia with no `bold`; "Strong" in the cell keeps `bold: true`. Every family reads `Georgia`, with no spaces. Step 4: `XB` is Courier New with `bold: true`; `XL` is Courier New at 300; `XH` is Courier New with no `bold`. Step 5 (`requests: 7`): "OneXB" keeps `bold: true`, "TwoXL" 300, "Three" 600, all Merriweather; the cell's runs stay Georgia, the `apply_theme(overwrite=True)` cell gap the PR files as #1682. Step 6: the three errors read `ranges[0]: font_family must be a non-empty string or null, got ''`, the same with `'  '`, and `theme['NORMAL_TEXT']: font_family must be a non-empty string, got None`; `revisionId` is the same before and after. Step 7 (`requests: 1`): "One" has no `weightedFontFamily` and keeps `bold: true`. On screen (Playwright, account check passed, URL-verified, title "TC-DOC291"): "Alpha" and "Beta" render bold, "Gamma" doesn't, "Strong" is bold, and "TwoXL" (Merriweather 300) is visibly lighter than "Three" (600). Not run as written: "Two is visibly lighter than Four" at step 3, since the one capture was taken after step 7 and the probe below, when "Four" no longer matched step 3. Probe beyond the checks: with NORMAL_TEXT's named style set to `{Roboto, 300}` and "Four"'s own font cleared, `style_doc_range` with `font_family: "Georgia"` over "Four" (`requests: 1`) stored `{Georgia, 400}`, so the Light weight inherited from the named style was lost. That's sent back on PR #1681 (QA round 1). Doc trashed.

**Result (2026-11-29) ⚠️ PARTIAL — Kit, QA round 2 of PR #1681, on `mcp-gee-sweet-kit` (OAuth, Shared Drive test folder) at `5942aca8`, reconnected after the reset**

A regression re-run after the round 1 fix reworked `_RunLooks`. Same setup and indices as round 1. Every raw read matched round 1 run for run. Step 3 (`requests: 8`): "Alpha Beta" Georgia 400 with no `bold`, "Gamma" `bold: false`, "One" `bold: true`, "Two" Georgia 300, "Three" Georgia 600, " Four" Georgia with no `bold`, "Strong" `bold: true`. Step 4: `XB` Courier New `bold: true`, `XL` Courier New 300, `XH` Courier New with no `bold`. Step 5 (`requests: 7`): "OneXB" `bold: true`, "TwoXL" 300, "Three" 600, all Merriweather. Step 6: the same three errors; `revisionId` the same before and after a repeated refusal. Step 7 (`requests: 1`): "One" has no `weightedFontFamily` and keeps `bold: true`. Not run: step 3's on-screen check, since no capture was taken this round. Doc trashed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Raw reads from a fresh interpreter. Step 2 as written (HEADING_1 named style bold; Gamma `bold: false`; One bold; Two Roboto 300; Three Roboto 600; Strong bold). Step 3 (`requests: 8`): "Alpha Beta " `{Georgia, 400}` with no `bold` field; "Gamma" keeps `bold: false`; "One" `bold: true`; "Two" Georgia 300; "Three" Georgia 600; " Four" Georgia, no `bold`; cell "Strong" keeps `bold: true`, Georgia. Every family reads `Georgia`, no spaces (the `" Georgia "` range included). Step 4: `XB` Courier New `bold: true`; `XL` Courier New 300; `XH` Courier New with no `bold`. Step 5 (`requests: 7`): "OneXB" `bold: true`, "TwoXL" 300, "Three" 600, all Merriweather (cell stays Georgia, #1682). Step 6: `ranges[0]: font_family must be a non-empty string or null, got ''`, same with `'  '`, `theme['NORMAL_TEXT']: font_family must be a non-empty string, got None`; `revisionId` identical before and after. Step 7 (`requests: 1`): "One" no `weightedFontFamily`, keeps `bold: true`. On screen (URL-verified, title "TC-DOC291", tc-doc291.png): "Alpha" and "Beta" bold, "Gamma" not, "One" and "Strong" bold. Not met as written: "Two is visibly lighter than Four" — Georgia has no 300 face, so the editor draws "Two" (300) and "Four" (400) the same (zoomed crop z291.png); after step 5 in Merriweather the difference still wasn't clear at screenshot resolution. Stored weights are correct; this reads as a case-wording problem (step 3 should pick a family with a Light face), not a product defect.


### TC-DOC292: A font change keeps a weight from the named style, and bold in a table nested five deep (PR #1681 QA round 1) ⚠️ destructive

**Background:** PR #1681's QA round 1. A font request with no weight stores 400 even when the run's weight came from its named style, and a font-only `updateNamedStyle` resets the style's own weight the same way (both checked live). The font tools now keep that inherited weight, and `apply_theme` keeps each named style's weight. The masked read stopped at four nested tables, so a deeper table's bold was lost; a table the mask cut off now triggers an unmasked re-read. The emitter keeps weight 400 for its code runs, a documented exception this case doesn't test.

**Playwright: required** (step 7: bold in the innermost cell on screen)

Read text and named styles from a fresh interpreter with a raw `documents().get()`, and set the Light named style and build the nested tables with raw `batchUpdate` requests: no tool sets a named style's weight or nests a table in a cell.

**Steps**
1. `create_doc(title="TC-DOC292", folder_id={FOLDER_ID}, content="<p>One Two Four</p>")` → `{DOC}`
2. Raw `updateNamedStyle` NORMAL_TEXT `textStyle.weightedFontFamily {Roboto, 300}` (fields `named_style_type,text_style.weighted_font_family`). Raw read: "Four" has no `weightedFontFamily` of its own.
3. `style_doc_range(doc_id={DOC}, ranges=[{<"Four">, "font_family": "Georgia"}])`; raw read
4. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"font_family": "Merriweather"}, "HEADING_2": {"font_family": "Lora"}})`; raw read of `namedStyles`
5. `insert_softbreak_paragraph(doc_id={DOC}, index=<end of "One">, lines=[{"text": "XH2", "font_family": "Courier New"}], named_style_type="HEADING_2")`; raw read
6. Raw requests: an `insertTable` 1×1 at the body's end, then four more, each in the deepest cell, then `insertText` "Deep Strong" in the deepest cell and `updateTextStyle` `bold: true` over "Strong". From the fresh interpreter, `documents().get(fields=style._RUN_LOOK_FIELDS)` and `style._has_unread_table` on it.
7. `style_doc_range(doc_id={DOC}, ranges=[{<"Deep Strong">, "font_family": "Georgia"}])`; raw read

**Checks**
- Step 3: no `error`. "Four" is Georgia at weight 300.
- Step 4: no `error`. NORMAL_TEXT is Merriweather at weight 300; HEADING_2, which had no weight of its own, is Lora at 300.
- Step 5: no `error`. `XH2` is Courier New at weight 300 with no `bold` field.
- Step 6: `_has_unread_table` is true: the mask leaves out the fifth table's rows.
- Step 7: no `error`. "Strong" keeps `bold: true` and is Georgia; "Deep " is Georgia at weight 300.
- Step 7, on screen (Playwright, URL-verified): "Strong" in the innermost cell is bold.

**Cleanup:** `delete_file` the doc.

**Result (2026-11-29) ✅ PASS — Kit, QA round 2 of PR #1681, on `mcp-gee-sweet-kit` (OAuth, Shared Drive test folder) at `5942aca8`, reconnected after the reset**

Raw reads from a fresh interpreter. Step 2: "Four" has no `weightedFontFamily`. Step 3 (`requests: 2`): "Four" is `{Georgia, 300}`. Step 4 (`requests: 2`): NORMAL_TEXT is `{Merriweather, 300}` and HEADING_2 `{Lora, 300}`. Step 5: `XH2` is `{Courier New, 300}` with no `bold`. Step 6: five nested 1×1 tables built by raw `insertTable` (at 51, 55, 59, 63, 67), "Deep Strong" at 71–82; `_has_unread_table` on the masked read is `True`. Step 7 (`requests: 3`): "Deep " is `{Georgia, 300}`, "Strong" `{Georgia, 400}` with `bold: true`. On screen (Playwright, account check passed, URL-verified, title "TC-DOC292"): "Strong" in the innermost cell is bold. Probes beyond the checks, all raw: `updateParagraphStyle` to a different named style (HEADING_2→HEADING_3, NORMAL_TEXT→HEADING_1, and `style_doc_range(named_style_type="HEADING_2")` on a HEADING_1 paragraph) kept the runs' own `bold: true` and `{Georgia, 600}`; re-applying HEADING_2 to a HEADING_2 paragraph (raw, and `insert_softbreak_paragraph(named_style_type="HEADING_2")`) dropped them. So `style_doc_range` with `named_style_type` changing the style and `font_family` in one range dict lost a run's own `bold: true` and its 600 weight, both becoming `{Lora, 300}`, because `_RunLooks.reset_paragraphs` assumes every named style drops them. That's sent back on PR #1681 (QA round 2). Doc trashed.

**Result (2026-11-29) ⚠️ PARTIAL — Kit, QA round 3 of PR #1681, on `mcp-gee-sweet-kit` (OAuth, Shared Drive test folder) at `220d9b72`, reconnected after the reset**

A regression run of steps 1–5, since round 3's fix changed `insert_softbreak_paragraph`'s `named_style_type` branch, which step 5 uses. Step 3 (`requests: 2`): "Four" is `{Georgia, 300}`. Step 4 (`requests: 2`): NORMAL_TEXT is `{Merriweather, 300}` and HEADING_2 `{Lora, 300}`. Step 5: `XH2` is `{Courier New, 300}` with no `bold`. Not run: steps 6–7 and the on-screen check, whose code the round 3 fix doesn't touch. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 2: NORMAL_TEXT named style `{Roboto, 300}`; "Four" no `weightedFontFamily` of its own. Step 3 (`requests: 2`): "Four" `{Georgia, 300}`. Step 4 (`requests: 2`): NORMAL_TEXT `{Merriweather, 300}`, HEADING_2 `{Lora, 300}`. Step 5: `XH2` `{Courier New, 300}`, no `bold`. Step 6 (H/scripts/nest292.py): five nested 1×1 `insertTable`s at 17, 21, 25, 29, 33; "Deep Strong" 37–48; `_has_unread_table` on the masked read `True`. Step 7 (`requests: 3`): "Deep " `{Georgia, 300}`, "Strong" `{Georgia, 400}` with `bold: true`. On screen (URL-verified, title "TC-DOC292", z292.png): "Strong" in the innermost cell is bold.


### TC-DOC293: A `named_style_type` change keeps the runs' own bold and weight through a font change; re-applying the same style doesn't (PR #1681 QA round 2) ⚠️ destructive

**Background:** PR #1681's QA round 2. An `updateParagraphStyle` that changes a paragraph to a different named style keeps every run's own text style. One that re-applies the style the paragraph already has clears them (both checked live). The font tools used to treat every `named_style_type` as the clearing case. So a range with `named_style_type` and `font_family`, on a paragraph changing style, cleared its runs' bold and reset their weight.

Read text styles from a fresh interpreter with a raw `documents().get()`. Set the starting styles with raw `batchUpdate` requests, since no tool sets a font weight alone.

**Playwright: required** (step 3: "Bold" is bold and "Semi" semibold on screen)

**Steps**
1. `create_doc(title="TC-DOC293", folder_id={FOLDER_ID}, content="<p>Bold Semi end</p><p>Bold Semi end</p><p>Bold Semi end</p>")` → `{DOC}`
2. Raw `batchUpdate`, for each of the three paragraphs: `updateParagraphStyle` HEADING_3, `updateTextStyle` "Bold" `bold: true`, "Semi" `weightedFontFamily {Georgia, 600}`. Raw read.
3. `style_doc_range(doc_id={DOC}, ranges=[{<first paragraph [start, end - 1)>, "named_style_type": "HEADING_4", "font_family": "Lora"}])`; raw read
4. `insert_softbreak_paragraph(doc_id={DOC}, index=<end of the second paragraph's "Bold">, lines=[{"text": "XO", "font_family": "Courier New"}], named_style_type="HEADING_5")`; raw read
5. `insert_softbreak_paragraph(doc_id={DOC}, index=<end of the third paragraph's "Bold">, lines=[{"text": "XS", "font_family": "Courier New"}], named_style_type="HEADING_3")`; raw read

**Checks**
- Step 3: no `error`. The paragraph is HEADING_4; "Bold" is Lora with `bold: true`; "Semi" is Lora at weight 600.
- Step 4: no `error`. The paragraph is HEADING_5; `XO` is Courier New with `bold: true` (inherited from "Bold"); "Bold" keeps `bold: true` and "Semi" keeps `{Georgia, 600}`.
- Step 5: no `error`. The paragraph stays HEADING_3. Re-applying it cleared every run's own style: "Bold" has no `bold`, the rest of the paragraph has no `weightedFontFamily`, and `XS` is Courier New with no `bold` field.

**Cleanup:** `delete_file` the doc.

**Result (2026-11-29) ✅ PASS — Kit, QA round 3 of PR #1681, on `mcp-gee-sweet-kit` (OAuth, Shared Drive test folder) at `220d9b72`, reconnected after the reset**

Raw reads from a fresh interpreter, each paragraph's `namedStyleType` included. Step 2: each "Bold" has `bold: true` and each "Semi" `{Georgia, 600}`, all three paragraphs HEADING_3. Step 3 (`requests: 4`): the paragraph is HEADING_4; "Bold" is `{Lora, 400}` with `bold: true`; "Semi" is `{Lora, 600}`. Step 4: the paragraph is HEADING_5; `XO` is `{Courier New, 400}` with `bold: true`; "Bold" keeps `bold: true` and "Semi" `{Georgia, 600}`. Step 5: the paragraph stays HEADING_3; "Bold" and " Semi end" have no text style of their own, and `XS` is `{Courier New, 400}` with no `bold`. On screen (Playwright, account check passed, URL-verified, title "TC-DOC293"): in the HEADING_4 line "Bold" is bold and "Semi" visibly heavier than "end". A first run against the server before its reconnect (still round 2's code) was discarded and its doc trashed. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard H on `mcp-gee-sweet-oauth`** — Step 2: all three HEADING_3, each "Bold" `bold: true`, each "Semi" `{Georgia, 600}`. Step 3 (`requests: 4`): HEADING_4; "Bold" `{Lora, 400}` + `bold: true`; "Semi" `{Lora, 600}`. Step 4: HEADING_5; `XO` `{Courier New, 400}` + `bold: true`; "Bold" keeps `bold: true`, "Semi" `{Georgia, 600}`. Step 5: stays HEADING_3; "Bold" and " Semi end" no text style of their own; `XS` `{Courier New, 400}`, no `bold`. On screen (URL-verified, title "TC-DOC293", z293.png): in the HEADING_4 line "Bold" is bold and "Semi" visibly heavier than "end".

---

## A table cell border needs a color and a width (#1789)

### TC-DOC330: `style_doc_table_cells` and `apply_theme` refuse a border with no color or no width, naming the key; the borderless recipe still applies ⚠️ destructive

_Was TC-DOC300 until #1674, when another case kept that ID._

**Background:** #1789. Docs refuses a table cell border with no color as "transparent" ("To hide a table cell border, make its width 0"), even at width 0, and one with no width as "Unsupported dimension unit:UNIT_UNSPECIFIED" (both checked live). Neither error names the key that's missing. Both tools now refuse such a border before any request, naming the edges and the key. Read cell styles from a fresh interpreter with a raw `documents().get()`.

**Steps**
1. `create_doc(title="TC-DOC330", folder_id={FOLDER_ID}, content="<p>x</p>")` → `{DOC}`; `insert_doc_table(doc_id={DOC}, index=2, rows=2, columns=2)` → `{T}` (its `tableStartIndex`). Raw read.
2. `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 0, "column_index": 0, "border_width": 0, "padding_top": 0, "padding_right": 0, "padding_bottom": 0, "padding_left": 0}])`
3. `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 0, "column_index": 0, "border_color": {"red": 0, "green": 0, "blue": 1}, "border_width": 1}, {"row_index": 1, "column_index": 0, "border_color": {"red": 0, "green": 0, "blue": 1}}])`
4. `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 0, "column_index": 0, "border_bottom": {"width": 2}}])`
5. `apply_theme(doc_id={DOC}, theme={"HEADING_1": {"font_size": 30}, "table": {"border_width": 0}})`
6. Raw read.
7. `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 0, "column_index": 0, "border_color": {"red": 0, "green": 0, "blue": 1}, "border_width": 0, "padding_top": 0, "padding_right": 0, "padding_bottom": 0, "padding_left": 0}])`; raw read
8. `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 1, "column_index": 1, "border_color": null, "border_width": 3}])`, then `style_doc_table_cells(doc_id={DOC}, table_start_index={T}, cells=[{"row_index": 1, "column_index": 1, "border_color": {"red": 0, "green": 0, "blue": 1}, "border_width": null}])`, then `apply_theme(doc_id={DOC}, theme={"table": {"border_color": null, "border_width": 1}})` (added in PR #1794 QA round 1: a null value counts as left out)
9. Raw read.

**Checks**
- Step 2: the result is `{"error"}` alone, starting `cells[0]: the top, right, bottom and left borders would be sent with no color: give border_color`, with no "make its width 0" text.
- Step 3: the result is `{"error"}` alone, starting `cells[1]: ` and naming `no width: give border_width`.
- Step 4: the result is `{"error"}` alone, naming `the bottom border would be sent with no color`.
- Step 5: the result is `{"error"}` alone, starting `theme['table']: ` and naming `border_color`.
- Step 6: the raw read matches step 1's: no cell's `tableCellStyle` changed (step 3's valid first cell wasn't sent either), and HEADING_1's named style has no 30pt font size.
- Step 7: no `error`, `requests: 1`. Cell [0,0] has all four borders at width 0 in blue: each reads `"width": {"unit": "PT"}` (Docs leaves out a 0 magnitude) and `rgbColor` `{"blue": 1}`. Its four paddings read 0 the same way.
- Step 8: each call returns `{"error"}` alone: the first naming `with no color: give border_color`, the second `with no width: give border_width`, the third `theme['table']: ` and `with no color: give border_color`.
- Step 9: every cell reads as at step 7: cell [1,1] has no borders (none black, none at width 0), and no other cell's borders changed.

**Cleanup:** `delete_file` the doc.

**Result (2026-12-06) ✅ PASS — Sky, QA round 1 of PR #1794, on `mcp-gee-sweet-sky` (Shared Drive test folder) at `6e3a352e`, reconnected after the reset**

Steps 2–5 each returned `{"error"}` alone with the expected wording: step 2 `cells[0]: the top, right, bottom and left borders would be sent with no color: give border_color, ...`, step 3 `cells[1]: ... with no width: give border_width, ...`, step 4 `cells[0]: the bottom border would be sent with no color ...`, step 5 `theme['table']: ... with no color ...`; none carried Docs' "make its width 0" text. Step 6: every cell's `tableCellStyle` matched step 1's (5pt paddings, no borders) and HEADING_1 stayed 20pt. Step 7: `requests: 1`; cell [0,0] read four blue borders at `"width": {"unit": "PT"}` and four paddings at `{"unit": "PT"}`. Outside the case: `border_color: null` with `border_width: 3` was accepted (`requests: 1`) and stored four black borders (`rgbColor: {}`), and `border_width: null` stored width 0; both sent back in the round's comment. Doc trashed.

**Result (2026-12-06) ✅ PASS — Sky, QA round 2 of PR #1794, on `mcp-gee-sweet-sky` (Shared Drive test folder) at `4891ed2b`, reconnected after the reset**

Steps 2–5 returned the same `{"error"}` texts as round 1, and step 6 read every cell at its step-1 style, with HEADING_1 at 20pt. Step 7: `requests: 1`, cell [0,0] four blue borders at width 0 and paddings 0. Step 8: all three calls returned `{"error"}` alone, the first `cells[0]: ... with no color: give border_color, ...`, the second `cells[0]: ... with no width: give border_width, ...`, the third `theme['table']: ... with no color: give border_color, ...`. Before step 9's read, an extra probe ran: `style_doc_table_cells` on cell [1,1] with a red 2pt uniform border and `border_bottom: {"color": null, "width": null}` returned `requests: 1`. In step 9's read, [1,1]'s four borders are red at 2pt, the bottom included, so a null per-edge field fell back to the uniform value. Every other change from step 7 is the shared edge of that probe: [0,1]'s bottom and [1,0]'s right. No border is black, and none is at width 0 apart from [0,0]'s step-7 ones. Doc trashed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1789 (merged 2aa0726c after the commit the shards tested) checked by Aziz @ 8f78474e, the release commit, a throwaway stdio server from its source, service account; raw `documents().get()` from a fresh interpreter on the same source** — Step 1: table at index 3, every cell paddings 5pt, no borders; HEADING_1 20pt. Step 2: `{"error"}` alone, `cells[0]: the top, right, bottom and left borders would be sent with no color: give border_color, …`, no "make its width 0". Step 3: `{"error"}` alone, `cells[1]: … with no width: give border_width, …`. Step 4: `{"error"}` alone, `cells[0]: the bottom border would be sent with no color: …`. Step 5: `{"error"}` alone, `theme['table']: … with no color: give border_color, …`. Step 6: every cell's style identical to step 1, HEADING_1 still 20pt. Step 7: `requests: 1`; cell [0,0] has all four borders `"width": {"unit": "PT"}`, `rgbColor {"blue": 1}`, and its four paddings `{"unit": "PT"}` (the neighbours [0,1] and [1,0] show the shared edge in blue, as a Docs shared border reads). Step 8: three `{"error"}`-alone results, naming `with no color: give border_color`, `with no width: give border_width`, and `theme['table']: ` + `with no color: give border_color`. Step 9: every cell identical to step 7, [1,1] still borderless. Doc trashed.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Table at index 3. Steps 2–5 and step 8's three calls each returned `{"error"}` alone with the expected wording. Raw read after all seven: identical to step 1's, same `revisionId`, HEADING_1 still 20pt. Step 7, run after step 8: `requests: 1`; cell [0,0] has four blue borders at width 0 and four paddings at 0.

---

## apply_theme(overwrite=True) reaches table cells (#1682)

### TC-DOC302: `apply_theme(overwrite=True)` styles every table cell's paragraphs, nested ones included, keeps a header cell's bold and a quoted table's collapsed lines ⚠️ destructive

**Background:** #1682. The overwrite pass walked only the body's top-level paragraphs, so a cell's text kept its old font and spacing (seen in TC-DOC291 step 5). It now walks table cells, nested tables included, through the same walk `_RunLooks` reads; a table of contents' entries are still left alone. A header cell's bold is its run's own, so a font entry keeps it. The empty lines the emitter collapses around a quoted table inside its one-cell wrapper keep their collapse, as the body's do. Read text and paragraph styles from a fresh interpreter with a raw `documents().get()`: no tool reports a run's font or a paragraph's line spacing.

**Playwright: required** (step 2: the cells' font on screen, and the quoted table's bar with no blank line inside it)

**Steps**
1. `create_doc(title="TC-DOC302", folder_id={FOLDER_ID}, content="<p>Body text</p><table><tr><th>Head</th><td>Cell plain</td></tr></table><blockquote><table><tr><td>Quoted cell</td></tr></table></blockquote><p>After</p>")` → `{DOC}`; raw read
2. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"font_family": "Merriweather", "line_spacing": 115}}, overwrite=True)`; raw read
3. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"font_family": "Georgia", "bold": false}}, overwrite=True)`; raw read
4. `apply_theme(doc_id={DOC}, theme={"table": {"border_width": 1, "border_color": {"red": 1}, "header_background": {"green": 1}}})`; raw read; `get_doc_as_markdown(doc_id={DOC})` (added in PR #1825 QA round 1: the table style went on the quote-bar wrapper)

**Checks**
- Step 1: "Head" reads `bold: true`. The quoted table sits in a one-cell wrapper whose cell holds an empty paragraph before and after the inner table, each with `lineSpacing: 1` and a 1pt font.
- Step 2: no `error`. "Body text", "Head", "Cell plain", "Quoted cell" (inside the wrapper's nested table) and "After" all read `weightedFontFamily.fontFamily` `Merriweather` and `lineSpacing: 115`. "Head" keeps `bold: true`. The wrapper's two empty paragraphs keep `lineSpacing: 1`, no space above or below, and their 1pt font.
- Step 2, on screen (Playwright, URL-verified): the text in both tables renders in the same serif face as "Body text", and the quoted table's bar hugs the inner table with no blank line above or below it inside the bar.
- Step 3: no `error`. Every paragraph from step 2 reads `Georgia`, and "Head" no longer has `bold: true` (the entry's bold replaces the run's own, as it does in the body). The wrapper's empty paragraphs are still collapsed at 1pt.
- Step 4: no `error`. The first table's cells and the quoted table's inner cells have 1pt red borders on every side, and each table's first row has a green background. The wrapper's cell still has its left border alone, at the width step 1 read, and no background. `get_doc_as_markdown` writes the quoted table as a quoted Markdown table (`> | Quoted cell |`), with no nested-table placeholder.

**Cleanup:** `delete_file` the doc.

**Result (2026-12-09) ✅ PASS — PR #1825 QA round 1, Kit @ 64bf23f3, mcp-gee-sweet-kit (OAuth user identity, doc in the Shared Drive default folder; `folder_id` omitted); raw `documents().get()` from a fresh interpreter** — Step 1: "Head" `bold: true`; the quote's 1x1 wrapper (left border 3pt) holds an empty paragraph before and after the inner table, each `lineSpacing: 1` with a 1pt font. Step 2: `requests: 19`, no error. "Body text", "Head", "Cell plain", "Quoted cell" and "After" all `Merriweather`, `lineSpacing: 115`; "Head" keeps `bold: true`; the wrapper's two empty paragraphs keep `lineSpacing: 1`, no space above or below, and their 1pt font. Playwright (account check passed: the tab title was the doc's name; URL-verified): both tables' text is in the same serif as "Body text", and the quote bar runs flush against the inner table with no blank line inside it. Step 3: `requests: 11`, no error. Every paragraph `Georgia`, "Head" has no `bold`, and the wrapper's empty paragraphs are still `lineSpacing: 1` at 1pt. Extra probe (the review's first finding, outside this case): `apply_theme(theme={"table": {"border_width": 1, "border_color": {"red": 1}, "header_background": {"green": 1}}})` gave the quote's wrapper cell 1pt borders on all four sides and a green fill, and left the inner table unstyled. `get_doc_as_markdown` then exported the quoted table as the nested-table placeholder. Doc trashed.

**Result (2026-12-09) ✅ PASS — PR #1825 QA round 2, Kit @ 5b99a5ff, mcp-gee-sweet-kit (OAuth user identity, Shared Drive default folder); raw `documents().get()` from a fresh interpreter** — Steps 1–3 read exactly as in round 1: step 2 `requests: 19`, every paragraph, nested and quoted cells included, `Merriweather` at `lineSpacing: 115`, "Head" `bold: true`, the wrapper's two empty paragraphs at `lineSpacing: 1` and 1pt; Playwright (title matched the doc, URL-verified) showed both tables in the body's serif and the bar flush with the inner table; step 3 `requests: 11`, all `Georgia`, "Head" no `bold`, the wrapper's lines still collapsed. Step 4: `requests: 2`, no error. The first table's two cells and the quoted table's inner cell have 1pt borders on all four sides and a `green: 1` background; the wrapper cell still has only its 3pt left border and no background. `get_doc_as_markdown` wrote `> | Quoted cell |` / `> | --- |`, with no placeholder. Doc trashed.
