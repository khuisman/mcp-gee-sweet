# Docs Tools — Layout (Headers/Footers) — QA Test Cases

Source: `src/mcp_gee_sweet/tools/docs/layout.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute `{DOC_ID}` from `fixtures.local.md`.

---

## `create_header_or_footer`: the default header and footer (#147)

### TC-DOC68: Create a default page header ⚠️ destructive
Moved to `create_header_or_footer` by #1621: `create_header` was removed.

**Prompt**
**Playwright: required**
> "Call `create_header_or_footer(doc_id={DOC_ID}, kind="header")` with no content"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, `kind: "header"` and `headerId` (non-empty string)
- 🔍 Visual check in Google Docs: an empty header draws nothing, so first insert text into it with `insert_doc_text`, passing the returned `headerId` as its `segment_id`; the text shows in the page header

**Cleanup:** none needed (headers persist; restore fixture doc if desired)

**Result (2026-06-22) ✅ PASS** Called `create_header(doc_id=fixture)` (no content). Returned `{"docId": ..., "headerId": "kix.xxxxxxxxxx"}`. Header section visible in Google Docs. Note: on first call after a prior session created the header (due to index=1 bug), the "already exists" 400 error was caught and the ID was retrieved from `documentStyle.defaultHeaderId` — this is the expected fallback path.

**Result (2026-09-04) ⚠️ PARTIAL**
create_header (no content) -> {docId, headerId:"kix.4yrlc2k9cy3n"} non-empty; no error. Visual 🔍 not verified (browser unauth; headers also not visible in body snapshot per run.md limitation).
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `create_header` (no content) → `{docId, headerId: "kix.q91epycxj9xf"}`, no error. An empty header draws nothing on the page, so the visual check was done two ways: double-clicking the top margin opened the "Header / Different first page / Options" bar (`2026-11-08-tc-doc68.png`), and DOC74's text inserted into that exact returned headerId renders in the page header (`2026-11-08-tc-doc74.png`), which shows the returned ID is the doc's rendered header.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `create_header` (deprecated alias, no content) → `{docId, headerId: "kix.cgup0rcvyjr7"}`, no error. An empty header draws nothing and the driver has no double-click, so the visual check is via DOC74: text inserted into this exact returned headerId renders in the page header (`tc-doc74.png`, URL-verified), showing the returned ID is the doc's rendered header section.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_header_or_footer(kind="header")` on a fixture copy returned `{docId, kind: "header", headerId}`, no error.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Returned `docId`, `kind: "header"` and `headerId`. After `insert_doc_text` with that ID as `segment_id` (index 0), Playwright (URL-verified) shows the text in the page header. Run on a scratch doc, trashed afterward.

---

### TC-DOC69: (retired)

Retired by #1621: `create_header` was removed. A header created with content is covered by TC-DOC263 steps 2 and 6 (`create_header_or_footer` with `kind="header"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Called `create_header(doc_id=temp_doc, content="Confidential — Internal Only")`. Returned `{"docId": ..., "headerId": "kix.xxxxxxxxxx"}` with no `warning` key — both header creation (via `documentStyle` fallback) and content insertion at `index=0` succeeded.

**Result (2026-09-04) ⚠️ PARTIAL**
create_header content "Confidential — Internal Only" -> {docId, headerId} (same id via documentStyle fallback since header already existed); no error/warning key. Visual 🔍 not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — On a fresh copy (no header), `create_header(content="Confidential — Internal Only")` → `{docId, headerId: "kix.q3tykthh2fi"}`, no error/warning key. Screenshot `2026-11-08-tc-doc69.png` shows "Confidential — Internal Only" in the page header, em dash intact.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — On the fresh content copy (no header), `create_header(content="Confidential — Internal Only")` → `{docId, headerId: "kix.hnb9ayik9byn"}`, no error/warning key. Screenshot `tc-doc69.png` (URL-verified) shows "Confidential — Internal Only" in the page header, em dash intact.

---

### TC-DOC70: Create a default page footer ⚠️ destructive
Moved to `create_header_or_footer` by #1621: `create_footer` was removed.

**Prompt**
**Playwright: required**
> "Call `create_header_or_footer(doc_id={DOC_ID}, kind="footer")` with no content"

**Checks**
- Response contains `docId`, `kind: "footer"` and `footerId` (non-empty string)
- 🔍 Visual check in Google Docs: an empty footer draws nothing, so first insert text into it with `insert_doc_text`, passing the returned `footerId` as its `segment_id`; the text shows in the page footer

**Cleanup:** none needed

**Result (2026-06-22) ✅ PASS** Called `create_footer(doc_id=fixture)`. Returned `{"docId": ..., "footerId": "kix.xxxxxxxxxx"}`. Footer section visible in Google Docs.

