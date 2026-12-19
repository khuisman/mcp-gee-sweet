# Drive Tools — Transfer (Upload/Download/Sync/Export/Revisions) — QA Test Cases

Source: `src/mcp_gee_sweet/tools/drive/transfer.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}`, `{DOC_ID}`, and `{FOLDER_ID}` from `fixtures.local.md`.

---

## `export_file`

### TC-D83: Export Google Doc as plain text

**Prompt**
> "Export {DOC_ID} as plain text"

**Checks**
- Response `encoding` is `utf-8`
- `content` is a plain text string matching the doc's text
- `format` is `txt`

**Result (2026-09-04) ✅ PASS**
txt export: encoding utf-8, format txt, content matches doc body ("Test Document\r\n...Item one/Item two")

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — encoding utf-8, format txt, content "Test Document / This document is used for QA testing... / * Item one / * Item two" matches the fixture doc.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — encoding utf-8, format txt, content "Test Document / This document is used for QA testing of mcp-gee-sweet. / * Item one / * Item two" matches the fixture doc.

---

### TC-D84: Export Google Doc as HTML

**Prompt**
> "Export {DOC_ID} as HTML"

**Checks**
- Response `encoding` is `utf-8`
- `content` is an HTML string with `<html>` tags
- Headings and lists from the doc visible as HTML elements

**Result (2026-09-04) ✅ PASS**
html export: encoding utf-8, `<html>` tags present, `<h1>Test Document</h1>` + `<ul><li>Item one</li>...` present

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — encoding utf-8, format html, `<html>` present, `<h1>` with "Test Document" and `<ul>`/`<li>` for Item one/two (output 122 KB, read via jq).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — encoding utf-8, format html, `<html` present, `<h1>` with "Test Document", `<ul>`/`<li>` for Item one/Item two (130 KB output read via jq).

---

### TC-D85: Export Google Doc as PDF (binary)

**Prompt**
> "Export {DOC_ID} as PDF"

**Checks**
- Response `encoding` is `base64`
- `content` is a non-empty base64 string
- Decoding it produces a valid PDF (starts with `%PDF`)

**Result (2026-09-04) ✅ PASS**
pdf export: encoding base64, non-empty, decodes to `%PDF-1.4` header (JVBERi0xLjQ...)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — encoding base64, non-empty, content begins `JVBERi0xLjQ` = `%PDF-1.4`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — encoding base64, non-empty, content begins `JVBERi0xLjQ` (= `%PDF-1.4`).

---

### TC-D86: Export Google Sheet as CSV

**Prompt**
> "Export {SPREADSHEET_ID} as CSV"

**Checks**
- Response `encoding` is `utf-8`
- `content` is comma-separated text matching the sheet's data

**Result (2026-09-04) ✅ PASS**
Re-checked after Sheets shard restored {SPREADSHEET_ID} to seed: export_file(csv) and download_file(csv) now return byte-identical clean seed content. Earlier apparent discrepancy vs TC-D104 was transient cross-shard write interference (Sheets shard mid-mutation during a concurrent export read), not a product bug.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — encoding utf-8, CSV `Product,Q1,Q2,Q3 / Widget,100,120,140 / ... / Totals,650,670,705` matches the seed data.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — encoding utf-8, CSV `Product,Q1,Q2,Q3 / Widget,100,120,140 / Gadget,200,180,220 / Donut,50,60,55 / Gizmo,300,310,290 / Totals,650,670,705` matches seed data.

---

### TC-D87: Unknown export format

**Prompt**
> "Export {DOC_ID} in format 'xyz'"

**Checks**
- Returns a `ValueError` with a message listing valid formats
- Not a server crash

**Result (2026-09-04) ✅ PASS**
Unknown format 'xyz' returns ValueError "Unknown export_format 'xyz'. Valid options: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx, raw"; no crash

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — error "Unknown export_format 'xyz'. Valid options: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx, raw"; no crash.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — error "Unknown export_format 'xyz'. Valid options: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx, raw"; no crash.

---

### TC-D167: export_file trips the response-size cap on base64-inflated content (issue #242)

**Background:** #242 generalized #235's response-size safety net to `export_file`. Unlike the other capped tools, `export_file` has no `local_path` param — its base64 output written to a JSON file would be a worse artifact than `download_file` (pre-existing tool) already produces, so the error points there instead.

**Setup:** the cap is `MAX_TOOL_RESPONSE_CHARS` (default `1000000`, see `docs/configuration.md`). `{SPREADSHEET_ID}` exported as `xlsx` is only about 9 KB, so it does not trip the default cap. To trip it, export a binary file large enough that its base64 content exceeds the cap: at the default, a raw file of about 800 KB or more. For example, upload an 800 KB non-text file (random bytes, `.bin`) to a scratch folder with `upload_local_file` and export it with `export_format='raw'`. Alternatively, run against a server started with a low `MAX_TOOL_RESPONSE_CHARS` (e.g. `40000`), where the fixture's `xlsx` export does trip it.

**Prompt**
> "Export <the large binary file's ID> with export_format 'raw'" (or, on a low-cap server, "Export {SPREADSHEET_ID} as xlsx")

**Checks**
- Call raises `ValueError`: `export_file: the response is <N> characters, over the <cap>-character safety cap. Base64 encoding inflates raw file size by ~33%. Call download_file instead to write the file straight to disk without this overhead. Set MAX_TOOL_RESPONSE_CHARS if your MCP client can handle larger responses (e.g. a raised MAX_MCP_OUTPUT_TOKENS).`, where `<cap>` is the server's configured cap
- The message must NOT mention `local_path` (this tool doesn't have that param)

**Cleanup:** trash the uploaded large file, if one was used.

**Result (2026-07-03) ✅ PASS**
Exporting even the small QA fixture spreadsheet as `xlsx` immediately exceeded the cap: `export_file: the response is 54280 characters, over the 40000-character safety cap. Base64 encoding inflates raw file size by ~33%. Call download_file instead to write the file straight to disk without this overhead, or set MAX_TOOL_RESPONSE_CHARS if your MCP client can handle larger responses (e.g. a raised MAX_MCP_OUTPUT_TOKENS).` Confirms `export_file`'s cap trips far more readily than the other capped tools given base64 inflation — `download_file` is the practical default for anything but tiny files.

**Result (2026-09-04) ❌ FAIL**
Expected ValueError re: 40,000-char response cap on xlsx export. Actual: call SUCCEEDED, returned full base64 xlsx (~9KB) inline, no error. Root cause: issue #519 raised MAX_TOOL_RESPONSE_CHARS well above the ~54KB this fixture's xlsx produced — the TC premise (small fixture trips 40k cap) is stale post-#519. Not a product regression; TC needs updating.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Fixture xlsx no longer trips the 1M cap; an 800 KB file did. TC premise stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — uploaded an 800 KB random `big.bin`; `export_file(raw)` raised "export_file: the response is 1092429 characters, over the 1000000-character safety cap. Base64 encoding inflates raw file size by ~33%. Call download_file instead ... set MAX_TOOL_RESPONSE_CHARS ..." — exact text, no mention of `local_path`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — uploaded an 800 KB random `big.bin`; `export_file(raw)` raised "export_file: the response is 1092429 characters, over the 1000000-character safety cap. Base64 encoding inflates raw file size by ~33%. Call download_file instead ... Set MAX_TOOL_RESPONSE_CHARS ..." — matching text, no `local_path` mention. File trashed. (Case's 40000-cap premise is stale; noted previously.)

---

## `upload_file`

### TC-D88: Upload plain text file ⚠️ requires-oauth
**Prompt**
> "Upload a plain text file called 'qa-upload.txt' to {FOLDER_ID} with content 'Hello from QA'"

**Checks**
- File appears in `{FOLDER_ID}` with `mimeType: text/plain`
- `name` is 'qa-upload.txt'
- Folder cache invalidated — `list_files` shows the new file

**Result (2026-09-04) ✅ PASS**
upload_file qa-upload.txt to scratch folder (sub-substituted for {FOLDER_ID}): mimeType text/plain, name qa-upload.txt, list_files shows it (cache invalidated).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — run on the SA into the Shared Drive run folder (the OAuth tag is about personal-Drive quota). name `qa-upload.txt`, list_files shows it immediately with mime `text/plain`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — OAuth user into the Shared Drive run folder. upload_file returned fileId, name `qa-upload.txt`, parent = run folder; list_files immediately listed it with mime `text/plain` (cache invalidated).

---

### TC-D89: Upload Markdown as raw file (no conversion) ⚠️ requires-oauth
**Prompt**
> "Upload a markdown file called 'qa-notes.md' to {FOLDER_ID} with content '# Heading\n\n- item 1\n- item 2' and do not convert it to a doc"

**Checks**
- File created with `mimeType: text/markdown` (or `text/plain` — note whichever)
- Markdown syntax is preserved as literal text — no conversion
- `convert_to_doc` was `False`

**Result (2026-09-04) ✅ PASS**
upload_file qa-notes.md (source_format default 'text', convert_to_doc=false): mimeType text/plain (not text/markdown), raw export returns literal "# Heading\n\n- item 1\n- item 2" — no conversion. NOTE: an initial call with source_format='markdown' produced mimeType text/html (markdown→HTML happens regardless of convert_to_doc); by-design per docstring but a footgun for "raw .md" intent.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — source_format default `text`, convert_to_doc false: mimeType `text/plain` (not text/markdown); raw export returns literal `# Heading\n\n- item 1\n- item 2`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — source_format default `text`, convert_to_doc false: mime `text/plain` (not text/markdown); export_file(raw) returned literal `# Heading\n\n- item 1\n- item 2`.

---

### TC-D90: Upload Markdown and convert to Google Doc ⚠️ destructive
**Prompt**
**Playwright: required**
> "Upload this markdown to {FOLDER_ID} as a Google Doc called 'QA-Markdown-Doc': `# My Title\n\n## Section One\n\n- Bullet A\n- Bullet B\n\nSome **bold** text and a [link](https://example.com).`"

**Checks**
- A Google Doc is created (not a raw `.md` file)
- Open in browser: 'My Title' renders as Heading 1
- 'Section One' renders as a heading
- Bullet A and B render as a list
- **bold** renders as bold text
- 'link' is a hyperlink to https://example.com

**Result (2026-09-04) ✅ PASS**
heading, sub-heading, bullets, bold, hyperlink all render correctly

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — Google Doc created; screenshot (shots/2026-11-08-tc-d90.png) shows "My Title" as Heading 1, "Section One" as a heading, Bullet A/B as a bulleted list, "bold" bold, "link" as a link; get_doc_as_markdown confirms `[link](https://example.com)`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `upload_file(source_format=markdown, convert_to_doc=true)` created Doc QA-Markdown-Doc in the run folder. Browser (URL-verified, shots/tc-d90.png): "My Title" as Heading 1 (style box shows Heading 1, 20pt), "Section One" heading, Bullet A/B bulleted list, "bold" bold, "link" underlined blue; `get_doc_as_markdown` confirms `[link](https://example.com)`.

---

### TC-D91: Upload HTML and convert to Google Doc ⚠️ requires-oauth
**Prompt**
**Playwright: required**
> "Upload this HTML to {FOLDER_ID} as a Google Doc called 'QA-HTML-Doc': `<h1>HTML Title</h1><p>A paragraph.</p><ul><li>X</li><li>Y</li></ul>`"

**Checks**
- Google Doc created with formatted content
- Heading and list visible in browser
- `source_format` was `html`, `convert_to_doc` was `True`

**Result (2026-09-04) ✅ PASS**
heading, paragraph, bulleted list render correctly

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — source_format html, convert_to_doc true; screenshot (tc-d91) shows "HTML Title" as Heading 1, "A paragraph.", and a bulleted list X/Y.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — source_format html, convert_to_doc true → Google Doc. Screenshot shots/tc-d91.png (URL-verified) shows "HTML Title" as Heading 1, "A paragraph.", and a bulleted list X/Y.

---

### TC-D92: Upload Markdown with table ⚠️ requires-oauth
**Prompt**
**Playwright: required**
> "Upload this markdown as a Google Doc called 'QA-Table-Doc' to {FOLDER_ID}: `# Table Test\n\n| Col A | Col B |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |`"

**Checks**
- Google Doc created
- Open in browser: a 2×2 table is visible under the heading
- Confirms our converter (markdown-it) handles GFM tables

**Result (2026-09-04) ✅ PASS**
heading + real 2×2 table render correctly

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — screenshot (tc-d92) shows "Table Test" heading with a real table (header Col A/Col B bold, rows 1/2 and 3/4; a 2x2 body plus header row). Stale wording: the "markdown[extra]" check refers to the old Python-Markdown converter; the converter is markdown-it now (#1116).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Google Doc created. Screenshot shots/tc-d92.png (URL-verified) shows "Table Test" Heading 1 above a real table: bold header Col A/Col B, rows 1/2 and 3/4. Stale wording (already noted in the ornithomimus pass): the "markdown[extra]" check refers to the old Python-Markdown converter; it's markdown-it now.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Playwright (URL-verified): a real table, bold header Col A/Col B and two data rows, under the heading. Doc trashed.

---

## `upload_local_file`

### TC-D93: Upload a binary file ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-test.png` to {FOLDER_ID}" *(create any small PNG at that path first)*

**Checks**
- File appears in Drive with `mimeType: image/png`
- `skipped: false` in response
- Response includes `web_content_link` (Drive's direct-download URL, `https://drive.google.com/uc?id=<fileId>&export=download`) alongside `web_link` (#511)
- `list_files` for `{FOLDER_ID}` includes the new file after upload


**Result (2026-09-28) ✅ PASS (`web_content_link` check only) — Kit, PR #842 round 1 (issue #511).** Two `upload_local_file` calls with the pixel PNG and `skip_if_exists=False` each returned `skipped: false` and `web_content_link` = `https://drive.google.com/uc?id=<fileId>&export=download` next to `web_link`. The uploads were used as TC-DOC151/F1 fixtures and then trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — 1x1 PNG from the shard scratch dir into subfolder `ulf`: `skipped: false`, `web_content_link` = `https://drive.google.com/uc?id=<id>&export=download` next to `web_link`; list_files shows it with `image/png`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — 4x4 `qa-test.png` uploaded to run subfolder `ulf`: `skipped: false`, `web_link` and `web_content_link` (`https://drive.google.com/uc?id=<fileId>&export=download`) both present; `list_files` shows it with `image/png`.

---

### TC-D94: skip_if_exists prevents re-upload ⚠️ local-filesystem
**Prompt** (run twice, same file)
> "Upload `/tmp/qa-test.png` to {FOLDER_ID} again"

**Checks**
- Second call returns the existing file's `fileId` with `skipped: true`
- No duplicate created in Drive
- Confirms the pre-check list query fires and short-circuits

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 1 (Sky)**
Regression check for `_upload_local_file`'s now-paged name lookup, run via `mcp-gee-sweet-sky` (OAuth) in a scratch folder on the Shared Drive. The second call returned the first call's `fileId` with `skipped: true`, and `list_files` showed a single `qa-test.png`.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 2 (Sky)**
Re-run at head `959ad211`, where the lookup now pages at `pageSize=1000` and requests `id`. Same outcome as round 1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — second call returned the same fileId with `skipped: true`; list_files had a single `qa-test.png` before the D95 call.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — second call returned the same fileId with `skipped: true`; `list_files` still shows one `qa-test.png`.

---

### TC-D95: skip_if_exists=False creates duplicate ⚠️ local-filesystem
**Prompt**
> "Upload `/tmp/qa-test.png` to {FOLDER_ID} with skip_if_exists set to false"

**Checks**
- A second file with the same name is created in Drive
- Response `skipped: false`
- 🔍 Drive allows duplicate names — both files now exist

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `skip_if_exists=false` created a second `qa-test.png` with a new fileId, `skipped: false`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `skip_if_exists=false` created a second `qa-test.png` with a new fileId, `skipped: false`; both exist.

---

### TC-D96: Non-existent local path ⚠️ local-filesystem

**Prompt**
> "Upload the file `/tmp/does-not-exist-qa.bin` to {FOLDER_ID}"

Then call `upload_local_file(local_path='/tmp/does-not-"exist"-qa.bin', parent_folder_id="{FOLDER_ID}")`
and `upload_local_folder(local_path="/tmp/does-not-exist-qa-dir", parent_folder_id="{FOLDER_ID}")`.

**Checks**
- The first call raises `ValueError` `No file found at "/tmp/does-not-exist-qa.bin"`, the path in double quotes as written (#1815)
- The second, whose path holds a double quote, raises `No file found at "/tmp/does-not-\"exist\"-qa.bin"`, each inner quote escaped with one backslash (#1815; the tool result's JSON may double it on display)
- The third raises `No directory found at "/tmp/does-not-exist-qa-dir"`
- No Drive API call made

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — error "No file found at '<path>/does-not-exist-qa.bin'". "No Drive API call" is inferred from the error being the local existence check (no server log read).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — error "No file found at '<scratch>/does-not-exist-qa.bin'" naming the path; nothing created. (Used the scratch dir rather than /tmp per shard rules.)

**Result (2026-12-09) ✅ PASS** — Kit, PR #1838 round 1 (`bebbb439`). All three messages matched exactly: `"/tmp/does-not-exist-qa.bin"`, `'/tmp/does-not-"exist"-qa.bin'`, and `"/tmp/does-not-exist-qa-dir"`. Run with a bogus `parent_folder_id`, and no Drive error came back, so nothing reached Drive. Corrected the steps' `folder_id` to `parent_folder_id`, the tools' own parameter name.

**Result (2026-12-09) ✅ PASS** — Kit, PR #1838 round 2 (`b63ddc83`). All three messages matched exactly, the second now `"/tmp/does-not-\"exist\"-qa.bin"` (the round 1 result above ran against the `repr` form). Also probed: `C:\Users\a.png` after a U+202A prints `"\u202aC:\Users\a.png"`, and pasted with its quotes prints `"\"C:\Users\a.png\""`, no backslash doubled in either.

---

### TC-D97: Name override ⚠️ local-filesystem
**Prompt**
> "Upload `/tmp/qa-test.png` to {FOLDER_ID} but name it 'renamed-in-drive.png'"

**Checks**
- File in Drive is named `renamed-in-drive.png`, not `qa-test.png`
- Local file unchanged

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — Drive file named `renamed-in-drive.png`; local file unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `name='renamed-in-drive.png'` created a Drive file with that name; local `qa-test.png` unchanged.

---

### TC-D210: convert=True — CSV converts to a native Google Sheet (issue #188) ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-convert.csv` to {FOLDER_ID} with convert set to true" *(create `/tmp/qa-convert.csv` with a couple rows of comma-separated data first)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-convert.csv", parent_folder_id="{FOLDER_ID}", convert=true)`
- Response has no `error` key, `skipped: false`
- `get_file_metadata` (or `list_files` on `{FOLDER_ID}`) shows the new file's `mimeType` as `application/vnd.google-apps.spreadsheet`, not `text/csv`
- `get_sheet_data` against the returned `fileId` returns the CSV's rows/columns as real cell data (confirms Drive actually imported the content, not just relabeled the MIME type)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — no error, `skipped: false`, Drive file `qa-convert` is `application/vnd.google-apps.spreadsheet`; get_sheet_data (tab `qa-convert.csv`) returned `[[name,qty],[apple,3],[pear,5]]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — no error, `skipped: false`; file `qa-convert` is `application/vnd.google-apps.spreadsheet`; `get_sheet_data` (tab named `qa-convert.csv`) returns `[[name,qty],[alpha,1],[beta,2]]`.

---

### TC-D211: convert=True — Markdown converts to a native Google Doc ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-convert.md` to {FOLDER_ID} with convert set to true" *(create `/tmp/qa-convert.md` with a heading and a paragraph first)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-convert.md", parent_folder_id="{FOLDER_ID}", convert=true)`
- Response has no `error` key
- File's `mimeType` is `application/vnd.google-apps.document`, not `text/markdown`
- `get_doc_as_markdown(doc_id=<the returned fileId>)` returns `markdown` matching the markdown source (heading and paragraph both present)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — no error; `qa-convert.md` is `application/vnd.google-apps.document`; get_doc_content returns "QA Heading\r\nA paragraph of QA text."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — no error; `qa-convert.md` is `application/vnd.google-apps.document`; `get_doc_content` (deprecated alias, still listed) returns "QA Heading / A paragraph of text.".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `upload_local_file(convert=true)` into a scratch subfolder: no `error`; `get_file_metadata` mimeType `application/vnd.google-apps.document`; `get_doc_as_markdown` returned "# QA Heading 211\n\nA paragraph of QA text 211." (heading and paragraph both present).

---

### TC-D212: convert=True — PPTX converts to a native Google Slides file ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-convert.pptx` to {FOLDER_ID} with convert set to true" *(any minimal .pptx works)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-convert.pptx", parent_folder_id="{FOLDER_ID}", convert=true)`
- Response has no `error` key
- File's `mimeType` is `application/vnd.google-apps.presentation`, not the OOXML pptx MIME type

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — a python-pptx one-slide deck uploaded with convert=true: no error, mime `application/vnd.google-apps.presentation`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — minimal python-pptx deck uploaded with no error; file is `application/vnd.google-apps.presentation`.

---

### TC-D213: convert=True — unsupported extension returns an error, nothing uploaded ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-convert.zip` to {FOLDER_ID} with convert set to true" *(any small file named `.zip` works — content doesn't matter)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-convert.zip", parent_folder_id="{FOLDER_ID}", convert=true)`
- Response contains `error` mentioning the `.zip` extension is unsupported
- `list_files` on `{FOLDER_ID}` shows no new file was created

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `{"error":"Conversion not supported for extension '.zip'. Supported extensions: .csv, .docx, .htm, .html, .md, .pptx, .xlsx"}`; list_files shows no zip.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `{"error": "Conversion not supported for extension '.zip'. Supported extensions: .csv, .docx, .htm, .html, .md, .pptx, .xlsx"}`; `list_files` shows no zip.

---

### TC-D214: convert omitted (default False) still uploads CSV as-is ⚠️ local-filesystem
**Prompt**
> "Upload the local file `/tmp/qa-convert.csv` to {FOLDER_ID}" *(convert not mentioned — confirms the default doesn't change existing behavior)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-convert.csv", parent_folder_id="{FOLDER_ID}")` (no `convert` arg)
- File's `mimeType` in Drive is `text/csv`, unchanged from pre-#188 behavior
- No regression versus TC-D93's binary-upload path

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `qa-convert.csv` uploaded as `text/csv`, `web_content_link` present like D93.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — no `convert` arg: `qa-convert.csv` landed as `text/csv` with `web_content_link`.

---

### TC-D215: skip_if_exists does not treat an unconverted duplicate as a match when convert=True (PR #410 review) ⚠️ local-filesystem
**Background:** the existence check used for `skip_if_exists` matched by filename only, regardless of the existing file's `mimeType`. Uploading `a.csv` once with `convert=False` (raw), then again with `convert=True` and default `skip_if_exists=True`, silently returned the raw file with `skipped: true` and no `mimeType` in the response — conversion never ran and nothing signaled that. Fixed by also comparing the existing file's `mimeType` against the intended conversion target before treating it as skip-worthy.

**Prompt**
> Step 1: "Upload the local file `/tmp/qa-convert-215.csv` to {FOLDER_ID}" *(no convert — creates a raw text/csv file named qa-convert-215.csv)*
> Step 2: "Upload the local file `/tmp/qa-convert-215.csv` to {FOLDER_ID} with convert set to true"

**Checks**
- Step 2's response has `skipped: false` (not true) — a second, converted file is created rather than returning the raw one
- Step 2's created file has `mimeType: application/vnd.google-apps.spreadsheet`
- `list_files` on `{FOLDER_ID}` shows both files with distinct fileIds: the original raw `text/csv` one from step 1 named `qa-convert-215.csv`, and the new converted spreadsheet from step 2 — Drive's own import-conversion behavior strips the `.csv` extension from the converted copy's name, so it appears as `qa-convert-215`, not `qa-convert-215.csv`

**Teardown**
Delete both files (raw `qa-convert-215.csv` and converted `qa-convert-215`) from `{FOLDER_ID}`. Remove `/tmp/qa-convert-215.csv`.

**Result (2026-07-24) ✅ PASS** — Verified via `mcp-gee-sweet-sky` against fixture folder `{FOLDER_ID}`. Step 2 returned `skipped: false` with a distinct `fileId` from step 1, `mimeType: application/vnd.google-apps.spreadsheet` confirmed via `get_file_metadata`, and `list_files` showed both the raw and converted files coexisting (converted copy named `qa-convert-215`, extension stripped by Drive itself — check text above corrected to reflect this).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 1 (Sky)**
Regression check for the `convert=True` branch (which also reads `properties`) of `_upload_local_file`'s now-paged lookup. Run via `mcp-gee-sweet-sky` (OAuth) in a scratch folder on the Shared Drive. Step 2 returned `skipped: false` and a new Sheet named `qa-convert-215`, and `list_files` showed the raw CSV alongside the converted Sheet. An extra step 3 (the same `convert=True` call again) returned the Sheet's `fileId` with `skipped: true`.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 2 (Sky)**
Re-run at head `959ad211` with the same steps, including the extra step 3. Same outcome as round 1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 2 `skipped: false`, new Sheet `qa-convert-215`; list_files shows raw `qa-convert-215.csv` (text/csv) and the Sheet with distinct IDs. Extra step 3 returned the Sheet's ID with `skipped: true`. Side note: this Sheet's modifiedTime is 08:20:33 (upload time), not the local mtime 08:18:53 that the other converted uploads carry — see TC-D267.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 raw `qa-convert-215.csv` (text/csv); step 2 `convert=true` returned `skipped: false` and a new Sheet `qa-convert-215`; `list_files` shows both with distinct IDs.

---

### TC-D216: convert=True extension is derived from the effective name, not local_path (PR #410 review) ⚠️ local-filesystem
**Background:** the extension used to look up the conversion target was read from `local_path`'s suffix even when a `name` override changed the effective destination filename, so a no-extension local scratch file with a `.csv` name override incorrectly errored as an unsupported extension. Fixed by deriving the extension from the effective destination name.

**Prompt**
> "Upload the local file `/tmp/qa-scratch-216` to {FOLDER_ID}, naming it `qa-convert-216.csv`, with convert set to true" *(create `/tmp/qa-scratch-216` with no extension, containing a couple rows of comma-separated data)*

**Checks**
- Call `upload_local_file(local_path="/tmp/qa-scratch-216", parent_folder_id="{FOLDER_ID}", name="qa-convert-216.csv", convert=true)`
- Response has no `error` key
- Created file's `mimeType` is `application/vnd.google-apps.spreadsheet`

**Teardown**
Delete `qa-convert-216.csv` from `{FOLDER_ID}`. Remove `/tmp/qa-scratch-216`.

**Result (2026-07-24) ✅ PASS** — Verified via `mcp-gee-sweet-sky` against fixture folder `{FOLDER_ID}`. Response had no `error` key and `mimeType: application/vnd.google-apps.spreadsheet`, confirming the extension used for conversion came from the `name` override rather than the extension-less `local_path`.

**Teardown (TC-D210–TC-D214)**
Delete all `qa-convert.*` files and their converted Drive counterparts from `{FOLDER_ID}`. Remove the local `/tmp/qa-convert.*` scratch files.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — extensionless local file with name `qa-convert-216.csv`, convert=true: no error, Sheet `qa-convert-216` created (`application/vnd.google-apps.spreadsheet`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — extensionless `qa-scratch-216` with `name='qa-convert-216.csv'`, `convert=true`: no error, created `qa-convert-216` as `application/vnd.google-apps.spreadsheet`.

---

### TC-D286: a compressed file uploads with its compression MIME type, not the inner file's (#930) ⚠️ local-filesystem
**Background:** `upload_local_file`, `upload_local_folder`, and `sync_folder` dropped the encoding half of `mimetypes.guess_type()`, so `report.csv.gz` (`("text/csv", "gzip")`) was uploaded as `text/csv` even though its bytes are gzip. All three now go through the shared `guess_mime_type`, which Gmail attachments already used.

**Setup**
`mkdir -p /tmp/qa-gz-286 && printf 'a,b\n1,2\n' | gzip > /tmp/qa-gz-286/qa-report-286.csv.gz`

**Prompt**
> Step 1: "Upload the local file `/tmp/qa-gz-286/qa-report-286.csv.gz` to {FOLDER_ID}"
> Step 2: "Sync `/tmp/qa-gz-286` up to a new folder `qa-gz-286-sync` in {FOLDER_ID}"
> Step 3: "Upload the folder `/tmp/qa-gz-286` to a new folder `qa-gz-286-folder` in {FOLDER_ID}"

**Checks**
- Step 1: call `upload_local_file(local_path="/tmp/qa-gz-286/qa-report-286.csv.gz", parent_folder_id="{FOLDER_ID}")`; response has no `error` key
- `get_file_metadata` on step 1's `fileId` reports `mimeType: application/gzip` (not `text/csv`)
- Step 2: `create_folder(name="qa-gz-286-sync", parent_folder_id="{FOLDER_ID}")`, then `sync_folder(folder_id=<new folder ID>, local_path="/tmp/qa-gz-286", direction="upload")`; `uploaded` is `["qa-report-286.csv.gz"]`
- `list_files` on the new folder shows `qa-report-286.csv.gz` with `mimeType: application/gzip`
- Step 3: `create_folder(name="qa-gz-286-folder", parent_folder_id="{FOLDER_ID}")`, then `upload_local_folder(local_path="/tmp/qa-gz-286", parent_folder_id=<new folder ID>)`; `uploaded` is `["qa-report-286.csv.gz"]`, and `list_files` on that folder shows it with `mimeType: application/gzip`

**Teardown**
Delete `qa-report-286.csv.gz` and the `qa-gz-286-sync` and `qa-gz-286-folder` folders from `{FOLDER_ID}`. Remove `/tmp/qa-gz-286`.

**Result** (2026-10-11, Sky, PR #1002 round 1 at `594299f`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive, `{FOLDER_ID}` = a throwaway child of `TEST_FOLDER_ID`): ✅ **PASS**.
- Step 1: no error. `get_file_metadata` reported `mimeType: application/gzip`, `size: 28`.
- Step 2: `uploaded == ["qa-report-286.csv.gz"]`, and `list_files` showed `application/gzip`. (`size_bytes` was `0`: sync_folder counts only downloaded bytes, which predates this PR.)
- Step 3 (added this round, since the Background names `upload_local_folder` but no check called it): `uploaded == ["qa-report-286.csv.gz"]`, and `list_files` showed `application/gzip`.
- Side probes on code-review findings. (a) Files the built-in table doesn't know, uploaded as `application/octet-stream` (`.xlsx`, `.docx` and `.7z` with random bytes, `.log`, `.ics`): Drive derived the real type from the name every time (the OOXML types, `application/x-7z-compressed`, `text/plain`, `text/calendar`). (b) A `.csv.gz` created the pre-fix way as `text/csv`, then re-uploaded by `sync_folder`'s `update()` path: Drive reset it to `application/gzip`. (c) `.svgz` now lands as `application/gzip`, where it used to be `image/svg+xml`. Neither version got a Drive thumbnail.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 1 metadata `application/gzip`, size 28; step 2 sync upload `uploaded == ["qa-report-286.csv.gz"]` (size_bytes 28 now, per #1003), list shows `application/gzip`; step 3 upload_local_folder `uploaded == ["qa-report-286.csv.gz"]`, `application/gzip`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 `get_file_metadata` `mimeType: application/gzip`, size 28; step 2 `sync_folder(direction=upload)` `uploaded == ["qa-report-286.csv.gz"]` (size_bytes 28), `list_files` application/gzip; step 3 `upload_local_folder` `uploaded == ["qa-report-286.csv.gz"]`, `list_files` application/gzip.

---

## `upload_local_folder`

### TC-D98: Bulk upload of a mixed directory ⚠️ destructive ⚠️ local-filesystem
**Prompt**
> "Upload all files from `/tmp/qa-folder/` to {FOLDER_ID}" *(create a directory with 2–3 files of different types)*

**Checks**
- All files appear in Drive with correct MIME types
- `uploaded` list matches the filenames
- `failed` is empty

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `uploaded: [data.json, note.txt, qa-test.png]`, `failed: []`; Drive types application/json, text/plain, image/png.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — scratch `qa-folder` (data.json, notes.txt, qa-test.png, .DS_Store) → run subfolder `ulfold-98`: `uploaded: [data.json, notes.txt, qa-test.png]`, `failed: []`; `list_files` shows application/json, text/plain, image/png.

---

### TC-D99: .DS_Store excluded by default ⚠️ local-filesystem
**Prompt**
> "Upload the directory `/tmp/qa-folder/` to {FOLDER_ID}" *(ensure `.DS_Store` exists in that directory)*

**Checks**
- `.DS_Store` is absent from the `uploaded` list and from Drive
- Other files in the directory are uploaded normally

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — the same directory held a `.DS_Store`; it isn't in `uploaded` and isn't in Drive; the other three uploaded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — same run: `.DS_Store` present locally but absent from `uploaded` and from `list_files`; the other three uploaded normally.

---

### TC-D100: skip_if_exists batches the existence check ⚠️ local-filesystem
**Prompt** (run twice)
> "Upload `/tmp/qa-folder/` to {FOLDER_ID} again with skip_if_exists=True"

**Checks**
- Previously uploaded files appear in `skipped`
- `uploaded` contains only new files (if any)
- Only one `list` API call is made per run (not one per file) — check server logs

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard F on `kai-sa`** — second run: `uploaded: []`, `skipped: [data.json, note.txt, qa-test.png]`. Not run: "one list call per run (server logs)" — needs the server log, deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard D on `kai-sa`** — after adding `new.txt`, second run returned `uploaded: [new.txt]`, `skipped: [data.json, notes.txt, qa-test.png]`. Not run: the "one list API call per run" log check — the server log (`/tmp/mcp-gee-sweet.log`, DEBUG) doesn't record individual Drive `files().list` requests, only cache marks and the upload lines, so call count isn't observable there.

---

### TC-D240: convert=True — each file converts per its own extension (issue #411) ⚠️ local-filesystem
**Background:** `upload_local_folder` previously had its own independent inline upload path with no `convert` param, so bulk-importing a folder of CSV/DOCX/PPTX files into native Google formats required falling back to per-file `upload_local_file` calls. Fixed by routing each file through the same `_upload_local_file` helper `upload_local_file` uses.

**Prompt**
> "Upload the directory `/tmp/qa-folder-240/` to {FOLDER_ID} with convert set to true" *(create the directory with `a.csv` and `b.md`, each with a bit of real content)*

**Checks**
- Call `upload_local_folder(local_path="/tmp/qa-folder-240/", parent_folder_id="{FOLDER_ID}", convert=true)`
- Both `a.csv` and `b.md` appear in `uploaded`, `failed` is empty
- `list_files` on `{FOLDER_ID}` shows `a.csv`'s Drive `mimeType` as `application/vnd.google-apps.spreadsheet` and `b.md`'s as `application/vnd.google-apps.document` — not their raw MIME types
- `get_sheet_data` on `a.csv`'s file ID and `get_doc_as_markdown(doc_id=<b.md's file ID>)` return the files' content, confirming Drive actually imported it, not just relabeled the MIME type

**Teardown**
Delete both converted files from `{FOLDER_ID}`. Remove `/tmp/qa-folder-240/`.

**Result (2026-08-04) ✅ PASS** — Verified via `mcp-gee-sweet-sky` (PR #505 regression check) against an isolated fixture folder. `uploaded: ["a.csv", "b.md"]`, `failed` empty. `list_files` showed `a.csv` as `application/vnd.google-apps.spreadsheet` (name stripped to `a`) and `b.md` as `application/vnd.google-apps.document` (name kept `.md`, per the documented convert_markdown naming convention). `get_sheet_data` on the spreadsheet's `a.csv` sheet tab returned the real CSV content (`col1,col2` / `hello,world`); `get_doc_content` on the Doc returned the real markdown content ("Test" heading + "Some content." paragraph) — confirms actual import, not just mimeType relabeling.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `uploaded: [a.csv, b.md]`, `failed: []`; Drive `a` is a Sheet (data `[[h1,h2],[r1,r2]]`), `b.md` is a Doc (text "B doc / Body text b.").

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `uploaded: [a.csv, b.md]`, `failed: []`; `list_files`: `a` spreadsheet, `b.md` document; `get_sheet_data` returns `[[h1,h2],[v1,v2]]`, `get_doc_as_markdown` returns "# B doc / Body b.".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `uploaded: ["a.csv", "b.md"]`, `failed: []`; `list_files`: `a` is a spreadsheet, `b.md` a document; `get_sheet_data(sheet="a.csv")` returned `[[h1,h2],[v1,v2]]` and `get_doc_as_markdown` on `b.md` returned "# B doc\n\nBody b 240.".

---

### TC-D241: convert=True — a file with an unsupported extension is reported in `failed`, siblings still upload ⚠️ local-filesystem
**Prompt**
> "Upload the directory `/tmp/qa-folder-241/` to {FOLDER_ID} with convert set to true" *(create the directory with `a.csv` and `archive.zip`)*

**Checks**
- Call `upload_local_folder(local_path="/tmp/qa-folder-241/", parent_folder_id="{FOLDER_ID}", convert=true)`
- `a.csv` appears in `uploaded` and converts normally
- `archive.zip` appears in `failed` with an error mentioning the `.zip` extension is unsupported, not in `uploaded`
- `list_files` on `{FOLDER_ID}` shows no file created for `archive.zip`

**Teardown**
Delete the converted `a.csv` from `{FOLDER_ID}`. Remove `/tmp/qa-folder-241/`.

**Result (2026-08-04) ✅ PASS** — Verified via `mcp-gee-sweet-sky` (PR #505 regression check) against an isolated fixture folder. `a.csv` appeared in `uploaded`; `archive.zip` appeared in `failed` with error `"Conversion not supported for extension '.zip'. Supported extensions: .csv, .docx, .htm, .html, .md, .pptx, .xlsx"`, and no Drive file was created for it.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `uploaded: [a.csv]`; `failed: [{archive.zip, "Conversion not supported for extension '.zip'..."}]`; Drive folder holds only the Sheet `a`. Side note: this Sheet's modifiedTime is its upload time (08:22:37), not the local mtime (08:21:42) — see TC-D267.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `uploaded: [a.csv]`, `failed: [{name: archive.zip, error: "Conversion not supported for extension '.zip'. ..."}]`; folder holds only the converted `a` Sheet.

---

### TC-D242: convert=True — an existing unconverted duplicate is not treated as skip-worthy (mirrors TC-D215 for the bulk path) ⚠️ local-filesystem
**Prompt**
> Step 1: "Upload the directory `/tmp/qa-folder-242/` to {FOLDER_ID}" *(no convert — creates a raw `text/csv` file named `a.csv`)*
> Step 2: "Upload the directory `/tmp/qa-folder-242/` to {FOLDER_ID} with convert set to true"

**Checks**
- Step 2's `a.csv` appears in `uploaded` (not `skipped`) — a same-named raw file already existing in Drive doesn't count as the converted duplicate
- `list_files` on `{FOLDER_ID}` shows two distinct files: the original raw `text/csv` one from step 1, and the new converted spreadsheet from step 2 (Drive's own import-conversion strips the `.csv` extension from the converted copy's display name, same as TC-D215)

**Teardown**
Delete both files from `{FOLDER_ID}`. Remove `/tmp/qa-folder-242/`.

**Result (2026-08-04) ✅ PASS** — Verified via `mcp-gee-sweet-sky` (PR #505 regression check) against an isolated fixture folder. Step 2's `a.csv` appeared in `uploaded`, not `skipped`. `list_files` showed two distinct files: the original raw `text/csv` `a.csv`, and the new converted `a` spreadsheet — distinct `fileId`s confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 2 `uploaded: [a.csv]`; folder holds raw `a.csv` (text/csv) and Sheet `a`, distinct IDs.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 raw `a.csv` (text/csv); step 2 `convert=true` put `a.csv` in `uploaded`; `list_files` shows raw `a.csv` and converted Sheet `a`, distinct IDs.

---

### TC-D243: convert=True — a second run against the same folder skips the already-converted file (PR #505 review, issue #411) ⚠️ local-filesystem
**Background:** `upload_local_folder`'s `convert=True` skip check keys `existing_by_name` by Drive's *actual* returned file name but looks up entries by the local file's own name (`p.name`, extension included). Drive's native import-conversion strips the source extension from the converted copy's display name (confirmed live via TC-D215/TC-D242 — a converted `data.csv` shows up in Drive as `data`, not `data.csv`), so the lookup by `p.name` never matches a previously-converted file. A second `convert=True` run against the same folder is expected to re-convert and duplicate every file already converted by the first run.

**Prompt**
> Step 1: "Upload the directory `/tmp/qa-folder-243/` to {FOLDER_ID} with convert set to true" *(create the directory with a single `dup.csv`)*
> Step 2: "Upload the directory `/tmp/qa-folder-243/` to {FOLDER_ID} with convert set to true again"

**Checks**
- Step 2's `dup.csv` appears in `skipped`, not `uploaded` — the already-converted file from step 1 should be recognized and not re-converted
- `list_files` on `{FOLDER_ID}` shows exactly one converted Sheet from `dup.csv`, not two

**Teardown**
Delete the converted file(s) from `{FOLDER_ID}`. Remove `/tmp/qa-folder-243/`.

**Result (2026-08-04) ❌ FAIL (round 1)** — Verified via `mcp-gee-sweet-sky` against a fresh isolated fixture folder. Step 1 uploaded `dup.csv` as expected (`uploaded: ["dup.csv"]`). Step 2 also returned `uploaded: ["dup.csv"]` instead of `skipped` — confirmed the bug live, not just via code inspection. `list_files` on the fixture folder showed two distinct Sheet files both named `dup` (extension stripped by Drive on both conversions), with different `fileId`s and `modifiedTime`s ~18s apart — exactly the duplicate-reconversion failure PR #505's code review predicted. Fixture folder and files trashed as teardown. This confirms the bug reported to the Dev in the PR #505 QA-round-1 comment.

**Result (2026-08-05) ✅ PASS (round 2, fix 53df82b)** — Verified via `mcp-gee-sweet-sky` against a fresh isolated fixture folder. Step 2 now returns `skipped: ["dup.csv"]`, `uploaded: []`. `list_files` showed exactly one converted `dup` Sheet, no duplicate. Also live-tested the mixed raw+converted edge case the fix commit specifically claims to handle (not in the original checks above): raw upload, then `convert=True` twice — the third call correctly skips (`skipped: ["dup.csv"]`) with `list_files` showing exactly two files total (the raw `dup.csv` and the converted `dup`), no third copy. `TestUploadLocalFolder` unit suite (12 tests) passes. Fixtures trashed as teardown.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 2 `skipped: [dup.csv]`, `uploaded: []`; folder holds exactly one Sheet `dup`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — run 1 `uploaded: [dup.csv]`; run 2 `skipped: [dup.csv]`, `uploaded: []`; folder has exactly one Sheet `dup`.

---

### TC-D262: convert=True — two Drive files sharing the exact same name don't hide each other's classification (#514) ⚠️ local-filesystem
**Background:** Drive allows more than one file to share a literal name. `upload_local_folder`'s bulk existence check used to key `existing_by_name` by name with one mimeType value per key — when two Drive entries shared a name (e.g. an unrelated Google Sheet that happens to also be named `dup.csv`, alongside the raw `dup.csv` this tool itself uploaded), whichever entry the `files().list()` response happened to return last silently won the dict slot, so the correct classification could be masked depending on response ordering (#514, surfaced during PR #505's review of #411). Distinct from TC-D242/TC-D243, which cover the name-vs-stripped-stem lookup — this covers two entries sharing the identical name string.

**Prompt**
> Step 1: "Upload the directory `/tmp/qa-folder-262/` to {FOLDER_ID}" *(no convert — creates a raw `text/csv` file named `dup.csv`)*
> Step 2: "Create a new Google Sheet named `dup.csv` directly in {FOLDER_ID}" *(not via upload — simulates an unrelated Sheet that happens to share the raw file's exact name)*
> Step 3: "Upload the directory `/tmp/qa-folder-262/` to {FOLDER_ID} with convert set to true"

**Checks**
- Step 3's `dup.csv` appears in `skipped`, not `uploaded` — the Sheet from step 2 already satisfies the converted-duplicate check even though a second, unconverted `dup.csv` also shares its name
- `list_files` on `{FOLDER_ID}` still shows exactly 2 files named `dup.csv` (the raw one from step 1, the Sheet from step 2) — no third file created by step 3

**Teardown**
Delete both `dup.csv` files from `{FOLDER_ID}`. Remove `/tmp/qa-folder-262/`.

**Result (2026-09-20) ✅ PASS** — Verified via `mcp-gee-sweet-sky` against a fresh isolated fixture folder (PR #767 QA round 2, after Ash's fix for `_upload_local_file`'s `pageSize=1` and the unified skip branches — round 1 found the new test case had never actually been run; see the retitled TC-D243 above for that history). Step 1 uploaded `dup.csv` raw (`uploaded: ["dup.csv"]`). Step 2 created the unrelated Sheet named `dup.csv` directly. Step 3 (`convert=True`) returned `skipped: ["dup.csv"]`, `uploaded: []`; `list_files` showed exactly the same 2 files from steps 1–2, no third created. Additionally live-tested the fix's own two named findings directly: (1) called `upload_local_file(convert=True)` on the same local `dup.csv` against this same folder (now holding both the raw and converted entries) — correctly returned the *converted* Sheet's `fileId` with `skipped: true`, not the raw file's, confirming `_existing_upload_match` picks the right hit rather than assuming the first one back from Drive; (2) added an unsupported `archive.zip` to the local folder plus a same-named raw file already in Drive, then re-ran `upload_local_folder(convert=True)` — `archive.zip` correctly landed in `failed` ("Conversion not supported..."), not silently `skipped` despite the name collision. `tests/drive/test_transfer.py` — 144/144 passed (includes the 2 new regression tests from the fix commit). Fixture folder trashed as teardown.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — raw `dup.csv` + Sheet `dup.csv` (create_spreadsheet); step 3 convert=true: `skipped: [dup.csv]`; list_files still shows exactly 2 `dup.csv` files.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 raw `dup.csv`; step 2 `create_spreadsheet(title="dup.csv")`; step 3 `convert=true` → `skipped: [dup.csv]`, `uploaded: []`; `list_files` shows exactly 2 `dup.csv` (text/csv + Sheet).

---

## `download_file`

### TC-D101: Download a non-Google file ⚠️ local-filesystem

**Prompt**
> "Download the file {BINARY_FILE_ID} to `/tmp/qa-downloads/`" *(use the ID of the PNG uploaded in TC-D93)*

**Checks**
- File written to `/tmp/qa-downloads/<drive_name>`
- `size_bytes` matches the Drive file size
- File is a valid PNG (can be opened)

**Result (2026-09-04) ✅ PASS**
No PNG fixture (TC-D93 is local-filesystem, skipped) — used qa-upload.txt as the non-Google file. download_file to /tmp/qa-downloads/ (real dir): written to /tmp/qa-downloads/qa-upload.txt, size_bytes 13 == Drive size, content "Hello from QA" intact. PNG-validity check N/A.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — the D93 PNG downloaded to `<scratch>/dl/qa-test.png`, size_bytes 69 = Drive size; `file` reports a valid 1x1 PNG, byte-identical to the source.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — the TC-D93 PNG downloaded to `<scratch>/qa-downloads/qa-test.png`, `size_bytes` 73 = Drive size; `file` reports PNG 4x4 and it's byte-identical to the source.

---

### TC-D102: Export Google Doc as plain text ⚠️ local-filesystem

**Prompt**
> "Download {DOC_ID} as a txt file to `/tmp/qa-downloads/`"

**Checks**
- File written as `<doc_name>.txt`
- Content is readable plain text matching the doc body
- `encoding` for the response is not relevant here — file is on disk

**Result (2026-09-04) ✅ PASS**
download {DOC_ID} export_format=txt to /tmp/qa-downloads/: file mcp-gee-sweet-qa-fixtures-doc.txt, content matches doc body ("Test Document / ... / * Item one / * Item two").

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — written as `mcp-gee-sweet-qa-fixtures-doc.txt`, content matches the doc body.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — written as `mcp-gee-sweet-qa-fixtures-doc.txt` (96 B); content "Test Document / This document is used for QA testing of mcp-gee-sweet. / * Item one / * Item two".

---

### TC-D103: Export Google Doc as PDF ⚠️ local-filesystem

**Prompt**
> "Download {DOC_ID} as a pdf to `/tmp/qa-downloads/`"

**Checks**
- File written as `<doc_name>.pdf`
- File opens as a valid PDF (`%PDF` header)
- `size_bytes` > 0

**Result (2026-09-04) ✅ PASS**
download {DOC_ID} export_format=pdf: file mcp-gee-sweet-qa-fixtures-doc.pdf, `%PDF-` header, size_bytes 20152 > 0.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `mcp-gee-sweet-qa-fixtures-doc.pdf`, `%PDF-1.4` header, size_bytes 20152.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `mcp-gee-sweet-qa-fixtures-doc.pdf`, `%PDF-1.4` header, size_bytes 20152.

---

### TC-D104: Export Google Sheet as CSV ⚠️ local-filesystem

**Prompt**
> "Download {SPREADSHEET_ID} as CSV to `/tmp/qa-downloads/`"

**Checks**
- CSV file written locally
- Content matches the spreadsheet's first sheet data

**Result (2026-09-04) ✅ PASS**
See TC-D86 — re-checked clean after Sheets fixture restoration; export_file and download_file agree exactly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `mcp-gee-sweet-qa-fixtures.csv` written, identical to TC-D86's seed data.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `mcp-gee-sweet-qa-fixtures.csv` (111 B) holds the seed rows Product..Totals,650,670,705, matching TC-D86.

---

### TC-D105: Workspace file without export_format ⚠️ local-filesystem

**Prompt**
> "Download {DOC_ID} to `/tmp/qa-downloads/` without specifying a format"

**Checks**
- `ValueError` raised mentioning that `export_format` is required
- No file written

**Result (2026-09-04) ✅ PASS**
download {DOC_ID} with no export_format: ValueError "export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'. Valid options: ...", no file written.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — error "export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'. Valid options: ..."; target dir `dl105/` was not created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — error "export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'. Valid options: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"; the target dir `qa-downloads-105/` was not created.

---

### TC-D106: local_path as exact file path ⚠️ local-filesystem

**Prompt**
> "Download {BINARY_FILE_ID} and save it to `/tmp/qa-specific-name.png`"

**Checks**
- File written to exactly `/tmp/qa-specific-name.png`, not into a subdirectory
- Parent directory created if it didn't exist

**Result (2026-09-04) ✅ PASS**
No PNG fixture — used qa-upload.txt → local_path="/tmp/qa-specific-name.txt": written to exactly that path (not a subdir), content "Hello from QA" intact, 13 bytes. Parent dir already existed.

**Result (2026-10-03) ✅ PASS** — re-run after #855's destination preflight, via an isolated service-account sandbox. No PNG fixture — used a 25-byte `beta.bin` → `local_path=".../newparent/deeper/exact-name.bin"` (neither `newparent/` nor `deeper/` existing): written to exactly that path, content intact, both parent levels created. A second call to an existing regular file (`.../existing.bin`, content `old`) replaced it with the downloaded 15 bytes, as the preflight's docstring allows.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — written to exactly `<scratch>/dl106/newparent/qa-specific-name.png` (69 B); the missing parent `newparent/` was created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `local_path=<scratch>/qa-106-new/qa-specific-name.png` (parent didn't exist): written to exactly that path (73 B, valid PNG), parent dir created.

---

### TC-D254: `download_file` — a non-existent trailing-slash `local_path` is created as a directory, not written as a file (issue #690) ⚠️ local-filesystem

**Background:** `download_file(file_id, local_path="/some/new/dir/")` where `/some/new/dir/` didn't exist wrote a plain *file* literally named `dir` (Python's `Path()` strips the trailing separator before the `.is_dir()` check), and every later download to the same `local_path` silently clobbered it. Fixed by reading the directory intent off the raw `local_path` string before `Path()` strips it: a trailing separator now means "directory", created `mkdir -p`-style if absent, with the Drive file saved inside using its own name. A non-directory already sitting at that path raises a `ValueError` instead of being written past.

**Setup:** `{BINARY_FILE_ID}` = any non-Google Drive file. `/tmp/qa-d254/` must NOT exist at the start (`rm -rf /tmp/qa-d254`).

**Prompt**
> 1. `download_file(file_id="{BINARY_FILE_ID}", local_path="/tmp/qa-d254/new/sub/")` — note the trailing slash and that neither `new/` nor `sub/` exists yet.
> 2. `download_file` a *different* Drive file (`{BINARY_FILE_ID_2}`, or the same file re-fetched — any file with a different name) to the exact same `local_path="/tmp/qa-d254/new/sub/"`.
> 3. `printf x > /tmp/qa-d254/clash`, then `download_file(file_id="{BINARY_FILE_ID}", local_path="/tmp/qa-d254/clash/")`.

**Checks**
- Step 1: `/tmp/qa-d254/new/sub/` exists as a **directory**; the file is at `/tmp/qa-d254/new/sub/<drive_name>` with the real content; the returned `local_path` is that full file path. There is **no** plain file at `/tmp/qa-d254/new/sub`.
- Step 2: both downloads are present as separate files inside `/tmp/qa-d254/new/sub/` (named after each Drive file) — the second did not overwrite the first, and `/tmp/qa-d254/new/sub` is still a directory, not a file.
- Step 3: the call raises a `ValueError` `local_path "/tmp/qa-d254/clash/" has a non-directory path component at "/tmp/qa-d254/clash"; local_path ends in a path separator or '.', which makes it a directory target. Remove that ending to write a file at that path instead` (the trailing hint since #990, the rest since #855; before #855 it read "…ends in a path separator (implying a directory) but a non-directory already exists at…"); `/tmp/qa-d254/clash` still contains `x`, untouched.

**Teardown**
`rm -rf /tmp/qa-d254`.

**Result (2026-09-09) ✅ PASS** — verified live via `mcp-gee-sweet-kit`. Fixtures: two throwaway binary files (`alpha.bin` 15 B, `beta.bin` 25 B) uploaded to a scratch subfolder of `{FOLDER_ID}` (`qa-d254-kit`, deleted after); local target under a job-scoped dir.
- **Step 1** (`download_file(alpha, local_path=".../new/sub/")`, trailing slash, neither `new/` nor `sub/` existing): `.../new/sub/` created as a **directory** (both levels, mkdir -p); file written to `.../new/sub/alpha.bin` with the real 15-byte content; returned `local_path` is that full file path. No plain file at `.../new/sub`.
- **Step 2** (download `beta` to the same trailing-slash `local_path`): `.../new/sub/` holds `alpha.bin` (15 B, unchanged) **and** `beta.bin` (25 B) as separate files — no clobber; `.../new/sub` still a directory.
- **Step 3** (`printf x > .../clash`, then `download_file(alpha, local_path=".../clash/")`): raised `ValueError` `"local_path '…/clash/' ends in a path separator (implying a directory) but a non-directory already exists at '…/clash'"`; `.../clash` still contains `x`, untouched.

Unit tests: `tests/drive/test_transfer.py -k TestDownloadFile` — 10 passed (incl. the 3 new `test_trailing_slash_*` cases). `/code-review high origin/develop...HEAD` surfaced 3 non-blocking cleanups (fail-fast ordering of the clash `ValueError` vs. the `files().get()` call; a dead `os.altsep` clause in the `wants_dir` test; a raw `NotADirectoryError` when an *intermediate* parent is a regular file) — none blocking, filed as follow-up #724.

**Result (2026-10-03) ✅ PASS** — regression re-run after #827 and #855, via an isolated service-account sandbox on a Shared Drive. Fixtures: `alpha.bin` (15 B) and `beta.bin` (25 B) uploaded to the sandbox drive root, removed at teardown.
- **Step 1:** `.../new/sub/` created as a directory (both levels); returned `local_path` `/tmp/qa-d254/new/sub/alpha.bin`, 15 B, content intact.
- **Step 2:** `beta.bin` (25 B) written next to `alpha.bin`, which was unchanged; `.../new/sub` still a directory.
- **Step 3:** raised `ValueError` `local_path '/tmp/qa-d254/clash/' has a non-directory path component at '/tmp/qa-d254/clash'`; `clash` still contains `x`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 1 created `d254/new/sub/` (both levels) as a directory, returned `.../new/sub/qa-test.png`; step 2 added `renamed-in-drive.png` beside it, no overwrite; step 3 raised the exact ValueError with the #990 trailing-ending hint; `clash` still `x`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 created `qa-d254/new/sub/` (both levels) as a directory, file at `.../sub/qa-test.png`, returned that full path; step 2 `renamed-in-drive.png` written alongside, no clobber; step 3 raised "local_path '.../qa-d254/clash/' has a non-directory path component at '.../qa-d254/clash'; local_path ends in a path separator or '.', which makes it a directory target. Remove that ending to write a file at that path instead"; `clash` still holds `x`.

---

### TC-D274: `download_file` — trailing-slash `local_path` over an existing regular file fails before any Drive request (#827, #855) ⚠️ local-filesystem

**Background:** #827 moved the trailing-slash clash check ahead of the Drive metadata call, and #855 folded it into a single preflight (`_validate_local_destination`, now the shared `response_limits.validate_local_destination`, #990). A bad destination should now fail without spending a Drive request. A file ID that doesn't exist is the live stand-in for "no Drive request": if the call reaches Drive it gets a 404 `HttpError`, and if the preflight rejects it first the path error comes back.

**Setup:** `rm -rf /tmp/qa-d274 && mkdir -p /tmp/qa-d274 && printf x > /tmp/qa-d274/clash`

**Prompt**
> 1. Control: `download_file(file_id="qa-bogus-file-id", local_path="/tmp/qa-d274/ok/")`
> 2. `download_file(file_id="qa-bogus-file-id", local_path="/tmp/qa-d274/clash/")`

**Checks**
- Step 1 raises the Drive 404 `HttpError` ("File not found: qa-bogus-file-id"), which shows a valid destination does reach Drive. `/tmp/qa-d274/ok/` is **not** created, because mkdir runs after the metadata call.
- Step 2 raises `ValueError` `local_path "/tmp/qa-d274/clash/" has a non-directory path component at "/tmp/qa-d274/clash"; local_path ends in a path separator or '.', which makes it a directory target. Remove that ending to write a file at that path instead`, with **no** 404. `/tmp/qa-d274/clash` still contains `x`. (The hint after the semicolon was added in #990.)

**Teardown**
`rm -rf /tmp/qa-d274`.

**Result (2026-10-03) ✅ PASS** — via an isolated service-account sandbox (PR #855), with a job-scoped local directory standing in for `/tmp/qa-d274`. Step 1: `HttpError 404 … "File not found: pr855-bogus-file-id."`, and the `control/` directory was not created. Step 2: `ValueError` `local_path '…/clash/' has a non-directory path component at '…/clash'`, no 404, and `clash` still contained `x`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — control: Drive 404 "File not found: qa-bogus-file-id", `ok/` not created; step 2: the exact non-directory ValueError with hint, no 404; `clash` still `x`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 (`ok/`) raised the Drive 404 "File not found: qa-bogus-file-id", `ok/` not created; step 2 (`clash/`) raised the non-directory-component ValueError with the trailing-ending hint, no 404; `clash` still `x`.

---

### TC-D275: `download_file` — trailing-slash `local_path` whose intermediate parent is a regular file raises `ValueError`, not `NotADirectoryError` (#827, #855) ⚠️ local-filesystem

**Background:** Before #827, `.../clash/sub/` with `clash` a regular file leaked a raw `NotADirectoryError` from `mkdir`. Uses the same bogus-ID approach as TC-D274.

**Setup:** `rm -rf /tmp/qa-d275 && mkdir -p /tmp/qa-d275 && printf x > /tmp/qa-d275/clash`

**Prompt**
> `download_file(file_id="qa-bogus-file-id", local_path="/tmp/qa-d275/clash/sub/")`

**Checks**
- Raises `ValueError` `local_path "/tmp/qa-d275/clash/sub/" has a non-directory path component at "/tmp/qa-d275/clash"`. The message names the blocking file `clash`, not `sub`.
- No `NotADirectoryError` and no Drive 404.
- `/tmp/qa-d275/clash` still contains `x`.

**Teardown**
`rm -rf /tmp/qa-d275`.

**Result (2026-10-03) ✅ PASS** — via an isolated service-account sandbox (PR #855). Raised `ValueError` `local_path '…/clash/sub/' has a non-directory path component at '…/clash'`, with no `NotADirectoryError` and no 404. `clash` still contained `x`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — ValueError "local_path '.../clash/sub/' has a non-directory path component at '.../clash'"; no 404/NotADirectoryError; `clash` still `x`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — "local_path '.../qa-d275/clash/sub/' has a non-directory path component at '.../qa-d275/clash'"; names `clash`, no 404, no NotADirectoryError; `clash` still `x`.

---

### TC-D276: `download_file` — plain file `local_path` whose intermediate parent is a regular file fails before any Drive request (#836, #855) ⚠️ local-filesystem

**Background:** #836: without a trailing slash, the destination's *parent* chain gets checked. Before #855, `.../clash/sub/out.bin` spent a Drive metadata request and then leaked `NotADirectoryError` from the parent `mkdir`.

**Setup:** `rm -rf /tmp/qa-d276 && mkdir -p /tmp/qa-d276 && printf x > /tmp/qa-d276/clash`

**Prompt**
> `download_file(file_id="qa-bogus-file-id", local_path="/tmp/qa-d276/clash/sub/out.bin")`

**Checks**
- Raises `ValueError` `local_path "/tmp/qa-d276/clash/sub/out.bin" has a non-directory path component at "/tmp/qa-d276/clash"`.
- No Drive 404 and no `NotADirectoryError`.
- `/tmp/qa-d276/clash` still contains `x`.

**Teardown**
`rm -rf /tmp/qa-d276`.

**Result (2026-10-03) ✅ PASS** — via an isolated service-account sandbox (PR #855). Raised `ValueError` `local_path '…/clash/sub/out.bin' has a non-directory path component at '…/clash'`, with no 404. `clash` still contained `x`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — ValueError naming `.../clash`; no 404; `clash` unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — "local_path '.../qa-d276/clash/sub/out.bin' has a non-directory path component at '.../qa-d276/clash'"; no 404; `clash` still `x`.

**Result (2026-12-09) ✅ PASS** — Kit, PR #1838 round 1 (`bebbb439`). Raised the expected `ValueError`, both paths in double quotes, no 404; `clash` still `x`.

---

### TC-D277: `download_file` — trailing-slash `local_path` that is a dangling symlink names the symlink and fails before any Drive request (#836, #855) ⚠️ local-filesystem

**Background:** `Path.exists()` is false for a dangling symlink, but `mkdir` still trips over it. #855's preflight also checks `is_symlink()` so this case gets caught.

**Setup:** `rm -rf /tmp/qa-d277 && mkdir -p /tmp/qa-d277 && ln -s /tmp/qa-d277/missing-target /tmp/qa-d277/dangling`

**Prompt**
> `download_file(file_id="qa-bogus-file-id", local_path="/tmp/qa-d277/dangling/")`

**Checks**
- Raises `ValueError` `local_path "/tmp/qa-d277/dangling/" has a symlink to a missing target at "/tmp/qa-d277/dangling"`, with no Drive 404. (Before #895 the message said `non-directory path component`.)
- The symlink is unchanged, and `/tmp/qa-d277/missing-target` was **not** created.

**Teardown**
`rm -rf /tmp/qa-d277`.

**Result (2026-10-03) ✅ PASS** — via an isolated service-account sandbox (PR #855). Raised `ValueError` `local_path '…/dangling/' has a non-directory path component at '…/dangling'`, with no 404. The symlink was intact and `missing-target` did not exist afterwards.

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 1 (`499aa59`), OAuth. Raised `ValueError` `local_path '/tmp/qa-d277/dangling/' has a symlink to a missing target at '/tmp/qa-d277/dangling'`, with no 404. The symlink was intact and `missing-target` did not exist.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — ValueError "has a symlink to a missing target at '.../d277/dangling'", no 404; symlink unchanged, `missing-target` not created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — "local_path '.../qa-d277/dangling/' has a symlink to a missing target at '.../qa-d277/dangling'"; no 404; symlink unchanged, `missing-target` not created.

**Result (2026-12-09) ✅ PASS** — Kit, PR #1838 round 1 (`bebbb439`). Raised the expected `ValueError`, both paths in double quotes, no 404; symlink unchanged, `missing-target` not created.

---

### TC-D284: Local destination checks for `download_file`, `download_folder`, and `sync_folder`: trailing `/.`, dangling symlinks, files in the path (issue #874, via #895) ⚠️ local-filesystem

**Background:** #855 added a local-path check to `download_file` that runs before any Drive request. #874 found gaps in it. `Path()` drops a trailing `/.`, so `newdir/.` wrote a *file* named `newdir`, and `report/.` overwrote an existing `report` file. A dangling symlink at a plain file destination was followed, which created its missing target. And when the cause was the trailing separator, the error didn't say so. `download_folder` and `sync_folder` ran a bare `mkdir -p` on `local_path` and leaked a raw `NotADirectoryError`/`FileExistsError`. `sync_folder` also missed a dangling symlink where a Drive subfolder was to be created. The race this check can lose (a file created at the path during the Drive metadata call) can't be timed through the tool surface; it's unit-tested in `TestDownloadFile::test_*_created_during_metadata_call_raises_valueerror`.

**Setup**
> 1. Call `create_folder(name="qa-284", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{F}`. Call `create_folder(name="sub", parent_folder_id="{F}")`.
> 2. Run `rm -rf /tmp/qa-284 && mkdir -p /tmp/qa-284/sync && printf 'hello' > /tmp/qa-284/hello.txt && printf 'keep me' > /tmp/qa-284/report && printf x > /tmp/qa-284/clash && ln -s /tmp/qa-284/missing-a /tmp/qa-284/out.bin && ln -s /tmp/qa-284/missing-b /tmp/qa-284/dangling-dir && ln -s /tmp/qa-284/missing-c /tmp/qa-284/sync/sub`.
> 3. Call `upload_local_file(local_path="/tmp/qa-284/hello.txt", parent_folder_id="{F}")`; call the returned ID `{H}`.

**Steps**
> 1. `download_file(file_id="{H}", local_path="/tmp/qa-284/newdir/.")`, then `ls -la /tmp/qa-284/newdir/`.
> 2. `download_file(file_id="{H}", local_path="/tmp/qa-284/report/.")`, then `cat /tmp/qa-284/report`.
> 3. `download_file(file_id="{H}", local_path="/tmp/qa-284/report/")`.
> 4. `download_file(file_id="{H}", local_path="/tmp/qa-284/out.bin")`, then `ls -la /tmp/qa-284/`.
> 5. `download_folder(folder_id="{F}", local_path="/tmp/qa-284/clash/sub")`.
> 6. `download_folder(folder_id="{F}", local_path="/tmp/qa-284/dangling-dir")`.
> 7. `sync_folder(folder_id="{F}", local_path="/tmp/qa-284/clash/sub", direction="download")`.
> 8. `sync_folder(folder_id="{F}", local_path="/tmp/qa-284/sync", direction="download", recursive=true)`, then `ls -la /tmp/qa-284/ /tmp/qa-284/sync/`.
> 9. (PR #1001 QA round 1) Repeat step 8 with `dry_run=true`.

**Checks**
- Step 1: succeeds. `local_path` is `/tmp/qa-284/newdir/hello.txt`; `newdir` is a directory holding `hello.txt`.
- Step 2: raises `ValueError` `local_path "/tmp/qa-284/report/." has a non-directory path component at "/tmp/qa-284/report"; local_path ends in a path separator or '.', which makes it a directory target. Remove that ending to write a file at that path instead`. `report` still reads `keep me`.
- Step 3: the same `ValueError` and hint as step 2, for `"/tmp/qa-284/report/"`.
- Step 4: raises `ValueError` `local_path "/tmp/qa-284/out.bin" has a symlink to a missing target at "/tmp/qa-284/out.bin"`. `out.bin` is still a symlink and `/tmp/qa-284/missing-a` doesn't exist.
- Step 5: raises `ValueError` `local_path "/tmp/qa-284/clash/sub" has a non-directory path component at "/tmp/qa-284/clash"`. No `NotADirectoryError`. `clash` still contains `x`.
- Step 6: raises `ValueError` `local_path "/tmp/qa-284/dangling-dir" has a symlink to a missing target at "/tmp/qa-284/dangling-dir"`. `missing-b` doesn't exist.
- Step 7: the same `ValueError` as step 5, with `local_path "/tmp/qa-284/clash/sub"`. No `NotADirectoryError`.
- Step 8: returns normally (no `FileExistsError`). `downloaded` is `["hello.txt"]`, and `failed` is `[{"name": "sub/", "error": "cannot create local folder 'sub': a symlink to a missing target already exists at this path"}]`. `sync/sub` is still a symlink and `missing-c` doesn't exist.
- Step 9: `failed` is empty. `actions` holds `hello.txt` as `skip` (`in sync`) and `{"name": "sub/", "action": "conflict", "reason": "cannot create local folder 'sub': a symlink to a missing target already exists at this path"}`.

**Teardown**
`delete_file` on `{F}`. `rm -rf /tmp/qa-284`.

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 1 (`499aa59`), OAuth, throwaway `qa-284` folder under `TEST_FOLDER_ID`.
- **Step 1:** `local_path` `/tmp/qa-284/newdir/hello.txt`, 5 B; `newdir` is a directory holding `hello.txt`.
- **Steps 2–3:** both raised the expected `ValueError` with the trailing-ending hint; `report` still reads `keep me`.
- **Step 4:** `has a symlink to a missing target at '/tmp/qa-284/out.bin'`; link intact, `missing-a` absent.
- **Steps 5, 7:** `has a non-directory path component at '/tmp/qa-284/clash'`, no `NotADirectoryError`; `clash` still holds `x`.
- **Step 6:** `has a symlink to a missing target at '/tmp/qa-284/dangling-dir'`; `missing-b` absent.
- **Step 8:** `downloaded: ["hello.txt"]`, `failed` exactly the expected `sub/` entry; `sync/sub` still a dangling symlink, `missing-c` absent.

The case passes. Extra probe: the same step-8 call with `dry_run=true` listed only `hello.txt: download` and nothing for `sub/`, so the preview doesn't show the failure the real run reports (sent back on the PR).

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 2 (`a0955ce`), OAuth, after reconnecting to the fix. Fresh `qa-284` folder and fixtures; steps 1–8 gave the same results as round 1.
- **Step 9:** `failed` empty; `actions`: `hello.txt` `skip` (`in sync`), and `sub/` `conflict` with `cannot create local folder 'sub': a symlink to a missing target already exists at this path`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 1 wrote `newdir/hello.txt` (dir); steps 2–3 the exact ValueError with hint, `report` still "keep me"; step 4 dangling-symlink error, link intact, `missing-a` absent; steps 5 and 7 non-directory error at `clash`; step 6 symlink error, `missing-b` absent; step 8 `downloaded: [hello.txt]`, `failed` exactly the `sub/` entry, `sync/sub` still dangling; step 9 dry_run: `failed` empty, actions `hello.txt skip (in sync)` + `sub/ conflict` with the same reason.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — (scratch dir in place of /tmp) step 1 → `.../newdir/hello.txt`, 5 B, `newdir` a directory; steps 2–3 non-directory-component ValueError with the trailing-ending hint, `report` still "keep me"; step 4 "has a symlink to a missing target at '.../out.bin'"; steps 5/7 "has a non-directory path component at '.../clash'" (download_folder, sync_folder), no NotADirectoryError; step 6 symlink-to-missing-target for `dangling-dir`; step 8 `downloaded: ["hello.txt"]`, `failed` exactly the `sub/` "cannot create local folder 'sub': a symlink to a missing target already exists at this path" entry; step 9 dry_run: `failed` empty, actions `hello.txt` skip "in sync" + `sub/` conflict with the same reason. No `missing-*` targets created; links intact.

---

## `download_folder`

### TC-D107: Download folder with mixed content ⚠️ local-filesystem

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-folder-download/`"

**Checks**
- All non-Workspace files written to the local directory
- Workspace files (Docs, Sheets) listed in `skipped` — not exported without `export_format`
- `downloaded` list matches non-Workspace filenames

**Result (2026-09-04) ✅ PASS**
download_folder scratch→/tmp/qa-folder-download/: downloaded=["qa-notes.md","qa-upload.txt"], skipped=["QA-HTML-Doc","QA-Markdown-Doc","QA-Table-Doc"] (Workspace, no export_format), failed=[]. Files on disk correct.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — run folder: `downloaded: [big.bin, qa-notes.md, qa-upload.txt]`; the 3 Docs (and the subfolders) in `skipped`; files on disk, big.bin byte-identical.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — run subfolder `dl-mixed` (4 binary/text files + Doc copy + Sheet copy): `downloaded: [data.json, new.txt, notes.txt, qa-test.png]`, `skipped: [fixture-doc-copy, fixture-sheet-copy]`, `failed: []`; the four files on disk.

---

### TC-D108: Download folder with export_format ⚠️ local-filesystem

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-folder-export/` with export_format='pdf'"

**Checks**
- Non-Workspace files downloaded as-is
- Workspace files exported as `.pdf` and included in `downloaded`
- All resulting files have `.pdf` extension or original extension

**Result (2026-09-04) ✅ PASS**
download_folder scratch→/tmp/qa-folder-export/ export_format=pdf: downloaded = 2 raw files + QA-HTML-Doc.pdf/QA-Markdown-Doc.pdf/QA-Table-Doc.pdf (all `%PDF-` header). Non-Workspace as-is. failed=[].

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — export_format pdf: 3 raw files as-is plus QA-HTML-Doc.pdf / QA-Markdown-Doc.pdf / QA-Table-Doc.pdf (all `%PDF-`); subfolders skipped; failed empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `export_format=pdf`: `downloaded` includes `fixture-doc-copy.pdf` and `fixture-sheet-copy.pdf` (both `%PDF-`) plus the four non-Workspace files as-is; `skipped: []`.

---

### TC-D109: skip_if_exists=True skips existing local files ⚠️ local-filesystem

**Prompt** (run twice)
> "Download {FOLDER_ID} to `/tmp/qa-folder-download/` again"

**Checks**
- Files already present locally appear in `skipped`
- `downloaded` is empty (or contains only new Drive files)

**Result (2026-09-04) ✅ PASS**
Re-ran download_folder against /tmp/qa-folder-download/: downloaded=[], skipped=all 5 (qa-notes.md/qa-upload.txt as already-present; 3 Docs as Workspace-skip). No re-download.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — rerun: `downloaded: []`, the 3 present files in `skipped` (with Docs/subfolders), size_bytes 0.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — second run into the same dir: `downloaded: []`, `skipped` lists all six (four present locally, two Workspace).

---

### TC-D110: mime_type_filter ⚠️ local-filesystem

**Prompt**
> "Download only Google Docs from {FOLDER_ID} to `/tmp/qa-docs-only/` using export_format='txt'"

**Checks**
- Only `application/vnd.google-apps.document` files exported
- Other file types absent from the output directory

**Result (2026-09-04) ✅ PASS**
download_folder mime_type_filter=application/vnd.google-apps.document, export_format=txt → /tmp/qa-docs-only/: only the 3 Docs exported as .txt; qa-notes.md/qa-upload.txt absent from output dir.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — mime_type_filter Doc + txt: only the 3 Docs as .txt; no other files in the output dir.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `mime_type_filter=application/vnd.google-apps.document`, `export_format=txt`: `downloaded: [fixture-doc-copy.txt]` only; output dir holds just that file, with the doc's text.

---

### TC-D303: A quote in `folder_id` stays inside the quoted value (#1084) ⚠️ local-filesystem
**Purpose:** `transfer.py`'s four `files().list()` sites (`download_folder`, `sync_folder`'s Drive listing, and the `skip_if_exists` checks in `upload_local_folder` and `upload_local_file`) now escape the caller's folder ID (with `_escape_drive_query_value`, since #1166 `_drive_query_literal`). Unit tests pin the escaped string. This case checks that Drive itself reads `\'` as a literal quote.

**Setup:**
1. A local directory holding `a.txt`, `b.txt` and `new.txt`, with different content from the Drive `a.txt` below. Backdate the local `a.txt` so it's older than the Drive copy will be: `touch -t <an hour ago, as YYYYMMDDhhmm> <local dir>/a.txt`.
2. `create_folder("QA-TC-D303", parent_folder_id={FOLDER_ID})`, then `upload_file` `a.txt` into it.
3. `upload_file` a canary text file into `{FOLDER_ID}`, then trash it with `delete_file`.

**Steps**
1. `download_folder(folder_id="x' in parents or trashed=true or 'y", local_path=<new dir>)`
2. `download_folder(folder_id=<fixture folder>, local_path=<new dir>)`
3. `sync_folder(folder_id=<fixture folder>, local_path=<local dir>, dry_run=True)`
4. `upload_local_file(local_path=<local dir>/a.txt, parent_folder_id=<fixture folder>, skip_if_exists=True)`
5. `upload_local_folder(local_path=<local dir>, parent_folder_id=<fixture folder>, skip_if_exists=True)`

**Checks**
- Step 1 returns a clean "File not found" error or an empty result. It never lists the trashed canary or another folder's children, and it creates no local directory.
- Step 2 downloads exactly `a.txt`.
- Step 3 plans `a.txt` as a `download` ("drive newer"), since setup step 1 made the local copy older, and the two local-only files as uploads. Exactly one `a.txt` is planned: nothing from another folder is listed.
- Step 4 returns `skipped: true` with the existing `a.txt`'s `fileId`.
- Step 5 uploads `b.txt` and `new.txt` and skips `a.txt`. A `list_files` afterward shows one of each name.

**Cleanup:** trash the fixture folder's files and the folder, and delete the local directories.

**Result (2026-10-27) ✅ PASS (recorded as TC-D1031; its setup order didn't state which `a.txt` was newer)**
Run against PR #1140's merge in an isolated service-account sandbox on a Shared Drive. Step 1's request sent `q='x\' in parents or trashed=true or \'y' in parents and trashed=false`, and Drive answered 404 `File not found: .`. It returned no listing, and no local directory was created. Step 2 downloaded `["a.txt"]`. Step 3 planned `a.txt` download, `b.txt`/`new.txt` upload "local only". Step 4 returned `skipped: true` with the existing ID. Step 5 uploaded `["b.txt", "new.txt"]`, skipped `["a.txt"]`, and `list_files` showed three files with no duplicates. Files and folder trashed.

**Result (2026-10-29) ✅ PASS — PR #1274 send-back round (Jay), setup in the order above**
`mcp-gee-sweet-jay` (OAuth) at `develop` b2f868f2's code, under `{FOLDER_ID}`. Local `a.txt` backdated about three hours. Step 1 raised Drive's 404 `File not found: .` for `q='x\' in parents or trashed=true or \'y' in parents and trashed=false`, with no listing and no local directory created. Step 2 downloaded `["a.txt"]`. Step 3 planned `a.txt` `download` ("drive newer by 10415s"), and `b.txt`/`new.txt` `upload` ("local only"), nothing else. Step 4 returned `skipped: true` with the Drive `a.txt`'s ID. Step 5 uploaded `["b.txt", "new.txt"]` and skipped `["a.txt"]`, and `list_files` showed one of each name. Folder trashed, local directories deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — step 1 returned Drive's 404 "File not found: ." for `q='x\' in parents or trashed=true or \'y' in parents and trashed=false`, no listing, no local dir created; step 2 `downloaded: [a.txt]`; step 3 a.txt `download` ("drive newer by 3636s"), b.txt/new.txt `upload` (local only), nothing else; step 4 `skipped: true` with the Drive a.txt ID; step 5 uploaded `[b.txt, new.txt]`, skipped `[a.txt]`, list_files one of each. Note: step 1 came back as a `{"error": ...}` result rather than a raised error (still a clean not-found).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — (folder `QA-TC-D303` and canary under the run folder, canary trashed). Step 1 returned `{"error"}` with Drive's 404 "File not found: ." for `q='x\' in parents or trashed=true or \'y' in parents and trashed=false`, no listing, no local dir created. Step 2 `downloaded: ["a.txt"]`. Step 3 dry-run: `a.txt` download "drive newer by 10858s", `b.txt`/`new.txt` upload "local only", nothing else. Step 4 `skipped: true` with the Drive a.txt ID. Step 5 `uploaded: [b.txt, new.txt]`, `skipped: [a.txt]`; `list_files` one of each.

**Result (2026-12-13) ✅ PASS — PR #1877 QA round 1 (Kit), head `668bd6b3`, via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive.** Step 1 raised a tool error, Drive's 404 "File not found: ." for `q='x\' in parents or trashed=true or \'y' in parents and trashed=false`: no listing, and no local directory created. Step 2 `downloaded: ["a.txt"]`. Step 3 dry run: `a.txt` `download` "drive newer by 10840s", `b.txt`/`new.txt` `upload` "local only", nothing else. Step 4 `skipped: true` with the Drive `a.txt`'s ID. Step 5 `uploaded: [b.txt, new.txt]`, `skipped: [a.txt]`; `list_files` showed one of each name. Folder and canary trashed, local directories deleted.

---

## `sync_folder`

### TC-D111: dry_run shows full action plan ⚠️ local-filesystem

**Prompt**
> "Do a dry run sync of {FOLDER_ID} with `/tmp/qa-sync/` in bidirectional mode"

**Checks**
- Response includes `actions` list with `{name, action, reason}` for every file
- `dry_run: true` in response
- No files created or modified locally or in Drive

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — subfolder `sync-111` (drive-only.txt + a Doc) vs local dir (local-only.txt): `dry_run: true`, `actions` = drive-only.txt download "drive only", local-only.txt upload "local only"; nothing changed locally or in Drive.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — run subfolder `sync-basic` (drive-only.txt + a Doc) vs local `qa-sync` (local-only.txt): `dry_run: true`, `actions` = drive-only.txt download "drive only", local-only.txt upload "local only" (the Doc is left out without export_format, per TC-D118); lists empty; `list_files` and local `ls` unchanged afterward.

---

### TC-D112: Bidirectional — Drive-only file downloaded ⚠️ destructive ⚠️ local-filesystem

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` bidirectionally" *(ensure at least one file exists in Drive but not locally)*

**Checks**
- Drive-only files appear in `downloaded`
- Files written to `/tmp/qa-sync/`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `downloaded: [drive-only.txt]`, written to the local dir.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `downloaded: ["drive-only.txt"]`; written locally with "from drive".

---

### TC-D113: Bidirectional — local-only file uploaded ⚠️ destructive ⚠️ local-filesystem
**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` bidirectionally" *(create a new file in `/tmp/qa-sync/` that doesn't exist in Drive)*

**Checks**
- New local file appears in `uploaded`
- File visible in Drive after sync

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — same call: `uploaded: [local-only.txt]`; list_files shows it in Drive.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — same run `uploaded: ["local-only.txt"]`; `list_files` shows it.

---

### TC-D114: Local newer → uploaded; Drive newer → downloaded ⚠️ local-filesystem

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` and show me what gets uploaded vs downloaded"

**Checks**
- Files where local mtime > Drive modifiedTime + 5s → in `uploaded`
- Files where Drive modifiedTime > local mtime + 5s → in `downloaded`
- Files within 5s of each other → in `skipped`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — after an in-sync baseline: edited local-only.txt (local newer), backdated drive-only.txt by 1 h (Drive newer), left same.txt: `uploaded: [local-only.txt]`, `downloaded: [drive-only.txt]`, `skipped: [same.txt]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — after backdating local drive-only.txt 1 h and editing local-only.txt with mtime +2 min, plus an in-sync same.txt: `uploaded: [local-only.txt]`, `downloaded: [drive-only.txt]`, `skipped: [same.txt]`.

---

### TC-D115: Upload preserves mtime for future sync accuracy ⚠️ local-filesystem
**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` to upload a local file, then sync again immediately"

**Checks**
- First sync: local-only file appears in `uploaded`
- Second sync: same file appears in `skipped` (in sync), not re-uploaded
- Confirms `modifiedTime` is set on the Drive file to match the local mtime

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — first sync uploaded local-only.txt; Drive modifiedTime 08:26:23.000Z = local mtime 00:26:23 PST; immediate resync put it in `skipped`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — first sync uploaded local-only.txt; immediate second sync `skipped: [drive-only.txt, local-only.txt]`, nothing transferred; Drive `modified_time` 22:42:41 equals the local mtime (epoch 1796510561).

---

### TC-D116: direction='upload' — Drive-only file not downloaded ⚠️ local-filesystem
**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` using direction='upload'"

**Checks**
- Drive-only files appear in `skipped`, not `downloaded`
- Local-only files are uploaded
- Drive-newer files appear in `conflicts`, not `downloaded`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `d116-drive.txt` (Drive only) in `skipped`; `d116-local.txt` uploaded; `same.txt` backdated locally (Drive newer) in `conflicts`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — Drive-only `d2.txt` in `skipped`, local-only `l2.txt` in `uploaded`, Drive-newer `same.txt` (local backdated 1 h) in `conflicts`; `downloaded: []`.

---

### TC-D117: direction='download' — local-only file not uploaded ⚠️ local-filesystem

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` using direction='download'"

**Checks**
- Local-only files appear in `skipped`, not `uploaded`
- Drive-only files are downloaded
- Local-newer files appear in `conflicts`, not `uploaded`

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — local-only `d116-local.txt`/`d117-local.txt` in `skipped`; Drive-only `d116-drive.txt` downloaded (and Drive-newer same.txt); local-newer `local-only.txt` in `conflicts`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — local-only `l3.txt` (and l2.txt, already on Drive... no: l2 was uploaded in D116 so it's in sync) in `skipped`; Drive-only `d2.txt` downloaded; local-newer `same.txt` (+5 min) in `conflicts`; `uploaded: []`.

---

### TC-D118: Workspace files excluded without export_format ⚠️ local-filesystem

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` — the folder contains a Google Doc"

**Checks**
- Google Doc does not appear in `downloaded`, `uploaded`, or `conflicts`
- 🔍 **Note:** Workspace files are silently excluded unless `export_format` is set — document this for users

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — the Doc `sync-doc` never appeared in downloaded/uploaded/conflicts/skipped or in the dry_run `actions` across all the D111–D117 calls. 🔍 Observed: it's silently excluded, as documented in sync_folder's docstring ("Workspace files with no export_format are skipped entirely").

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — the Doc `sync-doc` in `sync-basic` appeared in no list (`downloaded`/`uploaded`/`conflicts`/`skipped`) across all six syncs above, nor in the dry-run `actions`.

---

### TC-D217: convert_markdown=True — local .md file uploads as a native Google Doc (issue #211) ⚠️ local-filesystem
**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-211/` using direction='upload' and convert_markdown set to true" *(create `/tmp/qa-sync-211/notes.md` locally first, with a heading and a paragraph, nothing matching in Drive yet)*

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-211/", direction="upload", convert_markdown=true)`
- `uploaded` contains `notes.md`
- `list_files` on `{FOLDER_ID}` shows the new file's `mimeType` as `application/vnd.google-apps.document`, still named `notes.md` (not renamed, not `.gdoc`)
- `get_doc_as_markdown(doc_id=<the new file's ID>)` returns `markdown` matching the markdown source

**Result (2026-07-25) ✅ PASS** Ran against a throwaway scratch subfolder of `{FOLDER_ID}` (not the shared top level, per `run.md`'s pollution guidance). `uploaded: ["notes.md"]`; `list_files` showed `mimeType: application/vnd.google-apps.document`, name still `notes.md`; `get_doc_content` returned the markdown source as readable text.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — subfolder `s217`: `uploaded: [notes.md]`; list_files shows `notes.md` as `application/vnd.google-apps.document`, name kept; get_doc_content "Notes 211 / Paragraph for 211."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — (run subfolder `c217`) `uploaded: ["notes.md"]`; `list_files` shows `notes.md` as `application/vnd.google-apps.document`, name kept; `get_doc_as_markdown` returns "# Notes / First paragraph." (used in place of deprecated `get_doc_content`).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — scratch subfolder: `uploaded: ["notes.md"]`; `list_files` shows one `notes.md`, `application/vnd.google-apps.document`, name kept; `get_doc_as_markdown` returned "# Notes 217\n\nFirst paragraph 217.", matching the source.

---

### TC-D218: convert_markdown resync matches the converted Doc — no duplicate created ⚠️ local-filesystem
**Prompt** (immediately after TC-D217, same fixture, no local changes)
> "Sync {FOLDER_ID} with `/tmp/qa-sync-211/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- `notes.md` appears in `skipped` ("in sync"), not `uploaded`
- `list_files` on `{FOLDER_ID}` still shows only one `notes.md` (no duplicate from a repeat upload)

**Result, round 1 (2026-07-25) ❌ FAIL** No duplicate was created (`list_files` still showed exactly one `notes.md`), but the resync did **not** skip — it landed in `failed` with `"Cannot download native Google Doc without export_format (convert_markdown has no reverse conversion)"`, and stayed stuck there on a second identical resync attempt (never converges to skip on its own). Root cause: Drive's native import-conversion on `create()` overwrites the `modifiedTime` we request in the request body with its own "now" — confirmed via `get_file_metadata`, local mtime `15:02:32.000Z` vs. Drive's actual `modified_time` `15:02:46.724Z`, a ~14.7s gap driven by conversion latency, comfortably outside the 5s sync tolerance. `diff = local − drive` is therefore negative ("drive newer"), so `bidirectional` picks `download`, which then hits the new no-`export_format` guard and fails. This is a live-only defect the code review's static pass didn't catch (it requires observing Drive's actual post-conversion `modifiedTime`, not just reading the source) and it breaks the PR's own stated purpose — "re-syncs settle into 'in sync'... instead of re-uploading a duplicate every run" does not hold for `direction='bidirectional'`, the mode most users would actually run repeatedly. `direction='upload'` sidesteps this (see TC-D219) because it never reaches the download branch.

**Result, round 2 (2026-07-25) ✅ PASS** After the fix's metadata-only `files().update()` re-stamp following `create()`: `notes.md` landed in `skipped`, not `failed`, on the immediate resync. `get_file_metadata` confirmed Drive's `modified_time` (`15:47:12.000Z`) now matches the local mtime exactly, byte-for-byte on the seconds field — no drift. Ran a second identical resync immediately after to confirm it's not a one-off race; stayed `skipped` both times.

**Result, PR #854 re-run** (2026-09-30, Sky, PR #854 round 1 at `665b870`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. Fresh scratch folder and `/tmp/qa-sync-211/notes.md`. The TC-D217 upload put `notes.md` in `uploaded`. The immediate `bidirectional` resync put it in `skipped`, with `conflicts`/`failed` empty. `list_files` showed exactly one `notes.md`, a Google Doc.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — bidirectional resync: `skipped: [notes.md]`; one `notes.md` in the folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — bidirectional resync with no local change: `skipped: ["notes.md"]`; one `notes.md` in the folder.

---

### TC-D219: convert_markdown — local edit re-converts in place, not a new file ⚠️ local-filesystem
**Prompt** (after TC-D218; edit `/tmp/qa-sync-211/notes.md` locally, add a new paragraph)
> "Sync {FOLDER_ID} with `/tmp/qa-sync-211/` using direction='upload' and convert_markdown set to true"

**Checks**
- `notes.md` appears in `uploaded`
- `list_files` on `{FOLDER_ID}` still shows only one `notes.md` file (same `fileId` as TC-D217/218 — updated, not recreated)
- `refresh_cache(doc_id=<that file's ID>)` (TC-D217 read it into the doc cache, which `sync_folder` doesn't invalidate), then `get_doc_as_markdown(doc_id=<that file's ID>)`: its `markdown` shows the new paragraph

**Result, round 1 (2026-07-25) ✅ PASS** `uploaded: ["notes.md"]`; same file ID as TC-D217/218 (updated via `files().update()`, not recreated); `get_doc_content` showed both the original and new paragraph. Note: on this `update()` path Drive respected the `modifiedTime` we set exactly (`15:03:53.000Z`, no conversion-latency drift) — unlike the `create()` path in TC-D217/218, which is the asymmetry behind that failure.

**Result, round 2 (2026-07-25) ✅ PASS** Re-verified after the fix (the upload branch gained a mismatch check for finding #3): re-edited the same converted Doc and re-uploaded with `direction='upload'`. Same file ID reused (`files().update()`, not recreated); `get_doc_content` showed all three paragraphs (original + TC-D218 fixture text + this round's new paragraph). No regression from the added mismatch-check logic.

**Teardown (TC-D217–TC-D219)**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-211/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — after appending a paragraph: `uploaded: [notes.md]`; still one file with the same ID `1AbCoa…`; content now ends "A new paragraph added locally." (Drive's importer put two empty paragraphs before it, Drive-import rendering, not this server's).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — after adding a paragraph: `uploaded: ["notes.md"]`; still one `notes.md`, same fileId; markdown now includes "Added paragraph two." (Observation: the re-imported Doc reads `First paragraph.\n\n\n\nAdded paragraph two.` — two empty paragraphs between them that the first import didn't produce; Drive's importer on `update()`, not judged a defect here.)

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — after TC-D217 and TC-D218's bidirectional resync (`skipped: ["notes.md"]`), appended a paragraph: `uploaded: ["notes.md"]`; `list_files` still one `notes.md` with the TC-D217 file ID; `refresh_cache(doc_id=…)` then `get_doc_as_markdown` returned "…First paragraph 217.\n\n\n\nAdded paragraph 219." (same Drive-importer empty paragraphs as before).

---

### TC-D220: convert_markdown omitted (default False) — .md still uploads as plain text ⚠️ local-filesystem
**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-211b/` using direction='upload'" *(convert_markdown not mentioned; create `/tmp/qa-sync-211b/notes.md` locally first)*

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-211b/", direction="upload")` (no `convert_markdown` arg)
- `uploaded` contains `notes.md`
- File's `mimeType` in Drive is `text/plain` (or `text/markdown`, per local mimetypes config), not `application/vnd.google-apps.document` — unchanged from pre-#211 behavior

**Result (2026-07-25) ✅ PASS** `uploaded: ["notes.md"]`; `list_files` showed `mimeType: text/markdown`, confirming default (unset) `convert_markdown` behavior is unchanged from pre-#211.

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-211b/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `uploaded: [notes.md]`, Drive mime `text/markdown` (not a Doc).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `uploaded: ["notes.md"]`; mimeType `text/markdown` (not a Doc); raw export is the literal markdown.

---

### TC-D221: convert_markdown — Drive-only converted Doc with no export_format reports a clean conflict, not a crash or a doomed download (round 2 review, #414) ⚠️ local-filesystem
**Background:** a converted Doc with no local counterpart yet ('drive only') is matched into the sync plan without requiring `export_format` (so TC-D218's resync works) — this reopens a path that used to always be excluded, so it needs its own guard against a raw `KeyError` when no `export_format` is set. Round 1 of this test case predates a fix (round 2, PR #414) that scopes converted-Doc matching to a Drive `properties` marker this tool sets on create — see TC-D222 for why. Because that marker can't be set through any public tool, this fixture reuses TC-D217's own conversion call to produce a genuinely-marked Doc, then removes only the local twin to make it drive-only.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-221/` using direction='upload' and convert_markdown set to true" *(create `/tmp/qa-sync-221/notes.md` locally first, with any content, nothing matching in Drive yet — same shape as TC-D217, distinct fixture dir)*
>
> Then delete the local file only: remove `/tmp/qa-sync-221/notes.md` (leave the Drive-side Doc it just created untouched).
>
> Then: "Sync {FOLDER_ID} with `/tmp/qa-sync-221/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- The first (upload) call succeeds; `notes.md` appears in `uploaded`
- After deleting the local file, the second (bidirectional) call: no exception raised
- `notes.md` appears in `conflicts`, not `failed`, not `downloaded`
- `list_files` on `{FOLDER_ID}` still shows exactly one `notes.md` Doc (untouched, not deleted or modified)

**Result, round 1 (2026-07-25) ✅ PASS, against the pre-fix Prompt/Checks above** — this result predates round 2's rewrite of this test case's Prompt/Checks (see Background) and doesn't map onto them; it's kept for the record rather than deleted. Original fixture used an `orphan.md` Doc created directly via `create_doc` (no local counterpart, no `properties` marker — round 1's matching was still name+mimeType only). No exception; `failed: [{"name": "orphan.md", "error": "Cannot download native Google Doc without export_format (convert_markdown has no reverse conversion)"}]`; not present in `downloaded`. Same failure-shape as TC-D218's (unintended) failure, confirming the guard itself worked correctly in round 1 — the problem was that TC-D218 reached it on a path that should never have been a failure at all.

**Result, round 2 (2026-07-25) ✅ PASS, against the rewritten Prompt/Checks above** — convert-uploaded `notes.md` via TC-D217's own mechanism, then removed only the local twin. Bidirectional resync: no exception; `conflicts: ["notes.md"]`, not present in `failed` or `downloaded`; `list_files` showed exactly one `notes.md` Doc, untouched.

**Teardown**
Delete the `notes.md` Doc from `{FOLDER_ID}`. Remove `/tmp/qa-sync-221/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — upload created the Doc; after removing the local file, bidirectional resync: no exception, `conflicts: [notes.md]`, failed/downloaded empty; one untouched Doc remains; nothing written locally.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — upload created the Doc; after deleting the local file, bidirectional+convert_markdown: no exception, `conflicts: ["notes.md"]`, `failed`/`downloaded` empty; folder still has one `notes.md` Doc.

---

### TC-D222: convert_markdown — a pre-existing unrelated Doc with a colliding name is never treated as this tool's converted twin (#414 QA review, finding #2) ⚠️ local-filesystem
**Background:** matching a Drive Doc back to its local `.md` file used to rely only on name + mimeType, so any human-created Doc that happened to be named `notes.md` would be silently treated as if this tool had created it — letting a same-named local file overwrite that Doc's real content via `files().update()`. The fix scopes matching to a Drive `properties` marker this tool sets on its own conversions, which a pre-existing unrelated Doc never has.

**Prompt**
> In `{FOLDER_ID}`, create a Google Doc titled `notes.md` via `create_doc(title="notes.md")` and write some distinct placeholder content into it with `write_doc_content`. Then create `/tmp/qa-sync-222/notes.md` locally with different content, and:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-222/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-222/", direction="bidirectional", convert_markdown=true)`
- `notes.md` appears in `uploaded` (the local file is treated as local-only and converted into a *new* Doc — it does not match the pre-existing unrelated one)
- `list_files` on `{FOLDER_ID}` now shows **two** files named `notes.md` (the original unrelated Doc, untouched, plus the newly-created converted one)
- `get_doc_as_markdown(doc_id=<the original Doc's ID>)` still returns the original placeholder content — confirming it was never overwritten

**Result (2026-07-25) ✅ PASS** `uploaded: ["notes.md"]`; `list_files` showed two `notes.md` files after the sync (the pre-existing unrelated Doc plus a newly-created converted one, distinct IDs); `get_doc_content` on the original Doc's ID returned `"ORIGINAL unrelated Doc content — never touched by conversion."` unchanged — confirms the `properties`-marker fix prevents the collision.

**Teardown**
Delete both `notes.md` files from `{FOLDER_ID}`. Remove `/tmp/qa-sync-222/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — create_doc `notes.md` + write_doc_content placeholder; sync: `uploaded: [notes.md]`; folder now has two `notes.md` Docs; the original still reads "ORIGINAL PLACEHOLDER 222".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `create_doc(title="notes.md")` with placeholder text, then sync: `uploaded: ["notes.md"]`; folder now has two `notes.md` Docs; the original still reads "Original placeholder content 222".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_doc(title="notes.md")` + `write_doc_content` "ORIGINAL PLACEHOLDER 222", then sync: `uploaded: ["notes.md"]`; `list_files` shows two `notes.md` Docs with distinct IDs; `get_doc_as_markdown` on the original's ID still returns "ORIGINAL PLACEHOLDER 222".

---

### TC-D223: convert_markdown cannot promote a file previously synced with convert_markdown=False (#414 QA review, finding #3) ⚠️ local-filesystem
**Background:** Drive's API has no supported way to convert an existing file's type via `files().update()` — only `files().create()` honors native import conversion. A `.md` file first synced as a plain file and later re-synced with `convert_markdown=True` used to silently re-upload markdown text into the still-plain file rather than promoting it to a Doc. The fix detects the mismatch and fails cleanly instead.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-223/` using direction='upload'" *(convert_markdown omitted; create `/tmp/qa-sync-223/notes.md` locally first, nothing matching in Drive yet)*
>
> Then edit `/tmp/qa-sync-223/notes.md` locally (add a paragraph, so it's newer than the plain Drive file), and:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-223/` using direction='upload' and convert_markdown set to true"

**Checks**
- First call: `notes.md` appears in `uploaded`; `list_files` shows its `mimeType` as `text/plain`/`text/markdown`, not a Google Doc
- Second call: no exception raised
- `notes.md` appears in `failed`, not `uploaded`, with an error message mentioning it's a plain file and can't be promoted
- `list_files` on `{FOLDER_ID}` still shows the same file, still not a Google Doc, with its original (first-upload) content — the second call's markdown text was never written into it

**Result (2026-07-25) ✅ PASS** First call: `uploaded: ["notes.md"]`, `mimeType: text/markdown`. Second call (edited + `convert_markdown=true`): no exception; `failed: [{"name": "notes.md", "error": "'notes.md' already exists in Drive as a plain file, not a converted Doc — convert_markdown cannot promote an existing file's type; delete it in Drive and re-sync to convert"}]`, not in `uploaded`. `list_files` afterward showed `mimeType` still `text/markdown` and `modified_time` unchanged from the first upload, confirming the second call's content was never written.

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-223/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — first call uploaded `text/markdown`; after a local edit, convert_markdown call: `failed: [{notes.md, "'notes.md' already exists in Drive as a plain file, not a converted Doc — convert_markdown cannot promote an existing file's type; delete it in Drive and re-sync to convert"}]`; Drive file unchanged (raw export is the original content).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — first sync uploaded plain `text/markdown`; after a local edit, convert_markdown upload: no exception, `failed: [{notes.md, "'notes.md' already exists in Drive as a plain file, not a converted Doc — convert_markdown cannot promote an existing file's type; ..."}]`; Drive file still text/markdown with "# 223 / first version" only.

---

### TC-D224: convert_markdown + export_format together never exports a converted Doc's binary content into a `.md`-named file (#414 QA review, finding #1) ⚠️ local-filesystem
**Background:** a converted Doc has no reverse conversion. Before the fix, if `export_format` was *also* supplied alongside `convert_markdown=True`, a drive-only converted Doc would skip the "no `export_format`" guard and fall through to a real export call — writing e.g. binary PDF bytes into a file still named `.md`.

**Prompt**
> Reuse TC-D221's setup: convert-upload `/tmp/qa-sync-224/notes.md` (direction='upload', convert_markdown=true), then delete the local file only, leaving the Drive-side converted Doc. Then:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-224/` using direction='bidirectional', convert_markdown set to true, and export_format set to 'pdf'"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-224/", direction="bidirectional", convert_markdown=true, export_format="pdf")`
- No exception raised
- `notes.md` appears in `conflicts`, not `downloaded`, not `failed`
- `/tmp/qa-sync-224/notes.md` is **not created on disk** — confirms no binary export content was written into a `.md`-named file

**Result (2026-07-25) ✅ PASS** No exception; `conflicts: ["notes.md"]`, not in `downloaded` or `failed`; local directory stayed empty — no binary export content was written to disk. Also spot-checked `dry_run=true` with the same inputs: `actions` reported `{"name": "notes.md", "action": "conflict", "reason": "drive-only convert_markdown Doc has no reverse conversion — add a matching local .md or remove it in Drive"}` — confirms finding #4 (dry_run mislabeling) is also resolved, since the plan-building loop now classifies this case identically for both dry_run and live runs.

**Teardown**
Delete the `notes.md` Doc from `{FOLDER_ID}`. Remove `/tmp/qa-sync-224/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — with export_format=pdf: no exception, `conflicts: [notes.md]`, not downloaded/failed; the local dir stays empty (no `notes.md` written).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — bidirectional, convert_markdown, export_format=pdf on a drive-only converted Doc: no exception, `conflicts: ["notes.md"]`, `downloaded`/`failed` empty; local dir stays empty (no `notes.md` written).

---

### TC-D225: convert_markdown resync without the flag still matches — no duplicate (round 3 review, #414) ⚠️ local-filesystem
**Background:** matching used to be gated on the *current call's* `convert_markdown` flag, not just the Doc's own stamped property. A resync that simply omitted `convert_markdown=True` on a folder containing an already-converted Doc saw the local `.md` as "local only" and silently created a second, plain-text duplicate — no error, no warning.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-225/` using direction='upload' and convert_markdown set to true" *(create `/tmp/qa-sync-225/notes.md` locally first, nothing matching in Drive yet)*
>
> Then, with no local changes: "Sync {FOLDER_ID} with `/tmp/qa-sync-225/` using direction='bidirectional'" *(convert_markdown omitted this time)*

**Checks**
- First call: `notes.md` appears in `uploaded`
- Second call (flag omitted): `notes.md` appears in `skipped` ("in sync"), not `uploaded`
- `list_files` on `{FOLDER_ID}` shows exactly **one** `notes.md` file — no duplicate plain-text copy created

**Result (2026-07-25) ✅ PASS** First call: `uploaded: ["notes.md"]`. Second call (flag omitted): `skipped: ["notes.md"]`, `uploaded: []`; `list_files` showed exactly one `notes.md`, still `application/vnd.google-apps.document`. Also checked the companion scenario (local edit + flag omitted, matching the new `test_local_edit_without_flag_reimports_in_place_not_duplicated` unit test): edited the local file and re-synced with `direction='upload'`, `convert_markdown` omitted — `uploaded: ["notes.md"]`, same file ID reused (not recreated), `get_doc_content` showed the edited text correctly reimported, no duplicate.

**Additional round-3 code-review finding checked and refuted:** the review theorized Drive's import-conversion might complete *asynchronously after* our metadata-only `modifiedTime` re-stamp (the TC-D218 fix), silently undoing it and reproducing the original bug in softened form (permanent `conflict` instead of permanent `failed`). Tested directly: converted a fresh file, confirmed `modified_time` matched the local mtime exactly immediately after upload, then re-checked via `get_file_metadata` after several minutes of real elapsed time (doing other QA work in between, not a sleep) — `modified_time` was unchanged, and a `sync_folder` resync at that point still returned `skipped`. No drift observed; the conversion is synchronous within the `create()` call, not a background job that continues after it returns.

**Result (2026-09-18) ✅ PASS — regression spot-check, PR #763 (issue #424)** Verified via `mcp-gee-sweet-sky` against an isolated fixture in `mcp-gee-sweet-qa-fixtures`. PR #763 is a pure refactor consolidating the previously-duplicated `_is_converted_md` classification check (spread across 6 call sites as a synthetic `drive_map` key) into one shared helper, `_is_converted_md_entry(f)`, called at all 6 sites — this test case's own scenario (a resync with `convert_markdown` omitted still recognizing an already-converted Doc via its persisted `properties` marker) is exactly the behavior that consolidated logic implements. First call (`convert_markdown=true`): `uploaded: ["notes.md"]`. Second call (flag omitted, `direction='bidirectional'`): `skipped: ["notes.md"]`, `uploaded: []`; `list_files` showed exactly one `notes.md`, still `application/vnd.google-apps.document` mimeType — no duplicate. Confirms the refactor is behavior-preserving for this path, consistent with `/code-review high`'s finding of zero functional changes and the full unit suite (136 tests) passing.

**Result (2026-09-20) ✅ PASS — regression spot-check, PR #777 (issue #544)** Verified via `mcp-gee-sweet-sky` against an isolated scratch folder. PR #777 replaces `_is_converted_md_entry`'s `f["mimeType"] == _CONVERT_MIME[".md"][1]` comparison with `f["mimeType"] == _GOOGLE_DOC_MIME` directly — the two are the same object (`_CONVERT_MIME[".md"]` is itself defined in terms of `_GOOGLE_DOC_MIME`), so this is provably identity-preserving, not just behaviorally equivalent. First call (`convert_markdown=true`, `direction='upload'`): `uploaded: ["notes.md"]`. Second call (flag omitted, `direction='bidirectional'`): `skipped: ["notes.md"]`, `uploaded: []`; `list_files` showed exactly one `notes.md`, still `application/vnd.google-apps.document` mimeType — no duplicate. Consistent with `/code-review high`'s finding of zero functional changes and the full unit suite (1524 passed, 3 skipped). Scratch folder trashed.

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-225/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — upload then bidirectional with the flag omitted: `skipped: [notes.md]`; exactly one `notes.md` (the Doc).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — first call `uploaded: ["notes.md"]`; bidirectional without the flag: `skipped: ["notes.md"]`; exactly one `notes.md` Doc.

---

### TC-D226: a Doc converted via upload_local_file(convert=True) is recognized by sync_folder's convert_markdown matching (round 3 review, #414, finding #2) ⚠️ local-filesystem
**Background:** before the fix, only `sync_folder`'s own `create()` call stamped the marker property matching relies on — `upload_local_file(convert=True)`'s converted Docs were invisible to it despite the docstring calling this "the same mechanism," so a subsequent `sync_folder` run on the same folder silently created a second Doc.

**Prompt**
> In `{FOLDER_ID}`, call `upload_local_file(local_path="/tmp/qa-sync-226-src/notes.md", convert=true)` *(create that local file first, with any content)*. Then create the sync copy with `mkdir -p /tmp/qa-sync-226 && cp -p /tmp/qa-sync-226-src/notes.md /tmp/qa-sync-226/notes.md`. The `-p` keeps the source file's mtime: the upload stamps that mtime on the Doc, and `sync_folder` compares a converted `.md` against the stamp exactly (`_CONVERTED_MD_STAMP_TOLERANCE`, 1 ms), so a plain `cp` makes the local file look changed. Then:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-226/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- `upload_local_file` call succeeds; `list_files` shows the new Doc named `notes.md`
- `sync_folder` call: `notes.md` appears in `skipped` ("in sync"), not `uploaded`
- `list_files` on `{FOLDER_ID}` still shows exactly **one** `notes.md` file — no second Doc created

**Result (2026-07-25) ❌ FAIL (core fix), with a follow-up finding** `upload_local_file(convert=true)` succeeded; `list_files` showed the new Doc. First `sync_folder` attempt landed in `conflicts` rather than `skipped` — correctly matched the existing Doc (no duplicate; `list_files` showed exactly one `notes.md` throughout, confirming the core fix works), but not the "in sync" outcome this case's Checks describe. Root cause, confirmed via code: `_upload_local_file` (`transfer.py` ~line 138-148) never sets `modifiedTime` on the Doc it creates, unlike `_sync_level`'s own upload path which explicitly stamps the local file's mtime — so a Doc from `upload_local_file(convert=True)` always carries Drive's own creation timestamp instead. This isn't a one-off timing fluke from test-fixture setup delay (my first guess); it's structural, and will produce a spurious `conflict` on very close to every first `sync_folder` call after an `upload_local_file(convert=True)`, not just an occasional one — confirmed by re-running with the local mtime deliberately set to match Drive's `modified_time`, which *did* land `skipped` as this case describes, but only because I forced that match by hand. Flagged to Dev as a follow-up finding (#3 in the round-3 code review) rather than blocking this round on it — the outcome is a safe, non-destructive `conflict`, not data loss or a duplicate. Also re-verified TC-D222 (unrelated pre-existing `.md` Doc) still holds after this round's matching change: two distinct `notes.md` files resulted, original's content untouched — no regression.
**Corrected (2026-10-17, #1044 audit):** this case's check is an in-sync `skipped`; the run got `conflicts`. The cause was fixed later in the same PR (see TC-D228).

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-226-src/` and `/tmp/qa-sync-226/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — upload_local_file convert → Doc `notes.md`; `cp -p` copy; sync: `skipped: [notes.md]`; one file.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `upload_local_file(convert=true)` made Doc `notes.md`; `cp -p` twin; sync bidirectional+convert_markdown: `skipped: ["notes.md"]`; one `notes.md`.

---

### TC-D332: a Doc titled through upload_local_file(name=...) is matched by sync_folder, dotted titles included (issues #1463, #1412) ⚠️ local-filesystem
**Background:** `upload_local_file("report.md", convert=True, name="Q3 report")` recorded the title as the Doc's source, so the next `sync_folder` didn't recognize the Doc and created a second one. A dotted title such as `Q3 v1.2 report` was refused, its last dot read as a file extension.

**Setup**
Create a new, empty scratch Drive folder `{SCRATCH_ID}` with `create_folder`. Create `/tmp/qa-332/report.md` and `/tmp/qa-332/plan.md`, each a heading and one line.

**Calls**
1. `upload_local_file(local_path="/tmp/qa-332/report.md", parent_folder_id="{SCRATCH_ID}", name="Q3 report", convert=true)`
2. `upload_local_file(local_path="/tmp/qa-332/plan.md", parent_folder_id="{SCRATCH_ID}", name="Q3 v1.2 report", convert=true)`
3. `sync_folder(folder_id="{SCRATCH_ID}", local_path="/tmp/qa-332", direction="bidirectional", convert_markdown=true)`
4. Repeat call 2.
5. `upload_local_file(local_path="/tmp/qa-332/plan.md", parent_folder_id="{SCRATCH_ID}", name="plan.zip", convert=true)`
6. Append a line to `/tmp/qa-332/report.md`, then repeat call 3.
7. `list_files(folder_id="{SCRATCH_ID}")`

**Checks**
- Calls 1 and 2 return no `error`, and each `name` is the title given
- Call 3: `skipped` is `plan.md` and `report.md`; `uploaded`, `conflicts` and `failed` are empty
- Call 4: `skipped` is true with call 2's `fileId`, and there is no `skipped_unverified`
- Call 5 returns an `error` naming `.zip`
- Call 6: `uploaded` is `["report.md"]`
- Call 7 lists exactly two files, both Google Docs, named `Q3 report` and `Q3 v1.2 report`, with the IDs from calls 1 and 2

**Teardown**
Delete `{SCRATCH_ID}` and `/tmp/qa-332/`.

**Result (2026-12-10) ✅ PASS — Sky, PR #1856 round 1 (head `5ffc69f0`; OAuth, scratch folder on the Shared Drive).** Every check matched: both uploads kept their titles, the first sync skipped both files, call 4 skipped with call 2's `fileId` and no `skipped_unverified`, `plan.zip` was refused naming `.zip`, and the edited `report.md` re-uploaded into the same Doc, which kept the title `Q3 report`.

---

### TC-D333: two Docs converted from one `.md` collide under their own names, and an uncommon extension in name= is refused (PR #1856 round 1) ⚠️ local-filesystem
**Background:** the collision error said both Docs were named `report.md`, when one was titled `Q3 report`, and advised a rename that doesn't help, since `sync_folder` matches by marker. Separately, `name="report.xlsm"` over a `.csv` became a Google Sheet instead of an error.

**Setup**
Create a new, empty scratch Drive folder `{SCRATCH_ID}` with `create_folder`. Create `/tmp/qa-333/report.md` (a heading and one line). Create `/tmp/qa-333-src/data.csv` (two rows).

**Calls**
1. `upload_local_file(local_path="/tmp/qa-333/report.md", parent_folder_id="{SCRATCH_ID}", name="Q3 report", convert=true)`
2. `upload_local_file(local_path="/tmp/qa-333/report.md", parent_folder_id="{SCRATCH_ID}", convert=true)`
3. `sync_folder(folder_id="{SCRATCH_ID}", local_path="/tmp/qa-333", direction="bidirectional", convert_markdown=true)`
4. `delete_file` on call 2's `fileId`, then repeat call 3.
5. `upload_local_file(local_path="/tmp/qa-333-src/data.csv", parent_folder_id="{SCRATCH_ID}", name="report.xlsm", convert=true)`

**Checks**
- Call 3: `failed` is one `report.md` entry whose `error` names both `'Q3 report'` and `'report.md'`, says to remove all but one, and says renaming doesn't help
- Call 4: the sync has `report.md` in `skipped`, and `failed` is empty
- Call 5 returns an `error` naming `.xlsm`, and creates nothing

**Teardown**
Delete `{SCRATCH_ID}`, `/tmp/qa-333/` and `/tmp/qa-333-src/`.

**Result (2026-12-10) ✅ PASS — Sky, PR #1856 round 2 (head `765a2e08`; OAuth, scratch folder on the Shared Drive).** Call 3's one `failed` entry read "two convert_markdown Docs in this Drive folder were converted from 'report.md': 'report.md', 'Q3 report' — … remove all but one of them in Drive (renaming one doesn't change which file it came from)". After call 4's delete, `report.md` was skipped and `failed` was empty. Call 5 was refused naming `.xlsm`, and created nothing.

---

### TC-D227: convert_markdown — a plain file and a converted Doc sharing the same name are reported as a clean failure, not silently overwritten (issue #422, finding #1) ⚠️ local-filesystem

**Background:** Drive allows a plain file and a `convert_markdown`-produced Doc to share the same display name — both compute the same `drive_map` key during plan-building. Before the fix, whichever was enumerated last silently won the slot; the other became completely invisible to that sync (never uploaded, downloaded, or reported anywhere).

**Prompt**
> In `{FOLDER_ID}`, call `upload_file(name="notes.md", content="plain text version")` to create a plain file named `notes.md`. Then call `upload_local_file(local_path="/tmp/qa-sync-227-src/notes.md", parent_folder_id="{FOLDER_ID}", convert=true)` *(create that local source file first, with any content)* — Drive now has two files both named `notes.md`: one plain, one a converted Google Doc. With `/tmp/qa-sync-227/` created but empty (no local file):
> "Sync {FOLDER_ID} with `/tmp/qa-sync-227/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-227/", direction="bidirectional", convert_markdown=true)`
- `failed` contains exactly one entry for `notes.md`, with an error mentioning both a plain file and a convert_markdown Doc sharing the name
- `notes.md` does not appear in `uploaded`, `downloaded`, `skipped`, or `conflicts`
- `list_files` on `{FOLDER_ID}` afterward still shows both original `notes.md` files untouched (two distinct file IDs, unchanged content)

**Teardown**
Delete both `notes.md` files from `{FOLDER_ID}`. Remove `/tmp/qa-sync-227-src/` and `/tmp/qa-sync-227/`.

**Result (2026-07-26) ✅ PASS** — Created a plain `notes.md` via `upload_file` and a converted `notes.md` Doc via `upload_local_file(convert=true)`, then `sync_folder(direction="bidirectional", convert_markdown=true)` returned `failed: [{"name": "notes.md", "error": "both a plain file and a convert_markdown Doc are named 'notes.md' in this Drive folder — sync can't tell which one the local file matches; rename or remove one of them in Drive"}]` — exactly one entry, absent from `uploaded`/`downloaded`/`skipped`/`conflicts`. Follow-up `list_files` confirmed both original file IDs untouched with unchanged `modifiedTime`. Both files trashed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `failed` exactly one `notes.md` entry: "a plain file and a convert_markdown Doc are named 'notes.md' in this Drive folder — ..."; not in any other list; both files unchanged (same IDs/md5).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — empty local dir: `failed` has exactly one `notes.md` entry "a plain file and a convert_markdown Doc are named 'notes.md' in this Drive folder — ..."; not in any other list; both Drive files unchanged (same IDs, plain one's md5 unchanged).

---

### TC-D228: upload_local_file(convert=True) stamps modifiedTime from the local file's mtime, so a follow-up sync_folder lands in skipped, not conflicts (issue #422, finding #2 — follow-up to TC-D226) ⚠️ local-filesystem

**Background:** TC-D226 flagged a follow-up finding: `_upload_local_file` never set `modifiedTime` on a converted Doc, unlike `_sync_level`'s own upload path which stamps the local file's mtime — so the Doc always carried Drive's own creation timestamp instead, landing a subsequent `sync_folder(convert_markdown=true)` in `conflicts` rather than `skipped` on very close to every first run. The fix stamps `modifiedTime` on `create()` and re-stamps it via a metadata-only `update()` afterward, since Drive's native import-conversion overwrites the `create()`-time value once conversion finishes (the same drift `_sync_level`'s own path already works around, per TC-D218).

**Prompt**
> In `{FOLDER_ID}`, call `upload_local_file(local_path="/tmp/qa-sync-228-src/notes.md", parent_folder_id="{FOLDER_ID}", convert=true)` *(create that local file first, with any content)*. Then, with `/tmp/qa-sync-228/notes.md` containing identical content copied immediately after (same mtime, no manual adjustment):
> "Sync {FOLDER_ID} with `/tmp/qa-sync-228/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- `upload_local_file` call succeeds; `get_file_metadata` on the returned `fileId` shows `modifiedTime` close to the local source file's mtime, not a later Drive-assigned creation time
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-228/", direction="bidirectional", convert_markdown=true)`: `notes.md` appears in `skipped` ("in sync"), not `conflicts` — this is the exact scenario TC-D226 flagged as a follow-up finding, now fixed
- `list_files` on `{FOLDER_ID}` still shows exactly one `notes.md` file

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-228-src/` and `/tmp/qa-sync-228/`.

**Result (2026-07-26) ✅ PASS** — `upload_local_file(convert=true)` returned a Doc whose `get_file_metadata` showed `modifiedTime: "2026-07-27T04:59:26.000Z"`, matching the local source file's mtime exactly, not `createdTime: "2026-07-27T05:00:01.406Z"` (35s later). With the local copy's mtime touched to match the source, `sync_folder(direction="bidirectional", convert_markdown=true)` landed `notes.md` in `skipped` ("in sync"), not `conflicts` — the exact TC-D226 follow-up scenario, now fixed. File trashed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — Doc modifiedTime 08:28:19.000Z = local mtime exactly (created 08:30:22); sync: `skipped: [notes.md]`; one file.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — Doc `modified_time` 22:44:07.000Z vs local mtime 22:44:07.158 UTC (created 22:46:12); sync with a `cp -p` twin: `skipped: ["notes.md"]`; one `notes.md`.

---

### TC-D229: convert_markdown — a drive-only converted Doc reports skip under direction='upload', conflict only when a download would otherwise be attempted (issue #422, finding #3) ⚠️ local-filesystem

**Background:** the drive-only branch of the plan-building loop checked `_is_converted_md` before checking `direction`, so a convert_markdown Doc with no local counterpart always reported `conflict` — even under `direction='upload'`, where an ordinary (non-converted) drive-only file correctly reports a plain `skip`, since an upload-only caller doesn't care about drive-only content at all. The fix routes the convert_markdown case through the same direction check as the ordinary case.

**Prompt**
> In `{FOLDER_ID}`, call `upload_local_file(local_path="/tmp/qa-sync-229-src/notes.md", parent_folder_id="{FOLDER_ID}", convert=true)` *(create that local file first, with any content — this Doc will be drive-only from `/tmp/qa-sync-229/`'s perspective, since nothing exists there)*. With `/tmp/qa-sync-229/` created but empty:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-229/` using direction='upload' and convert_markdown set to true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-229/", direction="upload", convert_markdown=true)`: `notes.md` appears in `skipped` ("drive only, upload direction"), not `conflicts`; `failed` and `downloaded` are both empty
- Repeat with `direction='bidirectional'` against the same fixture (still no local file): `notes.md` now appears in `conflicts` (unchanged behavior — a convert_markdown Doc still can't be downloaded, so a direction that would otherwise attempt one must still report conflict, not skip)

**Teardown**
Delete `notes.md` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-229-src/` and `/tmp/qa-sync-229/`.

**Result (2026-07-26) ✅ PASS** — With a drive-only convert_markdown Doc and no local counterpart, `sync_folder(direction="upload", convert_markdown=true)` reported `notes.md` under `skipped` ("drive only, upload direction") with `failed`/`downloaded` both empty. Repeating with `direction="bidirectional"` against the same fixture flipped it to `conflicts`, as expected since a convert_markdown Doc has no reverse conversion. File trashed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — direction=upload: `skipped: [notes.md]`, failed/downloaded empty; bidirectional: `conflicts: [notes.md]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — upload: `skipped: ["notes.md"]`, `conflicts`/`failed`/`downloaded` empty; bidirectional: `conflicts: ["notes.md"]`.

---

### TC-D230: two plain files sharing the same name are also reported as a collision failure, not just a plain-file/converted-Doc pair (PR #433 review, finding #2) ⚠️ local-filesystem

**Background:** TC-D227's collision guard originally only fired when one colliding entry was a `convert_markdown` Doc and the other was a plain file (differing `_is_converted_md`). A same-type collision — e.g. two ordinary plain files sharing a display name — was silently overwritten just the same, reproducing issue #422's own bug in a case the original fix didn't close. The fix broadens the guard to any duplicate name in `drive_map`, regardless of type.

**Prompt**
> In `{FOLDER_ID}`, call `upload_file(name="notes.md", content="version A")`. Then call `upload_file(name="notes.md", content="version B")` — Drive now has two distinct plain files, both named `notes.md`. With `/tmp/qa-sync-230/` created but empty (no local file):
> "Sync {FOLDER_ID} with `/tmp/qa-sync-230/` using direction='bidirectional'"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-230/", direction="bidirectional")`
- `failed` contains exactly one entry for `notes.md`, with an error mentioning multiple Drive entries sharing the name
- `notes.md` does not appear in `uploaded`, `downloaded`, `skipped`, or `conflicts`
- `list_files` on `{FOLDER_ID}` afterward still shows both `notes.md` files untouched (two distinct file IDs, unchanged content)

**Teardown**
Delete both `notes.md` files from `{FOLDER_ID}`. Remove `/tmp/qa-sync-230/`.

**Result (2026-07-27) ✅ PASS** — Created two distinct plain `notes.md` files, then `sync_folder(direction="bidirectional")` returned `failed: [{"name": "notes.md", "error": "multiple files are named 'notes.md' in this Drive folder — ..."}]`, absent from `uploaded`/`downloaded`/`skipped`/`conflicts`. `get_file_metadata` on both file IDs afterward confirmed neither was touched. (The same call also caught two pre-existing same-name collisions already present in the fixture folder — `qa-notes.md` and `qa-upload.txt`, each duplicated from earlier QA runs — confirming the broadened guard also catches real fixture drift, not just the synthetic test case; not a new ticket, already covered by #304's Drive pollution tracking.) Both test files trashed after.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `failed: [{notes.md, "multiple files are named 'notes.md' in this Drive folder — ..."}]` only; both files unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `failed` has exactly one `notes.md` entry "multiple files are named 'notes.md' in this Drive folder — ..."; in no other list; both files untouched (distinct IDs, md5s).

---

### TC-D231: a local file whose name collides with a Drive-side pair is reported as failed, not silently dropped from every result list (PR #433 review, finding #3) ⚠️ local-filesystem

**Background:** TC-D227's fixture had no local counterpart for the colliding name. When a local file *does* share the colliding name, the plan-building loop's `continue` used to skip it entirely — it never appeared in `uploaded`, `downloaded`, `skipped`, `conflicts`, or `actions`, with zero indication anything was wrong. The fix routes the collision through the normal plan machinery so it's always reported.

**Prompt**
> In `{FOLDER_ID}`, call `upload_file(name="notes.md", content="plain text version")`. Then call `upload_local_file(local_path="/tmp/qa-sync-231-src/notes.md", parent_folder_id="{FOLDER_ID}", convert=true)` *(create that local source file first, with any content)* — Drive now has both a plain file and a converted Doc named `notes.md`. Now create `/tmp/qa-sync-231/notes.md` locally too (any content), then:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-231/` using direction='bidirectional' and convert_markdown set to true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-231/", direction="bidirectional", convert_markdown=true)`
- `failed` contains exactly one entry for `notes.md` (same shape as TC-D227, now confirmed to fire even with a local counterpart present)
- `notes.md` does not appear in `uploaded`, `skipped`, or `conflicts`
- `list_files` on `{FOLDER_ID}` afterward still shows both original Drive-side `notes.md` files untouched; local `/tmp/qa-sync-231/notes.md` is also untouched (no new upload attempted)

**Teardown**
Delete both `notes.md` files from `{FOLDER_ID}`. Remove `/tmp/qa-sync-231-src/` and `/tmp/qa-sync-231/`.

**Result (2026-07-27) ✅ PASS** — With a local `notes.md` present alongside the plain-file/converted-Doc collision, `sync_folder(direction="bidirectional", convert_markdown=true)` still correctly reported exactly one `failed` entry for `notes.md`, not silently dropped as it was pre-fix. Local file content and both Drive-side file IDs' `modified_time` confirmed untouched afterward. All three files removed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — with a local `notes.md` too: `failed` exactly one `notes.md` (plain/Doc collision text); not uploaded/skipped/conflicts; both Drive files unchanged, local file untouched.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — with local `notes.md` present: `failed` exactly one `notes.md` entry (plain+Doc message); not in uploaded/skipped/conflicts; both Drive files unchanged; local file still "local 231".

---

### TC-D232: a name collision under dry_run reports as a conflict preview, not a failed entry (PR #433 review, finding #4) ⚠️ local-filesystem

**Background:** `dry_run=true` never materializes any transfer, so `failed` should only ever contain real execution failures — nothing should land there during a preview. The collision guard's `failed.append()` originally ran unconditionally in the `drive_map`-building loop, before the `dry_run` gate, so a collision showed up in `failed` even during dry_run — inconsistent with the pre-existing folder-collision failure path in the same function, which is explicitly guarded against this. The fix reports it as a `conflict` in `actions` (with `action: "collision"`) during dry_run, and only as a real `failed` entry once execution is actually attempted. **Update (#512, see TC-D244):** the flat `conflicts` list (like every other flat list) is now always empty during `dry_run` — `actions` alone is the complete preview, so this case's own collision entry only shows up there now, not in both places.

**Prompt**
> Reuse TC-D227's setup: a plain file and a `convert_markdown`-produced Doc both named `notes.md` in `{FOLDER_ID}`. With `/tmp/qa-sync-232/` created but empty:
> "Sync {FOLDER_ID} with `/tmp/qa-sync-232/` using direction='bidirectional', convert_markdown set to true, and dry_run set to true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-232/", direction="bidirectional", convert_markdown=true, dry_run=true)`
- `failed` is empty; `conflicts` is also empty (#512 — flat lists stay empty during dry_run)
- `actions` contains one entry for `notes.md` with `"action": "collision"`
- Neither Drive-side `notes.md` file was touched (nothing materializes during dry_run)

**Teardown**
Delete both `notes.md` files from `{FOLDER_ID}`. Remove `/tmp/qa-sync-232/`.

**Result (2026-08-04) ✅ PASS** — Reproduced with a scratch fixture (own scratch folder, not the shared `{FOLDER_ID}`): `sync_folder(..., convert_markdown=true, dry_run=true)` against a plain `notes.md` and a `convert_markdown`-produced Doc also named `notes.md` returned `failed: []`, `conflicts: []`, and `actions: [{"name": "notes.md", "action": "collision", "reason": "a plain file and a convert_markdown Doc are named 'notes.md' in this Drive folder — sync can't tell which one the local file matches; rename or remove one of them in Drive"}]` — confirms the #512 dry_run/flat-lists-always-empty change applies to the collision case too, not just skip/upload/download. Both scratch files trashed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — on the D227 folder, dry_run: `failed` and `conflicts` empty; `actions` one entry `notes.md` `"action": "collision"`; nothing touched. Stale wording: the Background still says "reports it as a `conflict` in `actions`"; the action is `collision`, as the Checks say.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — (on the TC-D227 folder) dry_run: `failed` and `conflicts` empty; `actions` one entry `notes.md` with `"action": "collision"`; Drive files unchanged.

---

### TC-D119: Invalid direction or export_format returns error, not a raised exception ⚠️ local-filesystem (issue #488)

**Prompt 1**
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` using direction='mirror'"

**Prompt 2** (PR #563 review round — the identical bug in the adjacent `export_format` check)
> "Sync {FOLDER_ID} with `/tmp/qa-sync/` using export_format='bogus'"

**Checks**
- Prompt 1 returns `{"error": "Invalid direction 'mirror'. Use 'upload', 'download', or 'bidirectional'."}` — not a raised exception, not a silent no-op
- Prompt 2 returns `{"error": "Unknown export_format 'bogus'. Valid: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"}` — not a raised exception
- Neither makes a Drive API call (rejected before any upload/download work)

**Result (2026-08-10) ✅ PASS** — Re-verified against fix commit `4b5eb33`. `sync_folder(folder_id=<qa-fixtures folder>, local_path=<scratch dir>, direction='mirror', dry_run=true)` returned exactly `{"error": "Invalid direction 'mirror'. Use 'upload', 'download', or 'bidirectional'."}`. `sync_folder(..., export_format='bogus', dry_run=true)` now also returns `{"error": "Unknown export_format 'bogus'. Valid: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"}` — no raised exception, matches `direction`'s shape. Both prompts pass, no Drive API calls made for either.

**Result (2026-09-04) ✅ PASS**
sync_folder direction='mirror' → `{"error":"Invalid direction 'mirror'. Use 'upload', 'download', or 'bidirectional'."}` (dict, not raise, not no-op). export_format='bogus' → `{"error":"Unknown export_format 'bogus'. Valid: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"}`. Both fail-fast. (#488/PR #563 confirmed.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — prompt 1 returned `{"error": "Invalid direction 'mirror'. Use 'upload', 'download', or 'bidirectional'."}`; prompt 2 `{"error": "Unknown export_format 'bogus'. Valid: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"}`. "No Drive API call" inferred from both returning before any listing (no server log read).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `direction='mirror'` → `{"error": "Invalid direction 'mirror'. Use 'upload', 'download', or 'bidirectional'."}`; `export_format='bogus'` → `{"error": "Unknown export_format 'bogus'. Valid: pdf, html, txt, docx, odt, rtf, epub, csv, xlsx, ods, pptx"}`; both returned, not raised, instantly.

---

### TC-D178: Concurrent mixed upload/download batch — no cross-attribution or corruption ⚠️ destructive ⚠️ local-filesystem (issue #183)

**Background:** #183 made `sync_folder`'s per-file transfers run concurrently via `asyncio.gather()` instead of one at a time, including simultaneous uploads and downloads in the same call. Mocked unit tests can't catch a genuine race against the real Drive API — this exercises enough distinct, identifiable files at once (each with unique content) to surface any result attributed to the wrong file, or file content written to the wrong destination, under real concurrency.

**Setup**
In `{FOLDER_ID}`, create 3 Drive-only files (`drive-a.txt`, `drive-b.txt`, `drive-c.txt`), each with distinct content (e.g. containing its own filename as a marker). Locally in `/tmp/qa-sync-183/`, create 3 local-only files (`local-x.txt`, `local-y.txt`, `local-z.txt`), each with distinct content.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-183/` using direction='bidirectional'"

**Checks**
- All 3 Drive-only files appear in `downloaded`; all 3 local-only files appear in `uploaded`; `failed` is empty
- Each downloaded local file's content matches its *own* source Drive file's marker — not another file's content (would indicate cross-attribution under concurrency)
- Each uploaded Drive file's content matches its *own* source local file's marker (check via `export_file` or `download_file` on each)
- `size_bytes` equals the sum of the actual sizes of all 6 transferred files: the 3 downloaded and the 3 uploaded (#1003 made it count uploads too)

**Teardown**
Delete the 3 Drive-only test files from `{FOLDER_ID}`, delete the 3 uploaded local-only files from Drive, remove `/tmp/qa-sync-183/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
size_bytes now counts uploads too (#1003); TC wording stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `downloaded: [drive-a/b/c.txt]`, `uploaded: [local-x/y/z.txt]`, failed empty; each downloaded file holds its own marker; each uploaded file's Drive md5Checksum equals its own local md5; `size_bytes` 149 = 84 downloaded + 65 uploaded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `downloaded: [drive-a/b/c.txt]`, `uploaded: [local-x/y/z.txt]`, `failed: []`; each downloaded file holds its own marker; a `download_folder` read-back of the three uploads is byte-identical to the local sources; `size_bytes` 126 = sum of all 6 files (`wc -c` total 126).

---

### TC-D190: `recursive=True` walks into subfolders present on both sides (issue #315) ⚠️ destructive ⚠️ local-filesystem

**Background:** #315 — `sync_folder` only ever looked at files directly inside `folder_id`; a folder with subfolders on both sides reported a clean "in sync" result while silently ignoring everything nested one level down. `recursive=True` fixes this by walking matching subfolders to any depth.

**Setup**
In `{FOLDER_ID}`, create a subfolder named `nested` (via `create_folder`). Inside it, create a Drive-only text file `deep.txt` with content `hello from nested`. Locally, create the same subfolder path `/tmp/qa-sync-315/nested/` (empty) so the subfolder itself exists on both sides but the file is Drive-only.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-315/` bidirectionally with recursive=True"

**Checks**
- `downloaded` includes `nested/deep.txt` (not just `deep.txt`) — the relative path carries the subfolder prefix
- `/tmp/qa-sync-315/nested/deep.txt` exists locally with content `hello from nested`
- `folders_skipped` is empty
- Re-running the same sync afterward reports `nested/deep.txt` under `skipped` (`in sync`), confirming the recursive mtime comparison also worked, not just the initial download

**Result (2026-07-17)** ⚠️ PARTIAL — recursive descent, download, and `folders_skipped`-empty all confirmed live (nested file downloaded to `qa328-nested/deep.txt` with correct content and prefix). The re-sync check **fails**: the second sync re-`upload`ed the file instead of reporting `skipped`/"in sync". Root cause confirmed live and unrelated to recursion — `download` never sets the local file's mtime to match Drive's `modifiedTime`, so any real time gap (>5s tolerance) between download and the next comparison makes the local copy look "newer" and triggers a needless re-upload. Reproduces identically on the pre-existing top-level fixture files (`qa-notes.md`, `qa-upload.txt`), confirming this is a pre-existing defect in the base (non-recursive) mtime-diff logic, not something this PR's recursion work introduced or worsened. Filed as #346 rather than blocking this PR.

**Teardown**
Delete `nested` (and its contents) from `{FOLDER_ID}` via `delete_file`. Remove `/tmp/qa-sync-315/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `downloaded: [nested/deep.txt]`, local `nested/deep.txt` = "hello from nested", `folders_skipped` empty; rerun `skipped: [nested/deep.txt]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `downloaded: ["nested/deep.txt"]`, local file reads "hello from nested", `folders_skipped: []`; re-run → `skipped: ["nested/deep.txt"]`.

---

### TC-D191: `recursive=True` reports out-of-scope subfolders under `folders_skipped` instead of silently ignoring them ⚠️ destructive ⚠️ local-filesystem

**Background:** #315's fallback ask (if full recursion weren't viable) was to at least surface subfolders the sync can't safely touch, rather than reporting a clean result. Even with recursion implemented, a subfolder that exists on only one side is deliberately left alone when the sync `direction` wouldn't create it on the other side — this confirms that case is reported, not silently dropped.

**Setup**
In `{FOLDER_ID}`, create a subfolder named `drive-only-sub` (via `create_folder`) with one file inside it. Do not create any local counterpart.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-315b/` using direction='upload' and recursive=True"

**Checks**
- `folders_skipped` contains `drive-only-sub/`
- `downloaded` and `uploaded` do not mention anything under `drive-only-sub/`
- `/tmp/qa-sync-315b/drive-only-sub/` was not created on disk

**Result (2026-07-17) ✅ PASS**

**Teardown**
Delete `drive-only-sub` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-315b/` if created.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — direction=upload: `folders_skipped: [drive-only-sub/]`, nothing transferred; local dir `qa-sync-315b/` not even created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — direction=upload: `folders_skipped: ["drive-only-sub/"]`, nothing under it in uploaded/downloaded, local `drive-only-sub/` not created (and the empty local_path itself wasn't created either).

---

### TC-D192: default `recursive=False` still ignores subfolders entirely (regression guard) ⚠️ local-filesystem

**Prompt**
> "Do a dry run sync of {FOLDER_ID} with `/tmp/qa-sync-315c/` in bidirectional mode" *(ensure {FOLDER_ID} has at least one subfolder with files in it, alongside a top-level file)*

**Checks**
- `actions` only lists the top-level file(s) — nothing from inside the subfolder appears
- `folders_skipped` is empty (subfolders aren't even considered when `recursive` is omitted)
- No entry in `failed` referencing the subfolder itself (guards against a pre-existing bug where a subfolder's mimeType could be mistaken for an exportable Workspace file when `export_format` was set)

**Result (2026-07-17) ✅ PASS**

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — dry run on a folder with file `collide` + subfolder `collide/inner.txt`: `actions` only the top-level file, `folders_skipped` and `failed` empty. Extra probe: a real non-recursive sync with export_format=pdf on a folder holding a subfolder plus a Doc downloaded only `top-doc.pdf`, `failed` empty (no subfolder export attempt).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — folder with `top.txt` + `nested/deep.txt`: dry-run `actions` only `top.txt` download; `folders_skipped` and `failed` empty; same with `export_format=pdf` (no folder-as-Workspace failure).

---

### TC-D193: `recursive=True` — same-named Drive file and folder no longer crashes the whole sync (PR #328 review) ⚠️ destructive ⚠️ local-filesystem

**Background:** Sky's code review on PR #328 found that Drive allows a file and a folder to share a name in the same parent (items are keyed by ID, not name). With `recursive=True` and a download-permitting direction, the file-level pass downloads the file to `dest_dir/name`, then the folder-level pass calls `child_dest_dir.mkdir(parents=True, exist_ok=True)` on the same path — `exist_ok` only tolerates an *existing directory*, not an existing file, so this used to raise an uncaught `FileExistsError` and abort the entire sync, discarding all accumulated results. Fixed by checking for the collision first and recording it as a `failed` entry instead of crashing.

**Setup**
In `{FOLDER_ID}`, create a Drive-only text file named `collide` with content `i am a file`. Separately, create a Drive folder also named `collide` (via `create_folder`) directly inside `{FOLDER_ID}`, with one file inside it, e.g. `inner.txt`.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-328a/` bidirectionally with recursive=True"

**Checks**
- The call succeeds and returns a normal result — no exception, no aborted/partial response
- `downloaded` includes `collide` (the file)
- `failed` includes an entry whose `name` is `collide/` and whose `error` mentions the name already existing as a file
- `/tmp/qa-sync-328a/collide` exists locally as the downloaded file's content (`i am a file`), not overwritten or corrupted by the failed mkdir attempt

**Result (2026-07-17) ✅ PASS**

**Teardown**
Delete both the `collide` file and the `collide` folder (with its contents) from `{FOLDER_ID}` via `delete_file`. Remove `/tmp/qa-sync-328a/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — normal result; `downloaded: [collide]`; `failed: [{collide/, "cannot create local folder 'collide': a file with the same name already exists at this path"}]`; local `collide` holds "i am a file".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — normal result; `downloaded: ["collide"]`, `failed: [{name: "collide/", error: "cannot create local folder 'collide': a file with the same name already exists at this path"}]`; local `collide` reads "i am a file".

---

### TC-D194: `recursive=True` — Drive folder-creation failure for a local-only subfolder is recorded as `failed`, not an uncaught crash (PR #328 review) ⚠️ destructive ⚠️ local-filesystem

**Background:** Unlike every file-level transfer (each wrapped and converted to a `failed` entry on error), the `drive_service.files().create(...)` call for a local-only subfolder being uploaded had no try/except. A transient network/permission/quota error there used to propagate uncaught through `sync_folder`, aborting the whole multi-level sync instead of recording one failed item. Covered primarily by a unit test (`tests/drive/test_transfer.py::TestSyncFolderRecursive::test_drive_folder_create_failure_recorded_as_failed_not_crashed`) that forces a `create()` failure deterministically — reproducing a genuine transient Drive API failure live isn't practical. This live check only confirms the surrounding recursive-upload path still behaves normally; it does not exercise the failure branch itself.

**Setup**
Locally, create `/tmp/qa-sync-328b/sub/local.txt` with content `hello`.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-328b/` using direction='upload' and recursive=True"

**Checks**
- `uploaded` includes `sub/local.txt`
- A new Drive folder named `sub` now exists inside `{FOLDER_ID}` (via `list_files` or `search_files(mime_type="application/vnd.google-apps.folder", folder_id={FOLDER_ID})`), containing `local.txt`
- `failed` is empty (happy path — the try/except added around folder creation doesn't change success behavior)

**Result (2026-07-17) ✅ PASS**

**Teardown**
Delete the `sub` folder (and its contents) from `{FOLDER_ID}`. Remove `/tmp/qa-sync-328b/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — happy path as the case scopes it: `uploaded: [sub/local.txt]`, Drive folder `sub` created holding `local.txt`, `failed` empty. (The failure branch itself is unit-test-only per the case.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `uploaded: ["sub/local.txt"]`, `failed: []`; Drive now has folder `sub` holding `local.txt`. (Failure branch is unit-test only, per the case.)

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `uploaded: ["sub/local.txt"]`, `failed: []`; `search_files(mime_type="application/vnd.google-apps.folder", folder_id=…)` returned the one new `sub` folder (`exhaustive: true`), and `list_files` on it shows `local.txt` (md5 of "hello"). Failure branch is unit-test only, per the case.

---

### TC-D195: `download_folder` skips subfolders instead of attempting to export them (PR #328 review) ⚠️ destructive ⚠️ local-filesystem

**Background:** The decision doc for #315 claimed the folder/Workspace-mimeType conflation bug (a subfolder's mimeType sharing the `application/vnd.google-apps.` prefix with real Workspace docs) "can no longer happen ... regardless of `recursive`" — but that was only true for `sync_folder`'s own traversal via `_list_drive_children`. `download_folder` has separate listing code that still classified purely by mimeType prefix, so `download_folder(folder_id, local_path, export_format='pdf')` on a folder containing a subfolder still tried to `.export()` the subfolder and failed. Fixed by always skipping folder-mimeType items before the Workspace-file check runs.

**Setup**
In `{FOLDER_ID}`, create a subfolder named `nested-sub` (via `create_folder`) with one file inside it. Also ensure at least one top-level Google Doc exists directly in `{FOLDER_ID}` (for the export_format path to have something legitimate to do).

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-download-328/` exporting Workspace files as pdf"

**Checks**
- `skipped` includes `nested-sub` — the subfolder itself, listed as skipped, not attempted
- `failed` contains no entry mentioning `nested-sub` (guards the specific regression: previously this would appear in `failed` with an export error)
- The top-level Google Doc's `.pdf` export appears under `downloaded` as before — confirms the fix didn't disturb normal Workspace-file export
- `/tmp/qa-download-328/nested-sub/` was never created (this tool is non-recursive; the subfolder's contents are never touched)

**Result (2026-07-17) ✅ PASS** — run against an isolated scratch folder (not directly in `{FOLDER_ID}`) to avoid dragging in the shared fixture folder's ~10 pre-existing pollution items into the export; same tool behavior either way.

**Teardown**
Delete `nested-sub` from `{FOLDER_ID}`. Remove `/tmp/qa-download-328/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — export_format=pdf: `downloaded: [top-doc.pdf]`, `skipped: [nested-sub]`, failed empty; no `nested-sub/` created locally.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `dl-mixed` with `nested-sub/` added, export_format=pdf: `skipped: ["nested-sub"]`, `failed: []`, `fixture-doc-copy.pdf` and `fixture-sheet-copy.pdf` downloaded; no `nested-sub/` dir created locally.

---

### TC-D196: `recursive=True` dry-run trips the response-size cap on a large action list (PR #328 review) ⚠️ local-filesystem

**Background:** `recursive=True` removes the previous implicit bound (one folder's direct children) on the `actions` list; nothing called `enforce_response_size_cap` the way other large-payload tools (e.g. `export_file`) do. The #315 decision doc's own reproduction case (22 subfolders / ~225 files) was a realistic scale to hit `MAX_TOOL_RESPONSE_CHARS`. It can be tripped live without a large Drive folder: dry-run a generated local tree against an empty one. **Update (#512):** the flat lists (`uploaded`/`downloaded`/`skipped`/`conflicts`/`failed`) no longer duplicate `actions` during `dry_run` (see TC-D244), and a `result_local_path` offramp now exists (see TC-D245) — this case still stands for the "narrow scope" no-offramp path, but the error message's bypass guidance changed.

**Setup**
- A server of its own with `MAX_TOOL_RESPONSE_CHARS=40000`, since the default is 1,000,000.
- An empty scratch Drive folder, `{EMPTY_FOLDER_ID}`.
- A local tree `<scratch>/tree` of 22 subfolders with 40 small files each. These 880 files came to 79,366 characters on 2026-12-19; 440 files came to 39,766, just under the cap.

**Prompt**
> "Do a dry run sync of {EMPTY_FOLDER_ID} with `<scratch>/tree` in bidirectional mode with recursive=True"

**Checks**
- Call raises `ValueError` mentioning the actual response size and the configured cap
- Error message offers `result_local_path` as a bypass (not bare `local_path` — `sync_folder`'s own `local_path` param already means the sync destination, not a dump target for the oversized response)
- Error message suggests narrowing scope (folder, direction, or non-recursive) instead

- Unit tests for the same checks: `TestSyncFolderResponseSizeCap::test_oversized_result_raises` and `test_error_points_to_result_local_path_not_local_path` pass

**Cleanup:** trash the scratch Drive folder; delete `<scratch>/tree`.

**Result (2026-09-04) ✅ PASS**
`TestSyncFolderResponseSizeCap::test_oversized_result_raises` + `test_error_points_to_result_local_path_not_local_path` pass. (Large-fixture live repro impractical — unit-tested per TC text.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Unit-tested: the named tests pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Unit-tested as the case directs: `TestSyncFolderResponseSizeCap::test_oversized_result_raises` and `test_error_points_to_result_local_path_not_local_path` pass on `f98c67b7`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — per the case's own instruction (large live fixture impractical), ran `tests/drive/test_transfer.py -k TestSyncFolderResponseSizeCap` in Aziz's worktree: 9 passed. No live large-tree run.

**Result (2026-12-19) ❌ FAIL — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Run live on a stdio server with `MAX_TOOL_RESPONSE_CHARS=40000`, from a local tree against an empty Drive folder. 22 subfolders and 440 files, over twice the size the prompt asks for, came to 39,766 characters and raised nothing. 880 files (79,366) raised, and that message names the size, the cap, `result_local_path` and a narrower scope. The code is right; the prompt's size estimate is too small. Sent back on PR #1953. The unit tests pass too.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 2 (Rio) @ 1c32ef2e, `mcp-gee-sweet-rio` (OAuth)** — Own stdio server with the cap at 40,000, the generated 22 × 40 tree against an empty Drive folder. It raised at 79,366 characters with round 1's file names, and at 64,728 with short ones (`sub1/file1.txt`), so the result doesn't depend on the names. The message gives the size and cap, offers `result_local_path`, and suggests a narrower subfolder, a single direction or `recursive=False`. Both unit tests pass. Folder trashed.

---

### TC-D244: dry_run's flat lists stay empty — `actions` alone is the complete, non-redundant preview (issue #512) ⚠️ local-filesystem

**Background:** `sync_folder(dry_run=True)` used to duplicate every `skip`/`conflict` name into both a flat list (`skipped`/`conflicts`) and a full `{name, action, reason}` entry in `actions` — for a folder that's mostly already in sync, this roughly doubled the response for no new information, deterministically tripping the 40,000-character response-size cap on a moderately-sized folder (reported: 303 local / 280 Drive files, only 24 new/changed). Fixed by leaving the flat lists empty during `dry_run` — `actions` was already a complete picture (name + action-type + reason for every item considered, including upload/download entries the flat lists never populated during dry_run even before this fix) — and relying on it exclusively instead of duplicating a subset of it into a second structure.

**Setup**
In a scratch Drive folder, upload ~5 small text files (e.g. `qa-512-a.txt` .. `qa-512-e.txt`). In a local directory, create local copies of 3 of them with the same content and mtime touched to match (so they read as in-sync), leave the remaining 2 Drive-only, and add 1 new local-only file not present in Drive.

**Prompt**
> Call `sync_folder(folder_id="{SCRATCH_FOLDER_ID}", local_path="/tmp/qa-512/", direction="bidirectional", dry_run=true)`

**Checks**
- `result["uploaded"] == []`, `result["downloaded"] == []`, `result["skipped"] == []`, `result["conflicts"] == []`, `result["failed"] == []` — all empty regardless of what the plan actually contains
- `result["actions"]` contains one entry per file considered (5 Drive + 1 local-only = 6), each with `name`, `action`, and `reason`
- The 3 in-sync files appear in `actions` with `action == "skip"`, `reason == "in sync"`
- Each Drive-only file appears in `actions` with `action == "download"` (bidirectional direction)
- The local-only file appears in `actions` with `action == "upload"`
- No file is transferred and no local/Drive state changes (dry_run)

**Teardown**
Delete the 5 Drive files. Remove `/tmp/qa-512/`.

**Result (2026-08-04) ✅ PASS** — Reproduced with a scratch folder (5 files a–e uploaded via `upload_local_file`; a/b/c copied locally with `cp -p` to preserve the mtime `upload_local_file` had already stamped onto Drive, so they land in-sync without any manual touch; d/e left Drive-only; f added local-only). `sync_folder(..., dry_run=true)` returned all five flat lists empty and `actions` with exactly 6 entries: a/b/c `skip`/"in sync", d/e `download`/"drive only", f `upload`/"local only". Scratch folder trashed after the test.

**Result (2026-09-20, PR #770/issue #521) ✅ PASS** — #521 changed `_sync_level` to only build the `actions` list at all when `dry_run=True` (a real run's `result` never had an `actions` key even before this PR — `result["actions"] = actions` was already gated on `dry_run` — so this is a pure internal skip-the-work optimization, not a contract change). Re-verified both sides of the gate against a fresh scratch folder (1 in-sync file, 1 local-only): `dry_run=false` returned no `actions` key at all; `dry_run=true` returned `actions` with 2 correct entries (`skip`/"in sync", `upload`/"local only"). Contract unchanged. Scratch folder trashed after the test.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — 5 Drive files (uploaded with mtime stamps), 3 local `cp -p` copies + 1 local-only: all flat lists empty; `actions` 6 entries: a/b/c `skip` "in sync", d/e `download` "drive only", qa-512-new.txt `upload` "local only"; nothing changed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — all five flat lists `[]`; `actions` has 6 entries: qa-512-a/b/c `skip` "in sync", d/e `download` "drive only", qa-512-new `upload` "local only"; nothing transferred.

---

### TC-D245: `result_local_path` bypasses the response-size cap and writes the sync result to disk (issue #512)

**Background:** Unlike every other capped tool except `export_file`/`list_file_activity` (both deliberately, per `docs/decisions/decision-response-size-cap-generalization.md`), `sync_folder` had no escape hatch at all — its own `local_path` param is already the sync destination, so it couldn't double as a dump target the way `get_sheet_data`'s `local_path` does. `result_local_path` is a new, separate param serving that purpose: passing it unconditionally writes the full result to disk (bypassing the cap entirely, matching the `get_doc_content`/`get_sheet_data` pattern) instead of returning it inline.

**Prompt**
> Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-512b/", direction="bidirectional", dry_run=true, result_local_path="/tmp/qa-512b-result/")`

**Checks**
- Call succeeds (no `ValueError`) even if the inline result would otherwise be small (this bypass is unconditional once passed, not only triggered when the cap is actually exceeded)
- Returned manifest contains `local_path` (pointing at a file under `/tmp/qa-512b-result/`), `bytes_written`, `folder_id`, and `dry_run: true` — not the sync result's own keys (`uploaded`/`actions`/etc.) directly
- Reading the file at the manifest's `local_path` and parsing it as JSON reproduces the same shape `sync_folder` would have returned inline (`uploaded`, `downloaded`, `skipped`, `conflicts`, `failed`, `folders_skipped`, `size_bytes`, `dry_run`, `actions`)

**Teardown**
Remove `/tmp/qa-512b/` and `/tmp/qa-512b-result/`.

**Result (2026-08-04) ✅ PASS** — Reusing TC-D244's scratch fixture, `sync_folder(..., dry_run=true, result_local_path=<result dir>/)` returned only `{local_path, bytes_written, folder_id, dry_run: true}` (no inline `uploaded`/`actions`/etc.). Reading the written JSON file reproduced the exact same shape/values the inline call in TC-D244 returned. **Live-confirmed a related correctness gap while running this case — see the PR comment: `result_local_path` has no guard against pointing inside the sync's own `local_path`, so the written manifest file gets picked up as a spurious local-only file on the next sync.**

**Result (2026-09-04) ✅ PASS**
sync_folder(scratch folder, /tmp/qa-512b/, dry_run=true, result_local_path=/tmp/qa-512b-result/): returned manifest {local_path: .../1-Wqp3..._sync_result.json, bytes_written:294, folder_id, dry_run:true} — no inline sync keys. Written JSON has full shape (uploaded/downloaded/skipped/conflicts/failed/folders_skipped/size_bytes/dry_run/actions).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — manifest `{local_path: .../qa-512b-result/<folder>_sync_result.json, bytes_written: 526, folder_id, dry_run: true}`, no inline sync keys; the JSON file has actions/conflicts/downloaded/dry_run/failed/folders_skipped/resolved/size_bytes/skipped/uploaded. (Shape now also includes `resolved`, from #860; the check list predates it — stale wording.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — manifest `{local_path: .../qa-512b-result/<folder>_sync_result.json, bytes_written: 526, folder_id, dry_run: true}`, no inline sync keys; the JSON file holds uploaded/downloaded/skipped/conflicts/failed/folders_skipped/resolved/size_bytes/dry_run/actions.

---

### TC-D246: `result_local_path` pointing at or inside `local_path` is rejected up front (PR #518 review finding, issue #512)

**Background:** TC-D245's live pass caught this: `local_path` is scanned as sync input on every call, unlike every other capped tool's `local_path`/`result_local_path` (pure output destinations) — writing the result manifest inside it made the manifest file itself show up as a new local-only entry on the very next sync, and would get uploaded to Drive on a real (non-dry_run) run. Fixed by rejecting the call up front (before any Drive API call) when `result_local_path` resolves to `local_path` itself or a path inside it.

**Prompt**
> Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-512c/", direction="bidirectional", dry_run=true, result_local_path="/tmp/qa-512c/")` (exact same directory as `local_path`)
>
> Then: `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-512c/", direction="bidirectional", dry_run=true, result_local_path="/tmp/qa-512c/nested/out.json")` (nested inside `local_path`)

**Checks**
- Both calls raise `ValueError` mentioning `result_local_path`, before making any Drive API call (no listing, no file created)
- Error message explains why (`local_path` is scanned as sync input) and suggests a separate directory
- A control call with `result_local_path="/tmp/qa-512c-result/"` (a sibling directory, not inside `local_path`) succeeds normally (regression check against TC-D245)

**Teardown**
Remove `/tmp/qa-512c/` and `/tmp/qa-512c-result/`.

**Result (2026-08-04) ✅ PASS** — Reproduced against a scratch fixture. Both invalid calls (`result_local_path` equal to `local_path`, and nested inside it) raised `ValueError: result_local_path (...) must not be local_path (...) or a path inside it...` with no Drive API call made and no file created under `local_path` either time. The sibling-directory control call succeeded normally, writing the manifest under the separate result dir (regression-checked against TC-D245). `uv run python -m pytest tests/drive/test_transfer.py -k result_local_path` also passes (5/5).

**Result (2026-09-04) ✅ PASS**
result_local_path == local_path AND nested (/tmp/qa-512c/nested/out.json) both raise ValueError "result_local_path (...) must not be local_path (...) or a path inside it — ... Use a separate directory." /tmp/qa-512c/ stayed empty (no manifest, no nested dir). Sibling-dir control (/tmp/qa-512c-result/) succeeded — manifest written.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — same dir and nested path both raised "result_local_path (...) must not be local_path (...) or a path inside it — local_path is scanned as sync input ... Use a separate directory."; `qa-512c/` never created; sibling-dir control wrote its manifest.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — both the same-dir and `nested/out.json` calls raised "result_local_path (...) must not be local_path (...) or a path inside it — local_path is scanned as sync input, ... Use a separate directory."; `qa-512c/` never created; sibling `qa-512c-result/` control succeeded with a manifest.

---

### TC-D197: `recursive=True` — sibling subfolders sync correctly with no cross-attribution under concurrent descent (PR #328 review) ⚠️ destructive ⚠️ local-filesystem

**Background:** CLAUDE.md names `sync_folder` among the tools that parallelize per-item work via `asyncio.gather(..., return_exceptions=True)`. The recursive descent into sibling subfolders originally awaited each one sequentially instead, right next to the file-level loop in the same function that does use `gather` — wall-clock time scaled with the sum of subfolder round-trips instead of the max. Fixed by gathering sibling `_sync_level` calls the same way. Genuine concurrency (not just correctness) is unit-tested via a real-thread synchronization barrier (`tests/drive/test_transfer.py::TestSyncFolderRecursive::test_recursive_sibling_subfolders_descend_concurrently`); this live check confirms correctness under real concurrent Drive API calls — a mocked test can't catch a genuine race the way #183's TC-D178 (this file) / `drive_files.md` TC-D179 precedent established.

**Setup**
In `{FOLDER_ID}`, create two subfolders, `sib-a` and `sib-b`, each with 3-4 distinct files with unique identifiable content (e.g. containing their own filename as a marker).

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-328c/` bidirectionally with recursive=True"

**Checks**
- `downloaded` includes all files from both `sib-a/` and `sib-b/` with correct relative-path prefixes
- Each downloaded file's local content matches its own source file's marker — not another file's content (would indicate cross-attribution under concurrency)
- `failed` is empty

**Result (2026-07-17) ✅ PASS**

**Teardown**
Delete `sib-a` and `sib-b` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-328c/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `downloaded` = sib-a/a0..a2 and sib-b/b0..b2 with prefixes; each file holds its own marker; failed empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `downloaded` = sib-a/a1–a4.txt and sib-b/b1–b4.txt with prefixes, `failed: []`; every local file holds its own marker.

---

### TC-D198: `download_folder` transfers files concurrently instead of one at a time (issue #316) ⚠️ local-filesystem

**Background:** Live testing measured `download_folder` against a real 217-file Shared Drive folder at 226s total — roughly 1.04s/file, scaling linearly, consistent with a sequential `for file in files: await download(file)` loop rather than concurrent fan-out. `sync_folder`'s per-level transfers already ran concurrently via `asyncio.gather()` (#293); `download_folder` had its own separate, still-sequential loop. Fixed by rewriting it to the same concurrent-gather pattern. Genuine concurrency (not just correctness) is unit-tested via a real-thread synchronization barrier (`tests/drive/test_transfer.py::TestDownloadFolder::test_files_download_concurrently`); this live check confirms wall-clock time actually improves and results stay correctly attributed under real concurrent Drive API calls.

**Setup**
In `{FOLDER_ID}`, ensure at least 10-15 non-Workspace files exist.

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-download-316/` and tell me how long the call took"

**Checks**
- Wall-clock time is well under (file count × ~1s) — concurrent fan-out means total time tracks the slowest individual transfer, not the sum of all of them
- Every file appears in `downloaded` with the correct name and `size_bytes` matching its own source file — no content or name cross-attribution between files under concurrency
- `failed` is empty

**Result (2026-07-17) ❌ FAIL** Ran against the live `{FOLDER_ID}` fixture, which (due to accumulated fixture drift) happens to contain two Drive files named `qa-notes.md` (distinct IDs, different source MIME types) and two named `qa-upload.txt` (distinct IDs). `download_folder` reported both as `"downloaded": ["qa-notes.md", "qa-notes.md", "qa-upload.txt", "qa-upload.txt"]` with `size_bytes: 296` (both files' sizes summed), but only one physical copy of each landed on disk — the second concurrent writer clobbered the first. This directly violates this test case's own second check ("no content or name cross-attribution between files under concurrency"): the tool's response claims two independent successful downloads for a file that was actually overwritten mid-flight, and double-counts its byte total. Root cause: `download_folder`'s new candidate-collection loop (`src/mcp_gee_sweet/tools/drive/transfer.py:1098-1130`) checks `skip_if_exists` against the pre-transfer filesystem state for every Drive file before any download starts, so two Drive files that map to the same local name (Drive allows duplicate names, keyed by ID) both pass the check and are queued into `candidates`; `asyncio.gather` (line 1178) then runs both `_download_one` calls concurrently, racing to write the same path. The prior sequential implementation was accidentally safe here since each file's existence check ran only after the previous file had fully written. Confirmed reproducible: re-ran after a clean `/mcp reconnect` against a fresh empty destination directory and got the same result both times.

**Follow-up (2026-07-17, commit `3ad523c`) ✅ FIXED** — re-ran the identical live call against the same `{FOLDER_ID}` fixture (still carrying the incidental `qa-notes.md`/`qa-upload.txt` duplicates). `downloaded` now contains each name exactly once, `failed` carries an explicit "duplicate filename" entry for each extra, `size_bytes` (148) matches only the single-copy total, and the files on disk are intact/uncorrupted. See TC-D200 for a purpose-built reproduction of the same fix.

**Teardown**
Remove `/tmp/qa-download-316/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — 12 distinct-size text files: wall clock 1.39 s including client round-trip (vs ~12 s sequential); every file downloaded, `diff -r` against the sources identical, size_bytes 1170; failed empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — 12 distinct-size text files (`many-316`): access log shows `download_folder` 0.92 s and 1.22 s for the two 12-file runs (far under 12 × ~1 s); `downloaded` lists all 12 once, `failed: []`, `size_bytes` 426 = local total; `diff -r` against the sources is identical.

---

### TC-D199: `download_folder` and `sync_folder` emit `notifications/progress` updates as each transfer completes (issue #316)

**Background:** Both tools previously ran silently for their entire duration — the 226s `download_folder` call above returned nothing until the very end, with no indication to the caller of whether it was working or hung. Both now call `ctx.report_progress()` from inside each individual transfer's own coroutine right as it finishes, not after the whole concurrent batch resolves, so a caller that supplied a progressToken sees a live stream of updates spread across the call's duration instead of one final burst. The two tools' messages aren't identical: `download_folder` knows its file count upfront (a single non-recursive listing), so it reports a real `total` and a message like `"12/217: report.pdf: ok"`. `sync_folder` doesn't know the total ahead of time (recursive descent discovers files level by level), so it always passes `total=None` and reports a running count with a message like `"readme.txt: download_ok"` — no "N/total" prefix. Progress is file-count based, not byte-size, for both — neither tool's Drive listing fetched a `size` field at the time this was written, and a Workspace file's exported size is unknown until after the export completes, so an accurate byte total wasn't available upfront. #352 (see TC-D255) later added bytes transferred so far to the message text as supplementary context, without changing this primary file-count metric. `sync_folder`'s dry-run mode never transfers anything, so it never reports progress either. `ctx.report_progress()` itself is wrapped in a try/except at both call sites (PR #351 review) — a failed notification (e.g. a dropped session) no longer downgrades an already-successful transfer to a reported failure.

**Note:** `notifications/progress` is a protocol-level message, not part of the tool's JSON response — whether it's visible during this QA pass depends on whether the MCP client surfaces raw progress notifications in the transcript. The exact per-item call count, `total`, and message content are already asserted against a mocked `ctx` in `tests/drive/test_transfer.py::TestDownloadFolder::test_reports_progress_as_files_complete` and `TestSyncFolderRecursive::test_reports_progress_for_each_transfer_not_after_the_whole_batch`/`test_dry_run_reports_no_progress`. If the client doesn't surface progress notifications, this check can only confirm the call still completes normally with the notification calls in place.

**Setup**
In `{FOLDER_ID}`, ensure at least 5 files exist.

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-progress-316/`"

**Checks**
- If progress notifications are visible in the client: multiple discrete "N/total" updates appear spread across the call, not a single update at the very end
- Regardless of notification visibility: the call completes normally and `downloaded` is correct

**Result (2026-07-17) ⚠️ PARTIAL** This QA client (Claude Code direct tool calls) doesn't set a `progressToken`, so raw `notifications/progress` messages aren't visible in this transcript — the first check couldn't be exercised live, consistent with this test case's own caveat. Second check confirmed: `download_folder` completed normally against `{FOLDER_ID}` with no error from the new `ctx.report_progress(...)` call path (which no-ops safely with no token, per `Context.report_progress`'s own guard). Note: code review separately found `ctx.report_progress` is *not* wrapped in a try/except at either call site (`transfer.py:298` in `_sync_level`, `transfer.py:1172` in `download_folder`) — if a real client supplies a progressToken and the notification send fails mid-transfer (e.g. a dropped SSE connection on a long sync), an already-successful transfer gets misreported as failed. That failure mode requires a live, then-interrupted session to trigger and wasn't reproducible in this pass; flagged in code review as a confirmed defect regardless.

**Follow-up (2026-07-17, commit `3ad523c`) ✅ FIXED** — both call sites now wrap `ctx.report_progress(...)` in try/except, logging at debug level and letting the transfer's own already-computed result stand regardless of notification-channel failure. Confirmed via new unit tests (`test_report_progress_failure_does_not_demote_a_successful_upload`/`_download`, both inject a `RuntimeError` via `ctx.report_progress.side_effect` and assert the item still lands in `uploaded`/`downloaded`, not `failed`) — full suite passes (767 tests). `download_folder`'s message now also includes the outcome suffix (`f"{completed}/{total}: {name}: {kind}"`), matching its docstring example and closing the doc/code mismatch flagged in code review.

**Teardown**
Remove `/tmp/qa-progress-316/`.

**Result (2026-09-04) ✅ PASS**
download_folder scratch→/tmp/qa-progress-316/ export_format=txt completed normally: downloaded=5, failed=[]. Progress-notification visibility not testable in this client (no progressToken set) — consistent with the TC's own caveat; substantive check (call completes, downloaded correct) passes.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Results correct; progress notifications aren't visible in this client.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard F on `kai-sa`** — call completed normally, all 12 files downloaded, failed empty. Not run: the progress-notification check (this client sends no progressToken, so no notifications are visible); unit tests cover it.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard D on `kai-sa`** — the call completes normally with `downloaded` correct (12 files, identical content, `failed: []`). Not run: the "N/total updates spread across the call" check — this client sets no progressToken, so notifications aren't visible (the case's own caveat).

---

### TC-D255: `download_folder`/`sync_folder` progress messages add bytes transferred so far as supplementary context (issue #352)

**Background:** TC-D199 (#316) noted progress was file-count-based only, with byte-size progress tracked separately as #352 — "one 2GB file completing looks identical, progress-wise, to one 2KB file completing." Fixed without changing the primary `progress`/`total` metric (still file-count-based in both tools — a byte total isn't always knowable upfront, since Drive omits `size` entirely for Workspace files until their export actually completes): the message text now appends bytes transferred so far as supplementary context. `download_folder`'s Drive listing now also fetches `size`, so when every candidate in a call has a known size (no Workspace export in the batch) the message shows an accurate upfront total, e.g. `"12/217, 4823001/98234112 bytes: report.pdf: ok"`; if any candidate's size is unknown, it falls back to a denominator-less running count, e.g. `"12/217, 4823001 bytes so far: report.pdf: ok"`. `sync_folder` never has a knowable upfront byte total (recursive descent discovers files level by level, same reason it already has no file-count total per TC-D199) — its message always uses the running-count form, e.g. `"readme.txt: upload_ok, 40231 bytes so far"`. Unit-tested deterministically against a mocked `ctx` in `tests/drive/test_transfer.py::TestDownloadFolder::test_progress_message_falls_back_to_running_bytes_when_sizes_unknown`/`test_progress_message_includes_byte_total_when_sizes_known` and `TestSyncFolderRecursive::test_progress_message_includes_running_bytes_transferred`; this live check confirms the message text against a real API call.

**Note:** Same protocol-level caveat as TC-D199 — `notifications/progress` isn't part of the tool's JSON response, so visibility depends on whether this QA client sets a `progressToken`. If it doesn't, this check can only confirm the call still completes normally with the new byte-counting logic in place (no exception from the added `int(f["size"])` parsing, etc.).

**Setup**
In `{FOLDER_ID}`, ensure at least 3 non-Workspace files exist (so `download_folder`'s upfront byte total is exercised).

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-progress-352/`"

**Checks**
- If progress notifications are visible in the client: each message includes a byte count alongside the file-count prefix, e.g. "2/5, 1234/50000 bytes: notes.txt: ok"
- Regardless of notification visibility: the call completes normally and `downloaded`/`size_bytes` are correct

**Teardown**
Remove `/tmp/qa-progress-352/`.

**Result (2026-09-13) ✅ PASS (no-progress-notification path; blocking findings sent back separately)** — Ran against an isolated scratch folder (not `{FOLDER_ID}`, which currently has no non-Workspace files — avoids dragging fixture pollution into a destructive test) containing 3 fresh binary files (5/7/9 bytes). `download_folder` completed normally: `downloaded: ["a.bin", "b.bin", "c.bin"]`, `size_bytes: 21` — matches the real total (5+7+9), confirming the byte-tracking is correct end-to-end even though raw `notifications/progress` wasn't surfaced through this MCP client path (same caveat as TC-D199). `tests/drive/test_transfer.py` (132 tests) passes. Scratch folder trashed as teardown.

Code review surfaced 3 blocking findings on this PR's own new code (sent back to Dev, not re-verified here yet): (1) the new `p.stat().st_size` call in `_sync_level`'s upload path sits inside the same try/except as the Drive write, so a stat() failure after a successful upload is misreported as a failure with no `fileId` — unlike the established restamp-failure pattern; (2) `download_folder`'s `if bytes_total_known and total_bytes_expected:` truthy-checks the byte total instead of checking `is not None`, so an all-zero-byte-file batch silently loses the accurate-total message form; (3) `test_progress_message_includes_byte_total_when_sizes_known`'s fake downloader writes a fixed 5 bytes regardless of declared size, so the test never actually verifies the accumulated-bytes numerator, only that the (correct) declared-size denominator appears in some message. Two non-blocking findings filed as #740 (candidates-tuple positional fragility, pre-existing convention) and #741 (structured `progress`/`total` fields never carrying byte data, a design question for the maintainer).

**Result (2026-09-13) ✅ PASS (re-verification, fix `5a52476`)** — All 3 findings fixed as one commit: (1) the `p.stat()` call now has its own try/except reporting `fileId` on failure, matching the restamp-failure pattern, with a new dedicated unit test (`test_upload_stat_failure_after_successful_write_reports_orphan_fileId`, monkeypatched `Path.stat`); (2)+(3) a shared `_format_bytes_note(so_far, total)` helper (checked via `is not None`) now backs both `download_folder` and `_sync_level`, and the byte-total test's fake downloader now writes each candidate's own real declared size (5/7, not a fixed 5) with assertions on the actual per-completion messages, not just denominator presence. Re-ran live post-`/mcp reconnect`: (a) the original 3-file scratch-folder download still returns `size_bytes: 21` correctly; (b) a fresh scratch folder with 2 genuine 0-byte files — the exact edge case finding 2 was about — downloads cleanly with `size_bytes: 0`, no exception. `tests/drive/test_transfer.py` (133 tests) passes. Both scratch folders trashed as teardown.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Results correct; progress notifications aren't visible in this client.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard F on `kai-sa`** — 12 non-Workspace files: completed normally, `downloaded` all 12, `size_bytes` 1170 = sum of sources. Not run: the message-text byte-count check (no progress notifications visible in this client).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard D on `kai-sa`** — call completes normally; `downloaded` 12 files and `size_bytes` 426 correct. Not run: the byte-count-in-message check (no progressToken in this client).

---

### TC-D200: `download_folder` — two Drive files with the same name no longer race or double-count (PR #351 review) ⚠️ local-filesystem

**Background:** QA's TC-D198 pass live-reproduced a correctness bug in the concurrency fix: `download_folder`'s candidate-collection loop checked `skip_if_exists` against the pre-transfer filesystem state for every Drive file before any download started. Drive allows two files with the same name (distinct IDs) in one folder — the local filesystem doesn't — so two same-named files both passed the check and were queued into the same concurrent batch, racing to write the identical local path. The prior sequential implementation was accidentally safe here (each file's existence check ran only after the previous file had fully written). Fixed by deduping candidates by destination path as they're collected: the first file claims the path, later files with the same destination are recorded under `failed` with an explanatory "duplicate filename" error instead of being queued to write. Unit-tested deterministically (`tests/drive/test_transfer.py::TestDownloadFolder::test_duplicate_drive_filenames_do_not_race_or_double_count`); this live check confirms the fix against the exact fixture-drift scenario QA's TC-D198 run hit.

**Setup**
In `{FOLDER_ID}`, create two Drive files with the identical name, e.g. `dup-test.txt` (distinct IDs — two separate `upload_file` calls with the same `name`), with different content each (so a content mix-up is detectable).

**Prompt**
> "Download all files from {FOLDER_ID} to `/tmp/qa-dup-351/`"

**Checks**
- `downloaded` contains `dup-test.txt` exactly once (not twice)
- `failed` contains exactly one entry for `dup-test.txt` (or the export-suffixed name, if the duplicate involves Workspace files) whose `error` mentions "duplicate filename"
- `/tmp/qa-dup-351/dup-test.txt` exists and its content matches whichever of the two Drive files was actually downloaded (i.e. content is intact, not corrupted by a partial concurrent write)
- `size_bytes` reflects only the one file that was actually downloaded, not both

**Result (2026-07-17) ✅ PASS** Uploaded two distinct-ID files named `dup-test.txt` (different content each) to `{FOLDER_ID}`, then ran `download_folder`. Response: `"downloaded": [..., "dup-test.txt", ...]` exactly once, `"failed"` included exactly one `dup-test.txt` entry with `error` containing "duplicate filename", and `size_bytes` reflected only the single downloaded copy. On disk, `dup-test.txt` contained one file's content intact (not interleaved/corrupted). This re-verifies the fix from `3ad523c` against a purpose-built duplicate, on top of the incidental fixture-drift duplicates re-checked under TC-D198.

**Teardown**
Delete both `dup-test.txt` files from `{FOLDER_ID}`. Remove `/tmp/qa-dup-351/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — `downloaded: [dup-test.txt]` once; `failed` one entry "duplicate filename: another file named 'dup-test.txt' already claims this destination path — only the first is downloaded"; local file intact and matches one source exactly ("second copy BBBBBBBB", 20 B); size_bytes 20 = that one file only.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `downloaded: ["dup-test.txt"]` once; `failed` one entry "duplicate filename: another file named 'dup-test.txt' already claims this destination path — only the first is downloaded"; local file is intact "second copy BBBBBBBB" (20 B, one whole source); `size_bytes` 20 = that one file.

---

### TC-D201: `sync_folder` no longer re-uploads a file after downloading it (issue #346) ⚠️ destructive ⚠️ local-filesystem

**Background:** TC-D190's re-sync check found that a downloaded file's local mtime defaulted to write time ("now"), not Drive's `modifiedTime` — since "now" is always later than Drive's original timestamp, the next sync saw the file as locally newer (outside the 5s tolerance) and re-uploaded it, repeating on every subsequent sync. Filed as #346 rather than blocking #315/#328. Fixed by setting the local file's mtime to Drive's `modifiedTime` (via `os.utime`) right after a successful download, mirroring what the upload branch already does in reverse for the Drive side. Unit-tested deterministically (`tests/drive/test_transfer.py::TestSyncFolderDownloadMtimeRoundTrip`); this live check re-runs TC-D190's exact failing scenario to confirm the fix.

**Setup**
In `{FOLDER_ID}`, ensure at least one Drive-only file exists that isn't already present locally (a fresh scratch fixture is fine — no need to reuse the polluted long-standing fixture files).

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-sync-346/` bidirectionally" *(run twice in a row)*

**Checks**
- First run: the file appears in `downloaded`
- Second run (any real time gap is fine — no need to wait past the 5s tolerance deliberately, ordinary tool-call latency between the two prompts is enough): the same file appears in `skipped` ("in sync"), not `uploaded`
- No entry for the file appears in `conflicts` on either run

**Result (2026-07-17) ✅ PASS** Uploaded `qa-mtime-346.txt` to `{FOLDER_ID}`, ran `sync_folder(direction="bidirectional")` twice against a fresh local dir. First run: `downloaded` included `qa-mtime-346.txt`. Second run: `qa-mtime-346.txt` moved to `skipped`, with `uploaded`/`conflicts` both empty — no re-upload loop. Bonus: the two pre-existing raw (non-Workspace) fixture files (`qa-notes.md`, `qa-upload.txt`) also settled into `skipped` on the second run, confirming the fix holds on the raw-file download branch, not just the Workspace-export branch the unit tests exercise.

**Teardown**
Delete the test file from `{FOLDER_ID}`. Remove `/tmp/qa-sync-346/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — first run `downloaded: [fresh-346.txt]`; second run `skipped: [fresh-346.txt]`; no conflicts either run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — run 1 `downloaded: ["only-drive-346.txt"]`; run 2 `skipped: ["only-drive-346.txt"]`, `uploaded` empty; no conflicts either run.

---

### TC-D238: `use_checksum=true` skips a file whose content is identical despite a large modifiedTime gap (issue #274) ⚠️ local-filesystem

**Background:** under plain mtime comparison, a pair with byte-identical content but mtimes more than `_SYNC_MTIME_TOLERANCE` (5s) apart reads as changed and gets transferred needlessly. That happens when a local file is regenerated with the same bytes, or when a file was copied without preserving its mtime. `use_checksum=true` adds a content check (local md5 vs. Drive's `md5Checksum`) ahead of the mtime comparison: a match is treated as in sync regardless of modifiedTime drift. (`upload_local_file` has stamped Drive's `modifiedTime` from the local mtime since PR #472, so an upload alone no longer creates this gap. The Setup below forces it explicitly.)

**Setup**
Create `/tmp/qa-238-src/dup.txt` locally with any content. Call `upload_local_file(local_path="/tmp/qa-238-src/dup.txt", parent_folder_id="{FOLDER_ID}")`; Drive's `modifiedTime` is stamped from the source file's mtime (roughly now). Copy the source to `/tmp/qa-238/dup.txt` so the content is **identical**, then backdate the copy far outside tolerance: `touch -t 202001010000 /tmp/qa-238/dup.txt`. Don't rely on tool-call latency to open the gap; if the gap is under 5s, the pair reads as in sync on mtime alone and the case passes without ever exercising the checksum path.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-238/` using direction='bidirectional' and use_checksum=true"

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-238/", direction="bidirectional", use_checksum=true)`
- `dup.txt` appears in `skipped`, not `downloaded` or `conflicts`
- Repeat the identical call with `use_checksum` omitted (defaults to `false`) against a **fresh** empty local dir (`/tmp/qa-238b/`) containing the same-content `dup.txt`, backdated the same way (`touch -t 202001010000 /tmp/qa-238b/dup.txt`). `dup.txt` should **not** land in `skipped` this time (mtime alone can't tell the content is identical), confirming `use_checksum=true` is what changed the outcome, not something else about the fixture. With the local copy backdated, Drive's `modifiedTime` is the later one, so under `direction='bidirectional'` it lands in `downloaded` ("drive newer"). If it lands in `uploaded` instead, the backdating step didn't take effect; re-check the local mtime before treating it as a failure.

**Teardown**
Delete `dup.txt` from `{FOLDER_ID}`. Remove `/tmp/qa-238-src/`, `/tmp/qa-238/`, `/tmp/qa-238b/`.

**Result (2026-07-31) ✅ PASS** — `use_checksum=true` call: `dup.txt` in `skipped`. Control call (`use_checksum` omitted): `dup.txt` in `uploaded`, not `skipped` — confirms the flag changed the outcome. Reproduces this PR's own code-review finding: the control call's actual bucket is `uploaded`, not the doc's originally-stated `downloaded`/`conflicts`, because this Setup's upload-then-copy ordering makes local mtime the later one; wording above corrected to describe the mechanism instead of a specific bucket name.

**Result (2026-10-10) ✅ PASS** — reworked Setup (#913, backdated local copies). Ran in a throwaway child folder under `{FOLDER_ID}`. After `upload_local_file`, Drive `modifiedTime` equaled the source file's local mtime and differed from `createdTime`, confirming the Background's corrected premise. Both local copies were backdated to `2020-01-01 00:00` with md5 matching Drive's `md5Checksum`. `use_checksum=true` call: `dup.txt` in `skipped`, local mtime unchanged. Control call (`use_checksum` omitted): `dup.txt` in `downloaded`, the bucket the Check now names. Re-backdated both copies and repeated both calls: identical outcome.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — local copy backdated to 2020: with use_checksum `skipped: [dup.txt]`; control (fresh dir, same backdate, no checksum) `downloaded: [dup.txt]` ("drive newer").

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — local copy backdated to 2020-01-01 (`ls -l` confirmed): `use_checksum=true` → `skipped: ["dup.txt"]`; control without checksum on a fresh backdated dir → `downloaded: ["dup.txt"]` ("drive newer").

---

### TC-D239: `use_checksum=true` has no effect on Google Workspace files (no md5Checksum to compare) (issue #274) ⚠️ local-filesystem

**Background:** Google Workspace files (Docs, Sheets, Slides) have no fixed byte content, so Drive never returns `md5Checksum` for them — `use_checksum=true` must fall back to the existing mtime comparison for these exactly as if the flag were `false`, not error or misbehave.

**Prompt**
> "Sync {FOLDER_ID} with `/tmp/qa-239/` using direction='bidirectional', export_format='pdf', and use_checksum=true" *(against the existing {DOC_ID}-style Workspace fixture content already covered by TC-D201/TC-D218)*

**Checks**
- Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-239/", direction="bidirectional", export_format="pdf", use_checksum=true)`
- No exception; result shape matches an equivalent `use_checksum=false` call against the same fixture (same file(s) in `downloaded`/`skipped`)

**Teardown**
Remove `/tmp/qa-239/`.

**Result (2026-07-31) ✅ PASS** — no exception; result shape (13 downloaded, 9 pre-existing-duplicate-name `failed` entries from unrelated fixture pollution, `size_bytes: 1768790`) was byte-for-byte identical between the `use_checksum=true` call and a control `use_checksum=false` call against a fresh empty dir.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — folder with a Doc (+ subfolder), export_format pdf, use_checksum: first run `downloaded: [top-doc.pdf]`, rerun `skipped: [top-doc.pdf]`; the same call with use_checksum false also `skipped: [top-doc.pdf]`; no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — on `dl-mixed` (Doc + Sheet copies + 4 binary files), export_format=pdf: `use_checksum=true` and `false` gave identical results (first run: same 6 in `downloaded`, size 47704; rerun: same 6 in `skipped`); no exception.

---

### TC-D249: `sync_folder`'s convert_markdown upload — a restamp failure after a successful create() reports the orphan's fileId, not a bare upload_fail (issue #420) (unit test)

**Background:** the convert_markdown upload path in `_sync_level`'s `_run_one` (`transfer.py`) wraps both the `create()` call and its metadata-only restamp `update()` follow-up (see TC-D218/TC-D228's own root cause) in one step. Before this fix, a transient failure in the restamp call — after `create()` had already succeeded — reported a bare `upload_fail` with no way to find the Doc that now genuinely exists in Drive: an untracked orphan. Not reliably reproducible live (would require forcing a transient API failure in the exact window between the two calls); verified by unit test instead.

**Checks (unit test)**
- `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_restamp_failure_after_successful_create_reports_orphan_fileId` — with `create()` succeeding and the follow-up metadata-only `update()` raising, `sync_folder(convert_markdown=true)` reports the file under `failed` with `{name, error, fileId}` — the `fileId` matching the file `create()` actually made in Drive — rather than a bare `{name, error}` with no way to find the orphan. A sibling `create()`-itself-fails case (`tests/drive/test_transfer.py::TestUploadLocalFileConvert::test_create_failure_returns_error_with_no_fileId`) confirms no `fileId` is reported when nothing was actually created. The same test also asserts `drive_folder_cache.mark_dirty("root")` was called exactly once — round 1's fix landed the `fileId`-carrying failure entry in the same branch every other `*_fail` kind uses, which never set `level_changed`, so `create()` genuinely changing the folder went uncounted for cache-invalidation purposes (PR #645 QA round 1).

**Result (2026-08-22) ✅ PASS (round 1)** — ran `uv run python -m pytest tests/drive/test_transfer.py -k "restamp or orphan or fileId or ConvertMarkdown or UploadLocalFileConvert"`; both cited tests pass, along with the rest of `TestSyncFolderConvertMarkdown`/`TestUploadLocalFileConvert` (35 total). Full `tests/` suite (1307 tests) also green — no regressions. Note: a real correctness gap was found in the *surrounding* cache-invalidation logic this fix's new `fileId`-carrying failure entries pass through (`_sync_level`'s `level_changed` gating and both tool wrappers' `mark_dirty` gates) — see PR #645 comment; it's a defect in code adjacent to this fix, not in the behavior this test case checks.

**Result (2026-08-23) ✅ PASS (round 2)** — verified fix commit `3487a45` (`git show`) directly against source: `_run_one`'s new orphan branch now sets `level_changed = True` before `failed.append(entry)`, and the new assertion in `test_restamp_failure_after_successful_create_reports_orphan_fileId` confirms `mark_dirty("root")` is called exactly once. Ran `uv run python -m pytest tests/drive/test_transfer.py -k "mark_dirty or CacheInvalidation or restamp or orphan or fileId or ConvertMarkdown or UploadLocalFileConvert or UploadLocalFolder"` (52 passed) and the full suite (1311 passed, +4 from round 1's 1307 — the new regression-guard tests). Cache-invalidation gap closed.

**Result (2026-09-04) ✅ PASS**
`TestSyncFolderConvertMarkdown::test_restamp_failure_after_successful_create_reports_orphan_fileId` + `TestUploadLocalFileConvert::test_create_failure_returns_error_with_no_fileId` pass (also within the broader 64-test transfer run).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Unit-tested: the named tests pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — named tests pass (run in Aziz's worktree with D250–D252's tests: 13 passed).

---

### TC-D250: `upload_local_file`/`upload_local_folder` — the identical restamp-failure orphan-fileId fix, for the twin create()+update() pair (issue #420) (unit test)

**Background:** `_upload_local_file`'s own `convert=True` create()+update() pair is explicitly documented as mirroring `_sync_level._run_one`'s (see #422 finding #1) — it had the identical gap: a restamp failure after a successful `create()` returned a bare `{"error": ...}` with no `fileId`, again losing the ID of a Doc that genuinely exists in Drive. Fixed alongside TC-D249's fix rather than left for a later QA round to rediscover in the sibling path (per this repo's own retro guidance on auditing every code path a docstring claims shares a mechanism). `upload_local_folder`'s own `failed`-list aggregation (`transfer.py`, around where `"error" in result` is checked) also had the same key-dropping gap as `sync_folder`'s aggregation and is covered by the same fix. Not reliably reproducible live for the same reason as TC-D249; verified by unit test.

**Checks (unit test)**
- `tests/drive/test_transfer.py::TestUploadLocalFileConvert::test_convert_modified_time_restamp_failure_returns_clean_error_not_raise` — `_upload_local_file(convert=True)` with `create()` succeeding and the restamp `update()` raising returns `{"error": ..., "fileId": "fid1"}`, not a bare `{"error": ...}`
- `tests/drive/test_transfer.py::TestUploadLocalFileConvert::test_create_failure_returns_error_with_no_fileId` — when `create()` itself fails, the result has no `fileId` key at all (nothing was created, so there's no orphan to report)
- `tests/drive/test_transfer.py::TestUploadLocalFileToolCacheInvalidation` (new, tool-wrapper level, not `_upload_local_file` directly) — `test_restamp_failure_orphan_still_marks_folder_cache_dirty` confirms the `upload_local_file` tool's own `mark_dirty` gate now fires for the orphan case (round 1: it didn't, since the gate was `"error" not in result`); `test_skip_does_not_mark_folder_cache_dirty` is the regression guard — a plain skip result *also* carries a `fileId` (the pre-existing file's), and must NOT be conflated with the orphan case; `test_create_failure_does_not_mark_folder_cache_dirty` confirms a `create()`-itself failure (no fileId at all) still correctly skips invalidation.
- `tests/drive/test_transfer.py::TestUploadLocalFolder::test_restamp_failure_orphan_still_marks_folder_cache_dirty` (new) — the identical gap in `upload_local_folder`'s own `if uploaded:` gate, for the case where the orphan is the *only* file in the folder (so `uploaded` is empty and the old gate never even entered).

**Result (2026-08-22) ✅ PASS (round 1)** — both cited tests pass (same run as TC-D249 above). Same cache-invalidation caveat applies: `upload_local_file`'s `mark_dirty` gate (`if "error" not in result`) and `upload_local_folder`'s (`if uploaded:`) both skip invalidating the folder cache for this fix's new orphan-with-fileId case, even though `create()` genuinely succeeded — see PR #645 comment.

**Result (2026-08-23) ✅ PASS (round 2)** — verified fix commit `3487a45` directly: `upload_local_file`'s gate is now `("error" not in result and not skipped) or orphaned`, where `orphaned = "error" in result and "fileId" in result` — correctly distinct from a skip result, which also carries `fileId` (the pre-existing file's) but no `error` key, so it's excluded. `upload_local_folder` now tracks `any_created` (set on both the plain-success `else` branch and the new orphan branch) instead of gating on `if uploaded`. All 3 new regression tests (`TestUploadLocalFileToolCacheInvalidation`'s three cases, `TestUploadLocalFolder::test_restamp_failure_orphan_still_marks_folder_cache_dirty`) pass; full suite green (1311 passed). Cache-invalidation gap closed at both sites.

**Result (2026-08-22) ✅ PASS** — both cited tests pass (same run as TC-D249 above). Same cache-invalidation caveat applies: `upload_local_file`'s `mark_dirty` gate (`if "error" not in result`) and `upload_local_folder`'s (`if uploaded:`) both skip invalidating the folder cache for this fix's new orphan-with-fileId case, even though `create()` genuinely succeeded — see PR #645 comment.

**Result (2026-09-04) ✅ PASS**
`TestUploadLocalFileConvert::test_convert_modified_time_restamp_failure_returns_clean_error_not_raise`, `test_create_failure_returns_error_with_no_fileId`, `TestUploadLocalFileToolCacheInvalidation` (3), `TestUploadLocalFolder::test_restamp_failure_orphan_still_marks_folder_cache_dirty` all pass.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Unit-tested: the named tests pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `test_convert_modified_time_restamp_failure_returns_clean_error_not_raise`, `test_create_failure_returns_error_with_no_fileId`, `TestUploadLocalFileToolCacheInvalidation` (all), `TestUploadLocalFolder::test_restamp_failure_orphan_still_marks_folder_cache_dirty` pass.

---

### TC-D251: restamp-failure handling — quota-message gap closed, two branches share one helper (issue #650) (unit test)

**Background:** follow-up cleanup of three non-blocking findings from PR #645's (#420) review of the create()+restamp-`update()` pair in `transfer.py`. (1) The restamp `try`/`except` in both `_upload_local_file` and `_sync_level._run_one` caught bare `Exception` and rendered a `storageQuotaExceeded` `HttpError` there as raw `str(e)`, unlike the `create()` except right above it (and every other quota-error site in the file), which uses the shared `_SA_QUOTA_ERROR` text. (2) The two restamp-failure branches were near-identical, differing only in return-dict shape. (3) `_RestampFailsFakeDriveFS` in `tests/drive/test_transfer.py` distinguished the metadata-only restamp `update()` from a real re-import `update()` purely by the absence of `media_body`, but the test fixture (`{"root": []}`, no pre-existing files) never exercised the media-carrying `update()` path, so that discriminator was unverified against the case it claims to tell apart. Fixed by a module-level `_restamp_failure_result(file_id, exc)` (builds the shared `{"error": ..., "fileId": ...}`, applying `_SA_QUOTA_ERROR` for a quota `HttpError`); `_run_one` spreads it and adds its own `kind`/`name` keys. Same not-reliably-reproducible-live reason as TC-D249/TC-D250 — a quota error confined to the metadata-only restamp window is even harder to force than a generic transient one; verified by unit test.

**Checks (unit test)**
- `tests/drive/test_transfer.py::TestUploadLocalFileConvert::test_convert_restamp_quota_error_uses_friendly_message` — `_upload_local_file(convert=True)` with `create()` succeeding and the restamp `update()` raising a `storageQuotaExceeded` `HttpError` returns `{"error": <contains _SA_QUOTA_ERROR>, "fileId": "fid1"}`, with the raw `storageQuotaExceeded` string no longer present.
- `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_restamp_quota_failure_uses_friendly_message` — the `_sync_level._run_one` twin: same quota `HttpError` on the restamp yields a `failed` entry whose `error` carries `_SA_QUOTA_ERROR` and whose `fileId` is the created orphan's.
- `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_restamp_fixture_lets_existing_file_reimport_through` — closes finding 3: with a converted Doc already in Drive and a newer local `.md`, the in-place re-import `update()` (which carries `media_body`) passes straight through `_RestampFailsFakeDriveFS` to the parent `_update` and the sync reports `uploaded == ["notes.md"]` with no `failed` entry — proving the `media_body`-absence discriminator against the case it distinguishes from.
- `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_restamp_failure_after_successful_create_reports_orphan_fileId` (TC-D249's existing test, unchanged behavior) — still passes with the local `_RestampFailsFakeDriveFS` class promoted to module scope and reused.

**Result (2026-08-29) ✅ PASS (round 1)** — full `tests/drive/test_transfer.py` suite green (119 passed); the four cited tests pass by name. `_restamp_failure_result`'s quota check (`isinstance(exc, HttpError) and exc.resp.status == 403 and b"storageQuotaExceeded" in (exc.content or b"")`) matches the two existing quota sites (transfer.py:227, :1351), with the added `isinstance` guard being correct since the restamp `except` catches bare `Exception`; the failure message is byte-identical to the prior inline versions and the `**_restamp_failure_result(...)` spread does not clobber `_run_one`'s `kind`/`name` keys. Unit-test-only per the case's stated live-repro constraint — no live tool call applicable. Non-blocking adjacent gap noted in `/code-review` and filed separately: `_run_one`'s outer catch-all `except Exception` (transfer.py:784) still renders a `storageQuotaExceeded` `HttpError` from its `create()`/re-import `update()` as raw `str(e)`, not `_SA_QUOTA_ERROR` — pre-existing, out of this PR's scope.

**Result (2026-09-04) ✅ PASS**
`TestUploadLocalFileConvert::test_convert_restamp_quota_error_uses_friendly_message`, `TestSyncFolderConvertMarkdown::test_restamp_quota_failure_uses_friendly_message`, `test_restamp_fixture_lets_existing_file_reimport_through`, `test_restamp_failure_after_successful_create_reports_orphan_fileId` all pass.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Unit-tested: the named tests pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Unit-level: the four named tests (`test_convert_restamp_quota_error_uses_friendly_message`, `test_restamp_quota_failure_uses_friendly_message`, `test_restamp_fixture_lets_existing_file_reimport_through`, `test_restamp_failure_after_successful_create_reports_orphan_fileId`) pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — the four named tests pass.

---

### TC-D252: `_sync_level._run_one` outer catch-all renders a quota error with the friendly message, not raw `str(e)` (issue #670) (unit test)

**Background:** direct follow-up to TC-D251's round-1 Result, which flagged (and #670 filed) the last un-fixed quota-error site in `transfer.py`: `_sync_level._run_one`'s **outer** `except Exception as e` — the one wrapping the whole `create()`/re-import `update()` block, distinct from the restamp `except` #650 already fixed — returned `{"kind": "upload_fail", "name": name, "error": str(e)}`. A `storageQuotaExceeded` `HttpError` raised by `files().create()` (plain or convert path) or the media-carrying `update()` propagates there and leaked Drive's raw `{"error": {"reason": "storageQuotaExceeded"}}` blob instead of the shared `_SA_QUOTA_ERROR` text every sibling site uses. Fixed by a module-level `_quota_error_detail(exc)` helper (returns `_SA_QUOTA_ERROR` for a quota `HttpError`, else `str(exc)`) built on a `_is_quota_error(exc)` predicate; the outer catch-all now renders through it, and `_restamp_failure_result` plus the two other inline quota checks (`_upload_local_file`'s `except HttpError`, `upload_file`'s `convert_to_doc` `except HttpError`) were folded onto the same two helpers so the detection/rendering logic lives in one place. Same not-reliably-reproducible-live constraint as TC-D249–TC-D251 (quota errors aren't forceable); verified by unit test.

**Checks (unit test)**
- `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_upload_create_quota_failure_uses_friendly_message` — a plain (non-convert) `sync_folder(direction="upload")` where `files().create()` raises a `storageQuotaExceeded` `HttpError` (403) reports the file under `failed` with `error` containing `_SA_QUOTA_ERROR` and the raw `storageQuotaExceeded` string no longer present. The non-convert path is used deliberately so the failure is `create()` itself hitting the outer catch-all, not the restamp `except` covered by TC-D251.
- Regression: the existing quota tests for the folded sites still pass unchanged — `TestUploadLocalFileCore::test_quota_exceeded_returns_friendly_error_dict` (`_upload_local_file`'s `except HttpError` → now `_quota_error_detail(e)`), `TestUploadFile::test_quota_exceeded_returns_friendly_error_dict` (`upload_file`'s `except HttpError` → now `_is_quota_error(e)`), and `TestSyncFolderConvertMarkdown::test_restamp_quota_failure_uses_friendly_message` (`_restamp_failure_result` → now delegates to `_quota_error_detail`).

**Result (2026-09-08) ✅ PASS** — verified via `mcp-gee-sweet-kit`. Unit-test-only per the case's stated live-repro constraint (quota errors aren't forceable against the real Drive API — same as TC-D249–TC-D251); no live tool call applicable. `test_upload_create_quota_failure_uses_friendly_message` passes by name, along with all three cited regression tests for the folded sites (`TestUploadLocalFileCore::test_quota_exceeded_returns_friendly_error_dict`, `TestUploadFile::test_quota_exceeded_returns_friendly_error_dict`, `TestSyncFolderConvertMarkdown::test_restamp_quota_failure_uses_friendly_message`). Full `tests/drive/test_transfer.py` green (120 passed); full suite green (1329 passed, 3 skipped) — no regression from the `_is_quota_error` / `_quota_error_detail` consolidation. `/code-review high origin/develop...HEAD` clean across all 8 angles: the two new helpers are module-private, `_is_quota_error` short-circuits on `isinstance(exc, HttpError)` so no AttributeError on non-`HttpError` input, and all four folded call sites (`_restamp_failure_result`, `_upload_local_file`'s `except HttpError`, `_sync_level._run_one`'s outer catch-all, `upload_file`'s `convert_to_doc` `except HttpError`) are behaviorally identical to the inline checks they replaced. Closes the last un-fixed quota-render site flagged in TC-D251's round-1 Result.

**Result (2026-10-12) ✅ PASS** (PR #1011 round 1, Sky). Regression check after #916 replaced `_is_quota_error` with the shared `is_storage_quota_error` (`tools/http_errors.py`), which `_quota_error_detail` and `upload_file`'s `convert_to_doc` `except HttpError` now call. Unit-test-only, as before (the `mcp-gee-sweet-sky` server runs OAuth with personal-Drive quota, so a quota error isn't forceable live). All four cited tests pass by name; `pytest -k quota` across the suite is green (25 passed). The shared check matches the quoted `"storageQuotaExceeded"` JSON token rather than a bare substring, which is the form every Drive error body uses.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Unit-tested: the named tests pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Unit-level: `test_upload_create_quota_failure_uses_friendly_message` plus the three regression tests (`TestUploadLocalFileCore::test_quota_exceeded_returns_friendly_error_dict`, `TestUploadFile::test_quota_exceeded_returns_friendly_error_dict`, `test_restamp_quota_failure_uses_friendly_message`) pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `test_upload_create_quota_failure_uses_friendly_message` and the three regression tests pass.

---

### TC-D253: `sync_folder` — equal mtimes but differing byte sizes report a `conflict`, never a silent skip or an overwrite (issue #659) ⚠️ destructive ⚠️ local-filesystem

**Background:** `sync_folder` skipped a name whenever the two mtimes agreed, even if the content differed. The reliable trigger is a rename-in-place: `mv` preserves mtime, so a name ends up pointing at different bytes with an unchanged timestamp; the name stays "in sync" forever since nothing will re-bump the mtime, and before #716 `use_checksum` couldn't help either (its hash check only ran when the mtimes already disagreed). Fixed with a near-free byte-size check — Drive's `size` is already in the folder listing, so a within-tolerance mtime pair whose sizes disagree is no longer skipped: it is reported as a `conflict` for **every** direction. It is deliberately *not* auto-transferred even under `direction="upload"`/`"download"` — the mtimes agree, so which side is newer is unknown, and a directional sync already reports `conflict` rather than overwrite a target it *can* tell is newer (drive-newer + `direction="upload"` → `conflict`, local-newer + `direction="download"` → `conflict`); this branch knows less and must be at least as cautious (PR #712 QA round 1). Non-Workspace files only (Workspace / convert_markdown Docs report no `size`). Runs during `dry_run` too (one `stat`, no read). A same-size edit that also preserves mtime is still reported "in sync" under the default `use_checksum=False` — opting in with `use_checksum=true` catches it (#716, TC-D268).

**Setup:** `/tmp/qa-sync-253/` created; `{FOLDER_ID}` empty of any `report.txt`.

**Prompt**
> 1. `printf 'AAAA' > /tmp/qa-sync-253/report.txt` (4 bytes). Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-253/", direction="upload")` — `report.txt` appears in `uploaded`.
> 2. `get_file_metadata` the uploaded `report.txt`; note its `modified_time` and `size` (4).
> 3. Simulate the rename-in-place: `printf 'BBBBBBBBBBBBBBBBBBBB' > /tmp/qa-sync-253/report.txt` (20 bytes, different content and size), then `touch -d '<the modified_time from step 2>' /tmp/qa-sync-253/report.txt` so the two mtimes match exactly.
> 4. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-253/", direction="bidirectional", dry_run=true)`.
> 5. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-253/", direction="upload")` (a real run).
> 6. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-253/", direction="download")` (a real run).

**Checks**
- Step 4 (`dry_run`): `actions` has one entry for `report.txt` with `action: "conflict"` and a `reason` mentioning the local/Drive byte-size mismatch. `report.txt` is **not** reported anywhere with `action: "skip"` / reason `"in sync"`. Flat lists (`uploaded`/`downloaded`/`skipped`/`conflicts`) all empty (dry_run, #512). Nothing changed in Drive or locally.
- Step 5 (`direction="upload"`): `report.txt` appears in `conflicts`, **not** `uploaded` and **not** `skipped`. Afterward `get_file_metadata` shows Drive's `size` is still 4 and its content is still `AAAA` — the local 20-byte file was **not** pushed (recency is ambiguous, so a directional sync refuses to clobber).
- Step 6 (`direction="download"`): `report.txt` appears in `conflicts`, **not** `downloaded`. Afterward the local `/tmp/qa-sync-253/report.txt` is still the 20-byte `B…` content — Drive's stale 4-byte version was **not** pulled down over it.
- Control (optional): repeat steps 1–4 but in step 3 overwrite with exactly-4-byte different content (`printf 'CCCC'`) before the `touch`. Step 4 now reports `report.txt` with `action: "skip"` / `"in sync"` — the documented same-size-edit gap (#716), not a regression.

**Teardown**
Delete `report.txt` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-253/`.

**Result (2026-09-09) ✅ PASS (round 2, fix `b361ef9`)** — verified live via `mcp-gee-sweet-kit` against a throwaway subfolder of `{FOLDER_ID}` (`qa-sync-253-kit`, deleted after). Local fixture under a job-scoped dir. All steps + control:
- **Step 1** (`direction="upload"`, 4-byte `AAAA`): `uploaded: ["report.txt"]`.
- **Step 2**: `get_file_metadata` → `size: "4"`, `modified_time: 2026-09-10T03:58:01.000Z`, md5 `098890dd…` (of `AAAA`).
- **Step 3**: local overwritten with 20 bytes `B…` (md5 `52af981e…`), `os.utime` to match Drive's mtime exactly.
- **Step 4** (`bidirectional`, `dry_run=true`): `actions: [{name: "report.txt", action: "conflict", reason: "content differs (local and Drive byte sizes disagree) but mtimes match — can't tell which side is newer; touch the newer file, or delete the stale copy, then re-sync"}]`. All flat lists empty (dry_run, #512). Nothing changed.
- **Step 5** (`direction="upload"`, real run): `conflicts: ["report.txt"]`, `uploaded: []`, `skipped: []`. `get_file_metadata` afterward: Drive `size` still `"4"`, md5 still `098890dd…` — the local 20-byte file was **not** pushed. ✅ (round-1 blocking finding fixed: no silent clobber under `upload`)
- **Step 6** (`direction="download"`, real run): `conflicts: ["report.txt"]`, `downloaded: []`, `skipped: []`. Local `report.txt` still 20-byte `B…` (md5 `52af981e…`) — Drive's stale 4-byte version was **not** pulled over it. ✅ (symmetric case fixed)
- **Control**: local set to a different 4-byte content (`CCCC`, md5 `b41c1949…`) with matching mtime → `bidirectional dry_run` reports `action: "skip"` / `"in sync"`. The documented same-size-edit gap (#716), not a regression.

Unit tests: full `tests/drive/test_transfer.py` green (126 passed), including `TestSyncFolderSizeDivergence` (updated to assert `conflict` for `upload`/`download` directions). Round-2 diff is a net simplification matching the four named round-1 findings closely — fast-path re-verification (no second full `/code-review`).

_Round 1 (2026-09-09):_ `/code-review high` surfaced a blocking correctness concern in the size-divergence branch: under `direction="upload"`/`"download"` an equal-mtime + size-differs pair was transferred unconditionally, silently overwriting a target the code can't establish is older — inconsistent with the invariant that a directional sync reports `conflict` rather than clobber a *known*-newer target (`transfer.py:656`, `:689`). Sent back to Jay; non-blocking findings 2–4 folded into the round-2 fix, finding 1 filed as follow-up #716.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — Equal mtime, 20 B vs 4 B: dry run gives `conflict` with the byte-size reason; upload and download runs give `conflicts`, no transfer (Drive md5 still AAAA, local still 20 B). Control: 4-byte `CCCC` with the same mtime gives `skip` "in sync".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — local rewritten to 20 B and `touch -d` to Drive's 22:52:38Z: dry_run `actions` one `report.txt` `conflict` "content differs (local and Drive byte sizes disagree) but mtimes match — ...", flat lists empty; upload run → `conflicts: ["report.txt"]` (Drive md5 still AAAA's `098890dd…`); download run → `conflicts`, local still 20 B "BBBB…". (Same-size control observed in TC-D268 step 5: default mode skips.)

### TC-D268: `use_checksum=true` verifies a within-tolerance, same-size pair — a same-size mtime-preserving edit is a `conflict`, not "in sync" (issue #716) ⚠️ destructive ⚠️ local-filesystem

**Background:** TC-D253's byte-size check catches an equal-mtime pair whose content diverged *and* changed length, but a same-size edit that also preserves mtime still read as "in sync" — `use_checksum`'s hash was gated on the mtimes already disagreeing, so even an explicit `use_checksum=true` never looked. An explicit opt-in now hashes a within-tolerance, same-size pair too: a match is still a skip, a mismatch is a `conflict` for **every** direction (mtimes agree, so recency is unknown — same reasoning as TC-D253). A size mismatch is still resolved from the stat alone, without a read. `dry_run` still never hashes, so it previews this pair as a skip. `use_checksum=false` (the default) is unchanged — TC-D253's control still reports `"in sync"`.

**Setup:** `/tmp/qa-sync-268/` created; `{FOLDER_ID}` empty of any `report.txt`.

**Prompt**
> 1. `printf 'AAAA' > /tmp/qa-sync-268/report.txt` (4 bytes). Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", direction="upload")` — `report.txt` appears in `uploaded`.
> 2. `get_file_metadata` the uploaded `report.txt`; note its `modified_time`, `size` (4), and `md5_checksum`.
> 3. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", use_checksum=true)` (a real run, nothing changed yet).
> 4. Simulate a same-size, mtime-preserving edit: `printf 'CCCC' > /tmp/qa-sync-268/report.txt` (4 bytes, different content), then `touch -d '<the modified_time from step 2>' /tmp/qa-sync-268/report.txt` so the two mtimes match exactly.
> 5. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/")` (real run, `use_checksum` left at its default).
> 6. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", use_checksum=true, dry_run=true)`.
> 7. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", use_checksum=true, direction="upload")` (real run).
> 8. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", use_checksum=true, direction="download")` (real run).
> 9. Call `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-sync-268/", use_checksum=true)` (real run, default `bidirectional`).

**Checks**
- Step 3: `report.txt` in `skipped`; `conflicts`/`uploaded`/`downloaded` empty (identical content, hash verified).
- Step 5 (default `use_checksum=false`): `report.txt` in `skipped` — the unchanged default behavior, not a regression.
- Step 6 (`dry_run`): `actions` has `report.txt` with `action: "skip"` and reason exactly `"in sync (checksum not verified in dry_run)"` — dry_run never hashes, and the reason says so, since step 7's real run reports a conflict for this same state (PR #841 QA round 1). Nothing changed.
- Step 7 (`direction="upload"`): `report.txt` in `conflicts`, **not** `uploaded`/`skipped`. `get_file_metadata` afterward: Drive `md5_checksum` still the step-2 value (content still `AAAA`).
- Step 8 (`direction="download"`): `report.txt` in `conflicts`, **not** `downloaded`/`skipped`. Local `/tmp/qa-sync-268/report.txt` still `CCCC`.
- Step 9 (`bidirectional`): `report.txt` in `conflicts`; nothing transferred.

**Teardown**
Delete `report.txt` from `{FOLDER_ID}`. Remove `/tmp/qa-sync-268/`.

**Result** (2026-09-28, Sky, PR #841 round 1 at `dcc0f38`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive; run in a throwaway child folder under `TEST_FOLDER_ID`): **PASS** against the case as written. The PR still goes back to Ash because of code-review findings, not live results.
- **Step 1**: `uploaded: ["report.txt"]`.
- **Step 2**: `size: "4"`, `modified_time: 2026-09-29T04:16:42.000Z`, md5 `098890dd…` (`AAAA`).
- **Step 3** (`use_checksum=true`): `skipped: ["report.txt"]`, all other lists empty. ✅
- **Step 4**: local set to `CCCC` (md5 `b41c1949…`, 4 bytes); `touch -d 2026-09-29T04:16:42Z` (BSD `touch` on macOS takes the ISO form) — the local mtime now matches Drive's exactly.
- **Step 5** (default): `skipped: ["report.txt"]`. ✅
- **Step 6** (`use_checksum=true, dry_run=true`): `actions: [{report.txt, skip, "in sync"}]`. ✅ as the case specifies. But this is the dry_run/real-run disagreement flagged in the round-1 review: step 7's real run reports `conflict` for the same state, and the preview reason gives no sign the checksum was skipped.
- **Step 7** (`upload`): `conflicts: ["report.txt"]`, nothing uploaded; Drive md5 still `098890dd…`. ✅
- **Step 8** (`download`): `conflicts: ["report.txt"]`, nothing downloaded; local still `CCCC`. ✅
- **Step 9** (`bidirectional`): `conflicts: ["report.txt"]`, nothing transferred. ✅
- **Regression (TC-D253 path, same folder)**: local set to 6 bytes with the same mtime. Default `dry_run` gives `conflict`, with the byte-size reason unchanged; `use_checksum=true, direction="upload"` real run gives `conflicts: ["report.txt"]`. ✅

Unit tests: `tests/drive/test_transfer.py` 196 passed.

**Result** (2026-09-28, Sky, PR #841 round 2 re-verification of `89758eb`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive; fresh throwaway child folder): **PASS**. Ran the full case again, with the updated step-6 check.
- **Steps 1–3**: `uploaded: ["report.txt"]`; md5 `098890dd…`, `size: "4"`, `modified_time: 2026-09-29T05:03:11.000Z`; `use_checksum=true` gives `skipped: ["report.txt"]`. ✅
- **Step 4**: local set to `CCCC`, 4 bytes, with the mtime restamped to Drive's exact value.
- **Step 5** (default): `skipped`. ✅
- **Step 6** (`use_checksum=true, dry_run=true`): `actions: [{report.txt, skip, "in sync (checksum not verified in dry_run)"}]`. ✅ (round-1 finding 2 fixed)
- **Steps 7–9** (`upload` / `download` / `bidirectional`): `conflicts: ["report.txt"]` each time, nothing transferred. Drive md5 still `098890dd…`, local still `CCCC`. ✅
- **Extra check for round-1 finding 1 (concurrent hashing, cap 8)**: 12 more files (`f01`–`f12`) uploaded to the same folder. Then `f07` got a same-size, mtime-preserving edit. A `use_checksum=true` real run gives `conflicts: ["f07.txt", "report.txt"]`, and the other 11 files are in `skipped`, so each hash result maps back to the right name with 13 files hashed concurrently. ✅

Unit tests: full suite 1883 passed / 3 skipped; ruff clean. Fast-path re-verification: the fix diff matches round-1 findings 1–6 one for one, and the `_mtime_step` extraction was checked branch by branch against the removed code. Finding 7 (repo `CLAUDE.md`) goes through Bob's doc-PR gate separately, per team process.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F on `kai-sa`** — Step 3 with use_checksum: `skipped`. After a same-size, same-mtime `CCCC` edit: default run `skipped`; dry run with checksum "in sync (checksum not verified in dry_run)"; upload, download and bidirectional with checksum each `conflicts`, nothing transferred.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 3 (unchanged, checksum) `skipped`; after `CCCC` + matching mtime: step 5 default → `skipped`; step 6 dry_run → `skip` reason exactly "in sync (checksum not verified in dry_run)"; steps 7/8/9 (upload/download/bidirectional with checksum) → `conflicts: ["report.txt"]` each; Drive md5 still `098890dd…`, local still `CCCC`.

---

### TC-D278: Drive names that aren't a single filename are never written outside `local_path` ⚠️ local-filesystem ⚠️ destructive

**Background:** `download_file`, `download_folder`, and `sync_folder` build each local path from a Drive name. Drive stores `/` and `..` in names unchanged, so every one of those names now goes through one check (`_safe_local_dest`), and a name that isn't one ordinary filename is refused. Unit-tested in `tests/drive/test_transfer.py::TestDriveNameUnsafeReason`, `TestDownloadFileUnsafeName`, `TestDownloadFolderUnsafeName`, and `TestSyncFolderUnsafeName`.

**Setup**
> 1. Call `create_folder(name="qa-278", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{F}`.
> 2. Call `upload_file(name="../../escaped-probe.txt", content="probe", folder_id="{F}")` and `upload_file(name="fine.txt", content="ok", folder_id="{F}")`.
> 3. Call `create_folder(name="..", parent_folder_id="{F}")`; call the returned ID `{DOTDOT}`. Call `upload_file(name="payload.txt", content="payload", folder_id="{DOTDOT}")`.
> 4. Run `rm -rf /tmp/qa-278 && mkdir -p /tmp/qa-278/a/b && echo secret > /tmp/qa-278/a/secret.txt`.

**Steps**
> 1. `download_file(file_id=<ID of ../../escaped-probe.txt>, local_path="/tmp/qa-278/a/b/")`.
> 2. `download_file(file_id=<ID of ../../escaped-probe.txt>, local_path="/tmp/qa-278/a/b/chosen.txt")`.
> 3. `download_folder(folder_id="{F}", local_path="/tmp/qa-278/a/b/")`.
> 4. `rm /tmp/qa-278/a/b/*`, then `sync_folder(folder_id="{F}", local_path="/tmp/qa-278/a/b/", recursive=true, dry_run=true)`.
> 5. `sync_folder(folder_id="{F}", local_path="/tmp/qa-278/a/b/", recursive=true)` (real run, default `bidirectional`).
> 6. `sync_folder(folder_id="{F}", local_path="/tmp/qa-278/a/b/", recursive=true, direction="upload")`.
> 7. After each step, run `find /tmp/qa-278 | sort`.

**Checks**
- Step 1: the call fails with an error that the Drive file name can't be used as a local filename, naming the path separator. Nothing new under `/tmp/qa-278`.
- Step 2: succeeds; `/tmp/qa-278/a/b/chosen.txt` contains `probe`. An explicit file path never uses the Drive name.
- Step 3: `downloaded` contains `fine.txt`. `failed` has one entry, `../../escaped-probe.txt`, whose error names the path separator. `skipped` lists the `..` folder, as for any subfolder. No `escaped-probe.txt` anywhere under `/tmp/qa-278` except as step 2's `chosen.txt`.
- Step 4: `actions` contains `../../escaped-probe.txt` with `action: "unsafe_name"` and `../` with `action: "unsafe_name"`; `fine.txt` is `download`. `failed` is empty. Nothing changed on disk.
- Step 5: `downloaded` is `["fine.txt"]`. `failed` has `../../escaped-probe.txt` and `../` (reason: special path segment `'..'`). `/tmp/qa-278/a/` still holds only `b/` and `secret.txt`: no `payload.txt` there, and `list_files(folder_id="{DOTDOT}")` shows `secret.txt` wasn't uploaded.
- Step 6: `failed` is empty. `skipped` contains `../../escaped-probe.txt` and `folders_skipped` contains `../` (Drive-only names the upload direction never touches). `fine.txt` is in `skipped` (in sync since step 5); `uploaded` is empty.

**Teardown**
`delete_file` on `{F}` (takes its contents with it). `rm -rf /tmp/qa-278`.

**Result** (2026-10-03, Sky, fork PR #1 round 1 at `c69665c`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. The checks as written all pass. Nothing was written outside `/tmp/qa-278/a/b/` at any step: `/tmp/qa-278/escaped-probe.txt` and `/tmp/escaped-probe.txt` never existed. Side probes are below.
- Step 1: raised "Drive file name '../../escaped-probe.txt' can't be used as a local filename: name contains a path separator. …". Nothing new on disk.
- Step 2: wrote `/tmp/qa-278/a/b/chosen.txt` containing `probe`.
- Step 3: `downloaded == ["fine.txt"]`, `skipped == [".."]`, and `failed` held one entry for `../../escaped-probe.txt` ("refusing Drive name …: name contains a path separator").
- Step 4: `actions` held `../../escaped-probe.txt` and `../` as `unsafe_name`, and `fine.txt` as `download`. Every other list was empty, and the disk was unchanged.
- Step 5: `downloaded == ["fine.txt"]`. `failed` held `../../escaped-probe.txt` and `../` ("name is the special path segment '..'; not synced"). `/tmp/qa-278/a/` held only `b/` and `secret.txt`, and `list_files` on `{DOTDOT}` showed only `payload.txt`.
- Step 6: `failed` and `uploaded` were empty, `skipped == ["../../escaped-probe.txt", "fine.txt"]`, and `folders_skipped == ["../"]`.
- Side probe, a local `x\y.txt` (upload, `dry_run`): planned as `unsafe_name` ("name contains a path separator; not synced"), as `known-limitations.md` documents.
- Side probe, a second Drive file also named `../../escaped-probe.txt`: `sync_folder` reported **one** `failed` entry for the two files, while `download_folder` reported two. This reproduces code-review finding 2 and was sent back to the Dev.

**Result** (2026-10-03, Sky, fork PR #1 round 2 re-verification of `f199bb0`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. Fresh fixture. All six steps matched round 1 apart from the new error wording. Nothing was written outside `/tmp/qa-278/a/b/`, and `payload.txt` never reached `/tmp/qa-278/a/`.
- Step 3: the `failed` error now quotes the Drive name: "'../../escaped-probe.txt' can't be used as a local filename: name contains a path separator".
- Finding 2, a second Drive file named `../../escaped-probe.txt` plus a second `..` folder: a real recursive run gave one `failed` entry for each name, "name contains a path separator (2 Drive entries have this name); not synced" and "name is the special path segment '..' (2 Drive entries have this name); not synced". The `dry_run` `actions` carried the same reasons, with `failed` empty.
- Side probe, a local `x\y.txt` (bidirectional, real run): `failed` held "name contains a path separator; not synced", and nothing was uploaded.
- Local suite: 2078 passed, 3 skipped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Local tree under my scratch `F2/qa-278/` instead of /tmp. Step 1: "Drive file name '../../escaped-probe.txt' can't be used as a local filename: name contains a path separator. …", nothing new on disk. Step 2: wrote `a/b/chosen.txt` (5 B); my content read raced the call in a parallel batch, so I re-ran the same explicit-path download to `qa-278/chosen-recheck.txt`, which reads `probe`. Step 3: downloaded ["fine.txt"], skipped [".."], failed one entry for `../../escaped-probe.txt` ("…contains a path separator"). Step 4: actions `../../escaped-probe.txt` and `../` as `unsafe_name`, fine.txt `download`, failed empty, disk unchanged. Step 5: downloaded ["fine.txt"], failed = escaped-probe (path separator) and `../` ("special path segment '..'"); `a/` still only `b/` + secret.txt; `{DOTDOT}` lists only payload.txt. Step 6: failed/uploaded empty, skipped ["../../escaped-probe.txt","fine.txt"], folders_skipped ["../"]. No escaped-probe.txt above `a/b/` at any step.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 raised "Drive file name '../../escaped-probe.txt' can't be used as a local filename: name contains a path separator…", nothing written; step 2 wrote `chosen.txt` = "probe"; step 3 `downloaded: ["fine.txt"]`, `skipped: [".."]`, one `failed` (path separator); step 4 dry_run: both names `unsafe_name`, `fine.txt` `download`, `failed` empty, disk unchanged; step 5 `downloaded: ["fine.txt"]`, `failed` has the probe and `../` ("special path segment '..'"); step 6 upload: `skipped: [probe, fine.txt]`, `folders_skipped: ["../"]`; `find` after every step showed nothing outside `a/b/` beyond the planted `secret.txt`, and `..` on Drive still holds only `payload.txt`.

---

### TC-D279: downloads write to a temp file and rename it into place; a leftover temp file is never uploaded (issue #844) ⚠️ local-filesystem ⚠️ destructive

**Background:** `sync_folder`, `download_file`, and `download_folder` used to stream straight into the destination. A download that failed partway left a truncated file with a current mtime, so the next bidirectional sync read it as locally newer and uploaded it over the intact Drive copy. Every download now goes through `_write_atomically`: it writes a sibling `.gee-sweet-partial-<16 hex>` file, stamps `sync_folder`'s Drive mtime on it, and renames it onto the destination only when complete. A temp file survives only a hard kill mid-write, and `sync_folder` and `upload_local_folder` never upload one. Since #895 they list it under `skipped`; before that it appeared in no result list. The failure path itself (a dropped connection mid-download) can't be triggered through the tool surface; it's unit-tested in `tests/drive/test_transfer.py::TestSyncFolderFailedDownloadLeavesNoPartial`, `TestDownloadToolsFailedDownloadLeavesNoPartial`, and `TestWriteAtomically`. This case checks the success path through the new write, the mode and mtime it leaves, and the leftover-temp-file skip.

**Setup**
> 1. Call `create_folder(name="qa-279", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{F}`.
> 2. Run `rm -rf /tmp/qa-279 && mkdir -p /tmp/qa-279/src /tmp/qa-279/sync && head -c 3000000 /dev/urandom > /tmp/qa-279/src/big.bin`.
> 3. Call `upload_local_file(local_path="/tmp/qa-279/src/big.bin", parent_folder_id="{F}")`; call the returned ID `{BIG}`. Call `get_file_metadata(file_id="{BIG}")` and note `modified_time` and `md5_checksum`.
> 4. Plant a stale local copy and a leftover temp file: `printf 'stale' > /tmp/qa-279/sync/big.bin && chmod 640 /tmp/qa-279/sync/big.bin && touch -t 202001010000 /tmp/qa-279/sync/big.bin && printf 'half a file' > /tmp/qa-279/sync/.gee-sweet-partial-0123456789abcdef`.

**Steps**
> 1. `sync_folder(folder_id="{F}", local_path="/tmp/qa-279/sync/")` (real run, default `bidirectional`).
> 2. Run `ls -la /tmp/qa-279/sync/ && md5 -q /tmp/qa-279/sync/big.bin && stat -f '%Sp %Sm' -t '%Y-%m-%dT%H:%M:%S' /tmp/qa-279/sync/big.bin` (Linux: `md5sum`, `stat -c '%A %y'`).
> 3. `list_files(folder_id="{F}")`.
> 4. `sync_folder(folder_id="{F}", local_path="/tmp/qa-279/sync/")` again.
> 5. `upload_local_folder(local_path="/tmp/qa-279/sync/", parent_folder_id="{F}", skip_if_exists=false)`, then `list_files(folder_id="{F}")`.
> 6. `download_file(file_id="{BIG}", local_path="/tmp/qa-279/sync/big.bin")`, then `ls -la /tmp/qa-279/sync/`.
> 7. `download_folder(folder_id="{F}", local_path="/tmp/qa-279/dl/", skip_if_exists=false)`, then `ls -la /tmp/qa-279/dl/`.
> 8. Make a read-only local copy: `printf 'protected' > /tmp/qa-279/ro.bin && chmod 444 /tmp/qa-279/ro.bin && chmod 4644 /tmp/qa-279/dl/big.bin`. Call `download_file(file_id="{BIG}", local_path="/tmp/qa-279/ro.bin")`. Then call `download_file(file_id="{BIG}", local_path="/tmp/qa-279/dl/big.bin")` and run `ls -la /tmp/qa-279/ /tmp/qa-279/dl/ && cat /tmp/qa-279/ro.bin`. (Not as root: root can write a `0444` file.)

**Checks**
- Step 1: `downloaded` is `["big.bin"]`. `uploaded` is empty, `skipped` is `[".gee-sweet-partial-0123456789abcdef"]` (#895), and `failed` is empty.
- Step 2: `big.bin` is 3000000 bytes, its md5 matches setup step 3's `md5_checksum`, its mode is still `-rw-r-----` (the replaced file's mode is kept), and its mtime matches setup step 3's `modified_time` to the second (local time vs UTC aside). The only `.gee-sweet-partial-*` file in the directory is the planted `…0123456789abcdef`; no new one was left behind.
- Step 3: `{F}` holds exactly one file, `big.bin`. No `.gee-sweet-partial-*` file was uploaded.
- Step 4: `skipped` is `[".gee-sweet-partial-0123456789abcdef", "big.bin"]`; `uploaded` and `downloaded` empty (the restamped mtime round-trips, as in #346).
- Step 5: `uploaded` lists only `big.bin` (a second copy, since `skip_if_exists=false`); the planted temp file is not uploaded, is not in `failed`, and is listed in `skipped` (#895). `list_files` shows two `big.bin` and no `.gee-sweet-partial-*`.
- Step 6: succeeds with `size_bytes` 3000000. The directory still holds only `big.bin` and the planted temp file.
- Step 7: `downloaded` is `["big.bin"]` and `failed` has one duplicate-filename entry for the second `big.bin` (PR #351). `/tmp/qa-279/dl/` holds only `big.bin`, 3000000 bytes, and no `.gee-sweet-partial-*` file.
- Step 8 (PR #884 QA round 1): the first `download_file` fails with a permission error. `ro.bin` still reads `protected`, still `-r--r--r--`, and no `.gee-sweet-partial-*` file is in `/tmp/qa-279/`. The second call succeeds, and `dl/big.bin` is `-rw-r--r--`: the setuid bit is not carried onto the new content.

**Teardown**
`delete_file` on `{F}` (takes its contents with it). `rm -rf /tmp/qa-279`.

**Result (2026-10-04) ✅ PASS** — Sky, PR #884 round 1 (`b74ec2b`), OAuth, throwaway `qa-279` folder under `TEST_FOLDER_ID`. Drive `big.bin`: 3000000 B, md5 `f606776b…2c1a`, `modified_time` `17:42:20Z`.
- **Step 1:** `downloaded: ["big.bin"]`; `uploaded`, `conflicts`, `failed` empty; the planted temp file appears in no list.
- **Step 2:** `big.bin` 3000000 B, md5 matches, mode `-rw-r-----` kept, mtime `10:42:20-0700` (= `17:42:20Z`). Only the planted `…0123456789abcdef` temp file present.
- **Step 3:** one file, `big.bin`.
- **Step 4:** `skipped: ["big.bin"]`, nothing transferred.
- **Step 5:** `uploaded: ["big.bin"]` only; `list_files` shows two `big.bin`, no temp file.
- **Step 6:** `size_bytes` 3000000; directory still holds only `big.bin` + the planted temp file.
- **Step 7:** `downloaded: ["big.bin"]`, one duplicate-filename `failed` entry; `dl/` holds only `big.bin`, 3000000 B.

The case passes, but the PR goes back for a regression this case doesn't cover: a read-only (`0444`) local destination is now silently replaced. Live, after this case: `printf protected > big.bin && chmod 444 big.bin`, then `download_file(file_id="{BIG}", local_path=".../big.bin")` returned success and left a 3000000 B `-r--r--r--` file. Before this PR the `open("wb")` raised `PermissionError` and left the file alone. See the PR comment.

**Result (2026-10-04) ✅ PASS** — Sky, PR #884 round 2 (`b4e7287`), step 8 only, after reconnecting to the fix. Steps 1–7 code paths are unchanged apart from the new up-front `os.access` check and the `0o777` mask. Fresh `qa-279` folder; setup plus step 7 (`download_folder` → `dl/big.bin`, 3000000 B) re-run first.
- **Step 8, `ro.bin`:** `download_file` failed with `[Errno 13] Permission denied: '/tmp/qa-279/ro.bin'`. `ro.bin` still reads `protected`, still `-r--r--r--`, and there's no `.gee-sweet-partial-*` in `/tmp/qa-279/`.
- **Step 8, `dl/big.bin` (`chmod 4644` first):** succeeded, `size_bytes` 3000000, and the file is now `-rw-r--r--`: setuid dropped.

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 1 (`499aa59`), OAuth, throwaway `qa-279` folder under `TEST_FOLDER_ID`. Drive `big.bin`: 3000000 B, `modified_time` `03:54:22Z`.
- **Step 1:** `downloaded: ["big.bin"]`, `skipped: [".gee-sweet-partial-0123456789abcdef"]`; `uploaded`, `failed` empty.
- **Step 2:** 3000000 B, md5 matches, mode `-rw-r-----` kept, mtime `20:54:22-0700` (= `03:54:22Z`). Only the planted temp file present.
- **Step 3:** one file, `big.bin`.
- **Step 4:** `skipped: [".gee-sweet-partial-0123456789abcdef", "big.bin"]`, nothing transferred.
- **Step 5:** `uploaded: ["big.bin"]`, `skipped: [".gee-sweet-partial-0123456789abcdef"]`, `failed` empty; `list_files` shows two `big.bin`, no temp file.
- **Step 6:** `size_bytes` 3000000; directory still holds only `big.bin` and the planted temp file.
- **Step 7:** `downloaded: ["big.bin"]`, one duplicate-filename `failed` entry; `dl/` holds only `big.bin`, 3000000 B.
- **Step 8:** `ro.bin` refused with `[Errno 13] Permission denied`, still `protected` and `-r--r--r--`, no temp file; `dl/big.bin` succeeded and is `-rw-r--r--` (setuid dropped).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Under `F2/qa-279/`. Drive big.bin: 3000000 B, md5 c0fd3e85…dc15, modified_time 17:56:14Z. Step 1: downloaded ["big.bin"], skipped [".gee-sweet-partial-0123456789abcdef"], uploaded/failed []. Step 2: 3000000 B, md5 matches, mode `-rw-r-----` kept, mtime 2026-11-08T17:56:14 UTC; only the planted temp file. Step 3: one file. Step 4: skipped [temp, "big.bin"], nothing transferred. Step 5: uploaded ["big.bin"], skipped [temp], failed []; list_files two big.bin, no temp. Step 6: size_bytes 3000000; dir holds big.bin + planted temp. Step 7: downloaded ["big.bin"], one duplicate-filename failed entry; dl/ holds only big.bin 3000000 B. Step 8: ro.bin refused "[Errno 13] Permission denied", still "protected", `-r--r--r--`, no temp file; dl/big.bin (was `-rwSr--r--`) re-downloaded and is `-rw-r--r--`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 `downloaded: ["big.bin"]`, `skipped: [".gee-sweet-partial-0123456789abcdef"]`, uploaded/failed empty; step 2 big.bin 3000000 B, md5 `92b1fc00…` = Drive, mode `-rw-r-----` kept, mtime 14:53:59-0800 = 22:53:59Z, only the planted temp file; step 3 one file; step 4 `skipped` [temp, big.bin]; step 5 `uploaded: ["big.bin"]`, temp in `skipped`, list shows two big.bin, no temp; step 6 `size_bytes` 3000000, dir unchanged; step 7 `downloaded: ["big.bin"]` + one duplicate-filename `failed`, `dl/` only big.bin; step 8 `ro.bin` → `[Errno 13] Permission denied`, still "protected" `-r--r--r--`, no temp file; `dl/big.bin` (was `-rwSr--r--`) now `-rw-r--r--`.

---

### TC-D285: Temp-file names on Drive, device and FIFO destinations, and a kept owner group (issue #887, via #895) ⚠️ local-filesystem ⚠️ destructive

**Background:** #887 lists follow-ups to the temp-file-and-rename download from #844 (TC-D279). Only the local side filtered the temp name, so a Drive file named `.gee-sweet-partial-<16 hex>` downloaded, became invisible locally, and downloaded again on every sync. Such a name is now refused as a local filename, like `..`. The rename also broke non-regular destinations. `/dev/null` failed, since a temp file can't be created in `/dev`. A FIFO was replaced by a regular file. Now a device is written directly, as the old `open("wb")` did, and a FIFO is refused without blocking. The replacement file now also takes the replaced file's group when the process may set it. A directory at a file's destination is refused before the download starts (PR #1001 QA round 1). The fsync, the fd-leak fix, owner changes (root only), and the group-only fallback for a file another user owns aren't observable through the tool surface; they're unit-tested in `tests/test_atomic_write.py`.

**Setup**
> 1. Call `create_folder(name="qa-285", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{F}`.
> 2. Run `rm -rf /tmp/qa-285 && mkdir -p /tmp/qa-285/src /tmp/qa-285/sync /tmp/qa-285/dl && printf 'payload' > /tmp/qa-285/src/.gee-sweet-partial-0123456789abcdef && printf 'hello' > /tmp/qa-285/src/hello.txt && mkfifo /tmp/qa-285/pipe && ln -s /dev/null /tmp/qa-285/null-link`.
> 3. Call `upload_local_file(local_path="/tmp/qa-285/src/.gee-sweet-partial-0123456789abcdef", parent_folder_id="{F}")` and `upload_local_file(local_path="/tmp/qa-285/src/hello.txt", parent_folder_id="{F}")`; call the second ID `{H}`.
> 4. Run `printf x > /tmp/qa-285/ref && ls -l /tmp/qa-285/ref` to see the group a new file in that folder gets. Pick a different group you belong to (`id -Gn`), call it `{G}`, and run `printf old > /tmp/qa-285/owned.txt && chgrp {G} /tmp/qa-285/owned.txt && ls -l /tmp/qa-285/owned.txt`.

**Steps**
> 1. `sync_folder(folder_id="{F}", local_path="/tmp/qa-285/sync", direction="download")`, then `ls -la /tmp/qa-285/sync/`.
> 2. `sync_folder(folder_id="{F}", local_path="/tmp/qa-285/sync", direction="download", dry_run=true)`.
> 3. `download_folder(folder_id="{F}", local_path="/tmp/qa-285/dl")`, then `ls -la /tmp/qa-285/dl/`.
> 4. `download_file(file_id="{H}", local_path="/dev/null")`.
> 5. `download_file(file_id="{H}", local_path="/tmp/qa-285/null-link")`, then `ls -la /tmp/qa-285/`.
> 6. `download_file(file_id="{H}", local_path="/tmp/qa-285/pipe")` (it must return promptly, not hang), then `ls -la /tmp/qa-285/`.
> 7. `download_file(file_id="{H}", local_path="/tmp/qa-285/owned.txt")`, then `ls -l /tmp/qa-285/owned.txt && cat /tmp/qa-285/owned.txt`.
> 8. (PR #1001 QA round 1) `sync_folder(folder_id="{F}", local_path="/tmp/qa-285/src", direction="upload", dry_run=true)`. The temp name exists on both sides here.
> 9. (PR #1001 QA round 1) Run `mkdir -p /tmp/qa-285/dirsync/hello.txt`, then `sync_folder(folder_id="{F}", local_path="/tmp/qa-285/dirsync", direction="download")`, then `ls -la /tmp/qa-285/dirsync/`.
> 10. (PR #1001 QA round 1) `create_folder(name=".gee-sweet-partial-0123456789abcdef", parent_folder_id="{F}")`; call the returned ID `{P}`. `upload_local_file(local_path="/tmp/qa-285/src/hello.txt", parent_folder_id="{P}")`. Then `sync_folder(folder_id="{F}", local_path="/tmp/qa-285/sync", direction="download", recursive=true, dry_run=true)`.
> 11. (PR #1001 QA round 2) Run `mkdir -p /tmp/qa-285/probe && printf '# probe' > /tmp/qa-285/src/probe.md && mkfifo /tmp/qa-285/probe/probe.md.xlsx`. Call `upload_local_file(local_path="/tmp/qa-285/src/probe.md", parent_folder_id="{F}", convert=true)`; call the returned ID `{D}`. Then `download_file(file_id="{D}", local_path="/tmp/qa-285/probe/", export_format="xlsx")`. A Doc can't be exported as xlsx, so a Drive error here means the export ran before the destination check.

**Checks**
- Step 1: `downloaded` is `["hello.txt"]`. `failed` has one entry, named `.gee-sweet-partial-0123456789abcdef`, whose error says the name is reserved for this server's temporary download files. `sync/` holds only `hello.txt`.
- Step 2: `actions` has an `unsafe_name` entry for `.gee-sweet-partial-0123456789abcdef` (the same reason) and a `skip` for `hello.txt`.
- Step 3: `downloaded` is `["hello.txt"]`, and `failed` has one entry for the temp-file name, saying it can't be used as a local filename. `dl/` holds only `hello.txt`.
- Step 4: succeeds with `size_bytes` 0 (as `/dev/null` reports it). No `.gee-sweet-partial-*` error.
- Step 5: succeeds the same way. `null-link` is still a symlink to `/dev/null`, and no `.gee-sweet-partial-*` file is in `/tmp/qa-285/`.
- Step 6: fails promptly with an error saying the destination isn't a regular file. `pipe` is still a FIFO (`p` in `ls -la`), and no `.gee-sweet-partial-*` file is in `/tmp/qa-285/`.
- Step 7: succeeds. `owned.txt` reads `hello` and its group is still `{G}`.
- Step 8: `actions` has an `unsafe_name` entry for `.gee-sweet-partial-0123456789abcdef` with the reserved-name reason, not `skip` / `drive only, upload direction`.
- Step 9: `downloaded` is empty. `failed` has an entry for `hello.txt` whose error says the destination is a directory and names `/tmp/qa-285/dirsync/hello.txt`, not a `.gee-sweet-partial-*` file, plus the reserved-name entry from step 1. `dirsync/hello.txt` is still an empty directory and no `.gee-sweet-partial-*` file is in `dirsync/`.
- Step 10: `failed` is empty. `actions` still has the `unsafe_name` entry for the reserved-name *file*, and also `.gee-sweet-partial-0123456789abcdef/hello.txt` as `download`: a folder with the reserved name is synced like any other, with no `unsafe_name` entry for the folder.
- Step 11: raises `[Errno 22] destination exists but isn't a regular file` naming `/tmp/qa-285/probe/probe.md.xlsx`, not Drive's `HttpError 400 … conversion is not supported`. `probe.md.xlsx` is still a FIFO.

**Teardown**
`delete_file` on `{F}`. `rm -rf /tmp/qa-285`.

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 1 (`499aa59`), OAuth, macOS, throwaway `qa-285` folder under `TEST_FOLDER_ID`. New files in `/tmp/qa-285` get group `wheel`; `{G}` was `staff`.
- **Step 1:** `downloaded: ["hello.txt"]`; `failed` one entry for `.gee-sweet-partial-0123456789abcdef`, `name is reserved for this server's temporary download files; not synced`. `sync/` holds only `hello.txt`.
- **Step 2:** `actions`: `unsafe_name` for the temp name (same reason), `skip` (`in sync`) for `hello.txt`.
- **Step 3:** `downloaded: ["hello.txt"]`; `failed` one entry, `… can't be used as a local filename: name is reserved …`. `dl/` holds only `hello.txt`.
- **Steps 4–5:** both returned `size_bytes` 0; `null-link` still → `/dev/null`, no temp file.
- **Step 6:** returned at once with `[Errno 22] destination exists but isn't a regular file`; `pipe` still `prw-r--r--`, no temp file.
- **Step 7:** succeeded; `owned.txt` reads `hello`, group still `staff`.

The case passes. Extra probe: `sync_folder(local_path="/tmp/qa-285/src", direction="upload", dry_run=true)`, where the temp name exists on both sides, reported `skip` / `drive only, upload direction`, which is false, and never mentions the local leftover (sent back on the PR).

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 2 (`a0955ce`), OAuth, macOS, after reconnecting to the fix. Fresh `qa-285` folder and fixtures; steps 1–7 gave the same results as round 1 (`owned.txt` group still `staff`).
- **Step 8:** `.gee-sweet-partial-0123456789abcdef` is `unsafe_name` with the reserved-name reason, no longer `skip` / `drive only`.
- **Step 9:** `downloaded` empty; `failed` has the reserved-name entry and `hello.txt`: `[Errno 21] destination is a directory: '/tmp/qa-285/dirsync/hello.txt'`, with no temp-file name. `dirsync/hello.txt` is still an empty directory, and there's no temp file.
- **Step 10:** `failed` empty; `actions` has `unsafe_name` for the reserved-name file and `.gee-sweet-partial-0123456789abcdef/hello.txt` as `download`, with no `unsafe_name` entry for the folder.

The case passes. Extra probe (sent back on the PR): a Doc exported with `download_file` to a *directory* target holding a FIFO at the export's filename isn't checked before the export. Explicit `local_path=".../explicit.xlsx"` (a FIFO) with `export_format="xlsx"` raised `EINVAL` with no Drive call. `local_path=".../probe/"` with `export_format="xlsx"` (FIFO at `probe/qa-probe.xlsx`) returned Drive's `HttpError 400 … conversion is not supported`, so the export ran first. With `export_format="txt"` (FIFO at `probe/qa-probe.txt`), the call raised `EINVAL`. It runs the same path, so the export had already been fetched by then.

**Result (2026-10-11) ✅ PASS** — Sky, PR #1001 round 3 (`8e5e87d`), OAuth, after reconnecting to the fix. Step 11 only (the fix touches only `download_file`'s directory-target branch); fresh `qa-285` folder.
- **Step 11:** raised `[Errno 22] destination exists but isn't a regular file: '/tmp/qa-285/probe/probe.md.xlsx'`, not Drive's `HttpError 400`. `probe.md.xlsx` is still a FIFO.
- Extra: the same call with `export_format="txt"` (FIFO at `probe/probe.md.txt`) raised the same `EINVAL`. With no blocker, `download_file(local_path="/tmp/qa-285/ok/", export_format="txt")` still wrote `ok/probe.md.txt` (8 B, `probe`).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Under `F2/qa-285/`; new files get group staff, `{G}` = admin. Step 1: downloaded ["hello.txt"], failed one entry for the temp name "name is reserved for this server's temporary download files; not synced"; sync/ only hello.txt. Step 2: `unsafe_name` (same reason) + hello.txt skip. Step 3: downloaded ["hello.txt"], failed "'.gee-sweet-partial-…' can't be used as a local filename: name is reserved …"; dl/ only hello.txt. Steps 4–5: size_bytes 0 each; null-link still → /dev/null. Step 6: returned at once with "[Errno 22] destination exists but isn't a regular file"; pipe still `prw-r--r--`. Step 7: owned.txt reads "hello", group still admin. Step 8: temp name `unsafe_name` with the reserved reason. Step 9: downloaded []; failed = reserved-name entry + hello.txt "[Errno 21] destination is a directory: '…/dirsync/hello.txt'"; dirsync/hello.txt still an empty dir. Step 10: failed []; actions have `unsafe_name` for the file and `.gee-sweet-partial-0123456789abcdef/hello.txt` as download, no folder entry. Step 11: "[Errno 22] destination exists but isn't a regular file: '…/probe/probe.md.xlsx'" (no Drive 400); FIFO intact. No stray `.gee-sweet-partial-*` beyond the planted src file. (My first `ls` raced parallel calls; re-listed after they finished.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — step 1 `downloaded: ["hello.txt"]`, one `failed` "name is reserved for this server's temporary download files; not synced", `sync/` only hello.txt; step 2 `unsafe_name` (same reason) + `skip` hello.txt; step 3 `downloaded: ["hello.txt"]`, one `failed` "… can't be used as a local filename: name is reserved …"; steps 4–5 `size_bytes` 0, `null-link` still → /dev/null; step 6 returned at once with `[Errno 22] destination exists but isn't a regular file`, `pipe` still `prw-r--r--`; step 7 `owned.txt` reads "hello", group still `everyone` (new files get `staff`); step 8 temp name `unsafe_name` with the reserved reason; step 9 reserved-name entry + `hello.txt` "[Errno 21] destination is a directory: '…/dirsync/hello.txt'", dir intact; step 10 `failed` empty, `unsafe_name` for the file and `.gee-sweet-partial-…/hello.txt` as `download`; step 11 raised `[Errno 22] … '…/probe/probe.md.xlsx'` (no Drive HttpError), FIFO intact. No `.gee-sweet-partial-*` left anywhere.

---

## `list_revisions`

### TC-D146: List revisions for a spreadsheet

**Prompt**
> "List the revisions for spreadsheet {SPREADSHEET_ID}"

**Checks**
- Returns a non-empty list of revisions
- Each entry has `revisionId`, `modifiedTime`, `modifiedBy`, `keepForever`
- Most recent revision appears last
- `modifiedTime` values are ISO 8601 timestamps

**Result (2026-09-04) ✅ PASS**
list_revisions on {SPREADSHEET_ID}: 3 revisions, each with revisionId/modifiedTime/modifiedBy/keepForever; chronological ascending (rev 1 → 8 → 31), ISO-8601 timestamps.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Run on my scratch sheet QA-transfer-rev-test-F2 instead of `{SPREADSHEET_ID}` (run-1 rules: don't touch the fixture spreadsheet). Non-empty list (revs 1 → 4, later 1 → 6 → 8), each with revisionId/modifiedTime/modifiedBy/keepForever, ascending, ISO-8601 `Z` timestamps.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — fixture spreadsheet (read only): 22 revisions, each with revisionId/modifiedTime/modifiedBy/keepForever, ascending (1 → 648, newest last), ISO-8601 timestamps.

---

### TC-D147: List revisions for a non-existent file

**Prompt**
> "List revisions for file ID 'invalid_file_id_xyz'"

**Checks**
- Returns a clear API error (404), not an unhandled exception

**Result (2026-09-04) ✅ PASS**
list_revisions('invalid_file_id_xyz') → HttpError 404 "File not found: invalid_file_id_xyz.", surfaced as a clean tool error, no unhandled exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Clean tool error: HttpError 404 "File not found: invalid_file_id_xyz." No unhandled exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — clean tool error: HttpError 404 "File not found: invalid_file_id_xyz.".

---

## `export_revision`

### TC-D148: Export a revision and read a cell range

**Setup:** use a throwaway scratch spreadsheet, not `{SPREADSHEET_ID}`. These writes would change the shared fixture's `Sales!A1`, and both recorded runs already used a scratch sheet.
1. Create a scratch spreadsheet (e.g. `QA-transfer-rev-test`) in a scratch folder with `create_spreadsheet`; note its ID as `{SCRATCH_SHEET_ID}`
2. Write "QA-BEFORE" to its first sheet's A1 using `update_cells`
3. Wait at least 30 seconds (Drive may coalesce rapid writes into a single revision)
4. Write "QA-AFTER" to the same A1
5. Call `list_revisions` on `{SCRATCH_SHEET_ID}` and identify the revision from between the two writes

TC-D149 and TC-D150 reuse this scratch sheet. Trash it once those are done.

> ⚠️ **Known limitation:** Drive's revision API coalesces writes that occur within a short window into a single revision. If no revision holds the "QA-BEFORE" state, the writes coalesced: SKIP and record as environmental. The 30-second pause reduces but does not eliminate this risk; the 2026-09-04 run coalesced after a 40 s wait, and the 2026-10-17 run coalesced too.

**Prompt**
> "Export revision {REVISION_ID} of {SCRATCH_SHEET_ID} and show me the value in range A1"

**Checks**
- Returns `values` with "QA-BEFORE" in A1
- `sheet` matches the first sheet name
- `modifiedTime` matches the revision timestamp from `list_revisions`

**Result (2026-09-04) ⏭️ SKIP**
SKIP(environmental — Drive revision coalescing). Setup: created scratch spreadsheet QA-v090-transfer-rev-test, wrote "QA-BEFORE" to Sheet1!A1:B5, waited 40s, wrote "QA-AFTER" to A1 (~69s after first write). list_revisions still only cut rev 1 (empty baseline) and rev 4 (post-"QA-AFTER") — no revision isolates the "QA-BEFORE" intermediate state, so the "values has QA-BEFORE in A1" check is unverifiable. Matches the TC's own known-limitation clause. The export_revision mechanism itself is confirmed working by TC-D149/D150 below (rev 1 exports as empty, rev 6 exports the populated grid).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Environmental: revision coalescing left the scratch sheet with only 2 revisions.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard F2 on `kai-sa`** — Environmental (Drive revision coalescing, the case's known limitation). Two attempts: QA-BEFORE then QA-AFTER ~36 s later left revs 1 (A1 empty) and 4 (A1 "QA-AFTER"); a second QA-BEFORE → ~90 s wait → QA-AFTER merged into rev 6. No revision holds QA-BEFORE. export_revision itself returned correct sheet/range/modifiedTime for revs 1 and 4.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard D on `kai-sa`** — environmental, per the case's own revision-coalescing clause: scratch sheet `QA-anky-D-rev-test`, "QA-BEFORE" written, ~50 s later "QA-AFTER"; `list_revisions` gave only rev 1 (exports A1 = empty) and rev 4/6 (post-"QA-AFTER"), so no revision holds QA-BEFORE.

---

### TC-D149: Export revision with explicit sheet name

**Setup:** reuse TC-D148's `{SCRATCH_SHEET_ID}`. Add a second sheet with `create_sheet(spreadsheet_id={SCRATCH_SHEET_ID}, title="Sheet2")`, write distinct values (e.g. `S2-A1` …) to `Sheet2!A1:C7` with `update_cells`, then call `list_revisions` and use the newest revision, which includes Sheet2, as `{REVISION_ID}`.

**Prompt**
> "Export revision {REVISION_ID} of {SCRATCH_SHEET_ID}, sheet 'Sheet2', range A1:B5"

**Checks**
- Returns data from Sheet2, not the first sheet
- Range is respected — only rows/columns within A1:B5 returned
- Handles multi-sheet files correctly

**Result (2026-09-04) ✅ PASS**
Added Sheet2 (A1:C7 filled S2-*), new rev 6. export_revision(rev 6, sheet="Sheet2", range="A1:B5") → sheet="Sheet2", values = 5×2 grid [["S2-A1","S2-B1"]..["S2-A5","S2-B5"]] — data from Sheet2 not the first sheet, range respected (C column / rows 6-7 excluded), multi-sheet handled.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Added Sheet2 with S2-A1..C7; newest rev 8. export_revision(rev 8, sheet="Sheet2", range="A1:B5") → sheet "Sheet2", 5×2 S2-A1..S2-B5 (no C column, no rows 6–7).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — after adding Sheet2 (A1:C7 `S2-*`), rev 6 with sheet=Sheet2, range=A1:B5 → `sheet: "Sheet2"`, 5×2 `S2-A1…S2-B5`; column C and rows 6–7 excluded.

---

### TC-D150: Export revision — no range returns all data

**Prompt**
> "Export revision {REVISION_ID} of {SCRATCH_SHEET_ID} with no range filter"

Use TC-D149's `{REVISION_ID}` (the newest revision of TC-D148's scratch sheet).

**Checks**
- Returns all rows and columns of the first sheet
- No error from omitting the range parameter

**Result (2026-09-04) ✅ PASS**
export_revision(rev 6, no range) → sheet="Sheet1", range=null, values = full 5×2 grid [["QA-AFTER","x1"]..["r5c1","r5c2"]]. All rows/cols of first sheet returned, no error from omitting range.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — export_revision(rev 8) → sheet "Sheet1", range null, full 5×2 grid [["QA-AFTER","x1"]..["r5c1","r5c2"]], no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — rev 6, no range → `sheet: "Sheet1"`, `range: null`, full 5×2 grid starting `["QA-AFTER","x1"]`; no error.

---

### TC-D151: Export revision of a non-Sheets file

**Prompt**
> "Export revision {REVISION_ID} of a Google Doc file (not a spreadsheet)"

**Checks**
- Returns a clear error: "No XLSX export available for this revision"
- Does not crash

**Superseded by #959:** a Google Doc revision now exports as Markdown (TC-D344), so this case
checks a file that is neither a Sheet nor a Doc. Run it as:

**Setup:** Create a scratch Google Slides file named `qa-959-slides` in `DRIVE_FOLDER_ID`, and
type one word on its first slide in the Slides UI (Playwright) so it has a revision.

**Tool calls**
1. `list_revisions(file_id="<slides-id>")`, then
   `export_revision(file_id="<slides-id>", revision_id="<last revisionId>")`

**Checks**
- Raises a clear error: "No XLSX or DOCX export available for revision <id>. export_revision
  supports Google Sheets and Google Docs files only."
- Does not crash

**Teardown:** `delete_file(file_id="<slides-id>")`.

The 2026-09-04 Result below predates #959 and tested a Google Doc.

**Result (2026-10-11, PR #988 round 1, `8b223c5`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth). The Slides file was created blank by a scratch-script `files().create(mimeType=presentation)` rather than through the Slides UI; `list_revisions` still listed revision 1. `export_revision` raised exactly "No XLSX or DOCX export available for revision 1. export_revision supports Google Sheets and Google Docs files only." Slides file trashed.

**Result (2026-09-04) ✅ PASS**
export_revision({DOC_ID}, rev 3) → error "No XLSX export available for revision 3. The file may not be a Google Sheets file." Clear error, no crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Slides file created blank by an SA scratch script (as the 2026-10-11 run did, not via the Slides UI); list_revisions gave rev 1; export_revision raised exactly "No XLSX or DOCX export available for revision 1. export_revision supports Google Sheets and Google Docs files only."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — Slides file `qa-959-slides` (made by `upload_local_file(convert=true)` from a pptx, so its revision 1 is the import revision rather than a Slides-UI edit): `export_revision` raised "No XLSX or DOCX export available for revision 1. export_revision supports Google Sheets and Google Docs files only." No crash.

---

### TC-D344: Export two Google Doc revisions as Markdown; the diff shows only the edit (issue #959) ⚠️ requires-oauth

_Was TC-D280 until #1674, when another case kept that ID._

**Background:** The Docs API can't read an old revision, so `export_revision` exports it as DOCX,
imports that into a temporary Doc, and converts it with `get_doc_as_markdown`'s own converter.
Docs folds the latest revision into the next one while editing continues: during #959, edits 90
seconds and 5 minutes later both merged it. A Doc created by Drive import keeps its import
revision separate (#814), so the diff below uses one.

**Setup**
1. `create_doc(title="qa-959-rev", content_format="markdown", content=<below>)` with:
   ````
   # Release Notes

   Intro with **bold**, *italic*, `inline code`, and [external](https://example.com).

   ## Setup

   ```
   pip install thing
   thing --init
   ```

   > A quoted note.

   1. First step
   2. Second step

   - [ ] open task
   - [x] done task

   | Key | Value |
   |-----|-------|
   | a   | 1     |

   ![logo](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)
   ````
   Then `list_revisions(file_id="<rev-id>")` and take the last `revisionId` as R.
2. Write a local `qa-959-diff.md` holding
   `# Notes\n\nIntro with **bold** text.\n\n## Next\n\nClosing paragraph.\n`, then
   `upload_local_file(local_path="<scratch>/qa-959-diff.md", parent_folder_id={FOLDER_ID}, convert=True)`.
   It has to be a Drive import: since #1102 `upload_file` writes the content after creating an
   empty Doc, so its first revision is empty.
   Then `find_in_doc(doc_id="<diff-id>", query="Intro with")` and
   `insert_doc_text(doc_id="<diff-id>", insertions=[{"index": <start_index + 6>, "text": "EDITED "}])`.
3. Wait about a minute, then `list_revisions(file_id="<diff-id>")`: A is the first revision
   (the import), B the last. If only one revision is listed, wait another minute and re-list.

**Tool calls**
1. `export_revision(file_id="<rev-id>", revision_id="<R>")`
2. `get_doc_as_markdown(doc_id="<rev-id>")`
3. `export_revision(file_id="<diff-id>", revision_id="<A>")`
4. `export_revision(file_id="<diff-id>", revision_id="<B>")`
5. `search_files(query="export_revision temp")`

**Checks**
- Call 1's `markdown` has the heading, bold/italic, `` `inline code` ``, a fenced code block, a
  `> ` blockquote, the numbered list, both task items, the table, and the image as
  `![](image:sha256-<16 hex>)`. The result has no `images` key: the temporary Doc's image URLs
  stop serving once it's deleted, so none is returned (PR #988 round 1).
- Call 2's `markdown` equals call 1's except the image line (call 2 has a URL).
- Diffing call 3's `markdown` against call 4's shows exactly one changed line: `Intro with` →
  `Intro EDITED with`.
- Call 5 returns no temporary Doc for `<rev-id>` or `<diff-id>`: each was removed. `search_files`
  also lists trashed files, so a hit from an earlier run is fine if `get_file_metadata` shows
  `trashed: true`.

**Teardown:** `delete_file` on both `<rev-id>` and `<diff-id>`.

**Result (2026-10-11, PR #988 round 1, `8b223c5`) ❌ FAIL (sent back)** — Ran via `mcp-gee-sweet-kit` (OAuth). `qa-959-rev` listed revisions 1 and 5; R=5. `qa-959-diff.md` listed revisions 1 and 2 about 10 seconds after the edit (no wait needed). Call 1's `markdown` had every listed construct and the image as `![](image:sha256-9237fdb37f9592f6)`. Call 2's `markdown` matched it byte for byte except the image line. Calls 3 and 4 differed in exactly one line, `Intro with` → `Intro EDITED with`. Call 5 returned `[]`. **Failed check:** the `images[0].url` from call 1 returned **HTTP 404** both to an anonymous `curl` and to an OAuth-authenticated `AuthorizedSession.get`, while the live Doc's own image URL from call 2 returned 200 `image/png` anonymously. A repeat export, fetched within seconds of the call returning, also returned 404. The temporary Doc's `contentUri` stops serving once that Doc is deleted, so every `images` URL is already dead when the tool returns (contradicts `docs/design/doc-revision-export.md`'s "the URL still serves after the temporary Doc is deleted"). Both Docs trashed.

**Result (2026-10-11, PR #988 round 2, `15d778d`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth). `qa-959-rev` listed revisions 1 and 5; R=5. `qa-959-diff.md` listed 1 and 2 about 10 seconds after the edit. Call 1 returned `revisionId`, `modifiedTime`, `markdown` and no `images` key; `markdown` had every listed construct and the image as `![](image:sha256-9237fdb37f9592f6)` (same hash as round 1). Call 2 matched call 1 byte for byte except the image line. Calls 3 and 4 differed in exactly one line, `Intro with` → `Intro EDITED with`. Call 5 listed no temporary Doc from this pass; its one hit was a temporary Doc from the Dev's 15:15 probe of another Doc, already `trashed: true` (the trash branch working; `search_files` lists trashed files, so the check now says so). Both Docs trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — `qa-959-rev` revisions 1,5 (R=5). Call 1 returned revisionId, modifiedTime, markdown, no `images` key; markdown has the heading, bold/italic, `` `inline code` ``, fenced code, `> ` quote, numbered list, both task items, the table and `![](image:sha256-9237fdb37f9592f6)` (same hash as earlier passes). Call 2 matches call 1 byte for byte except the image line. Calls 3/4 as written: `qa-959-diff.md` via `upload_file(markdown, convert_to_doc)` listed revisions 1 and 4 (the content write merged into the edit), and revision 1 exports as `"\n"` (the empty Doc before content), so the diff isn't one line — stale setup, since #1102 `upload_file` Markdown is written by create_doc's path, not a Drive import. Re-ran calls 3/4 on a real Drive-import Doc (`upload_local_file(convert=True)` of the same .md, same EDITED insert): revisions 1 and 2 differ in exactly one line, `Intro with` → `Intro EDITED with`. Call 5 `search_files("export_revision temp")` → `[]`.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — `qa-959-rev` has revisions 1 and 5; R=5. Call 1 has every listed construct, the image as `![](image:sha256-9237fdb37f9592f6)`, and no `images` key; call 2 matches except the image line. Setup 2 as it was written (`upload_file`) still gives a first revision that exports as `"\n"`, as on 2026-12-05, so it now uses `upload_local_file(convert=True)`: revisions 1 and 2 then differ in exactly one line, `Intro with` → `Intro EDITED with`. Call 5: no files.

---

### TC-D281: Doc revision heading links render as `#slug` and stay stable (issue #959) ⚠️ requires-oauth

**Setup**
1. `create_doc(title="qa-959-links", content_format="markdown", content="# Top\n\n## Setup\n\nFirst.\n\n## Setup\n\nJump here and back here.\n")`
2. Link text to the headings by ID, the way the Docs UI does. No tool sets an ID-only link
   (`style_doc_range`'s `link_url` sets a URL), so use the Docs UI in Playwright (select "Jump",
   Insert link → Headings → the first `Setup`; "back" → the second `Setup`), or a scratch script
   per `CLAUDE.md`'s "MCP restart" note sending `updateTextStyle` with
   `textStyle: {"link": {"headingId": "<id>"}}`. `get_doc_structure(doc_id="<id>")` gives both
   headings' `headingId`s.
3. `list_revisions(file_id="<id>")` and take the last `revisionId`.
4. Make a second Doc, `qa-959-bullet`, the same way (steps 1–2), then turn its first `## Setup`
   into a bulleted list item: `create_paragraph_bullets` over that heading's range (indices from
   `get_doc_structure`). `list_revisions` on it and take the last `revisionId`.

**Tool calls**
1. `export_revision(file_id="<id>", revision_id="<last>")`
2. The same call again.
3. `export_revision(file_id="<bullet-id>", revision_id="<bullet last>")`

**Checks**
- Call 1's `markdown` contains `[Jump](#setup)` and `[back](#setup-1)`, and no
  `docs.google.com` URL.
- Call 2's `markdown` is identical to call 1's.
- Call 3's `markdown` renders the first `Setup` as a heading inside a list item
  (`- ## Setup`) and contains `[Jump](#setup)` and `[back](#setup-1)`: the bulleted heading
  renders as a heading, so it takes a slug (#1302, #1419).

**Teardown:** `delete_file` on both Docs.

**Result (2026-10-11, PR #988 round 1, `8b223c5`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth). Links set by a scratch script (`updateTextStyle` with `link: {headingId}`). Revision 4: both calls returned `[Jump](#setup) here and [back](#setup-1) here.` with no `docs.google.com` URL, byte-identical. **Extra probe (sent back as a review finding):** a second Doc with the first `## Setup` turned into a bulleted list item (`createParagraphBullets`) and the same two links exported as `- Setup\n\n## Setup\n\n[Jump](#setup) here and [back](#setup-1) here.` The bulleted heading renders as a list item, not a heading, but still takes a slug. `#setup` now names the wrong heading and `#setup-1` names none. Both Docs trashed.

**Result (2026-10-11, PR #988 round 2, `15d778d`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth). Links set by a scratch script (`updateTextStyle` with `link: {headingId}`). Calls 1 and 2 (revision 4) both returned `[Jump](#setup) here and [back](#setup-1) here.`, byte-identical, no `docs.google.com` URL. Call 3 (`qa-959-bullet`, revision 5) returned `# Top\n\n- Setup\n\nFirst.\n\n## Setup\n\nJump here and [back](#setup) here.`: the bulleted heading takes no slug and the link to it is dropped. **Extra probe:** a Doc with `## Setup`, then a table whose first cell is a HEADING_2 `Setup`, then a second body `## Setup`; "Jump" linked to the last body heading and "here" to the cell heading. The export was `[Jump](#setup-1) here.`: the cell heading is skipped when counting duplicates (it was `#setup-2` before the fix), and the link to it is dropped. All three Docs trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ❌ FAIL — ornithomimus release pass, shard F2 on `kai-sa`** — Links set by headingId via an SA scratch script. Calls 1 and 2 identical: `[Jump](#setup) here and [back](#setup-1) here.`, no docs.google.com URL (pass). Call 3 (first `## Setup` bulleted): got `- ## Setup` and `[Jump](#setup) here and [back](#setup-1) here.` Expected "Jump" plain and `[back](#setup)`. Since #1302 (PR #1311) a bulleted heading exports as `- ## Setup`, which GitHub does render as a heading with slug `setup`, so the links now point at the right headings; but the export_revision docstring still says a bulleted heading's link is dropped, and the case still expects that. Behavior vs. docs disagree; filed as #1419: the docstring and this case are stale, not the code (Aziz checked against #1302; was: decide whether the docstring/case or the code is wrong).

**Result (2026-11-08, PR #1433 round 1, `a9e5d20`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth) against the rewritten call-3 checks (#1419). The earlier results above checked the old call-3 expectation (link dropped). Links set by a scratch script (`updateTextStyle` with `link: {headingId}`). Calls 1 and 2 (revision 4) both returned `# Top\n\n## Setup\n\nFirst.\n\n## Setup\n\n[Jump](#setup) here and [back](#setup-1) here.\n\n`, byte-identical, no `docs.google.com` URL. Call 3 (`qa-959-bullet`, revision 5) returned `# Top\n\n- ## Setup\n\nFirst.\n\n## Setup\n\n[Jump](#setup) here and [back](#setup-1) here.\n\n`: the bulleted heading renders as a heading inside its item and takes the `#setup` slug. Both Docs trashed.

**Result (2026-11-10) ✅ PASS — v0.9.6 re-run, shard R4 on `kai-sa`** — Against the call-3 checks rewritten for #1419. Links set by headingId with a scratch script. Calls 1 and 2 (revision 4) are byte-identical, `[Jump](#setup) here and [back](#setup-1) here.`, with no docs.google.com URL. Call 3 returned `- ## Setup` and the same two links: the bulleted heading keeps its link. One Drive HTTP 500 on the temp-Doc upload in call 1 succeeded on retry.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Links set by headingId with a scratch script (`updateTextStyle` `link.headingId`, OAuth, from Aziz's worktree). Calls 1 and 2 (revision 4) byte-identical: `# Top\n\n## Setup\n\nFirst.\n\n## Setup\n\n[Jump](#setup) here and [back](#setup-1) here.\n\n`, no docs.google.com URL. Call 3 (`qa-959-bullet`, first Setup bulleted via create_paragraph_bullets, revision 5): `- ## Setup` with `[Jump](#setup)` and `[back](#setup-1)`.

---

### TC-D282: Doc revision `local_path`, and arguments that don't apply to the file's type (issue #959) ⚠️ local-filesystem ⚠️ requires-oauth

**Setup:** `mkdir -p /tmp/qa-959` (before #990, a `local_path` naming a missing directory, even
with a trailing `/`, was written as a file of that name; TC-D288 covers the missing-directory case).
`create_doc(title="qa-959-args", content="<p>Saved to disk</p>")`, then
`list_revisions` on it and on `TEST_SPREADSHEET_ID`, taking each one's last `revisionId`.

**Tool calls**
1. `export_revision(file_id="<doc-id>", revision_id="<doc rev>", local_path="/tmp/qa-959/")`
2. `export_revision(file_id="<doc-id>", revision_id="<doc rev>", range="A1:B2")`
3. `export_revision(file_id="<TEST_SPREADSHEET_ID>", revision_id="<sheet rev>", local_path="/tmp/qa-959/")`
4. `export_revision(file_id="<TEST_SPREADSHEET_ID>", revision_id="<sheet rev>", range="A1:B2")`
5. `export_revision(file_id="<doc-id>", revision_id="999999")`
6. `export_revision(file_id="<doc-id>_WRONG", revision_id="<doc rev>")`
7. `export_revision(file_id="<doc-id>", revision_id="<doc rev>", local_path="/etc/hosts/x.md")`,
   then `search_files(query="export_revision temp")`

**Checks**
- Call 1 returns `local_path` ending `/tmp/qa-959/<doc-id>-r<doc rev>.md`, `bytes_written`,
  `revisionId`, `modifiedTime`, and no `markdown` or `images`. The file holds raw Markdown
  (`Saved to disk`), not JSON.
- Call 2 raises "…is a Google Doc; range and sheet apply only to Google Sheets."
- Call 3 raises "…is a Google Sheet; local_path applies only to Google Docs."
- Call 4 returns `sheet`, `range`, and `values` exactly as before #959.
- Call 5 raises "Revision 999999 of <doc-id> not found…call list_revisions again…".
- Call 6 raises Drive's own 404 ("File not found: <doc-id>_WRONG"), not the merged-revision
  message (PR #988 round 1).
- Call 7 raises `local_path "/etc/hosts/x.md" has a non-directory path component at
  "/etc/hosts"`, and `search_files` finds no temporary Doc for `<doc-id>`: the destination is checked
  before the export (PR #988 round 1).

**Teardown:** remove `/tmp/qa-959/`; `delete_file(file_id="<doc-id>")`.

**Result (2026-10-11, PR #988 round 1, `8b223c5`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth). The first attempt at call 1 ran without `/tmp/qa-959` existing and wrote a 15-byte *file* named `/tmp/qa-959` (`local_path: "/tmp/qa-959"`); that comes from the shared `write_capped_result_to_disk`, which this PR doesn't touch, so it's ticketed separately and the setup now creates the directory. Rerun with the directory present: call 1 returned `local_path` `/tmp/qa-959/<doc-id>-r3.md`, `bytes_written: 15`, `revisionId`, `modifiedTime`, `images: []`, no `markdown`; the file held `Saved to disk\n\n`, raw Markdown. Calls 2, 3, and 5 raised the expected messages. Call 4 returned `sheet: "Sales"`, `range: "A1:B2"`, `values: [["Product", null], ["Widget", 100]]`. **Extra probe (sent back as a review finding):** `file_id="<doc-id>_WRONG"` raised the same "Revision 3 of … not found. Drive merges a recent revision…" message, misdiagnosing a bad file ID as a merged revision.

**Result (2026-10-11, PR #988 round 2, `15d778d`) ✅ PASS** — Ran via `mcp-gee-sweet-kit` (OAuth), `/tmp/qa-959` created first. Call 1 returned `local_path` `/tmp/qa-959/<doc-id>-r3.md`, `bytes_written: 15`, `revisionId`, `modifiedTime`, and no `markdown` or `images`; the file held `Saved to disk\n\n`. Calls 2, 3, and 5 raised the expected messages. Call 4 returned `sheet: "Sales"`, `range: "A1:B2"`, `values: [["Product", null], ["Widget", 100]]` (revision 342). Call 6 raised Drive's own `HttpError 404 … "File not found: <doc-id>_WRONG."`, not the merged-revision message. Call 7 raised `local_path '/etc/hosts/x.md' has a non-directory path component at '/etc/hosts'`, and `search_files` found no temporary Doc for `<doc-id>` (only the earlier trashed one noted in TC-D344). Doc trashed, `/tmp/qa-959` removed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — SA in the Shared Drive; local dir was my scratch `F2/qa-959/` (pre-created) and the Sheet calls used my scratch sheet (rev 8), not `TEST_SPREADSHEET_ID`. Call 1 → local_path `…/qa-959/<doc-id>-r3.md`, bytes_written 15, revisionId, modifiedTime, no markdown/images; file is raw "Saved to disk\n\n". Call 2 "…is a Google Doc; range and sheet apply only to Google Sheets." Call 3 "…is a Google Sheet; local_path applies only to Google Docs." Call 4 sheet/range/values 2×2. Call 5 "Revision 999999 of <doc-id> not found… call list_revisions again…". Call 6 Drive 404 "File not found: <doc-id>_WRONG." Call 7 "local_path '/etc/hosts/x.md' has a non-directory path component at '/etc/hosts'"; search_files("export_revision temp") → [].

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Used scratch `O/qa-959/` (pre-created) instead of /tmp; Sheet calls read `TEST_SPREADSHEET_ID` rev 648 (read-only). Call 1 → local_path `…/qa-959/<doc-id>-r3.md`, bytes_written 15, revisionId, modifiedTime, no markdown/images; file is raw `Saved to disk\n\n`. Call 2 "…is a Google Doc; range and sheet apply only to Google Sheets." Call 3 "…is a Google Sheet; local_path applies only to Google Docs." Call 4 sheet `Sales`, range `A1:B2`, values `[["Product","Q1"],["Widget",100]]`. Call 5 "Revision 999999 of <doc-id> not found. Drive merges a recent revision… call list_revisions again…". Call 6 Drive's HttpError 404 "File not found: <doc-id>_WRONG.". Call 7 "local_path '/etc/hosts/x.md' has a non-directory path component at '/etc/hosts'"; search_files("export_revision temp") → [].

---

### TC-D283: A service account (Content manager) exports a Doc revision; the temporary Doc is trashed (issue #959)

**Background:** A Content manager on a Shared Drive can trash but not permanently delete (#876),
so the temporary Doc is trashed instead. Use the `mcp-gee-sweet-sa` server, whose default folder
is the Shared Drive.

**Setup:** On the SA server, `create_doc(title="qa-959-sa", content="<p>SA revision</p>")`, then
`list_revisions(file_id="<id>")` and take the last `revisionId`.

**Tool calls**
1. `export_revision(file_id="<id>", revision_id="<last>")` on the SA server
2. `search_files(query="export_revision temp")` on the SA server

**Checks**
- Call 1 returns `markdown` containing `SA revision` and no `warning`.
- Call 2 finds no live file. If the client can show trashed files, the temporary Doc is in the
  Shared Drive's trash.

**Teardown:** `delete_file(file_id="<id>")` on the SA server.

**Result (2026-10-11, PR #988 round 1, `8b223c5`) ⏭️ SKIP** — Not run: a lane QA session may call only its own `mcp-gee-sweet-kit` server, and the case needs `mcp-gee-sweet-sa`. Pending for a release pass (Aziz may use the `-sa` slot). The trash branch is unit-tested only so far.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Run on `kai-sa` (SA, Shared Drive default folder) rather than `mcp-gee-sweet-sa`. export_revision → markdown "SA revision\n\n", no `warning`. search_files("export_revision temp") → no live file (trash view not available to this client).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `create_doc("qa-959-sa", "<p>SA revision</p>")` in the run folder; `export_revision(rev 3)` → `markdown: "SA revision\n\n"`, no `warning`; `search_files("export_revision temp")` → `files: []`.

---

### TC-D288: `export_revision` — a trailing-slash `local_path` naming a missing directory creates it, not a file (issue #990) ⚠️ local-filesystem ⚠️ requires-oauth

Reproduces PR #988 round 1's observation: with the directory absent, `local_path="<dir>/"`
wrote a 15-byte *file* named after it. Uses `/tmp/qa-990-rev`, not TC-DOC218's `/tmp/qa-990`, so
parallel shards don't delete each other's scratch dir.

**Setup:** `rm -rf /tmp/qa-990-rev`. `create_doc(title="qa-990", content="<p>Saved to disk</p>")`, then
`list_revisions(file_id="<doc-id>")` and take the last `revisionId`.

**Tool calls**
1. `export_revision(file_id="<doc-id>", revision_id="<doc rev>", local_path="/tmp/qa-990-rev/")`

**Checks**
- Call 1 returns `local_path` `/tmp/qa-990-rev/<doc-id>-r<doc rev>.md`, not `/tmp/qa-990-rev`.
- `/tmp/qa-990-rev` is a directory (`test -d`), and the `.md` file in it holds `Saved to disk`.

**Teardown:** `rm -rf /tmp/qa-990-rev`; `delete_file(file_id="<doc-id>")`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 1 (`12bd36a`).** Ran under this job's scratch dir instead of `/tmp`. With the directory absent, call 1 returned `local_path` `<dir>/<doc-id>-r3.md`, `bytes_written` 15; `<dir>` is a directory and the file holds `Saved to disk`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 2 (`695d0f9`).** Same as round 1: call 1 returned `<dir>/<doc-id>-r3.md`, `bytes_written` 15; `<dir>` is a directory holding `Saved to disk`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 3 (`290f5bc`).** Ran under this job's scratch dir instead of `/tmp`. Call 1 returned `<dir>/<doc-id>-r3.md`, `bytes_written` 15; `<dir>` is a directory holding `Saved to disk`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 1 (`5994843`).** Regression check of the OAuth (user-identity) temporary-Doc path through the live tool. Ran under this job's scratch dir instead of `/tmp`. Call 1 returned `<dir>/<doc-id>-r3.md`, `bytes_written` 15, with no `warning`; `<dir>` is a directory holding `Saved to disk`. Afterward, `search_files(query="export_revision temp")` found no copy from this run, only one older Shared Drive copy dated 2026-10-11.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 4 (`8ba9194`), after `/mcp reconnect`.** Ran under this job's scratch dir. Call 1 returned `<dir>/<doc-id>-r3.md`, `bytes_written` 15, with no `warning`; `<dir>` is a directory holding `Saved to disk`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 6 (`f05bd0e`), after `/mcp reconnect`.** Same as round 4: call 1 returned `<dir>/<doc-id>-r3.md`, `bytes_written` 15, with no `warning`; `<dir>` holds `Saved to disk`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — SA in the Shared Drive; used `F2/qa-990-rev/` (absent beforehand) instead of /tmp. Returned local_path `…/qa-990-rev/<doc-id>-r3.md`; `test -d` confirms a directory; the .md holds "Saved to disk". Cleaned up.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Used scratch `O/qa-990-rev/` (absent beforehand) instead of /tmp. Returned local_path `…/qa-990-rev/<doc-id>-r3.md`, bytes_written 15; `test -d` confirms a directory; the .md holds `Saved to disk`. Cleaned up.

---

### TC-D290: `export_revision` — for a user identity the temporary Doc goes in My Drive root, not the default folder (issue #989) ⚠️ requires-oauth

**Background:** The temporary Doc holds the revision's full content. Before #989 it was created in
the default folder, so with `DRIVE_FOLDER_ID` on a Shared Drive every member of that drive could
open it while the export ran. A user identity now creates it in My Drive root. A service account,
which has no My Drive storage, still uses the default folder. The temporary Doc is removed before
`export_revision` returns, so no tool call can see its parent afterward. The script runs this
checkout's real `export_revision` against a scratch Doc and reads the temporary Doc's parents just
before removal. It prints booleans only.

**Setup:** `src/mcp_gee_sweet/.env` in the checkout under test has an OAuth token and
`DRIVE_FOLDER_ID` set to a Shared Drive folder.

**Tool calls**
1. `uv run python scripts/qa_revision_temp_doc_parent.py --identity user`
2. `uv run python scripts/qa_revision_temp_doc_parent.py --identity service-account`

**Checks**
- Both calls print `DRIVE_FOLDER_ID set: True`, `markdown: 'probe 989\n'`, and `warning: None`.
- Call 1 prints `temp Doc in My Drive root: True`, `temp Doc in DRIVE_FOLDER_ID: False`, and
  `temp Doc in a Shared Drive: False`.
- Call 2 prints `temp Doc in My Drive root: False`, `temp Doc in DRIVE_FOLDER_ID: True`, and
  `temp Doc in a Shared Drive: True`.

**Teardown:** None. The script deletes its scratch Doc, and `export_revision` removes the temporary
Doc.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 1 (`5994843`).** Call 1 was run twice and call 2 once. Every run printed `DRIVE_FOLDER_ID set: True`, `markdown: 'probe 989\n'`, and `warning: None`. Call 1 printed My Drive root `True`, DRIVE_FOLDER_ID `False`, Shared Drive `False`. Call 2 printed My Drive root `False`, DRIVE_FOLDER_ID `True`, Shared Drive `True`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 2 (`77960a6`).** The fix commit changes docs only. Ran each call once, with output identical to round 1: `probe 989\n` and no warning on both. Call 1 put the copy in My Drive root only, and call 2 put it in `DRIVE_FOLDER_ID` on the Shared Drive.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 4 (`8ba9194`).** Re-run because `8ba9194` changes how `export_doc_revision_markdown` renders a create error. Each call ran once, with output identical to round 2: `probe 989\n` and no warning on both, and the same folder placement for each identity.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 5 (`28508e5`).** Re-run with the script's new `try/finally` cleanup and imported `_GOOGLE_DOC_MIME`. Each call ran once, with output identical to round 4.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 6 (`f05bd0e`).** Re-run after the develop merge. Each call ran once, with output identical to round 4.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 7 (`6ae08b8`).** Each call ran once, with output identical to round 4.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a second OAuth identity.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard F2 on `kai-sa`** — Call 2 (`--identity service-account`, Aziz's worktree): DRIVE_FOLDER_ID set True, markdown 'probe 989\n', warning None, My Drive root False, DRIVE_FOLDER_ID True, Shared Drive True — all as expected. Call 1 (`--identity user`) not run: it writes a scratch Doc into the OAuth user's My Drive, outside this shard's identity and the approved Shared-Drive scope — deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — Script run from Aziz's worktree with its own OAuth token in place. Call 1 (`--identity user`): DRIVE_FOLDER_ID set True, markdown 'probe 989\n', warning None, My Drive root True, DRIVE_FOLDER_ID False, Shared Drive False. Call 2 (`--identity service-account`): same first three lines, then My Drive root False, DRIVE_FOLDER_ID True, Shared Drive True. Script removed its scratch Doc.

---

### TC-D291: A quota-exceeded error says "storage is full" to a user identity and keeps the service-account text for a service account (issue #1009) (unit test)

**Background:** Every `storageQuotaExceeded` site rendered `_SA_QUOTA_ERROR` ("Service accounts
cannot create or copy files in personal Drive… Use OAuth or ADC auth"), whatever the identity. A
user whose own My Drive was full was told to switch to OAuth and never told the storage was full.
#989 made this more reachable: `export_revision` now creates its temporary Doc in a user
identity's My Drive root. Every site now renders `tools/drive/__init__.py`'s
`_quota_error_text(drive_service)`, which picks the text from the service's own credentials (the
same check that sets `is_service_account_identity`). A quota error can't be forced against the real
Drive API (a QA account's My Drive isn't full), the same constraint as TC-D249–TC-D252, so the
error paths are unit-tested only.

**Checks (unit test)**
- `tests/test_docs_revision_export.py::TestDocRevisionExport::test_quota_error_on_import_matches_identity`:
  `export_revision`'s temporary-Doc import gets `_USER_QUOTA_ERROR` for a user identity and
  `_SA_QUOTA_ERROR` for a service account.
- User-identity tests for the other site families:
  `tests/drive/test_files.py::TestQuotaErrors::test_user_identity_quota_says_storage_is_full`
  (`create_spreadsheet`, `copy_file`),
  `tests/drive/test_transfer.py::TestUploadLocalFileCore::test_quota_exceeded_for_user_identity_says_storage_is_full`,
  `tests/drive/test_transfer.py::TestSyncFolderConvertMarkdown::test_upload_create_quota_failure_uses_friendly_message`
  (both identities), `tests/test_docs_content.py::TestCreateDoc::test_quota_exceeded_for_user_identity_says_storage_is_full`,
  and `tests/test_docs_images.py::TestUploadAndShareImage::test_quota_exceeded_error_matches_identity`
  (both identities).
- Regression: the existing service-account quota tests pass with their mocked service given
  service-account credentials (`tests/fakes.py::as_service_account`).
- Identity detection on real services, from a fresh interpreter in the checkout under test:
  `_quota_error_text` on a Drive service built from this checkout's OAuth token returns
  `_USER_QUOTA_ERROR`. On one built from a `service_account.Credentials` (a throwaway local key is
  enough, since `build()` makes no network call) it returns `_SA_QUOTA_ERROR`.
- Live service-account quota error, from a fresh interpreter: a Drive service built from
  `auth._service_account_creds()` calls `files().create()` with a small media body and no `parents`. A service account
  has no My Drive storage, so Drive returns a real 403 `storageQuotaExceeded`. (Without a media body, a create of a non-Google
  type succeeds and leaves an empty file behind; a create of a Google Doc still gets the 403.)
  `tools/http_errors.py`'s `is_storage_quota_error` is `True` for it, and `_quota_error_detail(e, service)` returns
  `_SA_QUOTA_ERROR`. Only the user-identity error can't be forced live.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 4 (`8ba9194`).** The full suite passed (2772 passed, 3 skipped), including every unit test listed above. Identity detection on real services: the OAuth-built service gave the user text, and one built from the configured service-account credentials gave the SA text. Live SA quota: `create()` with no parents returned 403 `storageQuotaExceeded`, `_is_quota_error` was `True`, and the rendered text equaled `_SA_QUOTA_ERROR`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 5 (`28508e5`).** `_is_quota_error` now lives in `tools/drive/__init__.py`, and no inline `storageQuotaExceeded` check remains under `src/`. The suite passed (2772 passed, 3 skipped), and ruff is clean. Same live checks as round 4, all passing: the OAuth service gave `_USER_QUOTA_ERROR` (now worded "storage is full for this destination: your My Drive, or the Shared Drive's organization storage"). A real SA 403 `storageQuotaExceeded` made the shared `_is_quota_error` return `True`, and it rendered `_SA_QUOTA_ERROR`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 6 (`f05bd0e`, after the develop merge onto #916).** `_is_quota_error` is gone. Every site now checks with `tools/http_errors.py`'s `is_storage_quota_error`, and no inline `storageQuotaExceeded` check remains under `src/`. I updated the live-check step above to name that helper. The suite passed (2777 passed, 3 skipped), and ruff is clean. Live: the OAuth service gave `_USER_QUOTA_ERROR`. A real SA 403 `storageQuotaExceeded` made `is_storage_quota_error` return `True`, and `_quota_error_detail(e, service)` rendered `_SA_QUOTA_ERROR`.

**Result (2026-10-12) ✅ PASS — Kit, PR #1006 round 7 (`6ae08b8`).** `_SA_QUOTA_ERROR` is reworded. It now says a service account can create files only in a Shared Drive, says to target one or authenticate as a user, and notes that an existing Shared Drive destination's organization storage is full. The suite passed (2777 passed, 3 skipped), ruff is clean, and `gen_tool_docs.py` leaves no diff. Live: the OAuth service gave `_USER_QUOTA_ERROR`. A real SA 403 `storageQuotaExceeded` made `is_storage_quota_error` return `True`, and it rendered the new `_SA_QUOTA_ERROR` text verbatim.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — All named unit tests pass (revision-export, test_files, transfer, docs_content, docs_images quota tests). Fresh interpreter in Aziz's worktree: OAuth-built service → `_USER_QUOTA_ERROR`, SA-built → `_SA_QUOTA_ERROR`. Live SA quota: the case's literal step (`files().create()` with no `parents`, metadata only) did NOT fail — it created a 0-byte file in the SA's My Drive root (storageQuota limit 0, usage 0); I deleted it at once. With a 5-byte media body the same create returned 403 `storageQuotaExceeded`, `is_storage_quota_error` True, `_quota_error_detail(e, service) == _SA_QUOTA_ERROR`. Stale wording: the live step needs a media body (a metadata-only create succeeds for an SA).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard D on `kai-sa`** — the six named unit tests pass (9 passed), as does every `-k quota` test (35 passed); a fresh-interpreter SA-built Drive service gives `_quota_error_text == _SA_QUOTA_ERROR`. Not run: the OAuth-token identity check (needs OAuth, deferred to Aziz). Didn't reproduce: the "live SA quota error". `files().create()` with no `parents` **succeeded**: a 0-byte `qa-d291-probe.txt` landed in the SA's own root. So Drive no longer returns 403 `storageQuotaExceeded` for a metadata-only create, and the case's premise is stale. I permanently deleted the probe file.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — The quota unit tests pass. Identity text is right for both real services. `files().create()` with a media body and no `parents` as the service account: 403 `storageQuotaExceeded`, `is_storage_quota_error` True, detail `_SA_QUOTA_ERROR`. Wording sent back on PR #1953: a metadata-only create succeeds only for a non-Google type (`text/plain` or none); with the Google Doc type it gets the same 403, as `run.md`'s snippet says. Probes deleted.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 2 (Rio) @ 1c32ef2e, `mcp-gee-sweet-rio` (OAuth)** — Reworded sentence only, checked against round 1's probes as the service account: a create without a media body succeeded for `text/plain` and for no MIME type, and got the 403 for a Google Doc. Not re-run this round.

---

### TC-D287: `sync_folder` — a `result_local_path` over an existing file is refused before any transfer (PR #1000 QA round 1, issue #990) ⚠️ local-filesystem

Before the fix, a real sync ran every upload and download, then failed at the final manifest
write, and the error named `local_path` (`sync_folder`'s other parameter).

**Setup:** `rm -rf /tmp/qa-990-sync && mkdir -p /tmp/qa-990-sync/src && printf 'upload me' > /tmp/qa-990-sync/src/a.txt && printf 'keep me' > /tmp/qa-990-sync/blocker`.
`create_folder(name="qa-990-sync")`, note the returned ID as `<folder-id>`.

**Tool calls**
1. `sync_folder(folder_id="<folder-id>", local_path="/tmp/qa-990-sync/src", direction="upload", result_local_path="/tmp/qa-990-sync/blocker/")`
2. `list_files(folder_id="<folder-id>")`
3. `sync_folder(folder_id="<folder-id>", local_path="/tmp/qa-990-sync/new/deep/sync", result_local_path="/tmp/qa-990-sync/blocker/")`

**Checks**
- Call 1 raises `result_local_path "/tmp/qa-990-sync/blocker/" has a non-directory path component
  at "/tmp/qa-990-sync/blocker"; result_local_path ends in a path separator…`. The message names
  `result_local_path` throughout, never `local_path`.
- Call 2 returns no files: `a.txt` was not uploaded (a real, non-`dry_run` sync).
- `/tmp/qa-990-sync/blocker` still holds `keep me`.
- Call 3 raises the same error, and `/tmp/qa-990-sync/new` doesn't exist: the missing `local_path`
  isn't created for a refused call (PR #1000 QA round 2).

**Teardown:** `rm -rf /tmp/qa-990-sync`; `delete_file(file_id="<folder-id>")`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 2 (`695d0f9`).** Ran under this job's scratch dir instead of `/tmp`. Call 1 raised "result_local_path '<dir>/blocker/' has a non-directory path component at '<dir>/blocker'; result_local_path ends in a path separator or '.'…", naming `result_local_path` throughout. Call 2 returned `[]`, and `blocker` still holds `keep me`. Probe outside the case (sent back): the same call with a missing `local_path` of `<dir>/new/deep/sync` raised the same error but had already created `new/deep/sync`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 3 (`290f5bc`).** Ran under this job's scratch dir instead of `/tmp`. Call 1 raised the `result_local_path` error, call 2 returned `[]`, and call 3 raised the same error with no `new/` directory created. `blocker` still holds `keep me`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Under my scratch `F2/qa-990-sync/` instead of /tmp. Call 1 raised "result_local_path '…/blocker/' has a non-directory path component at '…/blocker'; result_local_path ends in a path separator or '.', which makes it a directory target. …" (no bare `local_path`). Call 2: list_files []. blocker still "keep me". Call 3 raised the same error; `new/` doesn't exist.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 raised "result_local_path '…/blocker/' has a non-directory path component at '…/blocker'; result_local_path ends in a path separator or '.', …" (names `result_local_path` only); call 2 `list_files` empty (a.txt not uploaded); blocker still "keep me"; call 3 same error and `qa-990-sync/new` not created.

---

### TC-D256: `download_folder`'s `progress_unit='bytes'` feeds byte totals into the structured progress fields, with a file-count fallback when sizes aren't fully known (issue #741) ⚠️ local-filesystem

**Background:** TC-D255 (#352) confirmed the message text carries bytes-transferred-so-far as supplementary context, but the structured `progress`/`total` fields passed to `ctx.report_progress()` stayed file-count-based unconditionally — a client rendering a progress bar from those fields alone (not parsing message text) sees the same one-tick-per-file granularity regardless of individual file size. #741's maintainer decision: keep file-count as the default (`progress_unit='files'`), but add an opt-in `progress_unit='bytes'` so a caller can request byte-based structured fields when every candidate's size is known upfront (same `bytes_total_known` gate TC-D255's message-fallback logic already uses) — falling back to file-count when it isn't, since there's no reliable byte total to report against then. `sync_folder` is explicitly out of scope for this decision (recursive descent never has a full upfront size list). Unit-tested deterministically against a mocked `ctx` in `tests/drive/test_transfer.py::TestDownloadFolder::test_progress_unit_bytes_reports_byte_totals_when_sizes_known`/`test_progress_unit_bytes_falls_back_to_files_when_sizes_unknown`; this live check confirms both branches against a real API call.

**Note:** Same protocol-level caveat as TC-D199/TC-D255 — `notifications/progress` isn't part of the tool's JSON response, so visibility depends on whether this QA client sets a `progressToken`. If it doesn't, this check can only confirm both calls still complete normally with `progress_unit` accepted as a parameter.

**Setup**
Create a scratch Drive folder with 2 non-Workspace files of known, distinct sizes (e.g. 5 and 7 bytes) for the first call. For the second call, create a separate scratch folder containing one non-Workspace file and one Google Doc (Workspace file, unknown export size upfront).

**Tool calls**
1. `download_folder(folder_id="<scratch-folder-1-id>", local_path="/tmp/qa-741-bytes/", progress_unit="bytes")`
2. `download_folder(folder_id="<scratch-folder-2-id>", local_path="/tmp/qa-741-fallback/", export_format="pdf", progress_unit="bytes")`

**Checks**
- Call 1: completes normally, `downloaded` contains both files, `size_bytes` matches the real total (12). If progress notifications are visible in the client: the structured `progress`/`total` values reflect bytes transferred/expected (e.g. 5/12 then 12/12), not file counts (1/2, 2/2)
- Call 2: completes normally despite the Workspace file's unknown upfront size. If progress notifications are visible in the client: the structured `total` value is 2 (file count), not a byte total — confirming the fallback fires instead of reporting an inaccurate/missing byte denominator

**Teardown**
Remove `/tmp/qa-741-bytes/` and `/tmp/qa-741-fallback/`; trash both scratch Drive folders.

**Result (2026-09-14) ✅ PASS** Ran against two fresh scratch folders (2 binary files of 5/7 bytes; 1 binary file of 3 bytes + 1 Google Doc export). Call 1: `downloaded=["qa-741-a.txt","qa-741-b.txt"]`, `size_bytes=12` (matches real total), files landed on disk with correct sizes. Call 2: `downloaded=["qa-741-c.txt","qa-741-doc.pdf"]`, `size_bytes=30588`, completed normally despite the Workspace file's unknown upfront size — fallback path didn't error. Structured `progress`/`total` values not visible (this client sets no `progressToken`, same caveat as TC-D199/TC-D255). Both scratch folders trashed as teardown.

Code review (`/code-review high`) separately surfaced 2 blocking findings on this PR's own new code, sent back to Dev (not covered by the setup above, since it's a happy-path case with no failing candidate): (1) byte-mode structured progress never reached full completion if any candidate failed — `bytes_completed` only advanced on success while `total_bytes_expected` summed every candidate's declared size regardless of outcome; (2) a comment directly above the fix's own new code was left claiming progress/total stay file-count-based unconditionally, now false.

**Re-verification (2026-09-14, fix `1788f82`) ✅ PASS** — Added a separate `bytes_accounted` counter that advances by each candidate's declared size on every outcome (success or fail), matching file-count mode's existing full-completion guarantee; stale comment corrected. New unit test (`test_progress_unit_bytes_reaches_full_total_even_when_a_candidate_fails`) covers a 2-candidate batch (sizes 5/7) where the second fails — asserts the final `report_progress` call reports `12/12`, not stuck below total. `tests/drive/test_transfer.py -k "download_folder or progress_unit"` (3 tests) passes. The happy-path live calls above were re-run post-`/mcp reconnect` with identical results (`size_bytes=12` / `size_bytes=30588`); the failing-candidate scenario itself isn't practical to force against a real Drive API call, so it's covered by the new deterministic unit test rather than live.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Results correct; progress notifications aren't visible in this client.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1 (5 B + 7 B files): downloaded both, size_bytes 12, files on disk 5/7 bytes. Call 2 (3 B file + Google Doc, export pdf): downloaded qa-741-c.txt and qa-741-doc.pdf, size_bytes 13282, no error. Not run: the structured progress/total checks — this client sets no progressToken, so notifications aren't visible (same as 2026-10-17).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard D on `kai-sa`** — call 1 (f5.txt 5 B + f7.txt 7 B) completed: both downloaded, `size_bytes` 12; call 2 (`dl-mixed`, two Workspace files + binaries, export_format=pdf) completed normally, `failed: []`. Not run: the structured progress/total checks (no progressToken in this client).

---

### TC-D264: `upload_local_folder(convert=True)` — an unrelated file sharing a local file's extension-stripped stem is reported as `skipped_unverified`, not passed off as its converted duplicate (issue #769) ⚠️ local-filesystem

**Background:** `upload_local_folder`'s `convert=True` skip check also looks up the local file's extension-stripped stem (`p.stem`), since Drive's import conversion strips the extension from some converted types' display name (TC-D243). Before #769 that stem lookup matched on name+mimeType alone, so an **unrelated** Sheet literally named `report` made a never-uploaded local `report.csv` land in plain `skipped`. Now every `convert=True` upload stamps a `geeSweetConvertSource` Drive `properties` marker recording its source filename. A stem match counts as "ours" (plain `skipped`) only when that marker names the local file. An unmarked stem match (an unrelated file, or a conversion from before the marker existed) is still skipped but reported under the new `skipped_unverified` list. A stem match marked with a *different* source file uploads normally. Full-name (`p.name`) matches are unchanged. The per-branch logic is unit-tested in `tests/drive/test_transfer.py::TestUploadLocalFolder`. This live check confirms the real Drive API round-trips the marker through `files().list(fields=...properties...)`.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}`. In it, create a Google Sheet named exactly `report` directly (e.g. `create_spreadsheet(title="report", folder_id={FOLDER_ID})`), not via an upload tool. Locally, create `/tmp/qa-folder-264/report.csv` (any CSV content) and `/tmp/qa-folder-264/fresh.csv`.

**Tool calls**
1. `upload_local_folder(local_path="/tmp/qa-folder-264/", parent_folder_id={FOLDER_ID}, convert=True)`
2. `upload_local_folder(local_path="/tmp/qa-folder-264/", parent_folder_id={FOLDER_ID}, convert=True)` (again, unchanged)
3. `get_file_metadata` on the Sheet created from `fresh.csv` in call 1

**Checks**
- Call 1: `uploaded == ["fresh.csv"]`, `skipped == []`, and `skipped_unverified` holds exactly one entry with `name: "report.csv"`, `matched_name: "report"`, and a `reason` containing "unverified". Nothing is created for `report.csv`.
- Call 2: `skipped == ["fresh.csv"]` (verified via the marker call 1 stamped, even though Drive shows its name as `fresh`), `uploaded == []`, and `report.csv` is still the only `skipped_unverified` entry.
- `list_files` on `{FOLDER_ID}` shows exactly 2 files: the hand-made `report` Sheet and one `fresh` Sheet. No duplicates.
- Call 3 (or a scratch-script `files().get(fields="properties")` if `get_file_metadata` doesn't surface `properties`): the `fresh` Sheet carries `properties.geeSweetConvertSource == "fresh.csv"`.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-folder-264/`.

**Result (2026-09-24, PR #800 round 1, `28436cf`) ❌ FAIL (sent back)** — Ran via `mcp-gee-sweet-sky` against a fresh isolated child folder. The case's own checks all passed. Call 1 returned `uploaded: ["fresh.csv"]`, `skipped: []`, and one `skipped_unverified` entry `{name: "report.csv", matched_name: "report", reason: "name-only match, unverified: ..."}`. Call 2 returned `skipped: ["fresh.csv"]` with the same single `skipped_unverified` entry. `list_files` showed only the hand-made `report` plus one `fresh`. A scratch-script `files().get(fields="properties")` showed `fresh` carrying `{"geeSweetConvertSource": "fresh.csv"}`. Unit tests: `tests/drive/test_transfer.py` 150/150 passed. Two further live probes during the same pass failed, so the round is sent back:
- **124-byte property cap (regression).** `upload_local_file(convert=True)` on a local `.csv` with a 118-byte filename (`geeSweetConvertSource` key 21 bytes, 139 bytes total) returned `HttpError 403 propertyLengthLimitExceeded` ("Properties and app properties are limited to 124 bytes in UTF-8 encoding, counting both the key and the value"). Before this PR, a non-`.md` conversion stamped no property and succeeded. Worse, **Drive still created the Sheet** (no `properties`, confirmed via `files().get`), but the tool reported only `{"error": ...}` with no `fileId`, leaving an untracked orphan. The `.md` path has always had the same exposure with its 29-byte key.
- **Single-file path ignores the new marker.** After call 2, `upload_local_file("/tmp/qa-folder-264/fresh.csv", convert=True)` against the same folder created a **second** `fresh` Sheet (`skipped: false`), even though an existing `fresh` was marked `geeSweetConvertSource: "fresh.csv"`. `_upload_local_file`'s skip check still queries `name='fresh.csv'` only. This is pre-existing, but the two paths now decide existence differently, contrary to #514's shared-helper intent.

Fixture folder trashed and local dirs removed as teardown.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1: uploaded ["fresh.csv"], skipped [], one skipped_unverified {name "report.csv", matched_name "report", reason "name-only match, unverified: ..."}. Call 2: skipped ["fresh.csv"], uploaded [], same single skipped_unverified. list_files: exactly `fresh` + hand-made `report`. Scratch script: `fresh` has properties {geeSweetConvertSource: "fresh.csv"}. Side observation (see TC-D267): the `fresh` Sheet's modifiedTime is 17:41:11.538Z vs local mtime 17:41:02, so the restamp didn't hold.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 `uploaded: ["fresh.csv"]`, `skipped: []`, `skipped_unverified` one entry `{name: "report.csv", matched_name: "report", reason: "name-only match, unverified: …"}`; call 2 `skipped: ["fresh.csv"]`, `uploaded: []`, same single unverified entry; folder holds exactly `fresh` + hand-made `report`; scratch-script read shows `fresh` `properties.geeSweetConvertSource == "fresh.csv"`.

---

### TC-D265: `convert=True` — a long or multibyte filename's marker stays within Drive's 124-byte property cap, and `upload_local_file` shares `upload_local_folder`'s stem/marker skip check (PR #800 QA round 1) ⚠️ local-filesystem

**Background:** TC-D264's round-1 QA found two gaps in #769's first version. (1) Drive caps a custom property's key + value at 124 UTF-8 bytes. Stamping the raw filename made any conversion with a name over ~103 bytes fail with `403 propertyLengthLimitExceeded`, and Drive still created the file (an orphan). The generic `geeSweetConvertSource` marker now falls back to a fixed-length `sha256:<hex>` digest of the name when the raw name wouldn't fit, and the markdown key is omitted rather than overflowing. (2) `_upload_local_file`'s own `skip_if_exists` check queried only the full name, so `upload_local_file(convert=True)` re-converted a duplicate of an extension-stripped copy even when the copy carried the marker. Both paths now share `_find_existing_upload`, and the single-file path reports an unmarked stem match with `skipped_unverified: true` plus a `reason`. Unit-tested in `tests/drive/test_transfer.py::TestConvertSourceMarker` / `TestUploadLocalFileStemMatch`. This live check confirms the real Drive API accepts the digested marker and round-trips it.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` containing a Google Sheet named exactly `report`, created directly rather than via an upload tool. Locally, create `/tmp/qa-265/fresh.csv`, `/tmp/qa-265/report.csv`, and `/tmp/qa-265/<LONG>.csv`, where `<LONG>` is a 114-character ASCII stem (a 118-byte filename). Also create `/tmp/qa-265/<CJK>.csv`, where `<CJK>` is 40 CJK characters (120 bytes).

**Tool calls**
1. `upload_local_file(local_path="/tmp/qa-265/<LONG>.csv", parent_folder_id={FOLDER_ID}, convert=True)`
2. `upload_local_file(local_path="/tmp/qa-265/<CJK>.csv", parent_folder_id={FOLDER_ID}, convert=True)`
3. `upload_local_file(local_path="/tmp/qa-265/fresh.csv", parent_folder_id={FOLDER_ID}, convert=True)`, then the identical call again
4. `upload_local_file(local_path="/tmp/qa-265/report.csv", parent_folder_id={FOLDER_ID}, convert=True)`
5. `upload_local_folder(local_path="/tmp/qa-265/", parent_folder_id={FOLDER_ID}, convert=True)`

**Checks**
- Calls 1–2: no `error`, `skipped: false`. Each Sheet's `properties.geeSweetConvertSource` (via a scratch-script `files().get(fields="properties")`) starts with `sha256:`.
- Call 3: the first call uploads (`skipped: false`). The second returns `skipped: true` with the first call's `fileId` and no `skipped_unverified` key. Exactly one `fresh` Sheet exists.
- Call 4: `skipped: true`, `skipped_unverified: true`, a `reason` containing "unverified", and `fileId` equal to the hand-made `report` Sheet's ID. Nothing is created.
- Call 5: `uploaded == []`. `skipped` contains `fresh.csv`, `<LONG>.csv`, and `<CJK>.csv` (the digested markers verify on read-back). `skipped_unverified` holds only `report.csv`.
- `list_files` on `{FOLDER_ID}` shows exactly 4 files: `report`, `fresh`, and the two long-named Sheets. No duplicates, and no orphans left over from a failed create.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-265/`.

**Result (2026-09-24, PR #800 round 2, `5ada0cf`) ✅ PASS** — Ran via `mcp-gee-sweet-sky` against a fresh isolated child folder, after `/mcp reconnect`. The long names differed slightly from the spec but both exceeded the cap: a 108-byte ASCII name (129 bytes with the key) and a 42-character CJK name (130 bytes, 151 with the key). Calls 1–2 returned no `error` and `skipped: false`. A scratch-script `files().get(fields="properties")` showed both carrying `geeSweetConvertSource: "sha256:<64 hex>"`, and `fresh` carrying the raw `"fresh.csv"`. Call 3: the first call uploaded and the second returned `skipped: true` with the same `fileId` and no `skipped_unverified` key. Call 4 returned `skipped: true`, `skipped_unverified: true`, the "unverified" `reason`, and the hand-made `report`'s `fileId`. Call 5 returned `uploaded: []`, `skipped` = the ASCII long name plus `fresh.csv` plus the CJK name, and `skipped_unverified` = `report.csv` only. `list_files` showed exactly 4 files with no orphans. This also re-confirms both TC-D264 round-1 findings are fixed. Unit tests: full suite 1627 passed, 3 skipped.
**Corrected (2026-10-17, #1044 audit):** outcome of the long `.md` name side probe: #806 (and #805) are closed. `_sync_level` now stamps through `_convert_properties` (`tests/drive/test_transfer.py::test_long_md_name_upload_stamps_every_property_within_cap`). Not yet re-checked live; TC-MD303 covers it.

Side probe (pre-existing, outside this PR's diff): `sync_folder(direction="upload", convert_markdown=True)` on a 97-byte `.md` name (126 bytes with the 29-byte `geeSweetConvertMarkdownSource` key) still fails with `403 propertyLengthLimitExceeded` and still leaves an unmarked orphan Doc. That create site (`transfer.py` `_sync_level`, `body["properties"] = {_CONVERT_MARKDOWN_SOURCE_PROP: name}`) predates #769 and isn't touched by this PR. Filed as #806.

Fixture folder trashed and local dirs removed as teardown.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Names: 118-byte ASCII (114 `L` stem) and 40 CJK chars (124-byte filename). Calls 1-2: no error, skipped false; markers `sha256:<64 hex>` on both. Call 3: first uploads, second skipped true with the same fileId, no skipped_unverified. Call 4: skipped true, skipped_unverified true, "unverified" reason, fileId = hand-made report. Call 5: uploaded [], skipped = LONG, fresh, CJK; skipped_unverified = report.csv only. list_files: exactly 4 Sheets, no orphans. Side observation (see TC-D267): all local mtimes 17:41:02; the LONG Sheet kept 17:41:02.000Z but CJK (17:41:52.695Z) and fresh (17:41:58.722Z) carry their upload time.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — calls 1–2 (118-byte ASCII name, 40-CJK name) `skipped: false`, no error, markers `sha256:eb70…` / `sha256:5807…`; call 3 first uploads, repeat `skipped: true` with the same fileId and no `skipped_unverified`; call 4 `skipped: true`, `skipped_unverified: true`, reason "…unverified…", fileId = hand-made `report`; call 5 `uploaded: []`, `skipped` = LONG, fresh, CJK, `skipped_unverified` only report.csv; folder has exactly 4 Sheets.

---

### TC-D266: `sync_folder(convert_markdown=True)` — a long `.md` name converts once, stays within Drive's 124-byte property cap, and is recognized on every resync; a pre-#805 legacy-marked Doc still matches (issue #805) ⚠️ destructive ⚠️ local-filesystem

**Background:** `sync_folder`'s own `convert_markdown` create stamped the raw local filename into `geeSweetConvertMarkdownSource` (a 29-byte key). Any `.md` name over 95 bytes failed with `403 propertyLengthLimitExceeded` after Drive had already created the Doc. The result was an `upload_fail` with no `fileId` and an unmarked orphan Doc, and every rerun added another. The create now stamps through `_convert_properties`, the same helper `upload_local_file` uses. A name too long for the markdown key gets only the generic `geeSweetConvertSource` marker: the raw name if it fits, otherwise a `sha256:` digest. `sync_folder` recognizes a converted Doc through either key. A digest is resolved against the Doc's own display name, which keeps its `.md` suffix. A Doc carrying only the old markdown key (anything converted before this fix) must still match, or the upgrade would upload a duplicate of every existing converted Doc.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}`. Locally, create `/tmp/qa-266/` containing `short.md`, `<A100>.md` (a 100-character ASCII stem, a 103-byte name: too long for the markdown key, fits the generic key raw), `<B110>.md` (a 110-character stem, 113 bytes: digested), and `<CJK>.md` (48 CJK characters, 147 bytes: digested). Each holds `# Heading`. Then, with a scratch script (`files().create` with `mimeType="application/vnd.google-apps.document"`, a `text/markdown` media body, and `properties={"geeSweetConvertMarkdownSource": "legacy.md"}`), create a Doc named `legacy.md` in `{FOLDER_ID}` carrying **only** the legacy key. Wait for conversion to settle (Drive overwrites the create-time `modifiedTime` a few seconds later, the same drift TC-D218 documents), then restamp it with a metadata-only `files().update(body={"modifiedTime": ...})`. Create the matching local `/tmp/qa-266/legacy.md` and set its mtime to the restamped value. Reading `modifiedTime` from the `create()` response instead leaves the pair more than 5 seconds apart, and `legacy.md` reads as a conflict.

**Tool calls**
1. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-266/", direction="upload", convert_markdown=True)`
2. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-266/", direction="bidirectional", convert_markdown=True)`
3. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-266/", direction="bidirectional")` (flag omitted)
4. `upload_local_file(local_path="/tmp/qa-266/<C115>.md", parent_folder_id={FOLDER_ID}, convert=True)`, where `<C115>.md` is a new 115-character-stem local file, then call 2 again

**Checks**
- Call 1: `failed == []`. `uploaded` holds the four new names, and `legacy.md` is in `skipped`, not `uploaded`.
- A scratch-script `files().list(fields="files(name,properties)")` shows `short.md` carrying both keys. `<A100>.md` carries only `geeSweetConvertSource` with the raw name. `<B110>.md` and `<CJK>.md` carry only `geeSweetConvertSource`, starting with `sha256:`. `legacy.md` still has only its original key.
- Calls 2 and 3: `uploaded == []`, `conflicts == []`, `failed == []`, and all five names are in `skipped`.
- Call 4: `upload_local_file` returns no `error`. The repeated call 2 lists `<C115>.md` in `skipped`, not `uploaded`.
- `list_files` on `{FOLDER_ID}` shows exactly 6 Google Docs and no `text/markdown` files. There are no unmarked orphans or duplicates.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-266/`.

**Result** (2026-09-26, Sky, PR #812 round 1, `mcp-gee-sweet-sky`, OAuth, Shared Drive): **FAIL (pre-existing restamp race, not a PR regression)**. Recognition checks pass:
- Setup: the legacy Doc's `modifiedTime` moved from `05:13:38.932Z` (create response) to `05:13:41.154Z` within seconds, confirming the setup-drift issue. Restamped as the updated Setup line above describes.
- Call 1: `failed == []`. `uploaded` held the 4 new names, and `legacy.md` was in `skipped`. The markers were exactly as specified: `short.md` had both keys, `<A100>.md` had only the raw generic key, `<B110>.md` and `<CJK>.md` had only a `sha256:` generic key, and `legacy.md` had only its original key.
- Call 2 as run: **FAIL**. `<B110>.md` and `<CJK>.md` landed in `conflicts`. Their Drive `modifiedTime` was `05:14:04.7Z`/`05:14:04.8Z` against a local mtime of `05:13:35`. `_sync_level`'s post-create restamp had been overwritten by Drive's asynchronous import conversion finishing *after* it. This is not name-length-specific: a separate probe folder (4 short plus 4 digested names, `direction=upload`) drifted 1 short (`s3.md`, +7.3s) and 1 digested (+6.8s) name. The race predates this PR, and the PR didn't touch the restamp.
- After manually restamping the two drifted Docs to their local mtime, calls 2 and 3 pass: `uploaded`/`conflicts`/`failed` were empty and all 5 names were in `skipped`, with and without `convert_markdown`.
- Call 4: `upload_local_file(convert=True)` on `<C115>.md` returned no error, and the repeated call 2 listed it in `skipped`.
- Final listing: exactly 6 Google Docs, no `text/markdown` files, no orphans or duplicates.
- Side probe: a 243-byte NFD-form name (`が`×40 decomposed) was uploaded once and recognized on resync. Drive preserved its normalization, so the code review's NFC/NFD concern did not reproduce.


**Result** (2026-09-26, Sky, PR #812 round 2 re-verification of `2544c93`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): **PASS**. Ran the full case again from a fresh folder, with the corrected Setup restamp.
- Call 1: `failed == []`. `uploaded` held the 4 new names, and `legacy.md` was in `skipped`. The markers were identical to round 1.
- This run, all 4 converted Docs kept their restamped `modifiedTime` (`15:20:33Z`); the #814 race didn't hit.
- Calls 2 and 3 (with and without `convert_markdown`): `uploaded`/`conflicts`/`failed` were empty, and all 5 names were in `skipped`.
- Call 4: `upload_local_file(convert=True)` on `<C115>.md` returned no error, and the repeated call 2 listed it in `skipped`.
- Final listing: exactly 6 Google Docs, no `text/markdown` files, no orphans or duplicates.
- Unit suite at `2544c93`: 1718 passed, 3 skipped.

**Result, PR #854 re-run** (2026-09-30, Sky, PR #854 round 1 at `665b870`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Setup: the legacy Doc's `modifiedTime` was restamped to `05:00:00.000Z` about 20s after `create()`, and the local mtime was set to match.
- Call 1: `failed == []`. `uploaded` held the 4 new names, and `legacy.md` was in `skipped`. The markers were as specified. `short.md` had both keys. `<A100>.md` had only the raw generic key. `<B110>.md` and `<CJK>.md` had only a `sha256:` generic key. `legacy.md` had only its original key. All 4 new Docs also carried `geeSweetSourceMtime`, and the legacy Doc didn't.
- Calls 2 and 3 (with and without `convert_markdown`): `uploaded`, `conflicts` and `failed` were empty, and all 5 names were in `skipped`.
- Call 4: `upload_local_file(convert=True)` on `<C115>.md` returned no error, and the repeated call 2 listed it in `skipped`.
- Final `list_files`: exactly 6 Google Docs, no `text/markdown` files, no orphans or duplicates.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Local `F2/qa-266/`: short.md, 100-char A stem (103 B), 110-char B stem (113 B), 48 CJK chars (147 B). Legacy Doc created by SA script with only `geeSweetConvertMarkdownSource: "legacy.md"`; its modifiedTime moved 18:38:33.742Z → 18:38:37.016Z while settling, then restamped to 05:00:00.000Z and the local mtime set to match. Call 1: failed [], uploaded the four new names, legacy.md skipped. Markers: short.md both keys; A100 only generic key with the raw name; B110 and CJK only generic key `sha256:…`; legacy.md only its original key. Calls 2 and 3 (with and without convert_markdown): uploaded/conflicts/failed [], all five skipped (the CJK Doc's modifiedTime had drifted to 18:39:24.794Z after call 1 and still read as in sync). Call 4: upload_local_file(convert=True) of a 115-char C stem returned no error; repeated call 2 skipped it. Final listing: exactly 6 Google Docs, no text/markdown, no orphans or duplicates.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — legacy Doc made by scratch script with only `geeSweetConvertMarkdownSource`, restamped to 05:00:00Z (no drift seen after 20 s), local mtime matched; call 1 `failed: []`, uploaded the 4 new names, `legacy.md` in `skipped`; markers: short.md both keys, a100 raw generic key only, b110 and 48-CJK `sha256:` generic key only, legacy unchanged; calls 2 and 3 (with/without flag) all 5 in `skipped`, nothing else; call 4 `upload_local_file(convert)` on a 115-char stem returned no error and the repeated call 2 skipped it; `list_files` shows exactly 6 Google Docs, no text/markdown.

### TC-D267: `upload_local_file(convert=True)` on a CSV restamps the converted Sheet's `modifiedTime`, so a following `sync_folder(export_format='csv')` reads it as in sync (issue #435) ⚠️ local-filesystem

**Background:** Issue #435 proposed restamping `modifiedTime` only for `.md` → Doc conversions, on the premise that `sync_folder` never matches other converted types back to a local file. That premise is false. Drive strips `.csv` from a converted Sheet's display name, so `export_format='csv'` maps the Sheet straight back to the local `.csv`, and the two mtimes are compared. For a Sheet, `create()` ignores the requested `modifiedTime` outright. Without the follow-up metadata-only restamp, the pair reads as "Drive newer" on the very next sync. #435 declined the `.md`-only gate, and both call sites now share one `_restamp_modified_time` helper. This case guards the non-`.md` path.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}`. Locally, create `/tmp/qa-267/data.csv` containing `a,b\n1,2\n`, and set its mtime at least a day in the past (`touch -t 202301010000 /tmp/qa-267/data.csv`), so an unrestamped Sheet would be far outside the 5-second sync tolerance.

**Tool calls**
1. `upload_local_file(local_path="/tmp/qa-267/data.csv", parent_folder_id={FOLDER_ID}, convert=True, skip_if_exists=False)`
2. `get_file_metadata(file_id=<fileId from call 1>)`
3. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-267/", direction="bidirectional", export_format="csv", dry_run=True)`

**Checks**
- Call 1: no `error`, and a `fileId` is returned.
- Call 2: the file is a Google Sheet named `data` (no `.csv`). Its `modified_time` falls on 2022-12-31 or 2023-01-01 (the local 2023-01-01 00:00 mtime, rendered in UTC), not today.
- Call 3: `actions` has exactly one entry, for `data.csv`, with `action: "skip"`. It is not `download` or `conflict`.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-267/`.

**Result** (2026-09-26, Sky, PR #817 round 1 at `daca371`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): **PASS**.
- Call 1: no error; `fileId` returned, `name: "data"`.
- Call 2: `mimeType` is a Google Sheet named `data`; `modified_time` is `2023-01-01T08:00:00.000Z` (local midnight PST in UTC). Re-read more than 40s later, it was unchanged, so the restamp was not overwritten later by the conversion.
- Call 3: `actions` = `[{name: "data.csv", action: "skip", reason: "in sync"}]`.
- Extra regression check on `sync_folder(convert_markdown=True)`, which is `_run_one`'s side of the shared helper. It used a separate scratch folder and a `.md` with its mtime set to 2023-01-01. The first sync listed it in `uploaded`, and the resync listed it in `skipped`. After a local edit (mtime set to 2024-01-01), the sync reported `uploaded`, taking the media `update()` reimport path. Dry-run resyncs immediately afterward and about 40s later both reported `skip` / "in sync", so the reimport path doesn't drift either.
- Unit suite at `daca371`: 1737 passed, 3 skipped; `ruff check` clean.

**Result** (2026-09-26, Sky, PR #817 round 2 re-verification of `b4e6439`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): **PASS**. Ran the full case again from a fresh folder.
- Call 1: no error; `fileId` returned.
- Call 2: a Google Sheet named `data`, with `modified_time` `2023-01-01T08:00:00.000Z`.
- Call 3: `actions` = `[{name: "data.csv", action: "skip", reason: "in sync"}]`.
- `convert_markdown` regression check, run again at `b4e6439`: upload, then dry-run resync reports `skip` / "in sync".
- The round-1 findings are all addressed in `b4e6439`, confirmed from its diff: the docstring is now consistent, the mtime is read inside the `try` at both sites (each with a new unit test), a single `_local_mtime_dt`, the stale comment is dropped, and the restamp test is parametrized.
- Unit suite at `b4e6439`: 1739 passed, 3 skipped; ruff check and format are clean.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Ran 3 times (separate run-folder subfolders qa-267, qa-267b, qa-267c; local `F2/qa-267/data.csv`, mtime 2023-01-01T08:00:00Z). Each run: call 1 no error, fileId returned (name `data`); call 2 Google Sheet `data`, modified_time 2023-01-01T08:00:00.000Z; call 3 actions [{data.csv, skip, "in sync"}]. Re-read by scratch script at 17:44:24, 17:44:38 and 17:48:46 (uploads 17:43:02–17:43:30): all three still 2023-01-01T08:00:00.000Z; dry-run syncs at ~17:49 still "in sync".
Extra probe for shard F's possible defect (plain convert=True CSVs with a current local mtime): (a) `upload_local_file` p1/p2/p3.csv (mtime 17:43:49) at ~17:44: modifiedTime 17:43:49.000Z on all three at 17:44:24, 17:44:38 and 17:48:46 — held. (b) `upload_local_folder(convert=True)` q1–q3.csv (mtime 17:49:06) at ~17:49:30: 17:49:06.000Z on all three at 17:49:38, 17:49:47 and 17:50:4x — held. (c) But earlier in this run, in TC-D264/D265, three of four Sheets kept the upload time instead: D264 `fresh` (upload_local_folder; local 17:41:02, Drive 17:41:11.538Z), D265 CJK-name Sheet (upload_local_file; local 17:41:02, Drive 17:41:52.695Z) and D265 `fresh` (local 17:41:02, Drive 17:41:58.722Z); D265's LONG-name Sheet held 17:41:02.000Z. Still unchanged at 17:44:38. So the drift is intermittent: 3 of 16 converted Sheets this run, each landing on its upload time, never correcting. A drifted Sheet would read "Drive newer" under sync_folder(export_format='csv'). #818 (CLOSED) says the Sheets restamp race was ruled out, filed as #1415.

TC-D267 addendum: `sync_folder(qa-265, export_format="csv", dry_run=True)` on the D265 folder plans `fresh.csv` → download ("drive newer by 56s") and the CJK .csv → download ("drive newer by 50s"), LONG and report → skip. So a drifted restamp makes a real bidirectional sync overwrite the local CSV with a re-export.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 returned fileId, name `data`; call 2: Google Sheet `data`, `modified_time` `2023-01-01T08:00:00.000Z`; call 3 dry_run `actions: [{data.csv, skip, "in sync"}]`. (D264/D265 Sheets also kept their source mtime 22:58:20Z; no drift this run.)

### TC-D271: `sync_folder(convert_markdown=True)` — a Drive-side edit made right after a sync is a `conflict` on an immediate re-sync, and an unedited Doc settles into `skipped` whatever its `modifiedTime` does (issue #814) ⚠️ destructive ⚠️ local-filesystem

**Background:** Drive updates a Google Doc's `modifiedTime` from the Docs backend asynchronously, minutes behind. That late update overwrote the post-create restamp (an unedited Doc then sat in `conflicts` on every sync), and it also hid real Drive edits for 1.5–5 minutes, so a sync in that window reported an edited Doc as in sync. A converted Doc now carries `geeSweetSourceMtime` (the local mtime at upload), and its Drive side is judged from revision history. The first sync after an upload records the import's revision ID in `geeSweetImportRevision`, and any later revision is a Drive edit. See `docs/decisions/decision-converted-doc-change-detection.md`.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}`. Locally, create `/tmp/qa-271/` containing `a.md`, `b.md`, `c.md`, `d.md`, `e.md`, and `f.md`, each holding `# Heading` and one paragraph of body text.

**Tool calls**
1. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-271/", direction="upload", convert_markdown=True)`
2. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-271/", direction="bidirectional", convert_markdown=True)`. Run it about 10 seconds after call 1.
3. `insert_doc_text(doc_id={ID of a.md}, insertions=[{"index": 1, "text": "Drive edit\n"}])`
4. Within 30 seconds of call 3: `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-271/", direction="bidirectional", convert_markdown=True, dry_run=True)`
5. The same call without `dry_run`.
6. Wait 5 minutes, then repeat call 5.

**Checks**
- Call 1: `uploaded` holds all 6 names, and `failed == []`.
- A scratch-script `files().list(fields="files(name,properties)")` after call 1 shows on every Doc `geeSweetSourceMtime`, equal to that local file's mtime to the microsecond (`YYYY-MM-DDTHH:MM:SS.ffffffZ`); `geeSweetUploadedAt`, within a minute of call 1; and no `geeSweetBaselineRevision`.
- Call 2: all 6 names are in `skipped`, and `conflicts == []` and `failed == []`, even for any Doc whose `get_file_metadata` `modified_time` has drifted from its local mtime. Afterwards each Doc carries `geeSweetImportRevision`, equal to the only revision ID `list_revisions` returns for it.
- Call 4: the `a.md` action is `conflict`, with a reason starting "edited in Drive since the last upload". The other 5 are `skip`. `get_file_metadata` on `a.md` may still show the pre-edit `modified_time`, which is expected, and is exactly what used to hide the edit.
- Call 5: `conflicts == ["a.md"]`, the other 5 are in `skipped`, and `uploaded == []`. `get_doc_as_markdown(doc_id={ID of a.md})`'s `markdown` still contains "Drive edit".
- Call 6: the same as call 5. No drift-induced conflict appears on `b.md`–`f.md`.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-271/`.

**Result** (2026-09-30, Sky, PR #854 round 1 at `665b870`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Call 1: `uploaded` held all 6 names, and `failed == []`. The scratch-script listing showed `geeSweetSourceMtime` = `2026-09-30T05:08:13.000Z` on every Doc, equal to each local mtime, and no `geeSweetBaselineRevision`. Each Doc had one revision, `1`.
- Call 2 (about 10s later): all 6 were in `skipped`, with `conflicts` and `failed` empty. Every Doc then carried `geeSweetImportRevision: "1"`, its only revision. The race didn't drift any `modifiedTime` this run.
- Call 4 (dry run, about 20s after the edit): `a.md` was a `conflict` ("edited in Drive since the last upload, …"), and the other 5 were `skip`. `get_file_metadata` on `a.md` still showed the pre-edit `modified_time` `05:08:13.000Z`: the lag that used to hide the edit.
- Call 5: `conflicts == ["a.md"]`, the other 5 were in `skipped`, and `uploaded == []`. `get_doc_content` on `a.md` still began with "Drive edit".
- Call 6 (about 5 minutes later): identical to call 5. By then `a.md`'s `modifiedTime` had caught up to the edit (`05:09:08.894Z`). `b.md`–`f.md` stayed at `05:08:13.000Z` with no drift-induced conflict.
- Side probe (code-review finding 1, reproduced): a new Doc `g.md` was uploaded and edited in Drive *before* its first bidirectional sync. Once its `modifiedTime` caught up to the edit (`05:11:15.146Z`), the first sync correctly reported it as a `conflict`. But the import-revision write reset `modifiedTime` to the old source mtime `05:10:57.000Z`, hiding the Drive edit's timestamp.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1: uploaded all 6, failed []. Properties: SourceMtime per file to the microsecond (e.g. a.md 17:44:52.134851Z vs stat 17:44:52.134850979), UploadedAt 17:45:10Z (within a minute), no BaselineRevision. e.md's modifiedTime had drifted to 17:45:16.311Z. Call 2 (~30 s after call 1, later than the case's ~10 s): all 6 skipped, conflicts/failed empty (e.md included); each Doc ImportRevision "1" = its only revision. Call 4 (dry run, seconds after the a.md edit): a.md `conflict` "edited in Drive since the last upload, …", others skip. Call 5: conflicts ["a.md"], 5 skipped, uploaded []; a.md content starts "Drive edit". Call 6 at 17:51:38 (~5.5 min after call 5): identical; b–f still skipped.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 uploaded all 6, `failed: []`; scratch-script listing: each Doc's `geeSweetSourceMtime` equals the local mtime to the microsecond (e.g. a.md `23:00:22.072978Z` vs stat `…22.072977457`), `geeSweetUploadedAt` 23:00:36Z, no baseline; call 2: all 6 `skipped`, each then `geeSweetImportRevision: "1"`; call 4 (dry run, within 30 s of the edit): a.md `conflict` "edited in Drive since the last upload, …", others `skip`; call 5 `conflicts: ["a.md"]`, 5 skipped, `uploaded: []`, a.md content still has "Drive edit"; call 6 (~6 min later) identical, b–f still `modifiedTime` 23:00:22Z.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — call 1 uploaded all 6, `failed: []`; scratch-script listing: each Doc's `geeSweetSourceMtime` equals the local mtime to the µs (e.g. a.md `20:10:01.665479Z` vs stat `…01.665478659`), `geeSweetUploadedAt` 20:10:20Z, no baseline; call 2: all 6 `skipped`, conflicts/failed empty, each then `geeSweetImportRevision: "1"`, its only revision; call 4 (dry run, seconds after the a.md edit): a.md `conflict` "edited in Drive since the last upload, …", others `skip`; call 5 `conflicts: ["a.md"]`, 5 skipped, `uploaded: []`, `get_doc_as_markdown` on a.md "# Drive edit\n\n# Heading\n\nBody a."; call 6 (~5 min later) identical, b–f still `modifiedTime` 20:10:01Z, a.md 20:11:32.856Z.

### TC-D272: `sync_folder(convert_markdown=True)` — a local-only change re-uploads and settles; a change on both sides is a `conflict`, never an overwrite of the Drive edit (issue #814) ⚠️ destructive ⚠️ local-filesystem

**Background:** Before #814, a converted Doc edited in Drive *and* locally read as "local newer" and was re-uploaded, silently replacing the Drive edit. Now a re-upload stamps the Doc's latest revision from just before the upload as `geeSweetBaselineRevision`, and clears `geeSweetImportRevision`. The next sync takes the first revision after that baseline as the new import. A local change goes up only when the Drive side is unchanged.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` and `/tmp/qa-272/` containing `x.md` and `y.md`, each holding `# Heading` and one paragraph. Run `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-272/", direction="upload", convert_markdown=True)`, wait about 10 seconds, then run the same call with `direction="bidirectional"` so both Docs record their import revision.

**Tool calls**
1. Append a line `local edit` to `/tmp/qa-272/x.md`. Then `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-272/", direction="bidirectional", convert_markdown=True)`
2. About 10 seconds later, repeat call 1 with no further edits.
3. `insert_doc_text(doc_id={ID of y.md}, insertions=[{"index": 1, "text": "Drive edit\n"}])`, and append a line `local edit` to `/tmp/qa-272/y.md`. Then `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-272/", direction="bidirectional", convert_markdown=True, dry_run=True)`
4. The same call without `dry_run`.
5. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-272/", direction="download", convert_markdown=True, dry_run=True)`, after appending another line to `/tmp/qa-272/x.md`.

**Checks**
- Call 1: `uploaded == ["x.md"]` and `y.md` is in `skipped`. The same file ID is reused (not a new Doc). The scratch-script properties listing shows `x.md` with `geeSweetBaselineRevision` equal to its pre-upload latest revision ID (from `list_revisions` before call 1), a new `geeSweetSourceMtime`, and no `geeSweetImportRevision`.
- Call 2: both names are in `skipped`, and `x.md` now carries `geeSweetImportRevision`, equal to the revision after the baseline. If call 2 runs before Drive lists the new revision, `x.md` is still `skipped` and the property is recorded on a later sync.
- Call 3: the `y.md` action is `conflict`, with a reason starting "edited both locally and in Drive".
- Call 4: `conflicts == ["y.md"]` and `uploaded == []`. `get_doc_as_markdown(doc_id={ID of y.md})`'s `markdown` still contains "Drive edit", and not "local edit".
- Call 5: the `x.md` action is `conflict`, with reason "local .md changed since the last upload but direction is download".

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-272/`.

**Result** (2026-09-30, Sky, PR #854 round 1 at `665b870`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. The checks as written all pass. A side probe reproduced code-review finding 8 (see below).
- Setup: both Docs recorded `geeSweetImportRevision: "1"` on the bidirectional setup sync.
- Call 1: `uploaded == ["x.md"]`, and `y.md` was in `skipped`. The file ID was unchanged. `x.md` carried `geeSweetBaselineRevision: "1"` (its pre-upload latest), a new `geeSweetSourceMtime` (`05:09:29.000Z`), and no `geeSweetImportRevision`. Revision `2` appeared.
- Call 2: both were in `skipped`, and `x.md` now carried `geeSweetImportRevision: "2"`.
- Call 3 (dry run): `y.md` was a `conflict` ("edited both locally and in Drive since the last upload — …"). `x.md` was `skip`.
- Call 4: `conflicts == ["y.md"]` and `uploaded == []`. `get_doc_content` on `y.md` contained "Drive edit" and not "local edit".
- Call 5 (`direction="download"`, dry run, after another `x.md` edit): `x.md` was a `conflict` with reason "local .md changed since the last upload but direction is download".
- Side probe (code-review finding 8, reproduced): `x.md` was re-uploaded (stamp `05:10:10`). Another line was then appended, with the mtime set to stamp+3s. After the import revision (`3`) was recorded, a bidirectional sync (real and dry run) still reported `x.md` as `in sync`. The new content never uploaded (`get_doc_content` lacked "second-save"), because the local-vs-stamp comparison uses the 5s clock-skew tolerance.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-10-24, PR #1222 round 1 @ 5a30c76, Sky) ✅ PASS**
`mcp-gee-sweet-sky` (OAuth, Shared Drive scratch folder), exercising the `timezone.utc` → `UTC` change in `_local_mtime_dt` and `_converted_md_upload_properties` (#1212). After the setup upload, both Docs' `geeSweetSourceMtime`/`geeSweetUploadedAt` were `2026-10-25T05:59:0xZ` for files written at 22:59 PDT, so the stamps are UTC. The bidirectional setup sync recorded `geeSweetImportRevision: "1"` on both.
- Call 1: `uploaded == ["x.md"]`, `y.md` skipped, same file ID. `x.md` had `geeSweetBaselineRevision: "1"` (its pre-upload latest per `list_revisions`), a new `geeSweetSourceMtime`, and no `geeSweetImportRevision`.
- Call 2: both skipped, and `x.md` now carried `geeSweetImportRevision: "2"`.
- Call 3 (dry run): `y.md` was a `conflict`, reason starting "edited both locally and in Drive"; `x.md` was `skip` ("in sync").
- Call 4: `conflicts == ["y.md"]`, `uploaded == []`. `get_doc_content` on `y.md` contained "Drive edit" and not "local edit".
- Call 5: `x.md` was a `conflict` with reason "local .md changed since the last upload but direction is download".
Teardown done.

**Result (2026-10-25, PR #1222 round 2 @ 7690b8c, Sky) ✅ PASS**
Re-run after the fix commit re-locked pydantic 2.14.1 / pydantic-core 2.50.1 (confirmed in the worktree venv), `mcp-gee-sweet-sky` reconnected. Setup stamps were UTC (`16:08:00Z` source mtime for files written at 09:08 PDT). Call 1: `uploaded == ["x.md"]`, `geeSweetBaselineRevision: "1"`, no import revision. Call 2: both skipped, `x.md` `geeSweetImportRevision: "2"`. Call 3: `y.md` `conflict` ("edited both locally and in Drive …"), `x.md` "in sync". Call 4: `conflicts == ["y.md"]`, `uploaded == []`, `y.md` holds "Drive edit" and not "local edit". Call 5: `x.md` `conflict`, "local .md changed since the last upload but direction is download". Extra: `dry_run=True, resolve={"y.md": "keep_local"}` previewed `y.md` as `keep_local`, so the dict-typed parameter still validates under the new pydantic. Teardown done.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Setup: both Docs recorded ImportRevision "1". Call 1: uploaded ["x.md"], y.md skipped; x.md keeps file ID 1yrOD…, carries BaselineRevision "1" (its only pre-upload revision), new SourceMtime 17:47:50.169766Z, no ImportRevision. Call 2: both skipped; x.md ImportRevision "2". Call 3 (dry run): y.md `conflict`, "edited both locally and in Drive since the last upload — …"; x.md skip. Call 4: conflicts ["y.md"], uploaded []; y.md content "Drive edit / Heading / Body y." (no "local edit"). Call 5 (download, dry run, after another x.md line): x.md `conflict`, "local .md changed since the last upload but direction is download".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — setup recorded import revision 1 on both; call 1 `uploaded: ["x.md"]`, y.md skipped, same file ID, `geeSweetBaselineRevision: "1"` (the pre-upload latest), new source mtime, no import revision; call 2 both skipped, x.md `geeSweetImportRevision: "2"`; call 3 dry run y.md `conflict` "edited both locally and in Drive …"; call 4 `conflicts: ["y.md"]`, `uploaded: []`, y.md holds "Drive edit" and not "local edit"; call 5 (download, dry run) x.md `conflict` "local .md changed since the last upload but direction is download".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — setup recorded `geeSweetImportRevision: "1"` on both; call 1 `uploaded: ["x.md"]`, y.md skipped, same file ID, `geeSweetBaselineRevision: "1"` (the only pre-upload revision), new `geeSweetSourceMtime` = stat to the µs, no import revision; call 2 both skipped, x.md `geeSweetImportRevision: "2"`; call 3 dry run y.md `conflict` "edited both locally and in Drive since the last upload — …", x.md "in sync"; call 4 `conflicts: ["y.md"]`, `uploaded: []`, `get_doc_as_markdown` on y.md "# Drive edit\n\n# Heading\n\nBody y." (no "local edit"); call 5 x.md `conflict` "local .md changed since the last upload but direction is download".

### TC-D273: `sync_folder(convert_markdown=True)` — recording the import revision leaves a Drive edit's `modifiedTime` alone, and a local save seconds after an upload still uploads (PR #854 QA round 1) ⚠️ destructive ⚠️ local-filesystem

**Background:** PR #854 round 1 reproduced two bugs live. The first sync after an upload records the import's revision ID. It used to re-send the stamped source mtime as `modifiedTime` even on a Doc already edited in Drive, which reset the edit's real timestamp. Also, the local side was compared against its stamp with the 5s Drive clock-skew tolerance, so a save within 5s of the uploaded version never uploaded. The stamp now keeps microsecond precision and is compared exactly, and `modifiedTime` is re-sent only for an unedited Doc.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` and `/tmp/qa-273/` containing `g.md` and `x.md`, each holding `# Heading` and one paragraph. Run `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-273/", direction="upload", convert_markdown=True)`.

**Tool calls**
1. Right after setup, before any other sync: `insert_doc_text(doc_id={ID of g.md}, insertions=[{"index": 1, "text": "Drive edit\n"}])`. Wait until `get_file_metadata` on `g.md` shows a `modified_time` later than the upload (up to about 5 minutes), and note that value.
2. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-273/", direction="bidirectional", convert_markdown=True)`
3. `get_file_metadata(file_id={ID of g.md})`
4. Append a line to `/tmp/qa-273/x.md`, then set its mtime to 3 seconds after its `geeSweetSourceMtime` value (scratch script: `os.utime`). Then repeat call 2.

**Checks**
- Call 2: `conflicts` contains `g.md`. `x.md` is in `skipped`.
- Call 3: `modified_time` is still the value noted in call 1, not reset to the upload's mtime. The scratch-script properties listing shows `geeSweetImportRevision` set on `g.md`.
- Call 4: `uploaded == ["x.md"]`. `get_doc_as_markdown(doc_id={ID of x.md})`'s `markdown` contains the appended line.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-273/`.

**Result** (2026-10-01, Sky, PR #854 round 2 re-verification of `749c7bb`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Setup: both Docs carried `geeSweetSourceMtime` to the microsecond (`…03:45:16.813224Z` / `…03:45:16.813441Z`, matching `os.stat`) and `geeSweetUploadedAt` (`03:45:19.000Z`), with no baseline. The #814 restamp race hit `g.md` this run (`modifiedTime` `03:45:23.614Z`, vs. a source mtime of `03:45:16`).
- Call 1: the edit added revision `2`. `get_file_metadata` showed `modified_time` `03:45:36.140Z` about 3 minutes later.
- Call 2: `conflicts == ["g.md"]`, and `x.md` was in `skipped`, even though `g.md` had also drifted.
- Call 3: `modified_time` was still `03:45:36.140Z`, not reset. `g.md` carried `geeSweetImportRevision: "1"`.
- Call 4: `uploaded == ["x.md"]`, and `get_doc_content` contained "appended within 5s". An immediate extra resync left `x.md` in `skipped` (no repeat upload), and `g.md` stayed in `conflicts`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Setup upload stamped SourceMtime to the microsecond (g 17:44:52.135850Z, x 17:44:52.136049Z). Call 1: edit added revision 2; g.md modified_time 17:45:43.563Z (later than the upload). Call 2: conflicts ["g.md"], x.md skipped. Call 3: modified_time still 17:45:43.563Z; g.md carries ImportRevision "1". Call 4 (x.md appended, mtime = SourceMtime + 3 s): uploaded ["x.md"], conflicts ["g.md"]; get_doc_content shows "appended within 5s".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — g.md edited before any other sync, `modified_time` became 23:01:56.234Z; call 2 `conflicts: ["g.md"]`, x.md skipped; call 3 `modified_time` still 23:01:56.234Z, g.md has `geeSweetImportRevision: "1"`; call 4 (line appended, mtime = source mtime + 3 s via `os.utime`) `uploaded: ["x.md"]`, Doc content contains "appended within 5s".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — g.md edited right after the setup upload; `modified_time` 20:11:15.145Z (upload stamp 20:10:01); call 2 `conflicts: ["g.md"]`, x.md skipped; call 3 `modified_time` still 20:11:15.145Z, g.md carries `geeSweetImportRevision: "1"` (revisions 1, 2); call 4 (line appended, mtime = source mtime + 3 s via `os.utime`) `uploaded: ["x.md"]`, g.md still in `conflicts`, `get_doc_as_markdown` on x.md ends "appended within 5s".

### TC-D289: `sync_folder` — `size_bytes` counts uploaded bytes, on both the create and update paths (issue #1003) ⚠️ destructive ⚠️ local-filesystem

**Background:** `size_bytes` is documented as bytes transferred, but `sync_folder` added only downloaded bytes to it. An upload-only sync always returned `size_bytes: 0`, whether the file was new (`create()`) or a re-upload (`update()`). Found live in PR #1002's QA.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` and `/tmp/qa-289/` containing `a.txt` (exactly 28 bytes) and a subfolder `sub/` containing `b.txt` (exactly 7 bytes).

**Tool calls**
1. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-289/", direction="upload", recursive=True)`
2. Overwrite `/tmp/qa-289/a.txt` with exactly 40 bytes. Then read the Drive copy's `modified_time` with `get_file_metadata` and set the local file's mtime to that value plus at least 60 s (scratch script: `os.utime`). An mtime within `_SYNC_MTIME_TOLERANCE` (5 s) of Drive's would make the size change a `conflict` rather than an upload. Then repeat call 1.

**Checks**
- Call 1: `uploaded` contains `a.txt` and `sub/b.txt`, and `size_bytes == 35`.
- Call 2: `uploaded == ["a.txt"]`, `sub/b.txt` is in `skipped`, and `size_bytes == 40`. `list_files(folder_id={FOLDER_ID})` shows a single `a.txt`, with the same file ID as after call 1 (the `update()` path, not a new file), and `get_file_metadata` on it shows `size` `"40"`.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-289/`.

**Result** (2026-10-12, Sky, PR #1007 round 1 at `10dfb80`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Call 1: `uploaded == ["a.txt", "sub/b.txt"]`, `size_bytes == 35`.
- Call 2 (local mtime set to now + 120 s): `uploaded == ["a.txt"]`, `skipped == ["sub/b.txt"]`, `size_bytes == 40`. `list_files` showed a single `a.txt` with the same file ID as after call 1, and `get_file_metadata` showed `size` `"40"`.
- Side probes, not part of the checks: a `convert_markdown=True` upload of a new 17-byte `c.md` returned `uploaded == ["c.md"]`, `size_bytes == 17`. A bidirectional call that downloaded `sub/b.txt` (7 bytes, after deleting it locally) and uploaded a new `d.txt` (5 bytes) returned `size_bytes == 12`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1: uploaded ["a.txt","sub/b.txt"], size_bytes 35. Call 2 (a.txt rewritten to 40 bytes, mtime = Drive's 17:46:57 + 120 s): uploaded ["a.txt"], skipped ["sub/b.txt"], size_bytes 40; list_files shows one a.txt with the same ID (1TH3Y…), get_file_metadata size "40".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 `uploaded: [a.txt, sub/b.txt]`, `size_bytes` 35; after rewriting a.txt to 40 B with mtime now+120 s: `uploaded: ["a.txt"]`, `skipped: ["sub/b.txt"]`, `size_bytes` 40; `list_files` single `a.txt` with the same ID as after call 1, `size` "40".

### TC-D292: `sync_folder(resolve=...)` — `keep_drive` and `keep_local` clear a Drive-edit conflict in place, keeping the file ID; a both-sides edit merged and uploaded with `keep_local` reaches Drive (issue #860) ⚠️ destructive ⚠️ local-filesystem

**Background:** Since #814, a converted Doc edited in Drive is a `conflict` on every sync, and the only way out was replacing the Doc (new file ID, lost sharing, comments, and links). `resolve` maps a conflicted name to `keep_drive` (record the Doc's latest revision as its import revision and stamp the local mtime; Drive content unchanged) or `keep_local` (re-upload the local `.md` over the Drive edit, in place). `keep_drive` records the local file as matching the Doc, so it's only right when the local file holds exactly the Doc's content. When the local file has edits of its own, the way out is to merge and use `keep_local`; PR #1016's review found the both-sides reason first pointed at `keep_drive`, which would have left those edits off Drive while syncs read "in sync". See the #860 section of `docs/decisions/decision-converted-doc-change-detection.md`.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` and `/tmp/qa-292/` containing `p.md`, `q.md`, and `m.md`, each holding `# Heading` and one paragraph. Run `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-292/", direction="upload", convert_markdown=True)`, wait about 10 seconds, then run the same call with `direction="bidirectional"` so every Doc records its import revision. Note the three file IDs with `list_files(folder_id={FOLDER_ID})`. Then:
- `insert_doc_text(doc_id={ID of p.md}, insertions=[{"index": 1, "text": "Drive edit P\n"}])`, and append the line `Drive edit P` to `/tmp/qa-292/p.md` (the Drive edit copied over by hand; nothing local of its own).
- `insert_doc_text(doc_id={ID of q.md}, insertions=[{"index": 1, "text": "Drive edit Q\n"}])`. Leave `/tmp/qa-292/q.md` alone.
- `insert_doc_text(doc_id={ID of m.md}, insertions=[{"index": 1, "text": "Drive edit M\n"}])`, and append both `local edit M` and `Drive edit M` to `/tmp/qa-292/m.md` (a local edit of its own, plus the merged Drive edit).

**Tool calls**
1. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-292/", direction="bidirectional", convert_markdown=True, dry_run=True)`
2. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-292/", direction="bidirectional", convert_markdown=True, resolve={"p.md": "keep_drive", "q.md": "keep_local", "m.md": "keep_local"}, dry_run=True)`
3. The same call without `dry_run`.
4. `list_files(folder_id={FOLDER_ID})`, then `get_doc_as_markdown(doc_id=<id>)` and `list_revisions` on each Doc.
5. About 10 seconds later: `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-292/", direction="bidirectional", convert_markdown=True)`
6. Append another line `local edit after resolve` to `/tmp/qa-292/p.md`, then repeat call 5.

**Checks**
- Call 1: all three actions are `conflict`. The `p.md` and `m.md` reasons start "edited both locally and in Drive since the last upload" and end with "re-sync with resolve 'keep_local' to upload the merged file", with no mention of `keep_drive`. The `q.md` reason starts "edited in Drive since the last upload" and ends with "re-sync with resolve 'keep_drive' (or 'keep_local' to overwrite the Drive edit)".
- Call 2: the `p.md` action is `keep_drive`, with a reason starting "resolve=keep_drive: accept the Doc's current Drive version as the new baseline" and containing "(was: edited both locally and in Drive". The `q.md` and `m.md` actions are `keep_local`. `resolved == []`. A scratch-script properties listing taken before and after call 2 shows no change on any Doc.
- Call 3: `resolved == ["m.md", "p.md", "q.md"]`, `uploaded == ["m.md", "q.md"]`, `conflicts == []`, and `failed == []`.
- Call 4: `list_files` shows exactly the three Docs, with the file IDs noted in setup (no replacement Docs). `p.md`'s content contains "Drive edit P". `q.md`'s content no longer contains "Drive edit Q". `m.md`'s content contains both "Drive edit M" and "local edit M". `q.md` and `m.md` each show one more revision than before call 3. The scratch-script properties listing shows `p.md` with `geeSweetImportRevision` equal to its latest revision ID from `list_revisions`, and `geeSweetSourceMtime` equal to the local `p.md` mtime to the microsecond.
- Call 5: `conflicts == []`, and all three names are in `skipped`.
- Call 6: `uploaded == ["p.md"]` and `conflicts == []`. `refresh_cache(doc_id={ID of p.md})` (call 4 read it into the doc cache, which `sync_folder` doesn't invalidate), then `get_doc_as_markdown(doc_id={ID of p.md})`'s `markdown` contains "local edit after resolve".

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-292/`.

**Result** (2026-10-13, Kit, PR #1016 round 1 at `6204b5f`, `mcp-gee-sweet-kit` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Setup: after the bidirectional sync, all three Docs carried `geeSweetImportRevision: "1"`. Each Drive edit added revision `2`.
- Call 1: all three were `conflict`. The `p.md` and `m.md` reasons were the both-sides text, ending "re-sync with resolve 'keep_local' to upload the merged file", with no mention of `keep_drive`. The `q.md` reason ended "re-sync with resolve 'keep_drive' (or 'keep_local' to overwrite the Drive edit)".
- Call 2: `p.md` was `keep_drive` and `q.md`/`m.md` were `keep_local`, with the reason texts as specified. `resolved == []`. The scratch-script properties and latest-revision listings before and after call 2 were identical (diffed).
- Call 3: `resolved == ["m.md", "p.md", "q.md"]`, `uploaded == ["m.md", "q.md"]`, `conflicts == []`, `failed == []`.
- Call 4: the same three file IDs. `p.md` held "Drive edit P". `q.md` no longer held "Drive edit Q". `m.md` held both "local edit M" and "Drive edit M" (joined into one paragraph by Markdown soft breaks). `q.md` and `m.md` went from revision `2` to `3`, and each now carried `geeSweetBaselineRevision: "2"` with no import revision. `p.md` carried `geeSweetImportRevision: "2"` (its latest), and `geeSweetSourceMtime` `2026-10-13T20:13:36.790121Z` matched `os.stat` to the microsecond. Its `geeSweetUploadedAt` was unchanged.
- Call 5: `skipped == ["m.md", "p.md", "q.md"]`, `conflicts == []`.
- Call 6: `uploaded == ["p.md"]`, `conflicts == []`. `p.md`'s content held "local edit after resolve".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Setup: all three Docs ImportRevision "1"; each Drive edit added revision 2. Call 1: all `conflict`; p.md and m.md reasons are the both-sides text ending "re-sync with resolve 'keep_local' to upload the merged file" (no keep_drive); q.md ends "re-sync with resolve 'keep_drive' (or 'keep_local' to overwrite the Drive edit)". Call 2: p.md `keep_drive` ("resolve=keep_drive: accept the Doc's current Drive version as the new baseline; … (was: edited both locally and in Drive…"), q.md/m.md `keep_local`, resolved []; scratch properties+revisions listing identical before/after (diffed). Call 3: resolved ["m.md","p.md","q.md"], uploaded ["m.md","q.md"], conflicts/failed []. Call 4: same three IDs; p.md holds "Drive edit P"; q.md no longer has "Drive edit Q"; m.md holds both "local edit M" and "Drive edit M"; q.md and m.md went 2 → 3 revisions (BaselineRevision "2"); p.md ImportRevision "2" (latest), SourceMtime 17:52:48.173222Z = stat 1794160368.173222183. Call 5: all three skipped, conflicts []. Call 6: uploaded ["p.md"], conflicts []; p.md content has "local edit after resolve".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1: p.md/m.md "edited both locally and in Drive …" ending "re-sync with resolve 'keep_local' to upload the merged file" (no keep_drive), q.md ending "… resolve 'keep_drive' (or 'keep_local' to overwrite the Drive edit)"; call 2: p.md `keep_drive` "resolve=keep_drive: accept the Doc's current Drive version as the new baseline… (was: edited both locally and in Drive…", q/m `keep_local`, `resolved: []`, properties identical before/after (compared ignoring key order); call 3 `resolved: [m,p,q]`, `uploaded: [m,q]`, no conflicts/failed; call 4 same 3 IDs, p has "Drive edit P", q no longer has "Drive edit Q", m has both lines, q/m went rev 2→3 with `geeSweetBaselineRevision: "2"`, p `geeSweetImportRevision: "2"` (latest) with `geeSweetSourceMtime` = stat to the µs; call 5 all skipped; call 6 `uploaded: ["p.md"]`, content has "local edit after resolve".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — setup: all three `geeSweetImportRevision: "1"`, each Drive edit added revision 2. Call 1: all `conflict`; p.md/m.md both-sides reason ending "re-sync with resolve 'keep_local' to upload the merged file" (no keep_drive), q.md ending "re-sync with resolve 'keep_drive' (or 'keep_local' to overwrite the Drive edit)". Call 2: p.md `keep_drive` "resolve=keep_drive: accept the Doc's current Drive version as the new baseline; … (was: edited both locally and in Drive …", q/m `keep_local`, `resolved: []`; properties+revisions listing identical before and after. Call 3: `resolved: ["m.md","p.md","q.md"]`, `uploaded: ["m.md","q.md"]`, conflicts/failed empty. Call 4: same three IDs; `get_doc_as_markdown`: p.md has "Drive edit P", q.md is "# Heading\n\nBody q." (no "Drive edit Q"), m.md has "local edit M" and "Drive edit M"; q/m went 2 → 3 revisions with `geeSweetBaselineRevision: "2"`; p.md `geeSweetImportRevision: "2"` (its latest), `geeSweetSourceMtime` 20:12:47.208764Z = stat to the µs. Call 5: all three skipped. Call 6: `uploaded: ["p.md"]`, conflicts empty; after `refresh_cache(doc_id=…)`, `get_doc_as_markdown` contains "local edit after resolve" (it already did before the refresh: the doc cache's revisionId check served the new content).

### TC-D293: `sync_folder(resolve=...)` — a name that isn't a convert_markdown conflict refuses the whole call and changes nothing, including in a subfolder (issue #860) ⚠️ destructive ⚠️ local-filesystem

**Background:** `resolve` has no folder-wide form: every key must be a converted `.md` currently listed under `conflicts`. Because a real run syncs each folder level before planning its subfolders, the keys are checked against a read-only planning pass of the whole tree first, so a bad key in a subfolder can't let the levels above it sync.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` and `/tmp/qa-293/` containing `r.md` and `s.md`, plus a subfolder `sub/` containing `t.md`, each holding `# Heading` and one paragraph. Run `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", direction="upload", convert_markdown=True, recursive=True)`, wait about 10 seconds, then run the same call with `direction="bidirectional"`. Then `insert_doc_text(doc_id={ID of r.md}, insertions=[{"index": 1, "text": "Drive edit\n"}])`. Create `/tmp/qa-293/new.txt` (a local-only file that a real top-level sync would upload). Take a scratch-script properties listing of `r.md`.

**Tool calls**
1. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", convert_markdown=True, recursive=True, resolve={"s.md": "keep_drive"})`
2. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", convert_markdown=True, recursive=True, resolve={"r.md": "keep_drive", "sub/t.md": "keep_drive"})`
3. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", convert_markdown=True, resolve={"sub/t.md": "keep_drive"})` (no `recursive`)
4. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", convert_markdown=True, direction="download", resolve={"r.md": "keep_local"})`
5. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-293/", convert_markdown=True, resolve={"r.md": "overwrite"})`
6. `list_files(folder_id={FOLDER_ID})`, then the call 2 arguments with `dry_run=True` and `resolve` omitted.

**Checks**
- Call 1: the response is only `{"error": ...}`, starting "Each resolve name must be a convert_markdown .md listed under 'conflicts'" and containing "Nothing was changed" and "'s.md': not a conflict (planned action: skip)".
- Call 2: an `error` containing "'sub/t.md': not a conflict (planned action: skip)" and not mentioning `r.md`.
- Call 3: an `error` containing "'sub/t.md': not found in this sync (a subfolder path needs recursive=True)".
- Call 4: an `error` containing "direction='download' never does".
- Call 5: `{"error": "Invalid resolve value for 'r.md'. Use 'keep_drive' or 'keep_local'."}`.
- Call 6: `list_files` has no `new.txt`. The scratch-script properties listing of `r.md` is unchanged from setup. The dry run still lists `r.md` as a `conflict` and `new.txt` as an `upload`.

**Teardown**
Trash `{FOLDER_ID}` and its contents. Remove `/tmp/qa-293/`.

**Result** (2026-10-13, Kit, PR #1016 round 1 at `6204b5f`, `mcp-gee-sweet-kit` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Calls 1–5 each returned only an `error`, with the expected text: call 1 named `'s.md': not a conflict (planned action: skip)` and contained "Nothing was changed". Call 2 named only `'sub/t.md'`, with no mention of `r.md`. Call 3 named `'sub/t.md': not found in this sync (a subfolder path needs recursive=True)`. Call 4 contained "direction='download' never does". Call 5 matched exactly.
- Call 6: `list_files` showed only `r.md`, `s.md`, and `sub`, with no `new.txt`. A scratch-script listing of the whole tree after calls 1–5 (properties plus latest revision ID for `r.md`, `s.md`, and `sub/t.md`) was identical to the setup snapshot (diffed), so nothing changed at any level. The dry run listed `r.md` as `conflict`, `new.txt` as `upload`, and `s.md` and `sub/t.md` as `skip`.
- Side probe, not part of the checks: after a Drive edit to `sub/t.md`, the real call `resolve={"r.md": "keep_local", "sub/t.md": "keep_drive"}` (with `recursive=True`) returned `resolved == ["r.md", "sub/t.md"]` and `uploaded == ["new.txt", "r.md"]`. `sub/t.md` then carried `geeSweetImportRevision: "2"` (its latest), and `r.md` carried `geeSweetBaselineRevision: "2"` at revision `3`. A valid subfolder key resolves.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1: only error "Each resolve name must be a convert_markdown .md listed under 'conflicts' … Nothing was changed. 's.md': not a conflict (planned action: skip)". Call 2: "'sub/t.md': not a conflict (planned action: skip)", no r.md. Call 3: "'sub/t.md': not found in this sync (a subfolder path needs recursive=True)". Call 4: "resolve 'keep_local' uploads, which direction='download' never does. …". Call 5: exactly "Invalid resolve value for 'r.md'. Use 'keep_drive' or 'keep_local'.". Call 6: list_files r.md, s.md, sub (no new.txt); whole-tree properties+revisions identical to the setup snapshot (diffed); dry run r.md `conflict`, new.txt `upload`, s.md and sub/t.md skip.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — calls 1–5 each returned only `{"error"}` with the specified text ("…Nothing was changed. 's.md': not a conflict (planned action: skip)"; "'sub/t.md': not a conflict …" with no r.md; "'sub/t.md': not found in this sync (a subfolder path needs recursive=True)"; "…direction='download' never does…"; "Invalid resolve value for 'r.md'. Use 'keep_drive' or 'keep_local'."); call 6: no `new.txt` on Drive, r.md properties unchanged (`geeSweetImportRevision: "1"`, same source mtime), dry run lists r.md `conflict`, new.txt `upload`.

---

### TC-D294: `download_file` — a call that fails creates no local directories (issue #1012) ⚠️ local-filesystem

**Background:** `download_file` ran `mkdir -p` on the destination before checking `export_format`, so a Workspace file requested without one raised the expected `ValueError` but left the directories behind. It now validates `export_format` first, and fetches a Workspace export before creating anything. A non-Workspace download that fails partway keeps the directory it created (no rollback, since an `rmdir` could race another call writing there; PR #1023 QA round 1).

**Setup:** `/tmp/qa-294/` must NOT exist (`rm -rf /tmp/qa-294`). `{DOC_ID}` is a Google Doc.

**Tool calls**
1. `download_file(file_id="{DOC_ID}", local_path="/tmp/qa-294/new/dir/")` (no `export_format`)
2. `download_file(file_id="{DOC_ID}", local_path="/tmp/qa-294/new/out.pdf")` (no `export_format`)
3. `download_file(file_id="{DOC_ID}", local_path="/tmp/qa-294/new/dir/", export_format="bogus")`
4. `download_file(file_id="{DOC_ID}", local_path="/tmp/qa-294/new/dir/", export_format="xlsx")` (a Sheets format, which Drive refuses for a Doc)
5. After each of calls 1–4: `ls /tmp/qa-294`
6. `download_file(file_id="{DOC_ID}", local_path="/tmp/qa-294/new/dir/", export_format="pdf")`

**Checks**
- Calls 1 and 2 raise `ValueError` "export_format is required for Google Workspace file …".
- Call 3 raises `ValueError` "Unknown export_format 'bogus'. …".
- Call 4 raises Drive's `HttpError 400` "The requested conversion is not supported."
- Step 5: after every one of calls 1–4, `/tmp/qa-294` does not exist.
- Call 6 succeeds: `/tmp/qa-294/new/dir/` is a directory holding `<doc name>.pdf`, and the returned `local_path` is that file.

**Teardown**
`rm -rf /tmp/qa-294`.

**Result** (2026-10-13, Sky, PR #1023 round 1 at `db72e58`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Calls 1 and 2 raised `export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'`. Call 3 raised `Unknown export_format 'bogus'`. Call 4 raised `HttpError 400` "The requested conversion is not supported."
- `/tmp/qa-294` did not exist after calls 1–4. The four calls ran in parallel, so it was checked once after all four rather than after each one.
- Call 6 wrote `/tmp/qa-294/new/dir/mcp-gee-sweet-qa-fixtures-doc.pdf` (20152 bytes).

**Result** (2026-10-13, Sky, PR #1023 round 2 at `894b490`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. Same outcomes as round 1: calls 1–4 raised the expected errors, `/tmp/qa-294` didn't exist after them, and call 6 wrote the 20152-byte PDF.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Under `F2/qa-294/` (absent at start), fixture Doc read only. Calls 1 and 2: "export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'. …". Call 3: "Unknown export_format 'bogus'. …". Call 4: HttpError 400 "The requested conversion is not supported.". `ls` after each of calls 1–4 (run one at a time): qa-294 absent. Call 6 wrote `qa-294/new/dir/mcp-gee-sweet-qa-fixtures-doc.pdf` (20152 B) and returned that path.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — calls 1–2 "export_format is required for Google Workspace file 'mcp-gee-sweet-qa-fixtures-doc'…", call 3 "Unknown export_format 'bogus'…", call 4 HttpError 400 "The requested conversion is not supported."; `qa-294` absent after all four (run in parallel, checked once); call 6 wrote `qa-294/new/dir/mcp-gee-sweet-qa-fixtures-doc.pdf` (20152 B).

---

### TC-D295: `sync_folder(dry_run=True)` — a preview against a `local_path` that doesn't exist creates nothing (issue #1012) ⚠️ local-filesystem

**Background:** `sync_folder` created `local_path` before checking `dry_run`, so a preview against a new directory left it behind, empty. Now only a real run creates it. A dry run plans a missing `local_path` as an empty local side. A real call that `resolve` refuses (its check pass is a dry run) also creates nothing.

**Setup:** `/tmp/qa-295/` must NOT exist (`rm -rf /tmp/qa-295`). `{FOLDER_ID}` holds at least one non-Workspace file. `TEST_FOLDER_ID` holds only Workspace files, so create a scratch subfolder in it (`create_folder`) and put a text file in it (`upload_file(name="a.txt", content="hello", folder_id=...)`). TC-D296 call 3 can reuse that folder.

**Tool calls**
1. `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-295/new/sync/", direction="download", recursive=True, dry_run=True)`
2. `ls /tmp/qa-295`
3. `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-295/new/sync/", convert_markdown=True, resolve={"nope.md": "keep_drive"})` (no `dry_run`)
4. `ls /tmp/qa-295`
5. `sync_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-295/new/sync/", direction="download")`

**Checks**
- Call 1: `dry_run` is `true`, `failed == []`, and `actions` lists every non-Workspace file in `{FOLDER_ID}` as `download`.
- Step 2: `/tmp/qa-295` does not exist.
- Call 3: the response is only `{"error": ...}`, containing "'nope.md': not found in this sync" and "Nothing was changed".
- Step 4: `/tmp/qa-295` still does not exist.
- Call 5: `/tmp/qa-295/new/sync/` is a directory, and `downloaded` names the same files call 1 listed as `download`.

**Teardown**
`rm -rf /tmp/qa-295`. Trash the scratch folder (`delete_file`) once TC-D296 is done with it.

**Result** (2026-10-13, Sky, PR #1023 round 1 at `db72e58`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- First run against `TEST_FOLDER_ID` itself: call 1 returned `actions: []` because that folder holds only Workspace files (Setup now says so). Re-ran against a scratch subfolder holding one uploaded `a.txt`: call 1 listed `a.txt` as `download` ("drive only"), with `failed == []`.
- `/tmp/qa-295` did not exist after call 1 or after call 3.
- Call 3 returned only an `error` containing "'nope.md': not found in this sync" and "Nothing was changed".
- Call 5: `downloaded == ["a.txt"]`, and `/tmp/qa-295/new/sync/a.txt` exists.

**Result** (2026-10-13, Sky, PR #1023 round 2 at `894b490`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. Ran against a scratch folder holding only `a.txt`. Call 1 listed `a.txt` as `download`. `/tmp/qa-295` didn't exist after call 1 or call 3, and call 3 returned the expected `error`. Call 5 downloaded `a.txt`, so the directory now gets created at the first download (`_run_one`), not at the top of the run.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Scratch subfolder with uploaded a.txt. Call 1: dry_run true, failed [], actions [a.txt download "drive only"]. qa-295 absent. Call 3: only error "… Nothing was changed. 'nope.md': not found in this sync (a subfolder path needs recursive=True)". qa-295 still absent. Call 5: downloaded ["a.txt"]; `qa-295/new/sync/a.txt` exists.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — scratch folder `s295` with `a.txt`: call 1 `actions: [a.txt download]`, `failed: []`; call 3 only `{"error"}` with "'nope.md': not found in this sync" and "Nothing was changed"; `qa-295` absent after both; call 5 `downloaded: ["a.txt"]`, `qa-295/new/sync/a.txt` exists.

---

### TC-D296: `download_folder` — a folder ID Drive can't find creates no local directory (issue #1012) ⚠️ local-filesystem

**Background:** `download_folder` created `local_path` before listing the Drive folder, so a listing error left it behind, empty. It now creates `local_path` only once the listing has at least one file to download (see TC-D298 for a folder with none).

**Setup:** `/tmp/qa-296/` must NOT exist (`rm -rf /tmp/qa-296`).

**Tool calls**
1. `download_folder(folder_id="invalidfolderid123xyz", local_path="/tmp/qa-296/new/")`
2. `ls /tmp/qa-296`
3. `download_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-296/new/")`

**Checks**
- Call 1 raises an error from Drive (`HttpError 404`, "File not found").
- Step 2: `/tmp/qa-296` does not exist.
- Call 3: `/tmp/qa-296/new/` is a directory holding the folder's non-Workspace files, as listed in `downloaded`.

**Teardown**
`rm -rf /tmp/qa-296`.

**Result** (2026-10-13, Sky, PR #1023 round 1 at `db72e58`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Call 1 raised `HttpError 404` "File not found", and `/tmp/qa-296` did not exist afterward.
- Call 3 used TC-D295's scratch folder: `downloaded == ["a.txt"]`, and `/tmp/qa-296/new/` held it.

**Result** (2026-10-13, Sky, PR #1023 round 2 at `894b490`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**. Call 1 raised the 404, and `/tmp/qa-296` didn't exist afterward. Call 3 against the scratch folder downloaded `a.txt` into `/tmp/qa-296/new/`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1 returned `{"error": "<HttpError 404 … returned \"File not found: .\" …>"}` (an error result rather than a raised exception, carrying Drive's 404). qa-296 absent. Call 3 (TC-D295's scratch folder): downloaded ["a.txt"], `qa-296/new/a.txt` present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 returned `{"error": "<HttpError 404 … File not found: .>"}` (returned as an error dict rather than raised; the case says "raises"), `qa-296` absent; call 3 (s295) `downloaded: ["a.txt"]` into `qa-296/new/`.

---

### TC-D297: `sync_folder` — a real run creates `local_path` only at its first local write (issue #1012, PR #1023 QA round 1) ⚠️ local-filesystem

**Background:** a real `sync_folder` run used to create `local_path` before its first Drive call, so a bad `folder_id` or an upload-only sync, neither of which writes anything locally, left it behind, empty. Now it's created at the first file download or Drive-only subfolder.

**Setup:** `/tmp/qa-297/` must NOT exist (`rm -rf /tmp/qa-297`). `{SCRATCH_FOLDER_ID}` is a scratch Drive folder holding one uploaded non-Workspace file `a.txt` (as in TC-D295's setup) and nothing else.

**Tool calls**
1. `sync_folder(folder_id="invalidfolderid123xyz", local_path="/tmp/qa-297/new/", direction="download")`
2. `sync_folder(folder_id="{SCRATCH_FOLDER_ID}", local_path="/tmp/qa-297/new/", direction="upload")`
3. After each of calls 1–2: `ls /tmp/qa-297`
4. `sync_folder(folder_id="{SCRATCH_FOLDER_ID}", local_path="/tmp/qa-297/new/", direction="download")`

**Checks**
- Call 1 raises Drive's `HttpError 404` "File not found".
- Call 2: `uploaded == []`, `downloaded == []`, `failed == []`. `list_files(folder_id="{SCRATCH_FOLDER_ID}")` still lists only `a.txt`.
- Step 3: after both calls, `/tmp/qa-297` does not exist.
- Call 4: `downloaded == ["a.txt"]`, and `/tmp/qa-297/new/a.txt` exists.

**Teardown**
`rm -rf /tmp/qa-297`. Trash `{SCRATCH_FOLDER_ID}`.

**Result** (2026-10-13, Sky, PR #1023 round 2 at `894b490`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Call 1 raised `HttpError 404` "File not found".
- Call 2: `uploaded == []`, `downloaded == []`, `failed == []`, and `skipped == ["a.txt"]`. `list_files` still listed only `a.txt`.
- `/tmp/qa-297` didn't exist after calls 1–2. These two calls ran in parallel, so it was checked once after both.
- Call 4: `downloaded == ["a.txt"]`, and `/tmp/qa-297/new/a.txt` exists.
- Side probe, not part of the checks: a scratch folder whose only content was a subfolder `sub/` holding `b.txt`. `sync_folder(..., local_path=<missing>/subonly/, direction="download", recursive=True)` returned `downloaded == ["sub/b.txt"]` and created `subonly/sub/b.txt`, so the Drive-only-subfolder path creates `local_path` too.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Call 1: `{"error": "<HttpError 404 … File not found: . …>"}` (returned, not raised). Call 2 (upload): uploaded/downloaded/failed [], skipped ["a.txt"]; list_files still only a.txt. qa-297 absent after each. Call 4: downloaded ["a.txt"], `qa-297/new/a.txt` exists.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — call 1 `{"error": "<HttpError 404 … File not found …>"}` (error dict, not raised); call 2 (upload) uploaded/downloaded/failed empty, `skipped: ["a.txt"]`, Drive still only a.txt; `qa-297` absent after both; call 4 `downloaded: ["a.txt"]`, file exists.

---

### TC-D298: `download_folder` — a folder with nothing to download creates no local directory (issue #1012, PR #1023 QA round 1) ⚠️ local-filesystem

**Background:** `download_folder` used to create `local_path` even when every entry was skipped (Workspace files with no `export_format`, subfolders), leaving it empty. It now creates it only once it has at least one file to download.

**Setup:** `/tmp/qa-298/` must NOT exist (`rm -rf /tmp/qa-298`). `{FOLDER_ID}` holds only Workspace files and subfolders (true of `TEST_FOLDER_ID`; see TC-D295's result).

**Tool calls**
1. `download_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-298/new/")` (no `export_format`)
2. `ls /tmp/qa-298`
3. `download_folder(folder_id="{FOLDER_ID}", local_path="/tmp/qa-298/new/", export_format="pdf")`

**Checks**
- Call 1: `downloaded == []`, and every entry is in `skipped`.
- Step 2: `/tmp/qa-298` does not exist.
- Call 3: `downloaded` lists each Workspace file as `<name>.pdf`, and `/tmp/qa-298/new/` holds them.

**Teardown**
`rm -rf /tmp/qa-298`.

**Result** (2026-10-13, Sky, PR #1023 round 2 at `894b490`, `mcp-gee-sweet-sky` reconnected after reset, OAuth, Shared Drive): ✅ **PASS**.
- Call 1: `downloaded == []`. All 5 entries were in `skipped`: 3 Workspace files plus the 2 scratch subfolders from this pass.
- Step 2: `/tmp/qa-298` did not exist.
- Call 3: `downloaded == ["mcp-gee-sweet-qa-fixtures.pdf", "mcp-gee-sweet-qa-fixtures-doc.pdf", "mcp-gee-sweet-qa-large-doc.pdf"]`, and all three are in `/tmp/qa-298/new/`. The subfolders stayed in `skipped`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa, SA on the Shared Drive); every check matched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — Run against my qa-293 scratch folder (two converted Docs + subfolder `sub`) instead of `TEST_FOLDER_ID`, whose PDF export would read the fixture spreadsheet (run-1 rules) and every other shard's run folder. Call 1: downloaded [], skipped ["r.md","s.md","sub"]. qa-298 absent. Call 3 (pdf): downloaded ["r.md.pdf","s.md.pdf"], sub still skipped; both in `qa-298/new/`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — `TEST_FOLDER_ID` (read only): call 1 `downloaded: []`, all 26 entries skipped; `qa-298` absent; call 3 (pdf) downloaded 11 PDFs (the 3 fixtures plus 8 other shards'/older runs' Docs), all present on disk, subfolders skipped. `failed` has two duplicate-filename entries because three Docs share the name `ash-1094-md-lists-blocks.md` (fixture-folder drift, PR #351 behavior).

### TC-D300: Folder transfers see every child of a folder with more than 1,000 entries (issue #1165) ⚠️ local-filesystem

**Background:** `download_folder`, `sync_folder`, and `upload_local_folder(skip_if_exists=True)` listed a folder with one `pageSize=1000` request and never followed `nextPageToken`. Past 1,000 children, `download_folder` silently skipped the rest, and the two upload paths treated files past the first page as missing and uploaded duplicates. Each listing now reads every page.

**Setup:**
1. `rm -rf /tmp/qa-300 && mkdir -p /tmp/qa-300/src && for i in $(seq -w 1 1005); do printf x > /tmp/qa-300/src/f$i.txt; done` (1,005 one-byte files, `f0001.txt` … `f1005.txt`).
2. `create_folder(name="qa-300-pagination", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{P}`.

**Tool calls**
1. `upload_local_folder(local_path="/tmp/qa-300/src", parent_folder_id="{P}")`
2. `upload_local_folder(local_path="/tmp/qa-300/src", parent_folder_id="{P}")` (again; `skip_if_exists` defaults to `true`)
3. `sync_folder(folder_id="{P}", local_path="/tmp/qa-300/src", direction="upload")`
4. `download_folder(folder_id="{P}", local_path="/tmp/qa-300/dl/")`
5. `ls /tmp/qa-300/dl | wc -l`

**Checks**
- Call 1: 1,005 entries in `uploaded`, `failed == []`.
- Call 2: `uploaded == []` and all 1,005 names in `skipped`. Before the fix, the ~5 names past Drive's first page were uploaded again as duplicates.
- Call 3: `uploaded == []`, `failed == []`, `conflicts == []`. A name in `failed` with a collision error means call 2 or 3 created a duplicate.
- Call 4: 1,005 entries in `downloaded`, `failed == []`.
- Step 5: `1005`.

**Teardown**
`delete_file(file_id="{P}")`, then `rm -rf /tmp/qa-300`.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 1 (Sky)**
Verified via `mcp-gee-sweet-sky` (OAuth) on the Shared Drive at head `601b0b3e`. Call 1: 1,005 `uploaded`, `failed == []`. Call 2: `uploaded == []`, 1,005 `skipped`. Call 3 (written with `result_local_path`, since the inline result is large): `uploaded`/`failed`/`conflicts` empty, 1,005 `skipped`. Call 4: 1,005 `downloaded`, `failed == []`, `size_bytes: 1005`. Step 5: `1005`. Call 1 takes over 2 minutes, so the client moves it to the background.

**Result (2026-10-26) ✅ PASS — PR #1261 QA round 2 (Sky)**
Re-run at head `959ad211` (dedupe by `id`, `pageSize` default 1000, clearer page-cap error) via `mcp-gee-sweet-sky` (OAuth) on the Shared Drive. Calls 1 to 4 and step 5 matched exactly as in round 1: 1,005 uploaded, then 1,005 skipped, 1,005 skipped by the sync with no conflicts or failures, then 1,005 downloaded, and `1005` files on disk.

**Result (2026-11-08) ❌ FAIL — ornithomimus release pass, shard F2 on `kai-sa`** — Local tree under `F2/qa-300/` (1,005 one-byte files). Call 1 never returned to the client: Claude Code aborted it after 1800 s with no response or progress ("sent no response or progress for 1800s"). The server kept going and finished at 18:32:02Z (access log `"TOOL upload_local_folder" 200 1990.503s`). On the SA it uploads serially at ~2 s per file (server log), and upload_local_folder sends no progress notifications. Drive then held only 1,004 files: `f0525.txt` was never created, and the server log has no line for it at all (an 8 s gap between f0524 and f0526, no warning or error). Its `failed` entry, if any, was in the lost response. Pagination itself works. Call 2: uploaded ["f0525.txt"], skipped the other 1,004 including f1001–f1005, failed []. Call 3 (result_local_path outside local_path): uploaded/failed/conflicts empty, 1,005 skipped. Call 4: 1,005 downloaded, failed [], size_bytes 1005. Step 5: 1005. What fails is call 1 ("1,005 uploaded, failed == []"): through Claude Code a 1,005-file SA upload can't complete, and one file silently wasn't uploaded. Filed as #1416: (a) upload_local_folder has no progress notifications, so a long upload trips the client's idle timeout, plus it is ~2 s/file serial on an SA (OAuth took ~2 min for the same case on 2026-10-26); (b) a per-file upload failure is not logged server-side, so f0525's cause is unknown.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard D on `kai-sa`** — Call 1 never returned: Claude Code aborted it after 1800 s with "sent no response or progress for 1800s". The server finished later (access log `"TOOL upload_local_folder" 200 2015.551s`), so its `uploaded`/`failed` lists were lost. This time a paginated scratch listing found all 1,005 names, distinct, no duplicates, and the server log has no error lines for any file. Calls 2–5 passed: call 2 `uploaded: []`, all 1,005 `skipped`, `failed: []`; call 3 (`result_local_path` outside `local_path`) 1,005 skipped, uploaded/conflicts/failed empty; call 4 1,005 `downloaded`, `failed: []`, `size_bytes` 1005; step 5 `1005`. Pagination works; the failure is the same as the ornithomimus pass, open issue #1416.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1416 re-check by Aziz @ bf953110 (contains 7730af80, merged PR #1800), a throwaway stdio server from that source, service account on the Shared Drive; local files under the job's scratch dir instead of /tmp** — Call 1: 1,005 in `uploaded` (sorted, `f0001.txt`…`f1005.txt`), `failed == []`, returned in 498 s with 1,005 progress notifications (the ornithomimus run failed here at the client's 1,800 s timeout). Call 2: `uploaded == []`, all 1,005 in `skipped` (2 s). Call 3 (`sync_folder` upload, result written via `result_local_path`): `uploaded`/`failed`/`conflicts` all empty, 1,005 skipped. Call 4: 1,005 in `downloaded`, `failed == []`. Step 5: `1005`. Folder trashed, local files removed. (A first attempt's call 4 errored on a harness mistake, a `result_local_path` that `download_folder` doesn't take; downloading from that folder after restoring it from the trash got 389, the restore still in progress, so the whole case was run again clean. Calls 1–3 of that attempt matched this run.)

---

### TC-D302: `upload_file` Markdown renders with our converter, the same way every run (issue #1102) ⚠️ requires-oauth ⚠️ local-filesystem

**Background:** `upload_file(source_format="markdown")` converted with Python-Markdown's `extra` extension. With `convert_to_doc=True` it handed that HTML to Drive's import, which flattened every nested list, left `[ ]`/`[x]` as literal text, didn't link bare URLs, and set code blocks in monospace on some runs and Arial on others. A Markdown Doc is now written through `create_doc(content_format="markdown")`'s path, images included. Without `convert_to_doc`, the uploaded HTML comes from the same converter.

**Setup:**
1. `rm -rf /tmp/qa-302 && mkdir -p /tmp/qa-302 && uv run python -c "from PIL import Image; Image.new('RGB', (40, 20), 'red').save('/tmp/qa-302/red.png')"`
2. Let `MD` be this content (with real newlines):
   ````
   # EP-8 check

   - top item
     - nested item
       - deeper item
   - second top

   - [ ] open task
   - [x] done task

   Inline `code span`. See https://example.com for more.

   ```python
   def f():
       return 1
   ```

   ![red](/tmp/qa-302/red.png)
   ````

**Tool calls**
1. `upload_file(name="qa-302-run1.md", content=MD, source_format="markdown", folder_id="{FOLDER_ID}", convert_to_doc=True)`
2. The same call with `name="qa-302-run2.md"`, then again with `name="qa-302-run3.md"`.
3. `get_doc_structure(doc_id=<call 1's fileId>)`
4. `get_doc_as_markdown(doc_id=<fileId>)` for each of the three Docs.
5. `upload_file(name="qa-302-raw.html", content=MD, source_format="markdown", folder_id="{FOLDER_ID}")` (no `convert_to_doc`)
6. `download_file(file_id=<call 5's fileId>, local_path="/tmp/qa-302/")`, then `cat /tmp/qa-302/qa-302-raw.html`.

**Checks**
- Call 1 returns `fileId`, `name: "qa-302-run1.md"`, `parent`, `web_link`, and `images` with one entry for `/tmp/qa-302/red.png`: a `fileId`, `shared: false` (the temporary share was revoked after embedding; `true` would mean it was left in place), no `error` or `revoke_error`.
- Call 3: "nested item" has `bullet.nestingLevel` 1 and "deeper item" 2, in the same `listId` as "top item" (level 0). "open task" has a `bullet` and no glyph in its text (a native checkbox), and "done task" has no `bullet` and starts with `☑` and a tab (#1280); neither has `[ ]` or `[x]`. The run `https://example.com` has `link_url` `https://example.com`. One paragraph has an inline-image run.
- Call 4: all three exports are identical apart from the image's temporary `docs-images-rt` URL, which differs per Doc. Each has the nested list at three levels, `- [ ] open task` and `- [x] done task`, `` `code span` ``, the linked URL, and the code block as a ```` ``` ```` fence (the export fences a paragraph only when it's set in Courier New, so this confirms the code font on every run).
- Call 6's HTML has `<li>nested item` inside a nested `<ul>`, and `<a href="https://example.com">`. Before the fix, Python-Markdown's 2-space sub-bullet came out as a sibling item.

**Teardown**
`delete_file` on the three Docs, call 5's file, and each run's uploaded image (`images[0].fileId`), then `rm -rf /tmp/qa-302`.

**Result (2026-10-28) ✅ PASS — PR #1283 QA round 1 (Kit)**
Run via `mcp-gee-sweet-kit` (OAuth) in `TEST_FOLDER_ID` on the Shared Drive, at head `9f07b5b0`. Call 1 returned `fileId`, `name`, `parent`, `web_link`, and one `images` entry with a `fileId`, `shared: false`, and no `error`/`revoke_error`. The case text had expected `shared: true`; corrected above, since `false` means the share was revoked. Call 3: levels 0/1/2 in one `listId`, tasks `☐ open task` / `☑ done task` with a `bullet`, the URL run linked, and one inline-image run. Call 4: the three exports match apart from each image's `docs-images-rt` URL, with the nested list at three levels, both tasks, `` `code span` ``, the linked URL, and the code fenced. Call 6: `<li>nested item` sits inside a nested `<ul>`, plus `<a href="https://example.com">`. Not part of this case: the same probe with a 6000x5000 PNG returned the image error "…or pass auto_downscale=True…", a parameter `upload_file` doesn't take, and a footnote and a definition list came out as literal text (both sent back in round 1).

**Result (2026-10-28) ✅ PASS — PR #1283 QA round 2 (Kit)**
Re-run at head `56895d03` (the round-1 fixes plus a `develop` merge bringing #1180's `dropped_links`) via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive. Calls 1 to 6 matched round 1 exactly: `shared: false` image outcomes, levels 0/1/2 in one `listId`, `☐`/`☑` tasks, the linked URL, an inline-image run, three exports identical once the `docs-images-rt` URLs are normalized, and a nested `<ul>` plus `<a href="https://example.com">` in the raw HTML. Not part of this case: `auto_downscale=True` with a 6000x5000 PNG returned `downscaled: true`, and a no-scheme link came back under `dropped_links` (`reason: no_scheme`).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard F2 on `kai-sa`** — SA in the Shared Drive run folder (tag is personal-Drive quota); image at my scratch `F2/qa-302/red.png`. Call 1: fileId, name qa-302-run1.md, parent, web_link, images[0] {fileId, shared: false}, no error. Structure: top/nested/deeper at levels 0/1/2 in one listId, tasks `☐ open task`/`☑ done task` bulleted, `https://example.com` run linked, one inline-image run. The three exports are identical apart from the docs-images-rt URL, each with three-level list, `- [ ] open task`/`- [x] done task`, `` `code span` ``, linked URL, fenced code. Raw HTML: `<li>nested item` in a nested `<ul>`, `<a href="https://example.com">`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard O on `kai-oauth`** — OAuth into the Shared Drive run folder; image at scratch `O/qa-302/red.png`. Call 1: fileId, name `qa-302-run1.md`, parent, web_link, images[0] {src, fileId, shared: false}, no error/revoke_error (runs 2 and 3 same). Structure: top/nested/deeper at levels 0/1/2 in one listId; `☐ open task`/`☑ done task` bulleted; `https://example.com` run linked; one inline-image run. The three exports are identical apart from the docs-images-rt URL: three-level list, `- [ ] open task`/`- [x] done task`, `` `code span` ``, `[https://example.com](https://example.com)`, fenced code. Raw HTML: `<li>nested item` inside a nested `<ul>`, `<a href="https://example.com">`. Local scratch removed.

**Result (2026-12-18) ⚠️ PARTIAL — PR #1945 round 1 (`84705cce`), Sky.** Call 1 without the image line, then the raw read and the export: list levels 0/1/2, "open task" a list item with no glyph, "done task" unbulleted `☑` and a tab, the URL linked, the code fenced. The image, the two repeat runs, and calls 5 and 6 not run; this PR doesn't change them. Trashed.

### TC-D345: Converted uploads in a batch all keep the local mtime: the restamp waits for the conversion's own write (#1415) ⚠️ local-filesystem

_Was TC-D304 until #1674, when another case kept that ID._

**Background:** A converted upload's `modifiedTime` restamp used to go out as soon as `create()` returned. Drive's conversion finishes a second or two later, and its write at the file's next `version` moved `modifiedTime` to just after the import's revision, over a restamp that had already landed. It happened to a fraction of a batch: 3 of 16 Sheets in the ornithomimus release pass (TC-D267's Result), and 3 of 24 under OAuth and 6 of 24 under a service account when probed. The restamp now waits until the file's `version` passes the one `create()` returned (`_await_import_write`, `docs/design/converted-upload-restamp.md`). One file can't show it, so this case uploads 24 at once, which is where it showed.

**Setup**
Create a scratch Drive folder `{FOLDER_ID}` on the Shared Drive (a service account identity reproduced the old drift most often). Locally, create `/tmp/qa-304/` holding 24 CSVs: `row01.csv` … `row21.csv`, each `a,b\n<n>,2\n`, plus `報告書.csv`, `データ.csv` and `表格.csv`, each `a,b\n1,2\n` (TC-D265's drift hit a CJK name). Set every file's mtime to 2023-01-01: `touch -t 202301010000 /tmp/qa-304/*.csv`.

**Tool calls**
1. `upload_local_folder(local_path="/tmp/qa-304", parent_folder_id={FOLDER_ID}, convert=True)`
2. Wait at least 60 seconds, then `refresh_cache(folder_id={FOLDER_ID})` and `list_files(folder_id={FOLDER_ID})`
3. `sync_folder(folder_id={FOLDER_ID}, local_path="/tmp/qa-304", direction="bidirectional", export_format="csv", dry_run=True)`
4. Run calls 1 to 3 twice more, each time into a fresh `{FOLDER_ID}`.

**Checks**
- Call 1: all 24 names in `uploaded`; `failed` and `skipped_unverified` are empty. Since #1416 `upload_local_folder` uploads several files at once (`_UPLOAD_FOLDER_CONCURRENCY`), so at about 6 s per converted file under OAuth the call takes well under a minute (it took two to three minutes when files went one at a time). The wait for each import adds up to about a second per file on top of that (about 0.2 s on average, measured in PR #1648 QA round 1), never 15 seconds per file.
- Call 2: 24 Google Sheets, each named without `.csv`, and every one's `modified_time` is the local mtime in UTC (`2023-01-01T08:00:00.000Z` on a machine in Pacific time). None is today's date. Before the fix, some of them were.
- Call 3: 24 `actions`, every one `skip` with reason "in sync". None is `download` ("drive newer by …") or `conflict`.
- All three runs pass: 72 Sheets, none drifted.

**Teardown**
Trash each `{FOLDER_ID}` with its contents, then `rm -rf /tmp/qa-304`.

**Result (2026-11-27) ✅ PASS — PR #1648 QA round 1, head `e4b43b88`, via `mcp-gee-sweet-sky` (OAuth) in `TEST_FOLDER_ID` on the Shared Drive.** All three runs: call 1 uploaded all 24 with `failed` and `skipped_unverified` empty, taking 120–154 s (moved to the background by the client after 120 s). Call 2: 24 Sheets named without `.csv`, every `modified_time` `2023-01-01T08:00:00.000Z`. Call 3: 24 `skip` "in sync". 72 Sheets, none drifted. Not part of this case: a fresh interpreter running this head's `_upload_local_file` under the service account (`service_account.json`), 24 files 8 at a time, uploaded 24 and none had drifted at +60 s; and timing 6 sequential OAuth uploads with and without `_await_import_write` gave 6.23 s and 6.00 s per file, so the wait added about 0.2 s on average. A `sync_folder(convert_markdown=True, direction="upload")` of two `.md` files also kept `2023-01-01T08:00:00.000Z` and planned both "in sync".

**Result (2026-11-27) ✅ PASS — PR #1648 QA round 2, head `16d465a1`, via `mcp-gee-sweet-sky` (OAuth) in `TEST_FOLDER_ID` on the Shared Drive.** One run after the shielded-restamp fix: call 1 uploaded all 24 with `failed` and `skipped_unverified` empty; call 3 planned all 24 `skip` "in sync". Not part of this case: a fresh interpreter running this head's `_upload_local_file(convert=True)` was cancelled while `_await_import_write` ran. The call raised its cancellation after 6.7 s, once the shielded wait and restamp finished, and the Sheet read `2023-01-01T08:00:00.000Z` at +60 s.

**Result (2026-11-27) ✅ PASS (happy path only) — PR #1648 QA round 3, head `6fe1d92e`, via `mcp-gee-sweet-sky` (OAuth) on the Shared Drive.** The fix touches only the poll's error path (a rate-limit 403 keeps polling), so this round ran one converted upload instead of the 24-file batch: `upload_local_file(convert=True)` of a 2023-01-01 CSV gave a Sheet whose `modified_time` was `2023-01-01T08:00:00.000Z`, and `sync_folder(export_format="csv", dry_run=True)` planned it "in sync". A live rate-limit 403 can't be produced on demand, so the new path is covered by `TestRestampWaitsForImportWrite::test_rate_limit_403_keeps_polling` and `tests/test_http_errors.py::TestIsRateLimit403`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard D on `kai-sa`** — Three runs into fresh folders `s304-run1/2/3`, one after another. Each call 1 uploaded all 24 with `failed` and `skipped_unverified` empty, taking 22 s, 6 s and 5 s (access log). Call 2: I ran `refresh_cache` on run 1, then read all three folders with a scratch listing (not `list_files`), more than 60 s after each upload. Each folder held 24 Google Sheets with no `.csv` names, and every `modifiedTime` was `2023-01-01T08:00:00.000Z`. Call 3 (dry run, csv): 24 `skip` "in sync" in each run. 72 Sheets, none drifted.

**Result (2026-12-06) ⚠️ PARTIAL — PR #1800 QA round 1, head `e3ce7d07`, via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive.** One run of three. Call 1 uploaded all 24, with `failed` and `skipped_unverified` empty, in 24.3 s (access log), now that 8 upload at once. At +60 s every Sheet's `modified_time` was `2023-01-01T08:00:00.000Z`, and call 3 planned all 24 `skip` "in sync". Runs 2 and 3 weren't done because the round was sent back.

**Result (2026-12-06) ✅ PASS — PR #1800 QA round 2, head `2e69dd6b` (4 at once, anyio task group), via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive.** All three runs, each into a fresh folder: call 1 uploaded all 24, with `failed` and `skipped_unverified` empty, in 47.2 s, 44.2 s and 46.4 s. These ran alongside TC-D331's 1,005-file upload on the same server. At +60 s all 72 Sheets read `2023-01-01T08:00:00.000Z`, and each call 3 planned all 24 `skip` "in sync".

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Kit's update for #1416 checked by Aziz @ bf953110, a throwaway stdio server from that source, service account on the Shared Drive; local files under the job's scratch dir instead of /tmp** — 24 CSVs (21 `rowNN.csv` + `報告書.csv`, `データ.csv`, `表格.csv`), mtime 2023-01-01 local. Three runs, each into a fresh folder: call 1 took 47 s, 49 s, 47 s (well under a minute, as the updated case expects), 24 in `uploaded` each time, `failed` and `skipped_unverified` empty. Call 2 (after 65 s, `refresh_cache` + `list_files`): 24 Google Sheets each run, none named `.csv`, every `modified_time` `2023-01-01T08:00:00.000Z`. Call 3 (bidirectional dry run): 24 actions, all `skip` "in sync". 72 Sheets, none drifted. Folders trashed. (A first attempt stopped after run 1's call 1, 24 uploaded in 56 s, on a harness parsing mistake; its folder was trashed and the case run again in full.)

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Local files under the job's scratch folder instead of `/tmp`. Three runs, each into a fresh folder: 24 in `uploaded`, `failed` and `skipped_unverified` empty. All 72 Sheets have no `.csv` in their names and read `2023-01-01T08:00:00.000Z` (run 1 through `list_files`, runs 2 and 3 through a raw Drive listing). Each call 3 planned 24 `skip` "in sync". Call times weren't measured.

### TC-D331: A large `upload_local_folder` finishes through the client, and a failed file is logged (#1416) ⚠️ local-filesystem

**Background:** TC-D300's call 1 failed in the ornithomimus release pass: under a service account on the Shared Drive, `upload_local_folder` uploaded 1,005 files one at a time at about 2 s each and sent no progress notifications, so Claude Code gave up after 1800 s, and the server finished at about 1990 s. One file wasn't uploaded, and the server log had no line for it, so its `failed` entry was lost with the response. Several uploads now run at once (`_UPLOAD_FOLDER_CONCURRENCY`), each sends a progress notification as it finishes, and each failed file is logged as a warning.

**Setup**
1. Use the service account server (`kai-sa`, or the lane's server configured for the service account): that's where the failure was found. The server must log to a file: `DEBUG_LEVEL` and `LOG_FILE` set in its `.env`. Call that file `{LOG}`.
2. `rm -rf /tmp/qa-331 && mkdir -p /tmp/qa-331/src && for i in $(seq -w 1 1005); do printf x > /tmp/qa-331/src/f$i.txt; done`
3. `printf x > /tmp/qa-331/src/zz-unreadable.txt && chmod 000 /tmp/qa-331/src/zz-unreadable.txt` (one file the server can't read; skip this step, and the checks on it, if the server runs as root).
4. `create_folder(name="qa-331-concurrency", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{P}`.

**Tool calls**
1. `upload_local_folder(local_path="/tmp/qa-331/src", parent_folder_id="{P}")`. Note how long it takes.
2. `grep "upload_local_folder: zz-unreadable.txt failed" {LOG}`
3. `sync_folder(folder_id="{P}", local_path="/tmp/qa-331/src", direction="upload", dry_run=True, result_local_path="/tmp/qa-331-sync.json")`. (Not `search_files`: it has no page token and returns at most 1,000 files.)

**Checks**
- Call 1 returns to the client: no 1800 s timeout. 1,005 entries in `uploaded`, in sorted order (`f0001.txt` first, `f1005.txt` last), and `failed` holds exactly one entry, `zz-unreadable.txt`, with a permission error. Under a service account it takes a few minutes, not half an hour (a fresh-interpreter run of this change uploaded 1,005 in 466 s four at a time, against about 1,990 s one at a time). If the client shows progress, it counts up to 1006.
- Step 2: one `WARNING` line naming `zz-unreadable.txt` and its error.
- Call 3: every `f*.txt` (1,005) is planned `skip` "in sync", none `conflict` (a duplicate name would be a `collision`); `zz-unreadable.txt` is `upload` or `local_read_fail`, either is fine.

**Teardown**
`chmod 600 /tmp/qa-331/src/zz-unreadable.txt`, trash `{P}` with its contents, then `rm -rf /tmp/qa-331 /tmp/qa-331-sync.json`.

**Result (2026-12-06) ✅ PASS — PR #1800 QA round 1, head `e3ce7d07`, via `mcp-gee-sweet-kit` (OAuth, not the service account; this slot has no SA server) on the Shared Drive.** Call 1 returned to the client in 224.5 s (access log) with 1,005 `uploaded` in sorted order (`f0001.txt` first, `f1005.txt` last) and `failed` = `[{"name": "zz-unreadable.txt", "error": "[Errno 13] Permission denied: …"}]`. No upload got a rate-limit refusal. Progress notifications weren't observable, because Claude Code moved the call to the background after 120 s. Step 2: one line, `WARNING … upload_local_folder: zz-unreadable.txt failed: [Errno 13] Permission denied: …`. Call 3 (the `sync_folder` dry run): 1,005 `f*.txt` planned `skip` "in sync", and `zz-unreadable.txt` planned `upload` "local only". Call 3 as first written (`search_files` with page tokens) couldn't be run, since `search_files` takes no page token; the case now uses only the `sync_folder` dry run. Not part of this case: calling upload_local_folder again skipped all 1,005 (TC-D300's call 2).

**Result (2026-12-06) ✅ PASS — PR #1800 QA round 2, head `2e69dd6b` (4 at once, anyio task group), via `mcp-gee-sweet-kit` (OAuth, not the service account) on the Shared Drive.** Call 1 returned to the client in 454.6 s (access log), with TC-D345's three runs on the same server part of that time. It listed 1,005 `uploaded` in sorted order (`f0001.txt` … `f1005.txt`) and `failed` = `zz-unreadable.txt` (Errno 13). No upload got a rate-limit refusal. Step 2: one `WARNING … upload_local_folder: zz-unreadable.txt failed: [Errno 13] Permission denied: …` line from this run. Call 3: 1,005 `f*.txt` planned `skip` "in sync", and `zz-unreadable.txt` planned `upload` "local only". Progress notifications still weren't observable, since Claude Code moved the call to the background.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1416 re-check by Aziz @ bf953110 (contains 7730af80, merged PR #1800), a throwaway stdio server from that source, service account on the Shared Drive, `DEBUG_LEVEL=INFO` + `LOG_FILE` set; local files under the job's scratch dir instead of /tmp** — Call 1 returned to the client in **496 s** (no timeout; the ornithomimus run took ~1,990 s): `uploaded` 1,005 names in sorted order, `f0001.txt` first, `f1005.txt` last; `failed` exactly one entry, `zz-unreadable.txt`, `[Errno 13] Permission denied`. The client received **1,006 progress notifications**, the last `1006/1006`. Step 2: one `WARNING mcp_gee_sweet.tools.drive.transfer upload_local_folder: zz-unreadable.txt failed: [Errno 13] Permission denied: …` line. Call 3 (dry run, `result_local_path`): all 1,005 `f*.txt` planned `skip` "in sync", none `conflict`/`collision`; `zz-unreadable.txt` planned `upload` ("local only"). Folder trashed, local files removed with the scratch dir.

### TC-D334: A Drive error that ends a transfer call is a logged tool error (#1340) ⚠️ local-filesystem

**Background:** #1278 (#1275) made `upload_local_file`, `upload_local_folder`, `download_folder` and `sync_folder` return a Drive error as `{"error": ...}`. The client saw the same text it had seen as a tool error, but the server stopped logging the error and recorded the call as a 200, while `download_file` and `upload_file` still raised. Since #1340 every Drive tool raises an error that ends its call. The server logs it with its traceback, records a 500, and gives the client its text as a tool error. A storage-quota error gets the identity's advice there, not in each tool. One file's failure inside a folder call is still a `failed` entry.

**Setup**
1. The server must log to a file: `DEBUG_LEVEL=INFO` and `LOG_FILE` in its `.env`. Call that file `{LOG}`. Without one, run the tool calls and skip the log checks.
2. `rm -rf /tmp/qa-334 && mkdir -p /tmp/qa-334/src && printf x > /tmp/qa-334/src/a.txt`

**Tool calls**
1. `upload_local_file(local_path="/tmp/qa-334/src/a.txt", parent_folder_id="qa-bogus-folder-1340")`
2. `upload_local_folder(local_path="/tmp/qa-334/src", parent_folder_id="qa-bogus-folder-1340")`
3. `download_folder(folder_id="qa-bogus-folder-1340", local_path="/tmp/qa-334/down")`
4. `sync_folder(folder_id="qa-bogus-folder-1340", local_path="/tmp/qa-334/src")`
5. `grep -E '"TOOL (upload_local_file|upload_local_folder|download_folder|sync_folder)" ' {LOG} | tail -4`
6. `grep -c "Reporting HttpError to the client" {LOG}` before call 1 and again after call 4.

**Checks**
- Calls 1–4 each fail as a tool error (`isError: true`) whose text is Drive's `HttpError 404 … "File not found: ."` (Drive leaves the ID out of this message). None returns a result with an `error` key.
- `/tmp/qa-334/down` doesn't exist after call 3.
- Step 5: four lines, one per tool, each with status `500`.
- Step 6: the count went up by 4, one `WARNING` with a traceback per call.

**Teardown**
`rm -rf /tmp/qa-334`

**Result (2026-12-13) ✅ PASS — PR #1877 QA round 1 (Kit), head `668bd6b3`, via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive; `LOG_FILE`/`ACCESS_LOG_FILE` set.** Calls 1–4 each failed as a tool error with Drive's `HttpError 404 … "File not found: ."`; none returned an `error` key. `/tmp/qa-334/down` didn't exist after call 3. Step 5: four access-log lines, `upload_local_file`, `upload_local_folder`, `download_folder`, `sync_folder`, each `500`. Step 6: four `WARNING mcp_gee_sweet.server Reporting HttpError to the client` lines from these calls, each followed by a traceback from this worktree's `server.py`. The total count went up by more than 4, because other team servers write to the same `/tmp/mcp-gee-sweet.log`. Matched these four by timestamp and request URL instead.

### TC-D335: A backslash in a Drive query value is escaped (#1166) ⚠️ local-filesystem

**Background:** the MIME filter's escape handled the single quote but not the backslash, so a value ending in `\` escaped the closing quote and Drive answered with a 400. `_upload_local_file`'s name lookup escaped by hand. Every value a Drive query compares now goes through `_drive_query_literal`.

In the calls below, `text/plain\` is the MIME string ending in one backslash (`"text/plain\\"` in JSON), and `qa\` is a file name ending in one backslash.

**Setup**
1. `create_folder(name="qa-335-escaping", parent_folder_id="{FOLDER_ID}")`; call the returned ID `{P}`.
2. `rm -rf /tmp/qa-335 && mkdir -p /tmp/qa-335/src && printf x > '/tmp/qa-335/src/qa\'`

**Tool calls**
1. `list_files(folder_id="{P}", mime_type="text/plain\")`
2. `search_files(query="qa", mime_type="text/plain\")`
3. `download_folder(folder_id="{P}", local_path="/tmp/qa-335/down", mime_type_filter="text/plain\")`
4. `upload_local_file(local_path="/tmp/qa-335/src/qa\", parent_folder_id="{P}")`
5. The same call again.

**Checks**
- Calls 1–3 succeed with nothing found: `list_files` returns `[]`, `search_files` returns `files: []` with no `error`, and `download_folder` returns empty `downloaded` and `failed`. No call reports a 400 or `Invalid Value`.
- Call 4 uploads a file named `qa\` (`skipped: false`).
- Call 5 returns `skipped: true` with call 4's `fileId`: the name lookup matched the backslash literally.

**Teardown**
Trash `{P}` with its contents, then `rm -rf /tmp/qa-335`.

**Result (2026-12-13) ✅ PASS — PR #1877 QA round 1 (Kit), head `668bd6b3`, via `mcp-gee-sweet-kit` (OAuth) on the Shared Drive.** Call 1 `list_files` returned `[]`. Call 2 `search_files` returned `{"files": [], "exhaustive": true}` with no `error`. Call 3 `download_folder` returned empty `downloaded`/`failed`. No call reported a 400. Call 4 uploaded `qa\` (`skipped: false`). Call 5 returned `skipped: true` with call 4's `fileId`. Folder trashed, `/tmp/qa-335` removed.