**Result (2026-09-04) ⚠️ PARTIAL**
create_footer (no content) -> {docId, footerId:"kix.khcu7s4gsbju"} non-empty; no error. Visual 🔍 not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `create_footer` (no content) → `{docId, footerId: "kix.rfo0h8lxe0ct"}`. Empty footer isn't drawn; double-clicking the bottom margin opened the Footer edit bar (DOM shows "Footer"/"Different first page"; the screenshot `2026-11-08-tc-doc70.png` caught the page after Docs scrolled, so it doesn't show the bar). To check it, I inserted "S3 footer probe" into the returned footerId with `insert_doc_text`, and it renders at the page bottom (`2026-11-08-tc-doc70-probe.png`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `create_footer` (deprecated alias, no content) → `{docId, footerId: "kix.bb7e3d970qkt"}`. Empty footer isn't drawn, so I inserted "L footer probe" into the returned footerId (`insert_doc_text` segment_id, `insertions: 1`); after scrolling the editor, it renders at the page bottom (`tc-doc70.png`, URL-verified).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `kind="footer"` returned `{docId, kind: "footer", footerId}`; text inserted into it renders at the page's foot (layout-footer.png, URL-verified).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Returned `docId`, `kind: "footer"` and `footerId`. After `insert_doc_text` with that ID as `segment_id` (index 0), Playwright (URL-verified, 1500px-high window) shows the text in the page footer. Run on a scratch doc, trashed afterward.

---

### TC-DOC71: (retired)

Retired by #1621: `create_footer` was removed. A footer created with content is covered by TC-DOC263 steps 3 and 6 (`create_header_or_footer` with `kind="footer"`). Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Called `create_footer(doc_id=temp_doc, content="Page 1")`. Returned `{"docId": ..., "footerId": "kix.xxxxxxxxxx"}` with no `warning` key — footer created and content inserted at `index=0`.

**Result (2026-09-04) ⚠️ PARTIAL**
create_footer content "Page 1" -> {docId, footerId}; no error/warning. Visual 🔍 not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — On the fresh copy, `create_footer(content="Page 1")` → `{docId, footerId: "kix.1e3axnnat04v"}`, no warning. Screenshot `2026-11-08-tc-doc71.png` shows "Page 1" in the footer at the bottom of page 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — On the content copy, `create_footer(content="Page 1")` → `{docId, footerId: "kix.dnz54fs2lm6a"}`, no warning. Screenshot `tc-doc71.png` (URL-verified, editor scrolled) shows "Page 1" at the bottom of page 1.

---

### TC-DOC72: (retired)

Retired by #1621: `create_header` was removed, and with it `header_type`. `create_header_or_footer` has no type parameter, and its `kind` is a `Literal` the MCP argument check validates, so nothing replaces it. Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Returned `{"error": "Invalid header_type 'INVALID'. Use DEFAULT or FIRST_PAGE_HEADER"}`. No API call made.

**Result (2026-09-04) ✅ PASS**
create_header header_type='INVALID' -> {"error":"Invalid header_type 'INVALID'. Use DEFAULT or FIRST_PAGE_HEADER"}; no API call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `create_header(header_type="INVALID")` → `{"error": "Invalid header_type 'INVALID'. Use DEFAULT or FIRST_PAGE_HEADER"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `create_header(header_type="INVALID")` → `{"error": "Invalid header_type 'INVALID'. Use DEFAULT"}`, matching the check's prefix. (The message now names only DEFAULT, since FIRST_PAGE_HEADER is refused this release; older results' "or FIRST_PAGE_HEADER" text is history, not a check.)

---

### TC-DOC73: (retired)

Retired by #1621: `create_footer` was removed, and with it `footer_type`. `create_header_or_footer` has no type parameter, and its `kind` is a `Literal` the MCP argument check validates, so nothing replaces it. Don't reuse this ID.

**Result (2026-06-22) ✅ PASS** Returned `{"error": "Invalid footer_type 'BOGUS'. Use DEFAULT or FIRST_PAGE_FOOTER"}`. No API call made.

**Result (2026-09-04) ✅ PASS**
create_footer footer_type='INVALID' -> {"error":"Invalid footer_type 'INVALID'. Use DEFAULT or FIRST_PAGE_FOOTER"}; no API call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `create_footer(footer_type="INVALID")` → `{"error": "Invalid footer_type 'INVALID'. Use DEFAULT or FIRST_PAGE_FOOTER"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `create_footer(footer_type="INVALID")` → `{"error": "Invalid footer_type 'INVALID'. Use DEFAULT"}`.

---

### TC-DOC74: insert_doc_text with segment_id writes into header ⚠️ destructive
**Setup:** call `create_header_or_footer(doc_id={DOC_ID}, kind="header")` first to get a `headerId`

**Prompt**
**Playwright: required**
> "Insert the text 'Header text via insert_doc_text' at index 0 in doc {DOC_ID} using segment_id '{headerId}'"

**Note:** An empty header/footer segment has end index 1 (one newline at index 0). Insert at index 0, not 1.

**Checks**
- Call succeeds with no API error
- Response contains `insertions: 1`
- 🔍 Visual check: "Header text via insert_doc_text" appears in the document header

**Result (2026-06-22) ✅ PASS** Called `insert_doc_text` with `[{index: 0, text: "QA Test Header", segment_id: "kix.xxxxxxxxxx"}]`. Response: `{"docId": ..., "insertions": 1}`. Text "QA Test Header" appeared in fixture doc header. Same mechanism also confirmed for footer segment insertion (segment_id: "kix.xxxxxxxxxx", text: "Page 1").

**Result (2026-09-04) ⚠️ PARTIAL**
insert_doc_text index 0, segment_id headerId -> {docId, insertions:1}; no API error. Visual 🔍 not verified.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't run (browser not signed in).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (sa) on a throwaway doc.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S3 on `ash`** — `insert_doc_text([{index: 0, text: "Header text via insert_doc_text", segment_id: "kix.q91epycxj9xf"}])` (the DOC68 headerId) → `{docId, insertions: 1}`, no error. Screenshot `2026-11-08-tc-doc74.png` shows the text in the page header.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — `insert_doc_text([{index: 0, text: "Header text via insert_doc_text", segment_id: "kix.cgup0rcvyjr7"}])` (DOC68's headerId) → `{docId, insertions: 1}`, no error. Screenshot `tc-doc74.png` (URL-verified) shows the text in the page header above "Test Document".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `insert_doc_text` at index 0 with `segment_id` = the header ID returned `{insertions: 1}`, and "Header text via insert_doc_text" shows in the page header on screen (layout-header.png, URL-verified). Copy trashed.

---


## `create_header_or_footer` (#1527)

### TC-DOC263: Add a header and a footer with `create_header_or_footer` ⚠️ destructive

**Playwright: required**

**Purpose:** `create_header_or_footer` makes the default header or footer, where `kind` picks which (it replaced `create_header` and `create_footer`, which #1621 removed). It reads the new ID from the API's reply (the old tools looked under the wrong key and fetched it again).

**Steps**
1. `create_doc(title="TC-DOC263", folder_id={FOLDER_ID}, content="Body")` → `{DOC}`
2. `create_header_or_footer(doc_id={DOC}, kind="header", content="Top text")`
3. `create_header_or_footer(doc_id={DOC}, kind="footer", content="Bottom text")`
4. `create_header_or_footer(doc_id={DOC}, kind="header", content="More ")` (the doc already has a header)
5. Open `{DOC}` in Playwright

**Checks**
- Step 2: `{docId, kind: "header", headerId}` with a non-empty `headerId` and no `warning`
- Step 3: `{docId, kind: "footer", footerId}`, likewise
- Step 4: the same `headerId` as step 2, no error
- Step 5: the page header reads `More Top text` and the footer `Bottom text`

**Cleanup:** `delete_file` the doc

**Result (2026-11-19) ✅ PASS — Kit, PR #1548 round 1 @ 1f5fd10b**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 2: `{docId, kind: "header", headerId: "kix.…"}`, no `warning`. Step 3: `{docId, kind: "footer", footerId: "kix.…"}`. Step 4: the same `headerId` as step 2. Step 5: both return the first-page `error` pointing to Insert > Headers & footers. Step 6 (default `playwright`, sign-in check passed on the fixture doc's title; URL-verified both captures): header `More Top text`, footer `Bottom text` on the doc's one page, no first-page header or footer. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard L on `oauth`** — Step 2: `{docId, kind: "header", headerId: "kix.tml95pd5vzzj"}`, no warning. Step 3: `{docId, kind: "footer", footerId: "kix.h6miehn04g5u"}`. Step 4: same headerId as step 2, no error. Step 5: `create_header(FIRST_PAGE_HEADER)` / `create_footer(FIRST_PAGE_FOOTER)` each return an `error` saying a first-page header/footer can't be created through the Docs API, pointing to Insert > Headers & footers, 'Different first page'. Step 6 (QA browser, account check passed; both captures URL-verified, `tc-doc263-header.png`, `tc-doc263-footer.png`): header reads "More Top text", footer "Bottom text", on the doc's one page, no first-page header/footer. Doc trashed.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Step 2 returned `{docId, kind: "header", headerId}` with no warning, step 3 `{docId, kind: "footer", footerId}`, step 4 the same `headerId` with no error. On screen the header reads "More Top text" and the footer "Bottom text" (doc263-header/footer.png, URL-verified). Doc trashed.

---
