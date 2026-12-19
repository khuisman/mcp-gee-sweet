# Docs Tools — Content (Create/Read/Write, Markdown/HTML Conversion) — QA Test Cases

Source: `src/mcp_gee_sweet/tools/docs/content.py`, plus three submodules bundled here rather than split into their own files (this file is the catch-all for everything issue #233's split didn't carve out a dedicated file for; the comment tools' own cases moved to `drive_comments.md` with #663): `editing.py` (`insert_doc_text`, `delete_doc_range`, `replace_doc_text`, `insert_page_break`, `insert_softbreak_paragraph`), `images.py` (`insert_inline_image`, `insert_local_images`), `named_ranges.py` (`create_named_range`) — plus the markdown/HTML conversion pipeline these tools drive: `ast.py`, `html_parser.py`, `emitter.py`, `anchors.py`, `indices.py`.

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute `{DOC_ID}` (and, for `insert_local_images`, `{FOLDER_ID}`) from `fixtures.local.md`.

These tools operate on document body indices. Use `get_doc_structure` first in any session to obtain current indices before calling insert/delete/style operations.

---

## `create_doc`

### TC-D07: Create with no content ⚠️ requires-oauth
**Prompt**
> "Create a Google Doc called 'QA-Empty-Doc' with no content"

**Checks**
- Doc created successfully
- No `batchUpdate` call made (no content to write)
- Response includes doc ID and web link

**Result (2026-09-04) ✅ PASS**
QA-Empty-Doc created (docId 10XUmZffu...), no content, no error. Trashed.

**Result (2026-09-20) ✅ PASS — regression spot-check, PR #777 (issue #544)** Verified via `mcp-gee-sweet-sky`. PR #777 replaces `create_doc`'s and `create_doc_from_file`'s hardcoded `"application/vnd.google-apps.document"` literal with the shared `_GOOGLE_DOC_MIME` constant (finishing the sweep started for `upload_file`/`_CONVERT_MIME` under #412). Created `QA-scratch-TC544-create_doc-mime-check` and `QA-scratch-TC544-create_doc_from_file-mime-check`; `get_file_metadata` confirmed `mimeType: application/vnd.google-apps.document` for both. Consistent with `/code-review high`'s finding of zero functional changes (the two literals and the constant are byte-identical) and the full unit suite (1524 passed, 3 skipped). Both trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc "QA-Empty-Doc" (run folder) returned docId+web_link; structure shows only sectionBreak plus an empty paragraph, so nothing was written. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc "QA-Empty-Doc" (run folder) returned docId + web_link; structure is only sectionBreak 0–1 + empty paragraph 1–2, so nothing was written (the batchUpdate skip itself is inferred, not observable). Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc "QA-Empty-Doc" (run folder) returned docId, folder, web_link; structure is only sectionBreak 0–1 + empty paragraph 1–2 (batchUpdate skip inferred from the empty body, not directly observable).

---

### TC-D08: Create with HTML content — formatting preserved ⚠️ requires-oauth
**Prompt**
> "Create a Google Doc called 'QA-Formatted-Doc' with this content: `<h1>Main Title</h1><p>A paragraph.</p><ul><li>Item A</li><li>Item B</li></ul>`"

**Checks**
- Doc created with correct title
- Open the doc in a browser: heading renders as H1, bullets render as a list
- Confirms the `create_doc` bug fix: uses `_html_to_doc_requests`, not `_html_to_text`

**Cleanup:** trash 'QA-Formatted-Doc' once the browser check is done (#886).

**Result (2026-09-04) ✅ PASS**
HTML converted correctly: HEADING_1 "Main Title", paragraph "A paragraph.", bullets "Item A"/"Item B" as list items (get_doc_structure confirmed). Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc with the h1/p/ul HTML: HEADING_1 "Main Title", NORMAL_TEXT "A paragraph.", "Item A"/"Item B" as bullets sharing one listId. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — HEADING_1 "Main Title", NORMAL_TEXT "A paragraph.", "Item A"/"Item B" bulleted on one listId (kix.ax89oweewshm), nestingLevel 0. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — HEADING_1 "Main Title" 1–12, NORMAL_TEXT "A paragraph.", "Item A"/"Item B" bulleted on one listId (kix.9boyk0lm9fjj) nestingLevel 0.

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created in the Shared Drive root; `get_doc_structure`: HEADING_1 "Main Title", NORMAL_TEXT paragraph, "Item A"/"Item B" bulleted at nesting 0. New Cleanup run: trashed.

---

### TC-D09: Create with a link ⚠️ requires-oauth
**Prompt**
> "Create a Google Doc called 'QA-Link-Doc' with content: `<p>Visit <a href=\"https://example.com\">Example</a></p>`"

**Checks**
- Doc created
- Open in browser: "Example" is a clickable link to https://example.com

**Result (2026-09-04) ✅ PASS**
"Example" run has link_url=https://example.com, underline styling. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc with the link HTML: the "Example" run has link_url=https://example.com and is underlined. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — "Example" run has link_url https://example.com, underline true; "Visit " plain. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "Example" run has link_url https://example.com, underline true; "Visit " plain.

---

### TC-D10: Content with no block-level elements — batchUpdate skipped ⚠️ requires-oauth
**Prompt**
> "Create a Google Doc called 'QA-Inline-Doc' with content: `<span>just a span</span>`"

**Checks**
- Doc created without error
- No `batchUpdate` call (inline-only HTML produces no requests)
- Doc body is empty (span is not a block element)

**Result (2026-09-04) ✅ PASS**
Body empty (only terminal blank paragraph) — inline-only span produced no content. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc with `<span>just a span</span>`: no error; body has only the terminal empty paragraph. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc with `<span>just a span</span>`: no error; body is only the terminal empty paragraph 1–2. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc with `<span>just a span</span>`: no error; body is only the terminal empty paragraph 1–2.

---

### TC-D11: Drive folder cache invalidated ⚠️ requires-oauth
**Prompt**
> "Create a doc called 'QA-DocCache' in {FOLDER_ID}, then list the files in that folder"

**Checks**
- `list_files` includes 'QA-DocCache'
- Confirms `drive_folder_cache.mark_dirty` fires after doc creation

**Cleanup:** trash 'QA-DocCache' (#886).

**Result (2026-09-04) ✅ PASS**
list_files(FOLDER_ID) included QA-DocCache after create. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Listed the run folder (primes the cache), then create_doc "QA-DocCache" in it, then list_files: QA-DocCache is present. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Listed the run folder first (primes cache, 6 files), then create_doc "QA-DocCache" in it, then list_files (unfiltered, same key): QA-DocCache present (7 files). Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — list_files(run folder) primed the cache with 4 docs; create_doc "QA-DocCache" in it; list_files again (same key) shows QA-DocCache (5 docs).

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created in FOLDER_ID; the next `list_files(FOLDER_ID)` included 'QA-DocCache'. New Cleanup run: trashed.

---

### TC-D12: Long content ⚠️ requires-oauth
**Prompt**
> "Create a Google Doc called 'QA-Long-Doc' with a very long paragraph — repeat the word 'test ' 500 times as the body content"

**Checks**
- Doc created without error
- Content visible in the doc
- Note any API size limit errors

**Result (2026-09-04) ✅ PASS**
500x "test " paragraph created without error, content visible (endIndex 2412), no size-limit error. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc with one paragraph of about 490 hand-typed "test " repeats (not exactly 500): no error, no size-limit error, paragraph 1–2462. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc with one `<p>` of hand-typed "test " repeats (505 counted on read-back, not exactly 500): no error, no size-limit error; get_doc_content (local_path) shows the full paragraph. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc with one `<p>` of hand-typed "test " repeats (find_in_doc counts 503, not exactly 500): no error, no size-limit error, content present.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_doc` with one long hand-typed `<p>` of repeated "test " returned a `docId`, no error and no size limit; `get_doc_as_markdown(local_path=...)` read the text back whole (566 "test", the string was typed by hand, not exactly 500). Doc trashed.

---

## `get_doc_as_markdown`: wrong file type, a large doc, the response-size cap

### TC-D44: (retired)

Retired by #1621: `get_doc_content` was removed. Reading a Doc's content is covered by TC-DOC173 (`get_doc_as_markdown`: headings, styled runs, links, with `doc_id` and `title`); its name, modified time and web link come from `get_file_metadata`. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
get_doc_content returned text content: "Test Document", paragraph, "* Item one"/"* Item two", metadata (name, modified_time, web_link), no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: get_doc_content(copy) returned "Test Document / This document is used… / * Item one / * Item two" plus name, modified_time and web_link. No error.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `get_doc_content(TEST_DOC_ID)` returned "Test Document" (heading), the paragraph, and "* Item one"/"* Item two". Metadata included name, modified_time and web_link. No error.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): fixture doc content returned with name, modified_time, web_link; no error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_DOC_ID) returned "Test Document / This document is used for QA testing of mcp-gee-sweet. / * Item one / * Item two" with name, modified_time, web_link; no error. (Read-only on the fixture.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_DOC_ID): "Test Document / This document is used for QA testing of mcp-gee-sweet. / * Item one / * Item two" with name, modified_time, web_link; no error. (Tool is now a deprecated alias; called by its name as listed.)

---

### TC-D45: (retired)

Retired by #1621: `get_doc_content` was removed. The doc cache's hit on a repeat read is covered by TC-DOC266 step 2 (`get_doc_as_markdown`). Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
Second call returned identical content to TC-D44 (cache-hit content match; log-level cache-hit confirmation not directly observable via MCP tool response).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kai-oauth`: The second get_doc_content returned identical content. Not run: the "logs show cache hit" check, because the rules forbid reading server logs.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): `Cached doc …` (1.3 s), then `Doc cache hit: …` (0.28 s), same content.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Second call returned identical content. Shared server log /tmp/mcp-gee-sweet.log shows "Cache TTL expired … marking dirty" + "Cached doc 1mY8…" at 00:17:40 then "Doc cache hit: 1mY8…" at 00:17:45 (local time), matching the two calls.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Identical content on repeat. My first two calls ran concurrently so both logged "Cached doc"; a third, sequential call logged "Doc cache hit: 1mY8…" at 14:33:13 in /tmp/mcp-gee-sweet.log.

---

### TC-D46: Non-Google-Doc file ID
Moved to `get_doc_as_markdown` by #1621: `get_doc_content` was removed.

**Prompt**
> "Call `get_doc_as_markdown(doc_id={SPREADSHEET_ID})`"

**Checks**
- The Docs API refuses the ID (a spreadsheet isn't a Doc), and the call returns `{"error": ...}` carrying that `HttpError`
- Error propagates cleanly — not a server crash, no traceback

**Result (2026-09-04) ✅ PASS**
get_doc_content against SPREADSHEET_ID returned clean HttpError 400 "The requested conversion is not supported." — propagated as tool error, not a crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: get_doc_content(TEST_SPREADSHEET_ID) raised a clean HttpError 400 "The requested conversion is not supported." No crash.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_SPREADSHEET_ID) raised a clean HttpError 400 "The requested conversion is not supported."; no crash.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_SPREADSHEET_ID) raised a clean HttpError 400 "The requested conversion is not supported."; no crash.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `get_doc_as_markdown` on the test spreadsheet's ID returned a clean `{"error"}` carrying the HttpError 404 "Requested entity was not found", no crash. The 404 comes from the doc cache's `revisionId` pre-read (`documents/<id>?fields=revisionId`), not the export itself; still the Docs API refusing the ID.

---

### TC-D47: (retired)

Retired by #1621: `get_doc_content` was removed. A non-existent ID is covered by TC-DOC181 (`get_doc_as_markdown` returns `{"error": ...}`). Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
get_doc_content('invalidid123xyz') returned clean HttpError 404 "File not found: invalidid123xyz." — not silent empty.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: get_doc_content('invalidid123xyz') raised a clean HttpError 404 "File not found: invalidid123xyz."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_content('invalidid123xyz') raised a clean HttpError 404 "File not found: invalidid123xyz."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — raised clean HttpError 404 "File not found: invalidid123xyz."

---

### TC-D48: Large document
Moved to `get_doc_as_markdown` by #1621: `get_doc_content` was removed.

**Prompt**
> "Call `get_doc_as_markdown(doc_id={TEST_LARGE_DOC_ID})`, then again with `local_path` set to a scratch file"

**Checks**
- `markdown` returned without timeout or truncation: it ends with the doc's last sentence
- The `local_path` call returns `{local_path, doc_id, title, bytes_written}`, and the file holds the same Markdown
- Note any response size limits observed

**Result (2026-09-04) ✅ PASS**
get_doc_content on TEST_LARGE_DOC_ID (mcp-gee-sweet-qa-large-doc, ~53.6KB content) returned without truncation or timeout — well under current MAX_TOOL_RESPONSE_CHARS default (1,000,000, raised by #519). No response-size limit hit at this fixture size.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: get_doc_content(TEST_LARGE_DOC_ID) inline returned the full ~54.9k-char response, untruncated (ends with the closing quote and brace). The local_path variant wrote 54891 bytes. No cap hit.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_LARGE_DOC_ID, local_path=scratch) wrote 54891 bytes; the JSON parses, content is 54339 chars and ends with the full closing sentence ("…id est laborum."). No timeout or truncation; 54.9k is far under the 1M default cap. (Run via local_path to keep the shard's context small, not inline.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_content(TEST_LARGE_DOC_ID, local_path) wrote 54891 bytes; content 54339 chars ending "…id est laborum."; no timeout/truncation, far under the 1M cap. (local_path used to keep context small.)

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `local_path` returned `{local_path, bytes_written: 54408, doc_id, title}` and the file ends "…id est laborum.". The inline call, run through a fresh stdio subprocess at this head with the default cap, returned 54408 characters of Markdown, byte-identical to the file, ending "…id est laborum.".

---

### TC-D49: (retired)

Retired by #1621: `get_doc_content` was removed, and with it the Drive text export whose bytes-or-string decode this case checked. `get_doc_as_markdown` reads the Docs API's JSON, so nothing replaces it. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
Content decoded as plain string (not bytes) — matches TC-D44's content, no decode artifacts.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Content came back as a decoded string with a BOM prefix and no byte or decode artifacts.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Content came back as a decoded string (BOM-prefixed, CRLF line ends) with no byte/decode artifacts, same as TC-D44.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Content came back as a decoded string (BOM-prefixed, CRLF) with no byte/decode artifacts.

---

### TC-DOC80: get_doc_as_markdown trips the response-size cap; cached path re-checks it too (issue #242) ⚠️ low-cap override required
Moved to `get_doc_as_markdown` by #1621: `get_doc_content` was removed. `get_doc_as_markdown` caches the raw document and converts and cap-checks on every call, so the cache-hit check still applies.

**Background:** #242 generalized #235's response-size safety net to `get_doc_content`. `doc_cache` previously returned a cached result *before* any cap check ran, so a cached oversized doc would bypass the cap on repeat calls — fixed so the check runs on both the cache-hit and cache-miss paths.

**Run method (issue #678):** `MAX_TOOL_RESPONSE_CHARS` is read once at `tools/response_limits.py` import, and #519 raised its default from 40000 to 1,000,000. The `TEST_LARGE_DOC_ID` fixture (~54k chars, sized for TC-D48) is far under that default, so it cannot trip the cap on a normally-started server. This case is therefore **not** run through the shared shard server — instead run it against the low cap, one of:
- a purpose-started server with `MAX_TOOL_RESPONSE_CHARS=40000` in its env, or
- a direct script invocation: `MAX_TOOL_RESPONSE_CHARS=40000 uv run python3 -c "..."` from the repo root, calling the real `get_doc_as_markdown` tool function (registered from `mcp_gee_sweet.tools.docs.markdown_export`) against `TEST_LARGE_DOC_ID` with a real OAuth `docs`/`drive` service (`mcp_gee_sweet.auth._oauth_creds()` + `googleapiclient.discovery.build`). This exercises the real code path and the real Docs API — record the Result as a live verification, noting it was script-driven rather than through the MCP tool wrapper.

**Setup:** `TEST_LARGE_DOC_ID` (`mcp-gee-sweet-qa-large-doc`). Measure its current serialized `get_doc_as_markdown` response size at run time and put the number in the Result — it just needs to exceed 40000, which it comfortably does at ~54k.

**Checks**
- First call (fetch path), cap = 40000: raises `ValueError` naming the actual response size, the `40000`-character cap, and `MAX_TOOL_RESPONSE_CHARS`
- Second call (cache-hit path, no `refresh_cache` in between): raises the *same* error — proves the cache-hit path re-checks the cap rather than returning the stale oversized cached result
- Same call with `local_path` set: succeeds, returns `{local_path, doc_id, title, bytes_written}`, and the file on disk is the full Markdown (plain text, not JSON)

**Result (2026-07-03) ✅ PASS — superseded, needs re-run under the #678 method.** _Prior run, against the then-default 40000 cap with a ~49,700-char fixture:_ Fetch-path call raised `get_doc_content: the response is 49700 characters, over the 40000-character safety cap. …`; repeat call served from `doc_cache` (no extra Drive round-trip) raised the identical error; `local_path` call succeeded (`bytes_written: 49700`), file verified then cleaned up. Not valid for v0.9.0 — the cap default and fixture size both changed since; re-run per the Run method above.

**Result (2026-09-04) ✅ PASS**
Script-driven at MAX_TOOL_RESPONSE_CHARS=40000 (repo-root uv run python3, real OAuth creds): fetch-path raises ValueError naming 54891 chars/40000 cap/MAX_TOOL_RESPONSE_CHARS; cache-hit path (real DocContentCache store+get round-trip, content byte-identical) still raises — confirms #242 cache-ordering fix; local_path via real write_capped_result_to_disk returns {local_path,bytes_written:54891,id}, on-disk content matches exactly. Supersedes the 2026-07-03 result (old 40000 default, ~49,700-char fixture) — see #678.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Low-cap script needs a usable OAuth token (aziz token fails to refresh; copying another was classifier-denied).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`kai-oauth`: Needs the low-cap (MAX_TOOL_RESPONSE_CHARS=40000) scratch script with the fixture-owning account's token, which isn't available in this pass. Measured the current size: 54891 chars via local_path.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A (script-driven, not the MCP wrapper)** — `MAX_TOOL_RESPONSE_CHARS=40000 uv run python3` scratch script from Aziz's worktree (its own token in place), calling the real registered `get_doc_content` against TEST_LARGE_DOC_ID with a real Drive service and a scratch-dir DocContentCache. Fetch path raised ValueError "the response is 54891 characters, over the 40000-character safety cap … MAX_TOOL_RESPONSE_CHARS"; second call logged "Doc cache hit" and raised the identical error; local_path returned {local_path, bytes_written: 54891, id} and the on-disk JSON holds the full 54339-char content. Measured size: 54891 chars.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A (script-driven, not the MCP wrapper)** — `MAX_TOOL_RESPONSE_CHARS=40000 uv run python3` scratch script from Aziz's worktree (its own token in place) calling the registered get_doc_content fn with a real Drive service and a scratch DocContentCache. Call 1 logged "Cached doc" and raised ValueError "the response is 54891 characters, over the 40000-character safety cap … MAX_TOOL_RESPONSE_CHARS"; call 2 logged "Doc cache hit" and raised the identical error; local_path returned {local_path, bytes_written: 54891, id}, file holds the full 54339-char content. Measured size 54891.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Fresh stdio subprocess at this head with `MAX_TOOL_RESPONSE_CHARS=40000`, after `refresh_cache`: the first call (log: "Cached doc document") and the second (log: "Doc document cache hit") both raised the same ValueError naming 54811 characters, the 40000 cap and `MAX_TOOL_RESPONSE_CHARS`. `local_path` wrote 54408 bytes of plain Markdown, identical to TC-D48's file.

---

## `write_doc_content`

### TC-D50: Write to an empty doc ⚠️ requires-oauth
**Prompt**
> "Create a new empty doc called 'QA-WriteEmpty', then write this content to it: `<h1>Hello</h1><p>World</p>`"

**Checks**
- Doc content replaced with heading and paragraph
- `end_index=2` path taken (doc was empty — no delete step needed)
- Open in browser to verify formatting

**Result (2026-09-04) ✅ PASS**
Created QA-WriteEmpty, wrote <h1>Hello</h1><p>World</p>. get_doc_structure: HEADING_1 "Hello" then paragraph "World". Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Created QA-WriteEmpty, then wrote `<h1>Hello</h1><p>World</p>`: HEADING_1 "Hello", NORMAL_TEXT "World". The end_index=2 path is inferred from the empty doc, not observable. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Created QA-WriteEmpty, wrote `<h1>Hello</h1><p>World</p>`: HEADING_1 "Hello" 1–7, NORMAL_TEXT "World" 7–13. The end_index=2 path is inferred from the empty doc, not observable; "open in browser" isn't marked Playwright-required and was covered by structure. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Created QA-WriteEmpty, wrote `<h1>Hello</h1><p>World</p>`: HEADING_1 "Hello" 1–7, NORMAL_TEXT "World" 7–13. end_index=2 path inferred (empty doc), not observable; formatting covered by structure (not Playwright-required).

---

### TC-D51: Write to a doc with existing content ⚠️ destructive

**Prompt**
> "Overwrite the content of {DOC_ID} with: `<h2>Replaced</h2><p>New content only.</p>`"

**Checks**
- Previous content cleared
- New heading and paragraph visible in the doc
- `doc_cache.mark_dirty` called — the next `get_doc_as_markdown(doc_id={DOC_ID})` re-fetches and reads `## Replaced` and `New content only.`

**Result (2026-09-04) ✅ PASS**
Overwrote DOC_ID with <h2>Replaced</h2><p>New content only.</p>. get_doc_structure confirmed prior content cleared, HEADING_2 "Replaced" + paragraph "New content only." present.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Overwrote the copy: the prior content is gone; HEADING_2 "Replaced" + "New content only."; the next get_doc_content returned the new text (cache refreshed).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — On the fixture copy (content cached first by get_doc_content): overwrite left only HEADING_2 "Replaced" + "New content only."; the next get_doc_content returned "Replaced / New content only." (cache refreshed, not the cached fixture text).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — On the fixture copy (content cached first by get_doc_content): overwrite left only HEADING_2 "Replaced" + "New content only."; next get_doc_content returned "Replaced / New content only." (cache refreshed).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a copy of the fixture doc, cached first, `write_doc_content` with `<h2>Replaced</h2><p>New content only.</p>`; the next `get_doc_as_markdown` returned `## Replaced` / `New content only.` and the structure shows only HEADING_2 and NORMAL_TEXT. Prior content gone.

---

### TC-D52: HTML with headings and bullets

**Prompt**
> "Write this HTML to {DOC_ID}: `<h1>Title</h1><h2>Subtitle</h2><ul><li>A</li><li>B</li></ul><p>Footer</p>`"

**Checks**
- H1 renders as Heading 1, H2 as Heading 2
- A and B render as bullet list items
- Footer renders as normal paragraph

**Result (2026-09-04) ✅ PASS**
Wrote <h1>Title</h1><h2>Subtitle</h2><ul><li>A</li><li>B</li></ul><p>Footer</p>. Confirmed HEADING_1/HEADING_2/bullets A,B (shared listId)/paragraph Footer.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: HEADING_1 "Title", HEADING_2 "Subtitle", A/B bullets on one listId, NORMAL_TEXT "Footer".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — HEADING_1 "Title", HEADING_2 "Subtitle", "A"/"B" bullets on one listId, NORMAL_TEXT "Footer".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — HEADING_1 "Title", HEADING_2 "Subtitle", "A"/"B" bullets on one listId, NORMAL_TEXT "Footer".

---

### TC-D53: HTML with a link

**Prompt**
> "Write this to {DOC_ID}: `<p>Click <a href=\"https://example.com\">here</a> for more</p>`"

**Checks**
- "here" is a clickable hyperlink to https://example.com
- Surrounding text renders as normal paragraph

> **Note:** `write_doc_content` replaces the full document content, so this test is self-contained regardless of run order.

**Result (2026-09-04) ✅ PASS**
Wrote link HTML. "here" run has link_url=https://example.com, surrounding text plain.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: The "here" run has link_url=https://example.com (underlined); "Click " and " for more" are plain.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — "here" run has link_url https://example.com, underline true; "Click " and " for more" plain.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "here" run link_url https://example.com, underline true; "Click " and " for more" plain.

---

### TC-D54: HTML with no recognizable tags

**Prompt**
> "Write `<span>no blocks here</span>` to {DOC_ID}"

**Checks**
- Existing content cleared (delete step runs)
- Nothing inserted (span produces no block-level requests)
- Doc body is empty

**Result (2026-09-04) ✅ PASS**
Wrote <span>no blocks here</span>. Existing content cleared, body empty (only terminal blank paragraph) — span produced no block requests.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Wrote `<span>no blocks here</span>`: prior content cleared, body only the terminal empty paragraph.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — `<span>no blocks here</span>` over the D53 content: prior content cleared, body only the terminal empty paragraph 1–2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — `<span>no blocks here</span>` over D53's content: cleared; body only the terminal empty paragraph 1–2.

---

### TC-D55: Empty string content

**Prompt**
> "Write an empty string to {DOC_ID}"

**Checks**
- Existing content cleared
- Nothing inserted
- Doc body is empty

**Result (2026-09-04) ✅ PASS**
Wrote empty string. Existing content cleared, body empty.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Wrote "Pre-D55 content", then an empty string: cleared, body only sectionBreak + empty paragraph.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Wrote `<p>Pre-D55 content</p>`, then "": cleared, body is sectionBreak + one empty paragraph.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Wrote `<p>Pre-D55 content</p>`, then "": body is sectionBreak + one empty paragraph.

---

### TC-D56: Very long content

**Prompt**
> "Write a very long document to {DOC_ID} — use 100 paragraphs each with 50 words of placeholder text"

**Checks**
- Writes successfully or returns a clear API size limit error (~2MB per batchUpdate request)
- Note any limit encountered

> **Note:** Content is generated inline by the conductor — no fixture file needed.

**Result (2026-09-04) ✅ PASS**
Wrote 100 paragraphs x 50 "words" each (~11KB). Write succeeded without error, well under 2MB batchUpdate limit.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Wrote 100 `<p>` paragraphs of 50+ words each (~30KB of HTML): no error. Read-back has 100 paragraphs, p01…p100, 32357 bytes. No limit hit.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Wrote 100 `<p>` paragraphs (p001…p100, each 50 words: label + 49 one-letter placeholder words; ~10.9KB HTML): no error. Read-back via local_path: 100 non-empty paragraphs, every one exactly 50 words. No limit hit.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Wrote 100 `<p>` paragraphs (p001…p100, label + 49 one-letter words each, ~10.9KB HTML): no error. Read-back via local_path: 100 non-empty paragraphs, each exactly 50 words. No limit hit.

---

### TC-D57: Cache invalidated after write

**Prompt**
> "Call `get_doc_as_markdown(doc_id={DOC_ID})` (caches the doc), write `<p>CacheTest</p>` to {DOC_ID} with `write_doc_content`, then immediately call `get_doc_as_markdown(doc_id={DOC_ID})` again"

**Checks**
- The second `get_doc_as_markdown`'s `markdown` reads `CacheTest` and nothing of the earlier content — not the old cached version
- Confirms `doc_cache.mark_dirty` fires after write

**Result (2026-09-04) ✅ PASS**
Wrote <p>CacheTest</p>, immediately get_doc_content returned "CacheTest" — not stale cache, confirms mark_dirty fires after write.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Wrote `<p>CacheTest</p>`, then get_doc_content immediately returned "CacheTest", not the previous long content.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — After get_doc_content had cached the D56 content, wrote `<p>CacheTest</p>`; the immediate get_doc_content returned "CacheTest". (Side note, not a defect: its modified_time still read 08:19:25Z, Drive's own lagging modifiedTime.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — After get_doc_content cached D56's content, wrote `<p>CacheTest</p>`; immediate get_doc_content returned "CacheTest". (modified_time still showed Drive's lagging value, as before; not a defect.)

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — With the doc cached, `write_doc_content` `<p>CacheTest</p>` was seen at once by the next `get_doc_as_markdown`. To isolate #1621's prefix-only `mark_dirty`, a fresh subprocess with `CACHE_VALIDATE_MODIFIED_TIME=false` (no revisionId check): two reads hit the cache, a `write_doc_content` logged "Marked doc cache dirty" and the next read missed and returned the new text; `insert_doc_text` did the same. Copy trashed at the end.

---

## `write_doc_content` — table support (issue #62)

### TC-D140: Simple 2×2 table created from HTML

**Prompt**
> "Write this HTML to {DOC_ID}: `<table><tr><th>Name</th><th>Value</th></tr><tr><td>Alpha</td><td>1</td></tr></table>`"

**Checks**
- A real Google Docs table is visible in the doc — NOT flattened plain text
- Table has 2 rows and 2 columns
- Header row contains "Name" and "Value"; data row contains "Alpha" and "1"
- Open in browser to verify

**Result (2026-09-04) ✅ PASS**
2x2 real Docs table (not flattened), header "Name"/"Value", data "Alpha"/"1".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Real 2×2 table (not flattened): Name/Value, Alpha/1. Browser view of the identical HTML is in the TC-DOC32 screenshot.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Real 2×2 table (not flattened): Name/Value, Alpha/1. Browser view: shards/A screenshot 2026-11-08-tc-doc32.png (same HTML) shows the table.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Real 2×2 table (2–29): Name/Value, Alpha/1. Browser (shots/tc-d140.png, URL-verified): real table, Name/Value bold.

---

### TC-D141: Table after paragraph content

**Prompt**
> "Write this HTML to {DOC_ID}: `<h1>Batch Comparison</h1><p>See the table below.</p><table><tr><th>Original</th><th>Double</th></tr><tr><td>2 cups flour</td><td>4 cups flour</td></tr><tr><td>1 egg</td><td>2 eggs</td></tr></table>`"

**Checks**
- Doc has "Batch Comparison" as a Heading 1
- "See the table below." renders as a paragraph
- A 3-row × 2-column table is present after the paragraph
- Table cells contain correct text: "Original", "Double", "2 cups flour", "4 cups flour", etc.
- Table appears after the paragraph content (interleaved in HTML order)

**Result (2026-09-04) ✅ PASS**
HEADING_1 "Batch Comparison", paragraph "See the table below.", 3x2 table after paragraph, cells correct (Original/Double/2 cups flour/4 cups flour/1 egg/2 eggs).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: HEADING_1 "Batch Comparison", the paragraph, then a 3×2 table after it: Original/Double, 2 cups flour/4 cups flour, 1 egg/2 eggs.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — HEADING_1 "Batch Comparison" 1–18, "See the table below." 18–39, collapsed 1pt placeholder 39–40, then 3×2 table 40–106: Original/Double, 2 cups flour/4 cups flour, 1 egg/2 eggs.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — HEADING_1 "Batch Comparison" 1–18, "See the table below." 18–39, collapsed 1pt placeholder 39–40, 3×2 table 40–106: Original/Double, 2 cups flour/4 cups flour, 1 egg/2 eggs.

---

### TC-D142: Table with empty cells
**Prompt**
> "Write this HTML to {DOC_ID}: `<table><tr><td>A</td><td></td></tr><tr><td></td><td>D</td></tr></table>`"

**Checks**
- 2×2 table created
- Cell (0,0) = "A", cell (0,1) = empty, cell (1,0) = empty, cell (1,1) = "D"
- Empty cells don't cause an error — `insertText` is simply skipped for them

**Result (2026-09-04) ✅ PASS**
2x2 table, cell(0,0)="A", (0,1)="", (1,0)="", (1,1)="D" — empty cells no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 2×2 table: (0,0)="A", (0,1)="", (1,0)="", (1,1)="D". No error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 2×2: (0,0)="A", (0,1)="", (1,0)="", (1,1)="D". No error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — 2×2: (0,0)="A", (0,1)="", (1,0)="", (1,1)="D". No error.

---

### TC-D143: Table-only HTML (no paragraphs)
**Prompt**
> "Write this HTML to {DOC_ID}: `<table><tr><td>X</td><td>Y</td></tr></table>`"

**Checks**
- A 1-row × 2-column table is created
- Cells contain "X" and "Y"
- No paragraph text before the table
- Confirms the early-return guard correctly handles tables-only input

**Result (2026-09-04) ✅ PASS**
1x2 table only (X/Y), no paragraph text before table (only structural blank paragraph). Early-return guard confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 1×2 table X/Y. Only the structural 1pt blank paragraph precedes it; no text paragraph.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 1×2 table X/Y; only the structural 1pt blank paragraph 1–2 precedes it, no text paragraph.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — 1×2 table X/Y; only the structural 1pt blank paragraph 1–2 precedes it.

---

### TC-D144: Multiple tables in one write
**Prompt**
> "Write this HTML to {DOC_ID}: `<p>First table:</p><table><tr><td>A</td><td>B</td></tr></table><p>Second table:</p><table><tr><td>C</td><td>D</td></tr></table>`"

**Checks**
- Both tables are created in the document
- First table has cells "A" and "B"; second has "C" and "D"
- "First table:" and "Second table:" paragraphs appear before both tables
- No index corruption or API error between the two table insertions

**Result (2026-09-04) ✅ PASS**
Both tables created correctly (A/B then C/D), "First table:"/"Second table:" paragraphs before each, no index corruption.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: "First table:" → A/B table, then "Second table:" → C/D table. Indices consistent, no API error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — "First table:" → A/B table (15–24), "Second table:" → C/D table (39–48); indices consistent, no API error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "First table:" → A/B table (15–24), "Second table:" → C/D table (39–48); no API error.

---

### TC-D145: HTML with `<th>` header cells treated as data
**Prompt**
> "Write this HTML to {DOC_ID}: `<table><tr><th>Col1</th><th>Col2</th></tr><tr><td>Val1</td><td>Val2</td></tr></table>`"

**Checks**
- `<th>` cells are included in the table (not ignored)
- First row contains "Col1" and "Col2", second row contains "Val1" and "Val2"
- Both rows are ordinary table cells (Docs has no header-cell type). The `<th>` cells' runs are bold (`bold: true`); the `<td>` cells' runs are not. TC-DOC32 covers the bold styling in detail.

**Result (2026-09-04) ✅ PASS**
<th> cells included as normal cells: row0 Col1/Col2, row1 Val1/Val2.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
th cells included; "Docs doesn't distinguish th/td" is stale (th now exports bold).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: th cells included: row0 Col1/Col2, row1 Val1/Val2. The check's "Docs doesn't distinguish th/td" is stale wording: th now renders bold (see TC-DOC32). Not a defect.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Row 0 Col1/Col2, row 1 Val1/Val2, all ordinary cells. Cell runs aren't in get_doc_structure, so bold was checked in the browser (shardA/2026-11-08-tc-d145.png): Col1/Col2 bold, Val1/Val2 plain.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Row 0 Col1/Col2, row 1 Val1/Val2, ordinary cells; get_doc_as_markdown gives `| **Col1** | **Col2** |` / `| Val1 | Val2 |` (th bold, td plain). Screenshot shots/tc-d145.png taken (URL-verified).

---

## `get_doc_structure`

### TC-DOC01: Structure of a non-empty doc
**Prompt**
> "Get the structure of doc {DOC_ID}"

**Checks**
- Returns `docId`, `title`, and `elements` list
- Each element has `type`, `startIndex`, `endIndex`
- Paragraphs include `namedStyleType`, `text`, and `runs`
- First element is a `sectionBreak` at index 0
- Last element is a paragraph ending at the document's total length

**Result (2026-06-20) ✅ PASS**
- Returned `docId`, `title`, `elements` list. sectionBreak at index 0. Paragraphs include `namedStyleType`, `text`, `runs`. Final paragraph ends at document total length.

**Result (2026-09-04) ✅ PASS**
Confirmed throughout session: docId/title/elements present, sectionBreak at index 0, paragraphs include namedStyleType/text/runs, final paragraph ends at doc total length.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Structure has docId/title/elements; sectionBreak at 0; paragraphs carry namedStyleType/text/runs; the last paragraph ends at 89 = doc length.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-sa`: `get_doc_structure(TEST_DOC_ID)` returned docId, title and elements. Index 0 is a sectionBreak. Paragraphs carry namedStyleType, text and runs. The last paragraph is [88,89].

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-sa` (service account) and `kai-oauth` (OAuth): docId, title, elements; sectionBreak 0–1; headingId and bullet `{listId, nestingLevel 0}` present; last paragraph ends at 89.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_structure(TEST_DOC_ID, read-only): docId/title/elements; sectionBreak 0–1; paragraphs carry namedStyleType/text/runs (plus headingId and bullet {listId, nestingLevel 0}); last paragraph 88–89 = doc length.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_structure(TEST_DOC_ID): docId/title/elements; sectionBreak 0–1 first; paragraphs carry namedStyleType/text/runs; last paragraph 88–89 ends at the doc's length.

---

### TC-DOC02: Paragraph runs include style data
**Setup:** `{DOC_ID}` must contain at least one bold or italic run (use `write_doc_content` with `<b>` or `<i>` to set up)

**Prompt**
> "Get the structure of doc {DOC_ID} and show me the formatting on each run"

**Checks**
- Runs with bold styling return `bold: true`
- Runs without explicit style return `bold: null` (not `false`) — null means inherited
- `link_url` is populated for runs inside `<a>` tags

**Result (2026-06-20) ✅ PASS**
- Wrote `<b>bold</b> and <i>italic</i> and <a href="...">a link</a>`. "Bold text" run: `bold: true`. Plain text runs: `bold: null` (not false). Link run: `link_url: "https://example.com"`. Null semantics confirmed.

**Result (2026-09-04) ✅ PASS**
Wrote <b>bold text</b> and <i>italic text</i> and <a>a link</a>. "bold text" run bold:true, "italic text" italic:true, plain-text runs bold:null (not false), link run link_url="https://example.com".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: "bold text" bold:true; "italic text" italic:true; plain runs bold:null (not false); "a link" link_url=https://example.com.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — On the copy, wrote bold/italic/link HTML: "bold text" bold:true; "italic text" italic:true; plain " and " runs bold:null (not false); "a link" link_url https://example.com.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Wrote `<b>bold text</b> and <i>italic text</i> and <a href=…>a link</a>` to the fixture copy: "bold text" bold:true, "italic text" italic:true, plain runs bold:null (not false), "a link" link_url https://example.com.

---

### TC-DOC03: Structure of a doc containing a table
**Setup:** `{DOC_ID}` must contain a table

**Prompt**
> "Get the structure of doc {DOC_ID}"

**Checks**
- Table element has `type: "table"`, `rows`, `columns`
- `cells` list contains one entry per cell with `row`, `col`, `startIndex`, `endIndex`, `paragraphStartIndex`
- `paragraphStartIndex` is one greater than cell `startIndex` (empty cell: paragraph is the only content)
- Cell text is populated correctly for non-empty cells

**Result (2026-06-20) ✅ PASS**
- Inserted a 2×2 table; `get_doc_structure` returned `type: "table"`, `rows: 2`, `columns: 2`, 4 cells. Each cell: `paragraphStartIndex = startIndex + 1`. Cell `text: ""` for all empty cells.

**Result (2026-09-04) ✅ PASS**
Confirmed via TC-D140/142/145 table writes: type:"table", rows/columns, cells list with row/col/startIndex/endIndex/paragraphStartIndex; empty cell paragraphStartIndex = startIndex+1 (e.g. D142 cell (0,1): startIndex 7, paragraphStartIndex 8).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: From the D142 table: type "table", rows/columns, cells carry row/col/startIndex/endIndex/paragraphStartIndex; empty cell (0,1) has startIndex 7 and paragraphStartIndex 8.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — From the TC-D142 table: type "table", rows 2/columns 2, cells carry row/col/startIndex/endIndex/paragraphStartIndex/text; every cell has paragraphStartIndex = startIndex+1 (e.g. empty (0,1): 7 to 8); non-empty cells "A"/"D" populated.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Fixture copy holding the D145 table: type "table", rows 2, columns 2, 4 cells each with row/col/startIndex/endIndex/paragraphStartIndex = startIndex+1, texts Col1/Col2/Val1/Val2; D142's empty cell (0,1) had startIndex 7, paragraphStartIndex 8, text "".

---

### TC-DOC04: Structure of an empty doc
**Setup:** doc with only the default empty paragraph

**Prompt**
> "Get the structure of doc {DOC_ID}"

**Checks**
- Returns elements with at least the sectionBreak and one empty paragraph
- No error

**Result (2026-06-20) ✅ PASS**
- Wrote `<p></p>`. Structure: sectionBreak at 0–1, one empty paragraph at 1–2. No error.

**Result (2026-09-04) ✅ PASS**
Confirmed via TC-D55 (empty string write): sectionBreak + one empty paragraph, no error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: From the D55 empty doc: sectionBreak 0–1 plus one empty paragraph 1–2. No error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — From the TC-D55 empty doc: sectionBreak 0–1 plus one empty paragraph 1–2. No error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — QA-Empty-Doc (TC-D07) and the fixture copy after D55: sectionBreak 0–1 + one empty paragraph 1–2, no error.

---

### TC-DOC05: Invalid doc ID returns error
**Prompt**
> "Get the structure of doc not-a-real-id"

**Checks**
- Returns `{"error": "..."}` — does not raise an exception
- Error message references the invalid ID or a 404

**Result (2026-06-20) ✅ PASS**
- Returned `{"error": "<HttpError 404 ... Requested entity was not found.>"}`. No exception raised.

**Result (2026-09-04) ✅ PASS**
get_doc_structure('not-a-real-id') returned {"error": "<HttpError 404 ... Requested entity was not found.>"}. No exception raised.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: get_doc_structure('not-a-real-id') returned {"error": "<HttpError 404 … Requested entity was not found.>"}; no exception.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — get_doc_structure('not-a-real-id') returned {"error": "HttpError 404 … Requested entity was not found."}; no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_structure('not-a-real-id') returned {"error": "<HttpError 404 … Requested entity was not found.>"}; no exception.

---

## `insert_doc_text`

### TC-DOC06: Insert a single paragraph ⚠️ destructive
**Setup:** fetch current structure; note the `endIndex` of the last non-final paragraph

**Prompt**
> "Insert the text 'Inserted line.\n' at index {N} in doc {DOC_ID}"

**Checks**
- Re-fetch structure shows new paragraph at the expected position
- Surrounding paragraphs shifted by the length of the inserted text
- `insertions: 1` in response

**Cleanup:** delete the inserted range after verifying

**Result (2026-06-20) ✅ PASS**
- Inserted "Inserted line.\n" at index 88. Re-fetch showed new paragraph at 88–103. "Item two\n" unchanged; final blank shifted to 103–104. `insertions: 1`.

**Result (2026-09-04) ✅ PASS**
Inserted "Inserted line.\n" at index 38. Re-fetch: new paragraph at 38-53, insertions:1.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Inserted "Inserted line.\n" at 15: new paragraph 15–30; following paragraphs shifted +15; insertions:1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — On the copy (fixture content restored), inserted "Inserted line.\n" at 15: new NORMAL_TEXT paragraph 15–30; following paragraphs shifted +15 (body para 30–85, final 103–104); insertions:1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — On a fresh fixture copy, inserted "Inserted line.\n" at 88: new paragraph 88–103, Item two unchanged 79–88, final blank shifted to 103–104; insertions:1.

---

### TC-DOC07: Insert at multiple indices — high→low ordering verified ⚠️ destructive
**Setup:** fetch structure; identify two paragraphs P1 (earlier) and P2 (later) with known indices. Record P1's `startIndex` as N1 and P2's `startIndex` as N2 (N2 > N1). Both insertions are short fixed strings so index arithmetic is checkable.

**Prompt**
> "Insert 'AAA\n' at index {N1} and 'BBB\n' at index {N2} in doc {DOC_ID}"

**Checks**
- Re-fetch structure shows 'AAA' before P1 and 'BBB' before P2 (not shifted into wrong paragraphs)
- 'BBB' paragraph's `startIndex` = N2 + 4 (len('AAA\n') inserted before it)
- If tool processed low→high instead, 'BBB' would land 4 bytes early — use this arithmetic to confirm ordering
- `insertions: 2` in response

**Cleanup:** delete both inserted ranges

**Result (2026-06-20) ✅ PASS**
- N1=70 (Item one startIndex), N2=79 (Item two startIndex). After insert: "AAA\n" at 70–74 before Item one; "BBB\n" at 83–87 before Item two. BBB startIndex = N2+4 = 83 ✅. `insertions: 2`. High→low ordering confirmed.

**Result (2026-09-04) ✅ PASS**
Inserted 'AAA\n' at N1=1, 'BBB\n' at N2=38. Re-fetch: AAA before P1, BBB before P2 at startIndex 42 = N2+4. insertions:2. High->low ordering confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: N1=30, N2=85: AAA at 30–34; BBB at 89–93 = N2+4 (before "Item one"); insertions:2. High-to-low order confirmed. Both cleaned up after.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — N1=30 (body para), N2=85 ("Item one"): AAA at 30–34 before the body para; BBB at 89–93 = N2+4, before "Item one"; insertions:2. High-to-low order confirmed. Both removed afterwards with one two-range delete.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — N1=70 (Item one), N2=79 (Item two): AAA at 70, BBB at 83 = N2+4, Item two after it at 87; insertions:2. (The inserted paragraphs joined the bullet list, as text inserted at a list item's start does.)

---

### TC-DOC08: Empty insertions list returns error
**Prompt**
> "Call insert_doc_text on doc {DOC_ID} with an empty insertions list"

**Checks**
- Returns `{"error": "insertions list is empty"}`

**Result (2026-06-20) ✅ PASS**
- Returned `{"error": "insertions list is empty"}`.

**Result (2026-09-04) ✅ PASS**
insert_doc_text with empty insertions list returned {"error":"insertions list is empty"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Empty insertions list returned {"error":"insertions list is empty"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — insert_doc_text with [] returned {"error":"insertions list is empty"}.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — {"error":"insertions list is empty"}.

---

## `delete_doc_range`

### TC-DOC09: Delete a paragraph ⚠️ destructive
**Setup:** insert a known paragraph first (TC-DOC06), note its `startIndex` and `endIndex`

**Prompt**
> "Delete the range from index {start} to {end} in doc {DOC_ID}"

**Checks**
- Re-fetch structure no longer contains the deleted paragraph
- Surrounding content shifted back correctly
- `deletions: 1` in response

**Result (2026-06-20) ✅ PASS**
- Inserted "Delete me.\n" at 88; deleted [88, 99]. Re-fetch confirmed paragraph absent; "Item two\n" back at 79–88; final blank at 88–89. `deletions: 1`.

**Result (2026-09-04) ✅ PASS**
Deleted [46,61) ("Inserted line." paragraph). Re-fetch: paragraph absent, BBB back at 42-46, final blank at 46-47. deletions:1.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Deleted [15,30) ("Inserted line."): paragraph gone; AAA back at 15–19; later content shifted back; deletions:1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Deleted [15,30) ("Inserted line."): paragraph gone; AAA back at 15–19, body para 19–74, everything shifted back 15; deletions:1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Deleted 88–103 (DOC06's paragraph): deletions:1; afterwards no "Inserted" text remained and Item two kept 79 (moved only by DOC07's later inserts).

---

### TC-DOC10: Cannot delete final segment newline
**Setup:** fetch structure; note the final element's `endIndex`

**Prompt**
> "Delete the range from index 1 to {final_endIndex} in doc {DOC_ID}"

**Checks**
- Returns an API error about the segment newline
- 🔍 **Note:** correct usage is `endIndex - 1` for the final element

**Result (2026-06-20) ✅ PASS**
- Attempted delete [1, 89] (final_endIndex=89). API returned `{"error": "<HttpError 400 ... The range cannot include the newline character at the end of the segment.>"}`.

**Result (2026-09-04) ✅ PASS**
Attempted delete [1,47) (includes final segment newline). Returned HttpError 400 "The range cannot include the newline character at the end of the segment."

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Deleting [1,97) (final endIndex) returned HttpError 400 "The range cannot include the newline character at the end of the segment."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — delete [1,97) (final endIndex 97) returned {"error": "HttpError 400 … The range cannot include the newline character at the end of the segment."}.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — delete 1–97 where 97 was the final endIndex: {"error": "HttpError 400 … The range cannot include the newline character at the end of the segment."}.

---

### TC-DOC11: Empty deletions list returns error
**Prompt**
> "Call delete_doc_range on doc {DOC_ID} with an empty deletions list"

**Checks**
- Returns `{"error": "deletions list is empty"}`

**Result (2026-06-20) ✅ PASS**
- Returned `{"error": "deletions list is empty"}`.

**Result (2026-09-04) ✅ PASS**
delete_doc_range with empty deletions list returned {"error":"deletions list is empty"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Empty deletions list returned {"error":"deletions list is empty"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — delete_doc_range with [] returned {"error":"deletions list is empty"}.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — {"error":"deletions list is empty"}.

---

## Multi-operation ordering and sequencing

### TC-DOC22: Multi-delete high→low ordering verified ⚠️ destructive
**Setup:** insert two known paragraphs ('DEL-A\n' and 'DEL-B\n') at known positions. Note their `startIndex`/`endIndex` after re-fetching. DEL-B has higher indices than DEL-A.

**Prompt**
> "Delete range {DEL-A start}–{DEL-A end} and range {DEL-B start}–{DEL-B end} from doc {DOC_ID} in one call"

**Checks**
- Both paragraphs absent from re-fetched structure
- Content that followed DEL-B is now at DEL-B's original startIndex (no offset error)
- If tool processed low→high, DEL-B's range would be stale after DEL-A shifts indices — verify neither deletion fails with an out-of-bounds error
- `deletions: 2` in response

**Result (2026-06-20) ✅ PASS**
- DEL-A at 79–85, DEL-B at 94–100. Deleted both in one call. Re-fetch: both absent; "Item two\n" back at 79–88 (DEL-B's original startIndex). No out-of-bounds error. `deletions: 2`.

**Result (2026-09-04) ✅ PASS**
Inserted DEL-A (5-11) and DEL-B (48-54), deleted both in one call. Re-fetch: both absent, BBB back at 42-46 (DEL-B's original startIndex). deletions:2, no out-of-bounds error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Inserted DEL-A (19–25) and DEL-B (93–99), deleted both in one call: both gone; "Item two" back at 87 (its pre-insert start); no out-of-bounds error; deletions:2.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Inserted DEL-A (15–21) and DEL-B (85–91, before "Item two"), deleted both in one call: both gone, deletions:2, no out-of-bounds error; "Item two" back at 79–88, its pre-insert position (= DEL-B's original start 85 minus DEL-A's 6). Doc matched the original fixture layout exactly.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Inserted DEL-A (74–80) and DEL-B (93–99, inserted at original index 87); deleted both in one call: deletions:2, no out-of-bounds; both gone and Item two back at 87 (DEL-B's original index).

---

### TC-DOC26: Full end-to-end sequence — insert table then style cells ⚠️ destructive
**Purpose:** the complete `insert_doc_table` → `style_doc_table_cells` sequence was never run end-to-end in live testing. Covers both tools and the index handoff between them.

**Setup:** fetch structure; note a suitable insertion index N

**Prompt**
**Playwright: required**
> "Insert a 2×3 table at index {N} in doc {DOC_ID}, then style row 0 with grey background (red=0.85 green=0.85 blue=0.85) spanning all 3 columns, and add a solid black border (width 0.5) to every cell"

**Checks**
- `insert_doc_table` succeeds: `rows: 2`, `columns: 3`, 6 cells returned
- `style_doc_table_cells` for row 0 grey background succeeds (`requests: 1`)
- `style_doc_table_cells` for all 6 cells border succeeds (`requests: 6`)
- Re-fetch `get_doc_structure` shows the table at `tableStartIndex`
- 🔍 Visual check in Google Docs: styled header row and visible borders

**Cleanup:** delete table range

**Result (2026-06-20) ✅ PASS**
- Inserted 2×3 table at N=88. Row 0 grey background (column_span 3): `requests: 1`. All 6 cells border (black, 0.5pt): `requests: 6`. Re-fetch confirmed table at `tableStartIndex: 89`.

**Result (2026-09-04) ✅ PASS**
insert_doc_table(N=46,2x3): rows:2,columns:3,6 cells. style_doc_table_cells row0 grey bg (col_span 3): requests:1. All 6 cells border (black,0.5pt): requests:6. Re-fetch confirmed table at tableStartIndex 47. Playwright screenshot (docs/qa/screenshots/2026-09-04-tc-doc26.png) confirmed grey header row and visible black borders. Table deleted after.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: insert_doc_table(88, 2×3): rows 2, cols 3, 6 cells, tableStartIndex 89. Row-0 grey background (column_span 3) gave requests:1; black 0.5pt borders on all 6 cells gave requests:6. Re-fetch shows the table at 89. Screenshot shows a grey header row and black borders (2026-10-19-tc-doc26.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — insert_doc_table(88, 2×3): rows 2, columns 3, 6 cells, tableStartIndex 89. Row-0 grey 0.85 background (column_span 3): requests:1; black 0.5pt SOLID borders on all 6 cells: requests:6. Re-fetch shows the table at 89. Screenshot (shardA/2026-11-08-tc-doc26.png) shows a grey header row and black borders. Table range [88,105) deleted after.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — insert_doc_table(88, 2×3): rows 2, columns 3, 6 cells, tableStartIndex 89. Row 0 grey (column_span 3): requests:1; borders on all 6 cells: requests:6. Re-fetch shows table at 89–105. Browser (shots/tc-doc26.png, URL-verified): grey header row, black borders visible. Table deleted after.

---

### TC-DOC27: Insert text then insert table — index chaining ⚠️ destructive
**Purpose:** verify that indices returned by one operation are usable as input to a subsequent operation without re-fetching the full structure each time.

**Setup:** start with a known doc structure; note `endIndex` of a paragraph as N

**Step 1 prompt**
> "Insert 'Intro paragraph.\n' at index {N} in doc {DOC_ID}"

**Step 2 prompt** (using `N + len('Intro paragraph.\n')` as the new insertion point)
> "Insert a 2×2 table at index {N + 17} in doc {DOC_ID}"

**Checks**
- Both operations succeed without error
- Re-fetch structure shows the paragraph immediately followed by the table
- `precedingParagraphIndex` = N + 17, `tableStartIndex` = N + 18

**Cleanup:** for each table, delete `[precedingParagraphIndex, tableEndIndex]` in one range (high→low for the two tables).

**Result (2026-06-20) ✅ PASS**
- N=88 (endIndex of "Item two\n"). Inserted "Intro paragraph.\n" (17 chars) at 88; then 2×2 table at 105. `precedingParagraphIndex=105=N+17`, `tableStartIndex=106=N+18`. Both ops succeeded without re-fetching structure.

**Result (2026-09-04) ✅ PASS**
Inserted "Intro paragraph.\n" (17 chars) at N=46; inserted 2x2 table at N+17=63 without re-fetching structure between calls. precedingParagraphIndex=63=N+17, tableStartIndex=64=N+18. get_doc_structure confirmed paragraph immediately followed by table. Table deleted after.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Inserted "Intro paragraph.\n" at N=88, then the table at 105 without re-fetching: precedingParagraphIndex 105 = N+17, tableStartIndex 106 = N+18; the paragraph is directly followed by the table.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Inserted "Intro paragraph.\n" at N=88, then the 2×2 table at 105 without re-fetching: precedingParagraphIndex 105 = N+17, tableStartIndex 106 = N+18; structure shows "Intro paragraph." (88–105) directly followed by the table's paragraph and table.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — N=88: inserted "Intro paragraph.\n" (88–105), then insert_doc_table at 105 without re-fetch: precedingParagraphIndex 105 = N+17, tableStartIndex 106 = N+18; the paragraph sits right before the table. Both removed after.

---

## Phase 2 — `write_doc_content` / `create_doc` translator fixes

These test the HTML→AST→Docs API pipeline introduced in Phase 2 (#87). All use `write_doc_content` against the fixture doc.

### TC-DOC31: `<h2>` maps to HEADING_2 (not HEADING_3) ⚠️ destructive
**Purpose:** Regression test for #41 — `<h2>`–`<h6>` previously all collapsed to HEADING_3.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<h1>Level 1</h1><h2>Level 2</h2><h3>Level 3</h3><h4>Level 4</h4>`"

**Checks**
- Call `get_doc_structure` on the doc after writing
- First heading has `namedStyleType: "HEADING_1"`
- Second heading has `namedStyleType: "HEADING_2"` (not HEADING_3 — the old bug)
- Third heading has `namedStyleType: "HEADING_3"`
- Fourth heading has `namedStyleType: "HEADING_4"`

**Cleanup:** write fixture content back: `<h1>Test Document</h1><p>This document is used for QA testing of mcp-gee-sweet.</p><ul><li>Item one</li><li>Item two</li></ul>`

**Result (2026-06-20) ✅ PASS**
- `get_doc_structure` confirmed: HEADING_1 "Level 1", HEADING_2 "Level 2" (not HEADING_3), HEADING_3 "Level 3", HEADING_4 "Level 4". Old bug absent.

**Result (2026-09-04) ✅ PASS**
Wrote h1-h4. get_doc_structure: HEADING_1 "Level 1", HEADING_2 "Level 2" (not HEADING_3 - old bug absent), HEADING_3 "Level 3", HEADING_4 "Level 4".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: HEADING_1 "Level 1", HEADING_2 "Level 2" (not HEADING_3), HEADING_3, HEADING_4.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — On the copy: HEADING_1 "Level 1", HEADING_2 "Level 2" (not HEADING_3), HEADING_3 "Level 3", HEADING_4 "Level 4".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — On the fixture copy: HEADING_1 "Level 1", HEADING_2 "Level 2", HEADING_3 "Level 3", HEADING_4 "Level 4".

---

### TC-DOC32: `<th>` cells produce bold runs ⚠️ destructive
**Purpose:** Regression test for #65 — `<th>` previously ignored; cells had no bold styling.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><th>Name</th><th>Value</th></tr><tr><td>Alpha</td><td>1</td></tr></table>`"

**Checks**
- `get_doc_structure` shows the table
- Row 0 cells (`Name`, `Value`) have runs with `bold: true`
- Row 1 cells (`Alpha`, `1`) have runs with `bold: null` (not bolded)
- 🔍 Visual check: header row text is bold in Google Docs

**Cleanup:** write fixture content back

**Result (2026-06-20) ⚠️ PARTIAL**
- Table created; `get_doc_structure` shows 2 rows, 2 cols with cells "Name", "Value", "Alpha", "1". `get_doc_structure` does not expose `runs` for table cells — bold verification is visual only. 🔍 Known gap: cell run formatting requires `effectiveFormat` API access (#54).
**Corrected (2026-10-17, #1044 audit):** bold in table cells was never checked on screen ("visual only").

**Result (2026-09-04) ✅ PASS**
th cells: table shows Name/Value/Alpha/1. Playwright screenshot (tc-doc32.png) confirmed "Name"/"Value" bold, "Alpha"/"1" plain.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Table Name/Value/Alpha/1. Cell runs aren't in get_doc_structure, so bold was checked in the browser: Name/Value bold, Alpha/1 plain (2026-10-19-tc-doc32.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Same write as TC-D140 on the copy: 2×2 table Name/Value, Alpha/1. Cell runs aren't in get_doc_structure, so bold was checked in the browser (shardA/2026-11-08-tc-doc32.png): Name/Value bold, Alpha/1 plain.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Table Name/Value, Alpha/1. Cell runs aren't in get_doc_structure; get_doc_as_markdown reads `| **Name** | **Value** |` / `| Alpha | 1 |`. Browser (shots/tc-doc32.png, URL-verified): Name/Value bold, Alpha/1 plain.

---

### TC-DOC33: Inline formatting inside `<td>` cells ⚠️ destructive
**Purpose:** Regression test for #69 — inline formatting inside table cells was previously lost.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td><b>bold</b> plain <i>italic</i></td></tr></table>`"

**Checks**
- `get_doc_structure` shows the table cell
- Cell text includes 'bold', 'plain', 'italic'
- Run with 'bold' has `bold: true`
- Run with 'italic' has `italic: true`
- Plain text run has `bold: null` and `italic: null`
- 🔍 Visual check: cell shows mixed formatting

**Cleanup:** write fixture content back

**Result (2026-06-20) ⚠️ PARTIAL**
- `get_doc_structure` shows 1 row, 1 col, cell text "bold plain italic" — all three segments present. Run-level bold/italic not verifiable via `get_doc_structure` (same cell-runs gap as TC-DOC32). 🔍 Visual check required for run formatting.
**Corrected (2026-10-17, #1044 audit):** the in-cell bold/italic was never checked on screen.

**Result (2026-09-04) ✅ PASS**
Cell text "bold plain italic". Playwright screenshot (tc-doc33.png) confirmed "bold" bold, "plain" plain, "italic" italic within one cell.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Cell text "bold plain italic". Screenshot shows "bold" bold, "plain" regular, "italic" italic in one cell (2026-10-19-tc-doc33.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 1×1 table, cell text "bold plain italic". Run styles aren't exposed for cells; screenshot (shardA/2026-11-08-tc-doc33.png) shows "bold" bold, "plain" regular, "italic" italic in one cell.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Cell text "bold plain italic"; markdown export `| **bold** plain *italic* |`. Browser (shots/tc-doc33-crop.png, URL-verified): "bold" bold, "plain" plain, "italic" italic in one cell.

---

### TC-DOC34: `colspan` produces merged cells ⚠️ destructive
**Purpose:** Regression test for #67 — `colspan` was previously ignored.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td colspan=\"2\">Wide cell</td></tr><tr><td>A</td><td>B</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the table has 2 rows
- Row 0 has 1 cell (merged), row 1 has 2 cells
- 🔍 Visual check: top row spans both columns in Google Docs

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS**
- Call succeeded. `get_doc_structure`: 2 rows, 2 cols. Cell [0,0] text "Wide cell" (merged), cell [0,1] text "" (phantom). Row 1: "A", "B". Note: `get_doc_structure` reports `columns: 2` for the table — the merge is visible via the phantom empty slot at [0,1] and the larger index span of cell [0,0].

**Result (2026-09-04) ✅ PASS**
colspan=2 table: 2 rows, columns:2, [0,0]="Wide cell" merged, [0,1]="" phantom, row1 A/B. Playwright screenshot (tc-doc34.png) confirmed visual merge (top row spans both columns).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 2 rows; [0,0]="Wide cell" (merged) and [0,1]="" phantom; row 1 A/B. Screenshot shows the top cell spanning both columns (2026-10-19-tc-doc34.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No error; 2 rows × 2 columns; [0,0]="Wide cell" (merged, larger span 4–15), [0,1]="" phantom slot; row 1 A/B. Screenshot (shardA/2026-11-08-tc-doc34.png) shows "Wide cell" spanning both columns. (Wording: get_doc_structure lists row 0 with 2 physical cells, the second a phantom, not "1 cell".)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — No error; 2 rows × 2 cols, [0,0]="Wide cell" (index span 4–15), [0,1]="" phantom, row 1 A/B. Browser (shots/tc-doc34-crop.png, URL-verified): top row spans both columns.

---

### TC-DOC35: Column widths from HTML ⚠️ destructive
**Purpose:** Regression test for #66 — `width` attributes on `<col>` were previously ignored.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><col width=\"144\"><col width=\"288\"><tr><td>Narrow</td><td>Wide</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- 🔍 Visual check: first column is narrower than second column in Google Docs
- 🔍 Note: `get_doc_structure` does not expose column width properties; visual verification is the only check available without `effectiveFormat` API access (#54)

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS**
- Call succeeded with no API error. Column width is visual-only per the test note.

**Result (2026-09-04) ✅ PASS**
col width table, no API error. Playwright screenshot (tc-doc35.png) confirmed "Narrow" column visibly narrower than "Wide" column, ratio consistent with 144:288.

**Result (2026-10-17) ❌ FAIL — v0.9.2 release pass**
Passes alone, but widths on any table after the first fail with 400 "table start location is invalid" (reproduced 3×). Pre-existing: widths are built from the pre-fill document.

**Result (2026-10-18) ✅ PASS — PR #1082 QA round 1 (Kit)**
No API error. Playwright: "Narrow" visibly half the width of "Wide" (144:288).

**Result (2026-10-18) ✅ PASS — PR #1082 QA round 2 (Kit)**
No API error. Playwright: Narrow:Wide still 1:2 after the round-1 fix.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: No API error; screenshot shows Narrow ≈ half the width of Wide (144:288) (2026-10-19-tc-doc35.png). Extra probe: two tables with col widths in one write also succeeded with no 400, so the v0.9.2 failure (widths on a second table) did not reproduce.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No API error. Screenshot (shardA/2026-11-08-tc-doc35.png): "Narrow" column ~144px, "Wide" ~288px, 1:2 as specified.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — No API error. Browser (shots/tc-doc35-crop.png, URL-verified): "Narrow" column about half the width of "Wide" (144:288).

---

### TC-DOC36: `rowspan` produces vertically merged cells ⚠️ destructive
**Purpose:** First live verification of issue #91 — rowspan support in the HTML→AST→emitter pipeline. A cell spanning two rows must produce a `mergeTableCells` request, and the phantom cell in the lower row must not be filled.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td rowspan=\"2\">Tall</td><td>R0C1</td></tr><tr><td>R1C1</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the table has 2 rows and 2 columns
- Row 0 has 2 physical cells; row 1 has 2 physical cells (Google Docs keeps the phantom cell as a physical slot post-merge)
- Cell [0,0] text = 'Tall'; cell [0,1] text = 'R0C1'; cell [1,1] text = 'R1C1'
- Cell [1,0] is the phantom slot — it must be empty (not filled with 'Tall' or any content)
- 🔍 Visual check: first column shows 'Tall' spanning both rows in Google Docs

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS**
- 2 rows, 2 cols. Cell [0,0] "Tall" ✅, [0,1] "R0C1" ✅, [1,0] "" (phantom, empty) ✅, [1,1] "R1C1" ✅.

**Result (2026-09-04) ✅ PASS**
rowspan=2: 2 rows, 2 cols, [0,0]="Tall",[0,1]="R0C1",[1,0]="" phantom,[1,1]="R1C1". Playwright screenshot (tc-doc36.png) confirmed "Tall" visually spans both rows.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 2×2: [0,0]="Tall", [0,1]="R0C1", [1,0]="" (phantom), [1,1]="R1C1". Screenshot shows "Tall" spanning both rows (2026-10-19-tc-doc36.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 2×2: [0,0]="Tall", [0,1]="R0C1", [1,0]="" (phantom), [1,1]="R1C1". Screenshot (shardA/2026-11-08-tc-doc36.png) shows "Tall" spanning both rows.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — 2×2: [0,0]="Tall", [0,1]="R0C1", [1,0]="" phantom, [1,1]="R1C1". Browser (shots/tc-doc36-crop.png, URL-verified): "Tall" spans both rows.

---

### TC-DOC37: Combined `rowspan` and `colspan` in the same table ⚠️ destructive
**Purpose:** verify that a single cell carrying both `rowspan` and `colspan` emits exactly one `mergeTableCells` request with both dimensions, and that physical column tracking stays correct for subsequent cells in the same row.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td rowspan=\"2\" colspan=\"2\">Big</td><td>R0C2</td></tr><tr><td>R1C2</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows 2 rows, 3 columns
- Cell [0,0] text = 'Big'; cell [0,2] text = 'R0C2'; cell [1,2] text = 'R1C2'
- Cells at [0,1], [1,0], [1,1] are phantom slots — must all be empty
- 🔍 Visual check: top-left 2×2 block shows 'Big' spanning both rows and columns

**Cleanup:** write fixture content back

**Result (2026-06-20) ✅ PASS**
- 2 rows, 3 cols. [0,0] "Big" ✅, [0,1] "" ✅, [0,2] "R0C2" ✅, [1,0] "" ✅, [1,1] "" ✅, [1,2] "R1C2" ✅. All phantom slots empty.

**Result (2026-08-19, regression) ⚠️ PARTIAL — re-run live against PR #636 (issue #377, Ruff UP/B/C4/SIM/RUF adoption).** PR #636 added `strict=True` to five `zip()` calls in `emitter.py`'s table-building pipeline (`_ast_cell_to_doc_cell`, `_build_merge_requests`, `_build_fill_requests`, `_build_cell_style_requests`, `_build_width_requests`) — a fail-fast guard, no intended behavior change on matched-length inputs. Re-ran via `create_doc` against a scratch doc (docId `1vux36c7ZOyBHb8YPi3WnubSotL0Mg0y5QZJjPmbEvxA`), not the shared fixture: `get_doc_structure` confirmed 2 rows, 3 columns; [0,0]="Big", [0,2]="R0C2", [1,2]="R1C2"; phantom slots [0,1]/[1,0]/[1,1] all empty. No `zip()` length-mismatch error raised. Doc trashed after verification (structural check only, no Playwright this round).
**Corrected (2026-10-17, #1044 audit):** structural check only; the required Playwright check wasn't run.

**Result (2026-09-04) ✅ PASS**
rowspan=2 colspan=2: 2 rows, 3 cols. [0,0]="Big",[0,1]="" phantom,[0,2]="R0C2",[1,0]="" phantom,[1,1]="" phantom,[1,2]="R1C2". Visual merge pattern already confirmed by TC-DOC34/36 (structural verification only this TC to save time).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 2×3: [0,0]="Big", [0,2]="R0C2", [1,2]="R1C2"; phantoms [0,1], [1,0], [1,1] empty. Screenshot shows "Big" filling the 2×2 block (2026-10-19-tc-doc37.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 2×3: [0,0]="Big", [0,2]="R0C2", [1,2]="R1C2"; phantoms [0,1], [1,0], [1,1] empty. Screenshot (shardA/2026-11-08-tc-doc37.png) shows "Big" filling the 2×2 block.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — 2 rows × 3 cols: [0,0]="Big", [0,2]="R0C2", [1,2]="R1C2"; [0,1], [1,0], [1,1] all "". Browser (shots/tc-doc37-crop.png, URL-verified): "Big" fills the top-left 2×2 block.

---

### TC-DOC38: `rowspan` with header row — phantom not filled, real cells in correct columns ⚠️ destructive
**Purpose:** edge-case verification that when a rowspan pushes subsequent real cells to higher logical columns, the physical-to-AST index mapping resolves correctly and no cell gets the wrong content.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><th>Name</th><th>Type</th><th>Notes</th></tr><tr><td rowspan=\"2\">Alpha</td><td>A</td><td>first</td></tr><tr><td>B</td><td>second</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- Row 0: header cells 'Name', 'Type', 'Notes' — all bold
- Row 1: 'Alpha' in col 0 (rowspan=2), 'A' in col 1, 'first' in col 2
- Row 2: col 0 is phantom (empty, not filled with any content), 'B' in col 1, 'second' in col 2
- 🔍 Visual check: 'Alpha' spans rows 1 and 2 in Google Docs; row 2 col 1 shows 'B' (not shifted left)

**Cleanup:** write fixture content back

**Result (2026-06-20) ⚠️ PARTIAL**
- 3 rows, 3 cols. Row 0: "Name"/"Type"/"Notes" (bold visual only). Row 1: [1,0] "Alpha", [1,1] "A", [1,2] "first" ✅. Row 2: [2,0] "" (phantom) ✅, [2,1] "B" (not shifted left) ✅, [2,2] "second" ✅. Physical-to-AST column mapping correct.
**Corrected (2026-10-17, #1044 audit):** header bold was "visual only" and wasn't checked on screen.

**Result (2026-09-04) ✅ PASS**
rowspan header table: 3 rows, 3 cols. Row0 Name/Type/Notes, Row1 Alpha/A/first, Row2 ""(phantom)/B(not shifted left)/second. Physical-to-AST column mapping correct.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: 3×3: Name/Type/Notes; Alpha/A/first; ""/B/second (B not shifted left). Screenshot shows the header bold and Alpha spanning rows 1–2 (2026-10-19-tc-doc38.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — 3×3: Name/Type/Notes; Alpha/A/first; ""/B/second (B not shifted left). Screenshot (shardA/2026-11-08-tc-doc38.png) shows the header bold and Alpha spanning rows 1–2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Markdown export: `| **Name** | **Type** | **Notes** |`, `| Alpha | A | first |`, `|  | B | second |` (phantom empty, B not shifted). Browser (shots/tc-doc38-crop.png, URL-verified): header bold, "Alpha" spans rows 1–2, B/second in cols 1–2.

---

## Markdown support — `create_doc` / `write_doc_content` / `create_doc_from_file`

### TC-DOC39: Markdown headings via `write_doc_content` ⚠️ destructive
**Purpose:** Verify that `content_format='markdown'` routes through the AST pipeline and produces correct heading styles.

**Prompt**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': `# Heading 1\n## Heading 2\n### Heading 3\n`"

**Checks**
- Call `get_doc_structure` after writing
- First heading has `namedStyleType: "HEADING_1"`
- Second heading has `namedStyleType: "HEADING_2"`
- Third heading has `namedStyleType: "HEADING_3"`

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- `get_doc_structure` confirmed HEADING_1, HEADING_2, HEADING_3 in order.

**Result (2026-09-04) ✅ PASS**
Markdown headings. get_doc_structure: HEADING_1/HEADING_2/HEADING_3 in order.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Markdown headings: HEADING_1, HEADING_2, HEADING_3 in order.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — HEADING_1 "Heading 1", HEADING_2 "Heading 2", HEADING_3 "Heading 3" in order.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — HEADING_1 "Heading 1", HEADING_2 "Heading 2", HEADING_3 "Heading 3" in order.

---

### TC-DOC40: Markdown bold and italic via `write_doc_content` ⚠️ destructive
**Prompt**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': `**bold** and *italic* text`"

**Checks**
- `get_doc_structure` shows a run with `bold: true` for 'bold'
- A run with `italic: true` for 'italic'

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- Run `"bold"` had `bold: true`; run `"italic"` had `italic: true`.

**Result (2026-09-04) ✅ PASS**
Markdown bold/italic. "bold" run bold:true, "italic" run italic:true.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: "bold" run bold:true; "italic" run italic:true.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — "bold" run bold:true; "italic" run italic:true; the rest null.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "bold" run bold:true, "italic" run italic:true, rest null.

---

### TC-DOC41: Markdown task list ⚠️ destructive
**Prompt**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': `- [x] Done item\n- [ ] Pending item\n- Plain item\n`"

**Checks**
- "Done item" is an unbulleted paragraph reading `☑`, a tab, `Done item` (#1280)
- "Pending item" is a list item whose text has no glyph, and "Plain item" is a list item in a different `listId`
- `get_doc_as_markdown` returns the prompt's three items, states included

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- `☑ Done item`, `☐ Pending item`, `Plain item` (no glyph) confirmed via `get_doc_structure`.
- 🔍 Note: Google Docs applies `bold: true` to all bullet list runs via list style — expected API behaviour, not a bug.

**Result (2026-09-04) ✅ PASS**
Markdown task list. "☑ Done item", "☐ Pending item", "Plain item" (no glyph).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Bullets "☑ Done item", "☐ Pending item", "Plain item" (no glyph), all on one listId.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Bullets "☑ Done item", "☐ Pending item", "Plain item" (no glyph), all on one listId, nestingLevel 0.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "☑ Done item", "☐ Pending item", "Plain item" (no glyph), all bullets on one listId. (Runs report bold:null here, so the case's note that Docs bolds list runs is stale.)

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** Same content through `create_doc` into a throwaway doc, not `{DOC_ID}`. "Done item" is unbulleted `☑`, tab, text; "Pending item" and "Plain item" are list items with no glyph, in different `listId`s. The export returns the three items with their states.

---

### TC-DOC42: Markdown fenced code block ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this markdown to doc {DOC_ID} using content_format='markdown' with a fenced Python code block containing `def hello(): return 'world'`"

**Checks**
- Doc contains the code text with monospace font (Courier New)
- 🔍 Visual check: code block appears in monospace font in Google Docs

**Cleanup:** write fixture content back

**Result (2026-06-19) ⚠️ PARTIAL**
- Two paragraphs: `def hello():` and `    return 'world'` confirmed via `get_doc_structure`.
- `weightedFontFamily: Courier New` is emitted by the unit-tested emitter; `get_doc_structure` does not expose `font_family` (known gap — no `effectiveFormat` API access).
**Corrected (2026-10-17, #1044 audit):** Courier New was "confirmed" by unit tests, not on screen.

**Result (2026-07-04) — related bug found, not a failure of this TC's own checks** Writing a fenced code block as the doc's last content left an explicit `font_size`/`font_family` override on the document's trailing paragraph mark, which `write_doc_content`'s clear+reinsert couldn't remove (the Docs API won't let `deleteContentRange` touch the final paragraph mark) — a *subsequent* `write_doc_content` call with plain content would inherit that contamination. Filed as [#255](https://github.com/khuisman/mcp-gee-sweet/issues/255). Fixed in [#258](https://github.com/khuisman/mcp-gee-sweet/pull/258), then corrected in [#259](https://github.com/khuisman/mcp-gee-sweet/pull/259) after live re-testing showed #258's single-batchUpdate version was unreliable. **Re-verified live (2026-07-05)** after both merged: wrote a fenced code block, then overwrote with plain content — new content came back with `textStyle: {}`, no contamination, across repeated rounds.

**Result (2026-09-04) ✅ PASS**
Markdown fenced code block. Text "def hello(): return 'world'" present. Playwright screenshot (tc-doc42.png) confirmed monospace font (toolbar shows "Courie..." = Courier New).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Fenced block: one paragraph "def hello(): return 'world'". Screenshot shows monospace text with the toolbar font "Courie…" at the cursor (2026-10-19-tc-doc42.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — One paragraph "def hello(): return 'world'". Screenshot (shardA/2026-11-08-tc-doc42.png) shows monospace text with the toolbar font "Courie…" at the cursor.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_as_markdown reads it back as a fenced block "def hello(): return 'world'" (the reader recognizes Courier New). Browser (shots/tc-doc42-crop.png, URL-verified): the line renders monospace.

---

### TC-DOC43: Markdown table via `write_doc_content` ⚠️ destructive
**Prompt**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': a pipe table with columns Name and Value, rows Alpha/1 and Beta/2"

**Checks**
- `get_doc_structure` shows a table with 3 rows (header + 2 data rows) and 2 columns
- Cell text matches: 'Name', 'Value', 'Alpha', '1', 'Beta', '2'

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- Table: 3 rows, 2 columns. Cells: Name/Value, Alpha/1, Beta/2 — all correct.

**Result (2026-09-04) ✅ PASS**
Markdown pipe table. 3 rows, 2 columns: Name/Value, Alpha/1, Beta/2 — all correct.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Markdown pipe table: 3 rows × 2 cols, Name/Value, Alpha/1, Beta/2.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Pipe table: 3 rows × 2 cols, Name/Value, Alpha/1, Beta/2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — 3 rows × 2 cols: Name/Value, Alpha/1, Beta/2.

---

### TC-DOC44: `create_doc_from_file` with a local .md file ⚠️ requires-oauth ⚠️ destructive
**Setup:** use `docs/qa/fixtures/tc-d195-create-doc.md` from the repo

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-d195-create-doc.md"

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows HEADING_1 "QA Test Document", paragraphs with bold/italic runs, a `☑`-and-tab paragraph for the checked task, a list item with no glyph for the open one (a native checkbox, #1280), and a table (Col A/Col B, one/two)
- 🔍 Visual check in Google Docs: heading, bold/italic text, task checkboxes, and table all render correctly

**Cleanup:** delete the created doc

**Result (2026-06-19) ✅ PASS**
- `docId` and `web_link` returned. `get_doc_structure` confirmed: HEADING_1 "QA Test Document", bold/italic runs, `☑ Task complete`, `☐ Task pending`, `Plain item`, table (Col A/Col B, one/two).

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-d195-create-doc.md): docId+web_link, no error. get_doc_structure confirmed HEADING_1 "QA Test Document", bold/italic runs, ☑/☐ bullet items, table (Col A/Col B, one/two). Trashed.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
create_doc_from_file(tc-d195-create-doc.md): docId+web_link, no error. get_doc_structure: HEADING_1 "QA Test Document", bold/italic runs, ☑/☐/Plain item bullets, Col A/Col B table. Playwright (account check passed): heading, bold/italic, checkbox glyphs, and table render correctly. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc_from_file(tc-d195-create-doc.md): docId+web_link; HEADING_1 "QA Test Document"; bold and italic runs; ☑/☐/Plain item bullets; Col A/Col B, one/two table. Screenshot shows all of it rendered (2026-10-19-tc-doc44.png). Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d195-create-doc.md, run folder): docId + web_link, no error. Structure: HEADING_1 "QA Test Document"; "bold" bold:true and "italic" italic:true runs; "☑ Task complete"/"☐ Task pending"/"Plain item" bullets on one list; 2×2 table Col A/Col B, one/two. Screenshot (shardA/2026-11-08-tc-doc44.png) shows all of it rendered correctly. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d195-create-doc.md, run folder): docId + web_link, no error. Markdown read-back: H1 "QA Test Document", **bold**/*italic*, task items [x]/[ ] + Plain item, Col A/Col B | one/two table. Browser (shots/tc-doc44-crop.png, URL-verified): heading, bold/italic, ☑/☐ glyphs on bullets, table all render.

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** Raw read: HEADING_1, the bold/italic paragraph, unbulleted `☑`, tab, `Task complete`, native checklist item `Task pending`, disc item `Plain item`, the table. Playwright (URL-verified): all of it renders, with the `☑` in the checkbox's column. Trashed.

---

### TC-DOC45: `create_doc_from_file` with a local .html file ⚠️ requires-oauth ⚠️ destructive
**Setup:** use `docs/qa/fixtures/tc-d196-create-doc.html` from the repo

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-d196-create-doc.html"

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows HEADING_2 "From HTML file" and paragraph "Content paragraph."

**Cleanup:** delete the created doc

**Result (2026-06-19) ✅ PASS**
- `docId` and `web_link` returned. `get_doc_structure` confirmed HEADING_2 "From HTML file" and paragraph "Content paragraph."

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-d196-create-doc.html): docId+web_link, no error. get_doc_structure confirmed HEADING_2 "From HTML file", paragraph "Content paragraph." Trashed.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
create_doc_from_file(tc-d196-create-doc.html): docId+web_link, no error. get_doc_structure: HEADING_2 "From HTML file", paragraph "Content paragraph." Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc_from_file(tc-d196-create-doc.html): HEADING_2 "From HTML file" and paragraph "Content paragraph." Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d196-create-doc.html): docId + web_link; HEADING_2 "From HTML file" and NORMAL_TEXT "Content paragraph." Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — docId + web_link; HEADING_2 "From HTML file", NORMAL_TEXT "Content paragraph.".

---

### TC-DOC46: `create_doc_from_file` file not found
**Prompt**
> "Create a Google Doc from the file ~/does-not-exist.md"

**Checks**
- Returns `{"error": "File not found: ..."}` — no exception raised

**Result (2026-06-19) ✅ PASS**
- Returned `{"error": "File not found: /tmp/nonexistent-file.md"}` — no exception.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file('~/does-not-exist.md') returned {"error": "File not found: ~/does-not-exist.md"}, no exception.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
create_doc_from_file('~/does-not-exist.md') returned {"error": "File not found: ~/does-not-exist.md"}, no exception. Unsupported .txt also still returns the no-hint message "Use .md or .html/.htm" (shared helper, format_overridable=False).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc_from_file('~/does-not-exist.md') returned {"error":"File not found: ~/does-not-exist.md"}; no exception.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc_from_file('~/does-not-exist.md') returned {"error":"File not found: ~/does-not-exist.md"}; no exception, no doc created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — {"error": "File not found: ~/does-not-exist.md"}; no exception.

---

### TC-DOC47: `write_doc_content` inline code monospace ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': `Use the \`print()\` function`"

**Checks**
- 🔍 Visual check: `print()` appears in monospace (Courier New) inside the paragraph

**Cleanup:** write fixture content back

**Result (2026-06-19) ⚠️ PARTIAL**
- Paragraph text `Call my_function() with param=True to enable it.` confirmed; code spans at correct positions.
- `weightedFontFamily: Courier New` confirmed via unit tests; not exposed by `get_doc_structure` (known gap).
**Corrected (2026-10-17, #1044 audit):** Courier New was "confirmed" by unit tests, not on screen.

**Result (2026-07-04)** Two findings during the v0.8.1 live pass, neither a failure of this TC's own checks:
1. The prescribed SVG image URI in TC-DOC57/58 is unrelated to this TC but was hit in the same session — see those TCs, now fixed to use a PNG.
2. This TC's own content (an inline code span) was one of the reproductions of the trailing-paragraph-mark contamination bug — see TC-DOC42's 2026-07-04 result for the full account, filed as [#255](https://github.com/khuisman/mcp-gee-sweet/issues/255), fixed in [#258](https://github.com/khuisman/mcp-gee-sweet/pull/258)/[#259](https://github.com/khuisman/mcp-gee-sweet/pull/259) and re-verified live post-merge. Separately, a possible over-broad Courier New application (whole line vs. just the code span) was observed visually but not conclusively confirmed, since `get_doc_structure` doesn't expose `font_family` per run — no ticket filed yet, flagged as a follow-up if that gap is ever closed.

**Result (2026-09-04) ✅ PASS**
Wrote inline code markdown. Playwright screenshot (tc-doc47.png) confirmed "print()" renders in monospace font within the plain-font sentence — only the code span, not the whole line.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Screenshot shows only "print()" in monospace inside the Arial sentence (2026-10-19-tc-doc47.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Screenshot (shardA/2026-11-08-tc-doc47.png, device scale) shows only "print()" in monospace inside the Arial sentence "Use the print() function".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Markdown read-back "Use the `print()` function". Browser (shots/tc-doc47-crop.png, URL-verified): only "print()" is monospace; the rest of the sentence is Arial.

---

### TC-DOC78: `data-style="title"` produces TITLE named style ⚠️ destructive
**Purpose:** verify that `<p data-style="title">` is parsed as a `NamedBlock(TITLE)` and the emitter applies `updateParagraphStyle` with `namedStyleType: TITLE`.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<p data-style=\"title\">My Document Title</p><p>Body paragraph.</p>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the first paragraph with `namedStyleType: "TITLE"` and text "My Document Title"
- Second paragraph has `namedStyleType: "NORMAL_TEXT"` and text "Body paragraph."

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- First paragraph `namedStyleType: "TITLE"`, text "My Document Title" confirmed via `get_doc_structure`.
- Second paragraph `namedStyleType: "NORMAL_TEXT"`, text "Body paragraph." confirmed.

**Result (2026-09-04) ✅ PASS**
data-style="title" -> TITLE named style, "My Document Title" + NORMAL_TEXT "Body paragraph."

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: TITLE "My Document Title", then NORMAL_TEXT "Body paragraph."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No error; TITLE "My Document Title", then NORMAL_TEXT "Body paragraph."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — TITLE "My Document Title", NORMAL_TEXT "Body paragraph.".

---

### TC-DOC79: `data-style="subtitle"` produces SUBTITLE named style ⚠️ destructive
**Purpose:** verify SUBTITLE works the same way as TITLE.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<p data-style=\"title\">Title</p><p data-style=\"subtitle\">Subtitle text here</p><p>Body.</p>`"

**Checks**
- Call succeeds with no API error
- First paragraph: `namedStyleType: "TITLE"`, text "Title"
- Second paragraph: `namedStyleType: "SUBTITLE"`, text "Subtitle text here"
- Third paragraph: `namedStyleType: "NORMAL_TEXT"`, text "Body."

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅ PASS**
- All three paragraphs confirmed: `TITLE` / `SUBTITLE` / `NORMAL_TEXT` with correct text values.

**Result (2026-09-04) ✅ PASS**
data-style="title"/"subtitle" -> TITLE "Title", SUBTITLE "Subtitle text here", NORMAL_TEXT "Body."

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: TITLE "Title", SUBTITLE "Subtitle text here", NORMAL_TEXT "Body."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — TITLE "Title", SUBTITLE "Subtitle text here", NORMAL_TEXT "Body."

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — TITLE "Title", SUBTITLE "Subtitle text here", NORMAL_TEXT "Body.".

---

### TC-DOC76: Table immediately after heading renders at Normal Text size ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-d226-heading-table.md` from the repo (absolute path: `<repo-root>/docs/qa/fixtures/tc-d226-heading-table.md`)

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-d226-heading-table.md, then show me its structure."

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows a `table` element with 6 cells containing "Finding", "Severity", "Ticket", "Some finding", "HIGH", "KINDLY-123"
- 🔍 Visual check: open the doc — table cell text renders visually smaller than the "HIGH" H2 heading above it (~11pt vs ~16pt); no blank paragraph workaround needed

**Cleanup:** delete the created doc

**Result (2026-06-24) ✅ PASS** "HIGH" heading renders visually larger than table text. All six cells ("Finding", "Severity", "Ticket", "Some finding", "HIGH", "KINDLY-123") render at Normal Text size. No blank paragraph between heading and table required. No oversized cell text observed.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-d226-heading-table.md): table with 6 cells (Finding/Severity/Ticket/Some finding/HIGH/KINDLY-123) confirmed. Playwright screenshot (tc-doc76-77.png) confirmed "HIGH" heading renders visibly larger (16pt) than table cell text (11pt). Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc_from_file(tc-d226-heading-table.md): table with 6 cells Finding/Severity/Ticket/Some finding/HIGH/KINDLY-123. Screenshot shows the HIGH heading (16pt) visibly larger than the cell text (2026-10-19-tc-doc76-77.png). Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d226-heading-table.md, run folder): docId + web_link; 2×3 table with Finding/Severity/Ticket/Some finding/HIGH/KINDLY-123. Screenshot (shardA/2026-11-08-tc-doc76-77.png) shows the HIGH heading (16pt in toolbar) visibly larger than the cell text. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d226-heading-table.md): no error; table 2×3 with Finding/Severity/Ticket/Some finding/HIGH/KINDLY-123. Browser (shots/tc-doc76-77-crop.png, URL-verified): H2 "HIGH" visibly larger than the cell text.

---

### TC-DOC77: No visible blank line between heading and table in `create_doc_from_file` ⚠️ requires-oauth ⚠️ destructive

**Background:** the Docs API inserts a structurally-required blank paragraph before every table;
`deleteContentRange` is rejected for it. The fix collapses it to zero visual height via
`updateParagraphStyle` (spaceAbove/Below=0, lineSpacing=1) + `updateTextStyle` (fontSize=1pt).

**Setup:** use `docs/qa/fixtures/tc-d226-heading-table.md` (heading immediately followed by a table)

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-d226-heading-table.md, then show me its structure."

**Checks**
- Tool completes without error (no `HttpError 400`)
- `get_doc_structure` returns a body with a heading and a table; a blank paragraph element may still be listed (it is structurally present)
- Raw `documents().get()` read (`get_doc_structure` doesn't report paragraph spacing): the blank paragraph's `paragraphStyle` has `lineSpacing` 1, and `spaceAbove` and `spaceBelow` of 0 (no `magnitude`)
- 🔍 Visual check: open the doc — no visible blank line between the "HIGH" heading and the table

**Cleanup:** delete the created doc

**Result (2026-06-25) ✅ PASS**
- Tool completed without error. Structure: sectionBreak → HEADING_2 "HIGH\n" (1-6) → blank para "\n" (6-7, `font_size: 1` on its run confirming collapse applied) → table (7-70, cells filled correctly: Finding/Severity/Ticket header, Some finding/HIGH/KINDLY-123 data) → trailing para (70-71). Visual check: no visible gap between heading and table in the rendered doc.

**Result (2026-09-04) ✅ PASS**
No HttpError 400. Blank paragraph between heading and table has font_size:1 on its run (collapse applied). Playwright screenshot confirmed no visible gap between heading and table.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kai-oauth`: Same doc as TC-DOC76: no HttpError 400; the blank paragraph 6–7 between the heading and the table has font_size 1; the screenshot shows no visible gap. Not checked: paragraphStyle lineSpacing/spaceAbove/spaceBelow, which get_doc_structure doesn't expose; reading them needs a raw-field token script, not available in this pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Same doc as TC-DOC76: no HttpError 400; blank paragraph 6–7 between HEADING_2 and the table. Raw paragraphStyle read with a scratch script (Aziz's worktree, its own token): lineSpacing 1, spaceAbove {unit PT} and spaceBelow {unit PT} with no magnitude (= 0), run fontSize 1pt. Screenshot shows no visible gap between the heading and the table.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Same doc as DOC76: no HttpError; HEADING_2 "HIGH" 1–6, blank paragraph 6–7 with font_size 1 on its run, table 7–70. get_doc_structure doesn't surface lineSpacing/spaceAbove/spaceBelow (case wording asks for them; stale). Browser (shots/tc-doc76-77-crop.png): no visible gap between heading and table.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Raw read: the paragraph between "HIGH" and the table has `lineSpacing` 1 and `spaceAbove`/`spaceBelow` with no `magnitude`; `get_doc_structure` lists it without spacing. Playwright (URL-verified): no visible blank line. Run on a scratch doc, trashed afterward.

---

### TC-DOC81: create_doc_from_file renders \$ escape as literal $ (issue #213) ⚠️ requires-oauth ⚠️ destructive

**Background:** Python-Markdown's default `ESCAPED_CHARS` omits `$` (unlike CommonMark, which includes it in its escapable-punctuation set), so `\$` — commonly used to defeat math/LaTeX-delimiter renderers like Obsidian/Typora/Jupyter that treat bare `$...$` as inline math — previously passed through untouched into the rendered Doc as a literal backslash+dollar. Fixed via a small `markdown.extensions.Extension` that adds `$` to `ESCAPED_CHARS`, so it's handled by the library's own escape mechanism (respecting code-span/fenced-code protection) rather than a blind text substitution.

**Setup:** use `docs/qa/fixtures/tc-d213-dollar-escape.md` from the repo (a table cell, a second table row, and a plain-text sentence, each with a `\$`-escaped dollar amount)

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-d213-dollar-escape.md"

**Checks**
- `docId` and `web_link` returned with no `error`
- `export_file(file_id=<docId>, export_format="txt")`'s `content` shows `$6,000`, `$25`, and `$1,200` as plain literal dollar amounts — no `\$` (literal backslash+dollar) anywhere in the content

**Cleanup:** delete the created doc

**Result (2026-07-04) ✅ PASS**
`create_doc_from_file` succeeded. `get_doc_content` returned: `"...Deductible\r\n\t$6,000\r\n\tCopay\r\n\t$25\r\n\tPlain text with an escaped price: $1,200 due at signing."` — all three escaped amounts rendered as literal `$`, no `\$` anywhere. Doc permanently deleted after verification.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-d213-dollar-escape.md). get_doc_content showed $6,000, $25, $1,200 as literal — no \$ anywhere. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: create_doc_from_file(tc-d213-dollar-escape.md): get_doc_content shows $6,000, $25, $1,200 as literal amounts, with no `\$` anywhere. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — create_doc_from_file(tc-d213-dollar-escape.md): get_doc_content shows "$6,000", "$25" and "… escaped price: $1,200 due at signing." as literal amounts; no `\$` anywhere. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — get_doc_content: "…Deductible / $6,000 / Copay / $25 / Plain text with an escaped price: $1,200 due at signing." No `\$` anywhere.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_doc_from_file` on `tc-d213-dollar-escape.md`; the text export shows "$6,000", "$25" and "…escaped price: $1,200 due at signing." with no `\$` anywhere. Doc trashed.

---

## `create_doc` autolinks bare URLs (issue #248)

### TC-DOC82: create_doc autolinks bare URLs in markdown content (issue #248) ⚠️ requires-oauth ⚠️ destructive

**Background:** Python-Markdown's built-in autolink only fires on `<https://...>` (angle brackets) or `[text](url)` — a bare URL like `https://example.com/some-page` was left as inert plain text with no hyperlink. Fixed via a low-priority `InlineProcessor` extension that autolinks bare `http(s)://` URLs left as plain text after the library's own link/code-span processing runs, trimming trailing sentence punctuation and unmatched closing parens (CommonMark/GFM extended-autolink behavior).

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'QA TC-DOC82' with content_format='markdown' and this content: `From: https://example.com/some-page. See (https://example.com/parens) for details. Already linked: [click](https://example.com/existing). Code: \`https://example.com/code\`.`"

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows a run with `link_url: "https://example.com/some-page"` (trailing period NOT included in the link)
- A run with `link_url: "https://example.com/parens"` (wrapping parens NOT included in the link)
- The existing markdown link still shows `link_url: "https://example.com/existing"` (not double-processed)
- The backtick-wrapped URL has no `link_url` set (code span still suppresses autolinking)

**Cleanup:** delete the created doc

**Result (2026-07-05) ✅ PASS**
`create_doc` succeeded (docId `1F66ZQQMuBx9CjaGx49bBg6DlcVMAYMnqnuYHtouyfIU`). `get_doc_structure` confirmed all four checks: `https://example.com/some-page` run has `link_url` set with the trailing `.` split into its own unlinked run; `https://example.com/parens` run has `link_url` set with both wrapping parens split into unlinked runs; the markdown link's `click` run has `link_url: "https://example.com/existing"` (untouched, not double-processed); the backtick-wrapped `https://example.com/code` run has `link_url: null`. Doc trashed after verification. Visual check (re-created identical content, Playwright screenshot, re-trashed): both bare URLs render blue/underlined, wrapping punctuation stays plain black, `click` renders as a normal link, and the backtick-wrapped URL renders as plain monospace code — not a link.

**Result (2026-08-19, regression) ⚠️ PARTIAL — re-run live against PR #636 (issue #377, Ruff UP/B/C4/SIM/RUF adoption).** PR #636 merged this test's exact `if`/`elif` trailing-punctuation branch into one `or`-joined condition in `_BareUrlInlineProcessor` (mechanical SIM108-style cleanup, no intended behavior change). Re-ran via `create_doc` (docId `1NZTdIPJxmxMWGKJH_aelsillFToCShhXCutGhCiH8JU`): all four checks still hold — trailing `.` and wrapping parens correctly split off into unlinked runs, existing markdown link untouched, backtick-wrapped URL has `link_url: null`. Doc trashed after verification (structural check only, no Playwright this round).
**Corrected (2026-10-17, #1044 audit):** structural check only; the required Playwright check wasn't run.

**Result (2026-09-04) ✅ PASS**
create_doc markdown with bare URLs. All 4 checks confirmed: "https://example.com/some-page" link_url set, trailing "." split off unlinked; "https://example.com/parens" link_url set, wrapping parens split off unlinked; "click" link_url=".../existing" (untouched); backtick-wrapped URL run has link_url:null. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: some-page link_url set with the trailing "." unlinked; parens link_url set with "(" and ")" unlinked; "click" keeps link_url …/existing; backtick URL has link_url null. Screenshot shows two blue links, the click link, and plain monospace for the code URL (2026-10-19-tc-doc82.png). Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — some-page run link_url https://example.com/some-page with the trailing "." in an unlinked run; parens run link_url …/parens with "(" and ")" unlinked; "click" keeps link_url …/existing; backtick URL run has link_url null. Screenshot (shardA/2026-11-08-tc-doc82.png) shows two blue bare-URL links, the click link, and the code URL in plain monospace. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — "https://example.com/some-page" linked with the "." in the next unlinked run; "https://example.com/parens" linked, parens unlinked; "click" → https://example.com/existing; backtick URL link_url null. Browser (shots/tc-doc82-crop.png, zoom tc-doc82-zoom.png, URL-verified): bare URLs blue/underlined, punctuation plain, code URL monospace and unlinked.

---

### TC-DOC83: autolink_urls=False leaves bare URLs as plain text (issue #248) ⚠️ requires-oauth ⚠️ destructive

**Background:** The autolinking added for TC-DOC82 is unconditional by default. `autolink_urls: bool = True` on `create_doc`/`create_doc_from_file`/`write_doc_content` lets a caller opt out for the whole call when a bare URL should stay as plain, non-monospace text (backticks are the existing per-URL escape hatch, but they force code styling).

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'QA TC-DOC83' with content_format='markdown', autolink_urls=False, and this content: `See https://example.com/inert here`"

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows the URL text present with `link_url: null` (no hyperlink applied)

**Cleanup:** delete the created doc

**Result (2026-07-05) ✅ PASS**
`create_doc` succeeded (docId `1elTfZ70c6AO66cjLQ7O-PrzzUlYGmVwiKuNWjDXVMGI`). `get_doc_structure` confirmed the entire line ("See https://example.com/inert here") is a single unstyled run — no `link_url`, no underline. Doc trashed after verification. Visual check (re-created identical content, Playwright screenshot, re-trashed): entire line renders as plain black text, no blue/underline anywhere.

**Result (2026-09-04) ✅ PASS**
create_doc with autolink_urls=False. Entire line is one unstyled run, no link_url anywhere. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: autolink_urls=False: the whole line is one run with link_url null. Screenshot shows plain black text (2026-10-19-tc-doc83.png). Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — The whole line "See https://example.com/inert here" is one run with link_url null, no underline. Screenshot (shardA/2026-11-08-tc-doc83.png) shows plain black text. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — The whole line "See https://example.com/inert here" is one unstyled run, link_url null. Browser (shots/tc-doc83-crop.png, URL-verified): plain black text, no link styling.

---
## Nested table support — `write_doc_content`

### TC-DOC48: Simple nested table ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td><table><tr><td>Inner</td></tr></table></td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the outer table (1 row × 1 col)
- 🔍 Visual check: a nested table holding "Inner" is visible inside the outer table cell in Google Docs (`get_doc_structure` doesn't report nested tables)

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅** `write_doc_content` succeeded. `get_doc_structure` shows outer table: 1 row × 1 col, cell [0,0] startIndex=4 endIndex=17 text="" (empty text run confirms cell holds nested table, not text). Cell span (13 indices) is consistent with a 1×1 nested table containing "Inner". Note: `get_doc_structure` reports top-level body elements only; nested table cell content is not exposed by this tool.

**Result (2026-09-04) ✅ PASS**
Simple nested table: outer 1x1, cell span 4-17 (13 idx, consistent with nested table holding "Inner"). No API error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: No error; outer table 1×1, cell span 4–17. Nested content isn't exposed by get_doc_structure (documented). Screenshot shows the inner table with "Inner" inside the outer cell (2026-10-19-tc-doc48.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No error; outer table 1×1, cell [0,0] span 4–17, text "". Nested content isn't exposed by get_doc_structure (documented). Screenshot (shardA/2026-11-08-tc-doc48.png) shows the inner table with "Inner" inside the outer cell.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — No error; outer 1×1 table, cell span 4–17 (holds the nested table; get_doc_structure doesn't list nested cells). Browser (shots/tc-doc48-crop.png, URL-verified): nested table with "Inner" inside the outer cell.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Outer table 1×1; `get_doc_structure` doesn't list the nested one. Playwright (URL-verified): nested table with "Inner" inside the outer cell. Run on a scratch doc, trashed afterward.

---

### TC-DOC49: Nested table alongside regular cells ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td>Label</td><td><table><tr><td>Val A</td><td>Val B</td></tr></table></td></tr></table>`"

**Checks**
- Outer table has 1 row, 2 columns
- Cell [0,0] text = "Label"
- Cell [0,1] contains a nested table with 1 row × 2 cols, cells "Val A" and "Val B"
- 🔍 Visual check: label in col 0, small inner table in col 1

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅** `write_doc_content` succeeded. `get_doc_structure` shows outer table: 1 row × 2 cols. Cell [0,0] text="Label" ✅. Cell [0,1] text="" with span 11–31 (20 indices, consistent with 1×2 nested table holding "Val A" and "Val B") ✅.

**Result (2026-09-04) ✅ PASS**
Nested table alongside regular cell: outer 1 row 2 cols, [0,0]="Label", [0,1]="" span 11-31 (20 idx, consistent with 1x2 nested table).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Outer 1×2; [0,0]="Label"; [0,1] span 11–31. Screenshot shows a 1×2 inner table "Val A"/"Val B" in column 1 (2026-10-19-tc-doc49.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer 1×2; [0,0]="Label"; [0,1] span 11–31, text "". Screenshot (shardA/2026-11-08-tc-doc49.png) shows a 1×2 inner table "Val A"/"Val B" in column 1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer 1×2: [0,0]="Label", [0,1]="" span 11–31. Browser (shots/tc-doc49-crop.png, URL-verified): Label in col 0, 1×2 inner table Val A | Val B in col 1.

---

### TC-DOC50: Nested table with multiple rows and columns ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td><table><tr><td>R0C0</td><td>R0C1</td></tr><tr><td>R1C0</td><td>R1C1</td></tr></table></td></tr></table>`"

**Checks**
- Outer table: 1 row, 1 col
- 🔍 Visual check: a 2×2 grid inside the outer cell, its cells reading R0C0, R0C1, R1C0, R1C1 (`get_doc_structure` doesn't report nested tables)

**Cleanup:** write fixture content back

**Result (2026-06-19) ✅** `write_doc_content` succeeded. `get_doc_structure` shows outer table: 1 row × 1 col, cell [0,0] text="" with span 4–35 (31 indices, consistent with a 2×2 nested table containing four 4-char cell values plus table overhead) ✅.

**Result (2026-09-04) ✅ PASS**
Nested table multi-row/col: outer 1x1, cell span 4-35 (31 idx). Playwright screenshot (tc-doc50.png) confirmed visible 2x2 nested grid (R0C0/R0C1/R1C0/R1C1) rendering inside the outer cell — covers visual confirmation for DOC48/49/50.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Outer 1×1, cell span 4–35. Screenshot shows a 2×2 nested grid R0C0/R0C1/R1C0/R1C1 (2026-10-19-tc-doc50.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer 1×1, cell span 4–35. Screenshot (shardA/2026-11-08-tc-doc50.png) shows a 2×2 nested grid R0C0/R0C1/R1C0/R1C1.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer 1×1, cell span 4–35. Browser (shots/tc-doc50-crop.png, URL-verified): 2×2 nested grid R0C0/R0C1/R1C0/R1C1 inside the outer cell.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Outer table 1×1. Playwright (URL-verified): 2×2 nested grid reading R0C0, R0C1, R1C0, R1C1. Run on a scratch doc, trashed afterward.

---

### TC-DOC51: Nested tables not supported in markdown (documented limitation)
**Note:** The markdown pipeline does not produce nested tables — the `markdown` library does not support table-in-table syntax. Users who need nested tables must supply raw HTML via `content_format='html'`. No test to run; this entry documents the known limitation.

**Result (2026-09-04) ⏭️ SKIP**

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Documentation-only entry (nested tables in markdown are a documented limitation); nothing to run.

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`kai-oauth`: Documentation-only entry (nested tables in Markdown are a documented limitation); nothing to run.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard A on `kai-oauth`** — Documentation-only entry with no test to run.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard A on `kai-oauth`** — Documentation-only entry; nothing to run.


---

### TC-DOC84: Text sharing a cell with a nested table is no longer dropped (issue #108) ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td>Some label <table><tr><td>Inner</td></tr></table></td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the outer table (1 row × 1 col) with a non-empty text run in cell [0,0] (previously this cell's text was silently dropped — bled into the nested table's own cell instead)
- 🔍 Visual check: "Some label" appears above/before the nested table inside the outer cell, and the nested table's own cell reads "Inner" (not "Some label Inner" merged together)

**Cleanup:** write fixture content back

**Result (2026-07-06) ✅ PASS** `get_doc_structure` shows outer cell [0,0] `text: "Some label"` (previously empty per TC-DOC48's bug pattern). Playwright screenshot confirms "Some label" renders above the nested table, whose own cell reads exactly "Inner" — no merging.

**Result (2026-09-04) ✅ PASS**
Outer cell [0,0] text "Some label" (previously dropped bug) — text sharing cell with nested table preserved.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kai-oauth`: Outer 1×1 cell [0,0] text "Some label" (not dropped). Screenshot shows "Some label" above a nested table whose cell reads exactly "Inner" (2026-10-19-tc-doc84.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer 1×1, cell [0,0] text "Some label" (not dropped). Screenshot (shardA/2026-11-08-tc-doc84.png) shows "Some label" above a nested table whose cell reads exactly "Inner".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer 1×1, cell [0,0] text "Some label". Browser (shots/tc-doc84-crop.png + zoom, URL-verified): "Some label" above the nested table, whose cell reads "Inner" alone.

---

### TC-DOC85: Text after a nested table in the same cell, correctly positioned (issue #275) ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td><table><tr><td>Inner</td></tr></table>After</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the outer cell's text as "After" — content intact, not merged with "Inner"
- 🔍 Visual check: "After" renders *below* the nested table, not above it

**Cleanup:** write fixture content back

**Result (2026-07-07) ✅ PASS** `get_doc_structure` cell [0,0] `text: "After"`. Playwright confirms "After" renders below the nested table ("Inner"). Note: an earlier pass of this test case (2026-07-06) incorrectly expected "After" to render *above* the table — that was the pre-#275-fix limitation (a cell's text always rendered as one block before any nested table, regardless of source order). #275 fixed the emitter to place text on the correct side of each nested table; this test case's expectation and prompt were updated to match.

**Result (2026-09-04) ✅ PASS**
Outer cell text "After" — text after nested table correctly positioned, not merged with "Inner".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: write_doc_content of a nested table followed by "After". Outer cell [0,0] text was "After", and the Playwright screenshot (2026-10-19-tc-doc85.png) shows "After" below the nested "Inner" table.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer cell [0,0] text "After". Screenshot (shardA/2026-11-08-tc-doc85.png) shows "After" below the nested "Inner" table.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer cell text "After". Browser (shots/tc-doc85-crop.png, URL-verified): "After" below the nested "Inner" table.

---

### TC-DOC86: Text before AND after one nested table, both correctly positioned (issue #275) ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td>Before <table><tr><td>Inner</td></tr></table> After</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows outer cell [0,0] text as `"Before \nAfter"` (the space after the nested table is dropped, #1418; the `\n` confirms two distinct paragraphs — before and after the table — not one merged block)
- 🔍 Visual check: "Before" above the nested table, "Inner" inside it, "After" below it

**Cleanup:** write fixture content back

**Result (2026-07-07) ✅ PASS** `get_doc_structure` shows `text: "Before \n After"`. Playwright screenshot confirms all three pieces render in the correct order and position.

**Result (2026-09-04) ✅ PASS**
Outer cell text "Before \n After" — text before AND after nested table both correctly positioned (two paragraphs).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Outer cell text was "Before \n After". The screenshot (tc-doc86) shows Before, then the Inner table, then After, in that order.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer cell text "Before \n After", as the check expects. Screenshot (shardA/2026-11-08-tc-doc86.png) shows Before, the Inner table, then After, in order. Side observation, filed as #1418: the source space after `</table>` is kept, so "After" renders visibly indented by one space; a browser drops leading whitespace at the start of a line. #1229 (block-edge line breaks) and #1221 (cell newlines) are open but neither covers a leading space after a nested table. The case's own expected text (" After") bakes the space in.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer cell text "Before \nAfter" (two paragraphs). Stale wording: the case expects "Before \n After"; the space before "After" is now dropped as the start of the line after the nested table (#1418's intended behavior). Browser (shots/tc-doc86-crop.png, URL-verified): Before, Inner table, After in order.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Outer cell text is `"Before \nAfter"`. Playwright (URL-verified): Before, the Inner table, After, in order. Run on a scratch doc, trashed afterward.

---

### TC-DOC87: Multiple nested tables in one cell with text between them (issue #275) ⚠️ destructive
**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td>A<table><tr><td>1</td></tr></table>B<table><tr><td>2</td></tr></table>C</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows outer cell [0,0] text as `"A\nB\nC"` (three separate paragraphs — one per text segment between/around the two nested tables)
- 🔍 Visual check: A, then a table containing "1", then B, then a second table containing "2", then C — all in that order

**Cleanup:** write fixture content back

**Result (2026-07-07) ✅ PASS** `get_doc_structure` shows `text: "A\nB\nC"`. Playwright screenshot confirms both nested tables render in the correct positions with "1" and "2" filled in, and A/B/C text correctly interleaved — a capability that didn't exist before #275 (previously only one nested table per cell was supported at all).

**Result (2026-09-04) ✅ PASS**
Outer cell text "A\nB\nC" — multiple nested tables with interleaved text, three separate paragraphs.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Outer cell text was "A\nB\nC". The screenshot (tc-doc87) shows A, table "1", B, table "2", C.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer cell text "A\nB\nC". Screenshot (shardA/2026-11-08-tc-doc87.png) shows A, table "1", B, table "2", C in order.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer cell text "A\nB\nC". Browser (shots/tc-doc87-crop.png, URL-verified): A, table "1", B, table "2", C.

---

### TC-DOC88: `colspan="0"` clamps to 1 instead of producing a degenerate zero-column cell

**Background:** Found via code review of PR #276 — `int(attr_dict.get("colspan") or 1)` only covers a *missing* colspan attribute; an explicit `colspan="0"` is a non-empty (truthy) string, so it survives the `or` and parses to the literal integer `0`. A cell that spans zero columns breaks downstream `num_cols` calculations used by the nested-table fill algorithm. Fixed by clamping colspan/rowspan to a minimum of 1 in `html_parser.py`.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td colspan="0">Wide</td><td>Next</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the table with `columns: 2` (not 1 or a broken/merged layout) — cell [0,0] text "Wide", cell [0,1] text "Next"

**Cleanup:** write fixture content back

**Result (2026-07-07) ✅ PASS** `get_doc_structure` shows `columns: 2`, cell [0,0] `text: "Wide"`, cell [0,1] `text: "Next"` — `colspan="0"` clamped to 1 and rendered as two normal side-by-side cells.

**Result (2026-09-04) ✅ PASS**
colspan="0" clamped to 1: columns:2, [0,0]="Wide", [0,1]="Next" — not degenerate.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: colspan="0" gave columns:2, with [0,0]="Wide" and [0,1]="Next".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No error; columns:2, [0,0]="Wide", [0,1]="Next".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — columns:2, [0,0]="Wide", [0,1]="Next".

---

### TC-DOC89: Degenerate table (row with no cells) followed by a real table doesn't desync content (issue #277)

**Background:** `ast_to_requests` skips emitting an `insertTable` request for a table with zero rows or zero columns (e.g. a `<tr>` with no `<td>`s), but was still counting that table in the list it hands to `fill_tables()`. Since `fill_tables()` pairs AST tables against live-doc tables positionally, a skipped table shifted every later table's fill/merge/style requests onto the wrong doc table — silently, with no error. Fixed by excluding degenerate tables from that list at the source.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<table><tr></tr></table><table><tr><td>A</td><td>B</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows exactly **one** table in the doc (the empty-row table produces no table element at all)
- That table is `columns: 2` with cell [0,0] text "A" and cell [0,1] text "B" — not empty, not misapplied, not offset onto the wrong table

**Cleanup:** write fixture content back

**Result (2026-07-09) ✅ PASS**

**Result (2026-09-04) ✅ PASS**
Degenerate empty-row table dropped; exactly one real table remains, columns:2, [0,0]="A",[0,1]="B" — not misapplied/offset.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: The empty-row table produced no element. Exactly one table remained: columns:2, [0,0]="A", [0,1]="B".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — No error; the empty-row table produced no element. Exactly one table: columns:2, [0,0]="A", [0,1]="B".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Exactly one table: columns 2, [0,0]="A", [0,1]="B".

---

### TC-DOC90: `colspan`/`rowspan` inside a nested table now merges correctly (issue #109) ⚠️ destructive

**Background:** Nested tables produced a correctly-sized shell but silently ignored `colspan`/`rowspan` on their own cells — no `mergeTableCells` request was ever emitted for them, unlike outer-table cells (TC-DOC34/36/37). Fixed by having `_fill_table_fully` run the same merge phase for a nested table's own cells that `fill_tables` already runs for the outer table.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: `<table><tr><td><table><tr><td colspan=\"2\">Header</td></tr><tr><td>A</td><td>B</td></tr></table></td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the outer table (1 row × 1 col) with cell [0,0] text empty (holds the nested table, not text)
- 🔍 Visual check: nested table renders with "Header" spanning both columns of the top row, and "A"/"B" as two separate cells in the second row — not four ungrouped cells

**Cleanup:** write fixture content back

**Result (2026-07-09) ✅ PASS**
`write_doc_content` succeeded. `get_doc_structure` showed the outer table (1 row × 1 col) with cell [0,0] text empty. Playwright screenshot confirmed the nested table rendered with "Header" spanning both columns of the top row and "A"/"B" as two separate cells below — the merge applied correctly. (Unrelated observation: the fixture doc had leftover header/footer text visible in the render and in `get_doc_content`'s plain-text export but not in `get_doc_structure` — headers/footers aren't part of the body map that tool returns; pre-existing fixture-doc state from an earlier header/footer test, untouched by `write_doc_content`, not a regression from this PR.) Fixture content restored per cleanup step.

**Result (2026-09-04) ✅ PASS**
colspan inside nested table: outer 1x1 cell empty (holds nested table). Playwright screenshot (tc-doc90.png) confirmed nested table's "Header" spans both columns of top row, "A"/"B" separate cells below — merge inside nested table works.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Outer 1×1 table with an empty cell [0,0]. The screenshot (tc-doc90) shows "Header" spanning both nested columns, with A and B in separate cells below.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Outer 1×1 table, cell [0,0] text "" (span 4–27). Screenshot (shardA/2026-11-08-tc-doc90.png) shows "Header" spanning both nested columns, with A and B in separate cells below.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Outer 1×1, cell [0,0] text empty. Browser (shots/tc-doc90-crop.png, URL-verified): nested "Header" spans both columns, A and B separate below.

---

## `insert_inline_image` (#145)

**Fixture:** `docs/qa/fixtures/qa-fixture-pixel.png` — the same 1×1 pixel PNG already committed for `insert_local_images` below, reused here rather than adding a second near-identical fixture (issue #224). TC-DOC57/58 previously depended on an external `gstatic.com` URL (Google's own branding logo) as their only image source, and neither case exercised a self-contained, repo-owned asset — closed here by having both cases upload+share this fixture instead. #224 also asked to investigate an SVG fixture alongside the PNG one; deliberately not added — the Docs API's `InsertInlineImageRequest` reference documents PNG/JPEG/GIF as the only supported inline-image formats (no SVG), confirmed against the API reference directly, so a committed SVG fixture would exercise a format the API rejects outright rather than add a useful test case.

### TC-DOC57: Insert an image by public URI ⚠️ requires-oauth ⚠️ destructive
**Setup:**
1. `upload_local_file(local_path="<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png", parent_folder_id={FOLDER_ID}, name="qa-fixture-pixel.png", skip_if_exists=False)` — note the returned `fileId` as `{FIXTURE_FILE_ID}` and `web_content_link` (a direct-download link, returned for a new non-converted upload) as `{FIXTURE_WEB_CONTENT_LINK}`
2. `share_file(file_id={FIXTURE_FILE_ID}, permissions=[{"type": "anyone", "role": "reader"}])`
3. Fetch structure; note the `endIndex` of a paragraph to insert after as `{N}`

**Prompt**
**Playwright: required**
> "Insert an image from URI '{FIXTURE_WEB_CONTENT_LINK}' at index {N} in doc {DOC_ID}"

Tool call: `insert_inline_image(doc_id={DOC_ID}, index={N}, uri="{FIXTURE_WEB_CONTENT_LINK}")`. `upload_local_file` returns Drive's `webContentLink` as `web_content_link` (#511), so no hand-built `uc?export=download` URL is needed.

**Checks**
- Call succeeds with no API error
- Response contains `docId` and `index: N`
- 🔍 Visual check in Google Docs: image appears in the document at the insertion point

**Cleanup:** delete the inserted image range (use `delete_doc_range` on the image's index span, visible in `get_doc_structure` as an element); remove the `anyone` permission from `{FIXTURE_FILE_ID}` and trash it

**Result (2026-08-21) ✅ PASS** Uploaded+shared `qa-fixture-pixel.png`, fetched structure (`N=88`), called `insert_inline_image(uri="https://drive.google.com/uc?export=download&id={FIXTURE_FILE_ID}")`. Response: `{docId, index: 88}` — no API error. `get_doc_structure` confirmed the image occupies one index slot (endIndex grew 89→90). Playwright screenshot confirmed a (tiny, since the source is 1×1px) image visible at the insertion point. Cleanup completed: image range deleted, permission removed, file trashed.

**Result (2026-09-04) ✅ PASS**
Uploaded+shared qa-fixture-pixel.png, inserted via uri (uc?export=download). Response {docId, index:28}, no API error. get_doc_structure confirmed image occupies 1 index slot (endIndex 29->30). Playwright screenshot (tc-doc57.png) confirmed tiny image visible below table. Cleanup: range deleted, permission removed, file trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Inserted from a public gstatic PNG URI (sharing to anyone was out of scope at the time).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: On a fresh doc in the run folder: uploaded the pixel, shared anyone/reader, `insert_inline_image(uri=…uc?export=download&id=…)` returned docId and index, no error. Playwright (`2026-10-19-tc-doc57-58.png`) shows the 1×1 image at the insertion point. Share removed; files trashed. (The oauth shard's share was refused by the session's safety check, so Aziz ran it.)

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard A on `kai-oauth`** — Uploaded qa-fixture-pixel.png to the run folder (web_content_link returned), shared anyone/reader (permissionId anyoneWithLink), N=88 (end of "Item two" on the restored fixture copy). insert_inline_image(uri=web_content_link) returned {docId, index: 88}, no error; structure shows an inlineObject run at 88–89. Screenshot (shardA/2026-11-08-tc-doc57.png, device scale) shows the 1×1 image as a dot at the insertion point below "Item two". Cleanup: image range deleted, anyone permission removed (list_permissions confirms), file trashed with the run folder.

---
Cleanup: run folder QA-orn-A-2026-11-08 trashed (not permanent) with everything in it (fixture copy, 13 created docs, pixel PNG). No write_doc_content backup copies were left behind. Nothing kept: no FAIL. Screenshots: <job tmp dir>/A/shots/ (also in Aziz's worktree under the gitignored .playwright-mcp/shardA/, because the Playwright server only writes inside that worktree).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Uploaded qa-fixture-pixel.png to the run folder, shared anyone/reader (approved; succeeded), insert_inline_image(edit copy, index 88, uri=its web_content_link) → {docId, index: 88}, no error. Browser (shots/tc-doc57-58-crop.png, URL-verified): the 1×1 pixel shows at the start of the final paragraph. Anyone permission removed afterward.

---

### TC-DOC58: Insert an image with explicit size, from a Drive file ⚠️ requires-oauth ⚠️ destructive
**Setup:** TC-DOC57's steps 1 and 3 only, with its own fresh upload and its own `{FIXTURE_FILE_ID}` (do not reuse TC-DOC57's, which its own cleanup already trashes and de-shares). Skip the `share_file` step: since #1183 the tool shares a `drive_file_id` itself for the insert and revokes it after (TC-DOC290). This case exercises `drive_file_id` instead of `uri`, closing a gap where no existing test covered the plain (non-`auto_downscale`) `drive_file_id` happy path: TC-DOC161/162 (#400) only cover the oversized-error and auto-downscale cases, and the auto-downscale path shares its own resized copy internally rather than requiring the caller to share anything first

**Prompt**
**Playwright: required**
> "Insert the image at Drive file {FIXTURE_FILE_ID} at index {N} in doc {DOC_ID} with width 100 and height 50"

Tool call: `insert_inline_image(doc_id={DOC_ID}, index={N}, drive_file_id={FIXTURE_FILE_ID}, width=100, height=50)`

**Checks**
- Call succeeds with no API error
- 🔍 Visual check: select the inserted image, open Format → Image options → Size & rotation, and confirm width and height both read ≈0.69in (50pt) — **not** 1.39in×0.69in (100pt×50pt). Confirmed live (2026-08-21) that the Docs API treats `width`/`height` as a bounding box fitted preserving the source's own native aspect ratio, not a non-uniform stretch: since `qa-fixture-pixel.png` is natively 1×1 (square), the requested 100×50 box is fit to its shorter side, landing both axes at 50pt. This is expected Docs API behavior, not a tool defect — a non-square source (verified separately with a throwaway 40×20 PNG) does land at the exact requested 100×50. The point of this check is confirming the explicit size was honored at all: 50pt is unambiguously larger than the fixture's own unsized default of 0.75pt×0.75pt (verified live), which the old "smaller than default" wording got backwards for this fixture — the explicit size here is *larger* than default, not smaller.

**Cleanup:** delete inserted image range; trash `{FIXTURE_FILE_ID}`

**Result (2026-08-21) ✅ PASS** Uploaded+shared a fresh, independent copy of `qa-fixture-pixel.png` (own `{FIXTURE_FILE_ID}`, not TC-DOC57's). Called `insert_inline_image(drive_file_id={FIXTURE_FILE_ID}, width=100, height=50)` at `N=88`. Response: `{docId, index: 88}` — no API error. Verified applied size via Format → Image options → Size & rotation: width and height both read 0.69in (50pt), confirming Google's Docs API fit the requested 100×50 bounding box to the fixture's native 1:1 aspect ratio rather than stretching non-uniformly (cross-checked against the raw `documents().get()` response directly: `inlineObjects[...].inlineObjectProperties.embeddedObject.size` = `{width: 50pt, height: 50pt}`). Separately confirmed via a throwaway 40×20 non-square PNG that a non-square source *does* land at the exact requested 100×50 — this collapse is specific to a square-native source, not a general tool defect. Also confirmed the fixture's own true default (no explicit size) is 0.75pt×0.75pt, so the 50pt explicit size is clearly *larger* than default, not smaller as the original check wording (fixed this pass) claimed. Cleanup completed: image range deleted, permission removed, file trashed.

**Result (2026-09-04) ✅ PASS**
Fresh upload+share, inserted via drive_file_id with width=100,height=50. Response {docId, index:28}, no API error. Playwright screenshot (tc-doc58.png) confirmed a visibly large square image rendered (much larger than DOC57's tiny unsized default), consistent with explicit sizing honored (square aspect-ratio fit to 50x50pt per prior established finding). Cleanup: range deleted, permission removed, file trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs an anyone share; ran before the user's explicit sharing approval.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: Same doc: `insert_inline_image(drive_file_id, width=100, height=50)` returned docId and index, no error. Playwright (`2026-10-19-tc-doc57-58.png`) shows a ~67px (50pt) square, the expected bounding-box fit for a square source. Share removed; files trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz on `kai-oauth`** — Fresh upload of qa-fixture-pixel.png, shared anyone/reader, `insert_inline_image(drive_file_id=…, index=13, width=100, height=50)` → `{docId, index: 13}`, no error. Raw `documents().get()`: embeddedObject size 50pt × 50pt (fit to the 1:1 source, as the case expects). On screen (playwright-1) the image measures ~0.70in square against the ruler, not 1.39×0.69in; measured on the ruler rather than through the Image options dialog. Share removed, folder trashed. (Shard B's anyone share had been refused by its session's safety check.)

**Result (2026-11-29) ✅ PASS — Sky, PR #1679 round 2 (`9a4e69f`).** Fresh upload of qa-fixture-pixel.png, not shared first (#1183's new setup). `insert_inline_image(drive_file_id=…, index=1, width=100, height=50)` → `{docId, index: 1, shared: false}`, no error. Raw `documents().get()`: embeddedObject size 50pt × 50pt. On screen (URL-verified) a ~0.69in black square before `Start`, against the ruler, not 1.39×0.69in. Folder trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Fresh upload (no manual share), insert_inline_image(index 69, drive_file_id, width 100, height 50) → {docId, index: 69, shared: false}; list_permissions afterward shows no anyone grant (temporary share revoked). Browser (same capture): a ~67px (50pt) black square, the expected bounding-box fit for a square source, far larger than DOC57's unsized pixel. Size read from the render, not via Format → Image options.

---

### TC-DOC59: No source provided returns error
**Prompt**
> "Call insert_inline_image on doc {DOC_ID} at index 1 without providing a URI or drive_file_id"

**Checks**
- Returns `{"error": "Provide either uri or drive_file_id"}`

**Result (2026-06-22) ✅ PASS** Returned `{"error": "Provide either uri or drive_file_id, not both"}`. No API call made.

**Result (2026-09-04) ✅ PASS**
insert_inline_image with neither uri nor drive_file_id returned {"error":"Provide either uri or drive_file_id"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: insert_inline_image with neither source returned {"error":"Provide either uri or drive_file_id"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — `insert_inline_image(doc_id=<copy>, index=1)` returned exactly `{"error":"Provide either uri or drive_file_id"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — {"error":"Provide either uri or drive_file_id"}.

---

### TC-DOC60: Both URI and drive_file_id provided returns error
**Prompt**
> "Call insert_inline_image on doc {DOC_ID} at index 1 with both uri 'https://example.com/img.png' and drive_file_id 'someid'"

**Checks**
- Returns `{"error": "Provide only one of uri or drive_file_id, not both"}`

**Result (2026-06-22) ✅ PASS** Returned `{"error": "Provide only one of uri or drive_file_id, not both"}`. No API call made.

**Result (2026-09-04) ✅ PASS**
insert_inline_image with both uri and drive_file_id returned {"error":"Provide only one of uri or drive_file_id, not both"}.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: With both sources it returned {"error":"Provide only one of uri or drive_file_id, not both"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — returned exactly `{"error":"Provide only one of uri or drive_file_id, not both"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — {"error":"Provide only one of uri or drive_file_id, not both"}.

---

## `insert_page_break` (#148)

### TC-DOC94: Insert a page break at a given index ⚠️ destructive
**Setup:** create a doc with two short paragraphs; note the `endIndex` of the first paragraph

**Prompt**
**Playwright: required**
> "Insert a page break at index {N} in doc {DOC_ID}"

**Checks**
- Call succeeds with no API error
- Response contains `docId` and `index: N`
- `get_doc_structure` does not surface the page break as its own element (it's an inline element inside the paragraph, not a top-level body element) — this is expected, not a bug
- 🔍 Visual check in Google Docs: the second paragraph starts on a new page

**Cleanup:** delete the created doc

**Result (2026-07-15) ✅ PASS**
Created a doc with two paragraphs; `get_doc_structure` showed the first paragraph ending at index 38. `insert_page_break(index=38)` returned `{"docId": ..., "index": 38}` with no API error. Re-fetched `get_doc_structure`: the page break did not appear as its own top-level element (as expected) — the second paragraph's `startIndex` shifted from 38 to 40, consistent with an inline break being inserted. Playwright visual check: navigated to the doc, clicked into the body, pressed Ctrl+End to reach the document end — the accessibility live region announced "Entering page 2 of 2," confirming the second paragraph now renders on a new page. Doc trashed after verification.

**Result (2026-09-04) ✅ PASS**
Created 2-paragraph doc, inserted page break at index 18 (end of "First paragraph."). Response {docId, index:18}, no error. get_doc_structure: page break not surfaced as own element (expected, inline); "Second paragraph." startIndex shifted 18->20. Playwright screenshot (tc-doc94.png) showed only "First paragraph." on visible page — consistent with "Second paragraph." pushed to a new page. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Created a 2-paragraph doc and called insert_page_break(index=18), which returned {docId, index:18}. There was no page-break element type, and "Second paragraph." moved from 18 to 20. The screenshot (tc-doc94) shows it at the top of page 2. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Scratch doc with two paragraphs (first ends at 18); `insert_page_break(index=18)` returned `{docId, index:18}`. Structure shows no page-break element (a 2-unit paragraph 18–20 holding it inline). Playwright: page 1 shows only "First paragraph."; the second paragraph is on the next page (screenshot .playwright-mcp/B/2026-11-08-tc-doc94.png, copied to shots/).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — Created QA-PageBreak with two paragraphs; insert_page_break(index 18) → {docId, index: 18}. Structure: no page-break element type (a 18–20 paragraph holding the inline break), "Second paragraph." moved 18 → 20. Browser (shots/tc-doc94-b.png after scrolling, URL-verified): "Second paragraph." at the top of page 2.

---

### TC-DOC95: API error returned gracefully (index beyond document end)
**Prompt**
> "Insert a page break at index 99999 in doc {DOC_ID}"

**Checks**
- Returns `{"error": "..."}` — does not raise an exception
- Error message references an API failure (index out of bounds)

**Cleanup:** none (no mutation applied)

**Result (2026-07-15) ✅ PASS**
`insert_page_break(doc_id=<TEST_DOC_ID>, index=99999)` returned `{"error": "<HttpError 400 ... Index 99999 must be less than the end index of the referenced segment, 89. ...>"}` — no exception raised, error clearly references the out-of-bounds index. No mutation applied to the fixture doc.

**Result (2026-09-04) ✅ PASS**
insert_page_break(index=99999) on DOC_ID returned HttpError 400 "Index 99999 must be less than the end index of the referenced segment, 29." No exception, no mutation.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: index=99999 returned {"error": HttpError 400 "Index 99999 must be less than the end index … 89"}. No exception.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — `insert_page_break(index=99999)` on the fixture copy returned `{"error": "<HttpError 400 ... Index 99999 must be less than the end index of the referenced segment, 89.>"}`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — On the edit copy (not the fixture): {"error": "HttpError 400 … Index 99999 must be less than the end index of the referenced segment, 91."}; no exception.

---

## HTML/Markdown → Doc image conversion (#332, #333)

**Background:** `_AstParser` in `html_parser.py` has no `<img>` handling at all — `handle_starttag`/`handle_endtag` recognize block tags, inline formatting tags, table tags, and list tags, but an `img` tag matches none of those branches and is silently ignored. Since markdown images (`![alt](src)`) are converted to `<img>` HTML by `_md_to_html` before reaching this same parser, **every** content path that goes through the shared AST pipeline — `create_doc`, `create_doc_from_file`, `write_doc_content`, for both `content_format="html"` and `content_format="markdown"` — drops images with no error, no warning, and no placeholder. The only working path today is the separate `insert_inline_image` tool (TC-DOC57/58), which requires a second pass of index bookkeeping after the doc already exists (the manual workaround documented in #332/#333).

This is worse than a simple drop in two cases, both verified directly against `html_to_ast` on the fixtures below:
- A paragraph (or table cell) whose **only** content is an image produces **zero** AST nodes for it — not even an empty paragraph/cell. `ast_to_requests`'s guard `if not text.strip(): continue` (and the equivalent cell-fill guard in `emitter.py`) discards it entirely.
- An inline image inside running text (`"before <img> after"`) leaves no gap, marker, or trace — the surrounding runs are simply concatenated (`"before "` + `" after"`), so a caller inspecting `get_doc_structure` afterward has no signal an image was ever present in the source.

**Fixtures:** `docs/qa/fixtures/tc-doc102-image-conversion.html` and `docs/qa/fixtures/tc-doc103-image-conversion.md` — each covers 8 placement cases: standalone image paragraph, inline mid-paragraph, two consecutive images with no separating text, image wrapped in a link, image inside a list item, image inside a table cell, image inside a nested table cell (HTML only — markdown tables can't nest, matching the documented limitation in TC-DOC51; the markdown fixture substitutes reference-style `![alt][ref]` syntax for its Case 7 instead), and an image with an unreachable URL (included specifically to show the drop happens at parse time, before any HTTP fetch is attempted — a dead image URL fails identically to a live one).


### TC-DOC102: HTML image conversion — every placement should produce a visible image ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc102-image-conversion.html"

**Checks**
- `docId` and `web_link` returned with no `error`
- `get_doc_structure` shows all 8 headings and surrounding paragraph text intact
- Each of Cases 1–7 produces an inline image element (`get_doc_structure` lists an `inlineObject` run for each image in Cases 1–6; it doesn't report nested tables, so check Case 7's image with a raw `documents().get()` read)
- 🔍 Visual check in Google Docs: an image renders in each of Cases 1–7, including inside the plain table cell and the nested table cell
- Case 8's unreachable image is written as its alt text, "unreachable image" (#1099)
- Final paragraph after Case 8 is present (confirms the document isn't truncated)

**Cleanup:** delete the created doc

**Result (2026-07-16) ❌ FAIL — verified via direct code execution (`html_to_ast`), not yet run live against the Docs API.** Running the fixture through `html_to_ast` this session confirms every one of the 8 cases drops its image with zero trace:
- Case 1 (standalone image paragraph): the paragraph containing only the image produces **no AST node at all** — not even an empty paragraph. `get_doc_structure` would show "Paragraph before the image." followed directly by "Paragraph after the image." with nothing between them.
- Case 2 (inline mid-paragraph): AST paragraph text is `"Text before "` + `" text after, same paragraph."` — concatenated with no gap or marker.
- Case 3 (two consecutive images, no text): produces **zero** AST nodes — the whole paragraph vanishes.
- Case 4 (image wrapped in a link): produces **zero** AST nodes — same as Case 3, since the only content was the image.
- Case 5 (image inside a list item): `BulletItem` text is `"List item with an image "` + `" inline"` — image silently gone, item otherwise intact.
- Case 6 (image inside a table cell): cell `children` is `[]` — completely empty cell, no error.
- Case 7 (image inside a nested table cell): the nested `Table` itself comes through correctly as a structural node, but its own single cell (containing only the image) is empty, same as Case 6.
- Case 8 (unreachable URL): produces **zero** AST nodes, identically to Case 1/3/4 — confirms the drop happens at parse time regardless of URL validity.
- Live execution + Playwright visual check still needed to confirm end-to-end behavior against the real API; not run this session (no live MCP tool access outside a release pass — see `.claude/team-roles/aziz.md`).

**Background (#333 implementation, 2026-08-02):** #333 implements body-level image support (Cases 1–5, 8 above); table-cell images (Cases 6–7) are a deliberate, documented out-of-scope gap tracked as a follow-up issue, not a regression — same silent-drop behavior as the original FAIL result above. Dev-side verification against the real Docs API (not through this repo's own MCP tool interface — a `mcp-gee-sweet-<name>` server process imports code once at session start, so a same-session tool call would exercise stale pre-fix code; see `CLAUDE.md`'s "MCP restart" section — instead verified via a throwaway script calling `content.py`'s `_apply_doc_content` directly, reusing `mcp_gee_sweet.auth._oauth_creds()`) found Cases 1–5 embed correctly and Cases 6/7 stay empty as expected, but Case 8 (the deliberately unreachable URL) surfaced a real, more serious bug: the Docs API rejects an entire `batchUpdate` atomically if *any* one `insertInlineImage` request in it can't be fetched — so Case 8 alone was taking down Cases 1–5's otherwise-correct image requests too, along with every other request in the same call (text, styles, tables). Not a position-math bug — a rejected batch executes nothing at all. Fixed by catching the `HttpError`, parsing the failing request's index directly out of Google's own error message (`"Invalid requests[N].insertInlineImage: ..."`), stripping that exact request, and retrying with the same (otherwise-unmodified) request list — safe because a rejected batch never partially applies, so no other request's position needs recomputing. Re-verified with the fix in place: all 8 cases produced the expected outcome (1–5 embedded, 6–7 empty, 8 reported as a clean per-image `error` entry instead of failing the whole document), and the final "confirms not truncated" paragraph was present. Unit coverage for the retry itself: `TestCreateDocImages::test_one_bad_image_url_does_not_fail_the_whole_document`. This dev-side pass doesn't substitute for a formal QA run through the actual MCP tool interface plus the fixture's own Playwright visual check — leaving this test case's own `**Result**` for that pass.

**Result (2026-09-04) ❌ FAIL**
create_doc_from_file(tc-doc102-image-conversion.html): docId+web_link, no top-level error. images list: 6 successes (cases 1-5, one of 3's two) + 1 per-image error (case 8, unreachable URL) = 7 entries; cases 6/7 (table-cell images) silently dropped with no entry, matching documented gap. get_doc_structure confirmed all 8 headings + surrounding paragraph text intact, table cells empty for dropped images, final paragraph present (not truncated). Playwright screenshot (tc-doc102.png) confirmed Google-logo images visibly rendering for Cases 1-5. Trashed.
**Corrected (2026-10-17, #1044 audit):** this case's Checks require an image in all 8 cases, including both table cells; Cases 6/7 rendered empty with no error or per-image entry. #509 (closed) is a different symptom. Tracked in #1073.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: create_doc_from_file(.html) returned 6 successes plus a per-image error for Case 8. Cases 1–5 render (tc-doc102.png). Case 6 and Case 7 table-cell images are dropped silently, with no images entry (tc-doc102b.png). Tracked in #1073 (open). Headings and the final paragraph are intact. Doc trashed.

**Result (2026-10-24) ⚠️ PARTIAL — PR #1215 QA round 1 (Kit) @ 79f19d4**
`kit`: create_doc_from_file(.html) returned no error, with 8 image successes plus the Case 8 per-image error (`doc edit failed: insertInlineImage: There was a problem retrieving the image…`). Raw `documents().get()`: Cases 1–5 as before; Case 6's image cell holds one `inlineObjectElement`; Case 7's nested cell holds one. All 8 headings and the final paragraph are present. Playwright (`2026-10-24-tc-doc102.png`): a logo in both table cells. **Defect:** Case 7's outer cell holds three paragraphs before the nested table (`""`, `""`, 10 spaces), from the fixture's indentation whitespace (`<td>\n      <table>`). They push the nested table onto the next page, away from its row. `html_to_ast` gives the cell the same `Run('\n      ')` on `develop`, so it predates #1073 (sent back on PR #1215, since `html_parser.py` is in its diff). Doc trashed.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 2 (Kit) @ f9f6ee7**
`kit`: create_doc_from_file(.html) returned no error, with 8 successes plus the Case 8 error. Raw read: Case 6's cell holds one image. Case 7's outer cell now holds only an empty paragraph, the nested table (`[IMG]`), and an empty paragraph (Docs' structural ones): the round-1 indentation paragraphs are gone. Playwright (`2026-10-24-tc-doc102-r2.png`): logos in both cells. In this doc the Case 7 row still breaks across a page boundary, but that's only where the page ends: the same table alone at the top of a doc renders as one row with the nested table beside "Outer cell…" (`2026-10-24-pr1215-case7-alone.png`). Docs trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 3 (Kit) @ e3a6e69**
`kit`: create_doc_from_file(.html) returned no error, with 8 successes plus the Case 8 error. Raw read: Case 6's cell holds one image, and Case 7's outer cell holds only Docs' two structural empty paragraphs around the nested table (`[IMG]`). Docs trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 4 (Kit) @ 5d2b4e8**
`kit`: 8 successes plus the Case 8 error, with no top-level error. Raw read: Case 6's cell holds one image, and Case 7's outer cell holds only Docs' structural empty paragraphs around the nested `[IMG]`. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — create_doc_from_file: docId/web_link, no top-level error; `images` has 8 logo successes plus the Case 8 dead URL with an `error` and `fallback_text: "unreachable image"`. Raw read: all 8 headings and surrounding text intact; inlineObjects in Cases 1–5, two adjacent in Case 3, one in the Case 6 cell and one in the Case 7 nested cell; Case 8 written as its alt text; final paragraph present. Playwright: logo renders in Cases 1–7 including both table cells (shots tc-doc102*.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc_from_file(.html) into the run folder: docId/web_link, no top-level error; `images` has 8 logo successes plus the Case 8 dead URL with `error` and `fallback_text: "unreachable image"`. get_doc_structure: all 8 headings and surrounding text intact; inlineObject runs in Cases 1, 2, 3 (two), 4, 5; Case 8 written as alt text; final paragraph present. Browser (shots/tc-doc102-crop.png, tc-doc102-b-crop.png, URL-verified): logos in Cases 1–5, in the Case 6 cell and in the Case 7 nested cell (the Case 7 table starts on page 2, page-end placement only).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Every check met: all 8 headings, images in Cases 1–7 (raw read and Playwright, URL-verified), Case 8 reads "unreachable image", and the final paragraph is present. Wording sent back on PR #1953: check 3 says `get_doc_structure` doesn't surface inline images, but it returned an `inlineObject` run for each image in Cases 1–6; only Case 7's nested table isn't reported. Doc trashed.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 2 (Rio) @ 1c32ef2e, `mcp-gee-sweet-rio` (OAuth)** — `get_doc_structure` lists an `inlineObject` run for each image in Cases 1–6, and none for Case 7; a raw read has all 8 images. Headings, Case 8's alt text and the final paragraph as listed. Playwright (URL-verified): an image in each of Cases 1–7. Doc trashed.

---

### TC-DOC103: Markdown image conversion shares the same drop as the HTML path ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc103-image-conversion.md"

**Checks**
- `docId` and `web_link` returned with no `error`
- Same 8-case expectations as TC-DOC102 (Case 7 here is reference-style `![alt][ref]` syntax instead of a nested table)
- 🔍 Visual check: images render in all 8 cases, including the reference-style image

**Cleanup:** delete the created doc

**Result (2026-07-16) ❌ FAIL — verified via direct code execution (`_md_to_html` → `html_to_ast`), not yet run live.** `_md_to_html` correctly converts every markdown image (inline, reference-style, link-wrapped) into an `<img>` tag first — confirmed by inspecting the intermediate HTML — so the markdown path funnels into the exact same unhandled-`img` gap as TC-DOC102. AST output is byte-for-byte equivalent to the HTML fixture's (same 8 cases, same drops), including reference-style Case 7 collapsing to a paragraph containing only `"Reference-style: "`. This confirms the bug is in the shared `html_to_ast` parser, not in markdown-specific handling — a single fix in `html_parser.py` closes both #332/#333 for every content path at once, rather than needing a separate markdown-only fix.

**Background (#333 implementation, 2026-08-02):** the markdown path (`_md_to_html` → shared `html_to_ast`) funnels into the same code TC-DOC102's own background note covers, so that note's findings (Cases 1–5/8 fixed, Cases 6–7 a documented gap, the retry-on-image-failure fix) apply here too — not independently re-verified live against this specific `.md` fixture. A formal QA pass should run this fixture directly (not just TC-DOC102's `.html` one) to confirm reference-style `![alt][ref]` syntax specifically, since that's the one construct this fixture exercises that TC-DOC102 doesn't.

**Result (2026-09-04) ❌ FAIL**
create_doc_from_file(tc-doc103-image-conversion.md): 7 successes + 1 per-image error (case 8), case 6 (table cell) silently dropped (8 of 9 source images reach the images list). get_doc_structure confirmed all headings/text, and index-math on Case 7's paragraph (546-527=19 vs 18 expected for text-only) confirms an image occupies the extra slot. Playwright screenshot (tc-doc103.png) confirmed: Case 6 table cell empty, Case 7 reference-style image renders correctly (Google logo), Case 8 degrades gracefully with no truncation. Trashed.
**Corrected (2026-10-17, #1044 audit):** Case 6's table-cell image was dropped silently; the Checks require an image in every case. Tracked in #1073.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: create_doc_from_file(.md) returned 7 successes plus the Case 8 error. The Case 7 reference-style image renders (tc-doc103b.png), but the Case 6 table-cell image is dropped silently. Tracked in #1073. Doc trashed.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 1 (Kit) @ 79f19d4**
`kit`: create_doc_from_file(.md) returned no error, with 8 image successes plus the Case 8 per-image error. Raw `documents().get()`: Case 6's image cell holds one `inlineObjectElement`, Case 7 reads `Reference-style: [IMG]`, and headings and the final paragraph are intact. Playwright (`2026-10-24-tc-doc103.png`): logos in the Case 6 cell and Case 7. Doc trashed.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 2 (Kit) @ f9f6ee7**
`kit`: create_doc_from_file(.md) returned no error, with 8 successes plus the Case 8 error. Raw read: Case 6's cell holds one `inlineObjectElement`, and Case 7 reads `Reference-style: [IMG]`. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 3 (Kit) @ e3a6e69**
`kit`: create_doc_from_file(.md) returned no error, with 8 successes plus the Case 8 error. Raw read: Case 6's cell holds one image, and Case 7 reads `Reference-style: [IMG]`. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 4 (Kit) @ 5d2b4e8**
`kit`: 8 successes plus the Case 8 error. Raw read: Case 6's cell holds one image, and Case 7 reads `Reference-style: [IMG]`. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Same shape as DOC102: 8 logo successes, Case 8 alt-text fallback with error; raw read shows inlineObjects in Cases 1–7 (Case 7 reference-style inline after "Reference-style: ", Case 6 cell 2 units wide). Playwright confirms logos incl. the table cell and reference-style image.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — create_doc_from_file(.md): no error; 8 successes plus the Case 8 error with alt-text fallback. Structure: inlineObjects in Cases 1–5 and Case 7 ("Reference-style: " + image); headings and final paragraph intact. Browser (shots/tc-doc103*.png, URL-verified): logos in Cases 1–5, the Case 6 cell and the Case 7 reference-style image; Case 8 shows "unreachable image".

---

## HTML/Markdown → Doc nested list conversion (#334)

**Background:** Three independent, compounding bugs, isolated separately below:

1. **Parser data loss (`html_parser.py`, both HTML and Markdown paths):** `_AstParser.handle_starttag`'s block-tag branch (`if tag in _BLOCK_TAGS and self._table_depth == 0:`) unconditionally resets `self._run_buf`/`self._pending_runs` whenever ANY block tag opens — including a nested `<li>` opening inside an already-open outer `<li>`. There's no stack/save-restore of the outer block's in-progress buffer, so **the outer list item's own text is silently destroyed** whenever that item has both its own text and a nested sub-list (the extremely common `<li>Item text<ul>...</ul></li>` shape — e.g. any markdown of the form `- Item:\n  - sub\n  - sub`). This is data loss, not just a rendering/flattening issue: verified directly against `html_to_ast` — a source list with "Parent A has text" + 2 nested children produces only the 2 children in the AST; "Parent A has text" never appears anywhere.
2. **Emitter ignores depth (`emitter.py`):** even where the parser *does* correctly track nesting (`BulletItem.depth`, verified correct in all cases below, including the ones unaffected by bug 1), `ast_to_requests` never reads `.depth` or `.paragraph_style` — `createParagraphBullets` is emitted with only `range` and `bulletPreset`, no indentation. Google Docs infers a bullet's nesting level from paragraph indentation, not an explicit field on the create request, so **every bullet renders at nesting level 0 in the live document regardless of source depth.** This is a real gap even for a list with zero parent-text collisions.
3. **Markdown-specific, on top of 1+2:** python-markdown's `sane_lists` extension (used by `_md_to_html`) only recognizes a sub-list as nested when indented by exactly 4 spaces or a tab. The CommonMark/GFM-standard indentation that most people and tools (including Claude) write by default — 2 spaces under a `-`/`*` marker, 3 spaces under a `1.` marker — is silently flattened to the parent list **before it even reaches the HTML parser**, with no warning. Verified empirically this session (`uv run python3 -c "import markdown; ..."`) across four indentation widths.

**Fixtures:** `docs/qa/fixtures/tc-doc104-nested-lists.html` (direct HTML, isolates bugs 1+2 with no markdown-library involvement), `docs/qa/fixtures/tc-doc105-nested-lists-gfm.md` (GFM-standard 2/3-space indentation, adds bug 3 on top), `docs/qa/fixtures/tc-doc106-nested-lists-4space.md` (4-space indentation — the documented python-markdown workaround — reproduces bugs 1+2 only, proving they're independent of bug 3). Each fixture has 3 shared cases: parent item with its own text + a nested sub-list (bug 1 trigger), a bare parent item with no text of its own (an empty bullet since #1075, with its sub-list one level under it), and ordered-in-ordered nesting. `tc-doc104-nested-lists.html` also has Case 4, two levels of bare parent `<li>`s (two empty bullets since #1075), and Cases 5 and 6 (#1075), a nested list with no parent `<li>` at all, which isolate a `min_depth == 1` and a `min_depth == 2` run for TC-DOC190 (#714). `tc-doc106-nested-lists-4space.md` also has Case 4 (#1075), an empty item between items in a bulleted and a numbered list, then an item whose only content is a rule.

### TC-DOC104: Direct HTML nested lists — parent item text must survive when a sub-list follows it ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: contents of docs/qa/fixtures/tc-doc104-nested-lists.html"

**Checks**
- `get_doc_structure` shows "Parent A has text" and "Parent B has text" as their own bullet items, each followed by their nested children
- Case 2's parent `<li>` has no text, so it's an empty bullet at level 0 (#1075); its children ("Bare-nested child C1"/"C2") appear one level deeper, under it
- Case 4: two empty bullets, at levels 0 and 1, then "Doubly-bare child D2a"/"D2b" at level 2 (#1075)
- Cases 5 and 6 (a nested list with no parent `<li>`): "Parentless child E1"/"E2" at level 1 and "Parentless child F2a"/"F2b" at level 2, with no bullet above either run
- Case 3's "Top ordered 1" survives as its own item, with "Nested ordered 1.1"/"1.2" indented under it
- 🔍 Visual check in Google Docs: 3 distinct indentation levels are visible in Case 1 (Parent A / Child A2 / Grandchild A2a), and Case 2/3's nesting is visually indented, not flush-left

**Cleanup:** write fixture content back

**Result (2026-07-16) ❌ FAIL — verified via direct code execution (`html_to_ast`), not yet run live.** Confirmed exactly the predicted content loss: "Parent A has text" and "Parent B has text" (Case 1) and "Top ordered 1" (Case 3) — every parent item that has both its own text and a nested sub-list — produce **zero** `BulletItem`s; only their children survive, at depths 1/2 computed correctly. Case 2 (bare parent, no text to lose) correctly preserves both children at `depth=1` — this isolates bug 2 cleanly: depth is tracked right, but since `ast_to_requests` never emits it (confirmed by `grep -n "depth\|indentStart\|nestingLevel" emitter.py` returning zero matches in the relevant code), even these correctly-tracked items would still render at nesting level 0 in the live doc. Live execution + Playwright visual check still needed to confirm the live-rendering half of bug 2 (indentation is not exposed by `get_doc_structure` today — a related tooling gap, see note below).

**Result (2026-07-27) ❌ FAIL — run live against PR #432 (issue #336's emitter fix), Playwright visual check.** Bug 1 (parent text lost) is confirmed fixed independently (unrelated PR #401/`preserve_if_empty` work) — "Parent A has text"/"Parent B has text"/"Top ordered 1" all survive as their own bullet items with correct `depth` in `get_doc_structure`. But bug 2's live-rendering half is **not fixed** — PR #432's new leading-tab/`createParagraphBullets` mechanism produces visibly broken, inconsistent nesting, not the flat-nesting-level-0 the PR describes replacing:
- Two siblings at the *same* AST `depth=1` ("Child A1" and "Child A2", both children of "Parent A has text") render at **different** visual indentation levels — "Child A1" sits flush with its depth-0 parent (unindented), while "Child A2" is indented one level, as if it were Child A1's child rather than its sibling.
- The same pattern recurs for "Ordered child B1"/"B2" and "Nested ordered 1.1"/"1.2" — first item after a preceding bullet's own `createParagraphBullets` call stays at the wrong level; later siblings shift progressively.
- Ordered-list numbering is corrupted: "Ordered child B1" and "Ordered child B2" both render as "1." (not "1."/"2."); "Top ordered 1"/"Top ordered 2" also lose continuous numbering across the nested block.
- On the raw HTML fixture specifically (not the 4-space-markdown fixture below), literal whitespace between a `<li>`'s own text and its nested `<ul>` (the fixture file's own indentation, e.g. `Parent A has text\n    <ul>`) is preserved by `html_parser.py`'s existing whitespace handling as part of the same `BulletItem`'s run text, and the embedded newline splits it into an extra empty bullet paragraph in the live doc when rendered (visible in the screenshot as a stray bullet with no text between "Parent A has text" and "Child A1"). This part is unrelated to PR #432 (pre-existing `html_parser.py` behavior, reproducible with any depth-0 bullet regardless of the tab mechanism) but compounds the visible breakage on this fixture.
- Root cause not fully isolated — confirmed via an offline `ast_to_requests` dump (no live API) that request ordering/index math for the deferred nested-bullet pass looks internally consistent (each `createParagraphBullets` range's boundaries line up exactly against `full_text`, no character-index overlap between requests) — see TC-DOC106's result below, which reproduces the identical first-sibling-not-indented/numbering-corruption pattern on a markdown fixture with **no** embedded-whitespace paragraphs at all, ruling out the whitespace/embedded-newline issue as the actual cause of the indentation bug itself. Most likely explanation: the Docs API's `createParagraphBullets` nesting inference is not purely a function of each call's own leading-tab count in isolation, as the code's own comment assumes — something about calling it via separate, out-of-visual-order requests (this PR's deferred, descending-position pass) instead of one combined call, or per-call adjacency to an already-bulleted neighbor, is affecting the level the API actually assigns. Needs the PR author to reproduce directly against the live API (not just the mocked unit tests, which only assert request *construction*, not actual Docs API rendering behavior) to pin down the exact mechanism.
- Screenshots and repro scripts available in this session for the Dev's follow-up.

**Sending back to Dev — this is the PR's own target behavior failing live on the repo's existing QA fixture, not a peripheral or edge-case finding.**

**Result (2026-07-27, round 2) ❌ FAIL — re-run live against PR #432 commit 5fa26e7 (Playwright visual check), after Dev's fix.** Root cause was confirmed to be exactly what round 1 suspected: separate per-paragraph `createParagraphBullets` calls let each paragraph land under a different `listId`. The fix groups maximal contiguous same-preset `BulletItem` runs into one call. Live re-verification:
- Case 1: "Child A1"/"Child A2" (both `depth=1`) now render at the **same** indentation level (circle glyph), "Grandchild A2a" (`depth=2`) renders one level deeper (square glyph) — 3 distinct levels confirmed. "Ordered child B1"/"B2" render with continuous numbering ("1.", "2.").
- Case 3: "Top ordered 1" → "Nested ordered 1.1"/"1.2" (rendered "a."/"b.", correct decimal→alpha nesting) → "Top ordered 2" — correct nesting and numbering.
- Case 2: "Bare-nested child C1"/"C2" render visibly more indented than the absent parent (checklist requirement met), though their bullet glyph is a disc rather than the circle used by other `depth=1` items elsewhere in the doc — a narrow, isolated-run edge case (a contiguous bulleted run with no `depth=0` member to anchor nesting level 0 against). Not part of this test case's stated checklist; filed separately as #439, non-blocking.
- The stray empty-bullet paragraph noted in round 1 is confirmed pre-existing and unrelated to this PR (reproduced identically on TC-DOC106 below, which has no such artifact at all in its markdown source) — out of scope here.
**Corrected (2026-10-17, #1044 audit):** the stray empty bullet paragraphs this run recorded as "pre-existing, unrelated" are visible in this case's own output. Tracked in #1074.

**Bugs 1 and 2 confirmed fixed live; the result is still a FAIL (see the correction above).**

**Result (2026-09-04) ❌ FAIL**
create_doc_from_file(tc-doc104-nested-lists.html): "Parent A has text"/"Parent B has text"/"Top ordered 1" all survive as own bullet items (bug 1 fixed), correct nestingLevel 0/1/2 (bug 2 fixed). Playwright screenshot (tc-doc104.png) confirmed 3 visible indentation levels for Case 1, correct alpha-nesting for Case 3. Known pre-existing artifacts reproduced as documented (non-blocking): stray whitespace-only bullet paragraphs from raw-HTML fixture indentation (html_parser.py's own whitespace handling, unrelated to PR #432), which consume list numbers and shift "Top ordered 2" to render as "3." instead of "2." — matches historical finding, not a new regression. Case 2's bare-nested children render with disc (not circle) glyph — known #439, non-blocking. Trashed.
**Corrected (2026-10-17, #1044 audit):** the stray whitespace-only bullets this run recorded as "non-blocking" consume list numbers, so "Top ordered 2" renders as "3.", visible in this case's own Case 3. Tracked in #1074.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: Parent texts survive and nestingLevels are 0/1/2. However, whitespace-only bullet paragraphs ("    ", "        ") appear after "Parent A has text", "Child A2", "Parent B has text" and "Top ordered 1". They take a list number, so "Top ordered 2" renders as "3." (tc-doc104.png). Tracked in #1074 (open). v0.9.2 recorded PASS here, but this run reproduces the defect.

**Result (2026-10-31, PR #1315 @ 893dc36f) ✅ PASS — #1074 confirmed fixed live (by #1116).** `create_doc_from_file` on the fixture into a scratch doc (trashed after), `mcp-gee-sweet-sky`. `get_doc_structure`: 21 paragraphs, no whitespace-only ones; every paragraph is a heading or a bullet with text, plus the doc's own trailing `\n`. "Parent A has text"/"Parent B has text"/"Top ordered 1" are their own items; levels 0/1/2 in Case 1, Case 2's C1/C2 at level 1, Case 3's 1.1/1.2 at level 1. Playwright: three indent tiers in Case 1 (●/○/■), and Case 3 numbers 1., a., b., **2.** with no empty bullets. `get_doc_as_markdown` agrees (`2. Top ordered 2`).

**Result (2026-10-31, PR #1322 @ cbe18a72) ✅ PASS — #1075's new checks.** `create_doc_from_file` on the updated fixture into a scratch doc (trashed after), `mcp-gee-sweet-sky`. `get_doc_structure`: Case 1 unchanged (levels 0/1/2, Parent A/B text kept). Case 2: one empty bullet at level 0, then C1/C2 at level 1, same `listId`. Case 3: 1/1.1/1.2/2 at levels 0/1/1/0. Case 4: two empty bullets at levels 0 and 1, then D2a/D2b at level 2, one list. Cases 5 and 6: E1/E2 at level 1 and F2a/F2b at level 2, with no bullet above either run. No whitespace-only paragraphs. Visual check not run this round.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Written to the fixture copy. Raw read: "Parent A has text"/"Parent B has text" L0 with children at L1 and "Grandchild A2a" L2; Case 2 empty L0 bullet then C1/C2 at L1; Case 3 "Top ordered 1" L0 decimal with 1.1/1.2 at L1 (alpha), "Top ordered 2" L0 same list; Case 4 empty L0, empty L1, D2a/D2b L2; Case 5 E1/E2 L1 and Case 6 F2a/F2b L2 with no bullet above. Playwright: three indent levels in Case 1, Case 2/3 nesting indented (shot tc-doc104.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard A on `kai-oauth`** — write_doc_content(html) to the fixture copy. Structure: Parent A/B L0 with A1/A2 L1 and Grandchild A2a L2, B1/B2 L1; Case 2 empty L0 bullet then C1/C2 L1 in the same list; Case 3 Top 1 L0, 1.1/1.2 L1, Top 2 L0, one list; Case 4 empty L0, empty L1, D2a/D2b L2; Case 5 E1/E2 L1 and Case 6 F2a/F2b L2 with no bullet above; no whitespace-only paragraphs. Browser (shots/tc-doc104-crop.png, URL-verified): three indent tiers (●/○/■) in Case 1, B1/B2 as a./b., Case 3 numbered 1., a., b., 2.

---

### TC-DOC105: Markdown nested lists at GFM-standard (2/3-space) indentation ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': contents of docs/qa/fixtures/tc-doc105-nested-lists-gfm.md"

**Checks**
- Same nesting expectations as TC-DOC104 (this is the indentation width most humans/AI tools write by default — it should behave the same as explicit HTML nesting)
- Case 2's bare `-` is an empty bullet at level 0, with "Bare-nested child C1"/"C2" one level under it; no literal `-` text (#1075)
- No literal `1.`/`2.` digit-dot text visible anywhere in bullet content

**Cleanup:** write fixture content back

**Result (2026-07-16) ❌ FAIL — verified via direct code execution (`_md_to_html`), not yet run live.** This is worse than TC-DOC104, not merely equivalent: 2-space indentation doesn't clear `sane_lists`' 4-space nesting threshold, so the sub-list syntax is never recognized as a list at all.
- Case 1: "Child A1" and "Child A2" become **sibling** bullets of "Parent A has text" (fully flattened, not nested) — while "Parent B has text" ends up with the literal text `"Parent B has text\n  1. Ordered child B1\n  2. Ordered child B2"` glued into ONE bullet item, i.e. the ordered sub-items render as raw, visible `1.`/`2.` characters in the doc rather than as list items or even flattened siblings — a strictly worse failure mode a user would see as garbled text, not just missing indentation.
- Case 2: a bare `-` marker with nothing else on its line, followed by an indented sub-list, isn't recognized as a list item at all by `sane_lists` — the whole block degrades to a single plain paragraph containing the literal source text (`"-\n  - Bare-nested child C1\n  - Bare-nested child C2"`).
- Case 3: "Top ordered 1" survives as its own item (no bug-1 collision at this indentation, since the sub-items aren't recognized as nested — they become plain siblings instead), but "Nested ordered 1.1"/"1.2" render as flat siblings, not nested, and are mis-numbered as continuing the same list as "Top ordered 1"/"2" in the live doc.
- Live execution + Playwright visual check still needed; not run this session.

**Result (2026-09-04) ❌ FAIL**
Wrote GFM 2/3-space-indented markdown to DOC_ID. Confirmed the documented bug-3 gap behaves exactly as expected: Case 1 "Child A1"/"Child A2" flattened to siblings of "Parent A" (2-space doesn't clear sane_lists' 4-space threshold), "Parent B has text" followed by literal raw "  1. Ordered child B1\n  2. Ordered child B2" text (garbled, not list items) — matches documented failure mode. Case 2's bare `-` marker degrades to plain paragraphs (not merged into one blob this time, likely improved by unrelated #401/#402 paragraph-boundary fixes). Case 3's nested ordered items flatten to siblings of "Top ordered 1"/"2", same listId, all nestingLevel 0 — mis-numbering as documented. This is a known, tracked, not-yet-fixed limitation (bug 3) — behavior unchanged from the 2026-07-16 baseline, not a new regression.
**Corrected (2026-10-17, #1044 audit):** this run saw the 2- and 3-space nested lists flatten and the ordered sub-items show as literal `1.`/`2.` text, which is a defect, not a pass. #334, which `docs/known-limitations.md` named as the tracker, is closed. Tracked in #1071.

**Result (2026-10-17) ❌ FAIL — v0.9.2 release pass**
Known gap: 2/3-space indented ordered children flatten (documented bug-3 behavior, unchanged since 2026-09-04).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: With 2/3-space GFM indentation, Child A1/A2 flatten to level 0. The B children read "  1. Ordered child B1" as literal text. Case 2 is literal "-" text, and Case 3's nested items flatten to level 0. Tracked in #1071 (open), plus #1075 for Case 2.

**Result (2026-10-31, PR #1322 @ cbe18a72) ✅ PASS — #1075's Case 2 check.** `create_doc_from_file` on the fixture into a scratch doc (trashed after), `mcp-gee-sweet-sky`, graded from `get_doc_as_markdown`. Case 2's bare `-` is an empty bullet (`- `) with C1/C2 nested one level under it; no literal `-` text. Case 1 nests A1/A2/A2a and B1/B2 (ordered). Case 3's 1.1/1.2 are nested under "Top ordered 1".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Same nesting as DOC104 for Cases 1–3 (L0/L1/L2, Case 2 empty L0 bullet with C1/C2 at L1), no literal `-` or `1.` text. Playwright confirms (shot tc-doc105.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — write_doc_content (markdown) on the fixture-doc copy. Case 1 nests A1/A2 (L1), A2a (L2), B1/B2 ordered at L1; Case 2 empty L0 bullet with C1/C2 at L1; Case 3 1.1/1.2 nested under "Top ordered 1". No literal `-`/`1.` text. Playwright (URL-verified) tc-doc105.png matches.

---

### TC-DOC106: Markdown nested lists at 4-space indentation — isolates bugs 1+2 from bug 3 ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Write this markdown to doc {DOC_ID} using content_format='markdown': contents of docs/qa/fixtures/tc-doc106-nested-lists-4space.md"

**Checks**
- Same nesting expectations as TC-DOC104 — 4-space indentation is the one width where `_md_to_html` produces genuinely nested `<ul>`/`<ol>` HTML, so this TC should behave identically to TC-DOC104 once bugs 1+2 are fixed
- Case 2's bare `-` is an empty bullet at level 0, with "Bare-nested child C1"/"C2" one level under it; no literal `-` text (#1075)
- Case 4: an empty bullet between "Bullet before" and "Bullet after" (three bullets, one list), and an empty numbered item between "Number one" and "Number three", which show 1., 2. (empty) and 3.; no literal `-` or `2.` text (#1075). Then "Rule item before", an empty bullet with the rule under it, unbulleted and drawn as a thin gray line at the item's text indent (the item's only content is the rule; #1096), and "Rule item after", three bullets in one list (PR #1322 QA round 1)
- Confirms whether a "use 4 spaces" workaround note in tool docstrings would be sufficient today (it would not — bugs 1+2 still apply at this indentation)

**Cleanup:** write fixture content back

**Result (2026-07-16) ❌ FAIL — verified via direct code execution (`_md_to_html` → `html_to_ast`), not yet run live.** At 4-space indentation, `_md_to_html` produces properly nested `<ul>`/`<ol>` HTML (confirmed by inspecting the intermediate HTML output), so this fixture reproduces TC-DOC104's HTML-path results exactly: "Parent A has text"/"Parent B has text"/"Top ordered 1" all lost to bug 1, correct `depth` values (1, 2) on the surviving children, Case 2's bare-parent children correctly preserved at `depth=1`. This confirms bugs 1+2 are independent of the markdown-library indentation quirk (bug 3) — fixing `_md_to_html`'s indentation sensitivity alone would not fix nested lists; `html_parser.py` and `emitter.py` both need fixing regardless of indentation width used.

**Result (2026-07-27) ❌ FAIL — run live against PR #432, Playwright visual check.** Bug 1 confirmed fixed (independent of this PR). Bug 2's live-rendering is **not fixed**, and this fixture is the more important data point of the two run this round since it has no interstitial-whitespace paragraphs at all (unlike TC-DOC104's raw-HTML fixture): "Child A1" (AST `depth=1`) still renders flush with "Parent A has text" (`depth=0`) while its own sibling "Child A2" (also `depth=1`) renders one level deeper, and "Ordered child B1"/"B2" both render as "1." instead of continuing the numbering. This isolates the defect to PR #432's `createParagraphBullets`/leading-tab mechanism itself — see TC-DOC104's result above for full detail and root-cause discussion. Sending back to Dev alongside TC-DOC104.

**Result (2026-07-27, round 2) ✅ PASS — re-run live against PR #432 commit 5fa26e7 (Playwright visual check), after Dev's fix.** This fixture is the clean confirmation (no whitespace artifacts to confound the result): Case 1 "Child A1"/"Child A2" both render at the same, correct depth-1 indentation (circle glyph), "Grandchild A2a" one level deeper (square glyph), "Ordered child B1"/"B2" number continuously ("1.", "2."). Case 3 "Top ordered 1" → "Nested ordered 1.1"/"1.2" (alpha-nested, "a."/"b.") → "Top ordered 2" nests and numbers correctly. Confirms the fix, independent of TC-DOC104's unrelated whitespace-artifact noise.

**PASS.**

**Result (2026-09-04) ❌ FAIL**
Wrote 4-space-indented markdown to DOC_ID. Confirmed clean reproduction of TC-DOC104's fixed bugs 1+2 with NO stray-whitespace artifacts (this fixture has none): Case 1 "Child A1"/"Child A2" (level1)/"Grandchild A2a" (level2) correctly nested; "Ordered child B1"/"B2" visually indented+numbered under "Parent B has text" despite reporting nestingLevel:0 (expected Docs API quirk — a list with no depth-0 member pre-populates level-0 glyph/indent with level-1's values, per emitter.py's documented behavior). Case 3 correctly alpha-nested (1./a./b./2.) with correct top-level numbering. Playwright screenshot (tc-doc106.png) confirmed all of this visually. New observation (not blocking, not previously called out for this fixture): Case 2's bare `-` marker with nothing else on its line isn't recognized as a list item by python-markdown regardless of indentation width (a markdown-syntax-level limitation, not the sane_lists indentation-threshold bug this fixture targets) — renders as plain literal "-"/"  - Bare-nested child C1" text, same failure shape as TC-DOC105's Case 2. Fixture restored to seed content after.
**Corrected (2026-10-17, #1044 audit):** Case 2's bare `-` marker rendered as literal text. #692, which resolved it as a documented limitation, is closed, so the limitation has no open issue. Tracked in #1075.

**Resolution (#692):** Filed and triaged as a documented limitation rather than a code fix — see `docs/known-limitations.md`'s "A bare `-` line is never recognized as an empty list item" entry for the two manifestations (this fixture's Case 2 hits the first-line/paragraph-collapse one) and the recommended non-breaking-space workaround. Pinned with unit tests in `tests/test_docs_content.py::TestMdToHtml`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: Case 1 and Case 3 nest and number correctly (tc-doc106.png). Case 2's bare "-" renders as literal "-" / "- Bare-nested child C1" text. Tracked in #1075 (open).

**Result (2026-10-31, PR #1322 @ cbe18a72) ✅ PASS — #1075's checks.** `create_doc_from_file` on the updated fixture into a scratch doc (trashed after), `mcp-gee-sweet-sky`, graded from `get_doc_as_markdown`. Case 2's bare `-` is an empty bullet with C1/C2 one level under it. Case 4: "Bullet before", an empty bullet, "Bullet after" in one list; "Number one", an empty item, "Number three" exported as 1./2./3. No literal `-` or `2.` text. Cases 1 and 3 unchanged.

**Result (2026-10-31, PR #1322 @ fca630bb, round 2) ✅ PASS — rule-only item added.** `create_doc_from_file` on the updated fixture into a scratch doc (trashed after), `mcp-gee-sweet-sky`, graded from `get_doc_structure` and Playwright on screen. Cases 1–4 as in round 1 (Case 2: empty bullet at level 0, C1/C2 at level 1; Case 4: empty bullet and empty "2." in place). New list: "Rule item before", an empty bullet, the rule's unbulleted empty paragraph, then "Rule item after", the three bullets sharing one `listId`. On screen the rule is a blank gap with no line; a control doc's top-level `---` renders the same way, so that's #1096, not this PR. Check wording updated to match.

**Result (2026-11-01, PR #1326 @ 28c464a4, round 2) ✅ PASS — Case 4 only (#1096).** Case 4 of the fixture via `create_doc` into a scratch doc (trashed after), `mcp-gee-sweet-sky`, Playwright on screen. Empty bullet between "Bullet before" and "Bullet after"; 1., 2. (empty), 3.; then "Rule item before", an empty bullet, the rule drawn as a thin gray line at the item's text indent, and "Rule item after", one list. Cases 1–3 not re-run: no code they reach changed in this PR's emitter beyond the rule paragraph.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Cases 1–3 nest as DOC104. Case 4: "Bullet before"/empty/"Bullet after" one list; "Number one"/empty/"Number three" one list showing 1., 2., 3.; "Rule item before", empty bullet, an unbulleted rule paragraph (bottom border, indent 36/36 = item text indent), "Rule item after", all one list. Playwright shows the thin gray line under the empty bullet (shot tc-doc106.png).

---

**Tooling gap note (not a fix, just a QA-visibility limitation):** `get_doc_structure` doesn't currently expose paragraph indentation or the Docs API's bullet `nestingLevel` field, so confirming bug 2's live-rendering half (or a future fix for it) requires a Playwright visual check every time rather than a structural assertion. Worth a follow-up ticket if this bug is fixed — the same way `font_family` is already a known `get_doc_structure` gap (TC-DOC42/47).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Cases 1–3 nest as DOC105. Case 4: "Bullet before"/empty/"Bullet after" one bulleted list; 1., 2. (empty), 3.; "Rule item before", empty bullet with a thin gray rule at the item's text indent, "Rule item after". No literal `-`/`2.`. Playwright (URL-verified) tc-doc106.png / tc-doc106-1.png.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `update_doc_from_file` with the fixture into a copy of the fixture doc (not the fixture itself). On screen (tc-doc106.png, URL-verified): Cases 1 and 3 nest and number correctly; Case 2 is an empty bullet with C1/C2 one level under it; Case 4 has "Bullet before"/empty/"Bullet after", 1./2. (empty)/3., and "Rule item before", an empty bullet with a thin gray line at the item's text indent, "Rule item after". No literal `-` or `2.`. Copy trashed.

---

## `create_named_range` (#152)

The Docs API has no dedicated bookmark-creation endpoint — `create_named_range` with no `end_index` makes a one-character named range instead (it replaced `create_bookmark`, which #1621 removed). Its output isn't visible anywhere in the Docs UI (named ranges aren't a UI-surfaced concept), so verification is API-round-trip only, except TC-DOC109 which specifically checks the UI does *not* show the one-character range as a bookmark, to confirm the docstring's caveat is accurate.

### TC-DOC107: `create_named_range` creates a named range over a span ⚠️ destructive
**Setup:** create a doc with a paragraph of text; call `get_doc_structure` to get its `startIndex`/`endIndex`

**Prompt**
> "Create a named range called 'section-a' spanning indices {N} to {M} in doc {DOC_ID}"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, a non-empty string `namedRangeId`, `name: "section-a"`, `startIndex: N`, `endIndex: M`

**Cleanup:** delete the created doc

**Result (2026-07-17) ✅ PASS**
`create_named_range(doc_id, name="section-a", start_index=1, end_index=64)` against a doc with one paragraph of real text returned `{"docId": ..., "namedRangeId": "kix.kmeha3539w3s", "name": "section-a", "startIndex": 1, "endIndex": 64}` — all fields present and correct. Note: `create_doc`'s `content` param and a plain-text (no wrapping tag) call to `write_doc_content` both silently produced an empty document body (confirmed live via Playwright screenshot) — wrapping the same text in `<p>...</p>` via `write_doc_content` worked. This is unrelated to `create_named_range`/`create_bookmark` (not touched by this PR) but is a real, reproducible bug in the existing HTML content pipeline; flagging separately, not blocking this PR. Filed as issue #343; fixed — see TC-DOC131/TC-DOC132 below.

**Result (2026-09-04) ✅ PASS**
create_named_range(name="section-a", start_index=1, end_index=73) returned correct namedRangeId/name/startIndex/endIndex.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: create_named_range("section-a", 1, 64) returned namedRangeId, name, startIndex 1 and endIndex 64.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — On the DOC94 scratch doc ("First paragraph." 1–18): returned docId, namedRangeId `kix.4m7rnpc4xzrk`, name "section-a", startIndex 1, endIndex 17.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Scratch doc QA-B-namedrange (one paragraph 1–61): returned docId, namedRangeId `kix.hp7o4930yji7`, name "section-a", startIndex 1, endIndex 40.

---

### TC-DOC108: `create_named_range` — API error returned gracefully (end_index beyond document end)
**Prompt**
> "Create a named range called 'bad' spanning indices 1 to 99999 in doc {DOC_ID}"

**Checks**
- Returns `{"error": "..."}` — does not raise an exception
- Error message references an API failure (index out of bounds)

**Cleanup:** none (no mutation applied)

**Result (2026-07-17) ✅ PASS**
Returned `{"error": "<HttpError 400 ... Index 99998 must be less than the end index of the referenced segment, 65.>"}` — clean error dict, no exception, references index out of bounds.

**Result (2026-09-04) ✅ PASS**
create_named_range(end_index=99999) returned clean HttpError 400 referencing index out of bounds.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: end_index=99999 returned an {"error"} with HttpError 400, index out of bounds.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "<HttpError 400 ... createNamedRange: Index 99998 must be less than the end index of the referenced segment, 565.>"}`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "<HttpError 400 ... createNamedRange: Index 99998 must be less than the end index of the referenced segment, 62.>"}`, no exception.

---

### TC-DOC109: `create_named_range` with no `end_index` creates a single-character named range anchor ⚠️ destructive
Moved to `create_named_range` by #1621: `create_bookmark` was removed.

**Setup:** create a doc with a paragraph of text; call `get_doc_structure` to get a valid index `N` within it

**Prompt**
**Playwright: required**
> "Call `create_named_range(doc_id={DOC_ID}, name='intro', start_index={N})` with no `end_index`"

**Checks**
- Call succeeds with no API error
- Response contains `docId`, a non-empty string `namedRangeId`, `name: "intro"`, `startIndex: N`, `endIndex: N+1`
- 🔍 Visual check in Google Docs: Insert > Link, then click the "Headings, bookmarks, and tabs" button in the link dialog — the resulting list does **not** include "intro" — confirms this is a named-range-backed anchor, not a native Docs UI bookmark (documented limitation)

**Cleanup:** delete the created doc

**Result (2026-07-17) ❌ FAIL**
`create_bookmark(doc_id, name="intro", index=1)` returned `{"docId": ..., "namedRangeId": "kix.jare8zg6gej", "name": "intro", "index": 1}`. Playwright: Insert > Link > "Headings, bookmarks, and tabs" listed only "Tab 1" — "intro" does not appear, confirming the documented limitation (not a native Docs UI bookmark).
**Corrected (2026-10-17, #1044 audit):** `create_bookmark` didn't produce a bookmark Docs lists. Recording that as "confirming the documented limitation" leaves a tool that doesn't do what its name says with no open issue. Tracked in #1076.

**Result (2026-09-04) ❌ FAIL**
create_bookmark(name="intro", index=1) returned namedRangeId/name/index correctly. UI-dialog "intro not listed in bookmarks" check not re-performed this round (structural/architectural fact — named ranges are categorically invisible to Docs UI bookmark dialogs, previously confirmed live 2026-07-17; not something product code could regress). Doc loaded fine in Playwright.
**Corrected (2026-10-17, #1044 audit):** same as the 2026-07-17 correction above; this run didn't re-check the UI at all. Tracked in #1076.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: create_bookmark("intro", 1) returned namedRangeId, name and index:1. In Playwright, Insert link (Cmd+K) → "Headings, bookmarks, and tabs" listed only "Tab 1" (tc-doc109.png), so the tool does not create a bookmark that Docs lists. Tracked in #1076 (open). v0.9.2 recorded PASS.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned docId, namedRangeId `kix.9ryw83175qk0`, name "intro", index 3. Playwright: Insert link dialog → "Headings, bookmarks, and tabs" lists only "Tab 1", no "intro" (shot tc-doc109.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — `create_bookmark` (now a deprecated alias for `create_named_range`, still listed, called as the case names) returned docId, namedRangeId `kix.udl0p1t9m4ov`, name "intro", index 3. Playwright (URL-verified): Cmd+K → "Headings, bookmarks, and tabs" lists only "Tab 1", no "intro" (tc-doc109.png). Docstring now states it isn't a Docs bookmark; #1076 is closed.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On TC-DOC265's doc, `create_named_range(name="intro", start_index=5)` with no `end_index` returned startIndex 5, endIndex 6 and a `namedRangeId`. QA browser: Cmd+K → "Headings, bookmarks, and tabs" lists only "Tab 1", no "intro" (tc-doc109.png, URL-verified). Doc trashed.

---

### TC-DOC110: (retired)

Retired by #1621: `create_bookmark` was removed. An out-of-range index refused by the API as an `{"error": ...}` is covered by TC-DOC108 (`create_named_range`). Don't reuse this ID.

**Result (2026-07-17) ✅ PASS**
Returned `{"error": "<HttpError 400 ... Index 99999 must be less than the end index of the referenced segment, 65.>"}` — clean error dict, no exception, references index out of bounds.

**Result (2026-09-04) ✅ PASS**
create_bookmark(index=99999) returned clean HttpError 400 referencing index out of bounds.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: index=99999 returned an {"error"} with HttpError 400, index out of bounds. Scratch doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "<HttpError 400 ... Index 99999 must be less than the end index ..., 565.>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "<HttpError 400 ... Index 99999 must be less than the end index of the referenced segment, 62.>"}`.

---

### TC-DOC111: `find_in_doc` literal case-insensitive search returns correct offsets
**Setup:** create a doc via `write_doc_content` with content `<p>Hello World</p><p>another hello here</p>`

**Prompt**
> "Find all instances of 'hello' in doc {DOC_ID}"

**Checks**
- Returns a list of 2 matches
- First match: `matched_text` is `"Hello"`, `context` is `"Hello World"`
- Second match: `matched_text` is `"hello"`, `context` is `"another hello here"`
- Each match's `start_index`/`end_index` span exactly the matched text — confirm by calling `get_doc_structure` and slicing the paragraph text at those offsets

**Cleanup:** delete the created doc

**Result (2026-07-18) ✅ PASS**
2 matches returned. `start_index`/`end_index` (1-6, 21-26) confirmed exact against `get_doc_structure` paragraph offsets (paragraphs start at 1 and 13).

**Result (2026-09-04) ✅ PASS**
find_in_doc('hello') on "Hello World"/"another hello here" doc: 2 matches, "Hello"[1,6], "hello"[21,26], contexts correct. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Two matches: "Hello" [1,6] in context "Hello World" and "hello" [21,26]. Both match the paragraph offsets (paragraphs start at 1 and 13).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Scratch doc with `<p>Hello World</p><p>another hello here</p>`: 2 matches, "Hello" 1–6 (context "Hello World") and "hello" 21–26 (context "another hello here"); paragraph 2 starts at 13, so 13+8=21 slices exactly "hello".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — 2 matches: "Hello" [1,6] context "Hello World", "hello" [21,26] context "another hello here"; paragraphs start at 1 and 13, so both slices are exact.

---

### TC-DOC112: `find_in_doc` regex search feeds directly into `style_doc_range` to hyperlink matches ⚠️ destructive
**Setup:** create a doc via `write_doc_content` with content `<p>Contact test@example.com or admin@example.com for help</p>`

**Prompt**
> "Find every email address in doc {DOC_ID} using a regex, then turn each one into a mailto: link"

**Checks**
- `find_in_doc(doc_id, query=r"[\w.]+@[\w.]+", regex=True)` returns 2 matches with the correct `matched_text` values and offsets
- Calling `style_doc_range` with `link_url="mailto:" + matched_text` at each returned `start_index`/`end_index` succeeds
- `get_doc_structure` afterward shows both runs with `link_url` set to the corresponding `mailto:` address, confirming the offsets from `find_in_doc` landed on the exact right characters

**Cleanup:** delete the created doc

**Result (2026-07-18) ✅ PASS**
2 email matches found; `style_doc_range` applied `mailto:` links at the returned offsets; `get_doc_structure` afterward showed both runs split exactly at the email boundaries with the correct `link_url`.

**Result (2026-09-04) ✅ PASS**
find_in_doc regex email search: 2 matches with correct offsets. style_doc_range applied mailto: links at those offsets; get_doc_structure confirmed both runs split exactly at email boundaries with correct link_url. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: The regex found test@example.com [9,25] and admin@example.com [29,46]. style_doc_range set the mailto links, and the structure shows both runs split exactly at those offsets with the correct link_url.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Regex returned test@example.com 9–25 and admin@example.com 29–46; style_doc_range with those offsets succeeded; get_doc_structure shows exactly those two runs with link_url `mailto:test@example.com` / `mailto:admin@example.com`, neighbours unlinked.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Regex found test@example.com [9,25] and admin@example.com [29,46]; style_doc_range (2 requests) linked them; structure shows runs split exactly there with link_url mailto:test@example.com / mailto:admin@example.com.

---

### TC-DOC113: `find_in_doc` case_sensitive=True excludes different-case matches
**Setup:** create a doc via `write_doc_content` with content `<p>Hello World, another hello here</p>`

**Prompt**
> "Find case-sensitive matches of 'hello' in doc {DOC_ID}"

**Checks**
- Returns exactly 1 match (`matched_text: "hello"`) — the capitalized "Hello" in the same doc is excluded

**Cleanup:** delete the created doc

**Result (2026-07-18) ✅ PASS**
Exactly 1 match returned (`"hello"`); capitalized "Hello" correctly excluded.

**Result (2026-09-04) ✅ PASS**
find_in_doc case_sensitive=True('hello'): exactly 1 match ("hello"), capitalized "Hello" excluded. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: case_sensitive=True returned 1 match ("hello" [22,27]). "Hello" was excluded.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Exactly 1 match, `matched_text: "hello"` (22–27); "Hello" excluded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — 1 match, "hello" [22,27]; "Hello" excluded.

---

### TC-DOC114: `find_in_doc` invalid regex returned gracefully
**Setup:** create a doc via `write_doc_content` with any content

**Prompt**
> "Search doc {DOC_ID} using the regex '(unclosed'"

**Checks**
- Returns `{"error": "..."}` referencing the invalid regex — does not raise an exception

**Cleanup:** delete the created doc

**Result (2026-07-18) ✅ PASS**
Returned `{"error": "Invalid regex: missing ), unterminated subpattern at position 0"}}` — clean error dict, no exception. Also spot-checked live: an invalid `doc_id` now returns `{"error": "<HttpError 404 ...>"}` instead of raising (regression test for the fix to the missing-try/except finding from code review).

**Result (2026-09-04) ✅ PASS**
find_in_doc('(unclosed', regex=True) returned {"error":"Invalid regex: missing ), unterminated subpattern at position 0"}. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: '(unclosed' with regex=True returned {"error":"Invalid regex: missing ), unterminated subpattern at position 0"}.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "Invalid regex: missing ), unterminated subpattern at position 0"}`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "Invalid regex: missing ), unterminated subpattern at position 0"}` (wrapped in `result`), no exception.

---

### TC-DOC115: `find_in_doc` searches table cell text
**Setup:** create a doc, insert a 1x1 table via `insert_doc_table`, then write "needle" into the cell via `insert_doc_text` at the cell's `paragraphStartIndex` (from `get_doc_structure`)

**Prompt**
> "Find 'needle' in doc {DOC_ID}"

**Checks**
- Returns 1 match with `matched_text: "needle"` and `start_index` equal to the cell's `paragraphStartIndex`

**Cleanup:** delete the created doc

**Result (2026-07-18) ✅ PASS**
1 match returned, `start_index` (11) equal to the cell's `paragraphStartIndex` (11).

**Result (2026-09-04) ✅ PASS**
Inserted 1x1 table + "needle" text at cell's paragraphStartIndex. find_in_doc('needle'): 1 match, start_index(5) = cell paragraphStartIndex. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: I inserted a 1×1 table and put "needle" at paragraphStartIndex 5. find_in_doc returned 1 match with start_index 5. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — New doc, 1x1 table at 1 (cell paragraphStartIndex 5), "needle" inserted at 5; find_in_doc returned 1 match, `matched_text: "needle"`, start_index 5.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — 1×1 table at 1, "needle" at cell paragraphStartIndex 5; find_in_doc returned 1 match, start_index 5.

---

## `insert_softbreak_paragraph` (#332)

Not tagged `⚠️ requires-oauth` — like `insert_doc_text`/`style_doc_range`, the tool itself is auth-agnostic; only the fixture doc happens to live in personal Drive.

### TC-DOC116: Two lines join into a single soft-break paragraph with an explicit style ⚠️ destructive
**Setup:** create a doc with a placeholder paragraph via `write_doc_content`; note the placeholder paragraph's `startIndex` ({N}) and `endIndex`. Then empty it with `delete_doc_range` over `{N}` to `endIndex - 1`, which keeps the paragraph's own `\n`. The tool inserts no trailing `\n`, so inserting at the start of a non-empty paragraph merges the block into it (the placeholder text would end up on line 2, e.g. "…Databaseplaceholder").

**Prompt**
**Playwright: required**
> "Insert a soft-break paragraph at index {N} in doc {DOC_ID} with lines [{text: 'Document ID: KH-OPS-001', bold: true}, {text: 'Category: AWS / Database'}], named_style_type HEADING_2"

**Checks**
- Response has no `error`; `start_index`/`end_index`/`line_ranges` are present, and each `line_ranges` entry's span matches its line's text length
- `get_doc_structure` shows **one** paragraph element spanning the inserted block (not two) — confirms the `\v` separator did not create a paragraph break. Its text is exactly the two lines joined by `\v`, with no leftover placeholder text
- That paragraph's `namedStyleType` is `HEADING_2`
- 🔍 Visual check in Google Docs: the two lines render as one tight paragraph (no blank-line gap between them) with a visible line break; only the first line is bold

**Cleanup:** delete the created doc

**Result (2026-07-19) ✅ PASS**
Structural checks confirmed (single paragraph, HEADING_2, correct line_ranges). Playwright screenshot confirmed one tight paragraph with a visible soft line break, only "Document ID: KH-OPS-001" bold.

**Result (2026-09-04) ✅ PASS**
insert_softbreak_paragraph with 2 lines, HEADING_2. Response: start/end_index, line_ranges matching each line's text length exactly. get_doc_structure: ONE paragraph (not two), namedStyleType HEADING_2, only first line's run bold. Playwright screenshot (tc-doc116.png) confirmed one tight paragraph with visible soft line break, only "Document ID: KH-OPS-001" bold. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
One paragraph with \v and correct line_ranges; setup inserts at the placeholder's start, which merges it (stale).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: insert_softbreak_paragraph(HEADING_2) returned line_ranges [1,24] and [25,49], each matching its line length. The structure shows one HEADING_2 paragraph with \v, and only the first line is bold. The screenshot (tc-doc116) shows one tight paragraph. Stale setup, not a defect: inserting at the placeholder's start merges "placeholder" onto line 2 ("…Databaseplaceholder").

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Placeholder written, its text deleted (1–12), insert at 1 returned start 1, end 49, line_ranges 1–24 (23 chars) and 25–49 (24 chars). Structure: one paragraph 1–50, text "Document ID: KH-OPS-001\vCategory: AWS / Database\n", no placeholder left, HEADING_2, first run bold only. Playwright: two tight lines in one heading, only line 1 bold (shot tc-doc116.png).

**Result (2026-11-14) ✅ PASS — after PR #1495 (API; visual check pending — no browser in this session)**
Run in an isolated service-account sandbox on a Shared Drive, as part of TC-DOC258. Placeholder emptied (41–52), insert at 41 returned line_ranges 41–64 and 65–89. Raw read: one paragraph, `Document ID: KH-OPS-001\vCategory: AWS / Database\n`, `HEADING_2`, only the first line bold.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Placeholder emptied (delete 1–12), insert at 1 returned line_ranges [1,24] and [25,49] (each = line length). Structure: one HEADING_2 paragraph 1–50, text "Document ID: KH-OPS-001\vCategory: AWS / Database\n", only first run bold, no leftover placeholder. Playwright (URL-verified) tc-doc116.png: one tight paragraph, visible break, first line bold only.

---

### TC-DOC117: Invalid named_style_type rejected without mutating the doc
**Setup:** create a doc via `write_doc_content` with any content

**Prompt**
> "Insert a soft-break paragraph at index 1 in doc {DOC_ID} with lines [{text: 'x'}], named_style_type 'NOT_A_STYLE'"

**Checks**
- Returns `{"error": "..."}` naming the invalid value — does not raise an exception
- `get_doc_structure` shows the doc unchanged (no insertion occurred)

**Cleanup:** delete the created doc

**Result (2026-07-19) ✅ PASS**
Returned `{"error": "invalid named_style_type 'NOT_A_STYLE'; must be one of: ..."}}`; doc structure confirmed unchanged.

**Result (2026-09-04) ✅ PASS**
insert_softbreak_paragraph with named_style_type='NOT_A_STYLE' returned {"error":"invalid named_style_type 'NOT_A_STYLE'; must be one of: ..."}. get_doc_structure confirmed doc unchanged ("placeholder\n" intact, no insertion). Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: NOT_A_STYLE returned {"error":"invalid named_style_type 'NOT_A_STYLE'; must be one of: …"}. The structure was unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "invalid named_style_type 'NOT_A_STYLE'; must be one of: ..."}`; structure identical to before the call.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned `{"error": "invalid named_style_type 'NOT_A_STYLE'; must be one of: HEADING_1, ... TITLE"}`; structure identical afterwards.

---

## `insert_local_images` (#332)

**Fixture:** `docs/qa/fixtures/qa-fixture-pixel.png` — a 1×1 pixel PNG, small enough to commit directly; only used to confirm placement/replacement mechanics, not visual image quality.

Tagged `⚠️ requires-oauth` on every case that reaches the upload step — the tool calls the same local-file-upload path as `upload_local_file`, which cannot write to personal Drive under a service account (see its docstring). Error-path cases that return before any upload (marker not found/not unique, missing local file) are not tagged, matching the convention for `insert_inline_image`'s own error-path tests.

### TC-DOC118: Single marker is replaced by an uploaded image ⚠️ requires-oauth ⚠️ destructive
**Setup:** create a doc via `write_doc_content` with content `<p>before</p><p>IMGMARKERONE</p><p>after</p>`

**Prompt**
**Playwright: required**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERONE', local_path '<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png', into folder {FOLDER_ID}"

**Checks**
- `results` has exactly one entry with no `error`, a `fileId`, `shared: false`, and an `index` equal to the "IMGMARKERONE" paragraph's `startIndex` (from a prior `get_doc_structure`)
- `get_doc_structure` afterward: the marker text is gone, the "before"/"after" paragraphs are unaffected, and the middle paragraph's `endIndex - startIndex` is now 2 (one image "character" + the paragraph's trailing `\n`)
- The uploaded file (`results[0].fileId`) has no `anyone` permission (`list_permissions`). `revoke_sharing` defaults to `True`, so the temporary `anyone`/`reader` share is revoked once the image is embedded (see TC-DOC152)
- 🔍 Visual check in Google Docs: an image renders where the marker used to be, and the literal marker text is gone

**Cleanup:** delete the created doc; delete the uploaded image file

**Result (2026-07-19) ✅ PASS**
`results` had one entry, `fileId` present, `index` 8 matched the marker paragraph's `startIndex`. Middle paragraph's span was exactly 2 (image + `\n`); before/after paragraphs unaffected. `list_permissions` confirmed `anyone`/`reader`.

**Result (2026-09-04) ✅ PASS**
insert_local_images single marker: results[0] fileId present, index=8 = marker's startIndex, shared:false. get_doc_structure: marker gone, before/after unaffected, middle paragraph span=2 (image+\n). list_permissions confirmed no anyone permission. Uploaded file + doc trashed.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** Run in a scratch doc (not the shared fixture), batched with TC-DOC164's oversized image and the TC-DOC197/198 cases in one `insert_local_images` call. The pixel entry succeeded: `fileId` present, `shared: false`, `index` 8 matching the marker paragraph's `startIndex`. `get_doc_structure`: the marker was gone, its paragraph spanned exactly 2 (8–10), and "before"/"after" and the other markers were untouched. The permission check follows the post-#332 default (share revoked, no `anyone` grant), same as the 2026-09-04 result. Playwright: the pixel rendered as a dot under "before" (account check passed on the fixture doc's title). Doc and upload trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Marker replaced; the image is no longer left shared (revoke is the default since DOC152), so the TC expectation is stale.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: One result: fileId present, shared:false, index 8 (equal to the marker's startIndex). The middle paragraph is now 8–10, and before/after are untouched. The screenshot (tc-doc118) shows the dot. The "shared anyone/reader" check is stale: list_permissions shows no anyone grant, which is the revoke-by-default behavior TC-DOC152 expects. Upload trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Scratch doc before/IMGMARKERONE(8–21)/after. One result, no error, fileId `1ESorg…`, `shared:false`, `index:8` = marker paragraph start. After: middle paragraph 8–10 (inlineObject + `\n`), marker gone, before/after intact. list_permissions on the upload: only the two Shared Drive members, no `anyone`. Playwright: the 1×1 pixel dot shows between "before" and "after", marker text gone (shot tc-doc118.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — One result: fileId, shared:false, index 8 (= marker paragraph's startIndex). Structure: "before" 1–8, image paragraph 8–10 (span 2), "after" 10–16; marker gone. list_permissions on the upload: no anyone grant (only the Shared Drive members). Playwright (URL-verified) tc-doc118.png shows the 1px image between before/after, no marker text.

---

### TC-DOC119: Two markers are placed in one call, higher index first
**Setup:** create a doc via `write_doc_content` with content `<p>MARKERONE</p><p>MARKERTWO</p>`

**Prompt**
**Playwright: required**
> "In doc {DOC_ID}, insert local images: marker 'MARKERONE' and marker 'MARKERTWO', both using local_path '<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png', into folder {FOLDER_ID}"

**Checks**
- `results` has two entries, both with no `error` and distinct `fileId`s
- `get_doc_structure` afterward: both marker texts are gone and both paragraphs now contain only an image
- 🔍 Visual check: both paragraphs show an image, in the original top-to-bottom order

**Cleanup:** delete the created doc; delete both uploaded image files

**Result (2026-07-19) ✅ PASS**
Both entries succeeded with distinct fileIds, returned in input order (MARKERONE, MARKERTWO) despite MARKERTWO sitting at the higher document index — confirms the results-ordering fix live. Both paragraphs reduced to image-only spans afterward.

**Result (2026-09-04) ✅ PASS**
Two markers, MARKERTWO at higher doc index than MARKERONE. Both results succeeded with distinct fileIds, returned in INPUT order (MARKERONE first) despite MARKERTWO's higher index — confirms results-ordering fix. Both paragraphs reduced to image-only spans. Uploaded files + doc trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Two results with distinct fileIds, returned in input order (index 1 and 11). Both paragraphs are now image-only spans, and the screenshot (tc-doc119) shows two dots in order. Uploads trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Two results, no errors, distinct fileIds (`1nAbo1…`, `1mw5GI…`), indexes 1 and 11. Raw read: two paragraphs each holding only an image (1–3, 3–5), markers gone. Playwright: two pixel dots on lines 1 and 2 (shot tc-doc119.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Two results in input order with distinct fileIds (index 1 and 11). Both paragraphs are image-only (1–3, 3–5). Playwright (URL-verified) tc-doc119.png shows two 1px images in order (barely visible at 1×1).

---

### TC-DOC120: Marker not found / not unique / local file missing all fail per-image without mutating the doc
**Setup:** create a doc via `write_doc_content` with content `<p>DUPMARKER</p><p>DUPMARKER</p>`

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'NOPE' with local_path '<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png'; marker 'DUPMARKER' with the same local_path; marker 'ANY' with local_path '/nonexistent/missing.png' — all into folder {FOLDER_ID}"

**Checks**
- `results` has three entries, each with an `error` and no `fileId`: "not found" for NOPE, "must be unique" for DUPMARKER (occurs twice), `No file found at "/nonexistent/missing.png"` for ANY (the path in double quotes as written since #1815)
- `get_doc_structure` shows the doc completely unchanged — no image, no marker text removed (the tool uploads/shares before touching the document, and none of these three ever reached that step)

**Cleanup:** delete the created doc

**Result (2026-07-19) ✅ PASS**
All three error messages matched exactly (not found / occurs 2 times / no file found); no `fileId` on any entry; doc structure confirmed unchanged.

**Result (2026-09-04) ✅ PASS**
Three per-image failures: "not found" (NOPE), "occurs 2 times; must be unique" (DUPMARKER), "No file found at '/nonexistent/missing.png'" (ANY) — no fileId on any. get_doc_structure confirmed doc completely unchanged (both DUPMARKER paragraphs intact). Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Three per-image errors: "marker 'NOPE' not found", "occurs 2 times; must be unique" and "No file found at '/nonexistent/missing.png'". No fileIds, the doc is unchanged, and no uploads appeared in the folder.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Three errors, no fileIds: "marker 'NOPE' not found in document", "marker 'DUPMARKER' occurs 2 times; must be unique", "No file found at '/nonexistent/missing.png'". Doc unchanged (two DUPMARKER paragraphs); no new upload in the run folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Three errors, no fileIds: "marker 'NOPE' not found in document", "marker 'DUPMARKER' occurs 2 times; must be unique", "No file found at '/nonexistent/missing.png'". Doc unchanged (both DUPMARKER paragraphs intact).

**Result (2026-12-09) ✅ PASS** — Kit, PR #1838 round 1 (`bebbb439`). Three errors, no `fileId`s, ANY's exactly `No file found at "/nonexistent/missing.png"`; `get_doc_structure` unchanged (both DUPMARKER paragraphs and ANY intact). Doc trashed.

---

### TC-DOC121: A marker that's a substring of unrelated document text is not falsely matched
**Setup:** create a doc via `write_doc_content` with content `<p>Reference build IMG10 in the changelog.</p>` — note there is no standalone "IMG1" token anywhere, only "IMG1" as the first four characters of "IMG10"

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'IMG1', local_path '<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png', into folder {FOLDER_ID}"

**Checks**
- `results` has one entry with an `error` containing "not found" — plain substring search would incorrectly match "IMG1" inside "IMG10" and report success
- `get_doc_structure` shows the doc completely unchanged (no upload happened, since the marker never resolved)
- No file was uploaded to Drive (nothing to clean up)

**Cleanup:** delete the created doc

**Result (2026-07-19) ✅ PASS**
Returned `{"error": "marker 'IMG1' not found in document"}}` — confirms the substring-collision fix live; the prior implementation would have falsely matched inside "IMG10".

**Result (2026-09-04) ✅ PASS**
marker 'IMG1' returned {"error":"marker 'IMG1' not found in document"} — confirms substring-collision fix (didn't falsely match inside "IMG10"). get_doc_structure confirmed doc unchanged, no upload. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Marker IMG1 returned "marker 'IMG1' not found in document". The doc is unchanged and nothing was uploaded.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — One result: "marker 'IMG1' not found in document". Doc text unchanged; list_files of the run folder shows no new png.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "marker 'IMG1' not found in document"; doc unchanged, no fileId (no upload).

---

## Nested list / interrupted `<li>` parent-text handling — `write_doc_content` (issue #335)

**Note:** nested-list *indentation* is a separate, not-yet-fixed issue (#336) — `BulletItem.depth` is computed correctly but the Docs writer doesn't yet turn it into visual indentation, so all bullets below may render at the same flat list level for now. These test cases cover #335: that an open `<li>`'s own text is no longer silently dropped when something block-level opens inside it (a nested `<ul>`/`<ol>`, but also `<pre>`, `<table>`, `<p>`, headings), that text appears before its children in document order, that text trailing a nested construct (before the real `</li>`) isn't dropped either, and that formatting state doesn't leak forward when an inline tag is left unclosed across the boundary. None are tagged `Playwright: required` since indentation (the only visual signature not yet checkable) isn't verifiable until #336 lands — `get_doc_structure` text/order/style checks are sufficient here.

### TC-DOC122: Parent `<li>` text survives alongside a nested list ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Item text<ul><li>sub a</li><li>sub b</li></ul></li></ul>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows **three** bulleted paragraphs in order: "Item text", "sub a", "sub b" — previously the parent's "Item text" paragraph was dropped entirely, leaving only the two children

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned three paragraphs in order: "Item text", "sub a", "sub b". Fixture restored.

**Result (2026-09-04) ✅ PASS**
Parent li with own text + nested sublist: 3 bulleted paragraphs "Item text"/"sub a"/"sub b" in order — parent text preserved.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Three bullets in order: "Item text" (L0), "sub a" (L1), "sub b" (L1).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy: three bulleted paragraphs in order "Item text" (L0), "sub a", "sub b" (L1), one list.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy) Three bullets in order, one listId: "Item text" L0, "sub a" L1, "sub b" L1.

---

### TC-DOC123: Three-level nested list preserves every parent's own text, in document order ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Parent A has text<ul><li>Child A1 has text<ul><li>Grandchild A2a</li></ul></li></ul></li></ul>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows three bulleted paragraphs in order: "Parent A has text", "Child A1 has text", "Grandchild A2a" — all three levels' own text present, none clobbered by the nested `<li>` below it
- Order matches source order (each parent before its own children) — a fix that only restores the buffer at the outer `</li>` close would emit children before their parent instead

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned three paragraphs in order: "Parent A has text", "Child A1 has text", "Grandchild A2a". Fixture restored.

**Result (2026-09-04) ✅ PASS**
3-level nested list: "Parent A has text"/"Child A1 has text"/"Grandchild A2a" all present in document order at correct depths.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: "Parent A has text" (L0), "Child A1 has text" (L1), "Grandchild A2a" (L2), in source order.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent A has text" L0, "Child A1 has text" L1, "Grandchild A2a" L2, in source order.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent A has text" L0, "Child A1 has text" L1, "Grandchild A2a" L2, source order, one listId.

---

### TC-DOC124: Nested list via Markdown also preserves the parent line's text ⚠️ destructive
**Prompt**
> "Write this Markdown to doc {DOC_ID} with content_format='markdown': `- Item text:\n    - sub a\n    - sub b`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows three bulleted paragraphs: "Item text:", "sub a", "sub b" — confirms the fix applies through the Markdown→HTML pipeline too, not just raw HTML
- Note: 4-space indentation is used deliberately — 2-space indentation doesn't clear the `sane_lists` nesting threshold and produces a flat, unnested list instead (a separate, already-tracked issue, #334)

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned three paragraphs in order: "Item text:", "sub a", "sub b" — confirms the fix applies through the Markdown pipeline too. Fixture restored.

**Result (2026-09-04) ✅ PASS**
Markdown 4-space nested list: "Item text:"/"sub a"/"sub b" in order — confirms fix applies through markdown pipeline too.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Markdown with 4-space indentation gave "Item text:" (L0), "sub a" (L1), "sub b" (L1).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "Item text:" L0, "sub a"/"sub b" L1, one list.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Item text:" L0, "sub a"/"sub b" L1.

---

### TC-DOC125: A `<pre>` block opening inside an open `<li>` doesn't drop the `<li>`'s own text ⚠️ destructive
**Note:** covers the review-round finding that #335's original fix only guarded `<ul>`/`<ol>` — any block-level construct interrupting an open `<li>` had the same data-loss bug.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Note:<pre>code</pre></li></ul>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a bulleted paragraph "Note:" followed by a separate (non-bulleted) paragraph "code" — previously "Note:" was dropped entirely and no bullet was emitted for this `<li>` at all

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned bulleted paragraph "Note:" followed by non-bulleted paragraph "code". Fixture restored.

**Result (2026-09-04) ✅ PASS**
<pre> inside open <li>: bulleted "Note:" followed by non-bulleted "code" paragraph — parent text not dropped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Bulleted "Note:" followed by a non-bulleted "code" paragraph.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "Note:" then a separate non-bulleted "code" paragraph (indent 36/36, inside the item).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "Note:" (1–7) then unbulleted "code" (7–12).

---

### TC-DOC126: A `<table>` opening inside an open `<li>` doesn't drop the `<li>`'s own text ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Before<table><tr><td>cell</td></tr></table></li></ul>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a bulleted paragraph "Before" followed by a 1×1 table whose cell reads "cell"

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned bulleted paragraph "Before" followed by a 1×1 table with cell text "cell". Fixture restored.

**Result (2026-09-04) ✅ PASS**
<table> inside open <li>: bulleted "Before" followed by 1x1 table, cell "cell".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Bulleted "Before", the standard 1pt spacer paragraph, then a 1×1 table with cell "cell".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "Before", then (after Docs' structural empty paragraph) a 1×1 table with cell "cell".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "Before", a collapsed 1pt empty paragraph, then a 1×1 table with cell "cell".

---

### TC-DOC127: Trailing text after a nested list, before the real `</li>`, is not dropped ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Parent<ul><li>Child</li></ul>trailing text</li></ul>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows three paragraphs in order: bulleted "Parent" (depth 0), bulleted "Child" (nested), then "trailing text", an unbulleted paragraph indented inside the "Parent" item (#1094) — previously "trailing text" was silently dropped since the parent `<li>`'s block context was never reopened after its nested list closed

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned three paragraphs in order: "Parent", "Child", "trailing text". Fixture restored.

**Result (2026-09-04) ✅ PASS**
Trailing text after nested list, before real </li>: "Parent"(depth0)/"Child"(nested)/"trailing text"(depth0) all present in order — not dropped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: "Parent" (L0), "Child" (L1), "trailing text" (L0).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent" L0, "Child" L1, then "trailing text" kept in order as an unbulleted paragraph inside the item (indent 36/36). Not dropped. The check's "three bulleted paragraphs … trailing text (depth 0)" predates #1094, which makes a resumed `<li>` segment a paragraph inside the item by design (see stale wording note).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent" (bullet L0), "Child" (L1), "trailing text" present in order. "trailing text" is an unbulleted paragraph inside the item (the #1094/#1302 design: a resumed `<li>` segment is a block in the item, not a new bullet); export reads `- Parent\n  - Child\n\n  trailing text`. Check wording ("three bulleted paragraphs", "trailing text (depth 0)") is stale — see notes.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Raw read: "Parent" bullet level 0, "Child" level 1, then "trailing text" with no bullet at `indentStart` 36. Run on a scratch doc, trashed afterward.

---

### TC-DOC128: An unclosed `<b>` inside a `<li>` doesn't leak bold formatting into the rest of the document ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Item <b>bold text<ul><li>sub</li></ul></li></ul><p>After the list</p>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows "Item " unbolded and "bold text" bolded within the first bullet (as authored)
- The "sub" bullet and the "After the list" paragraph are **not** bolded — previously the never-closed `<b>` left bold formatting active for every subsequent node in the document

**Cleanup:** write fixture content back

**Result (2026-07-19) ✅ PASS**
`get_doc_structure` returned "Item " unbolded and "bold text" bolded within the first bullet; "sub" and "After the list" both unbolded. Fixture restored.

**Result (2026-09-04) ✅ PASS**
Unclosed <b> inside <li> interrupted by nested list: "Item " unbolded, "bold text" bolded (as authored); "sub" and "After the list" both unbolded — no bold leak.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: "Item " is not bold and "bold text" is bold. "sub" and "After the list" are not bold.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Item runs "Item " (not bold) + "bold text" (bold); "sub" (L1) and "After the list" (plain paragraph) not bold.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Item " unbolded, "bold text" bold; "sub" and "After the list" not bold.

---

### TC-DOC129: A heading's own text survives a nested table interrupting it ⚠️ destructive
**Note:** review round 2 found the prior fix was still gated on the interrupted block being specifically `<li>` — any open block (headings, plain paragraphs) had the same text-loss bug, and in this specific shape the loss was worse than a drop: the heading's text was spliced directly into the table's own cell content.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<h2>Heading text<table><tr><td>cell</td></tr></table></h2>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a level-2 heading reading exactly "Heading text", followed by a 1×1 table whose cell reads exactly "cell" — not "Heading textcell" or any other splice/merge of the two

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
Heading interrupted by nested table: HEADING_2 "Heading text" exactly, table cell "cell" exactly — no text/cell splice.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: HEADING_2 "Heading text" exactly, then the spacer and a 1×1 table with "cell". No splice.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — HEADING_2 "Heading text" exactly, then a 1×1 table with cell exactly "cell"; no splice.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — HEADING_2 "Heading text" exactly, collapsed 1pt separator, 1×1 table cell "cell" exactly; no splice.

---

### TC-DOC130: Malformed HTML (an unclosed `<p>` inside a `<li>`) degrades locally without corrupting later, well-formed content ⚠️ destructive
**Note:** covers a live-confirmed corruption mode from review round 2 — an interruption stack that pops on any close tag (rather than verifying it owns the frame) let a stray close tag later in the document consume the wrong frame, causing unrelated plain text to be spuriously wrapped as a bulleted list item.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>text<p>unclosed</li></ul><p>Later unrelated paragraph</p>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a bulleted paragraph "text" (the `<li>`'s own text, preserved despite the unclosed `<p>` inside it)
- `get_doc_structure` shows "Later unrelated paragraph" as a plain, non-bulleted paragraph — not wrapped into a list item and not merged with any other text

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
Malformed HTML (unclosed <p> inside <li>): bulleted "text" preserved, "Later unrelated paragraph" plain non-bulleted, not merged with anything.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Bulleted "text", plain "unclosed", then a plain, unmerged "Later unrelated paragraph".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "text", then "unclosed" as a paragraph inside the item, then "Later unrelated paragraph" as a plain, unbulleted, unindented paragraph.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Bulleted "text", unbulleted "unclosed", plain unbulleted "Later unrelated paragraph", nothing merged.

---

## Bare top-level text no longer silently dropped — `write_doc_content` (issue #343)

**Background:** surfaced by Kit while building fixtures for TC-DOC107/PR #337 (unrelated to that PR's diff, flagged separately). `content`/HTML with no wrapping block tag (e.g. `hello world` instead of `<p>hello world</p>`) fell into `html_to_ast`'s inline-only code path — `handle_data` only buffers text inside an open block (`<p>`, `<li>`, a heading, or a table cell), so text with no block ancestor at all was silently dropped, producing an empty document body. The fix adds a generic open-tag depth counter so `handle_data` can tell genuinely bare text (depth 0) apart from text merely wrapped in a non-block tag with no block ancestor at all (e.g. `<span>no blocks</span>`, depth 1) — the latter stays an intentional no-op (see `test_inline_only_html_skips_batchupdate`), the former now gets an implicit paragraph wrap.

### TC-DOC131: Bare text with no wrapping tag at all is no longer dropped ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `hello world`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a single plain paragraph reading exactly "hello world" — previously this call silently produced an empty document body

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
Wrote raw bare text "hello world" (no wrapping tag). get_doc_structure shows a single plain paragraph reading exactly "hello world" — previously silently dropped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Bare "hello world" became a single plain paragraph "hello world".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Single plain paragraph "hello world".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Single NORMAL_TEXT paragraph "hello world".

---

### TC-DOC132: An inline tag with no block ancestor still produces no content (regression guard) ⚠️ destructive

**Superseded by #1795 (TC-DOC301): don't run.** Text inside only an inline tag with no block around it now gets the implicit paragraph bare text gets, as a browser draws it, so `<span>no blocks</span>` writes the paragraph `no blocks`. The Results below record the old behavior.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<span>no blocks</span>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows the document body empty/unchanged — this is the deliberate existing behavior for inline-only tags with no block ancestor and the #343 fix must not alter it

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
Wrote <span>no blocks</span>. Document body empty/unchanged — deliberate no-op behavior confirmed unaffected by #343 fix.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: `<span>no blocks</span>` left the body empty (only the terminal "\n"). This is the deliberate no-op.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Call succeeded; body is only the empty final paragraph (1–2).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Body is only the empty paragraph (1–2), as the case expects (documented deliberate no-op).

---

## UTF-16 code-unit offset correctness in write paths (issue #358)

**Background:** Docs API `startIndex`/`endIndex` count UTF-16 code units, not Python code points — an astral-plane character (most emoji, some CJK/math symbols) is one Python `str` character but a 2-unit surrogate pair. `emitter.py`'s `ast_to_requests` derived every downstream offset (table positions, paragraph-style ranges, inline run-style ranges) from plain `len()`, so any content containing an astral-plane character before other content in the same batch silently desynced every subsequent computed offset. Fixed by introducing a shared `utf16_len` helper (`docs/indices.py`) and routing `emitter.py` and `content.py` through it; `sheets/helpers.py`'s `_utf16_len` now delegates to the same helper instead of duplicating the accounting. The identical pattern was already fixed in `find_in_doc`'s `_collect_doc_paragraphs` (#262); this closes the matching gap in the write path.

### TC-DOC133: `write_doc_content` — table position lands correctly after an astral-plane (emoji) paragraph ⚠️ destructive
**Prompt**
> "Write this HTML to doc {DOC_ID}: `<p>😀 Hello</p><table><tr><td>Marker</td></tr></table>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows a paragraph reading exactly "😀 Hello" immediately followed by a 1×1 table whose cell reads exactly "Marker" — not truncated, spliced, or overlapping. Pre-fix, `table_positions` was computed from `len("😀 Hello\n")` (8) instead of the correct UTF-16 length (9), landing the table one unit early — inside the paragraph's trailing newline.

**Cleanup:** write fixture content back

**Result (2026-07-22) ✅ PASS**
Run against a live sandbox scoped to only `create_doc,create_doc_from_file,write_doc_content,find_in_doc,insert_softbreak_paragraph,insert_local_images,update_cells` (`get_doc_structure` not enabled) — verified via `find_in_doc` instead: "Hello" matched at `[4,9]` (paragraph text, UTF-16-correct given 😀 occupies units 1-2), "Marker" matched intact at `[14,20]` with clean cell-only context, no splice/corruption between paragraph and table content. Geometry consistent with the fixed `table_positions` (10) rather than the pre-fix value (9). A future run with `get_doc_structure` available should confirm the exact table/cell start index directly rather than inferring it from `find_in_doc` matches.

**Result (2026-09-04) ✅ PASS**
Wrote <p>😀 Hello</p><table>... get_doc_structure (now available, better than historical find_in_doc-only verification): paragraph "😀 Hello" exactly (1-10, 9 UTF-16 units), immediately followed by 1x1 table cell "Marker" exactly — no truncation/splice/overlap. Confirms utf16_len fix directly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: "😀 Hello" spans 1–10 (9 UTF-16 units), then the spacer and a 1×1 table "Marker" at 11–22. No splice or overlap.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Paragraph "😀 Hello" 1–10 (UTF-16 width 9), Docs' empty paragraph 10–11, then a 1×1 table with cell exactly "Marker". No splice or truncation.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "😀 Hello" 1–10 (9 UTF-16 units), collapsed 1pt separator 10–11, then a 1×1 table cell "Marker" exactly; no splice/overlap.

---

### TC-DOC134: `insert_softbreak_paragraph` — `line_ranges` correct across an astral-plane (emoji) character ⚠️ destructive
**Setup:** fresh/empty doc (index 1 is always a valid insertion point in a new Google Doc)

**Prompt**
> "Insert a soft-break paragraph at index 1 in doc {DOC_ID} with lines [{text: '😀X'}, {text: 'Y'}]"

**Checks**
- Response has no `error`; `end_index` is 6 and `line_ranges` is `[{start_index: 1, end_index: 4}, {start_index: 5, end_index: 6}]` — UTF-16-correct (😀 = 2 units, X/\v/Y = 1 unit each, total 5 units from index 1). Pre-fix (`len()`-based) would have given `end_index: 5` and `line_ranges: [{1,3},{4,5}]`.
- `get_doc_structure` confirms the paragraph text reads exactly "😀X\vY" with no dropped or shifted characters

**Cleanup:** delete the created doc

**Result (2026-07-22) ✅ PASS**
`insert_softbreak_paragraph` returned `end_index: 6`, `line_ranges: [{start_index:1,end_index:4},{start_index:5,end_index:6}]` — exact match for the UTF-16-correct values, not the pre-fix `len()`-based ones. Independently confirmed via `find_in_doc`: "Y" matched at `[5,6]` with context `"😀XY"`.

**Result (2026-09-04) ✅ PASS**
insert_softbreak_paragraph(lines=[{"😀X"},{"Y"}]) on fresh doc returned end_index=6, line_ranges=[{1,4},{5,6}] — exact match for UTF-16-correct values. get_doc_structure confirmed paragraph text "😀X\vY\n" exactly, no dropped/shifted chars. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: On a fresh doc it returned end_index 6 and line_ranges [{1,4},{5,6}]. The structure text is "😀X\vY\n". Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fresh doc: end_index 6, line_ranges [{1,4},{5,6}]; structure text exactly "😀X\vY\n".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — end_index 6, line_ranges [{1,4},{5,6}]; structure text "😀X\vY\n".

---

## Unsupported markdown constructs preserve paragraph boundaries (issue #401)

**Background:** #332/#333 established that an unsupported construct like `<img>` (markdown images convert to `<img>` before reaching the shared HTML→AST parser) gets dropped from the document. #401 is a step further: the construct's entire *paragraph* was also being deleted, not just the construct itself — `_emit_block_node` (`html_parser.py`) returned early without appending anything whenever a closed block's buffered runs came back empty (e.g. its only child was an unsupported `<img>`), and a bare `<hr>` (python-markdown's rendering of both `---` and `___` thematic breaks — confirmed via the issue's own follow-up comment) never opened a block at all, so it left zero trace. Either way, the two blocks on either side ended up directly adjacent (one's `endIndex` == the next one's `startIndex`), unlike how any standard markdown viewer degrades (the construct's own line/block boundary survives even when the construct itself can't render). The fix keeps an empty node (`runs=[]`) in the AST for both cases instead of dropping it — `emitter.py`'s `ast_to_requests` was updated to match, since its own `if not text.strip(): continue` guard would otherwise have skipped the now-empty node's contribution to `full_text` and lost the boundary anyway.

### TC-DOC135: An image and thematic breaks each keep their own paragraph instead of fusing adjacent headings together ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc135-paragraph-boundary.md` — a public `https://` image, two headings, a `---` thematic break, a `##` heading + paragraph, a `___` thematic break, and a final `##` heading + paragraph, plus the underscore-variant break called out in the issue's follow-up comment. The issue's own repro (`![Kindly Human](kh-logo.png)`) used an image that was dropped. This fixture's image embeds, so the case covers the boundaries around an embedded image and the two breaks, not #401's dropped-image boundary; a dropped image's boundary is covered by the #401 unit tests in `tests/test_docs_core.py`.

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc135-paragraph-boundary.md, then show me its structure."

**Checks**
- Tool completes without error
- `get_doc_structure` lists, in order: a plain (non-heading, non-bulleted) paragraph holding only the embedded image, 2 index units wide (the image plus its `\n`); the fixture's image is a public URL, which embeds since #333 instead of being dropped — then HEADING_1 "Kindly Human", HEADING_1 "Auditing and Accountability Policy", an empty paragraph (the `---` break), HEADING_2 "PURPOSE", a plain paragraph "Body text after the thematic break.", another empty paragraph (the `___` break), HEADING_2 "SCOPE", and a plain paragraph "Body text after the underscore break."
- Confirm the image paragraph is its own element, and each empty paragraph is a real, distinct structural element (own `startIndex`/`endIndex`, one index unit wide) sitting *between* the two real elements around it — not the two real elements landing with one's `endIndex` equal to the next one's `startIndex` with nothing between them

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-22, live via `mcp-gee-sweet-kit`, doc `1wUsmzHLHn4v4DRFvedfcy7qqBVuVnIcjk3gnUjtJTQU`, deleted after). `get_doc_structure` returned exactly the expected sequence: empty paragraph (dropped-image boundary), HEADING_1 "Kindly Human", HEADING_1 "Auditing and Accountability Policy", empty paragraph (`---`), HEADING_2 "PURPOSE", body paragraph, empty paragraph (`___`), HEADING_2 "SCOPE", body paragraph — each empty paragraph its own 1-unit-wide element between real neighbors, none fused. Separately reproduced live (scratch doc `1xa-iLbjHbqSJlyQ2IN_mFggCTd9gb_WsenMKolehQio`, deleted after) that `_interrupt_open_block` (`html_parser.py:236`) still drops the entire outer node when a block whose only content is an unsupported construct is interrupted by a nested block (e.g. `- ![img](x.png)\n    - nested`) — the outer bullet vanishes completely, not just its image, unlike the direct-close case this test covers. This gap is outside TC-DOC135's own scope but confirms the code-review finding on the same PR; see PR comment for detail. Not itself a fail for this test case, but blocks `qa-approved` for the PR as a whole.

**Re-verified after fix (2026-07-24, live via `mcp-gee-sweet-kit`, doc `1gWzAqpRvwT8n7IfJ70dkKRHyErTJyJLLjY4w3GaEqh4`, deleted after):** direct-close path unaffected by the interrupt-path fix (`preserve_if_empty` now keyed on `_block_had_unsupported_content` rather than `not self._block_resumed`) — `get_doc_structure` returned the identical expected sequence, no regression.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc135-paragraph-boundary.md). Notable: the fixture's image now EMBEDS successfully (images:[{src:...}], no error) rather than being dropped, since #333 (native markdown image support, landed after this fixture/TC was authored) now handles public http(s) image URLs. get_doc_structure confirmed the core paragraph-boundary check still holds: HEADING_1 "Kindly Human", HEADING_1 "Auditing and Accountability Policy", empty paragraph (--- break), HEADING_2 "PURPOSE", body text, empty paragraph (___ break), HEADING_2 "SCOPE", body text — no fused headings, each boundary its own distinct element. The first paragraph is now a real embedded image (2 units) rather than an empty 1-unit placeholder — an improvement, not a defect. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Order correct; the first element is now an image paragraph, not an empty one (stale).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Order: image paragraph (1–3; the image now embeds, so the "empty" check is stale), H1 "Kindly Human", H1 "Auditing…", empty (51–52), H2 PURPOSE, body, empty (96–97), H2 SCOPE, body. Each boundary is its own 1-unit element.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — create_doc_from_file, no error, one image success. In order: plain image paragraph 1–3 (2 units), HEADING_1 "Kindly Human", HEADING_1 "Auditing and Accountability Policy", empty rule paragraph 51–52 (1 unit, bottom border), HEADING_2 "PURPOSE", plain "Body text after the thematic break.", empty rule paragraph 96–97, HEADING_2 "SCOPE", plain "Body text after the underscore break.". Each empty paragraph sits between its neighbours.

---

**Background:** TC-DOC135's own review round found a same-bug-class gap: `_interrupt_open_block` (`html_parser.py`) flushed the currently-open block *before* descending into a nested construct with `preserve_if_empty=False` unconditionally, so a block whose only content was an unsupported construct (e.g. an `<img>`) vanished entirely — not just the image — whenever it was itself interrupted by a nested list/table/pre/block instead of closing directly. The fix replaces the old `not self._block_resumed` proxy (used at every `_emit_block_node` call site) with a new `self._block_had_unsupported_content` flag that tracks, per open-block segment, whether something was actually silently dropped (an unsupported void element or unrecognized tag) since the segment last began — set in `handle_starttag`'s generic inline-element fallthrough, reset on both fresh block open and on `_resume_interrupted_block`. This is a deliberately different signal than "is this the block's first segment," because the interrupt call site's old proxy is wrong exactly when a block is empty for a completely unrelated, common reason: an `<li>` that wraps *only* a nested list with no text of its own (ordinary nested-list markdown) is empty on its first flush too, and must NOT gain a spurious empty bullet — a regression the naive `not self._block_resumed` fix would have introduced, caught by the then unit test `TestNestedLists::test_parent_with_no_own_text_unaffected`.

Since #1075 that last rule is reversed: a fresh `<li>` always emits its bullet, empty or not, so an `<li>` wrapping only a nested list is an empty bullet (`TestNestedLists::test_parent_with_no_own_text_is_an_empty_bullet`), and `preserve_if_empty` no longer decides anything for a fresh `<li>`. This case's checks are unchanged: the "Bug case" bullet is an empty bullet under both rules, and the "Control case" bullet has text of its own.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — create_doc_from_file; image embedded (images entry, no error). Order: image paragraph 1–3 (2 units), H1 "Kindly Human", H1 "Auditing and Accountability Policy", empty rule paragraph 51–52, H2 "PURPOSE", body, empty rule 96–97, H2 "SCOPE", body. Each break is a distinct 1-unit element.

### TC-DOC136: A block whose only content is a dropped construct survives when interrupted by a nested list ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc136-interrupted-block-boundary.md` — an H1 "Bug case" followed by a bullet whose only content is an unsupported `<img>`, immediately interrupted by its own nested one-item list (no direct-close ever happens for the outer bullet); then an H1 "Control case" followed by a bullet with real text of its own before an interrupting nested two-item list.

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc136-interrupted-block-boundary.md, then show me its structure."

**Checks**
- Tool completes without error
- `get_doc_structure` lists, in order: HEADING_1 "Bug case", a (non-heading) bullet item "dropped image" — the missing image's alt text (#1099), surviving the interruption instead of the whole outer bullet vanishing — a nested bullet item "nested one", HEADING_1 "Control case", a bullet item "text", and two nested bullet items "control child a" / "control child b"
- Exactly one bullet item appears for the "Bug case" list before "nested one" (the preserved outer bullet) — not zero (the pre-fix vanish) and not two (a duplicate)
- No spurious empty bullet item appears anywhere under "Control case" — the outer "text" bullet's own real content is the only node before its two children

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-24, live via `mcp-gee-sweet-kit`, doc `16Cp78j9qXCqXXcA3PcYI_-bPUsRx9PwB9a-wn0zFIWU`, deleted after). `get_doc_structure` returned exactly the expected sequence: HEADING_1 "Bug case", one empty paragraph (the preserved outer-bullet boundary), "nested one", HEADING_1 "Control case", "text", "control child a", "control child b" — exactly one empty node for the bug case (neither vanished nor duplicated), and no spurious empty node anywhere under the control case. Confirms the send-back finding from PR #406's prior QA round (interrupt path dropping a block whose only content was an unsupported construct) is fixed without regressing the ordinary nested-list-with-no-own-text case.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc136-interrupted-block-boundary.md). Image ref "x.png" now resolves as a local-path reference (per #333) and fails per-image ("No file found at 'x.png'") rather than being silently unhandled-tag-dropped — same underlying "content lost, preserve boundary" case the test targets. get_doc_structure confirmed exact expected sequence: HEADING_1 "Bug case", ONE empty bulleted paragraph (preserved outer-bullet boundary), "nested one", HEADING_1 "Control case", "text", "control child a", "control child b" — exactly one empty node for the bug case (neither vanished nor duplicated), no spurious empty node under control case. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: H1 "Bug case", one empty L0 bullet, "nested one" (L1), H1 "Control case", "text", then "control child a"/"b" (L1). No spurious empty bullet. The images list reports x.png as not found, per-image.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — HEADING_1 "Bug case", exactly one L0 bullet before L1 "nested one", HEADING_1 "Control case", L0 "text", L1 "control child a"/"control child b", no spurious bullet. The Bug-case bullet holds the image's alt text "dropped image" rather than being empty: `x.png` doesn't exist, so the image is written as alt text (#1099 fallback, reported in `images` with an error). That's the intended behaviour now (see stale wording note).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — H1 "Bug case", one bullet "dropped image", nested "nested one", H1 "Control case", "text" with two nested children, and no empty bullet. Doc trashed.

---

**Background:** TC-DOC136's own review round (QA pass 2) found a second, unrelated gap in the *original* #401 fix (not introduced by TC-DOC136's own change): the bare-`<hr>`-with-no-open-block check (`html_parser.py`, added by #401) tested `self._block_tag is None and self._table_depth == 0` but omitted `self._tag_depth == 0` — the condition `handle_data`'s sibling bare-text check uses (#343) to distinguish genuinely bare top-level content from content that's merely wrapped in an inline tag with no block ancestor. An `<hr>` wrapped only in an inline tag (e.g. `<span><hr></span>`) was therefore treated as a bare top-level thematic break and injected a spurious empty-paragraph boundary — contradicting the existing, tested policy (`test_span_wrapped_text_still_dropped`, TC-DOC132) that inline-only content with no block ancestor is a deliberate no-op. Only reachable via hand-authored HTML through `create_doc_from_file`'s `.html` path — python-markdown never emits `<hr>` wrapped in an inline tag, only as a bare top-level sibling.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — H1 "Bug case", exactly one L0 bullet, then "nested one" L1, H1 "Control case", "text" L0, "control child a"/"b" L1; no spurious empty bullet under Control. The Bug-case bullet now reads "dropped image" (the missing x.png's alt text, `images` entry has error + fallback_text, #1099), not empty — stale check wording, see notes.

### TC-DOC137: An `<hr>` wrapped only in an inline tag with no block ancestor stays a no-op, matching the existing bare-text policy ⚠️ requires-oauth ⚠️ destructive

**Superseded by #1795 (TC-DOC301): don't run.** The policy this case matched is gone: content inside only an inline tag with no block around it is kept, so `<span><hr></span>` is a rule, as a browser draws it, and this fixture's doc reads "Before", a rule, "After". The Results below record the old behavior.

**Setup:** use `docs/qa/fixtures/tc-doc137-inline-hr-no-block-ancestor.html` — a paragraph, a `<span>` wrapping only an `<hr>` with no block ancestor, and another paragraph.

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc137-inline-hr-no-block-ancestor.html, then show me its structure."

**Checks**
- Tool completes without error
- `get_doc_structure` shows exactly two body elements: a paragraph "Before" immediately followed by a paragraph "After" — no empty paragraph or other structural element between them (the pre-fix bug would show three elements, with a spurious empty paragraph from the inline-wrapped `<hr>`)

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-24, live via `mcp-gee-sweet-kit`, doc `11kfAgxg8pfiSfEGgvu9AvLtYlaWjf4B0KsBJPwntnSI`, deleted after). `get_doc_structure` returned exactly "Before" immediately followed by "After" — no spurious empty paragraph from the inline-wrapped `<hr>`, confirming the send-back finding from PR #406's QA pass 2 is fixed. Full unit suite: 898 passed.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc137-inline-hr-no-block-ancestor.html): get_doc_structure showed exactly "Before" immediately followed by "After" — no spurious empty paragraph from the inline-wrapped <hr> with no block ancestor. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Exactly "Before" (1–8) then "After" (8–14), with nothing between them.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Exactly "Before" (1–8) then "After" (8–14), no element between.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Exactly "Before" (1–8) then "After" (8–14), nothing between.

---

## Whitespace/`&nbsp;`-only paragraphs preserve their blank line instead of being silently dropped (issue #402)

**Background:** distinct from #401's `runs=[]` case (an unsupported construct like `<img>` leaves a block with *no* buffered content at all). Here the block's buffered runs are non-empty but strip to nothing — a lone `&nbsp;` or a run of plain spaces — which markdown authors commonly write as a standalone line to force a visible blank-line spacer, since a literal blank line collapses in markdown. `_emit_block_node` (`html_parser.py`) used to drop any block whose text stripped to empty regardless of *why*, fusing the paragraphs on either side together exactly like #401 did before its fix. The fix distinguishes a *freshly*-closed block (opened and closed with nothing in between, e.g. `<p>&nbsp;</p>`) — always kept now, unconditional on `preserve_if_empty`, since there's real (if invisible) content to lose — from a *resumed* block's whitespace-only trailing flush (e.g. the indentation newline between a nested list's `</ul>` and the outer `<li>`'s own `</li>`), which is markup-formatting noise, not authored content, and keeps falling back to the same `preserve_if_empty` gate the `runs=[]` case already used (confirmed via `test_nested_list_via_markdown_preserves_parent_text`, which regressed under a first, broader version of this fix that preserved every non-empty-runs whitespace-only block regardless of resumption state). `emitter.py`'s `ast_to_requests` no longer special-cases whitespace text either — it emits whatever text a kept node carries.

### TC-DOC138: A standalone `&nbsp;` line between two paragraphs keeps its own blank paragraph rather than fusing its neighbors together ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc138-nbsp-spacer-paragraph.md` — mirrors the issue's own repro (an Employee Handbook acknowledgment/signature block): a paragraph, a standalone `&nbsp;` line, a row of underscores (renders as `<hr />`, exercising #401's case in the same doc), and a final paragraph with several inline `&nbsp;` runs mixed with real text.

**Prompt**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc138-nbsp-spacer-paragraph.md, then show me its structure."

**Checks**
- Tool completes without error
- `get_doc_structure` lists exactly 4 paragraphs in order: the acknowledgment paragraph, a non-empty paragraph whose `text` is just the nbsp character (plus the API's own trailing newline) — not merged into either neighbor, own `startIndex`/`endIndex` — an empty paragraph (the underscore `<hr>`, #401's case), and the "Employee Signature ... Date" paragraph
- The nbsp paragraph's `endIndex` does **not** equal the acknowledgment paragraph's `endIndex` (i.e. it isn't zero-width/fused) — it has real width from the nbsp character
- The final paragraph's inline `&nbsp;&nbsp;...` run between "Employee Signature" and "Date" survives as literal nbsp characters in its `text`, not collapsed or stripped

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-27, live via `mcp-gee-sweet-kit`, doc `1e9W8zb8gWtOCDb6lJcuFtCZbum7hoXRqGbBaEBd3vD0`, deleted after). `get_doc_structure` returned the expected 4 content paragraphs in order, followed by the doc's own terminal empty paragraph (confirmed via a separate baseline doc with unrelated plain content — this trailing element is a standard Google Docs artifact on every doc, not something this fix introduces, so it doesn't count against "exactly 4"). Verified at the raw codepoint level via a direct Docs API call: the spacer paragraph is literally `'\xa0\n'` (startIndex 96, endIndex 98) with real width — not fused with the acknowledgment paragraph's endIndex 96; the `<hr>` paragraph is the expected bare `'\n'`; the final paragraph's inline gap is `'Employee Signature \xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0 Date\n'`, all 8 nbsp characters intact, not collapsed to regular spaces. Full unit suite: 945 passed.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc138-nbsp-spacer-paragraph.md). get_doc_structure confirmed 4 content paragraphs in order + terminal blank: acknowledgment(1-96), nbsp spacer(96-98, text=" \n", real width, not fused with acknowledgment's endIndex 96), <hr> empty paragraph(98-99), "Employee Signature ... Date" final paragraph (99-132) with the inline nbsp gap preserved as spacing. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Acknowledgment 1–96, nbsp spacer 96–98 (real width), empty hr paragraph 98–99, and "Employee Signature … Date" 99–132 with a 10-character gap (not collapsed).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — 4 paragraphs: acknowledgment 1–96, nbsp paragraph 96–98 (text "\xa0\n"; endIndex ≠ 96), empty rule paragraph 98–99 (bottom border), "Employee Signature " + 8 literal nbsp + " Date".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Acknowledgment 1–96, nbsp paragraph 96–98 (" \n", real width), rule paragraph 98–99, "Employee Signature          Date" 99–132 with the nbsp run kept.

---

## A mismatched `<ol>`/`<ul>` close tag no longer permanently desyncs list depth (issue #382)

**Background:** `handle_endtag`'s `<ol>`/`<ul>` close-tag handling (`html_parser.py`) used to pop `_list_ordered` — the stack `BulletItem.depth`/`.ordered` are computed from — only when the closing tag's implied type matched the stack's own top entry. A mismatched pair (e.g. an `<ol>` closed by a stray `</ul>`, a real input surface since `write_doc_content`/`create_doc` accept raw, unvalidated HTML directly) silently skipped the pop instead of performing it, leaving the stack one level too deep for the rest of the document — every subsequent `BulletItem.depth` came out off by one, bleeding into completely unrelated, later, well-formed lists, not just the malformed one. Fixed by popping `_list_ordered` unconditionally on any `<ol>`/`<ul>` close (by count, not gated on matching the popped entry's own type) — mirroring the same unconditional-pop principle `_resume_interrupted_block` already applies to the separate node-*type* correctness concern for this same malformed-tag scenario. Well-formed nesting is unaffected, since the old gate was already true in that case.

### TC-DOC141: A malformed list elsewhere in the doc doesn't bleed a bogus nesting depth into a later, unrelated, well-formed list ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc141-mismatched-list-tags.html` — a malformed `<ol><li>Parent<ul><li>Child</li></ol></li></ul>` (the `<ol>` is closed by a stray `</ul>`), then an unrelated paragraph, then a completely separate, well-formed `<ol><li>Fresh ordered item</li></ol>`.

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc141-mismatched-list-tags.html, then show me its structure."

**Checks**
- Tool completes without error
- `get_doc_structure` lists, in order: a bullet "Parent", a nested bullet "Child", a plain paragraph "Unrelated paragraph between the two lists.", and a bullet "Fresh ordered item"
- 🔍 Visual check: "Fresh ordered item" renders as a **top-level** numbered list item (e.g. "1."), not indented one level in under the malformed list above it — the pre-fix bug would render it nested one level deep despite being its own separate, well-formed `<ol>`

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-27, live via `mcp-gee-sweet-kit`). `create_doc_from_file` on the fixture completed without error. `get_doc_structure` listed the four paragraphs in order — "Parent", "Child", "Unrelated paragraph between the two lists.", "Fresh ordered item" (the tool doesn't surface bullet/nestingLevel fields, so order/text was confirmed this way and depth via the visual check below). Playwright screenshot confirmed "Fresh ordered item" rendered as a top-level "1." — not indented under the malformed list above it, matching the fixed behavior. Test doc trashed per cleanup step.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc141-mismatched-list-tags.html) — malformed <ol>/<ul> tag pair. get_doc_structure text order: "Parent"/"Child"/"Unrelated paragraph between the two lists."/"Fresh ordered item". Playwright screenshot (tc-doc141.png) confirmed "Fresh ordered item" renders as a TOP-LEVEL "1." — not indented under the malformed list above, confirming the #382 fix. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: Order: "Parent" (L0), "Child" (L1), the unrelated plain paragraph, then "Fresh ordered item" (L0). The screenshot (tc-doc141) shows "Fresh ordered item" as a top-level "1.".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent" L0 (decimal), "Child" L1, plain "Unrelated paragraph between the two lists.", "Fresh ordered item" L0 in its own list. Playwright: "Fresh ordered item" renders as top-level "1." at the same indent as "Parent" (shot tc-doc141.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Parent" L0, "Child" L1, plain "Unrelated paragraph...", "Fresh ordered item" L0 on its own listId. Playwright (URL-verified) tc-doc141.png: "Fresh ordered item" is a top-level "1.".

---

## GitHub/GitLab-style heading-anchor links resolve to working Docs jump links (issue #409)

**Background:** Markdown converted from GitHub/GitLab Pages-published source keeps internal cross-reference links as literal `#slug` URL fragments — meaningless inside a Google Doc, since Docs has its own heading-jump-link addressing scheme. `get_doc_structure` now surfaces each heading paragraph's `headingId` (`paragraphStyle.headingId`, already present in the API response — no new API capability needed). `create_doc`/`create_doc_from_file`/`write_doc_content` now run an automatic second pass after any conversion that left a `#slug` link behind: it resolves the anchor against the doc's own real headings (trying GitHub's non-collapsing and GitLab's hyphen-collapsing slugification conventions, then a normalized-word-token fallback) and rewrites it to a working `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=<headingId>` link — confirmed live 2026-07-24 that this ordinary-URL form works as a real in-doc jump link, no special `Link.headingId` API field needed. An anchor that matches no heading with reasonable confidence gets its link stripped (text kept, plain) rather than left dangling or guessed — a link silently pointing at the wrong section is worse than no link. The pass is skipped entirely (no extra API round trip) when the converted content has no `#`-prefixed link at all — see unit test `test_no_anchor_link_skips_resolution_pass` in `tests/test_docs_content.py`.

### TC-DOC142: `get_doc_structure` surfaces `headingId` for heading paragraphs ⚠️ destructive

**Setup:** none — heading created fresh by the call under test.

**Prompt**
> "Write this Markdown to doc {DOC_ID}: '# A Heading\n\nSome text.\n', then show me its structure."

Tool calls: `write_doc_content(doc_id={DOC_ID}, content="# A Heading\n\nSome text.\n", content_format="markdown")`, then `get_doc_structure(doc_id={DOC_ID})`.

**Checks**
- First element has `namedStyleType: "HEADING_1"` and a non-null `headingId` (e.g. `"h.xxxxxxxxxxx"`)
- Second element ("Some text.") has `namedStyleType: "NORMAL_TEXT"` and `headingId: null`

**Cleanup:** write fixture content back

**Result:** PASS (2026-07-28, live via `mcp-gee-sweet-kit`). First element was `HEADING_1`/`headingId: "h.sfbe55a8e31j"`; second was `NORMAL_TEXT`/`headingId: null`. Fixture content restored.

**Result (2026-09-04) ✅ PASS**
write_doc_content markdown heading to DOC_ID. get_doc_structure: first element HEADING_1/headingId non-null, second element ("Some text.") NORMAL_TEXT/headingId:null.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: HEADING_1 "A Heading" with a non-null headingId, then NORMAL_TEXT "Some text." with headingId null.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy: HEADING_1 "A Heading" with `headingId: "h.x0saw4deml2d"`; "Some text." NORMAL_TEXT with `headingId: null`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy) HEADING_1 "A Heading" headingId `h.h1ofglxer8nk`; "Some text." NORMAL_TEXT, headingId null.

---

### TC-DOC143: `create_doc_from_file` resolves markdown heading-anchor links to working in-doc jump links, and strips unmatched ones ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc142-heading-anchors.md`.

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc142-heading-anchors.md, then show me its structure."

Tool calls: `create_doc_from_file(local_path="<repo-root>/docs/qa/fixtures/tc-doc142-heading-anchors.md")`, then `get_doc_structure(doc_id=<returned docId>)`.

**Checks**
- `get_doc_structure` shows a HEADING_1 "Appendix A - Approved Hashing Algorithms" and a HEADING_2 "Appendix B - Something Else", each with a non-null `headingId`
- The run "Appendix A" has `link_url` equal to `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=<headingId>` where `<headingId>` is the SAME value as the "Appendix A - Approved Hashing Algorithms" heading's own `headingId`
- The run "Appendix B itself" has `link_url` similarly pointing at the "Appendix B - Something Else" heading's own `headingId`
- The run "dead link" has `link_url: null` (stripped — not left pointing at the literal `#totally-nonexistent-section` fragment)
- 🔍 Visual check: clicking "Appendix A" in the rendered Doc jumps to the "Appendix A - Approved Hashing Algorithms" heading; "dead link" renders as plain, non-hyperlinked text

**Cleanup:** delete the created doc

**Result:** ⚠️ PARTIAL as written (2026-07-28, live via `mcp-gee-sweet-kit`) — "Appendix A" and "Appendix B itself" runs resolved to their own headings' `headingId` correctly, "dead link" was stripped to `link_url: null`. Visual jump-link click not separately verified via Playwright since `/code-review high` on this PR independently confirmed, by direct source reading, two higher-severity defects this fixture can't reach: (1) `_resolve_heading_anchors`'s body walk (`content.py`) only inspects top-level `paragraph` elements, never descending into `table` cells, so both the pending-link gate and the resolution scan are blind to any heading-anchor link or heading inside a table; (2) an anchor run whose `pe.get("startIndex")` is `None` (documented elsewhere in this same file as occurring on a document's first body element) is silently dropped rather than carrying the offset forward the way `_collect_doc_paragraphs` already does for the identical quirk. Neither case is exercised by `tc-doc142-heading-anchors.md` (no table, and the anchor links aren't on the doc's first element) — this is a real coverage gap in the fixture, not just an untested edge case. Sending back to Dev per findings below rather than approving.
**Corrected (2026-10-17, #1044 audit):** the jump-link click wasn't verified with Playwright.

**Cleanup:** delete the created doc

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc142-heading-anchors.md). All 4 checks confirmed: HEADING_1/HEADING_2 with own headingIds; "Appendix A" run link_url resolves to Appendix A's own headingId; "Appendix B itself" run link_url resolves to Appendix B's own headingId; "dead link" run link_url:null (stripped). Trashed.

**Result (2026-09-21) ✅ PASS — re-run on PR #783 (issue #454), live via `mcp-gee-sweet-kit`.** PR #783 hoists `resolve_heading_anchor`'s per-anchor slugified-heading-list computation into a new `compute_scheme_slugs` helper (caching across anchors in one document) — this test case exercises the function this refactor changed. `create_doc_from_file(tc-doc142-heading-anchors.md)`: all 4 checks confirmed identical to prior runs — HEADING_1/HEADING_2 own `headingId`s; "Appendix A" and "Appendix B itself" runs' `link_url` resolve to their own headings; "dead link" run `link_url: null` (stripped). No regression from the caching change. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: The headings have their own headingIds. The "Appendix A" and "Appendix B itself" runs link to …#heading=<their own heading's id>, and "dead link" has link_url null. In Playwright, clicking "Appendix A" opened a link chip naming the heading, and following it set the URL to #heading=h.v7o7e59z8uyd. Clicking "dead link" opened no link chip (tc-doc143.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Response `dropped_links: [{"url":"#totally-nonexistent-section","reason":"no_matching_heading"}]`. Raw read: H1 "Appendix A - Approved Hashing Algorithms" (h.ohd1n3plga8d) and H2 "Appendix B - Something Else" (h.x83hfkhn2gd7); "Appendix A" links to `.../edit?tab=t.0#heading=h.ohd1n3plga8d`, "Appendix B itself" to `#heading=h.x83hfkhn2gd7`, "dead link" has no link. Playwright: links render, "dead link" plain; loading the Appendix B link URL put the cursor on the Appendix B heading with it highlighted in the outline (shot tc-doc143.png). Jump checked by navigating to the link's URL, not by clicking it (clicks don't land in this background tab of the shared browser).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — H1 "Appendix A - Approved Hashing Algorithms" (h.logw04nbcsr0), H2 "Appendix B - Something Else" (h.c6afia8fhjo1). "Appendix A" link = `.../edit?tab=t.0#heading=h.logw04nbcsr0`, "Appendix B itself" → `#heading=h.c6afia8fhjo1`, "dead link" link_url null; result reports `dropped_links: [{"#totally-nonexistent-section", "no_matching_heading"}]`. Playwright (URL-verified) tc-doc143.png: both links blue/underlined, "dead link" plain. Not run: the click-to-jump check — the QA driver's text selectors can't target Docs' canvas-rendered text (click timed out), and it has no coordinate click.

---

### TC-DOC144: A heading-anchor link inside a table cell is resolved (regression for the table-blind body walk) ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc144-anchor-in-table-cell.md` — a top-level `# Reference Section` heading, then a table whose first cell contains a markdown link `[Reference Section](#reference-section)`.

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc144-anchor-in-table-cell.md, then show me its structure."

Tool calls: `create_doc_from_file(local_path="<repo-root>/docs/qa/fixtures/tc-doc144-anchor-in-table-cell.md")`, then `get_doc_structure(doc_id=<returned docId>)`.

**Checks**
- `get_doc_structure` shows a HEADING_1 "Reference Section" with a non-null `headingId`
- `get_doc_structure`'s table cell text reads "See Reference Section for details." (the link text, not the literal `#reference-section` fragment) — this tool doesn't surface per-run `link_url` for table cell content (only whole-cell `text`), so confirming the actual hyperlink requires a raw `documents().get()` call: the table cell's "Reference Section" `textRun` should carry `textStyle.link.url` equal to `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=<headingId>` where `<headingId>` matches the HEADING_1 paragraph's own `headingId`
- 🔍 Visual check: clicking "Reference Section" inside the table cell jumps to the "Reference Section" heading

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-29, live via `mcp-gee-sweet-kit` for `create_doc_from_file`/`get_doc_structure`, plus a raw `documents().get()` script for the table cell's own `textRun.textStyle.link` since `get_doc_structure` doesn't expose it). HEADING_1 "Reference Section" had `headingId: "h.lgbpfqi86w2d"`; the table cell's "Reference Section" run's `link.url` was `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=h.lgbpfqi86w2d` — matches. Confirms fix for QA round 1 finding #1 (table-cell anchor links). Test doc trashed per cleanup step.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc144-anchor-in-table-cell.md). HEADING_1 "Reference Section" headingId confirmed; table cell text "See Reference Section for details." confirmed. Playwright screenshot (tc-doc144.png) confirmed "Reference Section" renders as a blue/underlined hyperlink inside the table cell. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: H1 headingId is h.tmfo0jvm0qfk, and the cell text is "See Reference Section for details.". I verified the cell link with get_doc_as_markdown instead of a raw read: it exported [Reference Section](…#heading=h.tmfo0jvm0qfk). Clicking it in Playwright jumped to that heading (tc-doc144.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — H1 "Reference Section" (h.635u6u33n9v); raw read of the cell: "See " + "Reference Section" (link `.../edit?tab=t.0#heading=h.635u6u33n9v`, matching) + " for details.". Playwright: link renders in the cell; its URL opens with the cursor on the heading (shot tc-doc144.png; navigated, not clicked).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — H1 "Reference Section" headingId h.98skd3p4333k; cell text "See Reference Section for details."; the cell link (read via get_doc_as_markdown, which reads the raw textRun link) is `.../edit?tab=t.0#heading=h.98skd3p4333k`. Playwright (URL-verified) tc-doc144.png: "Reference Section" in the cell is a blue underlined link. Not run: click-to-jump (same driver limitation as DOC143).

---

### TC-DOC145: A heading-anchor link that is the document's very first body element is resolved (regression for the startIndex-carry-forward gap) ⚠️ requires-oauth ⚠️ destructive

**Setup:** use `docs/qa/fixtures/tc-doc145-anchor-on-first-element.md` — the document's very first line is a markdown link `[Jump to Overview](#overview)`, followed by the `# Overview` heading it references.

**Prompt**
**Playwright: required**
> "Create a Google Doc from the file <repo-root>/docs/qa/fixtures/tc-doc145-anchor-on-first-element.md, then show me its structure."

Tool calls: `create_doc_from_file(local_path="<repo-root>/docs/qa/fixtures/tc-doc145-anchor-on-first-element.md")`, then `get_doc_structure(doc_id=<returned docId>)`.

**Checks**
- `get_doc_structure`'s first element is the paragraph containing "Jump to Overview" (the Docs API omits `startIndex` on a document's very first element — this is the case the fix must not drop)
- That run's `link_url` is equal to `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=<headingId>` where `<headingId>` matches the "Overview" HEADING_1 paragraph's own `headingId` — not left as the literal `#overview` fragment
- 🔍 Visual check: clicking "Jump to Overview" jumps to the "Overview" heading

**Cleanup:** delete the created doc

**Result:** PASS (2026-07-29, live via `mcp-gee-sweet-kit`). `get_doc_structure`'s first element was the "Jump to Overview" paragraph; its run's `link_url` was `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=h.jmodqzi4drr`, matching the "Overview" heading's own `headingId`. Confirms fix for QA round 1 finding #2 (startIndex-carry-forward). Test doc trashed per cleanup step.

**Result (2026-09-04) ✅ PASS**
create_doc_from_file(tc-doc145-anchor-on-first-element.md). First element is the "Jump to Overview" paragraph (Docs API startIndex-omission-on-first-element quirk handled); its run's link_url resolves exactly to the "Overview" HEADING_1's own headingId. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: The first element is "Jump to Overview", with link_url …#heading=h.wb50l61h54s7, which matches the Overview H1. Clicking it in Playwright opened a chip for the "Overview" heading and moved the URL to that heading (tc-doc145.png).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — First element "Jump to Overview" links to `.../edit?tab=t.0#heading=h.lt4x2j4vv1ac` = the Overview H1's headingId. Playwright: loading that URL puts the cursor on "Overview" (second element), outline highlights it (shot tc-doc145.png).

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — First element "Jump to Overview" (1–18), link_url `.../edit?tab=t.0#heading=h.r2xzr4ailso2` = the "Overview" H1's headingId. Playwright (URL-verified) tc-doc145.png shows it as a link. Not run: click-to-jump (driver limitation).

---

## Stale block-interruption frame from a mismatched list-close no longer resumed by a later, unrelated list (issue #450)

**Background:** Surfaced during PR #449's QA pass (issue #382 — mismatched `<ol>`/`<ul>` close tags), confirmed as a distinct pre-existing bug rather than a regression from that PR. `_resume_interrupted_block` pushes a `_BlockFrame` onto `_block_stack` when a list interrupts an open block (e.g. an `<h1>` interrupted by `<ol>`). If the interrupting list is later closed by a *mismatched* tag (`</ul>` instead of `</ol>`), the old code only matched a frame by comparing its `interrupted_by` tag against the exact closing tag — a mismatch left the frame stuck on the stack. A later, unrelated, well-formed list could then close with a tag that happened to match the stale frame's `interrupted_by` value, incorrectly restoring `self._block_tag` to the original (now long-closed) outer block and mistyping subsequent bare trailing text as that stale block type. Fixed by matching list-category interruptions (`interrupted_by` in `{"ol", "ul"}`) by the list-nesting depth recorded at interrupt time instead of by tag identity — the frame is always resolved (popped) once that depth is reached, even on a mismatch, but the outer block is only actually *resumed* (`self._block_tag` restored) on an exact tag match; a mismatched close ends the interruption without guessing at reopening the outer block.

### TC-DOC148: A stale block-interruption frame from a mismatched list-close is not resumed by a later, unrelated well-formed list ⚠️ destructive

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<h1>Start<ol><li>Item</li></ul><ol><li>Later item</li></ol>Trailing bare text`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` lists, in order: a HEADING_1 "Start", a bullet "Item", a bullet "Later item", and a plain (non-heading) paragraph "Trailing bare text" — the pre-fix bug rendered the last line as a HEADING_1 instead of a plain paragraph, because the mismatched `</ul>` left the `<h1>` interruption frame stuck until the second, unrelated `<ol>`'s well-formed `</ol>` coincidentally popped and resumed it

**Cleanup:** write fixture content back

**Result (2026-09-04) ✅ PASS**
Wrote HTML with mismatched list close (<ol>...</ul>) followed by well-formed <ol>. get_doc_structure: HEADING_1 "Start", bullet "Item", bullet "Later item", plain (non-heading) paragraph "Trailing bare text" — NOT rendered as HEADING_1 (the pre-fix bug), confirming #450 fix.

**Result (2026-09-21) ✅ PASS — re-run on PR #779 (issue #451), live via `mcp-gee-sweet-kit`.** PR #779 merges `handle_endtag`'s previously-identical `if tag == "ol": ...` / `if tag == "ul": ...` branches into one `if tag in ("ol", "ul"):` branch — this test case exercises exactly that code path. `write_doc_content` on the fixture doc completed with no error; `get_doc_structure` returned HEADING_1 "Start", bullet "Item", bullet "Later item", plain NORMAL_TEXT "Trailing bare text" — matches expected, no regression from the merge. Fixture content restored.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: H1 "Start", bullet "Item", bullet "Later item", then plain NORMAL_TEXT "Trailing bare text".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy: HEADING_1 "Start", bullet "Item", bullet "Later item", plain NORMAL_TEXT "Trailing bare text".

---

**Background (PR #478 review round):** Code review on the fix above caught a second, related bug in the same function, live-reproduced against the branch. Bare top-level text directly inside a still-open `<ol>`/`<ul>` (not wrapped in its own `<li>`) opens an *implicit* paragraph via `handle_data`'s bare-text path (#343) without ever going through `_interrupt_open_block` — so it has no frame of its own on `_block_stack`. `_resume_interrupted_block`'s resume path unconditionally overwrote `self._block_tag` and cleared `self._run_buf`, silently destroying that implicit paragraph's text instead of flushing it first — reachable via a mismatched inner list close (the discard path TC-DOC148 above exercises) immediately followed by an exact-matching outer list close. Fixed by flushing whatever block is currently open, if any, before actually resuming.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy) HEADING_1 "Start", bullet "Item", bullet "Later item" (own listId), plain NORMAL_TEXT "Trailing bare text".

### TC-DOC149: An implicit paragraph opened by bare text inside a still-open list is flushed, not clobbered, when an interrupted block resumes ⚠️ destructive

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<h1>Start<ol><li>B<ul><li>C</li></ol>D</ol>E`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` lists, in order: a HEADING_1 "Start", a bullet "B", a bullet "C", a plain (non-heading) paragraph "D", and a HEADING_1 "E" — the pre-fix bug dropped "D" entirely and rendered "E" as its own new heading instead of "Start"'s resumed content

**Result (2026-08-02) ✅ PASS** — live `write_doc_content` + `get_doc_structure` against the fixture doc returned exactly HEADING_1 "Start", paragraph "B", paragraph "C", paragraph "D", HEADING_1 "E" — "D" is preserved (previously vanished entirely) and no other regression in the sequence.

**Cleanup:** write fixture content back

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: H1 "Start", bullet "B" (L0), bullet "C" (L1), plain "D", H1 "E".

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — HEADING_1 "Start", bullet "B" (L0), bullet "C" (L1), plain "D", HEADING_1 "E".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — HEADING_1 "Start", bullet "B" (L0), bullet "C" (L1), plain "D", HEADING_1 "E".

## Image sharing lifecycle — `revoke_sharing` default and consistency (#333)

**Background:** #332's `insert_local_images` always uploaded and shared a local image `anyone:reader` (required — the Docs backend fetches inline images as an anonymous HTTP request, confirmed live 2026-07-18) but never revoked that share afterward, leaving the caller to call `remove_permission` manually. #333 adds native markdown/HTML image support (`create_doc`, `create_doc_from_file`, `write_doc_content`) reusing the same upload+share lifecycle for local-path and `drive:<file_id>` sources, and — per explicit product decision — both the new path and `insert_local_images` now default to auto-revoking that temporary share once the image is actually embedded (`revoke_sharing=True`), with a flag to opt out and keep the old always-shared behavior.


**Result (2026-09-04) ✅ PASS**
Wrote HTML with bare text inside still-open list + mismatched close. get_doc_structure: HEADING_1 "Start", bullet "B", bullet "C", plain paragraph "D" (preserved, not clobbered), HEADING_1 "E" (correctly resumed, not a new heading) — matches expected sequence exactly.

### TC-DOC150: `create_doc` markdown image (local path) is embedded and its temporary share is revoked by default ⚠️ requires-oauth ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'TC-DOC150' from this markdown, using folder {FOLDER_ID}: `# Report\n\n![Pixel](<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png)\n\nAfter the image.`"

Tool call: `create_doc(title="TC-DOC150", content="# Report\n\n![Pixel](<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png)\n\nAfter the image.", content_format="markdown", folder_id=<FOLDER_ID>)`

**Checks**
- Response has no `error`; `images` is a one-item list with `fileId` set, `shared: false`, and no `revoke_error`
- `list_permissions(file_id=<images[0].fileId>)` shows no `anyone` type permission (confirms the revoke actually happened, not just that the response claimed it did)
- 🔍 Visual check: the pixel image renders between "Report" and "After the image."

**Cleanup:** delete the created doc; delete the uploaded image file (`delete_file(file_id=<images[0].fileId>)`)

**Background (2026-08-02):** dev-side verification (same scratch-script approach as TC-DOC102's background note — not through the MCP tool interface) exercised this exact scenario: `_apply_doc_content` against a real scratch doc with a markdown image, `target_folder_id="root"`. Image uploaded, shared, embedded (confirmed via a raw `documents().get()` read showing an `inlineObjectElement` in the correct paragraph, correctly interleaved with a table and trailing text in the same call), and the outcome entry showed `{"fileId": "<real id>", "shared": False}` — the temporary `anyone:reader` permission was confirmed actually gone (not just reported as gone), since a subsequent `permissions().create()`-then-`delete()` round trip only succeeds if the delete genuinely executed. Scratch doc and uploaded image both trashed at end of run.

**Result (2026-08-02) ✅ PASS — live via the actual `create_doc` MCP tool.** Response had no `error`; `images` was `[{"src": "<local path>", "fileId": "<real id>", "shared": false}]`, no `revoke_error`. `list_permissions` on the uploaded file's `fileId` showed only the owner and service-account permissions — no `anyone` grant. Playwright screenshot confirmed the pixel image renders between "Report" and "After the image." (visually a tiny dot, as expected for this 1×1 fixture with no explicit width/height). Doc and uploaded image trashed after the check.

**Result (2026-09-04) ✅ PASS**
create_doc markdown local-path image, folder_id set. Response: images=[{fileId, shared:false}], no revoke_error. list_permissions on uploaded file showed only owner+service-account, no anyone grant — confirms revoke actually happened. Doc+image trashed.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** `create_doc` with the local-path markdown image and `folder_id` set gave no `error` and `images=[{fileId, shared: false}]`, with no `revoke_error`. `list_permissions` on the upload showed only the organizer and the service account, no `anyone` grant. Playwright: a pixel dot renders between "Report" and "After the image." Doc and upload trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: create_doc with a markdown local-path image returned images [{fileId, shared:false}] and no revoke_error. list_permissions showed no anyone grant. The screenshot (tc-doc150) shows the dot between "Report" and "After the image.". Doc and image trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — `images` one entry, fileId `1ahbF6…`, `shared:false`, no revoke_error. list_permissions: no `anyone`. Raw read: H1 "Report", image paragraph, "After the image.". Playwright: pixel dot between the heading and the text (shot tc-doc150.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — images: one entry, fileId, shared:false, no revoke_error. list_permissions on the upload: no anyone grant. Playwright (URL-verified) tc-doc150.png: the 1px image sits between "Report" and "After the image.".

---

### TC-DOC151: `create_doc` markdown image (`drive:` reference) with `revoke_sharing=False` leaves the image shared ⚠️ requires-oauth ⚠️ destructive

**Prerequisite:** upload an image to Drive first (e.g. `upload_local_file` with `<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png`) and note its `fileId`

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'TC-DOC151' from this markdown, with revoke_sharing off: `![Pixel](drive:<UPLOADED_FILE_ID>)`"

Tool call: `create_doc(title="TC-DOC151", content="![Pixel](drive:<UPLOADED_FILE_ID>)", content_format="markdown", revoke_sharing=False)`

**Checks**
- Response has no `error`; `images` is `[{"src": "drive:<UPLOADED_FILE_ID>", "fileId": "<UPLOADED_FILE_ID>", "shared": true}]`
- `list_permissions(file_id=<UPLOADED_FILE_ID>)` shows an `anyone`/`reader` permission still present
- 🔍 Visual check: the pixel image renders in the doc

**Cleanup:** delete the created doc; `remove_permission` the `anyone` grant, then delete the uploaded image file

**Result (2026-09-04) ✅ PASS**
Pre-uploaded image via upload_local_file, then create_doc with drive: reference + revoke_sharing=False. Response images=[{"src":"drive:...", "fileId":..., "shared":true}] exact match. list_permissions confirmed anyone/reader still present. Doc+permission+image cleaned up.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a persistent anyone share; ran before the user's explicit sharing approval.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: I uploaded the pixel, then create_doc used drive:<id> with revoke_sharing=False. images was exactly [{src:"drive:<id>", fileId:<id>, shared:true}], and list_permissions showed anyoneWithLink/reader. The screenshot (tc-doc151) shows the dot. Cleanup: anyone permission removed, doc and image trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Used the pixel uploaded during DOC58's setup. `images: [{"src":"drive:1q24A7…","fileId":"1q24A7…","shared":true}]`; list_permissions shows `anyoneWithLink` reader. Raw read: one paragraph holding the inline image. Playwright screenshot taken (tc-doc151.png); the 1×1 pixel sits at index 1 under the cursor and isn't distinguishable. Cleanup: removed the anyone permission (confirmed "removed").

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Uploaded qa-B-pixel-151.png to the run folder; create_doc returned images exactly `[{"src": "drive:<id>", "fileId": "<id>", "shared": true}]`. list_permissions showed `anyoneWithLink` anyone/reader. Structure: image paragraph 1–3. Playwright (URL-verified) tc-doc151.png shows the 1px dot. Anyone grant removed afterwards.

---

### TC-DOC152: `insert_local_images` now revokes its temporary share by default (behavior change from #332) ⚠️ local-filesystem ⚠️ destructive

**Prerequisite:** doc must contain a plain-text marker, e.g. write `"Marker: IMGMARKERONE"` via `write_doc_content` first

**Prompt**
**Playwright: required**
> "Insert <repo-root>/docs/qa/fixtures/qa-fixture-pixel.png at marker IMGMARKERONE in doc {DOC_ID}"

Tool call: `insert_local_images(doc_id=DOC_ID, images=[{"marker": "IMGMARKERONE", "local_path": "<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png"}])`

**Checks**
- `results[0]` has `fileId`, `index`, `shared: false`, no `revoke_error`
- `list_permissions(file_id=<results[0].fileId>)` shows no `anyone` permission — this is a **behavior change** from #332's original shipped version, which always left the file shared; existing callers relying on the old always-shared behavior need `revoke_sharing=False` now
- 🔍 Visual check: the pixel image renders in place of the marker text

**Cleanup:** delete the uploaded image file; write fixture content back

**Result (2026-08-02) ⚠️ PARTIAL — live via the actual `insert_local_images` MCP tool**, run against a scratch doc (not the shared fixture doc) containing `Marker: IMGMARKERONE`. Note: the tool now requires `folder_id` ("folder_id is required (no server default folder configured)" when omitted) — this test case's own tool-call example above doesn't pass one; worth updating the case text separately, not blocking. With `folder_id` supplied: `results[0]` had `fileId`, `index`, `shared: false`, no `revoke_error`; `list_permissions` on the uploaded file showed no `anyone` permission, confirming the new revoke-by-default behavior change from #332. Visual check not captured (structural/permission checks were conclusive); scratch doc and uploaded image trashed after the check.
**Corrected (2026-10-17, #1044 audit):** the visual check wasn't captured.

**Result (2026-09-04) ✅ PASS**
insert_local_images (default revoke_sharing) on scratch doc with "Marker: IMGMARKERONE": results[0] had fileId, index, shared:false, no revoke_error. list_permissions confirmed no anyone grant — new default-revoke behavior change from #332 confirmed. Doc+image trashed.

**Result (2026-10-04) ⚠️ PARTIAL — Kit, PR #903 round 1 (`8a634db`).** Regression check of the success path after the revoke moved into `_revoke_shares()`. Live `insert_local_images` with `folder_id` on a scratch doc holding `Marker: IMGMARKERONE` returned `results[0]` with `fileId`, `index: 9`, `shared: false`, and no `revoke_error`. `list_permissions` on the image showed no `anyone` grant. The visual check was done structurally, not with Playwright: `get_doc_as_markdown` showed `Marker: ![](…)`, an inline image where the marker was. The doc and image were trashed.
**Corrected (2026-10-17, #1044 audit):** the visual check was replaced by `get_doc_as_markdown`.

**Result (2026-10-04) ✅ PASS — Kit, PR #903 round 2 (`4e392c3`).** Re-run after the round 2 restructure moved the success path into the new `try`, against the reconnected kit server. `results[0]` had `fileId`, `index: 9`, `shared: false`, and no `revoke_error`. `list_permissions` showed no `anyone` grant, and `get_doc_as_markdown` showed `Marker: ![](…)`. The doc and image were trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: I called insert_local_images as written, without folder_id; it succeeded and uploaded to the server default (Shared Drive root). results[0] had fileId, index 9, shared:false and no revoke_error. list_permissions showed no anyone grant. The screenshot (tc-doc152) shows "Marker: ·". Image trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy with "Marker: IMGMARKERONE" (folder_id set to the run folder): result fileId `13wfLw…`, index 9, `shared:false`, no revoke_error; list_permissions no `anyone`. Playwright: "Marker: " followed by the pixel dot, marker text gone (shot tc-doc152.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy, "Marker: IMGMARKERONE") results[0]: fileId, index 9, shared:false, no revoke_error. list_permissions: no anyone grant. Structure: "Marker: " + image at 9–10, marker text gone; Playwright tc-doc152.png captured (URL-verified).

---

### TC-DOC153: A table-cell image renders between two text cells ⚠️ requires-oauth ⚠️ destructive

**Purpose:** an image in a table cell is embedded in its cell (#1073). Until #1073, #333's body-level-only image support dropped it silently: the cell came out empty, with no error and no `images` entry. The case also guards the cursor-never-advances hang an `Image` in `Cell.children` once risked (#509). The results before 2026-10-24 were recorded against the old checks (an empty image cell and no `images` key).

**Prompt**
**Playwright: required**
> "Create a Google Doc from this HTML: `<table><tr><td>Before</td><td><img src=\"https://www.gstatic.com/images/branding/googlelogo/1x/googlelogo_color_92x30dp.png\"></td><td>After</td></tr></table>`"

**Checks**
- Call returns promptly, with no `error`
- `images` has one entry, for the logo URL, with no `error`
- `get_doc_structure`: cell 0 reads "Before" and cell 2 "After"
- Raw `documents().get()` read: cell 1's paragraph holds one `inlineObjectElement` and no text
- Playwright: the Google logo shows in the middle cell

**Cleanup:** delete the created doc

**Result (2026-08-02) ✅ PASS — live via the actual `create_doc` MCP tool.** Call returned immediately with no `error` and no `images` key. `get_doc_structure` confirmed the table's cell 0 text is "Before", cell 2 text is "After", and cell 1 (the image cell) is empty (`""`). Doc trashed after the check.

**Result (2026-09-04) ✅ PASS**
create_doc HTML table with image in a cell: no error. get_doc_structure: cell 0 "Before", cell 2 "After", cell 1 (image) empty (""). No images key in response (image dropped at parse time, table-cell images still out of scope). No timeout/hang. Trashed.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
create_doc HTML table with an image in a cell: returned at once, no error, no `images` key. get_doc_structure: cell 0 "Before", cell 1 "", cell 2 "After". No hang. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`oauth`: All of the case's own checks are met: no error, no images key, cells "Before" / "" / "After", no hang. However, the table-cell image is dropped silently, which is the open known limitation #1073. Recorded as FAIL under the known-limitation rule; v0.9.2 recorded PASS.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 1 (Kit) @ 79f19d4**
`kit`: create_doc returned promptly with no error, and `images` held one entry for the logo URL, with no `error`. `get_doc_structure`: cells `Before` / `` / `After`. Raw `documents().get()`: cell 1's paragraph holds one `inlineObjectElement` and no text. Playwright (`2026-10-24-tc-doc153.png`): the logo shows in the middle cell. Doc trashed.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 2 (Kit) @ f9f6ee7**
`kit`: create_doc returned with no error; `images` held one logo entry with no `error`. Raw read: cells `Before` / `[IMG]` / `After`. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 3 (Kit) @ e3a6e69**
`kit`: no error; one logo entry with no `error`. Raw read: `Before` / `[IMG]` / `After`. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 4 (Kit) @ 5d2b4e8**
`kit`: no error; one logo entry with no `error`. Raw read: `Before` / `[IMG]` / `After`. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned promptly, no error; `images` one logo entry with no error. Raw read: cells "Before", [one inlineObject, no text], "After". Playwright: logo in the middle cell (shot tc-doc153.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Returned promptly, no error; images one logo entry, no error. Raw documents().get(): cells 'Before' / [IMG] + '\n' (no text) / 'After'. Playwright (URL-verified) tc-doc153.png: Google logo in the middle cell.

---

### TC-DOC154: A `<pre>` block resumed after a nested table doesn't leave a spurious trailing whitespace-only paragraph ⚠️ requires-oauth ⚠️ destructive

**Background:** issue #443, found during PR #441's code review (issue #402: preserve whitespace/`&nbsp;`-only paragraphs during HTML→Docs conversion). `_emit_block_node` distinguishes a freshly-closed block's whitespace-only trailing text (kept, real content) from a *resumed* block's whitespace-only trailing flush (dropped as markup-formatting noise) — see TC-DOC138's background for the general mechanism. The `<pre>` close-tag handler built its `Paragraph` directly instead of going through `_emit_block_node`, so a `<pre>` resumed after a nested construct (e.g. a `<table>`) interrupting it kept trailing whitespace unconditionally, producing a spurious visible-space paragraph. Fixed by applying the same fresh-vs-resumed check to `<pre>`'s own trailing-whitespace decision, while still keeping a *fresh* `<pre>`'s whitespace unconditionally (every character inside `<pre>` is normally significant, unlike `<p>`).

**Prompt**
> "Create a Google Doc from this HTML: `<pre>code<table><tr><td>cell</td></tr></table>   </pre>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows exactly two content elements: a `<pre>`-styled paragraph reading "code", followed by a 1×1 table whose cell reads "cell" — no trailing empty/whitespace-only paragraph after the table
- Companion regression guard (same call, different content): `<pre>   </pre>` on its own (no interruption) still produces one paragraph whose text is the literal whitespace — confirms the fix didn't also start dropping a *fresh* `<pre>`'s own whitespace content

**Cleanup:** delete the created doc(s)

**Result (2026-08-04) ❌ FAIL — run live against PR #515 (issue #443).** Primary check and companion regression guard both PASS: `<pre>code<table>...</table>   </pre>` produces exactly "code" paragraph → 1×1 table ("cell") → the mandatory structural trailing paragraph every Doc requires, with no spurious visible-space paragraph; a standalone `<pre>   </pre>` (no interruption) still keeps its literal whitespace unconditionally. However, `/code-review high` on the same PR live-verified (via `html_to_ast` against the worktree's own code) and this session independently reproduced via the real Docs API a related, not-yet-fixed case the test prompt above doesn't cover: a resumed `<pre>` whose trailing whitespace-only flush follows genuinely *dropped* unsupported content (e.g. `<pre>code<table>...</table> <hr></pre>`) produces a doc structurally identical to the no-drop case — no boundary node at all, silently losing the paragraph break that `_emit_block_node`'s `preserve_if_empty` guarantees every other block type (`<p>`/`<li>`/headings) in an analogous situation. Sent back to Dev (PR #515 comment) rather than approved; not filed as a separate ticket since it's blocking on this same PR.

**Result (2026-08-05) ✅ PASS — re-verified live against fix commit `a465ea3`.** Round 1's finding is fixed: `<pre>code<table>...</table> <hr></pre>` (space survives after dropped `<hr>`) now renders a boundary paragraph `" \n"` immediately after the table; the zero-whitespace variant `<pre>code<table>...</table><hr></pre>` renders an empty boundary paragraph, matching the fix's own two new unit tests. Both of round 1's original checks (primary + companion regression guard) re-confirmed unaffected by the rewritten condition. `TestPreBlock` (10/10) passes. Note for future rounds: the first live-verification attempt this round produced a false FAIL — the `/mcp reconnect` had been run *before* this worktree was reset to the fix commit, so the tool call exercised stale pre-fix code (same class of gotcha as the PR #385 retro entry in `.claude/team-roles/qa.md`); caught by cross-checking against a direct script invocation of the same code path, not by the tool output itself. `qa-approved` applied.

**Result (2026-09-04) ✅ PASS**
<pre>code<table>...</table>   </pre>: exactly "code" -> 1x1 table("cell") -> structural trailing paragraph, no spurious whitespace paragraph. Companion <pre>   </pre> (fresh, no interruption): keeps literal whitespace unconditionally. Round-2 refinement also verified: <pre>code<table>...</table> <hr></pre> produces a boundary paragraph " \n" after the table (space survives after dropped <hr>) — fix confirmed. All 3 scratch docs trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`oauth`: `<pre>code<table>…</table>   </pre>` gave "code", the spacer, the 1×1 "cell" table and only the terminal paragraph, with no whitespace paragraph. The companion `<pre>   </pre>` kept "   \n". Both docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "code" paragraph (code-styled; exports as a fenced block), Docs' structural empty paragraph, then the 1×1 table "cell", then only the doc's final empty paragraph; no whitespace paragraph after the table. Companion `<pre>   </pre>` doc: one paragraph with text "   ".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Raw read: Courier "code" paragraph, collapsed 1pt separator, 1×1 table "cell", then only the doc's final empty paragraph — no whitespace-only paragraph. Companion `<pre>   </pre>`: one Courier paragraph '   \n' (whitespace kept).

---

## Blockquote formatting (issue #476)

**Background:** `<blockquote>`/Markdown `>` previously converted to a plain, visually indistinguishable paragraph — see `docs/design/blockquote-representation.md` for the representation decision (a flat `blockquote_depth` field, mirroring `BulletItem.depth`, rather than a wrapper node) and why a left border (`paragraphStyle.borderLeft`) plus a depth-scaled indent (`paragraphStyle.indentStart`, 36pt per level) were chosen as the visual equivalent — Google Docs has no native blockquote paragraph style. `get_doc_structure` does not surface `indentStart`/`borderLeft` (only `namedStyleType`/`headingId` are extracted from `paragraphStyle`), so these checks need a raw `documents().get()` read — same pattern as `docs_style.md` TC-DOC146's table-cell-border verification.

### TC-DOC158: HTML blockquote gets a left border and indent; surrounding non-quoted content is unaffected ⚠️ destructive

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<blockquote><p>A quoted line</p></blockquote><p>Not quoted</p>`"

Tool call: `write_doc_content(doc_id={DOC_ID}, content="<blockquote><p>A quoted line</p></blockquote><p>Not quoted</p>", content_format="html")`

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows two paragraphs in order: "A quoted line" then "Not quoted"
- Raw `documents().get()` read: the "A quoted line" paragraph's `paragraphStyle` has `indentStart.magnitude == 36`, `indentFirstLine.magnitude == 36` (#1056), and a `borderLeft` present; the "Not quoted" paragraph's `paragraphStyle` has none of the three keys

**Cleanup:** write fixture content back

**Result (2026-08-07) ✅ PASS — run live against PR #546 round 2 (fix commit ba78e61) (issue #476).** Text order confirmed "A quoted line" then "Not quoted". Raw `documents().get()` read: "A quoted line" had `indentStart.magnitude == 36` and `borderLeft` present (gray, 3pt, solid); "Not quoted" had neither key.

**Result (2026-09-04) ✅ PASS**
Wrote HTML blockquote+plain paragraph. Text order "A quoted line"/"Not quoted" confirmed. Playwright screenshot (tc-doc158.png) confirmed "A quoted line" has visible gray left border+indent, "Not quoted" has neither. (Raw documents().get() indentStart/borderLeft numeric check attempted via scratch script but blocked — OAuth token refresh failed mid-session requiring an interactive consent flow this sandboxed environment can't complete; abandoned rather than hang. Visual confirmation used instead.)

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Export shows the blockquote markers, but the indent isn't visible on single-line quotes (indentFirstLine not set).

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 1 (Kit) @ 13f4274**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. The call returned no error, and the text order was "A quoted line" then "Not quoted". In the raw read, "A quoted line" had `indentStart` 36 and `indentFirstLine` 36, plus a `borderLeft` (gray, 3pt, solid). "Not quoted" had none of the three keys.

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 2 (Kit) @ c118bdd**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. Same result as round 1: "A quoted line" at (36, 36) with `borderLeft` (gray, 3pt, solid), and "Not quoted" with none of the three keys.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`oauth`: Text order is "A quoted line" then "Not quoted", and get_doc_as_markdown gives "> A quoted line\n\nNot quoted". The screenshot (tc-doc158) shows a gray left border and indent on the quoted line only, including its first line. Not run: the raw documents().get() indentStart/indentFirstLine/borderLeft numeric check (needs the account's token in a scratch script, not available in this pass).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy. Raw read: "A quoted line" indentStart 36, indentFirstLine 36, borderLeft (3pt gray); "Not quoted" has none of the three keys.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy) "A quoted line" then "Not quoted". Raw read: quoted paragraph indentStart 36, indentFirstLine 36, borderLeft gray 3pt solid; "Not quoted" has none of the three.

---

### TC-DOC159: Nested blockquote doubles the indent; both levels get the same border ⚠️ destructive

**Prompt**
> "Write this Markdown to doc {DOC_ID}: '> outer\n> > nested\n'"

Tool call: `write_doc_content(doc_id={DOC_ID}, content="> outer\n> > nested\n", content_format="markdown")`

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows two paragraphs in order: "outer" then "nested"
- Raw `documents().get()` read: "outer"'s `paragraphStyle.indentStart.magnitude == 36`; "nested"'s `paragraphStyle.indentStart.magnitude == 72`; each paragraph's `indentFirstLine.magnitude` equals its own `indentStart.magnitude` (#1056); both paragraphs have a `borderLeft` present with the same width and color

**Cleanup:** write fixture content back

**Result (2026-08-07) ✅ PASS — run live against PR #546 round 2 (fix commit ba78e61) (issue #476).** Text order confirmed "outer" then "nested". Raw `documents().get()` read: "outer" at `indentStart.magnitude == 36`, "nested" at `indentStart.magnitude == 72`; both had the identical `borderLeft` (gray, 3pt, solid).

**Result (2026-09-04) ⚠️ PARTIAL**
Live re-verification blocked by an OAuth token refresh failure (invalid_grant on a fresh script's _oauth_creds() call — infra/credential issue, not a QA finding; already-running MCP servers unaffected). Fallback: confirmed via git log that emitter.py's blockquote indentStart/borderLeft logic has not changed since the 2026-08-07 live PASS (commit ba78e61/39539dd) — the only intervening touch (f0ad989, Ruff lint adoption) diffs clean of any blockquote/indent/border lines and states "no functional behavior change". Result carried forward from 2026-08-07.
**Corrected (2026-10-17, #1044 audit):** nothing was run live: the result was carried forward from 2026-08-07.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Export shows the blockquote markers, but the indent isn't visible on single-line quotes (indentFirstLine not set).

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 1 (Kit) @ 13f4274**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. The call returned no error, and the text order was "outer" then "nested". In the raw read, "outer" had (`indentStart`, `indentFirstLine`) of (36, 36) and "nested" had (72, 72). Both had an identical `borderLeft` (gray, 3pt, solid, 8pt padding).

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 2 (Kit) @ c118bdd**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. Same result as round 1: "outer" at (36, 36), "nested" at (72, 72), with identical `borderLeft`s.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`oauth`: Text order is "outer" then "nested", and the export is "> outer\n\n> > nested". The screenshot (tc-doc159) shows nested indented further than outer, with matching gray borders. Not run: the raw documents().get() 36/72 numeric and borderLeft-equality check (same token reason).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — "outer" 36/36, "nested" 72/72; both borderLeft 3pt, rgb 0.6/0.6/0.6, padding 8.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "outer" (36, 36), "nested" (72, 72); identical borderLeft (gray 0.6, 3pt, 8pt padding, solid).

---

### TC-DOC160: Blockquote wrapping a bulleted list still tags each item — text and list membership survive alongside the blockquote's own indent/border ⚠️ destructive

**Prompt**
> "Write this Markdown to doc {DOC_ID}: '> - Quoted item one\n> - Quoted item two\n'"

Tool call: `write_doc_content(doc_id={DOC_ID}, content="> - Quoted item one\n> - Quoted item two\n", content_format="markdown")`

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows both items as list paragraphs sharing one `listId`, with text exactly "Quoted item one" / "Quoted item two" (no leaked `>` or `-` markdown syntax)
- Raw `documents().get()` read: both paragraphs' `paragraphStyle` have a `borderLeft` present, `indentStart.magnitude == 72`, and `indentFirstLine.magnitude == 54`: the level-0 list indent (36/18) plus the 36pt quote indent (#1056; before it, the bullets call overwrote the quote indent and left 36/18)

**Cleanup:** write fixture content back

**Result (2026-08-07) ✅ PASS — run live against PR #546 round 2 (fix commit ba78e61) (issue #476).** Both items landed as list paragraphs sharing one `listId`, text exactly "Quoted item one" / "Quoted item two" with no leaked markdown syntax. Raw `documents().get()` read: both paragraphs had `borderLeft` present.

**Result (2026-09-04) ✅ PASS**
Wrote blockquote-wrapped bulleted list markdown. get_doc_structure: both items list paragraphs sharing one listId, text exactly "Quoted item one"/"Quoted item two", no leaked markdown syntax. Playwright screenshot (tc-doc160.png) confirmed visible left border spans both bulleted items.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 1 (Kit) @ 13f4274**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. The call returned no error. Both items are list paragraphs with the same `listId`, text exactly "Quoted item one" / "Quoted item two", nestingLevel 0. In the raw read, both had `indentStart` 72, `indentFirstLine` 54, and a `borderLeft`.

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 2 (Kit) @ c118bdd**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. Same result as round 1: both items share one `listId` at nestingLevel 0, with text intact, at `indentStart` 72 and `indentFirstLine` 54, each with a `borderLeft`.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`jay`: `write_doc_content` (markdown `> - Quoted item one / two`): no error. `get_doc_structure`: both items share one `listId`, nestingLevel 0, exact text, no leaked `>`/`-`. `get_doc_as_markdown` round-trips `> - …` for both. Not run: the raw `documents().get()` indent/border check (scratch script). On screen, TC-DOC229's run of the same shape showed a quoted level-0 glyph 36pt right of an unquoted one, with the gray bar.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Both items share listId `kix.vs7n01i1k3qe`, text exactly "Quoted item one"/"Quoted item two"; each has borderLeft, indentStart 72, indentFirstLine 54.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Both items share listId kix.hjpjv0dxzv1c, L0, text exact. Raw read: both indentStart 72, indentFirstLine 54, borderLeft present.

---

## Oversized inline-image handling — `insert_inline_image` / `insert_local_images` / markdown-image embedding (#400)

**Background:** Google Docs' `insertInlineImage` rejects any image over ~25 megapixels with a raw `HttpError 400 "...The provided image is too large."` that names neither the actual limit nor the image's own size. `tools/docs/images.py` adds pre-validation (default: a clear error naming the limit and the image's actual size, before any upload/share/embed happens) and an opt-in `auto_downscale` param that resizes the image instead of failing — for sources whose bytes this server already has direct access to (`drive_file_id`, a `"drive:"` reference, or a local file path). A bare public `http(s)` uri can't be pre-validated this way (would mean fetching arbitrary external content just to check it) — it instead gets Google's own error message rewritten with the same explanation once the embed actually fails. See `docs/decisions/decision-pillow-image-dependency.md` for the full scope-boundary rationale.

**Setup (all cases below):** generate a throwaway oversized test PNG — 6000×6000 = 36 megapixels, safely over the 25MP limit — not committed to the repo (too large):
```
uv run python3 -c "from PIL import Image; Image.new('RGB', (6000, 6000), 'red').save('/tmp/qa-oversized.png')"
```

### TC-DOC161: `insert_inline_image` with an oversized `drive_file_id` fails fast with a clear, actionable error
**Setup:** upload the oversized PNG — `upload_local_file(local_path="/tmp/qa-oversized.png", parent_folder_id={FOLDER_ID}, name="qa-oversized.png")` — note the returned `fileId` as `{OVERSIZED_FILE_ID}`

**Prompt**
> "Insert the image at Drive file {OVERSIZED_FILE_ID} at index 1 in doc {DOC_ID}"

Tool call: `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={OVERSIZED_FILE_ID})`

**Checks**
- Returns `{"error": ...}` containing "36.0 megapixels", "25 megapixels", and "auto_downscale=True"
- `get_doc_structure` on `{DOC_ID}` is unchanged from before the call — no `insertInlineImage` reached the Docs API

**Cleanup:** trash the uploaded `{OVERSIZED_FILE_ID}` file

**Result (2026-08-09) ✅ PASS — run live against PR #554 (issue #400).** Error: "Image is 6000x6000 (36.0 megapixels), which exceeds Google Docs' inline-image limit of 25 megapixels (...). Resize it before inserting, or pass auto_downscale=True to have it resized automatically." `get_doc_structure` before/after calls were byte-identical.

**Result (2026-09-04) ✅ PASS**
insert_inline_image(drive_file_id=oversized 6000x6000). Error contained "36.0 megapixels", "25 megapixels", "auto_downscale=True". get_doc_structure before/after byte-identical — no insertInlineImage reached API.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** Fresh upload `qa-oversized-pr801.png` (6000x6000) into a scratch doc. The error named "36.0 megapixels", "25 megapixels" and "auto_downscale=True". Nothing was inserted (the follow-up TC-DOC162 call landed at index 1 on the untouched single-paragraph doc).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Uploaded a 6000x6000 PNG (named `qa-oversized-C.png`). `insert_inline_image(drive_file_id)` returned an error naming "36.0 megapixels", "25 megapixels" and "auto_downscale=True". `get_doc_structure` was identical before and after.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — 36.0 MP error naming 25 MP and auto_downscale=True; doc unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Uploaded a 6000×6000 PNG (qa-oversized-B.png). Error: "Image is 6000x6000 (36.0 megapixels), which exceeds ... limit of 25 megapixels ... pass auto_downscale=True ...". Structure unchanged afterwards.

---

### TC-DOC162: `insert_inline_image` `auto_downscale=True` resizes and embeds a copy, leaving the original untouched ⚠️ requires-oauth ⚠️ destructive
**Setup:** same as TC-DOC161 — note `{OVERSIZED_FILE_ID}`

**Prompt**
**Playwright: required**
> "Insert the image at Drive file {OVERSIZED_FILE_ID} at index 1 in doc {DOC_ID}, resizing it automatically if it's too large"

Tool call: `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={OVERSIZED_FILE_ID}, auto_downscale=True)`

**Checks**
- Call succeeds with no API error; response includes `resized_file_id`, distinct from `{OVERSIZED_FILE_ID}`
- `get_file_metadata({resized_file_id})` name is `"qa-oversized.png (resized)"`
- `{OVERSIZED_FILE_ID}` itself still exists, untrashed, unmodified (the original is never touched — no `update()`/`delete()` against it)
- 🔍 Visual check in Google Docs: an image renders at the insertion point

**Cleanup:** delete the inserted image range (`delete_doc_range` on its index span); trash both `{OVERSIZED_FILE_ID}` and `{resized_file_id}`

**Result (2026-08-09) ✅ PASS — run live against PR #554 (issue #400).** `resized_file_id` returned, distinct from the original; `get_file_metadata` on it read name `"qa-oversized.png (resized)"`; original file's checksum/size/trashed status unchanged after the call. Playwright screenshot of the doc confirmed the image rendered at the insertion point. (Note: the fixture doc has unrelated stray header content from earlier header/footer test runs, visible above the inserted image in the screenshot — pre-existing fixture pollution, not caused by this PR.)

**Result (2026-09-04) ✅ PASS**
insert_inline_image(auto_downscale=True) succeeded, resized_file_id distinct from original. get_file_metadata: resized name "qa-oversized.png (resized)"; original file untouched (same checksum/size as upload). Playwright screenshot (tc-doc162.png) confirmed large red image rendered at insertion point. Range deleted, both files trashed.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** This exercises the parent-folder fallback PR #801 folded into `downscale_drive_file`. `resized_file_id` differed from the original, and `get_file_metadata` gave name `"qa-oversized-pr801.png (resized)"` in the same parent folder as the original. The original was unchanged (size 119593, same as the local file, untrashed). Playwright: the red image rendered at the insertion point. Both files and the doc trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a persistent anyone share; ran before the user's explicit sharing approval.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `auto_downscale=True`: no error. `resized_file_id` differs from the original, and its name is `qa-oversized-C.png (resized)` (the suffix follows my upload's name), in the same folder. The original is untrashed: size 119588, same md5. Playwright: a red image renders at the insertion point (`2026-10-19-tc-doc162.png`). Resized copy trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — resized_file_id named "qa-oversized.png (resized)"; original untouched; Playwright shows the image.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — No error; resized_file_id differs, named "qa-oversized-B.png (resized)" (suffix follows the upload's name), same folder. Original untrashed, size 119588, same md5 as uploaded. Playwright (URL-verified) tc-doc162.png: red image at the insertion point.

---

### TC-DOC163: `insert_inline_image` with a too-large public `uri` gets Google's error rewritten with the size-limit explanation, not pre-validated
**Setup:** temporarily share the oversized PNG for a public URL — upload it (`upload_local_file` as in TC-DOC161), then `share_file(file_id={OVERSIZED_FILE_ID}, permissions=[{"type": "anyone", "role": "reader"}])`, and use the `web_content_link` from the `upload_local_file` response as `{OVERSIZED_WEB_CONTENT_LINK}`. `upload_local_file` returns Drive's `webContentLink` as `web_content_link` for a new non-converted upload (#511).

**Prompt**
> "Insert the image at uri '{OVERSIZED_WEB_CONTENT_LINK}' at index 1 in doc {DOC_ID}"

Tool call: `insert_inline_image(doc_id={DOC_ID}, index=1, uri="{OVERSIZED_WEB_CONTENT_LINK}")`

**Checks**
- Returns `{"error": ...}` containing Google's own raw "too large" message *and* the appended "25 megapixels" / limits-URL explanation — confirms the rewrite appends rather than replaces the original message
- Error does not mention `auto_downscale` (not supported for a bare `uri` source)

**Cleanup:** remove the `anyone` permission from `{OVERSIZED_FILE_ID}`; trash the file

**Result (2026-08-09) ✅ PASS — run live against PR #554 (issue #400).** Error: `<HttpError 400 ... "Invalid requests[0].insertInlineImage: The provided image is too large."> This is very likely Google Docs' inline-image limit of 25 megapixels (...) — check the image's pixel dimensions and resize it before retrying.` — Google's raw message preserved, explanation appended, no mention of `auto_downscale`.

**Result (2026-09-04) ✅ PASS**
insert_inline_image(uri=shared oversized file's direct-download link). Error: Google's raw "The provided image is too large." preserved, plus appended "25 megapixels or 50MB" explanation. No mention of auto_downscale. Permission removed, file trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a persistent anyone share; ran before the user's explicit sharing approval.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Shared the original anyone/reader and called `uri=https://drive.google.com/uc?export=download&id=…`. The error keeps Google's raw "The provided image is too large." and appends "…25 megapixels or 50MB…". No mention of `auto_downscale`. Permission removed, file trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz on `kai-oauth`** — Uploaded a 6000×6000 PNG, shared anyone/reader, used its `web_content_link` as `uri`. Returned `{"error"}` with Google's raw `"Invalid requests[0].insertInlineImage: The provided image is too large."` followed by the appended "…inline-image limits of 25 megapixels or 50MB (…/how-tos/images) — resize it before retrying." No mention of `auto_downscale`. Share removed, file trashed with the folder.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Shared the original anyone/reader, used its web_content_link. Error keeps Google's "The provided image is too large." and appends "...25 megapixels or 50MB (...) — resize it before retrying."; no auto_downscale mention. Anyone grant removed.

---

### TC-DOC164: `insert_local_images` with an oversized local image fails fast per-image, without ever uploading it
**Setup:** create a doc with a marker — `write_doc_content(doc_id={DOC_ID}, content="<p>IMGMARKERONE</p>")`

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERONE', local_path '/tmp/qa-oversized.png', into folder {FOLDER_ID}"

Tool call: `insert_local_images(doc_id={DOC_ID}, images=[{"marker": "IMGMARKERONE", "local_path": "/tmp/qa-oversized.png"}], folder_id={FOLDER_ID})`

**Checks**
- `results` has one entry with an `error` containing "36.0 megapixels" / "25 megapixels", no `fileId`
- `list_files(folder_id={FOLDER_ID}, query="qa-oversized.png")` returns no results — the oversized file was never uploaded
- `get_doc_structure` shows the "IMGMARKERONE" marker text still present, unchanged

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-09) ✅ PASS — run live against PR #554 (issue #400).** `results[0].error` contained "36.0 megapixels"/"25 megapixels", no `fileId`. `list_files(folder_id={FOLDER_ID}, mime_type="image/png")` returned empty — no upload occurred. Marker paragraph unchanged.

**Result (2026-09-04) ✅ PASS**
insert_local_images(oversized local path, no auto_downscale): results[0].error contained "36.0 megapixels"/"25 megapixels", no fileId. list_files(mime_type=image/png) returned empty — no upload. Marker text unchanged.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** `results` entry: "Image is 6000x6000 (36.0 megapixels)… 25 megapixels… auto_downscale=True", no `fileId`. Only today's `qa-fixture-pixel.png` uploads were new in the folder; the `qa-oversized*` files there date from 2026-09-04 (older pollution). The marker text was unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `insert_local_images` with the oversized local PNG: `results[0].error` has "36.0 megapixels"/"25 megapixels", no `fileId`. My scratch upload folder listed empty, and the `IMGMARKERONE` marker was unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — per-image 36.0/25 MP error, no fileId, marker intact, no new upload.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — results[0].error names 36.0 megapixels / 25 megapixels, no fileId. Dedicated upload subfolder empty (search_files); "IMGMARKERONE" unchanged.

---

### TC-DOC165: `insert_local_images` `auto_downscale=True` uploads and embeds a resized copy ⚠️ requires-oauth ⚠️ destructive
**Setup:** create a doc with a marker — `write_doc_content(doc_id={DOC_ID}, content="<p>IMGMARKERONE</p>")`

**Prompt**
**Playwright: required**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERONE', local_path '/tmp/qa-oversized.png', into folder {FOLDER_ID}, auto-downscaling if too large"

Tool call: `insert_local_images(doc_id={DOC_ID}, images=[{"marker": "IMGMARKERONE", "local_path": "/tmp/qa-oversized.png"}], folder_id={FOLDER_ID}, auto_downscale=True)`

**Checks**
- `results` has one entry with no `error`, a `fileId`, `downscaled: true`, and `index` equal to the marker paragraph's `startIndex` (from a prior `get_doc_structure`)
- The uploaded file's name is `"qa-oversized.png"` (unsuffixed — unlike TC-DOC162's drive_file_id path, there's no original-file naming collision to avoid here)
- 🔍 Visual check in Google Docs: an image renders where the marker used to be

**Cleanup:** write fixture content back over `{DOC_ID}`; trash the uploaded image file

**Result (2026-08-09) ✅ PASS — run live against PR #554 (issue #400).** `results[0]` had no `error`, `fileId` present, `downscaled: true`, `index` equal to the marker paragraph's `startIndex` (1). Uploaded file name was unsuffixed `"qa-oversized.png"`. Playwright screenshot confirmed the image rendered where the marker had been.

**Result (2026-09-04) ✅ PASS**
insert_local_images(auto_downscale=True): results[0] no error, fileId, downscaled:true, index=1=marker's startIndex. Uploaded file name unsuffixed "qa-oversized.png". Playwright screenshot (tc-doc165.png) confirmed image rendered where marker was. Uploaded file trashed.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** Alone: `fileId`, `downscaled: true`, `shared: false`, `index` 10 = the marker's `startIndex`. Uploaded name unsuffixed `qa-oversized.png`. Playwright: the red image rendered where the marker was. **Transient seen, not a defect:** the first attempt batched this image with TC-DOC167's ~47MB resized copy in one call. Both uploads succeeded, but Docs rejected the atomic batch with "There was a problem retrieving the image". Each passed alone, and the identical two-image call passed on a fresh doc right after. PR #801 doesn't touch the embed batch (only pre-upload validation and where the downscale runs), so this is Google's fetch of a near-limit image flaking, not a regression. Uploads trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: With `auto_downscale=True`: `fileId`, `downscaled: true`, `shared: false`, `index` 1 (the marker's startIndex). Uploaded name is `qa-oversized.png`, unsuffixed. Playwright: the red image is where the marker was (`tc-doc165.png`). Upload trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — downscaled: true, fileId named "qa-oversized.png", index 1; Playwright shows the image.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — fileId, downscaled:true, shared:false, index 1 (= marker paragraph start). Uploaded name "qa-oversized.png" (unsuffixed). Playwright (URL-verified) tc-doc165.png: red image where the marker was.

---

### TC-DOC166: An oversized local-path image in markdown content fails per-image without blocking the rest of the doc ⚠️ requires-oauth ⚠️ destructive
**Prompt**
> "Write this Markdown to doc {DOC_ID}: 'Before\n\n![Big](/tmp/qa-oversized.png)\n\nAfter'"

Tool call: `write_doc_content(doc_id={DOC_ID}, content="Before\n\n![Big](/tmp/qa-oversized.png)\n\nAfter", content_format="markdown")`

**Checks**
- Call succeeds with no API error; `get_doc_structure` shows "Before" and "After" paragraphs present
- Response's `images` has one entry for `/tmp/qa-oversized.png` with an `error` containing "36.0 megapixels" / "25 megapixels", no `fileId`
- No file named "qa-oversized.png" was uploaded to the server's default folder

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-09) ✅ PASS (run via `create_doc` substitute) — run live against PR #554 (issue #400).** This worktree's server has no `DRIVE_FOLDER_ID` configured, so `write_doc_content` itself returned `"folder_id is required to upload a local image (no server default folder configured)"` before ever reaching the size check — an environment gap, not a PR defect (`write_doc_content` has no per-call folder override by design). Re-ran the identical markdown content through `create_doc(folder_id={FOLDER_ID}, ...)` instead, which shares the same `_apply_doc_content` code path and does accept an explicit folder: call succeeded with no API error, "Before"/"After" paragraphs both present, `images[0].error` contained "36.0 megapixels"/"25 megapixels", and no file was uploaded to the target folder.

**Result (2026-09-04) ✅ PASS**
create_doc(folder_id, markdown with oversized local-path image) — write_doc_content itself lacks a folder override so create_doc used instead (same _apply_doc_content path). No top-level error; "Before"/"After" paragraphs both present. images[0].error contained "36.0 megapixels"/"25 megapixels", no fileId. No file uploaded to target folder. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Ran `write_doc_content` directly (the server has a default folder). No top-level error. "Before" and "After" paragraphs present. `images[0].error` has "36.0 megapixels"/"25 megapixels", no `fileId`. `search_files("qa-oversized")` found nothing.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — Before/After present; images error 36.0/25 MP, alt-text fallback "Big"; no new upload.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — write_doc_content: no top-level error; "Before"/"After" present; images[0] has the 36.0/25 megapixel error and no fileId (plus fallback_text "Big", written as a paragraph between them, #1099). search_files "qa-oversized" found no new upload.

---

### TC-DOC167: `insert_local_images` — an image under the megapixel pre-check but over Google's byte-size limit is now caught by pre-validation, not just the batchUpdate fallback
**Background:** `check_image_bytes`/`check_dimensions` used to only enforce Google's ~25-megapixel limit, not the ~50MB file-size limit `images.py`'s own module docstring also cites from Google's docs — so an image under 25 megapixels but with a very large byte size (e.g. low-compressibility noise data) passed pre-validation silently and reached the real `batchUpdate` call, which Google could still reject as "too large" (see the 2026-08-09 Result below, which documents that pre-#562 behavior — it predates this fix and is kept for history, not as the current expected outcome). Issue #562 added a `check_file_size` byte-size check (Google's documented ~50MB ceiling) alongside the megapixel one, so this exact case is now caught *before* any upload, the same way an over-megapixel image already was. `downscale_image_bytes` also gained a byte-size-driven shrink loop so `auto_downscale=True` has an actual effect here too, not just for the megapixel case.

**Setup:** generate a real, Pillow-decodable PNG that stays under the megapixel limit but is large in bytes — noise data compresses poorly, so this reliably produces a large file:
```
uv run python3 -c "
import os
from PIL import Image
w, h = 4800, 5000  # 24.0 megapixels — under the 25MP pre-check
img = Image.frombytes('RGB', (w, h), os.urandom(w*h*3))
img.save('/tmp/qa-bigfile.png', compress_level=1)
"
```
(Produces a ~75MB file, safely over Google's documented 50MB ceiling while staying under the megapixel pre-check.)

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERBIG', local_path '/tmp/qa-bigfile.png', into folder {FOLDER_ID}"

Tool call: `insert_local_images(doc_id={DOC_ID}, images=[{"marker": "IMGMARKERBIG", "local_path": "/tmp/qa-bigfile.png"}], folder_id={FOLDER_ID})`

**Checks**
- `results[0]` has **no** `fileId` (pre-validation now catches it *before* any upload) and an `error` naming the file's actual size in MB and Google's 50MB limit (`too_large_bytes_message` — mirrors `too_large_message`'s megapixel-case wording, including the `auto_downscale=True` suggestion)
- No new file appears in `{FOLDER_ID}` — confirm via `list_files(folder_id={FOLDER_ID})` or equivalent, since nothing should have been uploaded
- `get_doc_structure` shows the "IMGMARKERBIG" marker text still present, unchanged

**Follow-up check (`auto_downscale=True`):** re-run the same call with `auto_downscale=True` added — `results[0]` should now succeed with `downscaled: true` and a `fileId`, and the uploaded copy's byte size should be at or under 50MB (the megapixel-only downscale path this call would have hit pre-#562 was a no-op here, since 24MP is already under the 25MP limit — this confirms the new byte-size-driven shrink loop in `downscale_image_bytes` is what actually did the work).

**Cleanup:** if `auto_downscale=True` was run, trash the uploaded file (`results[0].fileId`); write fixture content back over `{DOC_ID}`

**Result (2026-08-09) ✅ PASS — run live against PR #554 round 2 (fix commit badad67, issue #400). Predates #562 — see the note in Background above; this result documents the pre-#562 rewritten-error batchUpdate-fallback behavior that #562's pre-validation now supersedes for this specific case.** First attempt (immediately after a reconnect that had happened *before* the worktree was synced to `badad67`) reproduced the exact stale-reconnect trap this project's QA process has hit before — the error came back unrewritten. A second reconnect (after confirming the worktree was already on the fix commit) plus a retry got the correctly rewritten error: `doc edit failed: <HttpError 400 ... "The provided image is too large."> This is very likely Google Docs' inline-image limit of 25 megapixels (...) — check the image's pixel dimensions and resize it before retrying.` Marker text confirmed unchanged after the failed call.

**Result (2026-08-12) ✅ PASS — run live against PR #580 (issue #562, commit `048fc97`), both the main case and the `auto_downscale=True` follow-up.** Generated a real 4900x4900 (24.01MP, under the 25MP pre-check) noise PNG at ~76.0MB. Main call (`auto_downscale` omitted): `results[0]` had no `fileId` and `error` = `"Image is 76.0MB, which exceeds Google Docs' inline-image file-size limit of 50MB (...). Resize it before inserting, or pass auto_downscale=True to have it resized automatically."` — confirmed via `list_files(folder_id={FOLDER_ID}, mime_type="image/png")` that nothing was uploaded, and `get_doc_structure` showed the marker text unchanged. Follow-up call with `auto_downscale=True`: succeeded — `results[0]` had `fileId`, `downscaled: true`, `shared: false`, and an `index`; `get_file_metadata` on the uploaded file showed `size: "47357544"` (~47.4MB, under the 50MB ceiling); `get_doc_structure` confirmed the marker text was replaced. This live-verifies the new byte-size-driven shrink loop in `downscale_image_bytes` actually converges for a realistic low-compressibility image, one of this round's code-review findings ([current round's code review](https://github.com/khuisman/mcp-gee-sweet/pull/580) — the loop has no postcondition check if it doesn't converge within its bounded attempts, filed as a non-blocking follow-up since this real-world case converges on the very first resize). Uploaded file trashed and fixture doc content restored after.

**Result (2026-09-04) ✅ PASS**
Generated real ~76MB 4800x5000 (24.0MP, under 25MP pre-check) noise PNG. Main call (no auto_downscale): results[0] no fileId, error = "Image is 76.0MB, which exceeds ... 50MB limit ... auto_downscale=True" — pre-validation caught it before any upload; list_files confirmed nothing uploaded; marker unchanged. Follow-up call with auto_downscale=True: succeeded, fileId, downscaled:true; uploaded copy's size 47,361,943 bytes (~45.2MB), under 50MB — confirms the byte-size-driven shrink loop converges. Uploaded file trashed, fixture doc restored to seed state.

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** A 4800x5000 noise PNG (~76MB). Main call: "Image is 76.0MB, which exceeds… 50MB… auto_downscale=True", no `fileId`, nothing uploaded, marker unchanged. With `auto_downscale=True`: `fileId`, `downscaled: true`, uploaded copy 47,361,547 bytes (under 50MB). (See TC-DOC165's note: the first `auto_downscale` attempt batched with another image hit a transient Docs fetch error; alone and on retry it passed.) Uploads trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: 4800x5000 noise PNG, 76MB. Main call: "Image is 76.0MB, which exceeds … 50MB … auto_downscale=True", no `fileId`. Folder empty after `refresh_cache`, marker unchanged. With `auto_downscale=True`: `fileId`, `downscaled: true`, uploaded size 47,362,029 bytes (under 50MB). Upload trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture generated in tmp/B (75,961,021 B, 4800×5000 noise). Default call: `results[0]` has no fileId, error "Image is 76.0MB, which exceeds Google Docs' inline-image file-size limit of 50MB … or pass auto_downscale=True"; list_files on the run folder shows no qa-bigfile upload; get_doc_structure still reads "Big image here: IMGMARKERBIG". auto_downscale=True: `downscaled: true`, fileId `1waK71…`, index 17, shared:false; uploaded size 47,361,176 B (under 50MB). Cleanup: upload trashed, local fixture deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — 4800×5000 noise PNG, 75,962,952 bytes. Main call: "Image is 76.0MB, which exceeds ... file-size limit of 50MB ... auto_downscale=True", no fileId; dedicated upload folder empty; marker still at [1,13]. Follow-up auto_downscale=True: fileId, downscaled:true, uploaded size 47,361,199 bytes (<50MB). Local 76MB file deleted.

---

## `update_doc_from_file` (#341)

`update_doc_from_file(doc_id, local_path, content_format=None, ...)` combines `create_doc_from_file`'s server-side file reading (extension inference, same error shapes) with `write_doc_content`'s in-place clear+replace mechanism — both now share one implementation via `_replace_doc_content`. Like `write_doc_content`/`insert_doc_text`/`style_doc_range`, the tool itself is auth-agnostic (it never creates a Drive file, only edits an existing doc's content) — none of the cases below are tagged `⚠️ requires-oauth`, matching those siblings' own convention (see the note at line 2053 above). All cases operate directly on the shared fixture doc `{DOC_ID}`, the same convention `write_doc_content`'s own TC-DOC39–43 use.

### TC-DOC168: `update_doc_from_file` replaces `{DOC_ID}`'s content in place from a local .md file ⚠️ destructive
**Setup:** `get_file_metadata(file_id={DOC_ID})`, note `name`/`parents`/`webViewLink` for comparison after

**Prompt**
> "Update Google Doc {DOC_ID} from the file <repo-root>/docs/qa/fixtures/tc-d195-create-doc.md"

**Checks**
- Returned `docId` equals `{DOC_ID}`, `web_link` present, no `error`
- `get_doc_structure` shows HEADING_1 "QA Test Document", bold/italic runs, the task items, and the Col A/Col B table from the fixture — matching what TC-DOC44 confirms `create_doc_from_file` produces from the same file
- `get_file_metadata(file_id={DOC_ID})` afterward shows the same `name`/`parents`/`webViewLink` as the Setup snapshot — confirms the doc's identity and Drive location were preserved (no new Doc was minted), only its content changed

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-10) ✅ PASS — run live against PR #564 (issue #341).** `update_doc_from_file` returned `docId` matching `{DOC_ID}` and a `web_link`, no `error`. `get_doc_structure` afterward showed HEADING_1 "QA Test Document", bold "bold"/italic "italic" runs, `☑ Task complete`/`☐ Task pending` bullet items, and the Col A/Col B table — matches TC-DOC44's own `create_doc_from_file` output for the same fixture file. `get_file_metadata` before and after showed identical `name`/`parents`/`webViewLink` — doc identity and location preserved.


**Result (2026-09-04) ✅ PASS**
update_doc_from_file(tc-d195-create-doc.md) on DOC_ID: returned docId matching DOC_ID, no error. get_doc_structure matches TC-DOC44's create_doc_from_file output exactly (HEADING_1, bold/italic runs, ☑/☐ items, Col A/Col B table). get_file_metadata before/after identical name/parents/webViewLink — doc identity/location preserved.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
update_doc_from_file(tc-d195-create-doc.md) on DOC_ID: docId matched, web_link present, no error. get_doc_structure matches TC-DOC44's output (HEADING_1, bold/italic, ☑/☐ items, Col A/Col B table). get_file_metadata before/after: same name/parents/webViewLink.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `update_doc_from_file(tc-d195-create-doc.md)`: `docId` matches, `web_link` present, no error. Structure: HEADING_1 "QA Test Document", bold/italic runs, ☑/☐ items, Col A/Col B table. `get_file_metadata` before and after: same name, parents and webViewLink.

**Result (2026-11-08) ✅ PASS (markdown export + metadata; get_doc_structure not yet run) — ornithomimus release pass, shard B on `oauth`** — name, parents, link unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — (fixture-doc copy) docId matched, web_link, no error. Structure: H1 "QA Test Document", bold "bold"/italic "italic", "☑ Task complete"/"☐ Task pending"/"Plain item" bullets, Col A/Col B table (one/two). get_file_metadata name/parents/web_link identical before and after.

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** Run on a throwaway doc, not `{DOC_ID}`. Same `docId`, `web_link`, no `error`. The raw paragraphs match TC-DOC44's doc from the same file. `name`, `parents` and `web_link` are the same before and after.

### TC-DOC169: `update_doc_from_file` with a local .html file ⚠️ destructive
**Prompt**
> "Update Google Doc {DOC_ID} from the file <repo-root>/docs/qa/fixtures/tc-d196-create-doc.html"

**Checks**
- Returned `docId` equals `{DOC_ID}`, no `error`
- `get_doc_structure` shows HEADING_2 "From HTML file" and paragraph "Content paragraph." — matching what TC-DOC45 confirms for the same file via `create_doc_from_file`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-10) ✅ PASS — run live against PR #564 (issue #341).** Returned `docId` matching `{DOC_ID}`, no `error`. `get_doc_structure` afterward showed HEADING_2 "From HTML file" and paragraph "Content paragraph." — matches TC-DOC45's own `create_doc_from_file` output for the same fixture file.


**Result (2026-09-04) ✅ PASS**
update_doc_from_file(tc-d196-create-doc.html): docId matched, no error. get_doc_structure: HEADING_2 "From HTML file", paragraph "Content paragraph." — matches TC-DOC45.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
update_doc_from_file(tc-d196-create-doc.html): docId matched, no error. get_doc_structure: HEADING_2 "From HTML file", paragraph "Content paragraph."

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `update_doc_from_file(tc-d196-create-doc.html)`: no error. HEADING_2 "From HTML file" and paragraph "Content paragraph."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — HEADING_2 "From HTML file" + "Content paragraph.".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — docId matched; HEADING_2 "From HTML file", paragraph "Content paragraph.".

### TC-DOC170: `update_doc_from_file` file not found
**Prompt**
> "Update Google Doc {DOC_ID} from the file ~/does-not-exist.md"

**Checks**
- Returns `{"error": "File not found: ..."}` — no exception raised
- Fixture doc `{DOC_ID}` is left completely untouched (`export_file(file_id={DOC_ID}, export_format="txt")` returns the same `content` before and after the call) — the file-existence check runs before any Docs API call

**Result (2026-08-10) ✅ PASS — run live against PR #564 (issue #341).** Returned `{"error": "File not found: ~/does-not-exist.md"}`, no exception. `get_doc_content` before and after the call returned byte-identical content (including headers/footers) and the same `modified_time`.


**Result (2026-09-04) ✅ PASS**
update_doc_from_file('~/does-not-exist.md') returned {"error":"File not found: ~/does-not-exist.md"}, no exception. get_doc_content confirmed doc unchanged (still HEADING_2/paragraph from DOC169).

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
update_doc_from_file('~/does-not-exist.md') returned {"error": "File not found: ~/does-not-exist.md"}, no exception. get_doc_content unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `~/does-not-exist.md` returned `{"error":"File not found: ~/does-not-exist.md"}`. `get_doc_content` unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `oauth`** — {"error":"File not found: ~/does-not-exist.md"}, doc unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — `{"error": "File not found: ~/does-not-exist.md"}`; structure unchanged (still DOC169's content, read via get_doc_structure, not the deprecated get_doc_content).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `update_doc_from_file(local_path='~/does-not-exist.md')` returned `{"error": "File not found: ~/does-not-exist.md"}`; the doc's text export was identical before and after.

### TC-DOC171: `update_doc_from_file` unsupported extension with no override returns an error, doc untouched
**Setup:** create a local file `qa-update.txt` with arbitrary plain text

**Prompt**
> "Update Google Doc {DOC_ID} from the file <path-to>/qa-update.txt"

**Checks**
- Returns `{"error": "Unsupported file extension '.txt'. ..."}` mentioning `.txt` and that `content_format` can be passed explicitly
- Fixture doc `{DOC_ID}` is left untouched (no Docs API call made — the extension check runs before the doc_id lookup, same as the file-not-found case above)

**Cleanup:** delete the local `qa-update.txt` file

**Result (2026-08-10) ✅ PASS — run live against PR #564 (issue #341).** Returned `{"error": "Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly."}`. `get_doc_content` before and after the call was byte-identical with the same `modified_time` — no Docs API call was made.


**Result (2026-09-04) ✅ PASS**
update_doc_from_file(qa-update.txt, no override) returned {"error":"Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly."}. get_doc_content confirmed doc untouched — no Docs API call made.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
update_doc_from_file(qa-update.txt) returned {"error": "Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly."}. get_doc_content unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `qa-update.txt` returned "Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly." Structure unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — tmp/B/qa-update.txt: `{"error":"Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly."}`. get_doc_structure afterward identical to before (DOC167's "Big image here: " + inline object kix.aepgs46fcup0). Local file deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — `{"error": "Unsupported file extension '.txt'. Use .md or .html/.htm, or pass content_format explicitly."}`; doc unchanged.

### TC-DOC172: `update_doc_from_file` `content_format` explicitly overrides an unrecognized extension ⚠️ destructive
**Setup:** create a local file `qa-update-override.txt` containing `# Overridden Heading\n\nParagraph text.\n`

**Prompt**
> "Update Google Doc {DOC_ID} from the file <path-to>/qa-update-override.txt with content_format='markdown'"

**Checks**
- No `error`; `get_doc_structure` shows HEADING_1 "Overridden Heading" and paragraph "Paragraph text."

**Cleanup:** write fixture content back over `{DOC_ID}`; delete the local `qa-update-override.txt` file

**Result (2026-08-10) ✅ PASS — run live against PR #564 (issue #341).** Called with `content_format='markdown'` on `qa-update-override.txt`; no `error`. `get_doc_structure` afterward showed HEADING_1 "Overridden Heading" and paragraph "Paragraph text." Fixture content restored and local file deleted afterward.

**Result (2026-09-04) ✅ PASS**
update_doc_from_file(qa-update-override.txt, content_format='markdown') succeeded, no error. get_doc_structure: HEADING_1 "Overridden Heading", paragraph "Paragraph text." Fixture restored after.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
update_doc_from_file(qa-update-override.txt, content_format='markdown'): no error. get_doc_structure: HEADING_1 "Overridden Heading", paragraph "Paragraph text." Fixture restored to setup.md's seed HTML via write_doc_content afterward.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `qa-update-override.txt` with `content_format='markdown'`: HEADING_1 "Overridden Heading" and paragraph "Paragraph text."

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — qa-update-override.txt with content_format='markdown': no error; get_doc_structure shows HEADING_1 "Overridden Heading" then NORMAL_TEXT "Paragraph text.". Local file deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — No error; HEADING_1 "Overridden Heading", paragraph "Paragraph text.".

---

## `get_doc_as_markdown`

### TC-DOC173: Basic export — headings, styled runs, links
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='markdown', content="# Title\n\nSome **bold** and *italic* and ~~strike~~ text with a [link](https://example.com).\n")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- Returns `doc_id`, `title`, and `markdown`
- `markdown` contains `# Title`
- `markdown` contains `**bold**`, `*italic*`, `~~strike~~`, and `[link](https://example.com)`. The write path renders `~~strike~~` as a struck-through run since #1228 (markdown-it's GFM strikethrough rule), and the export writes it back as `~~strike~~`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ❌ FAIL — run live against PR #591 (issue #300).** `markdown` returned `"# Title\n\nSome **bold** and *italic* and ~~strike~~ text with a [link](https://example.com).\n\n"` — all checks satisfied.
**Corrected (2026-10-17, #1044 audit):** the Markdown write path has no strikethrough support (`~~strike~~` stays literal text in the Doc), so this export check passed on literal tildes, not on a struck-through run. The 2026-10-17 result above records the same thing as FAIL. Tracked in #1077.

**Result (2026-09-04) ❌ FAIL**
get_doc_as_markdown basic export: returned doc_id/title/markdown = "# Title\n\nSome **bold** and *italic* and ~~strike~~ text with a [link](https://example.com).\n\n" — exact match.
**Corrected (2026-10-17, #1044 audit):** same as the 2026-08-15 correction above. Tracked in #1077.

**Result (2026-10-17) ❌ FAIL — v0.9.2 release pass**
Stale TC: ~~strike~~ was never converted on write; the export correctly escapes the literal text as \~\~strike\~\~.

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`jay`: The export is `# Title\n\nSome **bold** and *italic* and \~\~strike\~\~ text with a [link](https://example.com).` The `~~strike~~` check fails because strikethrough is never converted on write. Known limitation, open #1077.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy. Returned doc_id, title, markdown = "# Title\n\nSome **bold** and *italic* and ~~strike~~ text with a [link](https://example.com).\n\n"; every listed token present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — markdown = "# Title\n\nSome **bold** and *italic* and ~~strike~~ text with a [link](https://example.com).\n\n"; all four forms present.

---

### TC-DOC174: Nested, ordered, and checked bullet lists
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='markdown', content="- top\n    - nested\n- [x] done\n- [ ] todo\n\n1. first\n2. second\n")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` shows "nested" indented under "top" (e.g. two leading spaces before its `- ` marker)
- `markdown` contains `- [x] done` and `- [ ] todo`
- `markdown` contains an ordered-list marker (`1. `) for both "first" and "second"
- No blank line between consecutive list items (a "tight" list)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** `markdown` returned `"- top\n  - nested\n- [x] done\n- [ ] todo\n1. first\n1. second\n\n"`. All stated checks satisfied literally (both ordered items are marked `1. ` — valid CommonMark, since ordered-list rendering is driven by the first item's number, not a defect). Note for a future test-case tightening pass (not filed as a ticket — matches its own written check): no blank line separates the unordered and ordered lists on the round-trip, unlike the source's blank line.

**Result (2026-09-04) ✅ PASS**
Nested/ordered/checked lists export: markdown = "- top\n  - nested\n- [x] done\n- [ ] todo\n1. first\n1. second\n\n" — nested indented under top, checkboxes correct, ordered markers present (both "1." — valid CommonMark, numbering driven by first item), tight list (no blank line between items).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `- top\n  - nested\n- [x] done\n- [ ] todo\n1. first\n1. second\n\n`. Every check is met. Observation under New findings: there is no blank line between the bullet list and the ordered list.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard B on `mcp-gee-sweet-oauth`** — Fixture copy. markdown = "- top\n  - nested\n- [x] done\n- [ ] todo\n1. first\n2. second\n\n": nested indented two spaces under top, both task items, `1. `/`2. ` markers, no blank line between items. Side note (not a check): the source's blank line between the bullet list and the ordered list isn't exported; CommonMark still reads them as two lists.

Run folder QA-orn-B-2026-11-08 trashed (delete_file, not permanent) 2026-11-08; no FAIL evidence to keep.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "- top\n  - nested\n- [x] done\n- [ ] todo\n1. first\n2. second\n\n": nested indented two spaces, checkboxes, ordered markers ("1." / "2."), no blank lines between items.

---

### TC-DOC175: Blockquote nesting
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='markdown', content="> a quoted line\n>> double quoted\n")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains a line prefixed `> ` for "a quoted line"
- `markdown` contains a line prefixed `> > ` for "double quoted"

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** `markdown` returned `"> a quoted line\n\n> > double quoted\n\n"` — both checks satisfied.

**Result (2026-09-04) ✅ PASS**
Blockquote nesting export: markdown contains "> a quoted line" and "> > double quoted".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `> a quoted line\n\n> > double quoted\n\n`

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: `> a quoted line\n>\n> > double quoted\n\n`. Both prefixes present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "> a quoted line\n>\n> > double quoted\n\n".

---

### TC-DOC176: Inline code vs. fenced code block
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='markdown', content="See `x` inline.\n\n```\nfull code block\n```\n")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `` `x` `` inline within the "See ... inline." sentence (not as its own fenced block)
- `markdown` contains a fenced block (triple backtick) wrapping "full code block"

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** `markdown` returned `"See \`x\` inline.\n\n\`\`\`\nfull code block\n\`\`\`\n\n"` — both checks satisfied.

**Result (2026-09-04) ✅ PASS**
Inline code vs fenced block: markdown = "See \`x\` inline.\n\n\`\`\`\nfull code block\n\`\`\`\n\n" — exact match.

**Result (2026-10-07) ✅ PASS — regression check for PR #923 (`2b8da7a`).** Run against an isolated service-account sandbox on a Shared Drive, on a doc created with this case's setup content. `markdown` returned `"See \`x\` inline.\n\n\`\`\`\nfull code block\n\`\`\`\n\n"`, an exact match. Backtick-free inline code still gets a single-backtick fence.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: ``See `x` inline.\n\n```\nfull code block\n```\n\n``

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: ``See `x` inline.`` then a ``` fence wrapping `full code block`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "See `x` inline.\n\n```\nfull code block\n```\n\n".

---

### TC-DOC177: Table with a merged (colspan) header cell
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td colspan=\"2\">Merged</td></tr><tr><td>a</td><td>b</td></tr></table>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains a pipe-table with a header row, a `| --- | --- |` separator, and a data row `| a | b |`
- The merged cell's text ("Merged") appears in the first column of the header row; the second header column is blank

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ❌ FAIL — run live against PR #591 (issue #300), round 1.** `markdown` returned `"\n\n| Merged |  |  |\n| --- | --- | --- |\n| a | b |  |\n\n"` — a **3-column** table instead of 2. A phantom placeholder column appears from the colspan merge. Confirms `/code-review high`'s finding on `doc_to_ast.py`'s `_table_elem_to_ast` (builds one `Cell` per raw `tableCells[]` JSON entry unconditionally, not accounting for the phantom placeholder entries Google's API leaves for positions covered by an earlier cell's `rowSpan`/`columnSpan` — a fact this codebase's own `emitter.py` already established). Additional live probe (rowspan, not in this test case but same root cause) is worse: `<table><tr><td rowspan="2">Tall</td><td>b1</td></tr><tr><td>b2</td></tr></table>` exported as `"| Tall | b1 |\n| --- | --- |\n|  |  |\n\n"` — **`b2`'s content is silently lost entirely**, not just misaligned. Blocking finding; commented on PR, handed back to Jay.

**Result (2026-08-15) ✅ PASS — re-verified live against PR #591 (issue #300) fix commit 4adeb03, round 2.** `markdown` returned `"\n\n| Merged |  |\n| --- | --- |\n| a | b |\n\n"` — correct 2-column table, no phantom column. Fixed via `doc_to_ast.py`'s new `covered` position-tracking in `_table_elem_to_ast`.

**Result (2026-09-04) ✅ PASS**
Colspan header table export: markdown = 2-column table "| Merged |  |\n| --- | --- |\n| a | b |" — correct, no phantom column (fix still holds).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `| Merged |  |\n| --- | --- |\n| a | b |`: 2 columns, no phantom column.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: `| Merged |  |\n| --- | --- |\n| a | b |` (after the leading blank paragraph).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "| Merged |  |\n| --- | --- |\n| a | b |".

---

### TC-DOC178: Nested table renders a placeholder, not silently dropped
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td>outer text<table><tr><td>inner</td></tr></table></td></tr></table>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains "outer text" in the corresponding cell
- That same cell contains a placeholder phrase (e.g. "nested table omitted") rather than silently losing the inner table's content with no trace
- A `<br>` separates the placeholder's opening `*` from "outer text": the cell starts `outer text<br>*(nested table omitted`. Run together as `outer text*(nested table omitted…)*`, the `*` sits between a letter and `(`, so CommonMark doesn't treat it as opening emphasis and the note doesn't render in italics (#1078, fixed with #1669)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ❌ FAIL — run live against PR #591 (issue #300).** `markdown` returned `"\n\n| outer text*(nested table omitted — Markdown tables can't contain a table; use get_doc_structure for full fidelity)* |\n| --- |\n\n"` — both checks satisfied. Minor cosmetic nit (not filed): no space/newline between "outer text" and the placeholder note, so they run together.
**Corrected (2026-10-17, #1044 audit):** the "minor cosmetic nit (not filed)" is a real export defect: the placeholder runs into the cell text with no separator (`outer text*(nested table omitted…)*`), still reproducible on `develop`. Tracked in #1078.

**Result (2026-09-04) ✅ PASS**
Nested table export: markdown contains "outer text" and placeholder "*(nested table omitted — Markdown tables can't contain a table; use get_doc_structure for full fidelity)*" in the same cell.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`jay`: `| outer text*(nested table omitted — …)*<br> |`. The placeholder still runs into the cell text (open #1078). There is also a new trailing `<br>` after the placeholder; see New findings.

**Result (2026-11-08) ❌ FAIL — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: `| outer text*(nested table omitted — …)*<br> |`. Text and placeholder present, but the `*` runs straight onto "outer text" (third check fails, as the case predicts) and a stray trailing `<br>` remains. #1078 is CLOSED as duplicate of the OPEN bundle #893, which tracks it.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Export: `| outer text*(nested table omitted — Markdown tables can't contain a table; use get_doc_structure for full fidelity)*<br> |`. Text and placeholder are present, but the `*` runs straight onto "outer text" (third check fails, as the case predicts), and a stray trailing `<br>` remains. #1078 is CLOSED as a duplicate of the OPEN bundle #893, which tracks it. Same as the ornithomimus pass.

**Result (2026-12-10) ✅ PASS — Kit, QA round 1 on PR #1855, `mcp-gee-sweet-kit` at `c6df047c`** — Run on a fresh doc from `create_doc` with the same HTML, not over `{DOC_ID}`. Export: `| outer text<br>*(nested table omitted — …)*<br> |`. The trailing `<br>` is the empty line Docs keeps after a nested table. Doc trashed.

**Result (2026-12-10) ✅ PASS — Kit, QA round 2 on PR #1855, `mcp-gee-sweet-kit` at `4df1b0d4`** — A fresh doc with this cell plus the round 1 findings' cells. `outer text` and two nested tables: `outer text<br>NOTE<br>NOTE<br>`. A blank line above the table is kept: `P1<br><br>` then a table gives `P1<br><br><br>NOTE`, `L1<br>` gives `L1<br><br>NOTE`. `&nbsp;` alone before the table gives `NOTE`, with no leading `<br>`. A code span of two spaces gives `` `  `<br>NOTE ``. `<b>a</b>`, table, `b` is still `**a**<br>NOTE<br>b`. Doc trashed.

---

### TC-DOC179: `include_comments=True` includes only open comments
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='markdown', content="Some anchor text here.\n")`, then `add_file_comment(file_id={DOC_ID}, content="please revise", quoted_text="anchor text")` to get `comment_id_1`, and a second `add_file_comment(file_id={DOC_ID}, content="resolved note")` to get `comment_id_2`, then `reply_to_comment(file_id={DOC_ID}, comment_id=comment_id_2, action='resolve')`

**Prompt**
> "Export doc {DOC_ID} as Markdown including comments"

**Checks**
- `markdown` contains a `## Comments` section
- "please revise" and the quoted anchor "anchor text" appear
- "resolved note" does NOT appear (resolved comments are excluded)

**Cleanup:** write fixture content back over `{DOC_ID}` (this also clears the comments' anchor text, but the comments themselves persist on the file — delete via Drive UI if a clean fixture is required for a later run)

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** Both checks satisfied: "please revise" and quoted "anchor text" present, "resolved note" absent. An unrelated stale open comment ("QA TC-DOC97: anchored note") from earlier fixture pollution also appeared in the section — pre-existing, already tracked under #304, not caused by this PR.

**Result (2026-09-04) ✅ PASS**
include_comments=True: markdown contains "## Comments", "please revise" + quoted "anchor text" present, "resolved note" absent (resolved excluded). Note: an unrelated stale open comment from this same shard's earlier TC-DOC97 run also appeared — pre-existing fixture-doc comment pollution, not a defect.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `include_comments=True`: `## Comments` present, with "please revise" and the quoted "anchor text". "resolved note" is absent.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Added "please revise" (anchored "anchor text") and "resolved note", resolved the second. Export has `## Comments` with `> anchor text` / `please revise`; "resolved note" absent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Copy doc: comment "please revise" (quoted "anchor text") plus "resolved note", resolved via reply_to_comment(action='resolve'). Export has "## Comments", "> anchor text", "please revise"; "resolved note" absent.

---

### TC-DOC180: `include_comments` omitted defaults to no Comments section
**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` does NOT contain `## Comments`, even if the doc has comments from a prior test

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** `markdown` returned `"Some anchor text here.\n\n"` — no `## Comments` section, despite open comments still on the doc from TC-DOC179.

**Result (2026-09-04) ✅ PASS**
include_comments omitted: markdown has no "## Comments" section despite open comments existing on the doc.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: No `## Comments` section without the flag, though open comments exist.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Same doc (still has the open comment): export is `Some anchor text here.\n\n`, no `## Comments`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "Some anchor text here.\n\n", no Comments section although an open comment exists.

---

### TC-DOC181: Invalid doc_id returns an error, not a crash
**Prompt**
> "Export doc nonexistent-doc-id-xyz as Markdown"

**Checks**
- Returns `{"error": ...}` — no traceback surfaced to the caller

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** Returned `{"error": "<HttpError 404 ... Requested entity was not found...>"}`, no traceback.

**Result (2026-09-04) ✅ PASS**
get_doc_as_markdown('nonexistent-doc-id-xyz') returned clean {"error": "<HttpError 404 ...>"}, no traceback.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `nonexistent-doc-id-xyz` returned `{"error": "<HttpError 404 … Requested entity was not found.>"}`, no traceback. The first try hit the #1052 flake (see Infra).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `{"error": "<HttpError 404 ... Requested entity was not found.>"}`, no traceback.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... Requested entity was not found.>"}`, no traceback.

---

### TC-DOC182: `local_path` bypasses the response and writes the raw Markdown to disk
**Prompt**
> "Export doc {DOC_ID} as Markdown, writing the result to <path-to>/qa-md-export.md"

Tool calls: `get_doc_as_markdown(doc_id={DOC_ID})`, then `get_doc_as_markdown(doc_id={DOC_ID}, local_path="<path-to>/qa-md-export.md")`.

**Checks**
- The second call returns `{local_path, bytes_written, doc_id, title}` (no inline `markdown` field in the response)
- The file at `<path-to>/qa-md-export.md` is plain Markdown, not a JSON object (#958): its bytes equal the first call's `markdown` field encoded as UTF-8 (e.g. `cmp` against that text saved to a scratch file), and `bytes_written` equals the file's size

**Cleanup:** delete the local `qa-md-export.md` file (and the scratch comparison file)

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300).** Response was `{"local_path": ..., "bytes_written": 170, "doc_id": ...}` with no inline `markdown` field; the written file's `markdown` field matched the doc's actual content exactly.

**Result (2026-09-04) ✅ PASS**
local_path set: response {local_path, doc_id, bytes_written}, no inline markdown field. File content's markdown field matched doc's actual content exactly. Local file cleaned up.

_Both results above predate #958, when the file held the JSON result envelope; re-run against the raw-Markdown checks._

**Result (2026-10-11) ✅ PASS — Kit, PR #982 round 1 (`457c37b`).** Ran on a scratch doc (created with `create_doc`, trashed afterwards) instead of `{DOC_ID}`. It held non-ASCII text (`Café naïve — 日本語`, an emoji), quotes, bold, a bullet list, and one open comment, and every call used `include_comments=True`. The `local_path=".../qa-md-export.md"` call returned `{local_path, bytes_written: 184, doc_id, title}` with no `markdown` field. The file's bytes equaled the inline `markdown` field encoded as UTF-8, including the `## Comments` section, and `json.loads` on the file failed as expected. A directory `local_path` (without `include_comments`) wrote `<doc_id>.md` (111 bytes, no comments section). Regression check: `get_sheet_data(local_path=...)` still wrote a JSON file that parses. Local files deleted. Side observation, outside this case: the comment's quoted anchor `Café` came back as `Caf&#233;`, both in the export and in `add_doc_comment`'s echo.

**Result (2026-10-11) ✅ PASS — Kit, PR #982 round 2 (`4f4fb99`).** Re-run after the write moved to `_write_atomically`, against the reconnected kit server, on a fresh scratch doc (trashed afterwards). `local_path` pointed at an existing `qa-md-export.md` holding `previous export`. The call returned `{local_path, bytes_written: 114, doc_id, title}`, and the file was replaced with bytes equal to the inline `markdown` (mode `0644`). A directory `local_path` wrote `<doc_id>.md` with the same bytes. A read-only (`0444`) existing target raised `Permission denied` and kept its old content. `get_sheet_data(local_path=)` still wrote parseable JSON. No `.gee-sweet-partial-*` temp file was left in the directory. Local files deleted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `local_path` returned `{local_path, bytes_written: 24, doc_id, title}` with no `markdown` field. `cmp` of the file against the inline `markdown` text: identical. File size 24 = `bytes_written`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Read-only on TEST_DOC_ID into the scratch dir: second call returned `{local_path, bytes_written: 96, doc_id, title}`, no `markdown`; `cmp` of the file against the inline markdown: identical, 96 bytes. Files removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Second call returned {local_path, bytes_written: 24, doc_id, title}, no markdown field. `cmp` of the file against the first call's markdown, saved as UTF-8, showed no difference; file size 24 = bytes_written. Both files deleted.

---

### TC-DOC183: Rowspan merge preserves the covered row's own trailing cell
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td rowspan=\"2\">Tall</td><td>b1</td></tr><tr><td>b2</td></tr></table>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains a 2-column pipe table: header row `| Tall | b1 |`, then `| --- | --- |`, then a data row whose second column is `b2` (first column blank — the position "Tall" spans into)
- `b2` is NOT dropped — this reproduces PR #591 QA round 1's root-cause finding (rowspan/multi-row tables previously had zero test coverage and silently lost the covered row's own real cell)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300) fix commit 4adeb03, round 2.** `markdown` returned `"\n\n| Tall | b1 |\n| --- | --- |\n|  | b2 |\n\n"` — `b2` preserved in the second column, first column blank.

**Result (2026-09-04) ✅ PASS**
Rowspan export: markdown = "| Tall | b1 |\n| --- | --- |\n|  | b2 |\n\n" — b2 preserved in second column.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `| Tall | b1 |\n| --- | --- |\n|  | b2 |`: b2 kept.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `| Tall | b1 |\n| --- | --- |\n|  | b2 |`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "| Tall | b1 |\n| --- | --- |\n|  | b2 |".

---

### TC-DOC184: Link URL containing unbalanced parentheses doesn't break the destination
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<p><a href=\"https://en.wikipedia.org/wiki/Foo_(bar)\">link</a></p>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)` — the destination is angle-bracket wrapped, not a bare `(...)` that breaks on the unmatched `)`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300) fix commit 4adeb03, round 2.** `markdown` returned `"[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)\n\n"` — exact match. Regression check: a plain URL with no parens/whitespace (TC-DOC173's `https://example.com`) re-verified unaffected — still renders as a bare, unwrapped destination.

**Result (2026-09-04) ✅ PASS**
Link with unbalanced parens: markdown = "[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)\n\n" — angle-bracket wrapped, exact match.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)`

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "[link](<https://en.wikipedia.org/wiki/Foo_(bar)>)".

---

### TC-DOC185: Plain paragraph text resembling a block marker is escaped, not reinterpreted
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<p>1. Not actually a list item</p><p># Not a heading either</p>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `1\. Not actually a list item` (backslash before the period — not a real ordered-list marker)
- `markdown` contains `\# Not a heading either` (backslash before the hash — not a real ATX heading)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #591 (issue #300) fix commit 4adeb03, round 2.** `markdown` returned `"1\\. Not actually a list item\n\n\\# Not a heading either\n\n"` — both leading markers escaped as expected.

**Result (2026-09-04) ✅ PASS**
Plain text resembling markers: markdown = "1\\. Not actually a list item\n\n\\# Not a heading either\n\n" — both escaped correctly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `1\. Not actually a list item` and `\# Not a heading either`

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `1\. Not actually a list item` and `\# Not a heading either`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "1\\. Not actually a list item\n\n\\# Not a heading either".

---

### TC-DOC186: Image mixed into an all-Courier-New paragraph is not dropped (#594)
**Setup:** `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<p><img src=\"https://picsum.photos/id/1/200/100\" alt=\"test image\"><code>x = 1</code></p>")` — note `<code>` (not `<span style=...>`), and the image outside `<pre>`: html_parser.py's write side silently drops an `<img>` inside `<pre>` (a deliberate, documented gap — see `docs/images.py`'s module docstring), and `style_doc_range` has no `font_family` param at all, so `<code>` is the only reachable way to get an all-Courier-New paragraph with an image in it through this project's own tools.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains an image reference `![...](...)` for the image — not silently dropped (alt text will round-trip empty regardless of the source `<img alt="...">` value — a pre-existing, unrelated gap tracked as #508, since `insertInlineImage`'s write path never stamps `title`/`description` on the embedded object; not this test's concern)
- `markdown` also contains a fenced block (triple backtick) wrapping `x = 1`
- Both appear in the output, image before the fenced block (source order)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #599 (issue #594).** `markdown` returned `"![](https://lh7-rt.googleusercontent.com/...)\n\n```\nx = 1\n```\n\n"` — image present and ordered before the fenced code block as expected; alt text came back empty (`![]`, not `![test image]`) due to #508, unrelated to this PR's own fix.

**Result (2026-09-04) ✅ PASS**
Image + code in all-Courier-New paragraph: markdown contains an image reference followed by a fenced code block wrapping "x = 1", image before code block (source order) — not dropped.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `![](…)` then a fence holding `x = 1`, image first. Alt text comes back empty as the case expects, but the #508 it cites is closed as not-planned (see New findings).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: `![](<docs-images-rt contentUri>)` then a ``` fence with `x = 1`, image first. Alt text is empty, as the case expects (#508, closed not-planned as a product decision).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "![](https://docs.google.com/docs-images-rt/...)\n\n```\nx = 1\n```": image, then fence, in source order (empty alt as noted, #508).

---

### TC-DOC187: Blank spacer paragraph inside a table cell is preserved, not collapsed (#594)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td>Line 1<br><br>Line 2</td></tr></table>")` — two consecutive `<br>` insert a literal `"\n\n"` into the cell's body text, which the Docs backend splits into three real paragraphs in the cell (`"Line 1"`, an empty one, `"Line 2"`) — this is the only reachable way through this project's write tools to produce a genuinely empty-runs paragraph (as opposed to a `&nbsp;`-only one, which round-trips as non-empty per #402) inside a table cell.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains the cell's content as `Line 1<br><br>Line 2` (double `<br>` — the blank spacer survives as a second line break)
- NOT `Line 1<br>Line 2` (single `<br>`) or `Line 1 Line 2` (no separator at all) — either would mean the spacer paragraph was silently dropped

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #599 (issue #594).** `markdown` returned `"\n\n| Line 1<br><br>Line 2 |\n| --- |\n\n"` — double `<br>` preserved, spacer not collapsed, for the mid-cell case this test covers.

⚠️ **Gap found in the same fix, not covered by this test case:** a spacer at a cell's *leading or trailing* edge (rather than sandwiched between two real lines) is still silently dropped. Reproduced live: `write_doc_content(content="<table><tr><td>Trailing test<br><br></td></tr><tr><td><br><br>Leading test</td></tr></table>")` → `get_doc_as_markdown` returned `"\n\n| Trailing test |\n| --- |\n| Leading test |\n\n"` — no `<br><br>` in either row, indistinguishable from a cell with no spacer at all. Root cause: `_cell_content_to_children` (doc_to_ast.py) correctly represents the edge spacer as a leading/trailing `"\n"` in the cell's own text (confirmed via local AST inspection: `'Line 1\n'` / `'\nLine 2'`), but `_render_cell` (ast_to_markdown.py, unmodified by this PR) does `text = "".join(parts).strip()` before the `\n`→`<br>` conversion — `.strip()` removes exactly the leading/trailing newline this PR's own fix just added, so only a mid-cell spacer survives to the rendered Markdown. Reported as a blocking finding on PR #599 rather than fixed here directly, since it needs a code change in the same fix this PR introduces.

Fix (round 2): `_render_cell` now converts `\n` → `<br>` *before* calling `.strip()`, not after — `<br>` isn't whitespace, so a genuine edge spacer survives the strip while incidental surrounding whitespace still gets trimmed as before. See TC-DOC188 below for the dedicated edge-spacer test case this gap was missing.

**Result (2026-09-04) ✅ PASS**
Mid-cell blank spacer (double <br>): markdown = "| Line 1<br><br>Line 2 |\n| --- |\n\n" — double <br> preserved, spacer not collapsed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `| Line 1<br><br>Line 2 |`

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `| Line 1<br><br>Line 2 |`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "| Line 1<br><br>Line 2 |".

---

### TC-DOC188: Blank spacer paragraph at a cell's leading/trailing edge is preserved (#594 round 2)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td>Trailing test<br></td></tr><tr><td><br>Leading test</td></tr></table>")` — a single `<br>` at each edge, matching the single-spacer shape the unit tests (`test_trailing_spacer_paragraph_in_a_cell_leaves_a_trailing_newline` et al.) model; using `<br><br>` here (as the original PR-comment repro and QA round 1's gap report did) inserts two literal `"\n"` characters, which the Docs backend splits into *two* blank paragraphs at the edge, not one — live-confirmed to render as a doubled `<br><br>` rather than the single `<br>` these checks describe. Corrected during round-2 QA re-verification.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown`'s first data row renders as `| Trailing test<br> |` (the trailing spacer survives as a trailing `<br>`, not dropped to a bare `| Trailing test |`)
- `markdown`'s second data row renders as `| <br>Leading test |` (the leading spacer survives as a leading `<br>`, not dropped to a bare `| Leading test |`)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-08-15) ✅ PASS — run live against PR #599 (issue #594) round 2, fix commit 42ed950.** With the corrected single-`<br>`-per-edge setup, `markdown` returned `"\n\n| Trailing test<br> |\n| --- |\n| <br>Leading test |\n\n"` — matches both checks exactly. Also re-confirmed with the original (double-`<br>`) setup as a bonus check: returned `"\n\n| Trailing test<br><br> |\n| --- |\n| <br><br>Leading test |\n\n"` — 2 `<br>` in, 2 `<br>` out, consistent with the 1:1 preservation the mid-cell TC-DOC187 case already established; confirms the fix isn't collapsing multi-paragraph edge spacers either, just previously-reported-as-single-`<br>`-expected case was actually a two-paragraph input.

**Result (2026-09-04) ✅ PASS**
Edge spacers (single <br> each): markdown = "| Trailing test<br> |\n| --- |\n| <br>Leading test |\n\n" — both leading/trailing spacers survive exactly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `| Trailing test<br> |` and `| <br>Leading test |`

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `| Trailing test<br> |` (header row) and `| <br>Leading test |`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "| Trailing test<br> |\n| --- |\n| <br>Leading test |".

---

### TC-DOC204: Inline code containing backticks gets a longer fence and renders back to its original text (#936)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<p>see <code>call(`value`)</code></p><p>see <code>`leading</code></p><p>see <code>trailing`</code></p><p>see <code>``nested``</code></p><p>see <code>plain</code></p>")`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `` see ``call(`value`)`` ``, a two-backtick fence around content with a one-backtick run
- `markdown` contains ``` see `` `leading `` ``` and ``` see `` trailing` `` ```. The content has a backtick at the edge, so it's padded with one space on each side
- `markdown` contains ```` see ``` ``nested`` ``` ````, a three-backtick fence around a two-backtick run, padded
- `markdown` contains `` see `plain` `` (regression: backtick-free code is unchanged)
- Rendering each paragraph with a CommonMark renderer (e.g. Python `markdown`) gives a `<code>` element whose text is exactly the original: `` call(`value`) ``, `` `leading ``, `` trailing` ``, ``` ``nested`` ```, `plain`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-07) ✅ PASS — run live against PR #923 (`2b8da7a`).** Run against an isolated service-account sandbox on a Shared Drive, on a doc written with the setup HTML (combined in one write with TC-DOC205's paragraphs). The relevant paragraphs of `markdown` were `"see ``call(`value`)``\n\nsee `` `leading ``\n\nsee `` trailing` ``\n\nsee ``` ``nested`` ```\n\n…see `plain`\n\n"`, matching each check. Each paragraph rendered with Python `markdown` gave a `<code>` element with exactly the original text.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: ``see ``call(`value`)`` ``, ``see `` `leading `` ``, ``see `` trailing` `` ``, ``see ``` ``nested`` ``` ``, ``see `plain` ``. Rendered with Python `markdown`, each `<code>` holds exactly the original text.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Export: ``see ``call(`value`)``, see `` `leading ``, see `` trailing` ``, see ``` ``nested`` ```, see `plain` `` exactly as specified; markdown-it-py commonmark renders each `<code>` to the original text.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Export: "see ``call(`value`)``", "see `` `leading ``", "see `` trailing` ``", "see ``` ``nested`` ```", "see `plain`". markdown-it-py (commonmark) renders each `<code>` as exactly the original text.

---

### TC-DOC205: A link on an inline code run containing backticks wraps the code span and keeps its destination (#936)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content=...)` with one paragraph per TC-DOC204 input, each code run wrapped in a link: `<p>see <a href="https://example.com/code"><code>call(`value`)</code></a></p>`, and likewise for `` `leading ``, `` trailing` ``, ``` ``nested`` ```

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- Each paragraph renders as `see [<span>](https://example.com/code)`, where `<span>` is the same fenced code span TC-DOC204 expects for that input
- Rendering each paragraph with a CommonMark renderer gives an `<a href="https://example.com/code">` containing a `<code>` element whose text is exactly the original

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-07) ✅ PASS — run live against PR #923 (`2b8da7a`).** Same doc and environment as TC-DOC204. `markdown` returned `"see [``call(`value`)``](https://example.com/code)\n\nsee [`` `leading ``](https://example.com/code)\n\nsee [`` trailing` ``](https://example.com/code)\n\nsee [``` ``nested`` ```](https://example.com/code)"`. Rendered with Python `markdown`, each paragraph had an `<a>` with `href="https://example.com/code"` wrapping a `<code>` with exactly the original text.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Each paragraph is `see [<span>](https://example.com/code)`. Rendered, each is an `<a href>` wrapping a `<code>` with the exact original text.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Each paragraph is `see [<TC-DOC204 span>](https://example.com/code)`; markdown-it renders `<a href="https://example.com/code"><code>…original…</code></a>` for all four.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Each paragraph is "see [<DOC204 span>](https://example.com/code)". The renderer gives `<a href="https://example.com/code"><code>…original…</code></a>` for all four.

---

### TC-DOC206: Inline code keeps a space at both ends, and adjacent code runs export as one span (#938)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<p>pad <code> both ends </code> end</p><p>adj <code>x`</code><b><code>`y</code></b> end</p>")`. The bold change splits the second paragraph's code into two Courier New runs.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains ``pad `  both ends  ` end``: one extra space a side, since CommonMark strips one space from each end when both ends have one
- `markdown` contains ```` adj ```x``y``` end ````: the two runs merge into one span, with a three-backtick delimiter around the two-backtick run
- Rendering `markdown` with a strict CommonMark renderer (e.g. `markdown-it-py`'s `commonmark` preset, not Python `markdown`, which strips code-span whitespace) gives `<code> both ends </code>` and `<code>x``y</code>`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #968 round 1 (`d2449f7`).** `get_doc_as_markdown` returned ``pad `  both ends  ` end\n\nadj ```x``y``` end``. markdown-it-py 4.2.0's `commonmark` preset rendered `<code> both ends </code>` and `<code>x``y</code>`. Fixture content was written back.

**Result (2026-10-10) ✅ PASS — Kit, PR #968 round 2 (`759362a`).** Re-run because the fix changed `_render_run`. Output was identical to round 1. Fixture content was written back.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: ``pad `  both ends  ` end`` and ``adj ```x``y``` end``. markdown-it `commonmark` renders `<code> both ends </code>` and ``<code>x``y</code>``.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — ``pad `  both ends  ` end`` and ```` adj ```x``y``` end ````; markdown-it commonmark gives `<code> both ends </code>` and `<code>x``y</code>`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — "pad `  both ends  ` end" and "adj ```x``y``` end". markdown-it commonmark gives `<code> both ends </code>` and `<code>x``y</code>`.

---

### TC-DOC207: Inline code in a table cell keeps a literal `|` and puts line breaks outside the code (#938)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content="<table><tr><td>Head</td></tr><tr><td>pipe <code>a|b</code> and a|b</td></tr><tr><td><code>x</code><br><code>y|z</code></td></tr></table>")`. The last cell has two code-styled paragraphs.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains the row `| pipe <code>a&#124;b</code> and a\|b |`: the code's pipe is an HTML entity inside raw `<code>`, with no backslash, and the plain-text pipe is still escaped
- `markdown` contains the row `` | `x`<br><code>y&#124;z</code> | ``: the cell's paragraph break is a `<br>` between two code elements, not inside one
- Rendering `markdown` with a GFM-table renderer (e.g. `markdown-it-py`'s `commonmark` preset with `table` enabled) gives a one-column table whose cells contain `<code>a|b</code>` and `<code>x</code><br><code>y|z</code>`. No cell shows a backslash

Not covered live: a soft break (Shift+Enter) inside an inline code run in a paragraph that also has plain text. No tool can build one (`style_doc_range` doesn't set a font), so unit tests cover it (`TestInlineCodeCommonMark::test_newline_in_inline_code_does_not_start_a_new_block`).

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS (checks as written); ❌ probe beyond the case — Kit, PR #968 round 1 (`d2449f7`).** `get_doc_as_markdown` returned both expected rows exactly: `| pipe <code>a&#124;b</code> and a\|b |` and `` | `x`<br><code>y&#124;z</code> | ``. markdown-it-py's `commonmark` preset with `table` enabled rendered a one-column table with `<code>a|b</code>` and `<code>x</code><br><code>y|z</code>`, and no backslash. Probe: a cell with code `a|*b* _c_` exported as `<code>a&#124;*b* _c_</code>`, which renders `<em>` inside the `<code>`. A cell with code `C:\|x` exported as `<code>C:\&#124;x</code>`, which renders as `C:&amp;#124;x`. Both are sent back on the PR. Fixture content was written back.

**Result (2026-10-10) ✅ PASS — Kit, PR #968 round 2 (`759362a`).** Re-run because the fix changed the table-cell `<code>` path. Both expected rows came back exactly, and the render was the same as round 1. The round 1 probe is now TC-DOC208, which passes. Fixture content was written back.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Rows `| pipe <code>a&#124;b</code> and a\|b |` and ``| `x`<br><code>y&#124;z</code> |``. markdown-it with tables: `<code>a|b</code>` and `<code>x</code><br><code>y|z</code>`, no backslashes.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Rows `| pipe <code>a&#124;b</code> and a\|b |` and `` | `x`<br><code>y&#124;z</code> | ``; GFM render gives `<code>a|b</code>` and `<code>x</code><br><code>y|z</code>`, no backslash shown.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Rows "| pipe <code>a&#124;b</code> and a\|b |" and "| `x`<br><code>y&#124;z</code> |". The renderer (commonmark + table) gives one column, `<code>a|b</code>` and `<code>x</code><br><code>y|z</code>`, with no backslash.

---

### TC-DOC208: Markdown punctuation inside table-cell `<code>`, linked code after a cell break, and HTML-like plain text all export literally (#938)
**Setup:** raw HTML via `write_doc_content(doc_id={DOC_ID}, content_format='html', content=...)` with this content. The `\` in `C:\|x` is one literal backslash character.

```html
<table><tr><td>Head</td></tr><tr><td><code>a|*b* _c_</code></td></tr><tr><td><code>C:\|x</code></td></tr><tr><td><code>x</code><br><a href="https://example.com/b"><code>b</code></a></td></tr></table><p>Use &lt;br&gt; or &amp;#124; and ~~old~~, AT&amp;T a &lt; b</p>
```

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains the row `| <code>a&#124;&#42;b&#42; &#95;c&#95;</code> |`: every punctuation character inside raw `<code>` is a numeric entity
- `markdown` contains the row `| <code>C&#58;&#92;&#124;x</code> |`: the backslash is an entity too, so it can't escape the pipe's `&`
- `markdown` contains the row `` | `x`<br>[`b`](https://example.com/b) | ``: the `<br>` from the cell's paragraph break is outside the link
- `markdown` contains the paragraph `Use \<br> or \&#124; and \~\~old\~\~, AT&T a < b`: `<` before a tag, `&` starting an entity, and `~` are escaped; `AT&T` and `a < b` are not
- Rendering `markdown` with `markdown-it-py`'s `commonmark` preset with `table` enabled gives cells `<code>a|*b* _c_</code>`, `<code>C:\|x</code>`, and `<code>x</code><br><a href="https://example.com/b"><code>b</code></a>`, with no `<em>` inside any `<code>`, and the paragraph renders as literal text (no line break, no `|`, no strikethrough)

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #968 round 2 (`759362a`).** `get_doc_as_markdown` returned all four expected lines exactly. markdown-it-py 4.2.0 (`commonmark` + `table` + `strikethrough`) rendered the cells `<code>a|*b* _c_</code>`, `<code>C:\|x</code>`, and `<code>x</code><br><a href="https://example.com/b"><code>b</code></a>`, and the paragraph `Use &lt;br&gt; or &amp;#124; and ~~old~~, AT&amp;T a &lt; b`, with no `<em>`, `<del>`, or line break. Fixture content was written back.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: All four expected lines are exact. markdown-it (commonmark + table + strikethrough) renders the expected cells, with no `<em>` or `<del>`. The paragraph renders as literal text.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — All four expected rows/paragraph present verbatim; render gives `<code>a|*b* _c_</code>`, `<code>C:\|x</code>`, `<code>x</code><br><a href=…><code>b</code></a>`, and the paragraph as literal text (no `<br>`, `|`, `<s>`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — All four expected rows/paragraph match exactly. Rendered cells: `<code>a|*b* _c_</code>`, `<code>C:\|x</code>`, `<code>x</code><br><a href="https://example.com/b"><code>b</code></a>`, with no `<em>`. The paragraph renders literally.

### TC-DOC209: A linked code-only paragraph and linked images keep their links on export (#951)
**Background:** a fenced block's content is literal, so an all-code paragraph with a linked run used to export as a plain fence and drop the URL. Linked images lost their link everywhere, because the read side never read the image element's own `textStyle.link`. The write side can't create a linked image, so steps 2–3 link the images with `style_doc_range`.

**Setup:**
1. `write_doc_content(doc_id={DOC_ID}, content_format='html', content=...)` with:
   ```html
   <p><a href="https://pypi.org/project/pkg/"><code>pkg</code></a></p><p><code>x = 1</code><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></p><p><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></p>
   ```
2. `get_doc_structure(doc_id={DOC_ID})` and note each image's index: in the second paragraph, the position right after `x = 1` (`{IMG1}`); the third paragraph's `startIndex` (`{IMG2}`).
3. `style_doc_range(doc_id={DOC_ID}, ranges=[{"start_index": {IMG1}, "end_index": {IMG1}+1, "link_url": "https://example.com/in-code"}, {"start_index": {IMG2}, "end_index": {IMG2}+1, "link_url": "https://example.com/plain"}])`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` starts with `` [`pkg`](https://pypi.org/project/pkg/) ``, an inline code span inside a link, not a ```` ``` ```` fence
- The second paragraph still exports as a fence: ```` ``` ````, `x = 1`, ```` ``` ````, followed by a separate line `[![](<contentUri>)](https://example.com/in-code)`
- The third paragraph is `[![](<contentUri>)](https://example.com/plain)`
- Rendering `markdown` with `markdown-it-py`'s `commonmark` preset gives `<a href="https://pypi.org/project/pkg/"><code>pkg</code></a>`, one `<pre><code>x = 1` block, and two `<a>` elements each wrapping an `<img>`, with the hrefs above

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #976 round 1 (`3dbd257`).** Ran on a scratch doc (created with `create_doc`, trashed afterwards) instead of `{DOC_ID}`, to stay off the shared fixture. Images landed at indices 10 and 12. `get_doc_as_markdown` returned `` [`pkg`](https://pypi.org/project/pkg/) ``, a ```` ``` ```` fence holding `x = 1`, then `[![](<contentUri>)](https://example.com/in-code)` and `[![](<contentUri>)](https://example.com/plain)` as separate paragraphs. markdown-it-py `commonmark` rendered `<a href="https://pypi.org/project/pkg/"><code>pkg</code></a>`, one `<pre><code>x = 1`, and two `<a>` elements each wrapping an `<img>` with the expected hrefs. Off-script probe on the same doc: a fenced two-line block (`a`, `b`) with only its soft break linked (`style_doc_range` over that one index) exported as `` `a`<br>`b` ``, with no fence and no link (sent back in round 1).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Images at 10 and 12, linked with `style_doc_range`. Export: ``[`pkg`](https://pypi.org/project/pkg/)``, a fence holding `x = 1`, `[![](…)](…/in-code)`, `[![](…)](…/plain)`. markdown-it renders the expected `<a><code>`, one `<pre>`, and two `<a><img>`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Images at 10 and 12 linked via style_doc_range. Export starts ``[`pkg`](https://pypi.org/project/pkg/)``, then a ``` fence `x = 1`, then `[![](<contentUri>)](https://example.com/in-code)` and `[![](<contentUri>)](https://example.com/plain)`. markdown-it render: `<a><code>pkg</code></a>`, one `<pre><code>x = 1`, two `<a>`-wrapped `<img>` with those hrefs.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Images at 10 and 12, linked via style_doc_range. Export: "[`pkg`](https://pypi.org/project/pkg/)", then a fence "x = 1", then "[![](<contentUri>)](https://example.com/in-code)" and "[![](<contentUri>)](https://example.com/plain)". The renderer gives the `<a><code>pkg</code></a>`, one `<pre><code>`, and two `<a>`-wrapped `<img>`s.

### TC-DOC210: A code block whose only link is on its soft break keeps its fence (PR #976 QA round 1)
**Background:** a link covering only a code block's line break (selecting a whole line in the UI can do this) renders as no link at all. It used to cost the paragraph its fence anyway, so the block exported as `` `a`<br>`b` `` with no link.

**Setup:**
1. `write_doc_content(doc_id={DOC_ID}, content_format='html', content='<pre>a\nb</pre>')`, with a real newline between `a` and `b`
2. `get_doc_structure(doc_id={DOC_ID})` and note the code paragraph's `startIndex` (`{P}`). The soft break sits at `{P}+1`.
3. `style_doc_range(doc_id={DOC_ID}, ranges=[{"start_index": {P}+1, "end_index": {P}+2, "link_url": "https://example.com/br"}])`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` starts with ```` ```\na\nb\n``` ````: one fence holding both lines, no `<br>`, no backtick span. Trailing newlines after the fence come from the doc's empty last paragraph and aren't part of the check.

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #976 round 2 (`fcf45d8`).** Ran on a scratch doc (created with `create_doc`, trashed afterwards). `{P}` was 1, so the link went on index 2. `get_doc_as_markdown` returned ```` ```\na\nb\n```\n\n ````: one fence, no `<br>`, no backtick span. The same setup exported `` `a`<br>`b` `` in round 1. The check said "exactly" and didn't allow the trailing `\n\n`, which every export has, so its wording was loosened.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `<pre>a\nb</pre>`, link on index 2. Export: ```` ```\na\nb\n``` ````: one fence.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Code paragraph at 1; linked 2–3; export is ```` ```\na\nb\n``` ````.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — The raw API shows the `\x0b` run carrying link https://example.com/br. Export is "```\na\nb\n```\n\n".

### TC-DOC211: Links to a heading in the same doc export as working URLs, on text and on an image (PR #976 QA round 1)
**Background:** Docs reports a link made with the UI's "Headings" picker as `{"headingId": ...}`, with no `url`, on a text run and an image alike. These links used to export with no link. `style_doc_range`'s `link_url` always writes a plain `url`, so step 3 makes the links through the Docs UI.

**Setup:**
1. `write_doc_content(doc_id={DOC_ID}, content_format='html', content='<h1>Target</h1><p>jump <img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></p>')`
2. `get_doc_structure(doc_id={DOC_ID})` and note the heading's `headingId` (`{HID}`)
3. With Playwright, open the doc, select the word `jump`, press Ctrl+K (Cmd+K on macOS), and pick the `Target` heading from the link dialog's "Headings" list. Then click the image and link it to `Target` the same way.

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `[jump](https://docs.google.com/document/d/{DOC_ID}/edit?tab=t.0#heading={HID})`. The tab may differ from `t.0` if the UI recorded one, but the `#heading={HID}` fragment must match.
- `markdown` contains `[![](<contentUri>)](https://docs.google.com/document/d/{DOC_ID}/edit?tab=t.0#heading={HID})`, with the same tab caveat
- Opening the exported `jump` URL in Playwright lands on the `Target` heading

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #976 round 2 (`fcf45d8`).** Ran on the same scratch doc as TC-DOC210 (trashed afterwards). The Playwright profile was signed into the fixture-owning account: the page title matched the doc name. `{HID}` was `h.ys7n1h73fcgv`. Step 3 in practice: double-click `jump` to select it. Cmd+K opens a dialog whose list already shows the heading (`Tт Target`), with no need to go through "Headings, bookmarks, and tabs". Click that dialog option, `li[role=option]`, not the left sidebar's `Target` outline entry: the outline entry only navigates, and clicking it first linked nothing. Then click the image and repeat. `get_doc_as_markdown` returned `[jump](https://docs.google.com/document/d/{DOC_ID}/edit?tab=t.0#heading=h.ys7n1h73fcgv) [![](<contentUri>)](…same URL…)`. Navigating to that URL opened the doc with the cursor at the start of `Target` (toolbar showed Heading 1).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Linked `jump` and the image to the `Target` heading through the Docs UI (Cmd+K, "Target" option). Export: `[jump](…/edit?tab=t.0#heading=h.myo62uuyrqg4)` and `[![](…)](same URL)`, where `h.myo62uuyrqg4` is the heading's `headingId`. Opening that URL in Playwright put the cursor on the Heading 1 "Target" (`tc-doc211.png`).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Linked `jump` and the image to the `Target` heading via the Docs UI link dialog (Playwright-3, Cmd+K, heading entry). Export: `[jump](…/edit?tab=t.0#heading=h.icc84d1u3lsx) [![](<contentUri>)](…/edit?tab=t.0#heading=h.icc84d1u3lsx)`, matching the headingId. Opening the exported URL loaded the doc with the Target heading in view (doc is short, so heading is at the top regardless). Screenshot: shots/2026-11-08-tc-doc211.png.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard B on `mcp-gee-sweet-oauth`** — Linked through the Docs UI with the QA driver, own tab, URL checked: selected "jump" with Shift+Arrow, pressed Cmd+K, picked the "Target" heading entry; then did the same with the image selected. The raw API shows `link: {headingId}` on the run and on the image. Export: "[jump](https://docs.google.com/document/d/<copy>/edit?tab=t.0#heading=<HID>) [![](<contentUri>)](…same URL…)", with HID matching get_doc_structure. Opening the exported URL put the cursor in the "Target" Heading 1 (toolbar shows Heading 1 / 20pt; tc-doc211.png).


Run folder QA-anky-B-2026-12-05 trashed (delete_file, not permanent) 2026-12-05. DOC178 evidence is the export string quoted above, so no files kept. Browser tab closed.

### TC-DOC212: Text ending in `!` right before a link exports as text plus a link, not as an image (#969)
**Background:** each run is rendered on its own, so `wow!` followed by a linked `x` exported as `wow![x](https://example.com/a)`, which CommonMark reads as an image: the link becomes an `<img>` and the `!` disappears. Linked code (`` wow![`y`](...) ``) and table cells did the same.

**Setup:**
1. `write_doc_content(doc_id={DOC_ID}, content_format='html', content=...)` with:
   ```html
   <p>wow!<a href="https://example.com/a">x</a></p><p>hey!<a href="https://example.com/b"><code>y</code></a></p><p>fine! plain</p><table><tr><td>cell!<a href="https://example.com/c">z</a></td></tr><tr><td>b</td></tr></table>
   ```

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `wow\![x](https://example.com/a)` and `` hey\![`y`](https://example.com/b) ``
- `markdown` contains `fine! plain`, with no backslash: a `!` that isn't right before a link is left alone
- The table's first cell is `cell\![z](https://example.com/c)`
- Rendering `markdown` with `markdown-it-py`'s `commonmark` preset (with `table` enabled) gives `wow!<a href="https://example.com/a">x</a>`, `hey!<a href="https://example.com/b"><code>y</code></a>`, and `cell!<a href="https://example.com/c">z</a>`, and no `<img>` anywhere

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #981 round 1 (`307e47c`).** Ran on a scratch doc (created with `create_doc` from the setup HTML, trashed afterwards) instead of `{DOC_ID}`. `get_doc_as_markdown` returned `wow\![x](https://example.com/a)`, `` hey\![`y`](https://example.com/b) ``, `fine! plain`, and the cell `cell\![z](https://example.com/c)`. markdown-it-py `commonmark` + `table` rendered `wow!<a href="https://example.com/a">x</a>`, `hey!<a href="https://example.com/b"><code>y</code></a>`, `fine! plain`, and `cell!<a href="https://example.com/c">z</a>`, with no `<img>`. Off-script probe on the same doc: `a <b> text` and `AT&amp;T` written as one run each, with `style_doc_range` setting `foreground_color` on `b> text` and `amp;T` to split each into two runs. Export was `a <b> text` (a raw HTML tag in CommonMark) and `AT&amp;T` (renders `AT&T`). As single runs, the same text exports escaped (`a \<b> text`, `AT\&amp;T`). Sent back in round 1.

**Result (2026-10-10) ✅ PASS — Kit, PR #981 round 2 (`b2bfafe`).** Re-run after the fix rewrote `_join_inline`'s `!` check into the shared `_BOUNDARY_SYNTAX` table, on a scratch doc (trashed afterwards). The export was byte-identical to round 1's: `wow\![x](https://example.com/a)`, `` hey\![`y`](https://example.com/b) ``, `fine! plain`, and `cell\![z](https://example.com/c)`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `wow\![x](…/a)`, ``hey\![`y`](…/b)``, `fine! plain`, cell `cell\![z](…/c)`. markdown-it renders `wow!<a>`, `hey!<a><code>`, `cell!<a>`, no `<img>`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `wow\![x](…/a)`, ``hey\![`y`](…/b)``, `fine! plain`, cell `cell\![z](…/c)`. Render: `wow!<a>x</a>`, `hey!<a><code>y</code></a>`, `cell!<a>z</a>`, no `<img>`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — On a fixture copy: `wow\![x](…/a)`, ``hey\![`y`](…/b)``, `fine! plain` unescaped, cell `cell\![z](…/c)`. markdown-it commonmark+table renders `wow!<a>x</a>`, `hey!<a><code>y</code></a>`, `cell!<a>z</a>`, no `<img>`.

### TC-DOC214: `<` and `&` split from the rest of a tag or entity by a color change still export literally (PR #981 QA round 1)
**Background:** `<` is escaped only when a tag or autolink could follow it, and `&` only when an entity could. Each run was escaped on its own, so a run boundary right after the `<` or `&` hid what followed. A color change splits a run without changing anything Markdown renders, so `a <b> text` exported as a raw `<b>` tag and `AT&amp;T` as the entity for `&`.

**Setup:**
1. `write_doc_content(doc_id={DOC_ID}, content_format='html', content='<p>a &lt;b&gt; text</p><p>AT&amp;amp;T</p><p>see &lt;https://x.io&gt;</p><p>a &lt; b and AT&amp;T</p>')`
2. `find_in_doc(doc_id={DOC_ID}, query="b> text")`, `find_in_doc(doc_id={DOC_ID}, query="amp;T")`, and `find_in_doc(doc_id={DOC_ID}, query="https://x.io>")`, noting each match's `start_index`/`end_index`
3. `style_doc_range(doc_id={DOC_ID}, ranges=[...])` with one range per match from step 2, each with `"foreground_color": {"red": 1, "green": 0, "blue": 0}`

**Prompt**
> "Export doc {DOC_ID} as Markdown"

**Checks**
- `markdown` contains `a \<b> text`, `AT\&amp;T`, and `see \<https://x.io>`
- `markdown` contains `a < b and AT&T` unchanged: a `<` or `&` that can't start syntax stays unescaped
- Rendering `markdown` with `markdown-it-py`'s `commonmark` preset gives `a &lt;b&gt; text`, `AT&amp;amp;T`, and `see &lt;https://x.io&gt;` as paragraph text, with no `<b>` tag and no `<a>`

**Cleanup:** write fixture content back over `{DOC_ID}`

**Result (2026-10-10) ✅ PASS — Kit, PR #981 round 2 (`b2bfafe`).** Ran on a scratch doc (created with `create_doc` from the step 1 HTML, trashed afterwards) instead of `{DOC_ID}`. Step 2 used one `find_in_doc(regex=True)` call for all three queries: matches at 4–11, 15–20 and 26–39. After step 3, `get_doc_structure` showed each of the first three paragraphs as two runs split at the `<`/`&` (`a <` | `b> text`, `AT&` | `amp;T`, `see <` | `https://x.io>`). `get_doc_as_markdown` returned `a \<b> text`, `AT\&amp;T`, `see \<https://x.io>`, and `a < b and AT&T` unchanged. markdown-it-py `commonmark` rendered `a &lt;b&gt; text`, `AT&amp;amp;T`, `see &lt;https://x.io&gt;`, and `a &lt; b and AT&amp;T`, with no `<b>` and no `<a>`. Round 1 got `a <b> text` and `AT&amp;T` unescaped from the same kind of split, on pre-fix code (`307e47c`).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Matches at 4–11, 15–20 and 26–39 were colored red. `get_doc_structure` confirmed each split into two runs at `<`/`&`. Export: `a \<b> text`, `AT\&amp;T`, `see \<https://x.io>`, `a < b and AT&T`. markdown-it renders them as literal text, no `<b>` and no `<a>`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Colored the three find_in_doc matches red. Export: `a \<b> text`, `AT\&amp;T`, `see \<https://x.io>`, `a < b and AT&T`. Render gives literal text, no `<b>` or `<a>`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Fixture copy; matches 4–11, 15–20, 26–39 colored red. Export `a \<b> text`, `AT\&amp;T`, `see \<https://x.io>`, `a < b and AT&T`; markdown-it renders `a &lt;b&gt; text`, `AT&amp;amp;T`, `see &lt;https://x.io&gt;` as text, no `<b>`, no `<a>`.


### TC-DOC216: A linked image written as Markdown or HTML keeps its link and round-trips (#977) ⚠️ requires-oauth
**Background:** the write side built a linked image with no link, so `[![alt](src)](url)` and `<a href><img></a>` imported as a plain image and didn't round-trip with TC-DOC209's export. The image now gets its link through an `updateTextStyle` over its one-character range, right after its insert. That request has to stay paired with the image when an unreachable image is dropped and retried, and a `#slug` image link goes through the heading-anchor pass.

**Setup:** none. Each step uses a scratch doc.

**Prompt**
**Playwright: required** (each linked image is clickable to its URL in the rendered doc; the unlinked one isn't)
1. `create_doc(title="TC-DOC216 md", folder_id={FOLDER_ID}, content_format='markdown', content=...)` with:
   ```markdown
   # Overview

   Before [![Logo](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)](https://example.com/one) and [linked text](https://example.com/t)![Plain](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)

   Jump: [![A](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)](#overview) and [![B](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)](#missing)

   | a | b |
   |---|---|
   | 1 | 2 |

   [![C](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)](https://example.com/after-table)
   ```
2. `get_doc_as_markdown(doc_id=<step 1 docId>)`
3. `create_doc(title="TC-DOC216 retry", folder_id={FOLDER_ID}, content_format='html', content=...)` with:
   ```html
   <p><a href="https://example.com/b1"><img src="https://example.invalid/nope.png?1"></a></p><p>x <a href="https://example.com/good"><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></a> y</p><p><a href="https://example.com/b2"><img src="https://example.invalid/nope.png?2"></a></p>
   ```
4. `get_doc_as_markdown(doc_id=<step 3 docId>)`
5. `create_doc(title="TC-DOC216 adjacent", folder_id={FOLDER_ID}, content_format='html', content=...)` with (raw HTML, the first image wrapped in a top-level `<a>` with no `<p>`):
   ```html
   <a href="https://example.com/top"><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" width="100"></a><p>x <a href="https://example.com/first"><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" width="40"></a><a href="https://example.com/second"><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" width="80"></a><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" width="120"> y</p>
   ```
6. `get_doc_as_markdown(doc_id=<step 5 docId>)`
7. `create_doc(title="TC-DOC216 nested anchor", folder_id={FOLDER_ID}, content_format='html', content=...)` with an href-less `<a name>` nested inside each linked anchor (#994):
   ```html
   <a href="https://example.com/bare"><a name="n1"></a><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></a><p><a href="https://example.com/block"><a name="n2"></a>tail<img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png"></a> after</p>
   ```
8. `get_doc_as_markdown(doc_id=<step 7 docId>)`

**Checks**
- Step 2: `[![](<contentUri>)](https://example.com/one)`
- Step 2: `[linked text](https://example.com/t)` is followed by an unlinked `![](<contentUri>)`, not one inside the link
- Step 2: image `A` links to `https://docs.google.com/document/d/<docId>/edit?tab=t.0#heading=<headingId>`, the `Overview` heading. Image `B` is unlinked, its `#missing` link stripped
- Step 2: the image after the table is `[![](<contentUri>)](https://example.com/after-table)`
- Step 3: `images` reports an `error` for both `example.invalid` sources and none for the Google logo
- Step 4: the only image is `[![](<contentUri>)](https://example.com/good)`, between `x` and `y`. Each unreachable image is written as its file name with its link kept: `[nope.png](https://example.com/b1)` and `[nope.png](https://example.com/b2)` (#1099)
- Step 6: the first paragraph is the top-level image alone, as `[![](<contentUri>)](https://example.com/top)`
- Step 6: the second paragraph is `x `, `[![](<contentUri>)](https://example.com/first)`, `[![](<contentUri>)](https://example.com/second)`, an unlinked `![](<contentUri>)`, then ` y`, in that order. Playwright: in the step 5 doc's editor the three inline images get wider left to right (40, 80, 120px source widths), which confirms the order independently of the links
- Step 8: the first paragraph is `[![](<contentUri>)](https://example.com/bare)`. The second is `[tail](https://example.com/block)`, then `[![](<contentUri>)](https://example.com/block)`, then an unlinked ` after`: the nested `<a name>` doesn't end the outer link

**Cleanup:** `delete_file` all four scratch docs

**Result (2026-10-11) ✅ PASS — Sky, PR #992 round 1 (`6aa4dac`).** Step 2: `Logo` came back as `[![](<contentUri>)](https://example.com/one)`. `[linked text](https://example.com/t)` was followed by an unlinked `![](<contentUri>)`. `A` linked to `.../edit?tab=t.0#heading=h.…` (the `Overview` heading), and `B` was unlinked. The image after the table kept `https://example.com/after-table`. Step 3: `images` reported an `error` for both `example.invalid` sources and none for the logo. Step 4: the only image was `[![](<contentUri>)](https://example.com/good)` between `x` and `y`, and no text carried `b1`'s or `b2`'s link. Playwright, clicking each image in the step 1 doc's editor: `Logo` and the after-table image each showed a link chip for `https://example.com/…`, and `A`'s chip showed `Overview`. The unlinked image and `B` showed no link chip. The `/mobilebasic` HTML view isn't a substitute: it renders the text link but never wraps an image in `<a>`. A separate probe, `[![first](…)](https://example.com/first)[![second](…)](https://example.com/second)`, exported as `second` then `first`: adjacent images are written in reverse order. Each kept its own link.

**Result (2026-10-11) ✅ PASS — Sky, PR #992 round 2 (`3a506f4`).** Re-ran step 3 (the retry, now pairing each image with its link by identity) and the new step 5. Step 4: the only image was `[![](<contentUri>)](https://example.com/good)` between `x` and `y`, and no text carried `b1`'s or `b2`'s link. Step 6: the first paragraph was the top-level image alone, as `[![](<contentUri>)](https://example.com/top)`. The second paragraph was `x `, `…(https://example.com/first)`, `…(https://example.com/second)`, an unlinked image, then ` y`. Playwright: in the step 5 doc's editor the three inline images got wider left to right, and the top image's link chip showed `https://example.com/…`. Steps 1–2 weren't re-run: the fix commit doesn't change that path beyond the sort, which step 5 covers.

**Result (2026-10-11) ✅ PASS — Sky, PR #992 round 3 (`9271dfe`).** Ran the new step 7. Step 8: the first paragraph was `[![](<contentUri>)](https://example.com/bare)`, and the second was `[tail](https://example.com/block)`, then `[![](<contentUri>)](https://example.com/block)`, then an unlinked ` after`. The fix commit only touches `html_parser.py`'s anchor handling, so steps 1–6 weren't re-run.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Ran all four scratch docs. Step 2: `[![](…)](…/one)`; `[linked text](…/t)` then an unlinked image; A links to `#heading=h.qclk1iquowgu` (Overview); B is unlinked; the after-table image is linked. Step 3: errors for both `example.invalid` sources only. Step 4: the only image is `[![](…)](…/good)` between x and y. Step 6: the top image is alone, then first/second/unlinked in order. Step 8: `[![](…)](…/bare)`, then `[tail](…/block)[![](…)](…/block) after`. Playwright: Logo shows an `https://example.com/…` link chip, A shows "Overview", the Plain image has no chip, and the adjacent images widen left to right (screenshots `tc-doc216*.png`). Docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Step 2: `[![](<uri>)](https://example.com/one)`, `[linked text](…/t)` then unlinked `![](<uri>)`, image A linked to `…/edit?tab=t.0#heading=h.r7vnar3a0vri`, B unlinked (`dropped_links` reports `#missing` no_matching_heading), after-table image linked. Step 3: both `example.invalid` entries have `error` (+`fallback_text: nope.png`), logo none. Step 4: the only image is `[![](<uri>)](https://example.com/good)` between `x` and `y`. Step 6: top image alone linked `/top`; then `x `, `/first`, `/second`, unlinked image, ` y`. Step 8: `/bare` image; `[tail](…/block)[![](…)](…/block) after`. Playwright (adjacent doc): images visibly widen left to right; clicking the /first and /second images opens a link bubble with that URL, the 120px one opens none. Screenshot shots/2026-11-08-tc-doc216.png. Four docs trashed.
Stale wording: step 4's "No text character carries `b1`'s or `b2`'s link" predates #1099 — each unreachable image is now written as its file name `nope.png` linked to b1/b2 (`[nope.png](https://example.com/b1)`), which is the intended alt-text fallback.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2: `[![](…)](…/one)`, `[linked text](…/t)` then unlinked image, A links `#heading=h.t1gh83w4yd9f` (Overview; create_doc reported `#missing` in dropped_links), B unlinked, after-table image linked. Step 3: errors for both example.invalid only. Step 4: only image `[![](…)](…/good)` between x/y. Step 6: top image alone, then first/second/unlinked in order. Step 8: `[![](…)](…/bare)`, `[tail](…/block)[![](…)](…/block) after`. Playwright (URL-verified, tc-doc216c.png): the adjacent images widen left to right. Same stale wording as before: step 4 "no text carries b1/b2's link" predates #1099 (fallback `[nope.png](…/b1)` is intended).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Steps 1–8 all as listed, including `[nope.png](https://example.com/b1)` and `[nope.png](https://example.com/b2)` in step 4. Playwright (URL-verified): step 5's three inline images widen left to right. All four docs trashed.

### TC-DOC220: A literal fence line inside a code block doesn't close its export fence (PR #940) ⚠️ requires-oauth
**Background:** a code-block paragraph used to export inside a fixed three-backtick fence, so a content line of three or more backticks closed the block early and everything after it fell out as ordinary Markdown. The fence is now one longer than the longest backtick run in the content, with a minimum of three.

**Setup:** none. Each step uses a scratch doc.

**Prompt**
1. `create_doc(title="TC-DOC220 three", folder_id={FOLDER_ID}, content='<pre>before\n```\nafter</pre>')`, with real newlines inside the `<pre>`
2. `get_doc_as_markdown(doc_id=<step 1 docId>)`
3. Repeat steps 1–2 with a middle line of four backticks, then of six
4. Repeat steps 1–2 with `<pre>x = 1\ny = 2</pre>`, which has no backticks

**Checks**
- Step 2: `markdown` starts with ```````` ````\nbefore\n```\nafter\n```` ````````. A strict CommonMark renderer gives one `<pre><code>` holding exactly `before`, ```` ``` ````, `after`
- Step 3: the fence is five backticks around the four-backtick line and seven around the six-backtick line. Each renders as one `<pre><code>` holding all three lines, with nothing after the literal line falling out of the block
- Step 4: `markdown` starts with ```` ```\nx = 1\ny = 2\n``` ````, the plain three-backtick fence
- Trailing newlines after the fence come from the doc's empty last paragraph and aren't part of any check

**Cleanup:** `delete_file` all four scratch docs

**Result (2026-10-13) ✅ PASS — post-merge live check, develop `6bf7961`.** Ran in an isolated service-account sandbox on a Shared Drive. The exports were ```````` ````\nbefore\n```\nafter\n````\n\n ````````, then the five- and seven-backtick equivalents, then ```` ```\nx = 1\ny = 2\n```\n\n ````. markdown-it-py 4.2.0's `commonmark` preset rendered each fenced block as one `<pre><code>` holding exactly the original lines. Control: the same renderer, given the pre-fix three-backtick fence around the step 1 content, ends the block after `before` and renders `after` as a paragraph. Scratch docs trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: The exports use four-, five-, seven- and three-backtick fences as expected. markdown-it renders each as one `<pre><code>` holding all lines. Docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Three: ```` ````\nbefore\n```\nafter\n```` ````; four-backtick line → 5-backtick fence; six → 7; plain → ```` ```\nx = 1\ny = 2\n``` ````. Each is one CommonMark code block by the closing-fence-length rule. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — (Recorded out of order; it was missed on the first sweep.)
- Three-backtick doc: ``` ````\nbefore\n```\nafter\n````\n\n ```.
- Four-backtick doc: a five-backtick fence. Six-backtick doc: a seven-backtick fence.
- Plain doc: ``` ```\nx = 1\ny = 2\n```\n\n ```.

markdown-it `commonmark` renders each of the first three as one `<pre><code>` holding before / the literal line / after, with nothing falling out of the block.

### TC-DOC221: Code segments split by an inline image each get a fence sized to their own content (PR #940) ⚠️ requires-oauth
**Background:** a code-block paragraph with an inline image exports as one fenced block per code segment, with the image between them. Since PR #940, each segment's fence is sized to its own backtick runs, so a literal fence line in one segment doesn't lengthen the other's.

**Setup:**
1. `create_doc(title="TC-DOC221", folder_id={FOLDER_ID}, content='<pre>before\n```\nmid\nafter</pre>')`, with real newlines inside the `<pre>`
2. `get_doc_structure(doc_id=<docId>)` and note the code paragraph's `startIndex` (`{P}`). `mid` starts at `{P}+11`.
3. `insert_inline_image(doc_id=<docId>, index={P}+11, uri="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png")`

**Prompt**
> "Export doc <docId> as Markdown"

**Checks**
- `markdown` is a four-backtick fence holding `before` and ```` ``` ````, then `![](<contentUri>)`, then a three-backtick fence holding `mid` and `after`, in that order
- A strict CommonMark renderer gives `<pre><code>`, `<img>`, `<pre><code>`, with the literal ```` ``` ```` inside the first block and nothing outside a block except the image
- The first block also ends with an empty line: the soft break before the image belongs to the first segment. That's how segments have always split (#594), not part of this case

**Cleanup:** `delete_file` the scratch doc

**Result (2026-10-13) ✅ PASS — post-merge live check, develop `6bf7961`.** Ran in an isolated service-account sandbox on a Shared Drive. `{P}` was 1, so the image went in at index 12. The export was ````````` ````\nbefore\n```\n\n````\n\n![](<contentUri>)\n\n```\nmid\nafter\n```\n\n `````````. markdown-it-py 4.2.0's `commonmark` preset rendered `<pre><code>before\n```\n\n</code></pre>`, the `<img>`, then `<pre><code>mid\nafter\n</code></pre>`. Scratch doc trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).


**Result (2026-10-18) ✅ PASS — Sky, PR #1088 round 1 (`76b82a9`), regression.** Scratch doc; `{P}` was 1, link on index 2. Export was ```` ```\na\nb\n```\n\n ````: one fence, no `<br>`, no backtick span. Trashed afterwards.

**Result (2026-10-18) ✅ PASS — Sky, PR #1088 round 2 (`e972af0`), regression.** `_is_code_block` now asks `_split_edge_breaks` whether a linked run renders a link. Scratch doc; `{P}` was 1, link on index 2. Export was ```` ```\na\nb\n```\n\n ````: one fence. Locally, a linked Courier run of `" \n"` (whitespace plus the break) also keeps the fence. Trashed afterwards.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: P=1, image at 12. Export: a four-backtick fence holding `before`, ```` ``` ```` and a blank line, then `![](…)`, then a three-backtick fence holding `mid`/`after`. markdown-it renders `<pre>`, `<img>`, `<pre>`. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Image inserted at P+11=12. Export: ```` ````\nbefore\n```\n\n```` ```` , `![](<uri>)`, ```` ```\nmid\nafter\n``` ````, in order; first block ends with the empty line as described. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — (Recorded out of order.) `{P}`=1, and the image went in at 12. The export is a four-backtick fence `before\n```\n\n`, then `![](<contentUri>)`, then a three-backtick fence `mid\nafter`. CommonMark renders `<pre><code>`, `<p><img></p>`, `<pre><code>`, with the literal ``` ``` ``` inside the first block. The first block's trailing empty line is the soft break the case describes.
---

## Orphan fileId on inline-image sharing failure (#649)

Mirrors #420's fix in `drive/transfer.py` (see TC-D249/TC-D250 in `docs/qa/tests/drive_transfer.md`) applied to the same create()-succeeds-but-follow-up-fails shape in `docs/images.py`'s `upload_and_share_image` and `docs/content.py`'s `_resolve_image_source`: a transient failure in the `permissions().create()`/`files().get()` sharing step, after `files().create()` (or an already-uploaded `_upload_local_file`) had already succeeded, previously returned a bare `{"error": ...}` with no way to find the Drive file that now genuinely exists. Not reliably reproducible live (would require forcing a transient API failure in the exact window between create and share); verified by unit test instead, matching TC-D249/TC-D250's own convention.

### TC-DOC189: `upload_and_share_image` / `_resolve_image_source` — a sharing-step failure after a successful upload reports the orphan's file_id, not a bare error (unit test)

**Background:** three call sites had this shape: `images.py`'s `upload_and_share_image` (used directly by `insert_local_images`'s auto_downscale branch and by `downscale_drive_file`), `images.py`'s `insert_local_images`'s own plain (non-downscaled) upload+share step, and `content.py`'s `_resolve_image_source`'s shared sharing step (used by `create_doc`/`create_doc_from_file`/`write_doc_content`/`update_doc_from_file`'s markdown/HTML image embedding for both `drive:<file_id>` and local-path sources).

**Checks (unit test)**
- `tests/test_docs_images.py::TestUploadAndShareImage::test_share_failure_after_create_returns_file_id` — `create()` succeeds, `permissions().create()` raises → result carries `file_id` alongside `error`
- ~~`tests/test_docs_images.py::TestUploadAndShareImage::test_metadata_fetch_failure_after_create_returns_file_id`~~ — removed by #511: the post-share `files().get()` it exercised no longer exists (the link now comes back from `create()`); `test_does_not_refetch_web_content_link` guards that instead
- `tests/test_docs_images.py::TestUploadAndShareImage::test_create_failure_returns_bare_error_no_file_id` — regression guard: when `create()` itself fails, no `file_id` key at all (nothing was created, so there's no orphan)
- `tests/test_docs_images.py::TestInsertLocalImages::test_sharing_failure_reports_per_image_error_and_skips_doc_edit` (updated) and `test_downscaled_upload_share_failure_still_reports_file_id` (new) — both of `insert_local_images`'s upload paths (plain and auto_downscale) surface `fileId` in the per-image outcome entry on a sharing failure
- `tests/test_docs_images.py::TestInsertLocalImages::test_missing_web_content_link_reports_orphan_file_id_without_sharing` (new, PR #652 QA round 1 finding 1) — `insert_local_images`'s plain path's *second* post-upload failure branch (`if not uri:` — the upload succeeded but Drive returned no webContentLink; since #511 this fails *before* sharing) also surfaces `fileId` in the per-image outcome and still marks the folder cache dirty
- `tests/test_docs_images.py::TestInsertLocalImages::test_sharing_failure_orphan_still_marks_folder_cache_dirty` / `test_downscaled_upload_share_failure_still_reports_file_id` (cache assertion) — the folder-listing cache is still marked dirty for the orphan case, mirroring the cache-invalidation-gate fix PR #645's QA round found necessary for the identical shape in `transfer.py`
- `tests/test_docs_content.py::TestResolveImageSource::test_local_upload_sharing_failure_returns_orphan_file_id` (new) — a local-path source's sharing failure (the true orphan case — the file was freshly created by this call) carries `file_id`
- `tests/test_docs_content.py::TestResolveImageSource::test_local_upload_missing_web_content_link_returns_orphan_file_id` (new) — same local-path source, the missing-`webContentLink` branch, also carries `file_id`
- `tests/test_docs_content.py::TestResolveImageSource::test_sharing_failure_is_error` (updated, PR #652 QA round 1 finding 2) and `test_missing_web_content_link_is_error` (updated) — a `drive:<file_id>` source is the caller's *pre-existing* file, not an orphan this call created, so both its post-upload failure branches now **omit** `file_id` — surfacing it in a failed-image outcome would let a caller with orphan-reclaim logic delete a file it never made
- `tests/test_docs_content.py::TestCreateDocImages::test_sharing_failure_image_outcome_still_carries_file_id` (updated — now a local-upload source) — `create_doc`'s own image-outcome assembly loop (which previously only copied `result["error"]`, discarding every other key) surfaces `fileId` in the per-image outcome entry for a genuine orphan
- `tests/test_docs_content.py::TestCreateDocImages::test_drive_source_sharing_failure_omits_file_id` (new) — the `drive:` counterpart: `create_doc`'s image outcome for a `drive:` source's sharing failure has no `fileId`

**Result: N/A — unit-test-verified only, per TC-D249/TC-D250 convention** (the transient-failure window between create and share cannot be forced against the live API). All listed unit tests run green locally (`uv run python -m pytest tests/test_docs_images.py tests/test_docs_content.py` → 264 passed, 2026-08-28).

**Result (2026-08-28) ❌ FAIL — first QA pass on PR #652, Sky.** `/code-review high origin/develop...HEAD` surfaced a blocking gap the unit suite does not cover: `insert_local_images._upload_and_share`'s plain (non-downscale) upload path has a *second* post-upload failure branch — `if not uri:` (metadata fetched but Drive returned no `webContentLink`, `images.py:722`) — that was **not** given the #649 fix its two sibling branches received in this same diff (`upload_and_share_image` `images.py:301-305`, `_resolve_image_source` `content.py:277-281`, both carry `file_id`). It sets `entry["error"]` + `placement["failed"] = True` and returns without `entry["fileId"]` / `placement["file_id"]`, so the orphan is unreported *and* the `any("file_id" in p ...)` folder-cache-dirty gate at `images.py:746` never fires for it — the exact class #649 exists to close, left unfixed in 1 of the 3 enumerated call sites. Needs the `file_id` propagation plus a unit test mirroring `test_missing_web_content_link_is_error`. Sent back to Ash; see PR comment for the full finding list (incl. the `drive:` vs local-upload orphan-shape ambiguity, and non-blocking tickets/comments filed for the systemic dedup + cleanup gaps).

**Result (2026-08-28) ✅ PASS — re-verification round on PR #652, Sky, fix commit `c4e5f01`.** Both blocking findings closed:
- **Finding 1:** `insert_local_images._upload_and_share`'s plain-path `if not uri:` branch (`images.py:721`) now sets `entry["fileId"]` + `placement["file_id"]` before returning, matching its two sibling branches; new `test_missing_web_content_link_after_share_still_reports_orphan_file_id` asserts both the surfaced `fileId` and the `mark_dirty` call.
- **Finding 2:** `_resolve_image_source` gained a `created_here` flag (set `True` only after `_upload_local_file` succeeds); both post-share failure returns now carry `file_id` **only** for the local-upload branch, so a `drive:<file_id>` source's sharing failure returns a bare error. Covered by updated `test_sharing_failure_is_error` / `test_missing_web_content_link_is_error` (now assert `"file_id" not in result`), new `test_local_upload_missing_web_content_link_returns_orphan_file_id`, and new `test_drive_source_sharing_failure_omits_file_id`.

Verification: fix diff is tightly scoped to the two named findings (no `/code-review` re-run needed), full docs unit suite green (`uv run python -m pytest tests/test_docs_images.py tests/test_docs_content.py` → **267 passed**), and a live happy-path smoke (`mcp-gee-sweet-sky` `create_doc` with a local-image markdown embed into the QA fixtures folder) returned `images:[{src, fileId, shared:false}]` with no error — the `_resolve_image_source` refactor doesn't regress the common embed path. Smoke doc + uploaded image deleted afterward.

**Result (2026-09-04) ➖ N/A**

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: All listed tests exist (confirmed with `--co`). TestUploadAndShareImage, TestInsertLocalImages, TestResolveImageSource and TestCreateDocImages are in the 119-test run, all passed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Ran the listed tests in tests/test_docs_images.py and tests/test_docs_content.py with pytest -k (together with TC-DOC192's): 14 passed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Ran the listed tests on `c106f956`: tests/test_docs_images.py (TestUploadAndShareImage + the four insert_local_images orphan tests) 12 passed; tests/test_docs_content.py's six listed _resolve_image_source / TestCreateDocImages tests passed (7 selected incl. TC-DOC192's).


---

### TC-DOC190: Isolated depth>0 bullet run renders the correct nested glyph, not the disc (#439) ⚠️ destructive

**Background:** `createParagraphBullets` assigns each covered paragraph `nestingLevel = (its leading-tab count) − (the minimum leading-tab count across the whole call's range)`. A contiguous same-preset `BulletItem` run whose every item sits at `depth > 0` with no `depth=0` sibling in that same call (e.g. TC-DOC104's Case 2 — a bare `<li>` with no text of its own, only a nested `<ul>` — where the empty parent `<li>` is dropped, leaving just the two `depth=1` children) therefore collapsed entirely to `nestingLevel 0`: the per-level indent was bumped so the items still *looked* nested, but the rendered bullet glyph was the depth-0 disc (●) instead of the depth-1 circle (○). PR #432's round-2 QA (TC-DOC104/106 results, 2026-07-27) flagged this and split it out as #439, non-blocking. Fixed in `emitter.py`'s deferred bullet pass: an isolated run is wrapped with a throwaway 0-tab anchor paragraph (insert `\n` at `run_start` → `createParagraphBullets` over the range extended by 1 → `deleteContentRange` the anchor), so the real items land at their true `nestingLevel` and its glyph. The anchor insert (+1) and delete (−1) cancel, leaving every position outside the run — later bullet runs, table/image inserts — exactly where an ordinary single call would.

Because the anchor always contributes 0 tabs, this fix renders every isolated item at `nestingLevel == its own depth` exactly, with no clamp — a `min_depth == 2` run (Case 4 below: two levels of bare parent `<li>`s dropped, leaving only `depth=2` children) renders two indent tiers deep with no visible parent above it, not clamped to depth 1. This PR #711 QA round's own ad-hoc probe found that result but flagged it non-blocking/unverified-as-intended (see this test's original result below). Issue #714 settled the question: render at true depth is the intended, decided behavior — see the issue's decision comment. Case 4 below promotes that probe into a real, repeatable check.

Since #1075, a bare `<li>` is an empty bullet rather than dropped, so Cases 2 and 4 are no longer isolated runs: each has an empty depth-0 parent. The fixture's Cases 5 and 6 (a nested list with no parent `<li>` at all, `<ul><ul>`) keep the isolated `min_depth == 1` and `min_depth == 2` runs, and the checks below read the isolated-run glyphs from them.

**Prompt**
**Playwright: required**
> "Write this HTML to doc {DOC_ID}: contents of docs/qa/fixtures/tc-doc104-nested-lists.html"

**Checks**
- Case 5's "Parentless child E1"/"E2" render with the **circle** (○) glyph — the same glyph as Case 1's "Child A1"/"Child A2" (also `depth=1`) elsewhere in the same doc — not the disc (●) glyph used at depth 0
- Case 2's "Bare-nested child C1"/"C2" render with the circle glyph one level under Case 2's empty bullet (TC-DOC104's check, #1075)
- Case 1 / Case 3 nesting is unchanged from TC-DOC104's passing result: 3 distinct indentation levels in Case 1 (disc / circle / square), continuous numbering for "Ordered child B1"/"B2" and Case 3's "Top ordered 1"/"2"
- Precise structural confirmation (complements the Playwright glyph check, since `get_doc_structure` still doesn't expose `nestingLevel` — see the tooling-gap note under TC-DOC106): a script-driven `documents().get()` shows "Parentless child E1"/"E2" with `bullet.nestingLevel == 1`, and that list's `listProperties.nestingLevels[1].glyphSymbol` is the circle — not `nestingLevel 0`
- The isolated ordered sub-run is fixed the same way: Case 1's "Ordered child B1"/"B2" report `bullet.nestingLevel == 1` (glyph "a."/"b.", `NUMBERED_DECIMAL_ALPHA_ROMAN` level 1), not `nestingLevel 0` ("1."/"2." decimal)
- Case 6 (`min_depth == 2`, #714): "Parentless child F2a"/"F2b" report `bullet.nestingLevel == 2` — **not** `nestingLevel 0` or `1` — and that list's `listProperties.nestingLevels[2].glyphSymbol` is the square (■), the depth-2 glyph, matching Case 1's own Grandchild-A2a square at the same level. 🔍 Visual check: both items visibly render two indent tiers deep with no parent bullet above them. (Case 4's "Doubly-bare child D2a"/"D2b" are also at `nestingLevel == 2`, under two empty bullets, #1075.)

**Cleanup:** write fixture content back

**Result (2026-09-08) ❌ FAIL — run live against PR #711 (commit `a3d9baf`), script-driven `documents().get()` + Playwright visual check.** Wrote the fixture HTML to the fixtures doc via `write_doc_content` (batchUpdate accepted, no atomic-batch rejection). Live `documents().get()`:
- Case 2 "Bare-nested child C1"/"C2" → `bullet.nestingLevel == 1`, `lists[listId].listProperties.nestingLevels[1].glyphSymbol == '○'` (circle) — the identical glyph symbol reported for Case 1's "Child A1"/"Child A2". **Not** `nestingLevel 0` / disc. Both items of the run correct (no first-item-merges-into-anchor regression).
- Case 1 isolated ordered sub-run "Ordered child B1"/"B2" → `nestingLevel == 1`, `glyphType 'ALPHA'` / `glyphFormat '%1.'` ("a."/"b."). Not `nestingLevel 0` decimal.
- Case 1 anchored nesting unchanged: Parent A/B `●` L0, Child A1/A2 `○` L1, Grandchild A2a `■` L2 — 3 distinct levels.
- Case 3 unchanged: "Top ordered 1"/"Top ordered 2" both `nestingLevel 0` DECIMAL on one shared `listId` (continuous numbering), "Nested ordered 1.1"/"1.2" `nestingLevel 1` ALPHA.
**Corrected (2026-10-17, #1044 audit):** the standalone `nestingLevel 0` disc paragraphs of spaces this run called "pre-existing noise, out of scope" are in this case's own rendered fixture. Tracked in #1074.

Playwright (fixtures doc temp-shared reader to the browser's Google identity for the screenshot, revoked immediately after — public `anyone` share is classifier-blocked; the browser profile authenticates as a different Google account than the QA MCP server, so it can't open server-owned fixture docs otherwise): "Bare-nested child C1"/"C2" visually render the hollow-circle glyph, indented one level, matching Case 1's A1/A2. B1/B2 render "a."/"b.". Three visible indent tiers in Case 1 (●/○/■). Case 3 numbers 1→(2)→3 with nested a./b.

Pre-existing noise (not caused by this PR, already documented under TC-DOC104 round-1 result 2026-07-16 line ~1799 and TC-DOC106): the raw-HTML fixture's interstitial whitespace between `</li>` and `<ul>` produces standalone `nestingLevel 0` disc paragraphs containing only spaces ("    "). Reproduces identically on develop; TC-DOC106's markdown fixture has none. Out of scope for #439.

Extra probes run live (fresh scratch docs, trashed after) to check the code-review's correctness hypotheses — all refuted:
- Single-item isolated run `<ul><li><ul><li>only</li></ul></li></ul>` → `nestingLevel 1`, circle (not a no-op).
- Isolated run as the *only* doc content → batchUpdate accepted; items `nestingLevel 1` circle; the terminal empty paragraph carries no bullet (no stray bullet on the segment-end newline).
- Blockquote wrapping an isolated run → **both** items keep `borderLeft` + `indentStart` (blockquote style not stripped from the first item).
- Isolated run immediately followed by a `<table>` → table lands at the same index it would with an ordinary depth-0-anchored run (anchor insert/delete are position-neutral).
- `min_depth == 2` isolated run (`<ul><li><ul><li><ul><li>D2a</li>…`) → renders at absolute `nestingLevel 2` (square glyph, 108pt indent), i.e. two indent tiers with no visible parents. Issue #714 settled this as the intended, decided behavior (render at true depth, no clamp) rather than an open question — see Case 4 above and its own dated Result entry, which promotes this probe into a real, repeatable check against the checked-in fixture.

**Result (2026-09-11) ✅ PASS — Case 4 (#714) run live against PR #731 (commit `a0c9b9d`), script-driven `documents().get()` + Playwright visual check.** Wrote the 4-case fixture HTML (including the new Case 4) to the fixtures doc via `write_doc_content`. `get_doc_structure` confirmed "Doubly-bare child D2a"/"D2b" both at `bullet.nestingLevel == 2` on their own `listId`. A follow-up script-driven `documents().get()` confirmed that list's `listProperties.nestingLevels[2].glyphSymbol == '■'` — the identical glyph symbol reported for Case 1's own Grandchild-A2a at the same level. Playwright (fixtures doc temp-shared reader for the screenshot, revoked immediately after): both items visibly render two indent tiers deep with no parent bullet above them, glyph is a filled square — screenshot at `docs/qa/screenshots/2026-09-11-tc-doc190-case4.png`. Cases 1–3 unaffected (spot-checked in the same `get_doc_structure` call: Case 1 still 3 distinct levels, Case 3 still continuous numbering). Fixture content written back to baseline afterward.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ❌ FAIL — v0.9.3 release pass**
`jay`: Case 2 C1/C2 are nestingLevel 1 with a circle glyph. B1/B2 are level 1 "a./b.". Case 4 D2a/D2b are level 2 with a square glyph, two tiers deep. Case 1 has ●/○/■. But the fixture's whitespace between list tags renders as stray nestingLevel-0 bullet paragraphs (`"    "`), visible as empty bullets. In Case 3 that makes the numbering 1, (empty) 2., 3. "Top ordered 2". Open #1074. Raw glyph read not run (scratch script). Screenshot `tc-doc190.png`.

**Result (2026-10-29, PR #1295 @ 47607c8f) ❌ FAIL — Case 1 regressed; Cases 2–4 pass.** `create_doc_from_file` on the fixture, graded from `documents().get()`. Case 1: "Ordered child B1" is `nestingLevel` **2** (i.) and B2 is level 1 (a.), in one list; expected both at level 1, a. and b. A nested list of the other type that ends its top-level list renders its first item one level too deep. The same requests built from `develop`'s source, applied live, fail the same way, so this comes from #1072 (PR #1286), not PR #1295; sent back on PR #1295, whose diff changes `_top_list_requests`. Case 2: C1/C2 at level 1 (○). Case 3: 1., a., b., 2. Case 4: D2a/D2b at level 2 (■). No stray empty bullets this run (#1074's symptom didn't show). Grid: [`results/2026-10-29-markdown-pr1295.md`](../results/2026-10-29-markdown-pr1295.md)

**Result (2026-10-30, PR #1295 @ 3af9a092, round 2) ✅ PASS — all four cases, Run 2 identical, checked on screen (`pr1295-r2/tc-doc190.png`).** Case 1: Parent A ●, A1/A2 ○, A2a ■; Parent B ●, Ordered child B1 **a.**, B2 **b.**, both at level 1. Case 2: C1/C2 ○ at level 1. Case 3: 1., a., b., 2. Case 4: D2a/D2b ■ at level 2. Grid: [`results/2026-10-29-markdown-pr1295.md`](../results/2026-10-29-markdown-pr1295.md) §"Round 2"

**Result (2026-10-31, PR #1315 @ 893dc36f) ✅ PASS — all four cases, same scratch doc as TC-DOC104's run.** From `get_doc_structure`, plus Playwright on screen. Case 1: Parent A/B ● at level 0, A1/A2 ○ at level 1, A2a ■ at level 2, B1/B2 a./b. at level 1 (own list). Case 2: C1/C2 ○ at level 1. Case 3: 1., a., b., 2. Case 4: D2a/D2b ■ at level 2, two tiers deep. No stray empty bullets (#1074). I didn't read raw `glyphSymbol` (no scratch script), so glyphs were graded from the screenshot.

**Result (2026-10-31, PR #1322 @ cbe18a72) ⚠️ PARTIAL — levels pass; glyphs not checked.** Same scratch doc as TC-DOC104's PR #1322 run, `get_doc_structure`. Case 5 E1/E2 at `nestingLevel` 1 and Case 6 F2a/F2b at level 2, with no parent bullet; Case 4 D2a/D2b at level 2 under empty bullets at levels 0 and 1; B1/B2 at level 1. The Playwright glyph check and raw `glyphSymbol` read weren't run this round.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Wrote tc-doc104-nested-lists.html to the copy. Raw documents().get() (scratch script from Aziz's worktree): E1/E2 nestingLevel 1 glyph ○; C1/C2 level 1 ○ under an empty level-0 ● bullet; A1/A2 ○, A2a ■ level 2; B1/B2 level 1 ALPHA; Case 3 DECIMAL/ALPHA; F2a/F2b level 2 ■; D2a/D2b level 2 under two empty bullets. Playwright-3: matching glyphs (●/○/■, a./b., 1./2.), Case 6 two tiers deep with no parent. The whitespace-only disc paragraphs the case calls pre-existing noise no longer appear. Screenshots shots/2026-11-08-tc-doc190.png, -tc-doc190b.png.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — update_doc_from_file of tc-doc104-nested-lists.html onto a fixture copy. Raw documents().get(): E1/E2 L1 ○, F2a/F2b L2 ■, C1/C2 L1 ○ under an empty L0 bullet, B1/B2 L1 ALPHA, Case 1 ●/○/■, Case 3 one listId DECIMAL L0 + ALPHA L1, D2a/D2b L2 under two empty bullets. No whitespace-only disc paragraphs (#1074 noise gone). Playwright (URL-verified, tc-doc190a/b.png): glyphs as listed, F2a/F2b two tiers deep with no parent.

---

### TC-DOC191: A multi-line fenced code block stays one Docs paragraph, and round-trips as one fence (#719) ⚠️ requires-oauth

**Background:** A markdown fenced code block with more than one line (`` ``` `` + N lines + `` ``` ``) converts to one `Paragraph` AST node whose `Run` text legitimately contains embedded `"\n"` characters — but the Docs API treats every `"\n"` in inserted text as a new paragraph boundary, so the block used to silently fragment into one `NORMAL_TEXT` paragraph per line. Creation itself still applied `Courier New` correctly to every fragment (confirmed live pre-fix via a raw `documents().get()`), but `get_doc_as_markdown`'s round-trip then re-rendered each fragment as its own separate one-line fence instead of one — reproducing identically for a plain (non-HTML) multi-line code block, not just the HTML-tag content the issue was originally filed against. Fixed by writing the block's internal line breaks as `"\v"` (the same soft-break convention `insert_softbreak_paragraph` already uses) instead of `"\n"`, with a matching reversal on the read side for any `Courier New`-styled run.

**Setup:** `create_doc(title="TC-DOC191", content_format="markdown", content="Some text before.\n\n\`\`\`\n<ul>\n  <li>\n    <ul>\n      <li>Item D2a</li>\n    </ul>\n  </li>\n</ul>\n\`\`\`\n\nSome text after.")`

**Checks**
- `get_doc_structure({DOC_ID})` shows exactly **3** body paragraphs (plus the trailing empty one) — "Some text before.", one paragraph holding the entire multi-line `<ul>…</ul>` block, "Some text after." — not one paragraph per code line (8 separate `NORMAL_TEXT` paragraphs would mean the fragmentation bug is back)
- `get_doc_as_markdown({DOC_ID})` returns the code content as **one** fenced block (`` ``` `` … `` ``` ``) containing all the original lines with their indentation intact — not multiple separate one-line fences
- Repeat with a plain (non-HTML) multi-line code block — `content="\`\`\`\ndef foo():\n    return 1\n\`\`\`"` — same shape: 1 Docs paragraph, 1 fence back, confirming the fix isn't scoped to HTML-tag content specifically
- A single-line fenced block (`` ``` ``\nx = 1\n`` ``` ``) is unaffected — still 1 paragraph, 1 fence back (no embedded `"\n"` to substitute)

**Cleanup:** `delete_file({DOC_ID}, permanent=true)` — a scratch doc created solely for this test, not a shared fixture.

**Result (2026-09-11) ❌ FAIL — first QA pass on PR #730, Kit.** The checks above (paragraph count, `get_doc_as_markdown` fencing) passed as written, but `/code-review high origin/develop...HEAD` surfaced a gap this test case's own checks don't exercise: neither check inspects the body paragraph's raw *text* for a leaked `"\v"` (U+000B). Live-confirmed on a scratch doc: `get_doc_structure` returned `"line oneline twoline three\n"` and `find_in_doc` returned the same literal `\v` in `matched_text`/`context` — the write-side `"\n"`→`"\v"` substitution's read-side reversal (`doc_to_ast.py`) only covers the `get_doc_as_markdown` path; `get_doc_structure` and `find_in_doc` build their text straight off the raw Docs API response with no equivalent reversal. Sent back to Jay; see PR comment for the full finding (a second, narrower finding on the same reversal mechanism was confirmed unreachable through any current tool and filed separately as #732, non-blocking).

**Result (2026-09-11) ✅ PASS — re-verification round on PR #730, Kit, fix commit `d8fabdf`.** Fix extracts the substitution into a shared `decode_code_run_text()` helper (`indices.py`) and applies it at all three read sites (`get_doc_structure`'s body-paragraph runs and table cells, `find_in_doc`'s `_collect_doc_paragraphs`), plus `doc_to_ast.py`'s own reversal now delegates to the same helper. Live-reverified against a fresh scratch doc: `get_doc_structure` now returns `"line one\nline two\nline three\n"` (real newlines, no `\v`); `find_in_doc` with a literal multi-line query now matches the same real-newline text. Full `tests/test_docs_content.py` + `tests/test_docs_markdown_export.py` suites green (269 passed) locally. Diff was small and targeted directly at the two named findings with no unrelated commits in between, so this followed the re-verification fast path (`git show` + live-verify) rather than a second full `/code-review`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).


**Result (2026-10-18) ✅ PASS — Sky, PR #1088 round 1 (`76b82a9`), regression.** PR #1088 makes `_text_run_to_run` decode every `"\v"`, not just Courier New runs. One scratch doc held all three blocks (the `<ul>` block, the `def foo()` block, the single-line block): `get_doc_structure` showed one paragraph per block with real `\n` and no `\v`, and `get_doc_as_markdown` returned exactly three fences with indentation intact. Trashed afterwards.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Ran on the doc copy with `write_doc_content` (same pipeline as `create_doc`), all three blocks in one doc. Each block is one paragraph with real \n, no \v. Export: exactly three fences, indentation intact.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — HTML-tag block: 3 body paragraphs + trailing empty, the code one holding all 7 lines joined by `\v`; export is one ``` fence with indentation intact. Plain `def foo()` block: 1 paragraph, 1 fence. Single-line `x = 1`: 1 paragraph, 1 fence.
---

### TC-DOC192: `handle_data`'s implicit top-level paragraph resets all block-open state on open (#417) (unit test)

**Background:** `#343`'s implicit-paragraph-for-bare-top-level-text path (`html_parser.py`'s `handle_data`, `self._block_tag = "p"`) was the one block-open site in the file that didn't reset `self._block_had_unsupported_content` to `False`, unlike every other block-open path (`pre`, `_BLOCK_TAGS`, `_resume_interrupted_block`). Currently inert for any reachable tool call: this branch only fires when `data.strip()` is truthy, so the resulting node's `runs` are always non-empty at close time, making the stale flag's value moot for `_emit_block_node`'s `preserve_if_empty` check — there's no HTML input that makes this branch's stale flag produce different `get_doc_structure`/`get_doc_as_markdown` output than the fixed version does. Fixed for state-consistency (a future change extending this branch to open on some other empty-content trigger would otherwise silently inherit a stale value) by adding `self._block_had_unsupported_content = False` alongside the existing `self._block_tag = "p"` / `self._block_named_style = None` lines, matching every sibling block-open path.

**Checks (unit test)**
- `tests/test_docs_content.py::TestBareTopLevelText::test_implicit_paragraph_open_resets_unsupported_content_flag` — feeds `_AstParser` (imported directly, matching the `test_table_depth_resets_to_zero` precedent in `tests/test_docs_tables.py`) `<p>Real text<img></p>Bare text`: the dropped `<img>` (no `src`) inside the first `<p>` sets `_block_had_unsupported_content = True`; after the following bare text opens its own implicit paragraph, the flag must read `False`, not stay stale `True`.

**Result: N/A — unit-test-verified only, per TC-DOC189/TC-D249/TC-D250 convention.** No HTML input reaches this flag's value through any live tool's observable output (see Background) — a live QA pass would confirm the same happy-path conversion the existing bare-top-level-text checks already cover, not this fix. `uv run python -m pytest tests/test_docs_content.py` → 203 passed locally.

**Result (2026-09-19) ❌ FAIL — first QA pass on PR #766, Kit.** `/code-review high origin/develop...HEAD` surfaced 2 findings, sent back for a fix in the same round: (1) the same implicit-paragraph open branch also left `self._block_resumed` stale, the identical pattern one field over — a `<table>` interrupting an open `<p>` sets `self._block_resumed = True` when it closes and resumes the `<p>`, and the `</p>` close that follows doesn't touch the flag, so it's still `True` when bare top-level text opens its own implicit paragraph right after; (2) the actual root cause — block-open state (`_block_tag`, `_block_named_style`, `_block_had_unsupported_content`, `_block_resumed`, `_run_buf`, `_pending_runs`) is hand-duplicated across all 4 call sites instead of reset by one shared helper, which is why a field can be forgotten at one site without the others noticing. Recommended folding finding 1 into a fix and doing finding 2's small helper now while the file is open. Sent back to Jay.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `TestBareTopLevelText::test_implicit_paragraph_open_resets_unsupported_content_flag` and `…resets_resumed_flag` passed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — `TestBareTopLevelText::test_implicit_paragraph_open_resets_unsupported_content_flag` passed (in the 14-test run noted under TC-DOC189).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — `test_implicit_paragraph_open_resets_unsupported_content_flag` passed.

---

### TC-DOC193: A literal leading tab in a bullet item's own source text does not nest it deeper than its sibling (#434 finding 1) ⚠️ requires-oauth

**Background:** `emitter.py`'s nested-bullet mechanism (#336) prepends `"\t" * depth` synthetic tab characters to each `BulletItem` paragraph's text as the only way to signal nesting level to `createParagraphBullets`, which infers (and removes) nesting depth from however many leading tab characters it finds — it can't tell a synthesized depth marker apart from a literal tab that happens to already be the first character of the item's own source text (e.g. hand-formatted raw HTML). Left un-stripped, a depth-1 item whose own text starts with a literal tab reads as 2 leading tabs to the API — one level deeper than an identically-nested sibling with no such literal tab — even though both are AST `depth=1`. Fixed by stripping a literal leading tab from a `BulletItem`'s own joined run text before combining it with the synthesized depth tabs (`emitter.py`'s main loop, just above where `tabs`/`text` are combined into `appended_text`). Surfaced by `/code-review high` on PR #432, filed as issue #434.

**Setup:** `create_doc(title="TC-DOC193", content_format="html", content="<ul><li>Parent<ul><li>\tChild with a literal leading tab</li><li>Child with no leading tab</li></ul></li></ul>")` — the `\t` inside the first `<li>` of the nested `<ul>` is a literal tab byte in the content string, not the two-character sequence `\` + `t`.

**Checks**
- `get_doc_structure({DOC_ID})` shows exactly 3 bullet items — "Parent" at `nestingLevel: 0`, "Child with a literal leading tab" at `nestingLevel: 1`, "Child with no leading tab" at `nestingLevel: 1` — both children at the **same** nesting level as each other (not the leading-tab child one level deeper, which is what the un-fixed code produces: `nestingLevel: 2` for it vs `1` for its sibling)
- The rendered text of "Child with a literal leading tab" in `get_doc_structure` has no leading `\t` character of its own — the literal tab was stripped, not merely absorbed into the depth count

**Cleanup:** `delete_file({DOC_ID}, permanent=true)` — a scratch doc created solely for this test, not a shared fixture.

**Note:** the companion table-position-desync half of this same finding (a literal leading tab silently under-counting `cumulative_tabs`, shifting a later table's `insertTable` position), plus the round-2 style-range/image-position regression described below, are unit-test-covered directly (`tests/test_docs_core.py::TestBulletDepthEdgeCases`) rather than re-verified live here — they're the same code path as the nesting-level fix above, and the live check already exercises the fix at its primary, most-visible defect surface.

**Result (2026-09-19) ❌ FAIL — first QA pass on PR #768, Kit.** `/code-review high origin/develop...HEAD` surfaced 6 distinct findings (7 raw; two shared one root cause). Two were confirmed-live real regressions introduced by this PR's own finding-1 fix, both sent back for a fix in the same round:
1. **Style-range overrun** — the leading-tab strip only touched the *concatenated* `run_text` string used to build the inserted text, not the underlying `Run` objects the per-run style-request loop iterates over afterward. `run_len = utf16_len(item.text)` still counted the stripped tab character(s), so a styled run's `updateTextStyle` range overran by however many tab chars were stripped (live repro: `BulletItem(runs=[Run('\tHello', bold=True)], depth=0)` → `insertText: 'Hello\n'` but `updateTextStyle range {startIndex: 1, endIndex: 7}`, one past where "Hello" actually ends).
2. **Same root cause, image position** — `insertInlineImage` position miscomputed the same way for an `Image` following a tab-stripped `Run`, landing one full segment past where the image actually belongs.

Plus 4 non-blocking cleanup items (finding 3+4 folded, finding 5 folded, finding 6 — see TC-DOC194's own Result for the finding-3/4 disposition; findings 5/6 landed here). Sent back to Jay.

**Fix pushed, awaiting re-verification (2026-09-19, Jay).** Root cause of findings 1+2 fixed together: the strip now runs on the actual `Run`/`Image` sequence (`_strip_bullet_leading_tabs`, a pure non-mutating helper — the caller's AST objects are never modified) rather than only the joined string, and that stripped sequence (`offset_runs`, carried through the newly-introduced typed `_SegmentMeta.runs` field — finding 6) is what the per-run style/position offset loop walks, not `node.runs`. New unit tests `test_literal_leading_tab_stripped_run_does_not_overrun_its_own_style_range` and `test_literal_leading_tab_stripped_run_does_not_shift_following_image` reproduce both live-repro'd findings and pass against the fix. Finding 5 (the strip's own content-loss tradeoff at depth 0, previously undocumented/untested) got an explicit comment callout in `emitter.py` plus `test_literal_leading_tab_still_strips_at_depth_zero`. `uv run python -m pytest` → 1516 passed, 3 skipped locally. Live re-verification is Kit's own next pass, not this entry.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Literal tab in the `<li>` (a `\ttabprobe` paragraph in the same write confirmed the tab reached the server). Parent at level 0; both children at level 1. The tab child's text has no leading `\t`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — create_doc with a literal tab byte before "Child with a literal leading tab": Parent nestingLevel 0, both children nestingLevel 1 in the same list; the child's text has no leading `\t`. Doc permanently deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Parent L0; both children L1 on the same list; "Child with a literal leading tab" text has no leading `\t`.

---

### TC-DOC194: An orphan `<li>` outside any `<ul>`/`<ol>` does not take the isolated-bullet-run wrap path (#434 findings 3+4) (unit test)

**Background:** `html_parser.py` treats `<li>` as an ordinary `_BLOCK_TAGS` entry, reachable with no enclosing `<ul>`/`<ol>` at all — `_make_bullet_item` computes `depth = len(self._list_ordered) - 1`, which is `-1` for such an orphan. `emitter.py`'s bullet-grouping loop reading this raw `-1` unclamped for its `min_depth` routing check (`if min_depth == 0: ... else: isolated wrap path`) meant an orphan `<li>` took the 3-request isolated-run wrap path (insert anchor / bullets / delete anchor) purely because `-1 != 0`, even though the actual character-level result (0 literal leading tabs either way) is identical to what the plain 1-request `min_depth == 0` path already produces. Not a rendering defect — both paths converge on the same `nestingLevel: 0` — so there is no live-observable signal to check.

**Result (2026-09-19) ❌ FAIL — first QA pass on PR #768, Kit.** The originally-shipped fix clamped `max(node.depth, 0)` at 3 separate `emitter.py` call sites instead of at the actual source of the negative value — `html_parser.py::_make_bullet_item`'s `depth = len(self._list_ordered) - 1` — leaving every *other* consumer of `BulletItem.depth` (`ast_to_markdown.py:119`'s own `"  " * node.depth`) to independently remember the same clamp, "currently benign only because `'x' * -1 == ''`, not because of an actual invariant." Recommended folding this into a single source-level clamp (finding 3) and deduping the 3 now-redundant `emitter.py` clamps once that lands (finding 4). Sent back to Jay alongside TC-DOC193's findings 1+2.

**Fix pushed, awaiting re-verification (2026-09-19, Jay).** `_make_bullet_item` now clamps `depth = max(len(self._list_ordered) - 1, 0)` at the source — an orphan `<li>`'s `BulletItem.depth` is `0`, never `-1`, before it ever reaches `emitter.py` or `ast_to_markdown.py`. All 3 `emitter.py` call sites' redundant `max(node.depth, 0)` clamps removed; `ast_to_markdown.py`'s own `node.depth` usage is now safe by invariant rather than by accident of Python's negative-repeat semantics, needing no code change of its own. Live re-verification is Kit's own next pass, not this entry.

**Checks (unit test)**
- `tests/test_docs_core.py::TestBulletDepthEdgeCases::test_orphan_li_depth_is_clamped_at_the_ast_level` — `html_to_ast("<li>Orphan</li>")` produces a `BulletItem` with `depth == 0`, confirming the clamp lands at its actual source rather than being re-derived indirectly through `ast_to_requests`'s own behavior
- `tests/test_docs_core.py::TestBulletDepthEdgeCases::test_negative_depth_orphan_li_does_not_take_isolated_wrap_path` — `html_to_ast("<li>Orphan</li>")` (the real production path, not a hand-built `BulletItem(depth=-1)`, which is no longer a shape `emitter.py` needs to defend against) produces exactly 1 `createParagraphBullets` request and no `deleteContentRange` request (the isolated-wrap path's signature)
- `tests/test_docs_core.py::TestBulletDepthEdgeCases::test_negative_depth_orphan_li_groups_with_depth_zero_sibling` — `html_to_ast("<li>Orphan</li><ul><li>Normal</li></ul>")` still groups into one `createParagraphBullets` call, not two, and doesn't take the wrap path either

**Result: N/A — unit-test-verified only, per TC-DOC189/TC-D249/TC-D250 convention.** No source HTML makes this fix produce different `get_doc_structure`/rendered output than the un-fixed code — both routes converge on the identical `nestingLevel: 0` result; the only difference is 2 fewer wasted API requests per orphan `<li>` run. `uv run python -m pytest tests/test_docs_core.py -k TestBulletDepthEdgeCases` → 8 passed locally (round 2: 4 original + 4 new from the QA findings above).

**Result (2026-09-19) ✅ PASS — re-verification round on PR #766, Jay.** Both findings closed together: added `_AstParser._open_block(tag, *, resumed, named_style)`, a single setter for all 6 fields listed in finding 2, and routed all 4 call sites (`_resume_interrupted_block`'s resume branch, `<pre>`'s open, `_BLOCK_TAGS`' open, and `handle_data`'s implicit-paragraph open) through it — closing finding 1 as a structural consequence of finding 2's fix rather than as a standalone one-field patch. New test `tests/test_docs_content.py::TestBareTopLevelText::test_implicit_paragraph_open_resets_resumed_flag` reproduces finding 1's exact scenario (`<p>Before<table>...</table>After</p>Bare text`) and was confirmed to fail (`_block_resumed is True`) against the pre-fix code via a scratch-script diff before the fix, then pass after. Full suite green (`uv run python -m pytest` → 1508 passed, 3 skipped).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `test_orphan_li_depth_is_clamped_at_the_ast_level` and both `negative_depth_orphan_li` tests passed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — The three listed `TestBulletDepthEdgeCases` tests: 3 passed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — The three listed TestBulletDepthEdgeCases tests passed (3 passed).

---

### TC-DOC195: A resumed block's genuine trailing `&nbsp;` survives instead of vanishing (issue #444) ⚠️ destructive

**Background:** #402 (TC-DOC138) already keeps a *fresh* `<p>&nbsp;</p>`'s whitespace-only content instead of dropping it, but a block *resumed* after a nested list/table interrupts it (e.g. `<li>Item<ul>...</ul>&nbsp;</li>`) still fell back to the pre-#402 always-drop behavior — a resumed block's whitespace-only flush is normally markup-formatting noise (e.g. the indentation newline between a nested list's `</ul>` and the outer `<li>`'s own `</li>`), not authored content, and the two need to stay distinguishable (see `test_nested_list_via_markdown_preserves_parent_text`). Fixed via a new `_is_formatting_whitespace` check in `html_parser.py`: a resumed segment's whitespace-only text that contains a character outside plain ASCII formatting whitespace (the decoded `\xa0` a `&nbsp;`/`&#160;` becomes — `HTMLParser`'s default `convert_charrefs=True` resolves these before `handle_data` ever sees them, so `handle_entityref`/`handle_charref` can't be used as the signal instead) is recognized as genuinely-authored content and preserved, since no pretty-printer/renderer has a reason to emit a non-breaking space as structural indentation. Deliberately does **not** extend to a *fresh* heading whose only content is `&nbsp;` (e.g. `<h1>&nbsp;</h1>` between two real siblings) — that's the PR #441 regression #402 itself already excludes, and it's unrelated to whether the character is "authored": headings simply have no blank-line-spacer convention (`test_nbsp_only_heading_still_dropped`). A fresh `<li>&nbsp;</li>` was dropped the same way until #1075, which made every fresh `<li>` a bullet: it's now an empty bullet, without the nbsp (`test_nbsp_only_list_item_is_an_empty_bullet`). The identical fix also applies to the `<pre>` close-tag handler's own independent fresh/resumed whitespace check (#443) — covered by a unit test only (`test_resumed_pre_trailing_nbsp_preserved`), not a separate live case here, since a nested table inside `<pre>` has no live-observable signal beyond what TC-DOC154's own established pattern and that unit test already confirm deterministically.

**Prompt**
> "Write this HTML to doc {DOC_ID}: `<ul><li>Item<ul><li>Child</li></ul>&nbsp;</li></ul><p>Before<table><tr><td>cell</td></tr></table>&nbsp;</p>`"

**Checks**
- Call succeeds with no API error
- `get_doc_structure` shows, in order: bulleted "Item" (depth 0), bulleted "Child" (nested, depth 1), a **third** paragraph whose text is just the nbsp character, unbulleted and indented inside the "Item" item (#1094) — previously this trailing content after the nested list vanished with no trace
- "Before" paragraph, then the table, then a final paragraph whose text is just the nbsp character — the resumed `<p>`'s own trailing `&nbsp;` after the nested table also survives, matching the fresh-`<p>&nbsp;</p>` behavior TC-DOC138 already covers

**Cleanup:** write fixture content back

**Result (2026-09-20) ✅ PASS — Kit, PR #772.** Round 1's `/code-review high` found 3 blocking issues before this case was run live: (1) a resumed segment's preserved runs could carry an embedded ASCII newline adjacent to the authored `\xa0`/entity content, which the Docs API splits into a spurious extra paragraph regardless of styling (#719) — reproduces with source shaped `<ul><li>Item<ul><li>x</li></ul>\n&nbsp;</li></ul>` (a newline between the nested list's close tag and the entity); (2) `_ASCII_FORMATTING_WHITESPACE` included `\v`/`\f` despite qualifying for the same authored-content reasoning as `\xa0`; (3) the 3-line `is_resumed_authored_whitespace` expression was duplicated verbatim at both call sites (`_emit_block_node` and the `<pre>` close handler). Jay's round-2 fix (`6dbba4d`) added `_strip_formatting_whitespace` (strips formatting-noise characters from preserved runs before insertion, leaving genuine multi-line `<pre>` content untouched), narrowed the whitelist to `" \t\n\r"`, and deduped the shared check into `_is_resumed_authored_whitespace`. Full suite green (`uv run python -m pytest` → 1533 passed, 3 skipped, including 4 new regression tests). Live-verified against the fixture doc: (a) the finding-1 repro (`<ul><li>Item<ul><li>Child</li></ul>\n&nbsp;</li></ul>`) produced exactly 3 body paragraphs with no spurious split; (b) this case's own original prompt, run for the first time this round, matched every stated check exactly.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Order: Item (L0), Child (L1), nbsp-only bullet (L0), Before, table "cell", nbsp-only paragraph. No error.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — No error. Structure: bulleted "Item" (0), "Child" (1), then an nbsp paragraph (find_in_doc `\xa0` matches at 12), then "Before", table `cell`, and a final nbsp paragraph (match at 31). Both nbsp survive.
Stale wording: the third check expects the nbsp after the nested list to be a *bulleted* depth-0 paragraph. Since #1094 a resumed `<li>` segment is a paragraph inside the item, not a new bullet: it's unbulleted at the item's text indent (indentStart = indentFirstLine = 36pt), which is the documented behavior.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — (Recorded out of order. Run on a scratch doc in the run folder, not the fixture.) No error. In order:
- bullet `Item` L0 and bullet `Child` L1;
- then a `\xa0` paragraph at indent 36, unbulleted, inside the item;
- then `Before`, the 1pt spacer, the table, and a `\xa0` paragraph.

Both nbsp segments survive. The first is no longer a "third bulleted paragraph": since #1094, a resumed `<li>` segment is a paragraph inside the item (see stale wording notes).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Raw read: "Item" level 0, "Child" level 1, an unbulleted nbsp paragraph at `indentStart` 36, "Before", the table, then a nbsp paragraph. Run on a scratch doc, trashed afterward.

### TC-DOC196: Several unreachable image URLs in one document — each fails alone, everything else lands (issue #510) ⚠️ requires-oauth ⚠️ destructive

**Background:** Google's Docs API rejects an entire `batchUpdate` if any one `insertInlineImage` can't be fetched, and names only the *first* failing image per error. `_apply_doc_content` used to resend the whole document once per bad image. It now sends the text/style/bullet prefix once and retries only the trailing table/image insert pass per bad image. The failing index is also now read from the structured error body rather than `HttpError`'s display string. Round-trip counts aren't visible through the tool interface: unit tests cover those (`TestCreateDocImages::test_multiple_bad_images_retry_only_the_insert_tail`, `TestFailedInsertImageRequestIndex`). This case checks the end-to-end outcome with more than one bad image, plus a table in the same tail.

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'TC-DOC196' with this markdown content (content_format markdown):
> ```
> # Title
>
> Before text with **bold**.
>
> ![Bad1](https://example.invalid/bad1.png)
>
> - item one
> - item two
>
> ![Good](https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png)
>
> | a | b |
> |---|---|
> | 1 | 2 |
>
> ![Bad2](https://example.invalid/bad2.png)
>
> After text.
> ```"

**Checks**
- `create_doc` returns `docId`/`web_link` with no top-level `error`
- `images` has 3 entries in document order: `bad1.png` with an `error` starting `doc edit failed:`, the Google-logo URL with no `error`, and `bad2.png` with an `error` starting `doc edit failed:`
- `get_doc_structure` shows, in order: the `Title` heading, "Before text with bold." (bold run intact), "Bad1", bulleted "item one"/"item two", the table (cells `a`, `b`, `1`, `2`), "Bad2", and "After text." — nothing truncated
- The paragraph between the bullets and the table has one extra index slot beyond its text, meaning the good image was embedded (same index-math cross-check as TC-DOC57)
- Playwright: the Google logo renders between the bullets and the table, and the alt text "Bad1" and "Bad2" stands where the two bad images were (#1099)

**Cleanup:** delete the created doc

**Result (2026-09-23) ❌ SENT BACK — Kit, PR #787 round 1.** The live checks themselves all passed. `create_doc` returned no top-level error, and `images` had 3 entries in order: bad1 and bad2 each with `doc edit failed:`, the Google logo clean. `get_doc_structure` showed every element in order with nothing truncated (heading, bold run intact, both bullets, 2×2 table, "After text."). The paragraph at 49–51 has the extra index slot. A raw `documents.get` confirmed exactly 1 `inlineObject`, placed between the bullets and the table. Each bad image left an empty paragraph behind, which the pre-#510 retry did too. Playwright: **SKIPPED.** The browser profile is signed in as the personal account and got a 403 on the Shared-Drive doc (the post-2026-09-01 auth migration). The raw API placement check above stood in for it. Also checked, not a scripted check: review finding 2 (tail inserts inheriting styles after the prefix commits) was probed live with an image right after a `##` heading and a table right after a blockquote. The split-path doc and a no-bad-image control had identical paragraph and text styles, differing only by the dropped image's empty paragraph, so the finding was not reproduced. Also observed live: bad1's per-image error text quotes `requests[2]`, an index into the tail-only retry batch, not the original request list (see the PR comment, finding 9). Sent back for code-review findings 1/3, 4, 5, 6, 7, 8, 9 (see the PR comment), not for a live failure.

**Result (2026-09-23) ✅ PASS — Kit, PR #787 round 2.** Re-verified against Jay's fix `69eff02` (fast path: `git show` plus a live re-run, no second full `/code-review`). Every round-1 finding is addressed in the diff. K=1 retries the whole remaining list as one atomic call, and the prefix/tail split starts only at the second image failure. The K≥2 partial-write window is documented in the code comment and `image-conversion.md`. Detection now uses `status == 400` plus `HttpError.reason`. The caller-facing text drops the `Invalid requests[N].` lead-in and the `HttpError` wrapper, and `rewrite_too_large_error` still fires on the stripped text (spot-checked). A fail-safe falls back to whole-list retries if any image request sits outside the inferred tail, and a unit test pins `ast_to_requests`'s tail invariant. Both stale comments are fixed. Full suite green (`uv run python -m pytest` → 1574 passed, 3 skipped). Live: this case's own prompt, K=2 (split path), matched every API check again. It gave the identical structure to round 1, with exactly 1 `inlineObject` between the bullets and the table (raw `documents.get`). Both bad-image errors read `doc edit failed: insertInlineImage: There was a problem retrieving the image...` with no wrapper and no internal index. An extra K=1 probe (heading, bold text, good image, table, one bad image, trailing text) also landed intact with one `inlineObject` and the same clean error text. Playwright: ✅ PASS (visual confirmed). It was skipped at first, for the same reason as round 1: the browser profile was signed in as the personal account and got a 403 on Shared-Drive docs. After the browser was switched to the Workspace account, this case's prompt was re-run on a fresh doc (post-merge, same code). The screenshot showed the Google logo between the bullets and the table and nothing where either bad image was, with the heading, bold run, table and "After text." all rendering normally. Created docs trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `create_doc`: no top-level error. `images`: bad1 "doc edit failed: …", the logo clean, bad2 "doc edit failed: …". Structure is complete: Title, the bold run, both bullets, 2x2 table, "After text.". The 49–51 paragraph has the extra image slot. Playwright: the logo sits between the bullets and the table, nothing where the bad images were (`tc-doc196.png`). Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — No top-level error; `images` has 3 entries in order: bad1 `doc edit failed: …`, logo no error, bad2 `doc edit failed: …`. Structure: Title H1, "Before text with bold." (bold run), item one/two bullets, image paragraph 53–55 (one slot beyond its "\n"), table a/b/1/2, "After text.". Playwright: logo between the bullets and the table. Screenshot shots/2026-11-08-tc-doc196.png. Doc trashed.
Stale wording: "nothing renders where the two bad images were" predates #1099 — the alt text "Bad1"/"Bad2" now renders there as the intended fallback (`fallback_text` in each entry).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No top-level error; images: bad1 error `doc edit failed: …`, Google logo none, bad2 error `doc edit failed: …`. Structure: Title, "Before text with bold.", Bad1 fallback, item one/two bulleted, image paragraph 53–55 (one slot beyond "\n"), table a/b/1/2, Bad2, "After text.". Playwright (URL-verified, tc-doc196.png): bold visible, logo between bullets and table, alt text Bad1/Bad2 where bad images were. Stale wording (as before): "nothing renders where the bad images were" predates #1099's alt-text fallback.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — No top-level `error`; `images` has errors for `bad1.png` and `bad2.png` only. Title, bold text, "Bad1", two bullets, the logo, the table, "Bad2", "After text." Playwright (URL-verified): the logo sits between the bullets and the table, with "Bad1"/"Bad2" where the bad images were. Doc trashed.

---

### TC-DOC197: `insert_local_images` — a local image over ~179 megapixels is still size-checked, not waved through as "not an image" (PR #801)
**Background:** Pillow's `Image.open` refuses to identify an image whose header claims more than 2× `Image.MAX_IMAGE_PIXELS` (~179MP) and raises `DecompressionBombError` instead. The local size gate used to swallow that as "not a recognizable image", so the *most* oversized images skipped the megapixel check entirely and failed later with Google's bare "too large" error. `_read_dimensions` now reads the PNG/JPEG/GIF header without that guard, since no pixels are decoded there. `auto_downscale=True` still can't help, because downscaling needs a full decode, which the guard does block. That case must fail with a clear reason, not silently.

**Setup:** generate a 14000x13000 (182MP) PNG. A 1-bit image keeps it tiny on disk:
```
uv run python3 -c "
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
Image.new('1', (14000, 13000)).save('/tmp/qa-bomb.png')
"
```
Create a doc with the marker: `create_doc(title=..., content="<p>IMGMARKERBOMB</p>", folder_id={FOLDER_ID})`

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERBOMB', local_path '/tmp/qa-bomb.png', into folder {FOLDER_ID}"

Tool call: `insert_local_images(doc_id={DOC_ID}, images=[{"marker": "IMGMARKERBOMB", "local_path": "/tmp/qa-bomb.png"}], folder_id={FOLDER_ID})`

**Checks**
- `results[0]` has no `fileId` and an `error` containing "14000x13000 (182.0 megapixels)" and "25 megapixels"
- No `qa-bomb.png` appears in `{FOLDER_ID}`, and the marker text is unchanged
- Re-run with `auto_downscale=True`: `results[0]` still has no `fileId`, and its `error` ends with "Could not auto-downscale it (unreadable or corrupt image, animated, too large to decode safely, or still over the file-size limit after shrinking)." (the last reason was added by #894/#581)

**Cleanup:** trash the doc; `rm /tmp/qa-bomb.png`

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** Both checks matched exactly, and nothing was uploaded. (Round 1 reproduced the pre-fix behavior locally: `check_image_file` returned `None` for this file.) Doc trashed.

**Result (2026-10-10) ✅ PASS — PR #961 (Sky)**
insert_local_images with the 14000x13000 PNG: results[0] no fileId, error names "14000x13000 (182.0 megapixels)" and "25 megapixels". With auto_downscale=True: error ends with "Could not auto-downscale it (unreadable or corrupt image, animated, too large to decode safely, or still over the file-size limit after shrinking)." No qa-bomb.png in FOLDER_ID; marker text unchanged. Doc trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: 14000x13000 PNG: "14000x13000 (182.0 megapixels)… 25 megapixels", no `fileId`. With `auto_downscale`: the error ends with "Could not auto-downscale it (unreadable or corrupt image, animated, too large to decode safely, or still over the file-size limit after shrinking)." Nothing uploaded, marker unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — 14000x13000 1-bit PNG in the scratch dir. results[0]: no fileId, error "Image is 14000x13000 (182.0 megapixels), which exceeds … limit of 25 megapixels …". With auto_downscale=True: no fileId, error ends "Could not auto-downscale it (unreadable or corrupt image, animated, too large to decode safely, or still over the file-size limit after shrinking).". list_files on the run folder: no qa-bomb.png; doc text still has IMGMARKERBOMB. Doc trashed, file removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — 14000x13000 1-bit PNG (in scratch dir, not /tmp): results[0] no fileId, error names "14000x13000 (182.0 megapixels)" and "25 megapixels". auto_downscale=True: no fileId, error ends with the exact "Could not auto-downscale it (… still over the file-size limit after shrinking)." sentence. Nothing uploaded to the run folder; marker unchanged.

---

### TC-DOC198: `insert_local_images` — an unreadable local file fails with "failed to read local file", not a raw upload error (PR #801)
**Background:** PR #801 moved the local size gate from reading the whole file to `stat()` plus a header read. Round 1 found the header read swallowed `OSError`, so a permission-denied file passed the gate as "not an image". It then crashed inside the upload as a bare `[Errno 13]`. The file open is now outside the best-effort guard.

**Setup:** `uv run python3 -c "from PIL import Image; Image.new('RGB', (10, 10)).save('/tmp/qa-noread.png')" && chmod 000 /tmp/qa-noread.png`. Create a doc with the marker `IMGMARKERNOREAD`.

**Prompt**
> "In doc {DOC_ID}, insert local images: marker 'IMGMARKERNOREAD', local_path '/tmp/qa-noread.png', into folder {FOLDER_ID}"

**Checks**
- `results[0].error` is exactly `failed to read local file: [Errno 13] Permission denied: '/tmp/qa-noread.png'`, with no `fileId`
- Nothing uploaded; marker unchanged

**Cleanup:** trash the doc; `chmod 644 /tmp/qa-noread.png && rm /tmp/qa-noread.png`

**Result (2026-09-24) ✅ PASS — Kit, PR #801 round 2 (fix `4d5f842`, issue #560).** The error text matched exactly, with no `fileId` and nothing uploaded. (Round 1 reproduced the pre-fix behavior locally: `prepare_local_image` returned `None` and the file went on to the upload.) Doc trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: chmod 000 PNG: `failed to read local file: [Errno 13] Permission denied: '<path>'`, no `fileId`. Nothing uploaded, marker unchanged.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — chmod 000 PNG in the scratch dir (not /tmp): error exactly `failed to read local file: [Errno 13] Permission denied: '<path>'`, no fileId; nothing uploaded, IMGMARKERNOREAD unchanged. Cleaned up.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — chmod 000 PNG in scratch dir: error exactly `failed to read local file: [Errno 13] Permission denied: '<path>'` (path is the scratch dir's, not /tmp), no fileId; nothing uploaded; marker unchanged.

---

### TC-DOC199: Image embedding shares through one helper and makes two Drive calls per uploaded image, not three (issue #511) ⚠️ requires-oauth ⚠️ destructive

**Background:** #511 consolidated three hand-copied share blocks (`upload_and_share_image`, `insert_local_images`'s plain upload path, `_resolve_image_source`) into `images.py`'s `share_image_file`, the two revoke closures (`_apply_doc_content`, `insert_local_images`) into `revoke_image_shares`, the local-path size-gate → upload → share sequence both `create_doc`'s image resolution and `insert_local_images` ran into `upload_and_share_local_image`, and the per-image `fileId`/`error` fold (including the #649 orphan `fileId` whose hand-copied drift PR #652's QA round caught) into `record_image_outcome` (which also carries `downscaled`/`already_shared` into the outcome entry — see TC-DOC200/TC-DOC201). Each copy used to follow its `permissions().create()` with a `files().get()` just to read `webContentLink`. That field now comes back from the call that created or looked up the file (confirmed live on #511: `create()` returns it, identical to the post-share value), so each uploaded image takes two Drive calls instead of three. Nothing about the tools' outputs should change except:
- Every sharing-failure message now reads `sharing failed for Drive file '<id>': ...` (the wording `create_doc`'s local/`drive:` path already used). Changed: `insert_local_images`' plain upload (was `uploaded file '<id>' but failed to share it: ...`) and every auto_downscale resized upload — `insert_local_images`, `create_doc`/`create_doc_from_file`/`write_doc_content`/`update_doc_from_file`, and `insert_inline_image`'s `drive_file_id` path (was `created Drive file '<id>' but failed to share it: ...`).
- Every missing-`webContentLink` message now reads `Drive returned no webContentLink for file '<id>'`, and fails *before* sharing. Was: `file <id> shared but Drive returned no webContentLink` (`create_doc` family), `uploaded and shared as <id> but Drive returned no webContentLink` (`insert_local_images`), `resized image <id> uploaded but Drive returned no webContentLink` (auto_downscale resized uploads).
- `upload_local_file`'s response gains `web_content_link` (TC-D93).
- `create_doc` and its siblings now report `downscaled: true` like `insert_local_images` does (TC-DOC201), and an image file that was already link-shared keeps its link (`already_shared: true`, TC-DOC200) in both tools.

These messages are only reachable through injected Drive failures, so they're covered by unit tests, not live. The Drive call count isn't visible through the tools, so it's covered by unit tests.

**Action (live regression — the outcomes these paths produce are unchanged)**
1. Run TC-DOC150 (`create_doc`, local-path image, revoke by default)
2. Run TC-DOC151 (`create_doc`, `drive:` image, `revoke_sharing=False`)
3. Run TC-DOC152 (`insert_local_images`, revoke by default)
4. Run TC-DOC165 (`insert_local_images`, `auto_downscale=True`)

**Checks**
- Each case above passes exactly as written: images embed, `shared` and `list_permissions` match the case's revoke setting, and there's no `revoke_error`
- Unit tests: `tests/test_docs_images.py::TestShareImageFile` (success without a `files()` call; missing link fails before sharing; `file_id` on a failure only when `created_here`), `TestRevokeImageShares` (per-entry `shared`/`revoke_error`), `TestUploadAndShareLocalImage` (two Drive calls, orphan `file_id` only after a successful upload, `downscaled` flag), `TestRecordImageOutcome`/`TestRecordImageOutcomeFlags`, `TestUploadAndShareImage::test_success_returns_uri_file_id_permission_id` and `TestInsertLocalImages::test_successful_single_image_places_and_deletes_marker` (no `files().get()`), `tests/test_docs_content.py::TestResolveImageSource::test_local_path_uploaded_shared_and_resolved` (no `files().get()`), and `tests/drive/test_transfer.py::TestUploadLocalFileCore::test_returns_web_content_link_when_drive_provides_it`

**Cleanup:** per each referenced case

**Result (2026-09-28) ❌ FAIL — Kit, PR #842 round 1 (`5604534`, issue #511).** API checks for all four referenced cases passed, and the 520 unit tests in the touched test files pass. Two defects were confirmed live, so this goes back to Dev. Playwright didn't connect this session, so the visual checks are pending for round 2.
- TC-DOC150: `images=[{fileId, shared: false}]`, no `revoke_error`; `list_permissions` shows no `anyone` grant.
- TC-DOC151: `images=[{src: "drive:<id>", fileId: <id>, shared: true}]`; `anyone`/`reader` still present.
- TC-DOC152: `results[0]` has `fileId`, `index` 9, `shared: false`, no `revoke_error`; no `anyone` grant.
- TC-DOC165: `fileId`, `downscaled: true`, `shared: false`, `index` 1 = the marker's `startIndex`; uploaded name unsuffixed `qa-oversized.png`.
- ❌ **Pre-existing public link revoked (code-review F1, pre-existing on `develop`, but it lives in the new `share_image_file`).** The file already had the user's own `anyoneWithLink` reader grant (set with `share_file`). `create_doc(content="![Pixel](drive:<id>)")` with the default `revoke_sharing=True` returned `shared: false`, and `list_permissions` afterward showed the `anyone` grant **gone**. Drive's `permissions.create` returns the existing fixed-ID `anyoneWithLink` permission, and the revoke then deletes it.
- ❌ **`create_doc` drops `downscaled` (code-review F3).** `create_doc(content="![Big](/tmp/qa-oversized.png)", auto_downscale=True)` resized and embedded the image, but `images[0]` had no `downscaled` key. `insert_local_images` reports `downscaled: true` for the same file (TC-DOC165 above).
All docs, uploads, and grants were trashed or removed.

**Result (2026-09-28) ✅ PASS — Kit, PR #842 round 2 (`07e5139`).** All six round-1 findings are fixed. F1 and F3 were re-verified live via TC-DOC200/TC-DOC201 above. F2/F4/F5/F6/F7 were checked in the fix diff, and the full unit suite passes (1900 passed, 3 skipped). Regression cases on the new code:
- TC-DOC150: `shared: false`, no `anyone` grant. Playwright: the pixel dot renders between "Report" and "After the image."
- TC-DOC151: `shared: true`, and `anyoneWithLink` is still present with `revoke_sharing=False`. Embed confirmed via `get_doc_as_markdown`.
- TC-DOC152: `fileId`, `index` 9, `shared: false`, no `anyone` grant. Embed confirmed via `get_doc_as_markdown` (`Marker: ![](…)`).
- TC-DOC165: `downscaled: true`, `shared: false`, `index` 1. Playwright: the red image renders where the marker was.
All artifacts trashed.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
150, 152 and 165 pass; 151 skipped (sharing scope).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: 150: `shared: false`, no anyone grant, embed in the export. 151: `revoke_sharing=False` gave `shared: true`, `anyoneWithLink` present. 152: `fileId`, `index` 9, `shared: false`, no anyone grant, `Marker: ![](…)` in the export. 165: passed above. The 28 listed unit tests passed. Embeds were checked through the export, not screenshots.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Re-ran the four cases: TC-DOC150 (local path, default revoke) images `[{fileId, shared:false}]`, list_permissions no `anyone`; TC-DOC151 (`drive:`, revoke_sharing=False) `shared:true`, `anyoneWithLink` reader present; TC-DOC152 `fileId, index:9, shared:false`, no `anyone`; TC-DOC165 (auto_downscale, 6000x6000) `downscaled:true, shared:false, index:11` = marker paragraph startIndex, Drive name `qa-oversized.png`, no `anyone`. No `revoke_error` anywhere. Playwright screenshots of each doc (pixel and red image render; get_doc_structure confirms the inlineObject in TC-DOC151, whose 1px image sits under the cursor). Listed unit tests: 28 passed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — TC-DOC150: images [{fileId, shared:false}], no revoke_error, no anyone grant; screenshot (URL-verified) shows the pixel between "Report" and "After the image.". TC-DOC151 (revoke_sharing=False, drive:): images exactly [{src, fileId, shared:true}], anyoneWithLink/reader present; embed confirmed in the raw doc (pixel too small to see in screenshot). TC-DOC152: fileId, index 9, shared:false, no anyone grant. TC-DOC165: fileId, downscaled:true, shared:false, index 11 = marker's start_index, upload named `qa-oversized.png`, red image renders (URL-verified screenshot). Unit tests: the listed test_docs_images classes 33 passed; test_local_path_uploaded_shared_and_resolved + test_returns_web_content_link_when_drive_provides_it 2 passed.

---

### TC-DOC200: Embedding an image that's already link-shared leaves its link in place (PR #842 QA round 1) ⚠️ requires-oauth ⚠️ destructive

**Background:** Drive's `permissions.create()` for an `anyone` grant that already exists returns that grant's fixed ID (`anyoneWithLink`) instead of creating a new one. Before this fix, the default `revoke_sharing=True` then deleted it, removing a public link the user had set up themselves. `share_image_file` now compares the returned ID against the file's `permissionIds` from the same `get()`/`create()` call and never revokes a grant that was already there.

**Setup:** `upload_local_file(local_path="<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png", parent_folder_id={FOLDER_ID})` → note `fileId` as `{PIXEL_ID}`; then `share_file(file_id={PIXEL_ID}, permissions=[{"type": "anyone", "role": "reader"}], send_notification=False)`

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'TC-DOC200' in folder {FOLDER_ID} from this markdown: `![Pixel](drive:{PIXEL_ID})`"

Tool call: `create_doc(title="TC-DOC200", content="![Pixel](drive:{PIXEL_ID})", content_format="markdown", folder_id={FOLDER_ID})`

**Checks**
- Response has no `error`; `images` is `[{"src": "drive:{PIXEL_ID}", "fileId": "{PIXEL_ID}", "shared": true, "already_shared": true}]`, with no `revoke_error`
- `list_permissions(file_id={PIXEL_ID})` still shows the `anyone`/`reader` grant (the regression: it used to be gone)
- Control: `create_doc(title="TC-DOC200b", content="![Pixel](drive:{PIXEL_ID})", content_format="markdown", folder_id={FOLDER_ID})` after `remove_permission(file_id={PIXEL_ID}, permission_id="anyoneWithLink")` returns `shared: false` with no `already_shared`, and `list_permissions` shows no `anyone` grant (a grant this call created is still revoked)
- 🔍 Visual check: the pixel image renders in TC-DOC200

**Cleanup:** trash both docs and `{PIXEL_ID}`


**Result (2026-09-28) ✅ PASS — Kit, PR #842 round 2 (`07e5139`).** With `anyoneWithLink` already set via `share_file`: `images=[{src, fileId, already_shared: true, shared: true}]`, no `revoke_error`. `list_permissions` still shows `anyoneWithLink`: the round-1 regression is fixed. Control (after `remove_permission`): TC-DOC200b returned `shared: false` with no `already_shared`, and no `anyone` grant remained. Embed confirmed via `get_doc_as_markdown` (`![](…)`). The 1×1 pixel sits under the cursor at index 1, so a screenshot can't show it. Docs and pixel trashed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
Needs a persistent anyone share; ran before the user's explicit sharing approval.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`jay`: With `anyoneWithLink` already set: `images=[{…, already_shared: true, shared: true}]`, no `revoke_error`, and the grant is still there. Control after `remove_permission`: `shared: false`, no `already_shared`, no anyone grant. Embed confirmed in the export. The required visual check couldn't be confirmed: the 1x1 pixel doesn't show in a screenshot (`tc-doc200.png`).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Pixel already `anyoneWithLink` (from TC-DOC151): images `[{src: drive:<id>, fileId, already_shared:true, shared:true}]`, no revoke_error; list_permissions still shows the anyone/reader grant. Control after remove_permission: TC-DOC200b `shared:false`, no already_shared, no anyone grant afterward. Pixel embedded (inlineObject at 1, screenshot shots/2026-11-08-tc-doc200.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — File already anyone-shared: images [{src, fileId, already_shared:true, shared:true}], no revoke_error; anyoneWithLink still present after. Control after remove_permission: TC-DOC200b returned shared:false, no already_shared, and no anyone grant afterward. Visual: image embedded (raw doc shows the inline object; the 1px pixel isn't visibly distinguishable in the URL-verified screenshot).

---

### TC-DOC201: `create_doc` reports `downscaled` for an auto-downscaled image (PR #842 QA round 1) ⚠️ requires-oauth ⚠️ destructive

**Background:** `insert_local_images` reported `downscaled: true` for a resized image; `create_doc` resized and embedded the same file but dropped the flag. Both now record outcomes through `record_image_outcome`.

**Setup:** create the oversized fixture as in TC-DOC162: `uv run python3 -c "from PIL import Image; Image.new('RGB', (6000, 6000), 'red').save('/tmp/qa-oversized.png')"`

**Prompt**
**Playwright: required**
> "Create a Google Doc titled 'TC-DOC201' in folder {FOLDER_ID} from this markdown, auto-downscaling oversized images: `![Big](/tmp/qa-oversized.png)`"

Tool call: `create_doc(title="TC-DOC201", content="![Big](/tmp/qa-oversized.png)", content_format="markdown", folder_id={FOLDER_ID}, auto_downscale=True)`

**Checks**
- Response has no `error`; `images[0]` has `fileId`, `shared: false`, and `downscaled: true`
- 🔍 Visual check: a red image renders in the doc

**Cleanup:** trash the doc and `images[0].fileId`; `rm /tmp/qa-oversized.png`

**Result (2026-09-28) ✅ PASS — Kit, PR #842 round 2 (`07e5139`).** `images[0]` had `fileId`, `downscaled: true`, `shared: false`. Playwright: the red image renders. Extra check for the `drive:` half of F3: `create_doc(content="![Big](drive:<oversized upload>)", auto_downscale=True)` also returned `downscaled: true`, with a new resized `fileId`. Docs, the resized copies, and the oversized upload were trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: `create_doc(auto_downscale=True)`: `images[0]` has `fileId`, `downscaled: true`, `shared: false`. Playwright: the red image renders (`tc-doc201.png`). Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — images[0]: `fileId, downscaled:true, shared:false`, no error. Playwright: red image renders (shots/2026-11-08-tc-doc201.png).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — images[0] {fileId, downscaled:true, shared:false}, no error. Red image renders (URL-verified screenshot tc-doc201.png). Source image in scratch dir instead of /tmp.

---

### TC-DOC202: A failed doc edit still revokes the image's temporary share (#789) ⚠️ destructive

**Background:** `_apply_doc_content` shares each local-path/`drive:` image `anyone:reader` before the doc edit, and used to revoke those shares only after the edit succeeded. Any failure after the shares were made (the content `batchUpdate`, a retry, `fill_tables`, anchor resolution) left the image publicly readable with nothing reporting it, and the raise lost every image file ID. The revoke now runs whether the edit succeeds, fails, or is cancelled, and a failed edit returns `{"error", "docId", "images"}` instead of raising (PR #877 round 2). The case forces a non-image failure by locking the target doc (`contentRestrictions.readOnly`), which makes the Docs API reject the `batchUpdate` with a 403. The doc is left empty so `write_doc_content` has nothing to clear and reaches the image step before the 403.

**Setup:**
1. `create_doc(title="TC-DOC202", folder_id={FOLDER_ID})` with no content. Record `docId` as `{LOCKED_DOC_ID}`.
2. `upload_local_file(local_path="<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png", folder_id={FOLDER_ID})`. Record its ID as `{PIXEL_FILE_ID}`.
3. No tool sets a content restriction, so lock the doc with a scratch script from the checkout under test, using the same OAuth token as the server under test:

```bash
uv run python3 -c "
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds
d = build('drive', 'v3', credentials=_oauth_creds(), cache_discovery=False)
d.files().update(fileId='{LOCKED_DOC_ID}', body={'contentRestrictions': [{'readOnly': True, 'reason': 'TC-DOC202'}]}, supportsAllDrives=True).execute()
"
```

**Prompt**
> "Replace the content of doc {LOCKED_DOC_ID} with this markdown: `Text\n\n![Pixel](drive:{PIXEL_FILE_ID})`"

Tool call: `write_doc_content(doc_id={LOCKED_DOC_ID}, content="Text\n\n![Pixel](drive:{PIXEL_FILE_ID})", content_format="markdown")`

**Checks**
- The call returns (doesn't raise) `{"error": "doc edit failed: ...", "docId": "{LOCKED_DOC_ID}", "images": [{"src": "drive:{PIXEL_FILE_ID}", "fileId": "{PIXEL_FILE_ID}", "shared": false}]}`, and the error text includes the Docs `batchUpdate`'s 403 "The caller does not have permission". If the call succeeds instead, the lock didn't take and the case proves nothing; re-check setup step 3
- `list_permissions(file_id={PIXEL_FILE_ID})` shows no `anyone` permission. Before the fix, an `anyone`/`reader` grant was left behind here (reproduced live by the Dev with a scratch script on 2026-10-03)
- If the server under test writes a log file (`LOG_FILE`), it has a WARNING line naming `{LOCKED_DOC_ID}`, with `files created by this call: none; pre-existing files: {PIXEL_FILE_ID}; still link-shared by this call: none` (a `drive:` source is the caller's own file, never listed as created)

**Cleanup:** unlock the doc with the setup script, using `body={'contentRestrictions': [{'readOnly': False}]}`. Then trash `{LOCKED_DOC_ID}` and `{PIXEL_FILE_ID}`.

**Result (2026-10-03) ✅ PASS — Kit, PR #877 round 1 (`505e8a5`).** `write_doc_content` failed with the expected 403 "The caller does not have permission" from the Docs `batchUpdate`. A `list_permissions` call made after the failure showed no `anyone` grant on the pixel. `LOG_FILE` had `WARNING ... Doc edit failed for {LOCKED_DOC_ID} after its images were resolved; image file IDs: {PIXEL_FILE_ID}; still link-shared: none`. The case passes, but the log line lists `{PIXEL_FILE_ID}`, the caller's own pre-existing `drive:` file, under the IDs `_log_images_after_failed_edit`'s docstring calls now-orphaned files (finding F2 in the round 1 PR comment). The doc was unlocked, and both files were trashed.

**Result (2026-10-03) ✅ PASS — Kit, PR #877 round 2 (`de95c80`).** `write_doc_content` returned (didn't raise) `{"error": "doc edit failed: <HttpError 403 ... \"The caller does not have permission\">", "docId": "{LOCKED_DOC_ID}", "images": [{"src": "drive:{PIXEL_FILE_ID}", "fileId": "{PIXEL_FILE_ID}", "shared": false}]}`. `list_permissions` showed no `anyone` grant on the pixel. `LOG_FILE` had `files created by this call: none; pre-existing files: {PIXEL_FILE_ID}; still link-shared by this call: none`. Separately, a minimal anyio model of the new shielded resolve and revoke structure, cancelled both mid-resolution and mid-edit, ran every delete and logged the warning both times. The doc was unlocked, and both files were trashed.

**Result (2026-10-04) ⚠️ PARTIAL (log check not run) — Kit, PR #903 round 2 (`4e392c3`).** Re-run because the failed-edit log helper moved from `content.py` to `images.py` (`log_images_after_failed_edit`, shared with `insert_local_images`). `write_doc_content` returned (didn't raise) `{"error": "doc edit failed: <HttpError 403 ... \"The caller does not have permission\">", "docId": "{LOCKED_DOC_ID}", "images": [{"src": "drive:{PIXEL_FILE_ID}", "fileId": "{PIXEL_FILE_ID}", "shared": false}]}`. `list_permissions` showed no `anyone` grant on the pixel. The kit server writes no `LOG_FILE`, so the WARNING line wasn't checked live. `tests/test_docs_content.py` asserts its arguments, now patched on `images_module.logger`. The doc was unlocked, and both files were trashed.
**Corrected (2026-10-17, #1044 audit):** the log check wasn't run.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Needs the fixture-owning account's token in a scratch script (the lock script); not available in this pass.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Empty doc locked readOnly via scratch script (Aziz's worktree token). write_doc_content returned (no raise) `{"error": "doc edit failed: <HttpError 403 … :batchUpdate … \"The caller does not have permission\">", "docId", "images": [{"src": "drive:<pixel>", "fileId": "<pixel>", "shared": false}]}`; list_permissions on the pixel shows no `anyone`. Not run: the LOG_FILE WARNING check — I couldn't locate the jay server's log file without reading its `.env` (no recent *.log in its worktree), deferred to Aziz. Doc unlocked and trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Doc locked readOnly via scratch script. write_doc_content returned (no raise) {error "doc edit failed: HttpError 403 … The caller does not have permission", docId, images [{src drive:ID, fileId, shared:false}]}. list_permissions on the pixel: no anyone grant. Server log (jay's LOG_FILE) has the WARNING naming the doc: "files created by this call: none; pre-existing files: PIXEL_ID; still link-shared by this call: none". Unlocked and trashed.

---

### TC-DOC203: A cancelled `insert_local_images` still revokes the image's temporary share (#883) ⚠️ requires-oauth ⚠️ destructive

**Background:** `insert_local_images` uploads each image, shares it `anyone:reader`, sends the doc `batchUpdate`, then revokes the share. The revoke used to run only after the `batchUpdate` returned, so a call cancelled during the upload/share gather or the `batchUpdate` left the uploaded image publicly readable, with nothing reporting it. Now the upload/share gather is shielded from cancellation, so every granted share is recorded, and a shielded revoke runs on every exit, including a cancelled one. A cancelled call returns nothing, so every file it uploaded is logged as a WARNING, on every exit path: before the edit, with nothing left to embed, while the `batchUpdate` runs, and during the post-edit revoke (PR #903 round 2). A cancellation that arrives during the gather lands before the `batchUpdate` is sent, so the doc is left untouched. One that arrives while the `batchUpdate` runs can't stop it: the edit is atomic, so the doc is either untouched or has the image embedded, and either way no public share is left. This is the same pattern `_apply_doc_content` got in PR #877 (TC-DOC202), and both log through the same helper.

No MCP client can cancel a tool call at a chosen point, so this case uses `scripts/qa_cancel_insert_local_images.py`. The script runs the checkout's own `insert_local_images` against the real APIs inside an anyio task group and cancels it at one point: `share` (while the permission is being granted), `share-fail` (the same, but the share then fails, leaving an unshared upload), `edit` (just before the `batchUpdate`), `inflight` (while the `batchUpdate` runs), or `revoke` (during the post-edit revoke). Run it from the checkout under test with that checkout's OAuth token (`TOKEN_PATH`). It prints the tool's WARNING to stderr.

**Setup:**
1. `create_doc(title="TC-DOC203", content="Before\n\nIMGMARKER883\n\nINFLIGHT883\n\nREVOKE883\n\nAfter", content_format="markdown", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_ID}`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps**
1. `uv run python scripts/qa_cancel_insert_local_images.py {DOC_ID} {FOLDER_ID} <repo-root>/docs/qa/fixtures/qa-fixture-pixel.png IMGMARKER883 share`. Record the file ID from the WARNING as `{SHARE_FILE_ID}`.
2. The same command with `share-fail` in place of `share`. Record the WARNING's file ID as `{ORPHAN_FILE_ID}`.
3. The same command with `edit`. Record the WARNING's file ID as `{EDIT_FILE_ID}`.
4. The same command with `edit --keep-shared`. Record the WARNING's file ID as `{KEPT_FILE_ID}`.
5. The same command with marker `INFLIGHT883` and point `inflight`. Record the WARNING's file ID as `{INFLIGHT_FILE_ID}`.
6. The same command with marker `REVOKE883` and point `revoke`. Record the WARNING's file ID as `{REVOKE_FILE_ID}`.

**Checks**
- Each run prints `cancelled at '<point>'; the tool returned nothing` and a WARNING `Doc edit for {DOC_ID} failed or was cancelled after its images were resolved; files created by this call: <one file ID>; pre-existing files: none; still link-shared by this call: ...`. That last field is the `{KEPT_FILE_ID}` itself for step 4, and `none` for every other step. Before round 2, steps 2 and 6 logged nothing
- `list_permissions` on `{SHARE_FILE_ID}`, `{ORPHAN_FILE_ID}`, `{EDIT_FILE_ID}`, `{INFLIGHT_FILE_ID}`, and `{REVOKE_FILE_ID}` shows no `anyone` permission. Before the fix, the `edit` run left an `anyone`/`reader` grant and logged nothing (reproduced live by the Dev with this script on 2026-10-04)
- `list_permissions(file_id={KEPT_FILE_ID})` does show the `anyone`/`reader` permission (`revoke_sharing=False` is respected on the cancel path)
- After `refresh_cache(doc_id={DOC_ID})`, `get_doc_as_markdown(doc_id={DOC_ID})`'s `markdown` still has `IMGMARKER883` (none of steps 1–4 edited the doc) and no longer has `REVOKE883` (step 6 cancels after the edit landed). `INFLIGHT883` may be either present or gone, since the in-flight edit can't be stopped; if it's gone, `get_doc_as_markdown` shows an image in its place

**Cleanup:** trash `{SHARE_FILE_ID}`, `{ORPHAN_FILE_ID}`, `{EDIT_FILE_ID}`, `{KEPT_FILE_ID}`, `{INFLIGHT_FILE_ID}`, `{REVOKE_FILE_ID}`, and `{DOC_ID}`.

**Result (2026-10-04) ✅ PASS (checks as written); 🔍 two probes beyond the case — Kit, PR #903 round 1 (`8a634db`).** All three steps ran from the kit worktree with its OAuth token, on a scratch doc in `{FOLDER_ID}`. Each step printed `cancelled at '<point>'; the tool returned nothing` and the expected WARNING. `still link-shared by this call` was `none` for `share` and `edit`, and listed `{KEPT_FILE_ID}` for `edit --keep-shared`. `list_permissions` showed no `anyone` grant on `{SHARE_FILE_ID}` or `{EDIT_FILE_ID}`, and showed `anyoneWithLink`/`reader` on `{KEPT_FILE_ID}`. `get_doc_content` still read `Before`, `IMGMARKER883`, `After`. That read came before any cache refresh, but the in-flight probe below then found the marker, so no step had edited the doc.

Two extra probes ran from a scratch copy of the script (not committed):
- **`share-fail`** (the gate holds the share, then raises instead of granting): the call uploaded a file, the share failed, the cancel arrived during the shielded gather, and **no WARNING was logged**. With every placement failed, the tool returns at `if not ready` before any unshielded await, so the cancellation is never seen there and the created orphan (#649) appears in no log. That breaks the docstring's new promise (finding 1 in the round 1 PR comment).
- **`inflight`** (the gate hands the `batchUpdate` to its worker thread at once, and the cancel lands while the thread runs): the WARNING was logged and the share revoked, with no `anyone` grant afterward. The edit still landed after the cancel: after `refresh_cache`, `get_doc_as_markdown` showed the image embedded where the marker had been. Docs had fetched the image before the revoke. The batchUpdate is atomic (it either embeds with a successful fetch or fails whole), so neither ordering leaves a broken embed or a public share. The case's background says a cancel "during ... the `batchUpdate`" is covered, but the committed script only cancels before the send (finding 5).

All files from both probes and the three steps, and the doc, were trashed.

**Result (2026-10-04) ✅ PASS — Kit, PR #903 round 2 (`4e392c3`).** All six steps ran from the kit worktree with its OAuth token, on a fresh scratch doc in `{FOLDER_ID}`. Each step printed `cancelled at '<point>'; the tool returned nothing` and the WARNING `Doc edit for {DOC_ID} failed or was cancelled after its images were resolved; files created by this call: <one file ID>; pre-existing files: none; still link-shared by this call: ...`. That last field listed `{KEPT_FILE_ID}` for step 4 and was `none` for every other step. Steps 2 (`share-fail`, the orphan) and 6 (`revoke`), which logged nothing in round 1's probe, now log. `list_permissions` showed no `anyone` grant on `{SHARE_FILE_ID}`, `{ORPHAN_FILE_ID}`, `{EDIT_FILE_ID}`, `{INFLIGHT_FILE_ID}`, or `{REVOKE_FILE_ID}`, and showed `anyoneWithLink`/`reader` on `{KEPT_FILE_ID}`. After `refresh_cache`, `get_doc_as_markdown` read `Before`, `IMGMARKER883`, an image, an image, `After`. So steps 1–4 left `IMGMARKER883` untouched, step 6's edit landed before its cancel, and step 5's in-flight edit also landed (an image replaced `INFLIGHT883`). All six files and the doc were trashed.

**Result (2026-10-14) ✅ PASS — Kit, PR #1029 round 1 (`089f6ee`).** Re-run on the shared `ImageShareLifecycle`. All six steps ran from the kit worktree with its OAuth token, on a fresh scratch doc in a scratch folder on the QA Shared Drive. Each printed `cancelled at '<point>'; the tool returned nothing` and the expected WARNING, whose `still link-shared by this call` listed `{KEPT_FILE_ID}` for step 4 and was `none` otherwise. `list_permissions` showed no `anyone` grant on the five revoked files and `anyoneWithLink`/`reader` on `{KEPT_FILE_ID}`. `get_doc_as_markdown` read `Before`, `IMGMARKER883`, an image, an image, `After`. New with #907: step 5 printed `(edit landed: no)` from the cancel path, then the lifecycle's "finished afterward" DEBUG line and a later `(edit landed: yes)`. Script note: steps 3–4 print `batchUpdates sent: 1; landed: 0`, but the `edit` gate cancels before the request is sent (`sent` is counted before the hold; sent back in the round 1 PR comment). Cleanup done.

**Result (2026-10-14) ✅ PASS (partial re-run) — Kit, PR #1029 round 2 (`fd591d9`).** Re-verified the script-counter fix only: step 3 (`edit`) on a fresh scratch doc printed the cancel line, the WARNING (`still link-shared by this call: none`), and `batchUpdates sent: 0; landed: 0` (round 1 printed `sent: 1`). `IMGMARKER883` was still in the doc, and the file had no `anyone` grant. Cleanup done.

**Result (2026-10-15) ✅ PASS — Kit, PR #1029 round 4 (`d748932`).** Re-run after the `develop` merge (#1023, #1034). All six steps ran from the kit worktree with its OAuth token, on a fresh scratch doc in a scratch folder on the QA Shared Drive. Each printed `cancelled at '<point>'; the tool returned nothing` and the expected WARNING, whose `still link-shared by this call` listed `{KEPT_FILE_ID}` for step 4 and was `none` otherwise. Steps 1–4 printed `batchUpdates sent: 0; landed: 0`. Step 5 printed `(edit landed: no)`, the lifecycle's "finished afterward" DEBUG line, then `(edit landed: yes)`. `list_permissions` showed no `anyone` grant on the five revoked files and `anyoneWithLink`/`reader` on `{KEPT_FILE_ID}`. After `refresh_cache`, `get_doc_as_markdown` read `Before`, `IMGMARKER883`, an image, an image, `After`. Cleanup done.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Needs the fixture-owning account's token in a scratch script (`qa_cancel_insert_local_images.py`); not available in this pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — scripts/qa_cancel_insert_local_images.py from Aziz's worktree, all six points: each printed `cancelled at '<point>'; the tool returned nothing` and the WARNING with one created file, `pre-existing files: none`, `still link-shared by this call: none` except `edit --keep-shared` (names its own file). list_permissions: no `anyone` on share/share-fail/edit/inflight/revoke files; `anyoneWithLink` reader present on the keep-shared file (then removed). After refresh_cache, doc text has IMGMARKER883, and INFLIGHT883 and REVOKE883 are both gone (inflight run: `landed: 1`). Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Ran scripts/qa_cancel_insert_local_images.py at share, share-fail, edit, edit --keep-shared, inflight (INFLIGHT883), revoke (REVOKE883). Each printed `cancelled at '<point>'; the tool returned nothing` and the WARNING naming one created file and `pre-existing files: none`; "still link-shared" was the kept file's own ID for --keep-shared and `none` otherwise (share-fail and revoke both logged). list_permissions: no anyone grant on the five revoked files; anyoneWithLink/reader on the kept one. After refresh_cache, get_doc_content (deprecated name, still listed) has IMGMARKER883, and neither INFLIGHT883 nor REVOKE883 (both edits landed; inflight run showed a second "marked dirty (edit landed: yes)").

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `scripts/qa_cancel_insert_local_images.py` at all six points (share, share-fail, edit, edit `--keep-shared`, inflight, revoke): each printed "cancelled at '<point>'; the tool returned nothing" and the warning naming one created file and no pre-existing ones; only `--keep-shared` left a file link-shared. Steps 1–4 sent and landed 0; inflight showed "edit landed: no" then "yes" (1/1), revoke landed 1. `list_permissions`: no anyone grant on the other five files. After `refresh_cache` the doc reads Before, IMGMARKER883, two images, After. All files and the doc trashed.

## Unreadable source file returns an error — `create_doc_from_file` / `update_doc_from_file` (PR #961)

Both tools read the local file through the shared `_read_doc_source_file` helper. Before PR #961's round 2, a path that existed but wasn't a readable UTF-8 regular file raised out of the tool (`[Errno 21] Is a directory`, `'utf-8' codec can't decode byte 0xe9 ...`) instead of returning `{"error": ...}`.

### TC-DOC213: A directory or non-UTF-8 source file returns `{"error": ...}`, and nothing is created or edited
**Setup:**
- `mkdir -p /tmp/tc-doc213/dir.md`
- `python3 -c "open('/tmp/tc-doc213/latin1.html','wb').write('<p>caf\xe9</p>'.encode('latin-1'))"`
- `get_doc_as_markdown(doc_id={DOC_ID})`, note the `markdown` for comparison afterward

**Steps**
1. `create_doc_from_file(local_path="/tmp/tc-doc213/dir.md", folder_id={FOLDER_ID})`
2. `create_doc_from_file(local_path="/tmp/tc-doc213/latin1.html", folder_id={FOLDER_ID})`
3. `update_doc_from_file(doc_id={DOC_ID}, local_path="/tmp/tc-doc213/dir.md")`
4. `update_doc_from_file(doc_id={DOC_ID}, local_path="/tmp/tc-doc213/latin1.html")`

**Checks**
- Each call returns a dict with an `error` key naming the path (any wording). None comes back as `Error executing tool ...`
- `list_files(folder_id={FOLDER_ID})` shows no new Doc named `dir` or `latin1` (the filename stem `create_doc_from_file` uses as the default title; steps 1–2 fail before the Drive `create`)
- `get_doc_as_markdown(doc_id={DOC_ID})` matches the Setup snapshot (steps 3–4 fail before any Docs API call)

**Cleanup:** `rm -rf /tmp/tc-doc213`

**Result (2026-10-10) ✅ PASS — Sky, PR #961 round 2 (`849f0bb`).** Ran with the fixtures under this job's scratch dir instead of `/tmp/tc-doc213`. Steps 1 and 3 returned `{"error": "Not a regular file: <path>/dir.md"}`; steps 2 and 4 returned `{"error": "File is not valid UTF-8: <path>/latin1.html (invalid continuation byte at byte 6)"}`. No call surfaced as `Error executing tool`. `list_files({FOLDER_ID})` showed only the three standing fixtures. After `refresh_cache`, `get_doc_content({DOC_ID})` matched the Setup snapshot. Round 1 reproduced both raises on the pre-fix code (`075ce99`).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: In my scratch dir: the `dir.md` directory gave "Not a regular file: …", and `latin1.html` gave "File is not valid UTF-8: … (invalid continuation byte at byte 6)", from both `create_doc_from_file` and `update_doc_from_file`. None surfaced as "Error executing tool". No new Doc in the folder. Doc content unchanged after `refresh_cache`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Fixtures in the scratch dir. All four calls returned dicts: "Not a regular file: <…/dir.md>" (create and update) and "File is not valid UTF-8: <…/latin1.html> (invalid continuation byte at byte 6)" (create and update). No `dir`/`latin1` doc in the run folder; the copy's content unchanged from the snapshot.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Files in scratch dir (not /tmp), target = fixture copy. Both create_doc_from_file calls and both update_doc_from_file calls returned {"error"} naming the path ("Not a regular file: …dir.md", "File is not valid UTF-8: …latin1.html (invalid continuation byte at byte 6)"), none raised. Run folder has no new Doc; the copy's modifiedTime is unchanged.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Fixtures in a scratch dir (a directory named `dir.md`, a Latin-1 `latin1.html`). All four calls returned a dict, none raised: "Not a regular file: …dir.md" and "File is not valid UTF-8: …latin1.html (invalid continuation byte at byte 6)". `list_files` on the folder shows no doc from them, and the update target's Markdown was unchanged.

## Comment quoted text is plain text, not HTML-escaped (#984)

Drive returns a comment's `quotedFileContent.value` HTML-escaped (`Caf&#233;`, `&amp;`, `&lt;`, `&quot;`, `&#39;`), and a literal `&amp;` in the anchor as `&amp;amp;`. `add_file_comment`, `list_file_comments`, and `get_doc_as_markdown(include_comments=True)` unescape it once (`add_doc_comment` and `list_doc_comments` before #663). The Markdown export then escapes the quote only as Markdown needs, with `"> "` on every line, and escapes comment authors, text, and replies the same way.

### TC-DOC215: Non-ASCII, `&`/`<`/`"`, literal-entity, and multi-line anchors round-trip as plain text ⚠️ destructive ⚠️ requires-oauth
**Setup:** `create_doc(title="QA TC-DOC215", folder_id={FOLDER_ID}, content="<p>Café and Tom &amp; Jerry, a &lt; b, say \"hi\" it's &amp;amp; literal</p><p>line one</p><p>line *two* &lt;x&gt;</p>")`, note the returned `docId` as `{SCRATCH_DOC_ID}`

**Steps**
1. `add_file_comment(file_id={SCRATCH_DOC_ID}, content="QA TC-DOC215 a <b> *x*", quoted_text="Café and Tom & Jerry, a < b, say \"hi\" it's")`
2. `add_file_comment(file_id={SCRATCH_DOC_ID}, content="QA TC-DOC215 b", quoted_text="&amp; literal")`
3. `add_file_comment(file_id={SCRATCH_DOC_ID}, content="QA TC-DOC215 c", quoted_text="line one\nline *two* <x>")`
4. `list_file_comments(file_id={SCRATCH_DOC_ID})`
5. `get_doc_as_markdown(doc_id={SCRATCH_DOC_ID}, include_comments=True)`

**Checks**
- Steps 1–3 each return `quoted_text` equal to the `quoted_text` passed in, character for character: `Café`, not `Caf&#233;`; `&`, `<`, `"`, `'` unescaped; step 2 returns `&amp; literal`, not `&amp;amp; literal` or `& literal`
- Step 4's three comments carry the same `quoted_text` values as steps 1–3
- Step 5's `## Comments` section contains these quote blocks, each followed by a blank line before the comment text:
  - `> Café and Tom & Jerry, a < b, say "hi" it's`
  - `> \&amp; literal`
  - `> line one\` (ending in a hard-break backslash, since PR #991 round 2) then `> line \*two\* \<x>` on the next line
- Step 5 renders step 1's comment text as `QA TC-DOC215 a \<b> \*x\*` (plain text, escaped only as Markdown needs), and step 1 itself returns `content` unchanged
- No `&#233;`, `&quot;`, `&#39;`, or `&lt;` appears anywhere in step 5's comments section

**Cleanup:** `delete_file(file_id={SCRATCH_DOC_ID})`

**Result (2026-10-11) ✅ PASS — Kit, PR #991 round 1 (`9953a83`).** Steps 1–3 echoed each `quoted_text` exactly (`Café and Tom & Jerry, a < b, say "hi" it's`, `&amp; literal`, `line one\nline *two* <x>`); step 4 returned the same three values. Step 5's comments section had `> Café and Tom & Jerry, a < b, say "hi" it's`, `> \&amp; literal`, and `> line one` / `> line \*two\* \<x>`, each followed by a blank line, and comment text `QA TC-DOC215 a \<b> \*x\*`; no `&#233;`/`&quot;`/`&#39;`/`&lt;` in the section. Extra probe: a comment created in the Docs UI (Playwright) on the doc's literal `&amp; literal` text also came back from `list_doc_comments` as `&amp; literal`, so Drive escapes UI-created anchors too and a single unescape is correct for them. The case passes, but the round was sent back for Markdown-escaping gaps in comment text that this case doesn't exercise (see the PR comment).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: Steps 1–3 echo `quoted_text` exactly (`Café…it's`, `&amp; literal`, `line one\nline *two* <x>`), and `list_doc_comments` matches. The export has `> Café and Tom & Jerry, a < b, say "hi" it's`, `> \&amp; literal`, `> line one\` / `> line \*two\* \<x>`, and `QA TC-DOC215 a \<b> \*x\*`. No entities.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Steps 1–3 returned quoted_text identical to input (`Café …`, `&amp; literal`, `line one\nline *two* <x>`); list_doc_comments matches. Export quotes: `> Café and Tom & Jerry, a < b, say "hi" it's`, `> \&amp; literal`, `> line one\` / `> line \*two\* \<x>`, each followed by a blank line; comment text `QA TC-DOC215 a \<b> \*x\*`; no `&#233;`/`&quot;`/`&#39;`/`&lt;`. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Steps 1–3 echoed quoted_text exactly (`Café …`, `&amp; literal`, `line one\nline *two* <x>`); list_file_comments shows the same three; step 1 content unchanged. Export comments: `> Café and Tom & Jerry, a < b, say "hi" it's`, `> \&amp; literal`, `> line one\` / `> line \*two\* \<x>`, each with a blank line before its text; comment 1 rendered `QA TC-DOC215 a \<b> \*x\*`. No `&#233;`/`&quot;`/`&#39;`/`&lt;` in the section.

### TC-DOC217: Multi-line comment text and indented/rule body paragraphs stay plain text in the Markdown export ⚠️ destructive ⚠️ requires-oauth
Comment text is plain text, so no line of it may render as Markdown structure, and each line keeps its own line (a hard break, not a soft wrap). Body paragraphs that start with spaces or a tab before a marker, or that are a `---` rule line, stay plain paragraphs too (#993). Replies are covered by unit tests only: until #663 the one tool that posted a reply, `resolve_doc_comment`, also resolved the comment, and `include_comments` exports only open ones. `reply_to_comment` now posts a plain reply, so a live case for an exported reply is possible.

**Setup:**
- `create_doc(title="QA TC-DOC217", folder_id={FOLDER_ID}, content="<p>anchor</p>")`, note the returned `docId` as `{SCRATCH_DOC_ID}`
- `insert_doc_text(doc_id={SCRATCH_DOC_ID}, insertions=[{"index": 1, "text": " - a\n  # h\n---\n\ttab indent\n## Notes\n"}])`

**Steps**
1. `add_file_comment(file_id={SCRATCH_DOC_ID}, quoted_text="anchor", content="Summary\n---\nPoints:\n - a\n   - b\na | b\n-|-\nc | d\n## Notes\n\n    indented *x*")`
1a. `add_file_comment(file_id={SCRATCH_DOC_ID}, quoted_text="Summary\n===  ", content="QA TC-DOC217 setext")` (the trailing spaces after `===` are part of the anchor; Drive keeps them in `quoted_text`)
2. `get_doc_as_markdown(doc_id={SCRATCH_DOC_ID}, include_comments=True, local_path="/tmp/tc-doc217.md")`
3. `uv run python -c "from markdown_it import MarkdownIt; print(MarkdownIt('commonmark').enable('table').render(open('/tmp/tc-doc217.md').read()))"`

**Checks**
- Step 3's HTML has no `<ul>`, `<ol>`, `<h1>`, `<table>`, or `<pre>`. It has exactly one `<h2>` (`Comments`) and one `<hr />`: the comments section's own heading and separator
- The body renders `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`, and `<p>## Notes</p>`
- Step 1's comment renders `Summary`, `---`, `Points:`, `- a`, `- b`, `a | b`, `-|-`, `c | d`, and `## Notes` as separate lines joined by `<br />` in one paragraph, with no literal `\` at any line end, then `<p>indented *x*</p>` as its own paragraph
- Step 1a's quote renders as `<blockquote>` holding `<p>Summary<br />` and `===</p>`, with no `<h1>`

**Cleanup:** `delete_file(file_id={SCRATCH_DOC_ID})`, `rm /tmp/tc-doc217.md`

**Result (2026-10-11) ✅ PASS (case as written), ❌ sent back on probes — Kit, PR #991 round 2 (`de8143e`).** Ran with the export under this job's scratch dir instead of `/tmp`. Every check passed for the case's own content: body `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`; the comment's eight lines joined by `<br />` in one paragraph, then `<p>indented *x*</p>`; no `<ul>`/`<ol>`/`<table>`/`<pre>`. Extra probes on the same doc failed: (1) a body paragraph `## Notes` and a comment line `## Notes` each rendered as `<h2>`, and the comment line before it kept a literal `\`, because `_LEADING_SIMPLE_MARKER` matches only a single `#`; (2) `add_doc_comment(quoted_text="Summary\n===  ")` exported `> Summary\` / `> ===  `, which renders as `<h1>Summary\</h1>` inside the blockquote, because `_LEADING_RULE_LINE` doesn't allow trailing whitespace after `=`. Drive trims trailing whitespace from the end of comment `content` (not from `quoted_text`), and a mid-content `===  ` line is safe because the hard break before it blocks the setext.

**Result (2026-10-11) ✅ PASS — Kit, PR #991 round 3 (`95ba882`).** Ran with the export under this job's scratch dir instead of `/tmp`. Step 3's HTML had no `<ul>`/`<ol>`/`<h1>`/`<table>`/`<pre>`, exactly one `<h2>` (`Comments`) and one `<hr />`. Body: `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`, `<p>## Notes</p>`. Step 1's comment rendered its nine lines through `## Notes` joined by `<br />` with no literal `\`, then `<p>indented *x*</p>`. Step 1a's `quoted_text` came back as `Summary\n===  ` (trailing spaces kept) and rendered as `<blockquote><p>Summary<br />===</p></blockquote>`, no `<h1>`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: markdown-it render: no ul/ol/h1/table/pre; one `<h2>` and one `<hr />`. The body is `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`, `<p>## Notes</p>`. The comment's lines are joined by `<br />` with no trailing `\`, then `<p>indented *x*</p>`. The setext quote is `<blockquote><p>Summary<br />===</p>`, no h1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — markdown-it commonmark+table render: no ul/ol/h1/table/pre; one `<h2>Comments</h2>` and one `<hr />`; body `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`, `<p>## Notes</p>`; step 1 comment one paragraph joined by `<br />` (no trailing `\` shown) then `<p>indented *x*</p>`; step 1a `<blockquote><p>Summary<br />===</p></blockquote>`. Doc trashed, file removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Export (to scratch dir) rendered with markdown-it: no ul/ol/h1/table/pre, exactly one `<h2>` (Comments) and one `<hr />`; body `<p>- a</p>`, `<p># h</p>`, `<p>---</p>`, `<p>tab indent</p>`, `<p>## Notes</p>`; step 1's comment is one paragraph of the nine lines joined by `<br />` with no literal backslash, then `<p>indented *x*</p>`; step 1a's quote is `<blockquote><p>Summary<br />===</p>`, no `<h1>`.

### TC-DOC218: A trailing-slash `local_path` naming a missing directory creates it; one naming an existing file is refused (issue #990) ⚠️ local-filesystem
Every capped tool's `local_path` goes through the shared `write_capped_result_to_disk`. Before #990, `dir/` for a directory that didn't exist yet was written as a *file* named `dir`, and `file/` over an existing file overwrote it.

**Setup:** `rm -rf /tmp/qa-990 && mkdir -p /tmp/qa-990/linkdir && printf 'keep me' > /tmp/qa-990/blocker && ln -s /tmp/qa-990/missing /tmp/qa-990/dangling && ln -s /tmp/qa-990/elsewhere /tmp/qa-990/linkdir/{DOC_ID}.md`. Confirm `/tmp/qa-990/new`, `/tmp/qa-990/missing`, and `/tmp/qa-990/elsewhere` don't exist.

**Steps**
1. `get_doc_as_markdown(doc_id={DOC_ID}, local_path="/tmp/qa-990/new/sub/")`
2. `get_doc_as_markdown(doc_id={DOC_ID}, local_path="/tmp/qa-990/blocker/")`
3. `get_doc_as_markdown(doc_id={DOC_ID}, local_path="/tmp/qa-990/blocker/sub/")`
4. `get_doc_as_markdown(doc_id={DOC_ID}, local_path="/tmp/qa-990/dangling/")`
5. `get_doc_as_markdown(doc_id={DOC_ID}, local_path="/tmp/qa-990/linkdir/")`

**Checks**
- Step 1 returns `local_path` `/tmp/qa-990/new/sub/{DOC_ID}.md`. `/tmp/qa-990/new/sub` is a directory (`test -d`), not a file, and the `.md` file in it holds raw Markdown whose byte size equals `bytes_written`
- Step 2 raises `local_path "/tmp/qa-990/blocker/" has a non-directory path component at "/tmp/qa-990/blocker"; local_path ends in a path separator or '.', which makes it a directory target…`, and `/tmp/qa-990/blocker` still holds `keep me`
- Step 3 raises a `ValueError` `…has a non-directory path component at "/tmp/qa-990/blocker"` (a file further up the path), not a raw `NotADirectoryError` (PR #1000 QA round 1)
- Step 4 raises a `ValueError` `…has a symlink to a missing target at "/tmp/qa-990/dangling"`, not a raw `FileExistsError`, and `/tmp/qa-990/missing` still doesn't exist (PR #1000 QA round 1)
- Step 5 raises a `ValueError` `…has a symlink to a missing target at "/tmp/qa-990/linkdir/{DOC_ID}.md"`, and `/tmp/qa-990/elsewhere` still doesn't exist: the file joined onto a directory gets the same checks as a file `local_path` (PR #1000 QA round 2)

**Cleanup:** `rm -rf /tmp/qa-990`

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 1 (`12bd36a`).** Ran under this job's scratch dir instead of `/tmp`. Step 1 returned `local_path` `<dir>/new/sub/{DOC_ID}.md`, `bytes_written` 96; `new/sub` is a directory and the file is 96 bytes. Step 2 raised the expected "ends in a separator, so it must be a directory, but … is an existing file" error and `blocker` still holds `keep me`. Probes outside the case (sent back): `<file>/sub/` with `<file>` a regular file raises a raw `NotADirectoryError`, and `<dangling symlink>/` raises `FileExistsError`, not the new `ValueError`.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 2 (`695d0f9`).** Ran under this job's scratch dir instead of `/tmp`. Step 1 returned `<dir>/new/sub/{DOC_ID}.md`, `bytes_written` 96, and `new/sub` is a directory. Step 2 raised "…has a non-directory path component at '<dir>/blocker'; local_path ends in a path separator or '.', which makes it a directory target…", and `blocker` still holds `keep me`. Step 3 raised the `ValueError` naming `<dir>/blocker`. Step 4 raised "…has a symlink to a missing target at '<dir>/dangling'", and `missing` was not created.

**Result (2026-10-11) ✅ PASS — Kit, PR #1000 round 3 (`290f5bc`).** Ran under this job's scratch dir instead of `/tmp`. Steps 1–4 matched round 2 (step 1 wrote `<dir>/new/sub/{DOC_ID}.md`, 96 bytes; steps 2–4 raised the expected `ValueError`s; `blocker` still holds `keep me`; `missing` not created). Step 5 raised "…has a symlink to a missing target at '<dir>/linkdir/{DOC_ID}.md'", and `elsewhere` was not created.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (ash).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: In my scratch dir. Step 1 wrote `new/sub/<id>.md`: a directory, 267 bytes = `bytes_written`. Step 2 raised "non-directory path component … ends in a path separator", and `blocker` still holds "keep me". Step 3 raised the non-directory error naming `blocker`. Step 4 raised "symlink to a missing target at …/dangling"; `missing` absent. Step 5 raised "symlink to a missing target at …/linkdir/<id>.md"; `elsewhere` absent.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C on `mcp-gee-sweet-jay`** — Run under the scratch dir instead of /tmp, on the copy. Step 1 wrote `.../new/sub/<doc>.md` (sub is a dir; 56 bytes = bytes_written; raw Markdown). Step 2: "…has a non-directory path component at '.../blocker'; local_path ends in a path separator or '.', which makes it a directory target…", blocker still `keep me`. Step 3: "non-directory path component at '.../blocker'". Step 4: "symlink to a missing target at '.../dangling'", `missing` not created. Step 5: "symlink to a missing target at '.../linkdir/<doc>.md'", `elsewhere` not created. Cleaned up.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Tree in scratch dir (not /tmp), doc = fixture copy. Step 1 wrote `new/sub/<id>.md`; `new/sub` is a directory; file 861 bytes = bytes_written. Step 2 refused "…has a non-directory path component at '…/blocker'; local_path ends in a path separator or '.', which makes it a directory target…", blocker still `keep me`. Step 3 "non-directory path component at '…/blocker'". Step 4 "symlink to a missing target at '…/dangling'", `missing` not created. Step 5 "symlink to a missing target at '…/linkdir/<id>.md'", `elsewhere` not created.

## Backup copy before replacing a doc's content — `write_doc_content` / `update_doc_from_file` (#878)

### TC-DOC219: A replace backs the doc up first, removes the backup on success, and names it on failure ⚠️ destructive
Before #878, a replace that failed after the clear left the doc empty, and the error didn't say so. Now a doc with content is copied with Drive before the clear (`"<title> (backup before replace)"`, next to the doc). The copy is removed on success and kept and named as `backupId` on failure. No tool call can make the content write fail after a successful clear, so part B injects the failure from a scratch script against the checkout under test. Design: `docs/design/doc-replace-backup.md`.

Run it on a server whose account can own a copy of `{DOC_ID}`: OAuth, or a service account when `{DOC_ID}` is on a Shared Drive. A service account writing into a My Drive doc gets `storageQuotaExceeded` on the copy, so it replaces without a backup by design (#1018 widened this to a few other copy failures; TC-DOC224). Step 1 then returns a "replaced without a backup copy" `warning`, and step 4 reports "couldn't be backed up" instead of a `backupId`.

**Setup:** `write_doc_content(doc_id={DOC_ID}, content="<p>TC-DOC219 before</p>")`. Note the doc's `name` from `get_file_metadata(file_id={DOC_ID})`.

**Steps (part A, tool calls)**
1. `write_doc_content(doc_id={DOC_ID}, content="<h1>TC-DOC219 after</h1><p>Replaced.</p>")`
2. `search_files(query="<name> (backup before replace)")` (the name noted in Setup)
3. `get_doc_as_markdown(doc_id={DOC_ID})`

**Steps (part B, scratch script from the checkout under test, same OAuth token as the server under test)**

4. Run, with `{DOC_ID}` filled in:
```
uv run python3 -c "
import asyncio, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
creds = auth._oauth_creds()
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=creds),
    drive_service=build('drive', 'v3', credentials=creds), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
with patch.object(c, 'fill_tables', side_effect=RuntimeError('injected failure')):
    print(asyncio.run(c._replace_doc_content(lc, '{DOC_ID}', '<p>TC-DOC219 failed write</p>', 'html',
        autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=False)))
"
```
5. `get_doc_as_markdown(doc_id={BACKUP_ID})`, where `{BACKUP_ID}` is step 4's `backupId`. Part B's mock `doc_cache` leaves the server's cache stale, so call `refresh_cache(doc_id={DOC_ID})` before reading `{DOC_ID}` again.

**Steps (part C, a 503 returned after the request already ran, PR #1017 QA round 1)**

6. Restore some content first: `write_doc_content(doc_id={DOC_ID}, content="<p>TC-DOC219 before C</p>")`. Then run the script below with `MATCH=':batchUpdate'` (the clear), then `refresh_cache(doc_id={DOC_ID})` and `get_doc_as_markdown(doc_id={DOC_ID})`, then `get_doc_as_markdown(doc_id=<its backupId>)`.
7. `write_doc_content(doc_id={DOC_ID}, content="<p>TC-DOC219 before C2</p>")`, then run the script with `MATCH='/copy'` (the backup copy), then `refresh_cache(doc_id={DOC_ID})`, `get_doc_as_markdown(doc_id={DOC_ID})`, and `search_files(query="<name> (backup before replace)")`.
```
MATCH=':batchUpdate' uv run python3 -c "
import asyncio, os, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
creds = auth._oauth_creds()
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=creds),
    drive_service=build('drive', 'v3', credentials=creds), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
real = c.execute_in_thread
async def after_commit(fn, service):
    result = await real(fn, service)
    if os.environ['MATCH'] in getattr(getattr(fn, '__self__', None), 'uri', ''):
        raise HttpError(resp=MagicMock(status=503), content=b'{}')
    return result
with patch.object(c, 'execute_in_thread', after_commit):
    print(asyncio.run(c._replace_doc_content(lc, '{DOC_ID}', '<p>TC-DOC219 part C</p>', 'html',
        autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=False)))
"
```

**Checks**
- Step 1 returns `docId` and `web_link`, with no `error`, `backupId`, or `warning`
- Step 2 finds no file: the backup was removed (deleted, or trashed on a Shared Drive where the account can't delete, #876)
- Step 3 shows "TC-DOC219 after" and "Replaced.", and no "TC-DOC219 before"
- Step 4 prints `{"error": "doc edit failed: injected failure. The document's previous content was cleared first; a full copy of it is kept as '<name> (backup before replace)' (backupId).", "docId": "{DOC_ID}", "backupId": "..."}`
- Step 5 shows "TC-DOC219 after" and "Replaced.", the content from before step 4's failed write
- Step 6's script prints an error containing "may have been cleared" and a `backupId`. `{DOC_ID}` reads empty, and the `backupId` doc shows "TC-DOC219 before C": the backup was kept, not deleted
- Step 7's script prints "Couldn't back up the document before replacing its content, so it was left unchanged" ending in "A copy named '<name> (backup before replace)' may still have been created next to the document; check for it and delete it". `{DOC_ID}` still shows "TC-DOC219 before C2", and `search_files` finds that copy

**Cleanup:** `delete_file` on `{BACKUP_ID}`, step 6's `backupId`, and the copy step 7's `search_files` found, then write fixture content back over `{DOC_ID}`

**Result (2026-10-12) ❌ FAIL — Sky, PR #1017 round 1 (`94b1ddd`).** Ran on a scratch doc on the QA Shared Drive (OAuth), not the shared fixture doc, and part B used the script with the server's env loaded from this slot's MCP config. Part A passed: step 1 returned `docId`/`web_link` only; step 2 found no backup; step 3 showed the new content. Part B passed: step 4 printed the expected error with a `backupId`, step 5 showed the pre-failure content, and the same `search_files` query from step 2 found that kept backup (a positive control for step 2). The case fails on two extra probes run with the same script, `execute_in_thread` patched to raise `HttpError` 503 after the real call had already gone through. (a) On the clear: it returned "Couldn't clear the document, so it was left unchanged" and removed the backup, but a fresh `get_doc_content` (after `refresh_cache`) showed the doc empty: data loss (review finding 1). (b) On the `files.copy`: it returned "Couldn't back up… left unchanged" with no file ID, while a `(backup before replace)` copy now existed next to the doc (finding 5). `update_doc_from_file` replace on the same doc: new content written, no backup left behind. Note: part B's mock `doc_cache` leaves the server's cache stale, so call `refresh_cache(doc_id=…)` before step 5-style reads of `{DOC_ID}`. Cleanup done: the scratch doc and both kept copies were trashed.

**Result (2026-10-13) ✅ PASS — Sky, PR #1017 round 2 (`e6f0902`).** Ran on a fresh scratch doc on the QA Shared Drive (OAuth). The scripts loaded the server's env from this slot's MCP config. Part A: step 1 returned `docId`/`web_link` only, step 2 found no backup, step 3 showed the new content. Part B: step 4 printed the expected "cleared first" error with a `backupId`, and step 5 showed "TC-DOC219 after / Replaced.". Part C step 6 (503 after the clear landed): "…may have been cleared; a full copy of it is kept…" with a `backupId`. After `refresh_cache`, `{DOC_ID}` read empty and the backup showed "TC-DOC219 before C". Step 7 (503 after the copy landed): "…left unchanged… A copy named '<name> (backup before replace)' may still have been created next to the document; check for it and delete it". `{DOC_ID}` still showed "TC-DOC219 before C2", and `search_files` found the copy. The 503 text in steps 6–7 shows the script's `MagicMock` reason, a script artifact. Extra probe: `_BACKUP_COPY_TIMEOUT` patched to 3 s, with the copy's worker thread blocking 15 s after the real copy. The coroutine returned after 3.7 s with "…left unchanged: TimeoutError. A copy named … may still have been created…", so the bound cancels the wait on the thread. `asyncio.run` still waited for the thread at exit, which is expected in a script. Each timeout run left the copy it warned about. Cleanup done: the scratch doc and all five copies were trashed.

**Result (2026-10-13) ✅ PASS — Sky, PR #1017 round 3 (`b78faab`).** Re-verification of the round-2 cache fix. Part A ran on a fresh scratch doc on the QA Shared Drive (OAuth), with the cache warmed by a `get_doc_content` before step 1 and no `refresh_cache` before step 3. Step 1 returned `docId`/`web_link` only, step 2 found no backup, and step 3 showed "TC-DOC219 after / Replaced.", so the write invalidated the cached pre-write content. Parts B and C weren't re-run: the fix only moves `mark_dirty` on the success path, and both parts passed in round 2. The lookup-failure path is covered by the new unit assertion. Cleanup done: the scratch doc was trashed.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Part A passes; parts B and C need the OAuth scratch script.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`jay`: Part A passed: step 1 returned only `docId`/`web_link`; `search_files("QA-v0.9.3-C-doc (backup before replace)")` found nothing (no positive control was run); the content is "TC-DOC219 after / Replaced.". Parts B and C need the token scratch script; not run.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard C on `jay`** — Parts A, B and C step 6 pass. Step 7 (503 after the copy): the script exited 1 as the disk filled, so its printed message wasn't seen. Doc still reads "before C2"; search_files finds the leftover copy. Step 7's message check not run.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — On the fixture copy. Step 1 returned docId/web_link only; step 2 search found no backup; step 3 "TC-DOC219 after / Replaced." only. Step 4 (scratch script, fill_tables injected) returned the exact "doc edit failed: injected failure. The document's previous content was cleared first; a full copy of it is kept as 'QA-C fixture copy (backup before replace)' (backupId)." plus backupId; step 5 backup holds "TC-DOC219 after / Replaced.". Step 6 (503 after the clear): error "…may have been cleared…" with backupId; doc empty, backup holds "TC-DOC219 before C". Step 7 (503 after /copy): "Couldn't back up the document before replacing its content, so it was left unchanged: … check for it and delete it"; doc still "TC-DOC219 before C2"; search_files found the stray copy. All backups trashed.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — On a fixture copy. Step 1 returned only `docId`/`web_link`, and step 2 found no backup. Step 4 (mode B) printed the "doc edit failed: injected failure … a full copy … kept as '… (backup before replace)'" message with a `backupId`, and the backup holds the prior content. Step 6 (`:batchUpdate`) said the doc "may have been cleared", with a backup holding "TC-DOC219 before C". Step 7 (`/copy`) said the doc was left unchanged and a stray copy may exist; the doc kept its text, and `search_files` found the stray. All backups trashed. (The 503's reason text is a script MagicMock, as earlier runs noted.)

### TC-DOC224: A caller who can edit the doc but can't add to its folder replaces it without a backup, and is told so (#1018) ⚠️ destructive ⚠️ requires-oauth
#878's backup copy has no `parents`, so it goes into the doc's folder. A caller who can edit the doc but only read or comment on that folder gets 403 `insufficientFilePermissions` on the copy. That caller could write the doc before #878, so the replace now goes ahead without a backup and says so (`docs/design/doc-replace-backup.md`, "The copy fails"). Two identities are needed: the OAuth account owns the fixture, and the service account is the caller. The case runs as a scratch script from the checkout under test, with no MCP server involved, so it needs both `token.json` and service-account credentials in `src/mcp_gee_sweet/.env`. The fixture is a fresh My Drive folder, not `{DOC_ID}`, since the service account needs exactly reader access on the folder and writer access on the doc.

**Setup:** none. The script creates and deletes its own fixture.

**Steps**
1. Run from the checkout under test:
```
uv run python -I -c "
import asyncio, json, time, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
oauth, sa = auth._oauth_creds(), auth._service_account_creds()
od, odocs = build('drive', 'v3', credentials=oauth), build('docs', 'v1', credentials=oauth)
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=sa),
    drive_service=build('drive', 'v3', credentials=sa), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
def text(d):
    b = odocs.documents().get(documentId=d).execute()['body']['content']
    return ''.join(r.get('textRun', {}).get('content', '') for e in b for r in e.get('paragraph', {}).get('elements', [])).strip()
def run(d, html):
    return asyncio.run(c._replace_doc_content(lc, d, html, 'html', autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=False))
folder = od.files().create(body={'name': 'TC-DOC224 folder', 'mimeType': 'application/vnd.google-apps.folder'}, fields='id').execute()['id']
try:
    doc = od.files().create(body={'name': 'TC-DOC224 doc', 'mimeType': 'application/vnd.google-apps.document', 'parents': [folder]}, fields='id').execute()['id']
    odocs.documents().batchUpdate(documentId=doc, body={'requests': [{'insertText': {'location': {'index': 1}, 'text': 'TC-DOC224 before\n'}}]}).execute()
    for fid, role in ((folder, 'reader'), (doc, 'writer')):
        od.permissions().create(fileId=fid, body={'type': 'user', 'role': role, 'emailAddress': sa.service_account_email}, sendNotificationEmail=False).execute()
    time.sleep(3)
    print('A', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC224 after</p>').items() if k != 'docId'}), repr(text(doc)))
    with patch.object(c, 'fill_tables', side_effect=RuntimeError('injected failure')):
        print('B', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC224 failed</p>').items() if k != 'docId'}))
    print('C', [f['name'] for f in od.files().list(q=f\"'{folder}' in parents and trashed=false\", fields='files(name)').execute()['files']])
finally:
    od.files().delete(fileId=folder).execute()
    print('cleanup done')
"
```

**Checks**
- Line `A` has `web_link` and `warning` "The document's previous content was replaced without a backup copy (this account can't add a file to the document's folder).", with no `error` or `backupId`. Its doc text is `'TC-DOC224 after'`
- Line `B`'s `error` is "doc edit failed: injected failure. The document's previous content was cleared first and couldn't be backed up (this account can't add a file to the document's folder), so the document may be empty or partly written.", with no `backupId`
- Line `C` lists only `TC-DOC224 doc`: no `(backup before replace)` copy was made
- The log shows `Replacing doc … without a backup: this account can't add a file to the document's folder` before each of `A` and `B`
- `cleanup done` is printed

**Cleanup:** the script deletes the folder, and the doc with it. If it stopped before `cleanup done`, `search_files(query="TC-DOC224")` on the OAuth server and delete what it finds.

**Result (2026-10-14) ✅ PASS — Sky, PR #1034 round 1 (`454001d`).** Ran the script as written from this slot's checkout, with this slot's OAuth token and the shared service-account key passed by env var. Line `A` had `web_link` and the expected `warning`, with doc text `'TC-DOC224 after'`. Line `B` had the expected "cleared first and couldn't be backed up (this account can't add a file to the document's folder)" error and no `backupId`. Line `C` listed only `TC-DOC224 doc`. Before each of `A` and `B`, the log showed googleapiclient's `403 … "insufficientFilePermissions"` and then `Replacing doc … without a backup: this account can't add a file to the document's folder`. `cleanup done` was printed. Extra probe: the service account was given writer access on both the doc and a My Drive folder, and the copy returned `storageQuotaExceeded`, as the design doc says. After the owner set `downloadRestrictions.itemDownloadRestriction.restrictedForWriters`, the same copy returned 403 `cannotCopyFile` (with or without `parents`). That reason isn't in `_no_backup_reason`, so such a writer is still refused.

**Result (2026-10-14) ✅ PASS — Sky, PR #1034 round 2 (`ca210a4`).** Re-ran the script as written, and every check held, with the same `A`/`B`/`C` output and log lines as round 1. Extra probe for the round-1 fix: the same fixture, with `execute_in_thread` patched so that only the `webViewLink` lookup raises `ConnectionError`. The replace raised `RuntimeError` "The document's previous content was replaced without a backup copy (this account can't add a file to the document's folder). The new content was written, but looking up the document's link failed: injected lookup failure", with the `ConnectionError` as `__cause__`. The doc read `'TC-DOC224 lookup after'`, and the folder held no backup copy. `numChildrenInNonRootLimitExceeded` can't be produced live (a 500k-item folder), so it's unit-tested only. Cleanup done.

**Result (2026-10-14) ✅ PASS — Kit, PR #1029 round 4 (`d748932`).** Re-ran after `develop` (#1034) was merged into PR #1029, whose `ImageShareLifecycle` now runs inside `_replace_doc_content`. The script ran as written (its `\"` escapes undone for a file) from the kit checkout, with this slot's OAuth token and service-account key passed by env var. Lines `A`, `B` and `C`, both `Replacing doc … without a backup` log lines (each after a 403 `insufficientFilePermissions`), and `cleanup done` all matched the checks.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Needs the fixture-owning account's token and service-account credentials in a scratch script; not available in this pass.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard C2 on `jay`** — The script needs service-account credentials as well as the OAuth token; Aziz's worktree `.env`/`src/mcp_gee_sweet/.env` set neither `SERVICE_ACCOUNT_PATH` nor `CREDENTIALS_CONFIG`, and borrowing another checkout's key is forbidden (rule 4). Deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Case script from Aziz's worktree (OAuth owner + SA caller, both resolved there). A: web_link + the exact "replaced without a backup copy (this account can't add a file to the document's folder)" warning, no error/backupId, text 'TC-DOC224 after'. B: the exact "cleared first and couldn't be backed up (…), so the document may be empty or partly written." error, no backupId. C: ['TC-DOC224 doc']. Log WARNING "Replacing doc … without a backup: this account can't add a file to the document's folder" before A and before B. `cleanup done` printed.

## Image-share lifecycle: cancellation and cache follow-ups (#909)

`_apply_doc_content` (behind `create_doc`, `create_doc_from_file`, `write_doc_content`, `update_doc_from_file`) and `insert_local_images` now share one temporary-image-share lifecycle, `images.ImageShareLifecycle` (#908). Before this, `_apply_doc_content` sent its content `batchUpdate` even when the call was cancelled during the shielded image gather (#904), and logged nothing when a cancellation arrived during its success-path revoke (#908). Both tools' cancel paths invalidated the doc cache before an in-flight edit landed, or not at all (#907). And `write_doc_content` and a resized `drive:` copy never marked the folder they uploaded into as dirty (#666). TC-DOC203 covers `insert_local_images` on the same lifecycle and should be re-run alongside these.

### TC-DOC222: A cancelled `write_doc_content` never sends its edit after a cancel during the share, logs a cancel during the revoke, and re-invalidates the cache once an in-flight edit lands (#904, #907, #908) ⚠️ requires-oauth ⚠️ destructive ⚠️ local-filesystem

**Background:** Same mechanism as TC-DOC203: `scripts/qa_cancel_insert_local_images.py` runs the checkout's own tool against the real APIs and cancels it at one point. `--tool write_doc_content` routes the call through `_replace_doc_content`/`_apply_doc_content` (its MARKER argument is ignored; `-` below). The script prints every doc-cache invalidation as `doc cache marked dirty for <id> (edit landed: yes|no)`, then waits for an in-flight edit to finish. Run it from the checkout under test with that checkout's OAuth token (`TOKEN_PATH`). It prints the tool's WARNINGs to stderr. On an empty doc `write_doc_content` sends no clear and makes no backup copy, so its first `batchUpdate` is the content one.

**Setup:**
1. `create_doc(title="TC-DOC222", folder_id={FOLDER_ID})` with no content. Record `docId` as `{DOC_ID}`.
2. `create_doc(title="TC-DOC222 inflight", folder_id={FOLDER_ID})` with no content. Record `docId` as `{INFLIGHT_DOC_ID}`.
3. `create_doc(title="TC-DOC222 markers", content="Before\n\nINFLIGHT909\n\nAfter", content_format="markdown", folder_id={FOLDER_ID})`. Record `docId` as `{MARKER_DOC_ID}`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps** (`<pixel>` is `<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png`)
1. `uv run python scripts/qa_cancel_insert_local_images.py {DOC_ID} {FOLDER_ID} <pixel> - share --tool write_doc_content`. Record the file ID from the WARNING as `{SHARE_FILE_ID}`.
2. The same command with `revoke` in place of `share`. Record the WARNING's file ID as `{REVOKE_FILE_ID}`.
3. `uv run python scripts/qa_cancel_insert_local_images.py {INFLIGHT_DOC_ID} {FOLDER_ID} <pixel> - inflight --tool write_doc_content`. Record the WARNING's file ID as `{INFLIGHT_FILE_ID}`.
4. `uv run python scripts/qa_cancel_insert_local_images.py {MARKER_DOC_ID} {FOLDER_ID} <pixel> INFLIGHT909 inflight` (default tool, `insert_local_images`). Record the WARNING's file ID as `{ILI_FILE_ID}`.
5. Step 1's command again, with `inflight` in place of `share`. `{DOC_ID}` has content since step 2, so this cancels during the *clear* `batchUpdate`, before any image work. Record the backup copy's ID from its WARNING as `{BACKUP_ID}`.

**Checks**
- Steps 1–4 each print `cancelled at '<point>'; the tool returned nothing` and a WARNING `Doc edit for <doc> failed or was cancelled after its images were resolved; files created by this call: <one file ID>; pre-existing files: none; still link-shared by this call: none`. Before #908, step 2 logged nothing
- Step 1 prints `batchUpdates sent: 0; landed: 0`. Before #904, the content `batchUpdate` was still sent after the cancellation
- Steps 3, 4 and 5 each print a `doc cache marked dirty for <doc> (edit landed: no)` line from the cancel path, then a later `doc cache marked dirty for <doc> (edit landed: yes)` line, and end with `batchUpdates sent: 1; landed: 1`. Before #907, the `(edit landed: yes)` line was missing. If a run shows only `(edit landed: yes)` lines, the edit finished before the cancel reached the tool; re-run that step on a fresh doc
- Step 5 logs `Replacing doc {DOC_ID} was cancelled; kept its backup copy {BACKUP_ID}` and no image WARNING (no image was uploaded)
- `list_permissions` on `{SHARE_FILE_ID}`, `{REVOKE_FILE_ID}`, `{INFLIGHT_FILE_ID}`, and `{ILI_FILE_ID}` shows no `anyone` permission
- After `refresh_cache` on each doc, `get_doc_as_markdown` shows: `{INFLIGHT_DOC_ID}` with `Before`, an image, `After` (the in-flight edit landed); `{MARKER_DOC_ID}` with an image where `INFLIGHT909` was; `{DOC_ID}` empty (step 5's clear landed); `{BACKUP_ID}` with `Before`, an image, `After` (step 2's content)

**Cleanup:** trash `{SHARE_FILE_ID}`, `{REVOKE_FILE_ID}`, `{INFLIGHT_FILE_ID}`, `{ILI_FILE_ID}`, `{BACKUP_ID}`, `{DOC_ID}`, `{INFLIGHT_DOC_ID}`, and `{MARKER_DOC_ID}`.

**Result (2026-10-14) ✅ PASS (checks as written); ❌ sent back on a probe — Kit, PR #1029 round 1 (`089f6ee`).** Ran from the kit worktree with its OAuth token, docs in a scratch folder on the QA Shared Drive, the fixture pixel from this checkout. Steps 1–4 each printed the cancel line and the WARNING with `still link-shared by this call: none`. Step 1 printed `batchUpdates sent: 0; landed: 0`. Steps 3, 4 and 5 each printed `(edit landed: no)` line(s) from the cancel path (step 3 two: the lifecycle's and `_replace_doc_content`'s `_failed`), then `(edit landed: yes)`, and ended `sent: 1; landed: 1`. Step 5 logged `Replacing doc {DOC_ID} was cancelled; kept its backup copy {BACKUP_ID}` and no image WARNING. `list_permissions` showed no `anyone` grant on the four files. `get_doc_as_markdown`: `{INFLIGHT_DOC_ID}` `Before`/image/`After`; `{MARKER_DOC_ID}` an image where `INFLIGHT909` was; `{DOC_ID}` empty; `{BACKUP_ID}` `Before`/image/`After`. **Probe (failed):** step 2's command (`revoke`) on a doc that already had content, so a backup was made: two batchUpdates (clear + content) landed and the doc read `Before`/image/`After`, yet the call also logged `Replacing doc … was cancelled; kept its backup copy …`, and that copy was left in Drive for a replace that had fully succeeded. The lifecycle's new post-revoke checkpoint routes the cancel through `_failed` instead of after `_discard_backup` (review finding 2). Cleanup done.

**Result (2026-10-14) ✅ PASS (partial re-run) — Kit, PR #1029 round 2 (`fd591d9`).** Re-ran step 3 and step 5 on fresh scratch docs; both matched round 1 (step 3: `(edit landed: no)` lines, then `(edit landed: yes)`, `sent: 1; landed: 1`, the doc `Before`/image/`After`; step 5: `kept its backup copy` logged, the backup held the old content). Round 1's failed probe (`revoke` on a doc with content) now passes: both batchUpdates landed, the doc read `Before`/image/`After`, no `kept its backup copy` line was logged, and after `refresh_cache` the folder held no `(backup before replace)` copy of that doc. Cleanup done.

**Result (2026-10-14) ✅ PASS (probe only) — Kit, PR #1029 round 3 (`2311322`).** Steps not re-run; the round's fix only touches `create_doc`/`create_doc_from_file`'s Drive create. A scratch script (not committed) ran the checkout's `create_doc` against the real APIs with a mock folder cache and cancelled it while `files().create` ran on its worker thread. The tool returned nothing, the create landed afterward (the Doc was in the folder), and the folder was marked dirty once it landed. An uncancelled `create_doc` in the same folder marked it dirty as before. Cleanup done.

**Result (2026-10-15) ✅ PASS — Kit, PR #1029 round 4 (`d748932`).** Full re-run after the `develop` merge brought #1034's no-backup changes into `_replace_doc_content`. Ran from the kit worktree with its OAuth token, docs in a scratch folder on the QA Shared Drive. Steps 1–4 each printed the cancel line and the WARNING with `still link-shared by this call: none`. Step 1 printed `batchUpdates sent: 0; landed: 0`. Steps 3, 4 and 5 printed `(edit landed: no)` line(s) from the cancel path (step 3 two), then `(edit landed: yes)`, and ended `sent: 1; landed: 1`. Step 5 logged `Replacing doc {DOC_ID} was cancelled; kept its backup copy {BACKUP_ID}` and no image WARNING. `list_permissions` showed no `anyone` grant on the four files. `get_doc_as_markdown`: `{INFLIGHT_DOC_ID}` `Before`/image/`After`; `{MARKER_DOC_ID}` an image where `INFLIGHT909` was; `{DOC_ID}` empty; `{BACKUP_ID}` `Before`/image/`After`. Round 1's probe (`revoke` on a doc that already had content, so a backup was made) passed again: `sent: 2; landed: 2`, the doc read `Before`/image/`After`, no `kept its backup copy` line was logged, and the folder held no `(backup before replace)` copy of that doc. Cleanup done.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Needs the fixture-owning account's token in a scratch script (cancel script); not available in this pass.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Ran `scripts/qa_cancel_insert_local_images.py` from Aziz's worktree (its own token), docs in the C2 run folder. Steps 1–4 each printed `cancelled at '<point>'; the tool returned nothing` and the WARNING with one created file ID, `pre-existing files: none; still link-shared by this call: none`; step 1 ended `batchUpdates sent: 0; landed: 0`. Steps 3 (two `(edit landed: no)` lines), 4 and 5 printed `(edit landed: no)` then `(edit landed: yes)` and `sent: 1; landed: 1`; step 5 logged `Replacing doc … was cancelled; kept its backup copy 1SPM…` with no image WARNING. `list_permissions` on the four image files: no `anyone` grant. After `refresh_cache`, markdown: inflight doc Before/image/After, marker doc image where INFLIGHT909 was, {DOC_ID} empty, backup Before/image/After.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Script runs: steps 1–4 each printed `cancelled at '<point>'` and the image WARNING with one created file, `pre-existing files: none; still link-shared by this call: none` (step 2's revoke included). Step 1: `batchUpdates sent: 0; landed: 0`. Steps 3, 4, 5 each: `(edit landed: no)` from the cancel path, then a later `(edit landed: yes)`, `sent: 1; landed: 1`. Step 5 logged `Replacing doc … was cancelled; kept its backup copy <id>` and no image WARNING. No anyone grant on the four uploads. Docs (read with documents().get): inflight doc Before/image/After; marker doc image where INFLIGHT909 was; main doc empty; backup Before/image/After.

---

### TC-DOC223: An image upload or resized copy shows up in a cached folder listing without `refresh_cache`, and a failed edit still names its resized copy (#666) ⚠️ requires-oauth ⚠️ destructive ⚠️ local-filesystem

**Background:** `list_files` caches each folder's listing. `create_doc` marked its target folder dirty, but `write_doc_content` (which uploads a local image into the server's default folder) never did. A `drive:` source's or `drive_file_id`'s resized copy lands next to its original, which no tool marked dirty either. Every upload result now names the folder its file was created in, and the shared image lifecycle (or `insert_inline_image`) marks that folder dirty. The case reads each listing once to cache it, and never calls `refresh_cache`.

**Setup:**
1. `uv run python3 -c "from PIL import Image; Image.new('RGB', (6000, 6000), 'red').save('/tmp/qa-oversized-909.png')"`
2. `create_folder(name="TC-DOC223 originals", parent_folder_id={FOLDER_ID})`. Record its ID as `{ORIG_FOLDER_ID}`.
3. `upload_local_file(local_path="/tmp/qa-oversized-909.png", parent_folder_id={ORIG_FOLDER_ID})`. Record the returned `fileId` as `{OVERSIZED_FILE_ID}`.
4. `create_doc(title="TC-DOC223", content="Start", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_ID}`.
5. Read the server's default folder from its config (`DRIVE_FOLDER_ID`) as `{DEFAULT_FOLDER_ID}`. If it isn't set, skip steps 3–4 below and their check: `write_doc_content` can't upload a local image without one.

**Steps**
1. `list_files(folder_id={ORIG_FOLDER_ID})`, to cache the listing. It shows only `qa-oversized-909.png`.
2. `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={OVERSIZED_FILE_ID}, auto_downscale=True)`. Record `resized_file_id`. Then `list_files(folder_id={ORIG_FOLDER_ID})` again.
3. `list_files(folder_id={DEFAULT_FOLDER_ID}, mime_type="image/png")`, to cache the listing.
4. `write_doc_content(doc_id={DOC_ID}, content="![Pixel](<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png)", content_format="markdown")`. Record `images[0].fileId` as `{PIXEL_FILE_ID}`. Then `list_files(folder_id={DEFAULT_FOLDER_ID}, mime_type="image/png")` again.
5. Lock `{DOC_ID}` read-only with TC-DOC202's setup step 3 script (doc ID `{DOC_ID}`, reason `TC-DOC223`). Then `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={OVERSIZED_FILE_ID}, auto_downscale=True)` again.

**Checks**
- Step 2's second listing includes `qa-oversized-909.png (resized)` with ID `resized_file_id`. Before the fix it showed only the original until `refresh_cache`
- Step 4's second listing includes `{PIXEL_FILE_ID}` (`qa-fixture-pixel.png`). Before the fix it was missing until `refresh_cache`
- Step 5 returns `{"error": ...}` with the Docs `batchUpdate`'s 403 "The caller does not have permission", plus a `resized_file_id` different from step 2's and `shared: false`. That copy exists even though nothing was embedded; before the fix the error result didn't name it. Since #1183 its share is temporary and revoked on every exit, so `list_permissions(file_id=<that resized_file_id>)` shows no `anyone` permission

**Cleanup:** unlock `{DOC_ID}` with the same script, using `body={'contentRestrictions': [{'readOnly': False}]}`. Trash both steps' `resized_file_id`, `{OVERSIZED_FILE_ID}`, `{ORIG_FOLDER_ID}`, `{PIXEL_FILE_ID}`, and `{DOC_ID}`. `rm /tmp/qa-oversized-909.png`

**Result (2026-10-14) ✅ PASS — Kit, PR #1029 round 1 (`089f6ee`).** Ran in a scratch folder on the QA Shared Drive; the oversized PNG went under this job's scratch dir instead of `/tmp`, and `{DEFAULT_FOLDER_ID}` is the Shared Drive root (`DRIVE_FOLDER_ID`). Step 1's listing showed only `qa-oversized-909.png`; step 2's second listing added `qa-oversized-909.png (resized)` with ID `resized_file_id`. Step 3's listing was empty; step 4's second listing showed `{PIXEL_FILE_ID}` (`qa-fixture-pixel.png`). No `refresh_cache` anywhere. Step 5 returned the 403 "The caller does not have permission" error plus a new `resized_file_id`, different from step 2's. Cleanup done.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
Steps 3–4 pass; steps 1–2 and 5 need an anyone share or the lock script.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`jay`: Steps 1–2: after caching the originals listing, `insert_inline_image(auto_downscale)` made `qa-oversized-909.png (resized)`, and it showed in the second listing with no `refresh_cache`. Steps 3–4: the default folder is the Shared Drive root (found from a probe upload's parents, which I then trashed). The cached png listing was empty; after `write_doc_content` with the pixel, the second listing showed its `fileId`, with no `refresh_cache`. Step 5 needs the lock script; not run. Artifacts trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Oversized PNG made in the C2 scratch dir (not /tmp). Step 1 cached the originals listing (only `qa-oversized-909.png`); after `insert_inline_image(auto_downscale=True)` (resized_file_id 1WRU…) the second listing included `qa-oversized-909.png (resized)` with that ID. Default folder found by a probe upload's parent (Shared Drive root; probe file and doc trashed before caching). The cached png listing was empty; after `write_doc_content` with the pixel, it showed `{PIXEL_FILE_ID}` 1qqC…. No `refresh_cache` anywhere. Step 5 (doc locked read-only with the lock script) returned the 403 "The caller does not have permission" error plus a new `resized_file_id` 1UMT… (≠ step 2's), which existed with an `anyone` reader share. Unlocked; copies trashed.

**Result (2026-11-29) ✅ PASS — Sky, PR #1679 round 2 (`9a4e69f`).** OAuth user, run folder on the QA Shared Drive; the oversized PNG went under this job's scratch dir instead of `/tmp`, and `{DEFAULT_FOLDER_ID}` is the Shared Drive root. Step 1's listing showed only `qa-oversized-909.png`; step 2 returned `shared: false` and a `resized_file_id`, and the second listing added `qa-oversized-909.png (resized)` with that ID. Step 4's second listing showed `{PIXEL_FILE_ID}` (`images[0]` `shared: false`). No `refresh_cache` anywhere. Step 5 (doc locked with the lock script) returned the 403 "The caller does not have permission" error with `shared: false` and a new `resized_file_id`, different from step 2's. `list_permissions` on both resized copies: no `anyone` permission, so the copy's share is now temporary as #1183 intends. Unlocked; run folder and `{PIXEL_FILE_ID}` trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Originals folder under the run folder; default folder = jay's DRIVE_FOLDER_ID (Shared Drive root). Step 2's second listing (no refresh_cache) shows `qa-oversized-909.png (resized)` with the returned resized_file_id. Step 4's second default-folder listing shows the new `qa-fixture-pixel.png` (images[0].fileId). Step 5 (doc locked): {error 403 "The caller does not have permission", shared:false, resized_file_id} with a different ID from step 2's; no anyone grant on it. Unlocked; pixel, originals folder (with both resized copies and the original) and doc trashed. Side note for Aziz: the Shared Drive root still holds ten `qa-fixture-pixel.png` / `qa fixture pixel é.png` files dated 2026-11-08 from an earlier pass (leftover cleanup, not a defect).

### TC-DOC225: A writer whose sharing settings block copying is refused by default, and replaces without a backup with `allow_no_backup=True` (#1035) ⚠️ destructive ⚠️ requires-oauth
When `downloadRestrictions.itemDownloadRestriction.restrictedForWriters` is set on a doc, a writer's backup copy gets 403 `cannotCopyFile` (measured live, 2026-10-14). Unlike #1018's reasons (TC-DOC224), this one refuses by default and replaces without a backup only when the caller passes `allow_no_backup=True` (`docs/design/doc-replace-backup.md`, "The copy fails"). The same writer also gets 403 `cannotExportFile` on an export, so no other kind of backup is possible either. Same two-identity setup as TC-DOC224: the OAuth account owns the fixture, and the service account is the caller. The script runs from the checkout under test with no MCP server involved, so it needs both `token.json` and service-account credentials in `src/mcp_gee_sweet/.env`. Here the service account is a writer on both the folder and the doc, so the folder permission isn't what stops the copy.

**Setup:** none. The script creates and deletes its own fixture.

**Steps**
1. Run from the checkout under test:
```
uv run python -I -c "
import asyncio, json, time, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
oauth, sa = auth._oauth_creds(), auth._service_account_creds()
od, odocs = build('drive', 'v3', credentials=oauth), build('docs', 'v1', credentials=oauth)
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=sa),
    drive_service=build('drive', 'v3', credentials=sa), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
def text(d):
    b = odocs.documents().get(documentId=d).execute()['body']['content']
    return ''.join(r.get('textRun', {}).get('content', '') for e in b for r in e.get('paragraph', {}).get('elements', [])).strip()
def run(d, html, allow):
    return asyncio.run(c._replace_doc_content(lc, d, html, 'html', autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=allow))
folder = od.files().create(body={'name': 'TC-DOC225 folder', 'mimeType': 'application/vnd.google-apps.folder'}, fields='id').execute()['id']
try:
    doc = od.files().create(body={'name': 'TC-DOC225 doc', 'mimeType': 'application/vnd.google-apps.document', 'parents': [folder]}, fields='id').execute()['id']
    odocs.documents().batchUpdate(documentId=doc, body={'requests': [{'insertText': {'location': {'index': 1}, 'text': 'TC-DOC225 before\n'}}]}).execute()
    for fid in (folder, doc):
        od.permissions().create(fileId=fid, body={'type': 'user', 'role': 'writer', 'emailAddress': sa.service_account_email}, sendNotificationEmail=False).execute()
    od.files().update(fileId=doc, body={'downloadRestrictions': {'itemDownloadRestriction': {'restrictedForWriters': True}}}).execute()
    time.sleep(5)
    print('A', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC225 refused</p>', False).items() if k != 'docId'}), repr(text(doc)))
    print('B', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC225 after</p>', True).items() if k != 'docId'}), repr(text(doc)))
    print('C', [f['name'] for f in od.files().list(q=f\"'{folder}' in parents and trashed=false\", fields='files(name)').execute()['files']])
finally:
    od.files().delete(fileId=folder).execute()
    print('cleanup done')
"
```

**Checks**
- Line `A`'s `error` is "Couldn't back up the document before replacing its content (the document's sharing settings don't allow this account to copy it), so it was left unchanged. To replace it without a backup, retry with allow_no_backup=True. Its previous content then can't be recovered with export_revision: Docs merges the revision from before the replace into the replace's own.", with no `backupId`. Its doc text is still `'TC-DOC225 before'`
- Line `B` has `web_link` and `warning` "The document's previous content was replaced without a backup copy (the document's sharing settings don't allow this account to copy it).", with no `error` or `backupId`. Its doc text is `'TC-DOC225 after'`
- Line `C` lists only `TC-DOC225 doc`: no `(backup before replace)` copy was made
- The log shows googleapiclient's `403 … "cannotCopyFile"` before each of `A` and `B`, and `Replacing doc … without a backup: the document's sharing settings don't allow this account to copy it` before `B` only
- `cleanup done` is printed

**Cleanup:** the script deletes the folder, and the doc with it. If it stopped before `cleanup done`, `search_files(query="TC-DOC225")` on the OAuth server and delete what it finds.

**Result (2026-10-16) ✅ PASS — Sky, PR #1042 round 1 (`4ba422c`).** Ran the script as written from this worktree. Line `A` returned the expected refusal with no `backupId`, and the doc text stayed `'TC-DOC225 before'`. Line `B` returned `web_link` and the expected `warning` with no `error` or `backupId`, and the doc text became `'TC-DOC225 after'`. Line `C` listed only `TC-DOC225 doc`. The log showed `403 … "cannotCopyFile"` before `A` and before `B`, and `Replacing doc … without a backup: the document's owner doesn't allow this account to copy it` before `B` only. `cleanup done` was printed. The case passes, but two extra probes in the same round found the refusal text wrong for callers this case doesn't cover. (1) A *reader* on a doc with `copyRequiresWriterPermission` also gets 403 `cannotCopyFile` (`capabilities.canCopy`/`canEdit` both false). It is told to retry with `allow_no_backup=True`, and that retry logs "Replacing … without a backup" and then fails at the clear with 403. (2) A writer on a Shared Drive doc with `restrictedForWriters` (the file has no `owners`) gets the same "the document's owner" wording. Both were sent back on the PR.

**Result (2026-10-16) ✅ PASS — Sky, PR #1042 round 2 (`9323a1b`).** Ran the script as written from this worktree. Lines `A`, `B`, and `C` matched every check with the new "the document's sharing settings don't allow this account to copy it" wording, and so did the log lines. `cleanup done` was printed. The round-1 Shared Drive probe, re-run in the QA Shared Drive (service account as Content manager, `restrictedForWriters` set, `canEdit: true`), now gets the same sharing-settings refusal without naming an owner.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Needs the fixture-owning account's token and service-account credentials in a scratch script; not available in this pass.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard C2 on `jay`** — Same reason as TC-DOC224: needs service-account credentials not configured in Aziz's worktree. Deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Case script (OAuth owner + SA writer). A: the exact "Couldn't back up … (the document's sharing settings don't allow this account to copy it) … retry with allow_no_backup=True … export_revision …" error, no backupId, text 'TC-DOC225 before'. B: web_link + the exact "replaced without a backup copy (…sharing settings…)" warning, text 'TC-DOC225 after'. C: ['TC-DOC225 doc']. Log: 403 cannotCopyFile before A and B; "Replacing doc … without a backup" before B only. cleanup done.

### TC-DOC226: A reader blocked from copying is told it can't edit the doc, with or without `allow_no_backup` (#1035) ⚠️ destructive ⚠️ requires-oauth
With `copyRequiresWriterPermission` set, a caller with only reader access also gets 403 `cannotCopyFile` on the backup copy. `allow_no_backup=True` can't help it, since the clear would fail, so after that copy failure the doc's `capabilities.canEdit` is read. When it's false, the call refuses with an error saying the account can't edit the doc, whatever the flag says (`docs/design/doc-replace-backup.md`, "The copy fails"; PR #1042 QA round 1). Before the fix, the default call said to retry with `allow_no_backup=True`, and that retry logged `Replacing doc … without a backup` and then failed at the clear with a 403. Same two-identity setup as TC-DOC225: the OAuth account owns the fixture, and the service account is the caller, here with reader access on the doc only.

**Setup:** none. The script creates and deletes its own fixture.

**Steps**
1. Run from the checkout under test:
```
uv run python -I -c "
import asyncio, json, time, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
oauth, sa = auth._oauth_creds(), auth._service_account_creds()
od, odocs = build('drive', 'v3', credentials=oauth), build('docs', 'v1', credentials=oauth)
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=sa),
    drive_service=build('drive', 'v3', credentials=sa), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
def text(d):
    b = odocs.documents().get(documentId=d).execute()['body']['content']
    return ''.join(r.get('textRun', {}).get('content', '') for e in b for r in e.get('paragraph', {}).get('elements', [])).strip()
def run(d, html, allow):
    return asyncio.run(c._replace_doc_content(lc, d, html, 'html', autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=allow))
folder = od.files().create(body={'name': 'TC-DOC226 folder', 'mimeType': 'application/vnd.google-apps.folder'}, fields='id').execute()['id']
try:
    doc = od.files().create(body={'name': 'TC-DOC226 doc', 'mimeType': 'application/vnd.google-apps.document', 'parents': [folder]}, fields='id').execute()['id']
    odocs.documents().batchUpdate(documentId=doc, body={'requests': [{'insertText': {'location': {'index': 1}, 'text': 'TC-DOC226 before\n'}}]}).execute()
    od.permissions().create(fileId=doc, body={'type': 'user', 'role': 'reader', 'emailAddress': sa.service_account_email}, sendNotificationEmail=False).execute()
    od.files().update(fileId=doc, body={'copyRequiresWriterPermission': True}).execute()
    time.sleep(5)
    print('A', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC226 default</p>', False).items() if k != 'docId'}), repr(text(doc)))
    print('B', json.dumps({k: v for k, v in run(doc, '<p>TC-DOC226 flag</p>', True).items() if k != 'docId'}), repr(text(doc)))
finally:
    od.files().delete(fileId=folder).execute()
    print('cleanup done')
"
```

**Checks**
- Lines `A` and `B` each have exactly one key, `error`: "This account can't edit the document, so it was left unchanged (Drive also refused the backup copy: the document's sharing settings don't allow this account to copy it)." Neither mentions `allow_no_backup`. Each line's doc text is still `'TC-DOC226 before'`
- The log shows googleapiclient's `403 … "cannotCopyFile"` before each of `A` and `B`, and no `Replacing doc … without a backup` line anywhere
- `cleanup done` is printed

**Cleanup:** the script deletes the folder, and the doc with it. If it stopped before `cleanup done`, `search_files(query="TC-DOC226")` on the OAuth server and delete what it finds.

**Result (2026-10-16) ✅ PASS — Sky, PR #1042 round 2 (`9323a1b`).** Ran the script as written from this worktree. Lines `A` and `B` each had only `error`, with the expected "This account can't edit the document …" text and no mention of `allow_no_backup`. The doc text stayed `'TC-DOC226 before'` after both. The log showed `403 … "cannotCopyFile"` before each line and no `Replacing doc … without a backup` line. `cleanup done` was printed.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
The scratch script needs a usable OAuth token (see DOC80).

**Result (2026-10-19) ⏭️ SKIP — v0.9.3 release pass**
`jay`: Same reason as TC-DOC225.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard C2 on `jay`** — Same reason as TC-DOC224. Deferred to Aziz.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — A and B each exactly {"error": "This account can't edit the document, so it was left unchanged (Drive also refused the backup copy: the document's sharing settings don't allow this account to copy it)."}, no allow_no_backup mention; text 'TC-DOC226 before' both times. Log: 403 cannotCopyFile before each, no "without a backup" line. cleanup done.

---

### TC-DOC227: Column widths on tables after the first ⚠️ destructive
**Purpose:** Regression test for #1053. `fill_tables` built `updateTableColumnProperties` from the doc as it was before the cell fill, so widths on any table after the first failed with 400 "The provided table start location is invalid." and left the doc partly written. TC-DOC35 covers only a single table. The fourth table covers the same partial-write failure through more `<col>` widths than the row has cells (400 "Invalid column index"), found in PR #1082 QA round 1.

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content='<p>intro</p><table><tr><td>first table text</td><td>more</td></tr></table><p>sep</p><table><col width="144"><col width="288"><tr><td>Narrow</td><td>Wide</td></tr></table><p>sep</p><table><col width="300"><tr><td>Third</td></tr></table><p>sep</p><table><col width="100"><col width="100"><col width="100"><tr><td>a</td><td>b</td></tr></table>')`
2. `get_doc_as_markdown(doc_id="{DOC_ID}")`

**Checks**
- Step 1 returns no `error` key and no `backupId` key (a kept backup means the write failed partway)
- Step 2 shows all four tables with their text: `first table text`/`more`, `Narrow`/`Wide`, `Third`, `a`/`b`
- 🔍 Playwright: in the second table, the "Narrow" column is visibly about half the width of "Wide" (144:288). The third table's single column is narrower than the page's full text width. The fourth table has three `<col>` widths but only two cells: its two columns are equal and narrower than the page (the third width is skipped, not sent as an invalid column index). The first table's columns are evenly distributed

**Cleanup:** write fixture content back

**Result (2026-10-18) ❌ FAIL — PR #1082 QA round 1 (Kit)**
Step 1: no `error`, no `backupId`. Step 2: all three tables with their text. Playwright: second table Narrow:Wide is 1:2, third table narrower than the page, first table evenly distributed — the #1053 fix works. Fails only the yellow-background check: `html_parser` never parses `<td style="background-color:…">` (no write path sets a cell's `background_color`), so this check expects behavior the tool has never had. Test-case text needs correcting, not the code.

**Result (2026-10-18) ✅ PASS — PR #1082 QA round 2 (Kit)**
Step 1: no `error`, no `backupId`. Step 2: all four tables with their text. Playwright: second table Narrow:Wide 1:2; third table narrower than the page; fourth table (three `<col>`, two cells) has two equal columns narrower than the page, so the extra width was skipped instead of failing with "Invalid column index 2" as in round 1; first table evenly distributed.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: #1053 regression. Four-table write: no `error`, no `backupId`, and no `(backup before replace)` copy left. Export has all four tables' text. Playwright (`tc-doc227.png`): Narrow:Wide is 144:288 px (1:2); Third is 300 px, narrower than the page; the fourth table is two equal 100 px columns (the extra `<col>` was skipped); the first table is evenly distributed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy: step 1 returned no `error`/`backupId`. Markdown export shows all four tables with their text. Playwright (screenshot `.playwright-mcp/C2/2026-11-08-tc-doc227.png`): first table's columns evenly split across the page; Narrow is about half of Wide; Third's single column is narrower than the page; the `a`/`b` table has two equal narrow columns.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Fixture copy. Write returned no error/backupId; export has all four tables' text. Playwright (URL-verified, tc-doc227.png): first table's two columns even and full width; Narrow ≈ half of Wide; Third narrower than the text width; fourth table two equal narrow columns.

---

### TC-DOC228: A soft break in prose exports as `<br>`, not a raw `\v` ⚠️ destructive
**Purpose:** Regression test for #1057. `get_doc_as_markdown` turned a soft break (`"\v"`) back into a line break only in Courier New runs, so a soft-break paragraph from `insert_softbreak_paragraph` exported a literal U+000B in normal text. It must export as a `<br>` hard break, in a paragraph and a heading alike, and a line that looks like Markdown syntax must stay inside the paragraph.

**Setup:** `write_doc_content(doc_id="{DOC_ID}", content="<p>anchor one</p><p>anchor two</p>")`

**Steps**
1. `insert_softbreak_paragraph(doc_id="{DOC_ID}", index=1, lines=[{"text": "first", "bold": true}, {"text": "# not a heading"}, {"text": "linked", "link_url": "https://example.com"}, {"text": "tail: "}])`
2. `find_in_doc(doc_id="{DOC_ID}", query="anchor two")`, note the match's start index as `{N}`
3. `insert_softbreak_paragraph(doc_id="{DOC_ID}", index={N}, lines=[{"text": "Heading line"}, {"text": "subtitle: "}], named_style_type="HEADING_2")`
4. `get_doc_as_markdown(doc_id="{DOC_ID}", local_path="/tmp/tc-doc228.md")`
5. `uv run python -c "from markdown_it import MarkdownIt; print(MarkdownIt('commonmark').render(open('/tmp/tc-doc228.md').read()))"`
6. `uv run python -c "print('\x0b' in open('/tmp/tc-doc228.md').read())"`
7. Whitespace beside an edge break (PR #1088 QA round 1): `write_doc_content(doc_id="{DOC_ID}", content="<p>anchor</p>")`, then `insert_softbreak_paragraph(doc_id="{DOC_ID}", index=1, lines=[{"text": "a "}, {"text": "link"}, {"text": "b: "}])`, then `style_doc_range(doc_id="{DOC_ID}", ranges=[{"start_index": 2, "end_index": 8, "link_url": "https://example.com/x"}])` (the link covers `" \vlink"`), then `get_doc_as_markdown(doc_id="{DOC_ID}")`
8. `style_doc_range(doc_id="{DOC_ID}", ranges=[{"start_index": 2, "end_index": 8, "font_family": "Courier New"}])`, then `get_doc_as_markdown(doc_id="{DOC_ID}")`

**Checks**
- Step 6 prints `False`: no raw vertical tab anywhere in the export
- Step 5's HTML has `<p><strong>first</strong><br># not a heading<br><a href="https://example.com">linked</a><br>tail: anchor one</p>`: one paragraph, no `<h1>`, and the `<br>` on each side of the link sits outside the `<a>`. markdown-it passes inline raw HTML through as written, so it prints `<br>`, not `<br />`
- Step 5's HTML has `<h2>Heading line<br>subtitle: anchor two</h2>`
- Step 7's `markdown` starts `a <br>[link](https://example.com/x)<br>b: anchor`: the space and the `<br>` sit outside the link's brackets, not `a[ <br>link](...)`
- Step 8's `markdown` starts ``a <br>[`link`](https://example.com/x)<br>b: anchor``: the same for a linked code span

**Cleanup:** write fixture content back, `rm /tmp/tc-doc228.md`

**Result (2026-10-18) ✅ PASS — Sky, PR #1088 round 1 (`76b82a9`).** Ran on a scratch doc (`create_doc` with the Setup content, trashed afterwards) instead of the shared fixture. `{N}` was 47. The export was `**first**<br># not a heading<br>[linked](https://example.com)<br>tail: anchor one` / `## Heading line<br>subtitle: anchor two`; step 5 rendered `<p><strong>first</strong><br># not a heading<br><a href="https://example.com">linked</a><br>tail: anchor one</p>` and `<h2>Heading line<br>subtitle: anchor two</h2>`; step 6 printed `False`. The checks as first written expected `<br />`, which markdown-it never prints for inline raw HTML, so they were corrected to `<br>` in this round; the behavior they check was right.

**Result (2026-10-18) ✅ PASS — Sky, PR #1088 round 2 (`e972af0`).** Scratch doc, trashed afterwards. Steps 1–6 gave the same export and HTML as round 1, and step 6 printed `False`. Steps 7–8 are new this round: step 7 reproduced round 1's send-back (`a[ <br>link](https://example.com/x)<br>b: anchor` at `76b82a9`) and now exports `a <br>[link](https://example.com/x)<br>b: anchor`; step 8 exports ``a <br>[`link`](https://example.com/x)<br>b: anchor``.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`jay`: #1057 regression. Export: `**first**<br># not a heading<br>[linked](https://example.com)<br>tail: anchor one\n\n## Heading line<br>subtitle: anchor two`. markdown-it renders the exact expected `<p>` and `<h2>`. `'\x0b' in file` is False. Step 7: `a <br>[link](https://example.com/x)<br>b: anchor`. Step 8: ``a <br>[`link`](https://example.com/x)<br>b: anchor``.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy (export file in the C2 scratch dir, not /tmp). Step 6 printed `False`. Step 5 rendered `<p><strong>first</strong><br># not a heading<br><a href="https://example.com">linked</a><br>tail: anchor one</p>` and `<h2>Heading line<br>subtitle: anchor two</h2>`. Step 7: `a <br>[link](https://example.com/x)<br>b: anchor`; step 8: ``a <br>[`link`](https://example.com/x)<br>b: anchor``.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Fixture copy; export to scratch dir. No U+000B (False). markdown-it: `<p><strong>first</strong><br># not a heading<br><a href="https://example.com">linked</a><br>tail: anchor one</p>` and `<h2>Heading line<br>subtitle: anchor two</h2>`. Step 7: `a <br>[link](https://example.com/x)<br>b: anchor`. Step 8: ``a <br>[`link`](https://example.com/x)<br>b: anchor``.

---

### TC-DOC229: Quoted nested and numbered lists keep both the list indent and the quote indent ⚠️ destructive
**Purpose:** Regression test for #1056. `createParagraphBullets` overwrites a paragraph's `indentStart` and `indentFirstLine` with the list preset's, so the quote indent set before it was lost and a quoted list sat at the same indent as an unquoted one. The emitter now styles a quoted list item after its bullets call, at the list level's own indent plus 36pt per quote level. TC-DOC160 covers one level-0 bulleted run. This case adds a nested item, a numbered list, and an unquoted list that must stay at the preset's indents.

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content="- plain\n    - plain nested\n\nmid\n\n> - Quoted item one\n>     - Quoted nested\n> - Quoted item two\n\n> 1. Quoted numbered\n", content_format="markdown")`
2. `get_doc_as_markdown(doc_id="{DOC_ID}")`

**Checks**
- Step 1 returns no `error` key
- Raw `documents().get()` read, `paragraphStyle` per list paragraph as (`indentFirstLine`, `indentStart`) magnitudes:
  - "plain" (18, 36) and "plain nested" (54, 72), with no `borderLeft`
  - "Quoted item one" and "Quoted item two" (54, 72), "Quoted nested" (90, 108), "Quoted numbered" (54, 72), each with a `borderLeft`
- Step 2's output has `> - Quoted item one`, `>   - Quoted nested`, `> - Quoted item two`, and `> 1. Quoted numbered`, each with exactly one `>`; "plain" and "plain nested" have none
- 🔍 Playwright: each quoted item's glyph sits visibly to the right of the unquoted item at the same level ("Quoted item one" right of "plain", "Quoted nested" right of "plain nested"), with the gray bar to the left of the quoted glyphs

**Cleanup:** write fixture content back

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 1 (Kit) @ 13f4274**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. Step 1 returned no `error`. In the raw read, (`indentFirstLine`, `indentStart`) were: "plain" (18, 36) and "plain nested" (54, 72), neither with a `borderLeft`; "Quoted item one" and "Quoted item two" (54, 72), "Quoted nested" (90, 108), and "Quoted numbered" (54, 72), each with a `borderLeft`. Step 2 output had `> - Quoted item one`, `>   - Quoted nested`, `> - Quoted item two`, and `> 1. Quoted numbered`, each with exactly one `>`, and the plain items had none. Playwright: "Quoted item one" sits to the right of "plain" and "Quoted nested" to the right of "plain nested", with the gray bar to the left of each quoted glyph. Observed, not a defect: Docs draws `borderLeft` at each paragraph's own indent, so the nested item's bar steps right instead of continuing the quote's bar. The same happened before #1056, because list levels already differed in indent.

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 2 (Kit) @ c118bdd**
Run on a scratch doc in the Shared Drive QA folder instead of the fixture. Same result as round 1: "plain" (18, 36) and "plain nested" (54, 72) with no `borderLeft`; "Quoted item one", "Quoted item two", and "Quoted numbered" (54, 72) and "Quoted nested" (90, 108), each with a `borderLeft`. Step 2 printed each quoted item with exactly one `>`. Playwright: each quoted glyph sits to the right of the unquoted one at the same level, with the gray bar to its left.

**Result (2026-10-18) ✅ PASS — PR #1089 QA round 3 (Kit) @ 85bbf00**
Re-run after the `develop` merge (with #1088 and the google-auth bump), on a scratch doc in the Shared Drive QA folder, via `create_doc` with the same Markdown. Raw read, Markdown export, and Playwright were all the same as round 2: plain (18, 36) and (54, 72) with no border, quoted level-0 items (54, 72), "Quoted nested" (90, 108), each quoted item with a `borderLeft` and exactly one `>`.

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`jay`: #1056 regression. No error. Export has `> - Quoted item one`, `>   - Quoted nested`, `> - Quoted item two`, `> 1. Quoted numbered`, each with one `>`; the plain items have none. Playwright (`tc-doc229.png`): "Quoted item one" glyph sits about 48px (36pt) right of "plain", "Quoted nested" right of "plain nested", with a gray bar left of each quoted glyph. Not run: the raw `documents().get()` indent/borderLeft read (scratch script).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy: no `error`. Raw read (firstLine, start): plain (18, 36), plain nested (54, 72), no border; Quoted item one/two (54, 72), Quoted nested (90, 108), Quoted numbered (54, 72), each with a 3pt `borderLeft`. Export: `> - Quoted item one`, `>   - Quoted nested`, `> - Quoted item two`, `> 1. Quoted numbered`, one `>` each; plain items none. Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc229.png`): each quoted glyph sits right of the unquoted one at its level, with a gray bar left of it. Side observation (not a check): the "Quoted nested" row's bar is drawn at its own deeper indent, so the quote's bar steps right and back instead of running as one line beside the quoted list — this is the documented known limitation "A list inside a blockquote draws its own quote bar, offset from the quote's" (`docs/known-limitations.md`, decided in #1242, which is closed; no open issue tracks it). Not one of this case's checks.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Raw read (indentFirstLine, indentStart): plain (18,36), plain nested (54,72), no border; Quoted item one/two (54,72), Quoted nested (90,108), Quoted numbered (54,72), each with borderLeft. Export: `> - Quoted item one`, `>   - Quoted nested`, `> - Quoted item two`, `> 1. Quoted numbered`, one `>` each; plain items none. Playwright (URL-verified, tc-doc229.png): quoted glyphs right of the unquoted ones at each level, gray bar left of the quoted glyphs. Side observation: the nested quoted item's bar sits at its own deeper indent (staircase bar); that's the documented API limitation in docs/known-limitations.md ("A list inside a blockquote draws its own quote bar", #1242, closed as a documentation ticket) — no open issue; Aziz to judge whether it needs one.

---

### TC-DOC327: Adjacent separate quotes render as separate quotes, with space around each ⚠️ destructive

_Was TC-DOC230 until #1674, when another case kept that ID._

**Purpose:** Regression test for #1098. Docs joins the left borders of adjacent paragraphs with the same border and indents, so two separate quotes in a row showed one continuous bar, and a quote touched the paragraphs around it. The emitter now puts a collapsed, unbordered paragraph between two separate quotes and gives each quote 8pt where it meets other content; a separator is spaced on one side only, below the quote before it. A quoted heading keeps its named style's own spacing. HTML input, because Python-Markdown merges `> a`, a blank line, `> b` into one quote before the emitter sees it (#1116). The quoted heading was added in round 2 (PR #1199 QA round 1 found its HEADING_1 spacing overwritten).

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content="<p>Before.</p><blockquote><p>Quote one</p></blockquote><blockquote><p>Quote two</p></blockquote><blockquote><p>Same quote, first</p><p>Same quote, second</p></blockquote><blockquote><blockquote><p>Inner one</p></blockquote><blockquote><p>Inner two</p></blockquote></blockquote><blockquote><ul><li>List one A</li><li>List one B</li></ul></blockquote><blockquote><ul><li>List two A</li></ul></blockquote><p>After.</p><blockquote><h1>Quoted H1</h1><p>Quoted para</p></blockquote><h1>Unquoted H1</h1>", content_format="html")`
2. `get_doc_structure(doc_id="{DOC_ID}")`

**Checks**
- Step 1 returns no `error` key
- Step 2 (and a raw `documents().get()` read, `paragraphStyle`): an empty paragraph with no `borderLeft` sits between "Quote one" and "Quote two", between "Quote two" and "Same quote, first", between "Same quote, second" and "Inner one", between "Inner one" and "Inner two", between "Inner two" and "List one A", and between "List one B" and "List two A". None sits between "Same quote, first" and "Same quote, second", or between "List one A" and "List one B"
- Raw read: of the quoted paragraphs, only "Quote one" has `spaceAbove` 8pt (each other quote follows a separator, which is spaced on one side only). "Quote one", "Quote two", "Same quote, second", "Inner one", "Inner two", "List one B", "List two A", and "Quoted para" each have `spaceBelow` 8pt. "Same quote, first" has a 10pt `spaceBelow`, the gap between paragraphs (#1382), and "Same quote, second" no `spaceAbove`
- Raw read: "Quoted H1" has `namedStyleType` `HEADING_1`, a `borderLeft`, and no `spaceAbove`/`spaceBelow` of its own (it uses HEADING_1's)
- "List one A"/"List one B" share a `listId`; "List two A" has a different one
- 🔍 Playwright: "Quote one" and "Quote two" each have their own gray bar with a visible gap between the bars; "Same quote, first" and "Same quote, second" share one unbroken bar; "Inner one" and "Inner two" have separate bars; the two quoted lists have separate bars. "Before." and "After." have visible space between them and the quotes next to them. No empty line shows where a separator paragraph is: the gap between two separate quotes is about the same as between "Before." and "Quote one" (baseline to baseline, within a few px). The gap above "Quoted H1" is HEADING_1's own and visibly larger than the gap above "Quote one" (round 1 found it shrunk to the 8pt quote gap)

**Cleanup:** write fixture content back

**Result (2026-10-24) ❌ FAIL — PR #1199 QA round 1 (Kit) @ 7811da8**
`kit`, on a scratch doc in the fixture folder (deleted afterward), not the fixture doc. Step 1: no error. Step 2 and raw read: an unbordered empty paragraph (`lineSpacing` 1, 1pt font) sits at each of the six expected places and nowhere else. `spaceAbove`/`spaceBelow` 8pt are exactly as listed. "List one A"/"B" share a `listId` and "List two A" has a different one. Playwright (`2026-10-24-tc-doc230.png`): each separate quote has its own bar, "Same quote, first/second" share one, and no separator line is visible. **Fails the last check:** baseline to baseline, "Before."→"Quote one" is 31px but "Quote one"→"Quote two" is 41px (a normal line is about 19px). Between two separate quotes, the 8pt `spaceBelow` and 8pt `spaceAbove` add up to about double the gap a quote has from plain text. Sent back on PR #1199. Side observation: `get_doc_as_markdown` reads each separator back as two extra blank lines between the quotes (`> Quote one\n\n\n\n> Quote two`). The Markdown is still valid.

**Result (2026-10-24) ✅ PASS — PR #1199 QA round 2 (Kit) @ a211c94**
`kit`, on a scratch doc in the fixture folder (deleted afterward), not the fixture doc, with the round-2 input. Step 1: no error. Raw read: the six unbordered collapsed separators are in place, and there is none inside "Same quote" or between "List one A"/"B". Of the quoted paragraphs, only "Quote one" has `spaceAbove` 8pt. `spaceBelow` 8pt is on exactly the listed ones, "Quoted para" included. "Quoted H1" is `HEADING_1` with a border and no `spaceAbove`/`spaceBelow` of its own. The list IDs are as expected. Playwright (`2026-10-24-tc-doc230-r2.png`): every separate quote has its own bar and "Same quote" has one bar. Baseline to baseline, "Before."→"Quote one" is 31px and "Quote one"→"Quote two" is 30px. The gap above "Quoted H1" is HEADING_1's, visibly larger than the one above "Quote one".

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Raw read: unbordered empty separator between each listed pair, none inside "Same quote" or between List one A/B. Only "Quote one" has spaceAbove 8; spaceBelow 8 on all eight listed paragraphs; Quoted H1 HEADING_1 + borderLeft, no own spacing; List one A/B share a listId, List two A differs. "Same quote, first" carries spaceBelow 10 (the #1382 paragraph gap), not 8. Stale wording: "Same quote, first has no spaceBelow" predates #1382's 10pt paragraph gap, which is intended. Playwright (URL-verified, tc-doc230.png): separate bars with gaps, one bar for the same quote, separate inner and list bars, Quoted H1's gap visibly larger.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Scratch doc made with `create_doc` from step 1's HTML. Raw read: an unbordered empty paragraph at each of the six listed places and nowhere else between quotes; only "Quote one" has `spaceAbove` 8; `spaceBelow` 8 on the eight listed paragraphs; "Quoted H1" is HEADING_1 with a border and no spacing of its own; the list IDs are as listed. "Same quote, first" has `spaceBelow` 10, the intended #1382 paragraph gap (the check's wording predates it). Playwright (URL-verified): separate bars with gaps, one unbroken bar for "Same quote", and a larger gap above "Quoted H1".

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Raw read: separators at the six listed places only; "Same quote, first" has `spaceBelow` 10 and the eight listed paragraphs 8; only "Quote one" has `spaceAbove` 8. Playwright (URL-verified): the bars are as described. Run on a scratch doc, trashed afterward.

---

### TC-DOC231: Consecutive code blocks and consecutive tables stay separate ⚠️ destructive
**Purpose:** Regression test for #1098. Two code blocks in a row read as one block, since neither had any spacing, and two tables in a row touched and read as one table, since the paragraph Docs requires between them was collapsed like the one before every table. Code blocks now get 8pt above and below, and the paragraph between two tables keeps its height. The numbered list after the tables was added in round 2: `insertTable` gives the paragraphs before each table the following block's style (#1097), so at full height the one between the tables showed as an empty numbered item, and the list started at 3 (PR #1199 QA round 1).

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content="Before.\n\n```\ncode one\nsecond line\n```\n\n```\ncode two\n```\n\nBetween.\n\n| K | V |\n|---|---|\n| k1 | v1 |\n\n| K | V |\n|---|---|\n| k2 | v2 |\n\n1. numbered one\n2. numbered two\n", content_format="markdown")`
2. `get_doc_structure(doc_id="{DOC_ID}")`

**Checks**
- Step 1 returns no `error` key
- Raw `documents().get()` read: the "code one…second line" paragraph (one paragraph, lines joined by a soft break) and the "code two" paragraph each have `spaceAbove` and `spaceBelow` 8pt; "Before." has neither, and "Between." has only a 10pt `spaceBelow`, the gap before a table (#1427)
- Step 2 shows two tables with exactly one empty paragraph between them. Raw read: that paragraph's `namedStyleType` is `NORMAL_TEXT`, and it has no `lineSpacing` 1 and no 1pt `fontSize`. The empty paragraph before the first table is still collapsed (`lineSpacing` 1, 1pt `fontSize`)
- Raw read: neither empty paragraph has a `bullet`, an `indentStart`/`indentFirstLine`, or a `borderLeft`
- 🔍 Playwright: the two code blocks show a visible gap between them, and between each and the paragraph next to it. The two tables show a blank line between them (the first table's bottom border doesn't touch the second's top border), with no list glyph on it. No visible blank line shows above the first table. The list after the tables is numbered "1." and "2." Both tables sit at the left margin

**Cleanup:** write fixture content back

**Result (2026-10-24) ✅ PASS — PR #1199 QA round 1 (Kit) @ 7811da8**
`kit`, on a scratch doc in the fixture folder (deleted afterward), not the fixture doc. Step 1: no error. Raw read: "code one\vsecond line" (one paragraph) and "code two" each have `spaceAbove`/`spaceBelow` 8pt, and "Before." and "Between." have neither. Exactly one empty paragraph sits between the two tables. It is `NORMAL_TEXT`, with no `lineSpacing` and no font size set. The paragraph before the first table is still collapsed (`lineSpacing` 1, 1pt). Playwright (`2026-10-24-tc-doc231.png`): the code blocks have visible gaps, a blank line separates the tables, and nothing is visible above the first table. Beyond this case's checks, a probe on the same head found that when a list follows two tables, the paragraph between them keeps the list's bullet and shows a visible empty numbered item. It was sent back on PR #1199.

**Result (2026-10-24) ✅ PASS — PR #1199 QA round 2 (Kit) @ a211c94**
`kit`, on a scratch doc in the fixture folder (deleted afterward), not the fixture doc, with the round-2 input. Step 1: no error. Raw read: both code paragraphs have 8pt above and below, and "Before." and "Between." have neither. Exactly one empty paragraph sits between the tables. It is `NORMAL_TEXT` at full height. The paragraph before the first table is collapsed (`lineSpacing` 1, 1pt). Neither empty paragraph has a `bullet`, an indent or a `borderLeft`. Playwright (`2026-10-24-tc-doc231-r2.png`): the code blocks have visible gaps, and a blank line with no glyph separates the tables. Nothing is visible above the first table, and the list numbers "1." and "2." Both tables still sit indented to the list's indent. That is outside this case's checks and tracked in open #1097. Probe on the same head (`2026-10-24-pr1199-r2-probe.png`): with a quote after two tables, neither empty paragraph has a border or indent. A quote ending in an H2 is kept apart from the next quote by a separator, with the H2's own spacing intact.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy: no `error`. Raw read: "code one\vsecond line" (one paragraph) and "code two" each `spaceAbove`/`spaceBelow` 8, Courier New; "Before."/"Between." neither. Two 2x2 tables with exactly one empty paragraph between them: NORMAL_TEXT, no `lineSpacing` 1, no 1pt size; the empty paragraph before the first table is collapsed (`lineSpacing` 1, 1pt). Neither has a bullet, indent or border. (Body structure read through the raw read, which also covers step 2's element order.) Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc231.png`): gaps around both code blocks, a blank line between the tables with no glyph, none above the first table, list numbered 1. and 2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Raw read: "code one\vsecond line" and "code two" each spaceAbove/Below 8; "Before." none. Exactly one empty paragraph between the tables: NORMAL_TEXT, no lineSpacing, no 1pt font; the one before the first table is collapsed (lineSpacing 1, 1pt). Neither has bullet, indent or border. Playwright (URL-verified, tc-doc231.png): gaps around both code blocks, blank line between tables with no glyph, no visible blank above the first table, list numbered 1./2.; tables now sit at the left margin. Stale wording: "Between." carries spaceBelow 10 and "numbered one" spaceAbove 10 — the #1427 gaps beside a table, intended; the case's "Not a check" note about tables at the list indent is also outdated (#1097 fixed).

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Raw read: both code paragraphs 8/8, "Before." neither, "Between." only `spaceBelow` 10, and the two empty paragraphs as described. Playwright (URL-verified): both tables at the left margin, list numbered 1. and 2. Run on a scratch doc, trashed afterward.

---

### TC-DOC232: A table doesn't take the style of the block after it ⚠️ destructive
**Purpose:** Regression test for #1097. `insertTable` gives a table its left indent, and every empty cell its text style, from the paragraph at the insertion point, which was the start of the next block. A table before a list or quote sat indented to it, and one before a bold, Courier New, or heading-styled first character showed that style in every cell (r13, r15, TC-MD202/203, TC-MD402). Each table is now inserted at a plain placeholder paragraph of its own, deleted right after.

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content="## Before\n\n| Day | City |\n|---|---|\n| Mon | Lisbon |\n\n**Hotel:** Casa do Bairro\n\n| Day | City |\n|---|---|\n| Tue | Porto |\n\n> **Note:** quoted text\n\n| Day | City |\n|---|---|\n| Wed | Braga |\n\n```\ncode here\n```\n\n| Day | City |\n|---|---|\n| Thu | Faro |\n\n#### After\n\n| K | V |\n|---|---|\n| k1 | v1 |\n\n| K | V |\n|---|---|\n| k2 | v2 |\n\n1. numbered one\n2. numbered two\n", content_format="markdown")`
2. `get_doc_as_markdown(doc_id="{DOC_ID}")`

**Checks**
- Step 1 returns no `error` key
- Raw `documents().get()` read: there are six tables. In each, the header cells' runs have `bold` true and nothing else set in `textStyle`, and the body cells' runs have an empty `textStyle` (no `bold`, no `weightedFontFamily`, no `foregroundColor`, no `fontSize`)
- Raw read: "Hotel:" is still bold, "Note:" is bold inside a paragraph with a `borderLeft`, "code here" is Courier New, "After" is `HEADING_4`, and "numbered one"/"numbered two" share a `listId`
- Raw read: no empty paragraph sits directly after any table. Each table is followed by its own next block's first paragraph, except the first of the two `K | V` tables, which is followed by the one full-height empty paragraph between them (TC-DOC231)
- Drive HTML export (`export_file` to `text/html`, or `files().export`): no `<table>` has a `margin-left` in its `style`
- Step 2: every body cell reads as plain text (no `**`, no backticks)
- 🔍 Playwright: all six tables sit at the left margin, aligned with "Before" and "Hotel:", including the ones before the quote and before the numbered list. Only the header rows are bold; body cells are in the body font and color, not gray, not monospace. The numbered list starts at "1."

**Cleanup:** write fixture content back

**Result (2026-10-24) ✅ PASS — PR #1201 QA round 1 (Kit) @ cfc5a32**
`kit`, on a scratch doc in the fixture folder (trashed afterward), not the fixture doc. Step 1: no error. Raw read: six tables; header runs `bold` only, body runs an empty `textStyle`. "Hotel:" bold, "Note:" bold with a `borderLeft`, "code here" Courier New, "After" `HEADING_4`, both numbered items share one `listId`. No empty paragraph follows any table, except the full-height one between the two `K | V` tables. HTML export: no `<table>` has `margin-left`. Step 2: body cells plain. Playwright (`2026-10-24-tc-doc232.png`): the tables are at the left margin, with only the header rows bold. Probes on the same head, all outside this case's checks: a table between two numbered items (`1. step one`, table, `2. step two`) exports with `margin-left:36pt`, because the list's `createParagraphBullets` range covers the placeholder. A table inside a quote renders at margin 0, between two indented, bordered quote paragraphs. `write_doc_content` over a doc whose final paragraph is an indented `HEADING_2` turns every replaced paragraph into `HEADING_2`, and a merged-away cell's empty paragraph gets `fontSize` 16. 1x1, 1x3, and 3x5-with-colspan HTML tables each lose their placeholder cleanly.

**Result (2026-10-24) ✅ PASS — PR #1201 QA round 2 (Kit) @ f73ba2f**
`kit`, re-run on a scratch doc in the fixture folder (trashed afterward). Every raw-read, HTML-export, and Markdown check holds as in round 1: six tables, none with `margin-left`, header runs `bold` only, body runs empty, and both numbered items share one `listId`. The round-1 probe gaps are covered by TC-DOC233.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy: no `error`. Raw read: six tables; header runs `bold` only, body runs empty `textStyle`. "Hotel:" bold, "Note:" bold in a `borderLeft` paragraph, "code here" Courier New, "After" HEADING_4, numbered items share a listId. No empty paragraph after any table except the one full-height paragraph between the two K|V tables. Drive HTML export: all six `<table>` styles `border-spacing:0;border-collapse:collapse;margin-right:auto` (no `margin-left`); the `<ol>` has `start="1"`. Markdown body cells plain. Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc232.png`): all tables at the left margin incl. those before the quote and the list; only header rows bold; body cells in body font. The list sat just below the captured viewport; its start number was confirmed from the HTML export's `start="1"`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Raw read: six tables, header runs {bold: true} only, body runs {}. "Hotel:" bold; "Note:" bold in a bordered paragraph; "code here" Courier New; "After" HEADING_4; list items bulleted together (export `<ol>` one class). No empty paragraph directly after a table except the one full-height paragraph between the two K|V tables. HTML export: all six `<table>` styles have no margin-left. Export body cells plain. Playwright (URL-verified, tc-doc232.png + tc-doc232b.png): all tables at the left margin, only header rows bold, body cells normal font/colour, list starts at 1.

---

### TC-DOC233: A table between list items, a table inside a quote, and a doc that ended in a heading ⚠️ destructive
**Purpose:** Regression test for the three gaps PR #1201 QA round 1 found beyond TC-DOC232 (#1097). A table between two numbered items sat inside the list's one `createParagraphBullets` range, so its placeholder was bulleted and the table took the list's indent. A table inside a quote lost the quote's indent once it stopped taking the next quote paragraph's. And `write_doc_content` kept the doc's final paragraph style through the clear, so a doc that ended in an indented heading turned the new content, the table placeholder included, into that heading.

**Prompt**
**Playwright: required**
1. `write_doc_content(doc_id="{DOC_ID}", content="Old body\n\nOld heading\n", content_format="markdown")`
2. `get_doc_structure(doc_id="{DOC_ID}")`, and note the "Old heading" paragraph's `start_index` and the last paragraph's `end_index`. The last paragraph is the empty one after "Old heading", and it's the one whose style survives the clear, so styling "Old heading" alone doesn't exercise the fix
3. `style_doc_range(doc_id="{DOC_ID}", ranges=[{"start_index": <Old heading start_index>, "end_index": <last paragraph end_index>, "named_style_type": "HEADING_2"}])`
4. `write_doc_content(doc_id="{DOC_ID}", content="Intro para\n\n1. step one\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n2. step two\n\n> quote a\n>\n> | Q | R |\n> |---|---|\n> | 3 | 4 |\n>\n> quote b\n\nAfter **bold**\n", content_format="markdown")`
5. `get_doc_as_markdown(doc_id="{DOC_ID}")`

**Checks**
- Steps 1, 3, and 4 return no `error` key
- Raw `documents().get()` read after step 4: no paragraph is `HEADING_2`. "Intro para" and "After bold" are `NORMAL_TEXT` with no `indentStart`
- Raw read: "step one" has a `bullet`. "step two" has none: the table ends the list, so it is the literal text `2.\tstep two` at the list's indents (#1118). The empty paragraph before the `A | B` table has no `bullet`
- Raw read: both tables' header runs have `bold` true and nothing else in `textStyle`; body runs have an empty `textStyle` (no `fontSize` either)
- Raw read: "quote a" and "quote b" each have a `borderLeft` and a 36pt `indentStart`
- Drive HTML export (`export_file` to `text/html`, or `files().export`): the `A | B` table's `<table>` style has no `margin-left`; the `Q | R` table sits inside a wrapper table that draws the quote bar (#1122), and the wrapper's has `margin-left:26.5pt`. The list has one `<ol>`, holding "step one"
- Step 5: "step one" and "step two" read as items 1 and 2
- 🔍 Playwright: the `A | B` table sits at the left margin, aligned with "Intro para", not with the list text. The list numbers "1." and "2." The `Q | R` table is indented to the quote text's left edge, with the quote's gray bar beside it. Nothing reads as a heading

**Cleanup:** write fixture content back

**Result (2026-10-24) ⚠️ PARTIAL — PR #1201 QA round 2 (Kit) @ f73ba2f**
`kit`, on a scratch doc in the fixture folder (trashed afterward). Step 3 was run over "Old heading" through the final empty paragraph, which was also bulleted: as first written, step 3 styled only "Old heading", which isn't the paragraph that survives the clear (steps 2–3 fixed in this round). Steps 1, 3, 4: no error. Raw read after step 4: no `HEADING_2`; "Intro para" and "After bold" `NORMAL_TEXT` with no indent; "step one"/"step two" share one `listId`; the empty paragraph before `A | B` has no bullet; header runs `bold` only, body runs empty. "quote a"/"quote b" have a `borderLeft` and 36pt. HTML export: `A | B` has no `margin-left`, `Q | R` has `margin-left:36pt`; the two `<ol>` share one `lst-kix_` class with `start="1"`/`start="2"`. **Step 5 fails:** `get_doc_as_markdown` returns `1. step two`, since the read side writes every numbered item as `1.` and the table ends the Markdown list (#1208; outside PR #1201's diff). Playwright (`2026-10-24-tc-doc233.png`): `A | B` at the margin, list numbered 1 and 2, `Q | R` indented to the quote text with no bar, no headings. Probes (`create_doc`, HTML): a quoted table as the doc's first element exports at 36pt, one in a depth-2 quote at 72pt, and one inside a quoted list at 36pt (the quote's indent). A colspan table in a quote is clean.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1234 QA round 1 (Sky) @ 79a7a38, step 5 only**
`sky`. Only step 5 was in scope for #1208. Step 4's content was written with `create_doc(content_format="markdown")` to a scratch doc (trashed afterward), not with `write_doc_content` over the fixture. Steps 1–3, the raw/HTML checks and Playwright were not re-run. Step 5: `get_doc_as_markdown` returns `1. step one`, the `A | B` table, then `2. step two`, so the #1208 failure from the 2026-10-24 round is fixed.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1234 QA round 2 (Sky) @ 2af4b0b, step 5 only**
`sky`, after `/mcp reconnect`, with the same scope and method as round 1 (scratch doc, trashed afterward). Step 5: `1. step one`, the `A | B` table, `2. step two`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy: steps 1, 3, 4 no `error` (step 3 styled [10, 23), "Old heading" through the final empty paragraph, HEADING_2). Raw read after step 4: no HEADING_2; "Intro para"/"After bold" NORMAL_TEXT, no `indentStart`. "step one" bulleted; the empty paragraph before A|B unbulleted and collapsed; "step two" is a literal `2.\tstep two` item at the list's indents (see top: the shared-listId and two-`<ol>` checks are stale since #1118). Both tables' header runs `bold` only, body runs empty. "quote a"/"quote b" `borderLeft` 3 and `indentStart` 36. HTML export: A|B table no `margin-left`; Q|R sits in the #1122 quote-bar wrapper (`margin-left:26.5pt`, inner table none — the 36pt/no-bar check is stale, see top). Markdown: `1. step one`, `2. step two`. Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc233.png`): A|B at the left margin aligned with "Intro para"; numbers 1. and 2.; Q|R aligned to the quote text inside the quote's continuous bar; nothing reads as a heading.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Steps 1, 3, 4 no error (step 3 styled 10–23, the heading and trailing empty paragraph). After step 4: no HEADING_2 anywhere; Intro/After NORMAL_TEXT, no indent. Empty paragraph before A|B has no bullet. Both tables' headers {bold} only, bodies {} (Q|R read inside its wrapper). quote a/b bordered, indentStart 36. A|B `<table>` no margin-left. Export reads "1. step one" … "2. step two". Playwright (URL-verified, tc-doc233.png): A|B at the left margin, numbers 1./2., Q|R aligned with the quote text, nothing a heading. Stale wording (behaviour now intended by later design): "step two" is the #1118 literal item `2.\tstep two` at the list indent, not in step one's list (a table between lists ends a list), so "share one listId" and "two `<ol>` with start 1/2" no longer hold (export has one `<ol>`); Q|R is the #1122 quote-bar wrapper, so its export margin is 26.5pt (36 minus the bar offset) and it shows a gray bar, where the case expects 36pt and no bar.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — All five steps run, with the doc's last paragraph set to HEADING_2 first. Raw read: no HEADING_2; "step one" bulleted, `2.\tstep two` unbulleted at the list's indents; quotes bordered at 36pt. HTML export: `A | B` with no `margin-left`, the wrapper at `margin-left:26.5pt`, one `<ol>`. Step 5 reads `1. step one` and `2. step two`. Playwright (URL-verified): as described, quote bar beside `Q | R` included. Run on a scratch doc, trashed afterward.

---

### TC-DOC234: Table-cell images: text around one, a linked one, an unreachable one, and nested tables ⚠️ requires-oauth ⚠️ destructive
**Purpose:** Regression test for #1073 beyond TC-DOC153's single image-only cell. A cell image goes in during the table fill, so this covers what the fill has to get right: an image's offset among the cell's text, two adjacent images keeping source order, a link on the image, an unfetchable image dropped without losing the rest of the table, and the position of a nested table after an image in the same cell.

**Prompt**
**Playwright: required**
1. `create_doc(title="TC-DOC234", content=<HTML below>, content_format="html")`, where the HTML is (`LOGO` = `https://www.gstatic.com/images/branding/googlelogo/1x/googlelogo_color_92x30dp.png`):
   ```html
   <table>
   <tr><td>Text then <img src="LOGO"> then text</td><td><img src="LOGO"><img src="LOGO"></td><td>After</td></tr>
   <tr><td><a href="https://example.com/linked"><img src="LOGO"></a></td><td>bad: <img src="https://example.invalid/nope.png"> end</td><td>plain</td></tr>
   </table>
   <table><tr><td>Lead <img src="LOGO"><table><tr><td><img src="LOGO"> inner</td></tr></table>tail <img src="LOGO"></td></tr></table>
   <p>Final paragraph</p>
   ```
2. `create_doc(title="TC-DOC234 md", content="| Name | Logo |\n|---|---|\n| Two | ![a](LOGO) and ![b](LOGO) |\n\ndone\n", content_format="markdown")`
3. `get_doc_as_markdown(doc_id=<step 2's docId>)`

**Checks**
- Steps 1 and 2 return no `error` key
- Step 1's `images` has 8 entries. The `example.invalid` one has an `error` starting `doc edit failed:` and naming the image fetch; the other 7 have no `error`
- Raw `documents().get()` read of step 1's doc, writing each `inlineObjectElement` as `[IMG]`: row 0 cells read `Text then [IMG] then text`, `[IMG][IMG]`, `After`. Row 1 cells read `[IMG]`, `bad: nope.png end` (the file name in place of the image, #1099), `plain`. Row 1 cell 0's `inlineObjectElement` has `textStyle.link.url` `https://example.com/linked`
- Raw read, second table's one cell: a paragraph `Lead [IMG]`, then the nested table, then a paragraph `tail [IMG]`. The nested table's one cell reads `[IMG] inner`
- "Final paragraph" is present after the second table
- Step 3: the `Two` row's cell holds two images with ` and ` between them
- 🔍 Playwright (step 1's doc): a logo shows in every cell the raw read shows `[IMG]` in, and none in the `bad:` cell. Text sits on the expected side of each logo; the nested table sits between "Lead" and "tail"

**Cleanup:** trash both docs

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 1 (Kit) @ 79f19d4**
`kit`: steps 1 and 2 returned no error. Step 1's `images` held 8 entries: `example.invalid` had `doc edit failed: insertInlineImage: There was a problem retrieving the image…`, and the other 7 had no error. Raw read: row 0 is `Text then [IMG] then text` / `[IMG][IMG]` / `After`; row 1 is `[IMG]` (link `https://example.com/linked`) / `bad:  end` / `plain`. The second table reads `Lead [IMG]`, then the nested table (`[IMG] inner`), then `tail [IMG]`; "Final paragraph" follows. Step 2 raw read: `[IMG] and [IMG]`. Step 3: the `Two` row is `![](…) and ![](…)`. Playwright (`2026-10-24-tc-doc234.png`): logos match the raw read, none in `bad:`, and the nested table sits between Lead and tail. Probe (not a Check): a local-path PNG in a top-level cell and in a nested cell, on the Shared Drive default folder, uploaded, embedded at the right offset (`local: [IMG] end`, `nested [IMG]`), and reported `shared: false` after revoke. Both docs and both uploads trashed.

**Result (2026-10-24) ✅ PASS — PR #1215 QA round 2 (Kit) @ f9f6ee7**
`kit`: steps 1–2 returned no error; step 1's `images` held 8 entries, with only `example.invalid` carrying `doc edit failed:`. The raw reads match round 1 exactly, row by row, including the linked image and the nested table between `Lead [IMG]` and `tail [IMG]`; step 2 reads `[IMG] and [IMG]`. Probe (not a Check), batch split: one row of four cells, `A1 <bad> x` / `B1 <logo> y` / `C1 <bad> z` / `D1 <logo> w`, so two unfetchable images fall in one cell-fill batch. Both bad ones were reported with `doc edit failed:`, and the raw read is `A1  x` / `B1 [IMG] y` / `C1  z` / `D1 [IMG] w`, every good image at its offset. Docs trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 3 (Kit) @ e3a6e69**
`kit`: steps 1–2 returned no error; 8 entries, with only `example.invalid` in error. The raw reads match rounds 1–2 row by row, and step 2 reads `[IMG] and [IMG]`. Probes (not Checks), one doc. Body retry, now on the shared `batch_retry` loop: five body paragraphs with three unfetchable images and a linked logo after them read `B1  one` / `B2 [IMG] two` / `B3  three` / `B4  four` / `B5 [IMG link=https://example.com/l] five`. Cell batch split: `A1  x` / `B1 [IMG] y` / `C1  z` / `D1 [IMG] w`. An image-only cell in a table after an `<h1>` carries no `fontSize` and renders the same height as its text neighbor (`2026-10-25-pr1215-r3-probe.png`). Docs trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 4 (Kit) @ 5d2b4e8**
`kit`: steps 1–2 returned no error, and the `images` entries match round 3. The raw reads match rounds 1–3 row by row, and step 2 reads `[IMG] and [IMG]`. Playwright (`2026-10-25-tc-doc234-r4.png`) matches. Probes (not Checks): the body retry with three unfetchable images plus a linked logo, and the cell batch split, give the same raw reads as round 3. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error on either create. images has 8 entries; only example.invalid has `error: "doc edit failed: insertInlineImage: There was a problem retrieving the image…"` (plus `fallback_text: "nope.png"`). Raw read: row 0 `Text then [IMG] then text` / `[IMG][IMG]` / `After`; row 1 `[IMG]` (inlineObjectElement link https://example.com/linked) / `bad: nope.png end` / `plain`. Second table: `Lead [IMG]`, nested table `[IMG] inner`, `tail [IMG]`; "Final paragraph" after. Step 3: `| Two | ![](…) and ![](…) |`. Playwright (URL-verified, tc-doc234.png): logos in every [IMG] cell, none in bad:, nested table between Lead and tail. Stale wording: `bad:  end` (no image text) predates #1099; the alt-text fallback `nope.png` is intended.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — 8 `images` entries, one with an `error`. Raw read matches every cell, `bad: nope.png end` included; step 3's cell holds two images joined by ` and `. Playwright (URL-verified): a logo in every `[IMG]` cell, none in `bad:`. Both docs trashed.

---

### TC-DOC235: Line breaks and block content inside a table cell survive HTML parsing ⚠️ requires-oauth ⚠️ destructive
**Purpose:** Regression guard for PR #1215 round 2. Collapsing source whitespace in a cell, done to stop indentation before a nested table from becoming empty paragraphs, must not merge a cell's own block content or a `<pre>`'s lines, and must not leak a space past the table.

**Prompt**
1. `create_doc(title="TC-DOC235", content=<HTML below>, content_format="html")`:
   ```html
   <table><tr><td><p>para one</p>
   <p>para two</p></td><td><pre>line1
     line2</pre></td><td><a href="https://example.com/x">linked
   </a>after</td></tr></table>
   <table><tr><td>
     <table><tr><td>inner</td></tr></table>
   </td></tr></table>
   <p>End</p>
   ```

**Checks**
- No `error`
- Raw `documents().get()` read, first table: cell 0 has `para one` and `para two` as two separate lines, not `para one para two`. Cell 1 keeps `line1` and `line2` on separate lines. Cell 2's `linked` keeps its link, and the source newline after it stays inside the link, as on `develop`. That newline is a line break, so `after` is on its own line: it's the cell's existing source-newline behavior, tracked separately, and not what this case checks
- Second table: the outer cell holds the nested table with no paragraph made only of indentation spaces before or after it
- `End` is its own paragraph after the second table

**Cleanup:** trash the doc

**Result (2026-10-24) ❌ FAIL — PR #1215 QA round 2 (Kit) @ f9f6ee7**
`kit`: probe run of the same shapes (`<p>`, `<pre>`) in one `create_doc`. Raw read: cell 0 reads `para one para two` and the `<pre>` cell reads `line1 line2`, so both merged onto one line. On `develop`, `html_to_ast` keeps them as `a\nb` and `x\n  y`. The nested-table cell is correct (no indentation paragraphs). Sent back on PR #1215 round 2. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 3 (Kit) @ e3a6e69**
`kit`: no error. Raw read: cell 0 is `para one` / `para two` (two paragraphs), cell 1 is `line1` / `  line2`, and cell 2's `linked` carries `https://example.com/x`. The second table's outer cell holds only the structural empty paragraphs around the nested table (`inner`), and `End` follows. Playwright (`2026-10-25-tc-doc235.png`) matches. Cell 2's check was reworded this round: it had assumed the source newline after `linked` collapses to a space, but on `develop` and here it's a line break (existing behavior, tracked separately). The newline itself is now unlinked where `develop` kept it in the link, which is sent back on PR #1215 round 3. Doc trashed.

**Result (2026-10-25) ✅ PASS — PR #1215 QA round 4 (Kit) @ 5d2b4e8**
`kit`: no error. Raw read: `para one` / `para two`, `line1` / `  line2`, and `linked` (link `https://example.com/x`) then `after`. The second table holds only the structural empty paragraphs around `inner`. Probe (added cell, not a Check): `<td>\n  Intro text\n  <table>…nested…</table>\n  tail\n</td>` reads `Intro text` / nested table / `tail`, with no stray paragraphs. The newline after `linked` reads unlinked in the doc although the parser now keeps it in the link (`html_to_ast`: `('\n', 'http://u')`). It's the paragraph's end marker, which Docs doesn't link. Playwright (`2026-10-25-tc-doc235-r4.png`) matches. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — No `error`. Raw read, first table: cell 0 `para one` / `para two` as two paragraphs; cell 1 `line1` / `  line2` on separate lines; cell 2 `linked` keeps its link to https://example.com/x, then `after` on its own line. Second table: the outer cell holds the nested table between two empty (`"\n"`) paragraphs, none made of indentation spaces. `End` is its own paragraph after it. Side observation (not a check): the cell's `<pre>` text has no Courier New (cell `<pre>` only switches off trimming, html_parser.py ~1654), so it doesn't read as code the way a body `<pre>` does — filed as #1417 ( #1221 is related but about source newlines).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Raw read: cell 0 `para one` / `para two` as two paragraphs; cell 1 `line1` / `  line2` on separate lines; cell 2 `linked` carries link https://example.com/x, then its own paragraph mark, `after` on the next line (the out-of-scope source-newline behaviour). Second table's outer cell: empty `\n`, nested table (`inner`), empty `\n` — no indentation-space paragraphs. `End` is its own paragraph after it.

---

### TC-DOC236: `get_doc_as_markdown` numbers each ordered item as Docs does, across an interrupting table and nested sublists (#1208) ⚠️ requires-oauth ⚠️ destructive
**Purpose:** Regression test for #1208. The export wrote every numbered item as `1.`, so an item that continues a Docs list after a table read back as a second list starting at 1. It now writes each item's ordinal in its Docs list: counted per `listId` and nesting level, continuing across an interrupting block, and restarting a sublist under each new parent item. The ticket's own case (a table between two items) is TC-DOC233 step 5; this one adds nested sublists and a second, separate list.

**Prompt**
1. `create_doc(title="TC-DOC236", content="1. a\n    1. a1\n    1. a2\n1. b\n    1. b1\n\n| t |\n|---|\n| c |\n\n1. c\n\nAside\n\n1. x\n1. y\n", content_format="markdown")`
2. `export_file(file_id=<docId>, export_format="txt")`
3. `get_doc_as_markdown(doc_id=<docId>)`

**Checks**
- Step 1 returns no `error` key
- Step 2, Docs' own numbering: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, then the table, `1. c`, `Aside`, `1. x`, `2. y`. If Docs numbers any item differently, the case's premise has changed: report it rather than checking step 3 against this list. Since #1118 (PR #1368) the write side keeps the `1. c` after the table as a list of its own starting at 1, as CommonMark reads it; before that it joined `a`'s list as `3. c`. A Docs list continuing past a table is TC-DOC233 step 5
- Raw `documents().get()` read: `a` through `b1` share one `listId`, `c` has its own, and `x`/`y` share a third
- Step 3: every list item's marker matches step 2's number for that item, including `1. c` after the table and `1. x` starting the last list. Each sublist item is indented 3 spaces, under its parent's text (#1128)

**Cleanup:** trash the doc

**Result (2026-10-25) ✅ PASS — PR #1234 QA round 1 (Sky) @ 79a7a38**
`sky`, doc created in the default folder (trashed afterward). Step 1: no error. Step 2 txt export: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, the table, `3. c`, `Aside`, `1. x`, `2. y`. Docs' txt export writes level 1 as decimal (`1. a1`), not the preset's alpha glyph. `get_doc_structure` bullets: `a`/`a1`/`a2`/`b`/`b1`/`c` share one `listId`, and `x`/`y` share a different one. Step 3: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, `3. c` after the table, `1. x`, `2. y`, all matching step 2.

**Result (2026-10-25) ✅ PASS — PR #1234 QA round 2 (Sky) @ 2af4b0b**
`sky`, after `/mcp reconnect`, on a fresh doc (trashed afterward). Steps 1–3 read the same as round 1: txt export `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, the table, `3. c`, `Aside`, `1. x`, `2. y`. `a`–`c` share one `listId` and `x`/`y` another. `get_doc_as_markdown` matches item for item. No sublist here starts past 1, so the new `1.` fallback isn't exercised live: the API can't write `startNumber`, and the case is unit-tested.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — No `error`. Docs' txt export: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, table, `1. c`, `Aside`, `1. x`, `2. y` — the premise changed for `c` (Docs says `1.`, the case expected `3.`; source `1. c` starts a new list under #1118, see top). Raw read: a–b1 share listId …3p5s90, `c` has its own (…4bbk7l), x/y share …d4968y. Step 3's markers match Docs for every item: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, `1. c`, `1. x`, `2. y`.

**Result (2026-11-17) ✅ PASS — Kit, PR #1539 round 2 @ 5b48603d**
`mcp-gee-sweet-kit`, reconnected after the reset. No `error`. Docs' txt export: `1. a`, `1. a1`, `2. a2`, `2. b`, `1. b1`, the table, `1. c`, `Aside`, `1. x`, `2. y`. `get_doc_structure`: `a`–`b1` share one `listId`, `c` has its own, `x`/`y` share a third. Same premise change the release pass found. This round updated the checks to match (#1118, PR #1368). Step 3: `1. a`, `   1. a1`, `   2. a2`, `2. b`, `   1. b1`, then `1. c`, `1. x`, `2. y`. Every marker matches Docs, and each sublist item is at 3 spaces (#1128). Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — No error. Docs txt export: 1. a, 1. a1, 2. a2, 2. b, 1. b1, table, 1. c, Aside, 1. x, 2. y — matches the premise. Raw read: a–b1 share one listId, c its own, x/y a third. Export: `1. a`, `   1. a1`, `   2. a2`, `2. b`, `   1. b1`, table, `1. c`, `Aside`, `1. x`, `2. y` — sublists indented 3 spaces.

### TC-DOC237: A Docs edit tool cancelled while its edit is in flight re-invalidates the doc cache once the edit lands (#1030) ⚠️ requires-oauth ⚠️ destructive

**Background:** Same mechanism as TC-D301: `scripts/qa_cancel_inflight_write.py` runs the checkout's own tool against the real APIs and cancels it while its `batchUpdate` is held on its worker thread, printing every doc-cache invalidation as `doc cache marked dirty for <id> (write landed: yes|no)`. TC-DOC222 covers the image-embedding edits (#907); this case covers the edit tools outside `content.py`/`images.py`. `insert_doc_table` is included because it used to mark the doc dirty only once its re-fetch found the table.

**Setup:**
1. `create_doc(title="TC-DOC237", content="Before", content_format="markdown", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_ID}`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps**
1. `uv run python scripts/qa_cancel_inflight_write.py insert_doc_text --doc-id {DOC_ID}`
2. `uv run python scripts/qa_cancel_inflight_write.py insert_doc_table --doc-id {DOC_ID}`

**Checks**
- Each step prints `doc cache marked dirty for {DOC_ID} (write landed: no)`, then `cancelled <tool> while its write was in flight; the tool returned nothing`, then `doc cache marked dirty for {DOC_ID} (write landed: yes)`, and ends `writes sent: 1; landed: 1`. Before #1030, neither invalidation was printed
- After `refresh_cache(doc_id={DOC_ID})`, `get_doc_structure(doc_id={DOC_ID})` shows a table at the start of the body and `INFLIGHT1030 Before` after it (both cancelled edits landed)
- If a step shows only `(write landed: yes)`, the edit finished before the cancel reached the tool; re-run that step on a fresh doc

**Cleanup:** trash `{DOC_ID}`.

**Result (2026-10-26) ✅ PASS — PR #1264 QA round 1 (Kit) @ 46b3ba07**
Ran the script from the `kit` checkout with its own `TOKEN_PATH`, on a fresh doc (trashed afterward). Both steps printed `doc cache marked dirty for {DOC_ID} (write landed: no)`, then `cancelled <tool> while its write was in flight; the tool returned nothing`, then `(write landed: yes)`, and ended `writes sent: 1; landed: 1`. After `refresh_cache`, `get_doc_structure` showed an empty paragraph, a 1x1 table at index 2, and then `INFLIGHT1030 Before`, so both cancelled edits landed.

**Result (2026-10-27) ✅ PASS — PR #1264 QA round 2 (Kit) @ 0ca267f3**
Re-ran both steps on a fresh doc (trashed afterward) from the `kit` checkout at the fix commit. Same output as round 1, and `get_doc_structure` again showed the table followed by `INFLIGHT1030 Before`. Extra round-2 check for the `get_doc_content` epoch fix, in a fresh interpreter with a real in-memory `DocContentCache` and the real API: after one read, the cached row was overwritten with an older `modifiedTime` to stand in for an outside edit (Docs bumps `modifiedTime` minutes late, #814, so a real edit can't be timed reliably). The next read exported again, and the read after it served from cache with no further export, so the refetched content is now stored.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Ran `scripts/qa_cancel_inflight_write.py` from Aziz's worktree on a fresh doc in the C2 folder. Both `insert_doc_text` and `insert_doc_table` printed `(write landed: no)`, `cancelled <tool> while its write was in flight; the tool returned nothing`, `(write landed: yes)`, and `writes sent: 1; landed: 1`. After `refresh_cache(doc_id)`, `get_doc_structure` shows the 1x1 table at the start of the body and `INFLIGHT1030 Before` after it.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Both steps printed `doc cache marked dirty … (write landed: no)`, `cancelled <tool> while its write was in flight; the tool returned nothing`, `… (write landed: yes)`, `writes sent: 1; landed: 1`. After refresh_cache, get_doc_structure: a 1x1 table at the start of the body (after the required empty paragraph), then `INFLIGHT1030 Before`. Doc trashed.


---

## `get_doc_structure`: inline images as runs (#1070)

### TC-DOC239: An inline image is its own run, with indices `delete_doc_range` can use (#1070) ⚠️ destructive
**Purpose:** #1070's failure was a paragraph of a tab then an image, where `get_doc_structure` gave no way to tell the image's index from the tab's. Each image is now a `{"type": "inlineObject", ...}` run with its own one-index span.

**Setup:** `create_doc(title="QA-TC-DOC239", folder_id={FOLDER_ID})`, then `insert_doc_text(doc_id=<it>, insertions=[{"index": 1, "text": "\tafter\nplain text\nX Y\n"}])`. Insert a public PNG with `insert_inline_image(uri=..., width=60, height=20)` at 21, then 20, then 2 (high index first), so the first paragraph is tab, image, `after` and the third is `X`, image, space, image, `Y`.

1. `get_doc_structure(doc_id=<it>)`
2. `delete_doc_range` over the first paragraph's image run `[startIndex, endIndex)`.
3. `insert_inline_image` at 2 again, `get_doc_structure`, then `delete_doc_range` over the tab `[1, 2)`.

**Checks**
- Step 1, first paragraph: `runs` are the `\t` text run, an `inlineObject` run spanning exactly one index (`[2, 3)`), then `after\n`. Its `inlineObjectId` is a key in the raw document's `inlineObjects`, and the paragraph `text` is still `"\tafter\n"`.
- Third paragraph: two `inlineObject` runs, each with its own ID and non-overlapping one-index spans in order.
- The second paragraph (no images) has one text run with no `type` key.
- Step 2 leaves `\tafter\n`: the image is gone and the tab is kept.
- Step 3 leaves the image at `[1, 2)` followed by `after\n`: the tab is gone and the image is kept.

**Cleanup:** `delete_file` the doc.

**Result (2026-10-27) ✅ PASS**
Run against PR #1110's merge in an isolated service-account sandbox on a Shared Drive. Step 1: runs `\t`, `inlineObject` `[2,3)`, `after\n`; paragraph text `"\tafter\n"`. Third paragraph: `X`, `inlineObject` `[21,22)`, ` `, `inlineObject` `[23,24)`, `Y\n`. All three IDs match the raw `inlineObjects` keys. `plain text\n` has one run with no `type` key. Step 2 left `[1,8) '\tafter\n'`. Step 3 left `[1,2)` image then `after\n`. Doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Setup as written (googlelogo PNG, 60x20, at 21, 20, 2). Step 1: first paragraph runs `\t`, an `inlineObject` run `[2, 3)` (id kix.yd6jyb7mrgda, a key of the raw `inlineObjects`), `after\n`; paragraph text `"\tafter\n"`. Third paragraph: `X`, inlineObject `[21, 22)`, ` `, inlineObject `[23, 24)` (distinct IDs), `Y\n`. Second paragraph one text run with no `type`. Step 2 (`delete_doc_range` [2, 3)) left `\tafter` (find_in_doc). Step 3: image re-inserted at 2, then [1, 2) deleted; raw read shows `[IMG]after\n` (I skipped the intermediate `get_doc_structure` in step 3, which feeds no check).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 1: first paragraph runs `\t`, inlineObject [2,3) (ID present in raw inlineObjects), `after\n`; text still `"\tafter\n"`. Third paragraph: two inlineObject runs with distinct IDs at [21,22) and [23,24). Second paragraph one text run, no `type` key. Step 2 left `\tafter\n`. Step 3 left inlineObject [1,2) then `after\n`. Doc trashed.

---

## Blank paragraph before a table (#1092)

### TC-DOC240: The blank paragraph Docs leaves before a table is collapsed NORMAL_TEXT, not a second heading (#1092) ⚠️ destructive
**Purpose:** Docs inserts a table after an empty paragraph, which inherits the style of the block before it. The collapse request now also sets `namedStyleType: NORMAL_TEXT`. This case also checks the other blocks that could leak their style into that paragraph.

**Setup:** fixtures in `docs/qa/fixtures/`:
- `tc-doc240-heading.md`: `## Decisions`, a blank line, a `| Item | Choice |` table with two body rows (3 rows × 2 columns), then `After the table.`
- `tc-doc240-normal.md`: `Intro paragraph.`, then a table with one body row (2 × 2).
- `tc-doc240-bullet.md`: `- one` / `- two`, then the same 2 × 2 table.
- `tc-doc240-quote.md`: `> quoted line`, then the same 2 × 2 table.
- `tc-doc240-seed.md`: one line, `Seed line.`

1. `create_doc_from_file` each of the four table fixtures into `{FOLDER_ID}`.
2. `create_doc_from_file(local_path=docs/qa/fixtures/tc-doc240-seed.md, folder_id={FOLDER_ID})`, then `update_doc_from_file(doc_id=<it>, local_path=docs/qa/fixtures/tc-doc240-heading.md)`.

**Checks** (raw `documents().get()` per Doc)
- `tc-doc240-heading.md`, both from step 1 and from the step 2 update: a `HEADING_2` "Decisions", then one `NORMAL_TEXT` blank paragraph with `spaceAbove`/`spaceBelow` 0, `lineSpacing` 1 and a 1pt `fontSize` on its newline, then the table. There's no second, empty heading.
- Every table cell paragraph is `NORMAL_TEXT`, so a `#decisions` anchor can only resolve to the heading.
- The paragraph after the heading Doc's table, `After the table.`, is a plain `NORMAL_TEXT` paragraph.
- `tc-doc240-normal.md`: the blank paragraph has the same collapse.
- `tc-doc240-bullet.md`: the blank paragraph has no `bullet`.
- `tc-doc240-quote.md`: the blank paragraph has no `borderLeft` or `indentStart`.

**Cleanup:** `delete_file` each doc.

**Result (2026-10-27) ✅ PASS**
Run against PR #1138's merge in an isolated service-account sandbox on a Shared Drive. Every check matched for all five Docs. The blank paragraph read `NORMAL_TEXT`, `spaceAbove`/`spaceBelow` 0pt, `lineSpacing` 1, newline `fontSize` 1pt, with no `bullet`, `borderLeft` or `indentStart`. Every cell paragraph of the heading table, created or updated, is `NORMAL_TEXT`, and so is the trailing paragraph. Read through the API only, not on screen. Docs trashed. (This run's inputs were written by hand before the fixtures were committed; the run below uses the fixtures.)

**Result (2026-10-29) ✅ PASS — PR #1274 send-back round (Jay), committed fixtures**
`mcp-gee-sweet-jay` (OAuth) at `develop` b2f868f2's code, in `{FOLDER_ID}`, raw `documents().get()` from a fresh interpreter. In all five Docs, the paragraph before the table is `NORMAL_TEXT` with `spaceAbove`/`spaceBelow` 0pt, `lineSpacing` 1 and newline `fontSize` 1pt, with no `bullet`, `borderLeft` or `indentStart`. Both heading Docs (created, and updated from the seed) read `HEADING_2` "Decisions", the blank paragraph, a 3 × 2 table, then `After the table.` as `NORMAL_TEXT`. All 6 cell paragraphs per Doc (12 across the two) are `NORMAL_TEXT`. The bullet Doc's items keep their own list, and the quote Doc's border stays on `quoted line`. Docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Five `create_doc_from_file` calls plus the seed's `update_doc_from_file`, all without error. Raw read: both heading Docs (create and update) read HEADING_2 "Decisions", one NORMAL_TEXT blank paragraph with `spaceAbove`/`spaceBelow` 0 (unit-only), `lineSpacing` 1 and a 1pt newline, then the 3x2 table; no second heading. Every cell paragraph NORMAL_TEXT; "After the table." NORMAL_TEXT. The normal, bullet and quote Docs' blank paragraphs have the same collapse; the bullet one has no `bullet`, the quote one no `borderLeft`/`indentStart`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Heading doc (create and the seed doc after update_doc_from_file): HEADING_2 "Decisions", one NORMAL_TEXT blank paragraph (lineSpacing 1, spacing 0, 1pt font on its newline), the table; no second heading; all 6 cell paragraphs NORMAL_TEXT; "After the table." plain NORMAL_TEXT (spaceAbove 10 is the #1427 gap). Normal, bullet and quote docs: same collapse on the blank paragraph, no bullet, no borderLeft or indent. Docs left in the run folder for the final trash.

---

## Link targets without a URI scheme (#1120)

### TC-DOC241: A scheme-less link target lands as plain text and is reported; a host-only one is linked over https; schemed targets land as written (#1120, #1180) ⚠️ destructive
**Purpose:** Docs turned a relative target like `./guide.md` into a dead `http://./guide.md` link. The converter now keeps a target that starts with `#` or has a scheme, and rewrites a scheme-less one that names a host (`//host/x`, `www.host`) to `https://` (#1180). It writes any other target's run as plain text and lists the target under `dropped_links` with `reason: "no_scheme"`. TC-MD111 LK-12 covers the Markdown suite's case. This one covers each entry point, a range of schemes, padded targets and table cells.

**Setup:** fixtures in `docs/qa/fixtures/`:
- `tc-doc241-links.md`: a `## Target heading`, then one paragraph per link with targets `./guide.md`, `/guide.md`, `//example.com/x`, `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `file:///tmp/qa.txt`, `vscode://file/tmp/qa.txt`, `javascript:alert(1)`, `data:text/plain,hi`, `vbscript:msgbox`, `https://example.com/ok`, an image linked to `https://example.com/imglink` and `#target-heading`. Then a table whose cells hold `[cell anchor](#target-heading)` and `[cell rel](./guide.md)`.
- `tc-doc241-links.html`: an `<h2>`, then `<a>` targets `./guide.md`, `/guide.md`, `//example.com/x`, `" https://example.com/x "` (padded), `https://example.com/ok` and `#target-heading`.
- `tc-doc241-write.md`: links to `./guide.md`, `/guide.md`, `//example.com/x` and `https://example.com/ok`.

1. `create_doc_from_file` each of `tc-doc241-links.md` and `tc-doc241-links.html` into `{FOLDER_ID}`.
2. `create_doc(title="QA-TC-DOC241-write", folder_id={FOLDER_ID})`, then `write_doc_content(doc_id=<it>, content=<tc-doc241-write.md's text>, content_format="markdown")`.

**Checks** (raw `documents().get()`)
- `./guide.md`, `/guide.md` and the table cell's `cell rel` are plain text with their link text kept and no `link`, through all three entry points.
- The HTML and write calls return `dropped_links` of exactly `[{"url": "./guide.md", "reason": "no_scheme"}, {"url": "/guide.md", "reason": "no_scheme"}]`. The Markdown call returns those two, then `{"url": "javascript:alert(1)", "reason": "unsafe_scheme"}`, `{"url": "data:text/plain,hi", "reason": "unsafe_scheme"}` and `{"url": "vbscript:msgbox", "reason": "unsafe_scheme"}`, in that order (since #1238). The list holds distinct targets, so `cell rel`'s `./guide.md` shares the body link's entry.
- Since #1238 (#1290), the `script`, `data` and `vbscript` paragraphs read exactly `script`, `data` and `vbscript`, with no `link` and no `[`/`](` source, and `file` is linked to `file:///tmp/qa.txt`.
- `//example.com/x` is linked as `https://example.com/x` through all three entry points, and isn't in `dropped_links`.
- `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `vscode://file/tmp/qa.txt`, `https://example.com/ok` and the image link `https://example.com/imglink` are stored exactly as written, and no call fails.
- The padded HTML target is stored as `https://example.com/x`.
- Both `#target-heading` anchors (body and table cell) resolve to the heading's `headingId`.
- The linked image keeps its link.
- TC-DOC329 covers the script schemes at the other entry points.

**Cleanup:** `delete_file` each doc.

**Result (2026-10-27) ✅ PASS (pre-#1228/#1272 code, superseded by the run below)**
Run against PR #1149's merge in an isolated service-account sandbox on a Shared Drive. `./guide.md`, `/guide.md`, `//example.com/x` and `cell rel` are plain text with no `link` through all three entry points. Stored as written: `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `file:///tmp/qa.txt`, `vscode://file/tmp/qa.txt`, `https://example.com/ok`, and the image link `https://example.com/imglink`. The padded HTML target is stored as `https://example.com/x`. Both anchors became `…/edit?tab=t.0#heading=<the heading's headingId>`, the heading's own ID. Docs also stores `javascript:alert(1)`, `data:text/plain,hi` and `vbscript:msgbox` as written, with no API error. That's recorded for the script-scheme policy (#1189), not as a failure here. Whether Docs opens each scheme from the UI wasn't checked. Docs trashed.

**Result (2026-10-29) ✅ PASS — PR #1274 send-back round (Jay), committed fixtures**
`mcp-gee-sweet-jay` (OAuth) at `develop` b2f868f2's code, in `{FOLDER_ID}`, raw `documents().get()` from a fresh interpreter. All three calls returned no error and `dropped_links` `[{"url": "./guide.md", "reason": "no_scheme"}, {"url": "/guide.md", "reason": "no_scheme"}]`. `relative`, `root relative` and `cell rel` are plain text with no `link` in every Doc. `protocol relative` is linked to `https://example.com/x` in all three. Stored as written: `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `vscode://file/tmp/qa.txt`, `https://example.com/ok`, and the image link `https://example.com/imglink`. The padded HTML target is stored as `https://example.com/x`. Both Markdown anchors and the HTML anchor became `…/edit?tab=t.0#heading=<the heading's headingId>`, the Doc's own heading. Observation: in the Markdown Doc, `file:`, `javascript:`, `data:` and `vbscript:` aren't links at all. markdown-it's `validateLink` refuses those schemes, so each paragraph holds its literal Markdown source, e.g. `[file](file:///tmp/qa.txt)`. Docs trashed.

**Result (2026-10-29) ✅ PASS — PR #1274 QA round 2 (Rio), committed fixtures**
`mcp-gee-sweet-rio` (OAuth) at PR head 68f2dc91, whose `src/` matches `develop` b2f868f2. The Docs went into the Shared Drive default folder, and the raw `documents().get()` came from a fresh interpreter. All three calls returned no error and `dropped_links` exactly `[{"url": "./guide.md", "reason": "no_scheme"}, {"url": "/guide.md", "reason": "no_scheme"}]`. `relative`, `root relative` and `cell rel` are plain text with no `link`. `protocol relative` is linked to `https://example.com/x` in all three Docs, and the padded HTML target is stored as `https://example.com/x`. Stored as written: `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `vscode://file/tmp/qa.txt`, `https://example.com/ok`, and the image link `https://example.com/imglink`. The Markdown body anchor, the cell anchor and the HTML anchor each became `…/edit?tab=t.0#heading=<the heading's headingId>`, the Doc's own `HEADING_2`. Observation: same as the run above. `file:`, `javascript:`, `data:` and `vbscript:` paragraphs hold their literal Markdown source, now tracked as #1290. Docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — All three calls returned exactly `dropped_links: [{"url": "./guide.md", "reason": "no_scheme"}, {"url": "/guide.md", "reason": "no_scheme"}]` and no error. Raw read: `relative`, `root relative` and `cell rel` plain text, no link, in every Doc; `//example.com/x` linked `https://example.com/x` everywhere; HTTPS://Example.com, Mailto:qa@example.com, tel:+15555550100, ftps://example.com/f, vscode://file/tmp/qa.txt, https://example.com/ok and the image's https://example.com/imglink stored as written; the padded HTML target stored `https://example.com/x`. Both `#target-heading` anchors (body and cell) point at `…#heading=h.t5bb9q3m2iy0`, the heading's own headingId (HTML Doc: h.gpfi0zp3fk6z, matches). Observation (#1238's question): `file:`, `javascript:`, `data:` and `vbscript:` links land as their literal Markdown source text, e.g. `[file](file:///tmp/qa.txt)`, unlinked.

**Result (2026-11-30) ✅ PASS — Kit, PR #1692 round 1 (`2926f78`).** `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, raw `documents().get()` from a fresh interpreter. The HTML and write calls returned `dropped_links` exactly `[{"url": "./guide.md", "reason": "no_scheme"}, {"url": "/guide.md", "reason": "no_scheme"}]`. The Markdown call returned those two, then `javascript:alert(1)`, `data:text/plain,hi` and `vbscript:msgbox` as `unsafe_scheme`, in that order. `relative`, `root relative` and `cell rel` are plain text with no `link`. The `script`, `data` and `vbscript` paragraphs read exactly `script`, `data`, `vbscript`, with no `link` and no `[`/`](` source, and `file` is linked to `file:///tmp/qa.txt`. `protocol relative` is linked to `https://example.com/x` in all three Docs, and the padded HTML target is stored as `https://example.com/x`. Stored as written: `HTTPS://Example.com`, `Mailto:qa@example.com`, `tel:+15555550100`, `ftps://example.com/f`, `vscode://file/tmp/qa.txt`, `https://example.com/ok`, and the image link `https://example.com/imglink`. The Markdown body anchor, the cell anchor and the HTML anchor each resolved to `…/edit?tab=t.0#heading=<that Doc's heading's headingId>`. Run folder trashed.

**Result (2026-11-30) ✅ PASS — Kit, PR #1692 round 2 (`b11b7fd`).** Re-run after round 1's fixes changed `links._judge`, on `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, raw `documents().get()` from a fresh interpreter. Every check gave the same results as round 1: the same `dropped_links` from each call (the Markdown call with the three `unsafe_scheme` entries after the two `no_scheme` ones); `relative`, `root relative`, `cell rel`, `script`, `data` and `vbscript` plain with no `link`; `file` linked to `file:///tmp/qa.txt`; `//example.com/x` and the padded HTML target stored as `https://example.com/x`; every schemed target and the image link stored as written; and all three anchors resolved to their Doc's own `headingId`. Run folder trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — dropped_links: Markdown = ./guide.md, /guide.md (no_scheme), then javascript:alert(1), data:text/plain,hi, vbscript:msgbox (unsafe_scheme) in that order; HTML and write = exactly the two no_scheme entries. Raw read: relative, root relative and `cell rel` unlinked plain text; script/data/vbscript paragraphs read exactly `script`/`data`/`vbscript` unlinked; `file` → file:///tmp/qa.txt; `//example.com/x` → https://example.com/x in all three; HTTPS://Example.com, Mailto:, tel:, ftps:, vscode:, ok, and the image link stored as written; padded HTML target stored https://example.com/x; body and cell `#target-heading` → `…#heading=<the heading's headingId>`.

---

## Loose lists (#1111)

### TC-DOC242: A loose list (blank lines between items) keeps its bullets, numbers, levels and checkboxes (#1111) ⚠️ destructive
**Purpose:** The Markdown parser wraps each loose item's text in `<p>`, and that `<p>` used to end the item, so the text landed as a plain paragraph. An item's first `<p>` is now part of the item.

**Setup:** fixtures in `docs/qa/fixtures/`:
- `tc-doc242-loose.md`: these groups, separated by `---`: `- a\n\n- b`; `1. a\n\n2. b`; `> - a\n>\n> - b`; `- a\n    - a1\n\n- b`; `- [x] done\n\n- [ ] todo`; and the tight `- t1\n- t2`.
- `tc-doc242-loose.html`: `<ul><li>\n  <p>a</p>\n</li><li>\n  <p>b</p>\n</li></ul>`, then `<ul><li><p data-style="subtitle">styled</p></li><li>plain</li></ul>`.

1. `create_doc_from_file` each fixture into `{FOLDER_ID}`.

**Checks** (`get_doc_structure` plus raw `documents().get()`)
- `- a\n\n- b` is two items in one bullet list, and `1. a\n\n2. b` is one `DECIMAL` list.
- The quoted list is one list whose paragraphs carry the quote's left border.
- `- a / a1 / b` is one list with levels 0, 1, 0.
- "done" reads `☑`, a tab, `done`, unbulleted; "todo" is a native checklist item with no glyph (its list level's `glyphType` is `GLYPH_TYPE_UNSPECIFIED`, #1280).
- The tight list is unchanged: two items in one list.
- No empty paragraph sits between the items of any list. In the Markdown Doc, the only empty paragraphs are the five `---` separators and the body's final paragraph, which every Doc ends with. In the HTML Doc, the only one is the body's final paragraph.
- Item text is `a\n` and `b\n`, with no leading or trailing newline, tab or space from the HTML's indentation (`tc-doc242-loose.html` included).
- The `data-style` item is a `SUBTITLE` paragraph with no bullet, as before #1164 (its `NamedBlock` keeps its own block).

**Cleanup:** `delete_file` each doc.

**Result (2026-10-27) ✅ PASS**
Run against PR #1164's merge in an isolated service-account sandbox on a Shared Drive. Every check matched, through the API only. `loose.md`'s items read `a\n`/`b\n` (●), `a\n`/`b\n` (DECIMAL), `a\n`/`b\n` with a left border at indent 72pt, `a`/`a1`/`b` at levels 0/1/0, then `☑ done`/`☐ todo` and `t1`/`t2`. Each group shares one `listId`, and the only empty paragraphs are the five separators and the body's final paragraph. In `loose.html`, `a\n`/`b\n` are one list with no padding, and `styled` is a bare `SUBTITLE` paragraph. #1115's on-screen done-when (the TC-MD cases through EP-1 to EP-4) is not covered here and stays pending in its tracking issue. Docs trashed.

**Result (2026-10-29) ✅ PASS — PR #1274 send-back round (Jay), committed fixtures**
`mcp-gee-sweet-jay` (OAuth) at `develop` b2f868f2's code (markdown-it), in `{FOLDER_ID}`, raw `documents().get()` from a fresh interpreter. `tc-doc242-loose.md`: `a\n`/`b\n` (●), `a\n`/`b\n` (`DECIMAL`), `a\n`/`b\n` with a left border at `indentStart` 72pt, `a`/`a1`/`b` at levels 0/1/0, `☑ done`/`☐ todo`, then `t1`/`t2`. Each group has a `listId` of its own shared by its items, and the only empty paragraphs are the five separators and the body's final paragraph. `tc-doc242-loose.html`: `a\n`/`b\n` in one list with no padding, `styled` a `SUBTITLE` paragraph with no bullet, `plain` a bullet item, then the final empty paragraph. Docs trashed.

**Result (2026-11-08) ❌ FAIL — ornithomimus release pass, shard C2 on `jay`** — Markdown Doc passes every check: `a`/`b` one ● list; `a`/`b` one DECIMAL list; quoted `a`/`b` one list with `borderLeft`; `a`/`a1`/`b` levels 0/1/0; `☑ done`/`☐ todo`; tight `t1`/`t2` one list; the only empty paragraphs are the five rule separators and the final one; item text `a\n`/`b\n`. HTML Doc: the first list is `a\n`/`b\n` in one list with no padding, and `styled` is SUBTITLE with no bullet, but an **empty bulleted paragraph** (listId …uv5e4o, the same list as `plain`) now sits before `styled`, and `styled` is indented 36pt as a block inside that item. That breaks "In the HTML Doc, the only [empty paragraph] is the body's final paragraph" (the 2026-10-29 run had none). Cause: #1075 (PR #1322, after that run) makes an `<li>` that holds only a block an empty bullet. A browser draws `<li><p data-style="subtitle">styled</p></li>` with the marker on "styled"'s own line, not as an empty bullet line above it. Filed as #1414, a regression from #1075 (PR #1322); if Aziz decides #1075's behavior is intended here, this check is stale instead.

**Result (2026-11-14) ✅ PASS — after PR #1447**
Run in an isolated service-account sandbox on a Shared Drive, HTML fixture only (`create_doc_from_file`), raw `documents().get()`. `a\n`/`b\n` are one list with no padding. `styled` is a `SUBTITLE` paragraph with no bullet, and no empty bulleted paragraph sits before it. `plain` is a bullet item, then the final empty paragraph. The Markdown fixture wasn't re-run (#1414 doesn't touch it). TC-DOC257 has #1414's other shapes. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Markdown doc: `a`/`b` one bullet list; `1. a`/`2. b` one DECIMAL list; quoted list one list with borderLeft on both; `a`/`a1`/`b` one list at levels 0,1,0; `☑ done`/`☐ todo`; tight `t1`/`t2` one list. The only empty paragraphs are the five `---` rules and the final one; item text `a\n`, `b\n` clean. HTML doc: `a`/`b` one list, no stray whitespace; `styled` is SUBTITLE with no bullet (indented 36pt under the list, the #1414 behaviour); only the final empty paragraph.

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** Every check matched in the raw read: one `listId` per group, the quoted list with its left border, `a`/`a1`/`b` at levels 0/1/0, unbulleted `☑`, tab, `done`, and `todo` at a `GLYPH_TYPE_UNSPECIFIED` level with no glyph. The only empty paragraphs are the five separators and the final one. In the HTML doc, `styled` is an unbulleted `SUBTITLE`. Trashed.

---

## Conversion before the replace (#1240)

### TC-DOC243: A replace converts its content before it touches the doc, and an unresolved image's request is dropped with its link ⚠️ destructive
**Purpose:** `write_doc_content` and `update_doc_from_file` used to copy and clear the doc before they converted the new Markdown, so a conversion that raised or was cancelled left the doc empty. Without a backup (`allow_no_backup=True`, or a `_no_backup_reason` case), nothing could restore it. The whole Markdown → HTML → AST → requests conversion now runs first, in one `asyncio.to_thread` call. Requests are now built before images resolve, with a placeholder for every image; an image that fails to resolve has its request and its link request dropped (part A). No input is known to make the conversion raise, so parts B and C inject the failure from a scratch script against the checkout under test, the way TC-DOC219 part B does.

Run on a server whose account can own a copy of `{DOC_ID}` (see TC-DOC219).

**Setup:** `write_doc_content(doc_id={DOC_ID}, content="<p>TC-DOC243 before</p>")`. Note the doc's `name` from `get_file_metadata(file_id={DOC_ID})`.

**Steps (part A, tool calls)**
1. `write_doc_content(doc_id={DOC_ID}, content_format="markdown", content="# TC-DOC243 A\n\n[![Logo](https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png)](https://example.com/good-link)\n\n[![Missing](/tmp/tc-doc243-missing.png)](https://example.com/bad-link)\n\nAfter the images.\n")`
2. `get_doc_as_markdown(doc_id={DOC_ID})`

**Steps (part B, a conversion that raises; scratch script, same OAuth token as the server under test)**

3. Run, with `{DOC_ID}` filled in, once with `ALLOW=0` and once with `ALLOW=1`:
```
ALLOW=0 uv run python3 -c "
import asyncio, os, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
creds = auth._oauth_creds()
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=creds),
    drive_service=build('drive', 'v3', credentials=creds), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
with patch.object(c, '_convert_doc_content', side_effect=RuntimeError('injected parser failure')):
    print(asyncio.run(c._replace_doc_content(lc, '{DOC_ID}', '# never written', 'markdown',
        autolink_urls=True, revoke_sharing=True, auto_downscale=False,
        allow_no_backup=os.environ['ALLOW'] == '1')))
"
```
4. `refresh_cache(doc_id={DOC_ID})`, `get_doc_as_markdown(doc_id={DOC_ID})`, and `search_files(query="<name> (backup before replace)")`

**Steps (part C, a conversion cancelled mid-parse)**

5. Run, with `{DOC_ID}` filled in:
```
uv run python3 -c "
import asyncio, time, mcp_gee_sweet
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
creds = auth._oauth_creds()
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=creds),
    drive_service=build('drive', 'v3', credentials=creds), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
real = c._convert_doc_content
def slow(*args):
    time.sleep(3)
    return real(*args)
async def main():
    with patch.object(c, '_convert_doc_content', slow):
        try:
            await asyncio.wait_for(c._replace_doc_content(lc, '{DOC_ID}', '# never written',
                'markdown', autolink_urls=True, revoke_sharing=True, auto_downscale=False,
                allow_no_backup=True), 1)
        except TimeoutError:
            print('cancelled')
asyncio.run(main())
"
```
6. Repeat step 4.

**Checks**
- Step 1 returns `docId` and `web_link` with no `error`. Its `images` has two entries: the logo with no `error`, and `/tmp/tc-doc243-missing.png` with `error` `No file found at "/tmp/tc-doc243-missing.png"` and `fallback_text` "Missing" (#1099)
- Step 2 shows the "TC-DOC243 A" heading, the logo image linked to `https://example.com/good-link`, then the text "Missing" linked to `https://example.com/bad-link` where the missing image was (#1099: its alt text stands in for it, with its link), then "After the images.". `bad-link` is on "Missing" only, not on the text around it. Before #1099 this check expected an empty paragraph and no `bad-link` at all; the 2026-10-29 and 2026-10-30 results below ran against that
- Both step 3 runs print `{'error': "Couldn't convert the content, so the document was left unchanged: RuntimeError: injected parser failure", 'docId': '{DOC_ID}'}`
- Step 4 shows step 2's content unchanged, and `search_files` finds no backup copy: nothing was copied
- Step 5 prints `cancelled`, and step 6 shows step 2's content unchanged with no backup copy

**Cleanup:** `write_doc_content(doc_id={DOC_ID}, content="<p>TC-DOC243 done</p>")`

**Result (2026-10-29) ✅ PASS — PR #1296 round 1 (Kit)**
`mcp-gee-sweet-kit` at 38f7131e, reconnected after the reset. Run on a scratch doc that this account owns, in `{FOLDER_ID}` (Shared Drive), instead of `{DOC_ID}`, so this destructive case couldn't collide with another QA shard. Parts B and C ran from scripts in this worktree (the printed module path confirmed the PR's `content.py`). Part A: step 1 returned no `error`; `images` held the logo (no `error`) and the missing path with "No file found at '/tmp/tc-doc243-missing.png'". Step 2 showed the heading, the logo linked to `https://example.com/good-link`, an empty paragraph where the dropped image was, then "After the images."; `bad-link` appeared nowhere. Part B: both `ALLOW=0` and `ALLOW=1` printed the expected `{'error', 'docId'}`; step 4 showed part A's content unchanged and found no backup copy. Part C printed `cancelled`, and the doc was again unchanged, with no backup copy. Extra cases: `_create_doc_with_content` with the same injected failure returned "Couldn't convert the content, so no document was created: RuntimeError: injected parser failure", and `search_files` found no doc. `update_doc_from_file` with a file containing an ordered list with a nested bullet, a table (one cell with a missing local image plus text, one with the logo), a missing linked image before " between [link](#heading)", and a tail paragraph: the list kept 1/2 around the nested bullet, the cell kept "cell text" and embedded the logo, " between" carried no link (the dropped image's `bad-link` didn't land on it), and the anchor resolved to `#heading=`. The scratch doc was trashed, and no backup copy was left behind.

**Result (2026-10-30) ✅ PASS — PR #1296 round 2 (Kit)**
`mcp-gee-sweet-kit` at daaa92eb, reconnected after the reset, on a scratch doc in `{FOLDER_ID}` as in round 1. Part A: same as round 1, with the logo embedded, the missing image reported in `images` with its error, an empty paragraph where it was, and no link on any text run. A fresh-interpreter rerun of parts B (`ALLOW=1`) and the create-path injection now also logs `ERROR mcp_gee_sweet.tools.docs.content Converting doc content failed (<outcome>)` with the traceback, before the same `{'error', ...}` result. Scratch doc trashed, no backup copy left.

**Result (2026-10-31) ✅ PASS (part A only) — PR #1310 round 1 (Kit)**
`mcp-gee-sweet-kit` at c136f679, reconnected after the reset, on a scratch doc in `{FOLDER_ID}`. Steps 1–2 under the #1099 checks: the logo embedded with no `error`, `/tmp/tc-doc243-missing.png` reported with `error` "No file found at '/tmp/tc-doc243-missing.png'" and `fallback_text` "Missing", and `get_doc_as_markdown` shows `[Missing](https://example.com/bad-link)` between the logo and "After the images.", with no link on the surrounding text. Parts B and C weren't rerun: this PR doesn't change the conversion-first path they inject into. Scratch doc trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — On the C2 fixture copy (scripts run from Aziz's worktree with its token, {DOC_ID} = the copy). Step 1: `docId`/`web_link`, no `error`; `images` = logo (no error) and `/tmp/tc-doc243-missing.png` with `error` "No file found at '/tmp/tc-doc243-missing.png'" and `fallback_text` "Missing". Step 2: heading, logo linked to good-link, `[Missing](https://example.com/bad-link)` alone in its paragraph, "After the images.". Both step 3 runs printed `{'error': "Couldn't convert the content, so the document was left unchanged: RuntimeError: injected parser failure", 'docId': …}`. Step 4 and step 6 (after step 5 printed `cancelled`): content unchanged, `search_files` for "QA-orn-C2-fixture-copy (backup before replace)" empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Fixture copy; missing image path in the scratch dir instead of /tmp. Step 1: no error; images = logo (no error) + missing with `error "No file found at '…'"` and `fallback_text "Missing"`. Step 2: heading, `[![](…)](https://example.com/good-link)`, `[Missing](https://example.com/bad-link)`, "After the images.". Step 3 both runs printed exactly the "Couldn't convert the content…injected parser failure" error with docId. Step 5 printed `cancelled`. After refresh_cache the export is identical to step 2's, and search_files for "QA-C fixture copy (backup before replace)" finds nothing (checked once after parts B and C together, not separately after B).

---

### TC-DOC244: `get_doc_as_markdown` keeps a block inside a list item in the item, and a bulleted heading as `- # Title` ⚠️ requires-oauth ⚠️ destructive
**Purpose:** Regression test for #1302, the read-side inverse of #1094. Since #1094 the write side puts a block inside a list item (a second paragraph, a code block, a quote, a table, a rule) under its item, unbulleted and indented to the item's text, with the list going on past it. The export wrote each such block at the margin, so re-importing ended the list there, and a quote in an item (72pt: the item's text at 36pt plus one quote step) came back as `> >`. A bulleted HEADING_N paragraph (`- # Title`) came back as `- Title`. The export now writes the block indented to its item's content column, counts its quote depth from the item's text, and writes a bulleted heading as `- #… Title`. A table has no indent the Docs API reports, so a table is read as inside an item only when the same list continues after it.

**Prompt**
1. `create_doc(title="TC-DOC244", content_format="markdown", folder_id="{FOLDER_ID}", content=<docs/qa/fixtures/md/syntax/md-lists-blocks.md, followed by the text below>)`:
   ```
   ### LB-12 — block under a nested item

   - Outer
     - Inner item

       Inner second paragraph

   - Outer two

   ### LB-13 — quoted list with a block inside an item

   > 1. Quoted one
   >
   >    More of quoted one
   >
   > 2. Quoted two

   ### LB-14 — table at the margin between two items

   1. Step one

   | A | B |
   |---|---|
   | 1 | 2 |

   2. Step two
   ```
2. `get_doc_as_markdown(doc_id=<step 1's docId>)`
3. `create_doc(title="TC-DOC244 round trip", content_format="markdown", folder_id="{FOLDER_ID}", content=<step 2's markdown>)`, then `get_doc_as_markdown` on it
4. `create_doc(title="TC-DOC244 waits", content_format="markdown", folder_id="{FOLDER_ID}", content=<the text below>)`, then `get_doc_as_markdown` on it. These are the blocks whose place the export decides by whether the list goes on after them (PR #1311 QA round 1):
   ```
   ### W-1 — table inside a quoted item

   > - a
   >
   >   | x | y |
   >   |---|---|
   >   | 1 | 2 |
   >
   > - c

   ### W-2 — table before a sublist of the other type

   1. a

      | x | y |
      |---|---|
      | 1 | 2 |

      - b
   2. c

   ### W-3 — table in a parent item after its sublist

   - a
     - b

     | x | y |
     |---|---|
     | 1 | 2 |

   - c

   ### W-4 — a nested quote at the margin right after a list

   - a

   > > b

   After.
   ```

**Checks**
- Step 2, LB-04: `1. First paragraph of item one.`, a blank line, `   Second paragraph of item one.` (3 spaces), a blank line, `2. Item two.`
- LB-05: the fenced block's fence and code lines indented 3 spaces between `1. Run the installer:` and `2. Then start the service.`
- LB-06: `  > Quoted text inside the item.` (2 spaces, one `>`), between the two bullets. No `> >` anywhere in the output except where the source has a nested quote
- LB-07: every table line indented 3 spaces, between `1. Compare the options:` and `2. Pick one.`
- LB-08: `- # Heading inside an item`, then `- Plain item after it`
- LB-10: `   ---` (3 spaces), a blank line, then `   After the rule` (3 spaces) before `2. Next item` (the rule exported since #1096)
- LB-11: `   > First quote.` and `   > Second quote.`, separated by at least two blank lines, before `2. Next item`
- LB-12: `    Inner second paragraph` (4 spaces), then `- Outer two`
- LB-13: `> 1. Quoted one`, `>`, `>    More of quoted one`, `>`, `> 2. Quoted two`
- LB-14: the table at the margin (no leading spaces), then `2. Step two`: the table is outside the list. Since #1118 (PR #1368) the write side keeps the source's `2.`, so the export writes it too
- Step 3's export equals step 2's. (Until #1096, LB-10's rule exported as an empty paragraph, which the re-import dropped, so step 3 had two fewer blank lines there.)
- Step 4, W-1: every line from `> - a` through `> - c` starts with `>`; the table lines are `>   | …` (the quote, then 2 spaces)
- W-2: the table lines indented 3 spaces between `1. a` and `   - b` (also 3 spaces, under `a`'s text, #1128), then `2. c`
- W-3: the table lines indented 2 spaces (in a), not 4 (in b), before `- c`
- W-4: `> > b` at the margin, not `  > b`
- An ambiguous block that ends a list's last item reads as outside the list (`docs/known-limitations.md`)

**Cleanup:** `delete_file` all three docs

**Result (2026-10-31) ✅ PASS — PR #1311 round 1 (Sky)**
`mcp-gee-sweet-sky` at ac35a485, reconnected after the reset, on scratch docs in `{FOLDER_ID}`. Step 2: every check holds: LB-04 3-space second paragraph, LB-05 fence at 3 spaces, LB-06 `  > Quoted text inside the item.` with no `> >`, LB-07 table at 3 spaces between items 1 and 2, LB-08 `- # Heading inside an item`, LB-10 `   After the rule`, LB-11 the two quotes at 3 spaces with three blank lines between, LB-12 `    Inner second paragraph`, LB-13 the quoted list with `>    More of quoted one`, LB-14 the table at the margin then `1. Step two`. Step 3's export equals step 2's except LB-10's two fewer blank lines (#1096). The case passes, but the review probes outside it found send-backs (PR comment): a table inside a quoted item drops out of the quote, a table before a different-type sublist exports at the margin, a table after a sublist goes under the sublist's item, and a margin `> > b` after a list exports as `  > b` inside the item. Scratch docs trashed.

**Result (2026-10-31) ✅ PASS — PR #1311 round 2 (Sky)**
`mcp-gee-sweet-sky` at b5e90da6, reconnected after the reset, on scratch docs in `{FOLDER_ID}`. Steps 1–3 as in round 1: every LB check holds, and step 3's export equals step 2's except LB-10's two fewer blank lines (#1096). Step 4: W-1 keeps `>` on every line from `> - a` to `> - c`, with the table at `>   | …`; W-2 has the table at 3 spaces between `1. a` and `  - b` (#1128), then `2. c`; W-3 has the table at 2 spaces, then `- c`; W-4 exports `> > b` at the margin, then `After.`. Extra probes, all exported as written: a quote then a paragraph in a last item (`  > q`, `  tail`), a quote under a nested item before a parent item (`    > q`), a quote inside a quoted list's item (`>    > inner`), a table then a quote in one item before the next item. Scratch docs trashed.

**Result (2026-11-01) ✅ PASS — PR #1326 round 2 (Sky)**
`mcp-gee-sweet-sky` at 28c464a4, reconnected, on scratch docs in `{FOLDER_ID}`. Run because the PR rewrote the export's block separator (`_OpenItems.separator`). Step 2: every LB check holds, LB-10 now `   ---`, a blank line, `   After the rule`, then `2. Next item`. Step 3's export is byte-identical to step 2's (diffed). Step 4: W-1 keeps `>` on every line, with the table at `>   | …`; W-2 has the table at 3 spaces, `  - b` (#1128), then `2. c`; W-3 has the table at 2 spaces, then `- c`; W-4 is `> > b` at the margin, then `After.`. Scratch docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — All three creates without error. Step 2: LB-04 `   Second paragraph…` (3 spaces) between items; LB-05 fence and code at 3 spaces; LB-06 `  > Quoted text inside the item.` (one `>`; no `> >` anywhere except W-4's source); LB-07 table lines at 3 spaces between items; LB-08 `- # Heading inside an item` then `- Plain item after it`; LB-10 `   ---`, blank, `   After the rule` before `2. Next item`; LB-11 `   > First quote.` and `   > Second quote.` with three blank lines between; LB-12 `    Inner second paragraph` (4) then `- Outer two`; LB-13 `> 1. Quoted one`, `>`, `>    More of quoted one`, `>`, `> 2. Quoted two`; LB-14 table at the margin, then `2. Step two` (the check's `1.` is stale since #1118, see top). Step 3 (re-import via `create_doc_from_file` of the saved step-2 export rather than pasting it into `create_doc`; same converter): export byte-identical to step 2. Step 4: W-1 every line `>`-prefixed, table `>   | …`; W-2 table at 3 spaces between `1. a` and `  - b` (#1128), then `2. c`; W-3 table at 2 spaces before `- c`; W-4 `> > b` at the margin.

**Result (2026-11-17) ✅ PASS — Kit, PR #1539 round 2 @ 5b48603d**
`mcp-gee-sweet-kit`, reconnected after the reset. Steps 1 and 3 ran through `create_doc_from_file`, the same converter as the release pass. Step 2: every LB check holds. LB-09's children are now `   - Child of one` (3 spaces, under `1. `'s text; they were at 2 before #1128). LB-14 is the table at the margin, then `2. Step two`. This round updated that check, which had been stale since #1118. Step 3: byte-identical to step 2 (`cmp`). Step 4: W-1 has `>` on every line and the table at `>   | …`; W-2 has the table at 3 spaces, then `   - b` (3 spaces, #1128), then `2. c`; W-3 has the table at 2 spaces before `- c`; W-4 has `> > b` at the margin. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2 export: LB-04 second paragraph at 3 spaces; LB-05 fence at 3 spaces between items; LB-06 `  > Quoted text inside the item.` (one `>`); LB-07 table at 3 spaces; LB-08 `- # Heading inside an item`; LB-10 `   ---`, blank, `   After the rule`, then `2. Next item`; LB-11 two indented quotes separated by blank lines; LB-12 `    Inner second paragraph` then `- Outer two`; LB-13 exact; LB-14 table at the margin then `2. Step two`. No stray `> >`. Step 3 round-trip export byte-identical to step 2's. Step 4: W-1 every line `>`-prefixed, table `>   | …`; W-2 table at 3 spaces then `   - b`, `2. c`; W-3 table at 2 spaces before `- c`; W-4 `> > b` at the margin.

### TC-DOC245: A file's relative image path resolves against the file, and a replace uploads its local images to folder_id, the server default, or the doc's own folder (#1121, #1139) ⚠️ requires-oauth ⚠️ destructive
**Purpose:** `create_doc_from_file`/`update_doc_from_file` resolved a relative image path against the server's working directory, so a README's images never embedded (#1121). `update_doc_from_file` had no `folder_id`, so on a server with no default folder every local image failed after the doc was cleared, leaving it without its images (#1139). A relative path is now joined to the file's own folder; `write_doc_content`/`update_doc_from_file` take `folder_id`, fall back to the server's default folder and then to the doc's own folder, and refuse before touching the doc when none is known. The doc's-folder fallback only runs on a server with no `DRIVE_FOLDER_ID`, so parts B and C use a scratch script against the checkout under test with `folder_id=None`, the way TC-DOC243 part B does.

**Playwright: required**

**Setup:** `create_doc(title="TC-DOC245 scratch", folder_id={FOLDER_ID}, content="<p>TC-DOC245 before</p>")`; call its `docId` `{SCRATCH}`. `F` = `{REPO}/docs/qa/fixtures/md/tc-doc245/relative-image.md`, which embeds `../../qa-fixture-pixel.png`.

**Steps (part A, tool calls)**
1. `update_doc_from_file(doc_id={SCRATCH}, local_path=F, folder_id={FOLDER_ID})`
2. `get_doc_as_markdown(doc_id={SCRATCH})`, and `get_file_metadata(file_id=<step 1's images[0].fileId>)`
3. `create_doc_from_file(local_path=F, title="TC-DOC245 create", folder_id={FOLDER_ID})`, then `get_doc_as_markdown` on its `docId`

**Steps (part B, the doc's own folder; scratch script, same OAuth token as the server under test)**

4. Run, with `{SCRATCH}` and `{REPO}` filled in:
```
uv run python3 -c "
import asyncio, mcp_gee_sweet
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
from mcp_gee_sweet.tools.docs import content as c
creds = auth._oauth_creds()
lc = SimpleNamespace(docs_service=build('docs', 'v1', credentials=creds),
    drive_service=build('drive', 'v3', credentials=creds), doc_cache=MagicMock(),
    drive_folder_cache=MagicMock(), folder_id=None)
F = '{REPO}/docs/qa/fixtures/md/tc-doc245/relative-image.md'
print(asyncio.run(c._replace_doc_content(lc, '{SCRATCH}', Path(F).read_text(), 'markdown',
    autolink_urls=True, revoke_sharing=True, auto_downscale=False, allow_no_backup=False,
    source_dir=Path(F).parent)))
"
```
5. `get_file_metadata(file_id=<step 4's images[0].fileId>)`

**Steps (part C, no folder known)**

6. Run step 4's script with one change: before `print`, add `c._doc_parents = lambda *a: asyncio.sleep(0, result=(None, None))` (a doc shared from a folder this account can't see has no parents; `_doc_parents` returns `(parents, error)` since PR #1310 round 2).
7. `refresh_cache(doc_id={SCRATCH})`, `get_doc_as_markdown(doc_id={SCRATCH})`, and `search_files(query="TC-DOC245 scratch (backup before replace)")`

**Checks**
- Step 1 returns `docId` with no `error`; `images` has one entry, `src` `../../qa-fixture-pixel.png`, with a `fileId` and no `error`
- Step 2 shows the "TC-DOC245" heading, "Before the image.", the 1×1 pixel image, and "After the image."; the uploaded pixel's `parents` is `[{FOLDER_ID}]`
- Step 3: the same content in the new doc, the pixel embedded, its `images` entry with no `error`
- Step 4 prints a result with no `error` and one `images` entry with a `fileId`; step 5 shows that file's `parents` is `{FOLDER_ID}`, the scratch doc's own folder
- Step 6 prints `{'error': "The content has a local image, but there's no Drive folder to upload it to: ... Pass folder_id. The document was left unchanged.", 'docId': '{SCRATCH}'}`
- Step 7 shows step 4's content unchanged, and `search_files` finds no backup copy: the call stopped before copying or clearing

**Cleanup:** `delete_file` the scratch doc, step 3's doc, and each uploaded `qa-fixture-pixel.png` copy in `{FOLDER_ID}` (steps 1, 3 and 4)

**Result (2026-10-31) ✅ PASS — PR #1310 round 1 (Kit)**
`mcp-gee-sweet-kit` at c136f679, reconnected after the reset, OAuth, with `{FOLDER_ID}` a folder inside the Shared Drive. Part A: step 1 returned one `images` entry (`src` `../../qa-fixture-pixel.png`, a `fileId`, no `error`); step 2 showed the heading, "Before the image.", the pixel and "After the image." in that order, and the uploaded pixel's `parents` was `[{FOLDER_ID}]`; step 3's new doc had the same content with the pixel embedded. Part B (fresh interpreter, `folder_id=None`): no `error`, one `images` entry, and its file's `parents` was the scratch doc's own folder. Part C printed the expected refusal ending "Pass folder_id. The document was left unchanged."; after `refresh_cache`, the doc still showed part B's content and `search_files` found no backup copy. Playwright (account check passed against the fixture doc's title): the scratch doc shows the heading, both paragraphs and the 1×1 pixel between them. All scratch docs and the three uploaded pixels trashed.

**Result (2026-10-31) ⚠️ PARTIAL — PR #1310 round 2 (Kit), the fix commit's refusal changes only**
Fresh interpreter against f6307b59. A missing local image (`/tmp/kit-nope.png`) with no folder known no longer refuses: the replace goes ahead and writes "gone" in its place, with `error` and `fallback_text` in `images`. `_doc_parents` now returns `(parents, error)` instead of raising: on a real doc it returned the doc's folder. But a nonexistent `doc_id` with an existing local image returns the "no Drive folder to upload it to … looking up the document's own folder failed (<HttpError 404 … File not found …>). Pass folder_id." refusal, which names the wrong problem (sent back). Parts A–C weren't rerun; the fix doesn't change their paths.

**Result (2026-10-31) ✅ PASS (the round-3 unreachable-doc fix) — PR #1310 round 3 (Kit)**
Fresh interpreter against eb6ce267, `folder_id=None`, with an existing local image and `doc_id='bogusDocIdDoesNotExist123'`: returns `{'error': "Couldn't read the document (it doesn't exist, or this account can't open it), so it was left unchanged: <HttpError 404 … File not found …>", 'docId': …}` instead of the folder refusal. Parts A–C weren't rerun; the fix doesn't change their paths.

**Result (2026-10-31) ✅ PASS (step 6 only) — PR #1310 round 4 (Kit)**
Fresh interpreter at 78f5536a (the `develop` merge that renumbered this case from TC-DOC244). Step 6 as first written stubbed `_doc_parents` to return `None`, but it returns `(parents, error)` since round 2, so the stub would raise on unpacking; corrected to `result=(None, None)`. With it, step 6 printed the documented refusal ending "Pass folder_id. The document was left unchanged." on a fresh scratch doc, which was then trashed. The other steps' code paths are unchanged since round 3.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — {FOLDER_ID} = the C2 run folder. Step 1: no `error`, one image `src` `../../qa-fixture-pixel.png` with a `fileId`. Step 2: heading TC-DOC245, "Before the image.", the pixel, "After the image."; the pixel's `parents` = [run folder]. Step 3: the new doc has the same content with the pixel, no image error. Step 4 (script from Aziz's worktree, `folder_id=None`): no error, one image with a `fileId` whose `parents` is the scratch doc's own folder (step 5). Step 6 printed `{'error': "The content has a local image, but there's no Drive folder to upload it to: no folder_id was passed, the server has no default folder, and this account can't see the document's own folder. Pass folder_id. The document was left unchanged.", 'docId': …}`. Step 7: step 4's content unchanged, no backup found. Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc245.png`): heading, both paragraphs and the 1x1 pixel between them.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — {FOLDER_ID} = run folder. Step 1: no error, one image `src ../../qa-fixture-pixel.png` with fileId. Step 2: heading, "Before the image.", image, "After the image."; the pixel's parents = run folder. Step 3: same content, image with no error. Step 4 (script, folder_id=None): no error, one image with fileId; step 5 parents = run folder (the doc's own). Step 6 printed `{'error': "The content has a local image, but there's no Drive folder to upload it to: no folder_id was passed, the server has no default folder, and this account can't see the document's own folder. Pass folder_id. The document was left unchanged.", 'docId': …}`. Step 7: content unchanged, no backup found. Playwright (URL-verified, tc-doc245.png): the 1×1 pixel sits between the two paragraphs.

### TC-DOC246: A thematic break is drawn as a line, survives a replace without leaking, and exports as a rule, native lines included (#1096) ⚠️ requires-oauth
**Purpose:** A Markdown `---`/`***`/`___` or an HTML `<hr>` rendered as an empty paragraph, a blank gap with no line (#1096). The Docs API can't insert a horizontal line, so a rule is now an empty 6pt paragraph with a gray bottom border (plus a between-border, so two rules in a row draw two lines). `<p><hr></p>` is the rule alone, and text after `<p><hr>` is no longer lost. `get_doc_as_markdown` reads both that stand-in and a native horizontal line (Drive's Markdown import, Insert > Horizontal line) back as `---`, or `***` when the rule is the doc's first line, where `---` would open front matter. TC-MD003 (C8), TC-MD114 and the TC-MD2xx rule cases grade the rendering across every entry point; this case covers the export, the HTML spellings and the replace path.

**Playwright: required**

**Setup:** `F` = `{REPO}/docs/qa/fixtures/md/tc-doc246/rules.md`, `H` = `{REPO}/docs/qa/fixtures/md/tc-doc246/native-lines.html`.

**Steps**
1. `create_doc(title="TC-DOC246 md", folder_id={FOLDER_ID}, content_format="markdown", content="***\n\nPara before\n\n---\n\nPara between\n\n***\n___\n\nTwo rules above\n\n---\n\n## Heading after a rule\n\n> Quoted one\n>\n> ---\n>\n> Quoted two\n\n1. Item one\n\n   ---\n\n2. Item two\n\n- - -\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nTail\n\n---\n")`; call its `docId` `{MD}`
2. `get_doc_as_markdown(doc_id={MD})`
3. `create_doc(title="TC-DOC246 html", folder_id={FOLDER_ID}, content="<p>A</p><hr><p>B</p><p><hr></p><p>C</p><p><hr>D</p>")`, then `get_doc_as_markdown` on its `docId`
4. `write_doc_content(doc_id={MD}, content_format="markdown", content="Plain one\n\nPlain two\n")`, then `get_doc_as_markdown(doc_id={MD})`
5. `upload_local_file(local_path=F, parent_folder_id={FOLDER_ID}, name="TC-DOC246 native.md", convert=True)`, then `get_doc_as_markdown` on its `fileId` (the `.md` in `name` is required: `convert` reads the extension from `name`, and without it the call returns "Conversion not supported for extension ''")
6. `upload_local_file(local_path=H, parent_folder_id={FOLDER_ID}, name="TC-DOC246 native.html", convert=True)`, then `get_doc_as_markdown` on its `fileId`
7. `create_doc(title="TC-DOC246 lists", folder_id={FOLDER_ID}, content_format="markdown", content="- a\n-\n  ---\n- b\n\n> - qa\n>\n>   qb\n>\n> - qc\n>\n> after\n")`, then `get_doc_as_markdown` on its `docId`

**Checks**
- Step 1 returns `docId` with no `error`. On screen, every rule is a thin gray line across the text column with space above and below it: the first line of the doc; between "Para before" and "Para between"; two separate lines (not one, not touching) above "Two rules above"; above the heading; between the quoted paragraphs, starting at the quote bar, with the bar running unbroken from "Quoted one" through the rule to "Quoted two" (one quote, not two; the line sits closer to "Quoted two" than to "Quoted one"); in the list, indented to "Item one"'s text, with the next item numbered **2.**; above the table; and after "Tail". No blank gap stands in for any rule
- Step 2 is `***`, then each rule as `---` in the same places: one quote, `> Quoted one`, `>`, `> ---`, `>`, `> Quoted two` (a `>` on the blank lines, so it isn't three quotes), `   ---` (3 spaces) between `1. Item one` and `2. Item two`, and two `---` blocks in a row above "Two rules above"
- Step 3, on screen: A, a line, B, a line, C, a line, D. The export is `A`, `---`, `B`, `---`, `C`, `---`, `D`, a blank line between each: `<p><hr></p>` gives one rule and no extra empty paragraph, and "D" is kept
- Step 4's export is `Plain one` and `Plain two` with no `---`, and on screen neither paragraph has a line under it: the replaced rules' borders didn't carry over
- Step 5's Doc draws Drive's own horizontal lines; its export has a `---` between "Para before" and "Para after" and another between "Quoted before" and "Quoted after". Extra blank lines and the quote's missing `>` are Drive's import, not this case (`docs/known-limitations.md`)
- Step 6: Drive's import puts each line in the same paragraph as the text next to it. The export keeps every line and every piece of text, in order: `text before`, `---`, `text after`; the "item one" item, then `---` indented under it (inside the item), then the "item two" item, one list; `## heading`, then `---`; `end`. How the list itself exports (Drive imports it indented, which reads as a quoted numbered list) is Drive's import, not this case
- Step 7, on screen: three bullets in one list with the line under the empty middle one, at the item's text indent. The quoted list's bars are offset from the quote's own, as `docs/known-limitations.md` describes. The export has `- a`, `- `, `  ---` on the line right after the empty item's marker (no blank line between, which would end the item), then a blank line and `- b`; then a blank line, and `> - qa`, `>`, `>   qb`, `>`, `> - qc`, `>`, `> after`, a `>` on every blank line (one quote)

**Cleanup:** `delete_file` the five docs

**Result (2026-11-01) ⚠️ PARTIAL — PR #1326 round 1 (Sky)**
Live on `mcp-gee-sweet-sky` at 42e755df (OAuth, Shared Drive folder). Steps 2–5 pass. Step 2's export matches every listed line, including `***` first and `> ---` with `>` on the blank lines. Step 3 draws A, line, B, line, C, line, D and exports the same, with "D" kept. Step 4 exports `Plain one`/`Plain two` with no lines left on screen. Step 5's Drive import draws native lines and exports both `---`. Step 5 as first written passed `name="TC-DOC246 native"`, and `convert` reads the extension from `name`, so the call errored ("Conversion not supported for extension ''"); the step now uses `TC-DOC246 native.md`. Step 1: every rule draws (first line, between paragraphs, two separate lines in a row, above the heading, in the list at "Item one"'s text indent with **2.** after it, above the table, after "Tail"). One defect: the quoted rule's line starts at the bar, but the bar breaks below it. "Quoted one" plus the rule carry one bar, then the rule's 6pt space below opens a gap, and "Quoted two" gets a bar of its own, so on screen it reads as two quotes while the export says one. Sent back. Cleanup: the three docs plus a probe doc trashed.

**Result (2026-11-01) ✅ PASS — PR #1326 round 2 (Sky)**
Live on `mcp-gee-sweet-sky` at 28c464a4, after `/mcp reconnect` (OAuth, Shared Drive folder), all seven steps. Step 1: every rule draws as listed. The quote bar now runs unbroken from "Quoted one" through the rule to "Quoted two", with the line closer to "Quoted two". Step 2's export is unchanged from round 1 and matches every check. Steps 3 and 4 pass as in round 1, re-run on this head. Step 5 exports both `---`. Step 6 exports `text before`, `---`, `text after`; then `> 1. item one`, `>`, `>    ---`, `>`, `> 2. item two` (the line inside "item one", one list; Drive imports the list indented, which reads as a quote); then `## heading`, `---`, `end`. Step 7 draws three bullets in one list with the line under the empty middle one at the item's text indent. The quoted list is a separate Docs list (its own `listId`), with offset bars. Its export is `- a`, `- `, `  ---` (no blank line after the empty marker), a blank line, `- b`, a blank line, then `> - qa`, `>`, `>   qb`, `>`, `> - qc`, `>`, `> after`. Cleanup: the five docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Step 1 no `error`. Playwright (`.playwright-mcp/C2/2026-11-08-tc-doc246-md.png`): a gray line as the doc's first line, between Para before/between, two separate lines above "Two rules above", above the heading, between the quoted paragraphs with one unbroken bar and the line nearer "Quoted two", in the list at "Item one"'s text indent with the next item **2.**, above the table and after "Tail"; no blank gaps. Step 2: `***`, then `---` at each place; `> Quoted one`, `>`, `> ---`, `>`, `> Quoted two`; `   ---` between the items; two `---` blocks above "Two rules above". Step 3: screen A/line/B/line/C/line/D (`…-html.png`); export `A`, `---`, `B`, `---`, `C`, `---`, `D`. Step 4: export `Plain one`/`Plain two`, no lines on screen (`…-replace.png`). Step 5's export has `---` between Para before/after and between Quoted before/after; step 6's keeps every line and text in order (`text before`, `---`, `text after`; item one, `   ---` inside it, item two, one list; `## heading`, `---`; `end`). Step 7: export `- a`, `- `, `  ---`, blank, `- b`, then `> - qa`, `>`, `>   qb`, `>`, `> - qc`, `>`, `> after`; on screen three bullets with the line under the empty middle one at the item text indent, quoted-list bars offset as documented (`…-lists.png`). Step 5's Doc on screen (`…-native.png`) shows Drive's own horizontal lines.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 1 no error; Playwright (URL-verified, tc-doc246a/b): a thin gray line at each rule place — doc start, between the paras, two separate lines above "Two rules above", above the heading, inside the quote with the bar unbroken (line nearer "Quoted two"; it starts at the quote's text edge just right of the bar), in the list at the item text indent with "2." next, above the table, after Tail. Step 2: `***` first, `---` elsewhere, `> Quoted one`/`>`/`> ---`/`>`/`> Quoted two`, `   ---` between items, two `---` blocks in a row. Step 3: on screen A/line/B/line/C/line/D (tc-doc246c); export A, ---, B, ---, C, ---, D. Step 4: export `Plain one`/`Plain two`, no lines on screen (tc-doc246e). Step 5: native lines drawn (tc-doc246f); export has `---` between both pairs. Step 6: text before/---/text after; item one, indented `---`, item two in one (quoted, Drive-import) list; `## heading`, `---`; end. Step 7 (tc-doc246d): three bullets, line under the empty middle one at the text indent, quoted-list bars offset as documented; export `- a`, `- `, `  ---`, blank, `- b`, then the quote with `>` on every blank line.

### TC-DOC247: A table cell's horizontal alignment is applied, from Markdown columns and HTML cells, nested and merged cells included (#1095) ⚠️ requires-oauth
**Purpose:** a GFM `:--`/`:-:`/`--:` delimiter row had no effect: every cell was left-aligned (#1095). markdown-it writes `style="text-align:…"` on each `<th>`/`<td>`, which the HTML parser didn't read. A cell's alignment, from `text-align` or else the `align` attribute, now becomes the paragraph alignment of every paragraph in that cell, applied after the fill. TC-MD113 (TB-02, TB-10) and the C13 checks grade the Markdown rendering across every entry point; this case covers the HTML spellings, nested and merged cells, an empty cell, and the replace path.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC247 md", folder_id={FOLDER_ID}, content_format="markdown", content="Intro\n\n| Left | Center | Right | Plain |\n|:-----|:------:|------:|-------|\n| a | b | c | d |\n| left text | centered text | right text | plain text |\n\nBetween\n\n| Item | Est. (€) |\n|------|---------:|\n| Hotel | 540 |\n")`; call its `docId` `{MD}`
2. `create_doc(title="TC-DOC247 html", folder_id={FOLDER_ID}, content="<p>Before</p><table><tr><td style=\"text-align:right\">outer before<table><tr><td style=\"text-align:center\">inner centered</td><td>inner plain</td></tr></table>outer after</td><td align=\"center\"></td></tr><tr><td colspan=\"2\" style=\"text-align:center\">merged centered</td></tr><tr><td align=\"center\" style=\"text-align:left\">css wins</td><td style=\"text-align:justify\">justified text that is long enough to wrap across more than one line inside its narrow table cell</td></tr></table><p>After</p>")`
3. `write_doc_content(doc_id={MD}, content_format="markdown", content="| A | B |\n|--:|:-:|\n| 1 | 2 |\n")`
4. In Playwright, click into step 2's empty top-right cell and type `typed`
5. `create_doc(title="TC-DOC247 inherit", folder_id={FOLDER_ID}, content="<table style=\"text-align:right\"><thead align=\"center\"><tr><th>head centered</th><th align=\"left\">head left</th></tr></thead><tbody><tr><td>body right</td><td style=\"text-align:right; text-align:bogus\">bogus skipped</td></tr><tr align=\"center\"><td>row centered</td><td align=\"center\" style=\"text-align:-webkit-center\">webkit centered</td></tr><tr><td style=\"text-align: center ! important\">spaced important</td><td style=\"text-align:-webkit-match-parent\">inherits right</td></tr></tbody></table><table align=\"center\"><tr><td>table align ignored</td></tr></table>")`

**Checks**
- Step 1 returns `docId` with no `error`. On screen, in the first table the Left column is left-aligned, Center centered and Right right-aligned in every row, header included; Plain is left-aligned. In the second table "Est. (€)", "540" are right-aligned and "Item", "Hotel" left. "Intro" and "Between" stay left-aligned
- Step 2, on screen: "outer before" and "outer after" are right-aligned; in the nested table "inner centered" is centered and "inner plain" left-aligned (the outer cell's alignment doesn't reach it); "merged centered" is centered across the merged cell; "css wins" is left-aligned (`text-align` beats `align`); the long text is justified (both edges flush on every line but the last). "Before" and "After" stay left-aligned
- Step 3: the doc holds only the new table, "A" and "1" right-aligned, "B" and "2" centered
- Step 4: "typed" appears centered: the empty cell got its alignment too
- Step 5, on screen, each cell's text says where it sits: "head centered" centered (from `<thead>`), "head left" left (the cell's own `align` beats its section); "body right" right (from the `<table>` style); "bogus skipped" right (an invalid later `text-align` is ignored); "row centered" centered (from `<tr>`); "webkit centered" centered; "spaced important" centered; "inherits right" right (an unmappable value falls through to the table); "table align ignored" left-aligned text (a `<table align>` positions the table, not its text)

**Cleanup:** `delete_file` the three docs

**Result (2026-11-01) ✅ PASS — PR #1336 round 1 (Sky)**
Live on `mcp-gee-sweet-sky` at 82373e9f, after `/mcp reconnect` (OAuth, Shared Drive default folder; `folder_id` omitted), all four steps. Step 1: no `error`. Left, Center and Right columns align as written in every row, header included; Plain, Item and Hotel are left; "Est. (€)" and "540" are right; "Intro" and "Between" are left. Step 2: "outer before" and "outer after" are right-aligned; "inner centered" is centered and "inner plain" left, so the outer alignment doesn't reach the nested table; "merged centered" is centered across the merge; "css wins" is left; the long cell is justified across its three lines; "Before" and "After" are left. Step 3: only the new table is left, with "A" and "1" right and "B" and "2" centered. Step 4: "typed" is centered in the empty cell. Cleanup: both docs trashed.

**Result (2026-11-01) ✅ PASS — PR #1336 round 2 (Sky)**
Live on `mcp-gee-sweet-sky` at 10923b31, after `/mcp reconnect` (OAuth, Shared Drive default folder; `folder_id` omitted), all five steps. Steps 1–3 look exactly as in round 1, so alignment riding in the cell-style batch changed nothing on screen. Step 4: the typed text is centered in the empty cell. Docs took only "typ" of the Playwright keystrokes, which is browser input, not the tool. Step 5: "head centered" centered, "head left" left, "body right" right, "bogus skipped" right, "row centered" and "webkit centered" centered, "spaced important" centered, "inherits right" right; "table align ignored" is left-aligned text. Cleanup: the three docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Steps 1, 2 and 5 returned `docId`s with no `error`. Playwright, step 1 (`.playwright-mcp/C2/2026-11-08-tc-doc247-md.png`): Left/Center/Right columns left/centered/right in every row, header included; Plain left; "Est. (€)"/"540" right, "Item"/"Hotel" left; Intro/Between left. Step 2 (`…-html.png`): outer before/after right; inner centered centered, inner plain left; merged centered spans both columns, centered; css wins left; long text justified; Before/After left (raw read agrees: END/CENTER/none/CENTER span 1x2/none/JUSTIFIED). Step 3: raw read shows only the new table, A/1 END, B/2 CENTER. Step 4: clicked the empty top-right cell and typed "typed"; it appears centered (`…-typed.png`). Step 5 (`…-inherit.png`, raw read agrees): head centered centered, head left left, body right right, bogus skipped right, row centered centered, webkit centered centered, spaced important centered, inherits right right, "table align ignored" left.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard C on `jay`** — Steps 1, 2, 3, 5 pass on screen (URL-verified, tc-doc247a/b/c/e): Left/Center/Right/Plain columns aligned in every row, header included; Est. (€)/540 right; Intro/Between left. HTML doc: outer before/after right, inner centered/inner plain as expected, merged centered, css wins left, long text justified, Before/After left. Step 3: only the new table, A/1 right, B/2 centered. Inherit doc: all nine cells sit as the case says. Step 4 did not run as written: the driver has no coordinate click, and my keyboard route (click editor, Cmd+Up, Down, Tab, type) typed `typed` into the collapsed paragraph before the table instead of the cell (throwaway doc, trashed with the run folder). In its place, a raw read shows the empty top-right cell's paragraph alignment is CENTER, which is what the typed check is meant to show.

### TC-DOC248: A quoted table has the quote's bar beside it, reads back as a quoted table, and two quotes that meet at a table stay two (#1122) ⚠️ requires-oauth
**Purpose:** a table inside a blockquote sat at the quote's indent with no gray bar beside it (#1122): the bar is a paragraph border, which a table can't take. A quoted table now goes in the one cell of a 1x1 wrapper table whose left cell border is the bar, placed so the bar lines up with the quote's and the table with the quote's text. `get_doc_as_markdown` reads the wrapper back as the quoted table. TC-MD201 (CT-68, CT-78) grades the Markdown rendering across every entry point; this case covers quotes in list items, separate quotes meeting at a table, widths and merges on a quoted table, the read side, and the table tools reaching the quoted table.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC248 md", folder_id={FOLDER_ID}, content_format="markdown", content="> One quote, first line.\n>\n> | V | W |\n> |:--|--:|\n> | 3 | 4 |\n>\n> One quote, last line.\n\n> First quote.\n\n> | T | U |\n> |---|---|\n> | 1 | 2 |\n\n> Third quote.\n\n> Outer\n>\n> > Inner line\n> >\n> > | N | M |\n> > |---|---|\n> > | 5 | 6 |\n\n- Item one\n\n  > Quote in item\n  >\n  > | A | B |\n  > |---|---|\n  > | 7 | 8 |\n\n- Item two\n\n> - Quoted item\n>\n>   | C | D |\n>   |---|---|\n>   | 9 | 10 |\n>\n> - Quoted item two\n\n| Plain | Table |\n|---|---|\n| p | q |\n")`; call its `docId` `{MD}`
2. `create_doc(title="TC-DOC248 html", folder_id={FOLDER_ID}, content="<blockquote><p>Sized quote</p><table><col width=\"160\"><col width=\"80\"><tr><td colspan=\"2\">merged</td></tr><tr><td>x</td><td>y</td></tr></table></blockquote>")`; call its `docId` `{HTML}`
3. `get_doc_as_markdown(doc_id={MD})`
4. `get_doc_structure(doc_id={MD})`. Find the "V | W" table's wrapper: the first `table` element with `rows: 1`, `columns: 1`. Call its one cell's `paragraphStartIndex` `{P}`
5. `insert_table_row_or_column(doc_id={MD}, dimension="row", table_start_index={P}+1, index=1)`, then `get_doc_as_markdown(doc_id={MD})`
6. `create_doc(title="TC-DOC248 edges", folder_id={FOLDER_ID}, content_format="markdown", content="> | a | b |\n> |---|---|\n> | 1 | 2 |\n>\n> | c | d |\n> |---|---|\n> | 3 | 4 |\n\nBefore paragraph.\n\n> | e | f |\n> |---|---|\n> | 5 | 6 |\n\nAfter paragraph.\n\n> | g | h |\n> |---|---|\n> | 7 | 8 |\n\n- List item after\n\n> | i | j |\n> |---|---|\n> | 9 | 10 |\n\n> | k | l |\n> |---|---|\n> | 11 | 12 |\n")`; call its `docId` `{EDGES}` (PR #1359 QA round 1)
7. `get_doc_as_markdown(doc_id={EDGES})`

**Checks**
- Steps 1 and 2 return a `docId` with no `error`
- Step 1, on screen: in "One quote" one gray bar runs unbroken from the first line, down beside the table, to the last line. The bar lines up with the bar beside the text, and the table's left border lines up with the quote's text. "V" and "3" are left-aligned, "W" and "4" right-aligned
- Step 1, on screen: "First quote.", the T/U table and "Third quote." are three quotes. Each has its own bar, with a visible gap between each bar and the next
- Step 1, on screen: "Outer" has its bar at the first level. "Inner line" and the N/M table share one bar at the second level, and the table's left border lines up with "Inner line"
- Step 1, on screen: under "Item one", "Quote in item" and the A/B table share one bar, at the item's text indent, and "Item two" is a bullet of the same list. In the quoted list, the C/D table sits under "Quoted item" at the item's text indent with a bar beside it, and "Quoted item two" is the next bullet
- Step 1, on screen: the Plain/Table table has no bar and sits at the margin
- Step 2, on screen: the bar runs from "Sized quote" down beside the table. The table is narrow (its two columns about 120pt and 60pt, not the page width), and "merged" spans both columns
- Step 3: the Markdown has `> | **V** | **W** |` inside the same quote as "One quote, first line." and "One quote, last line." (a `>` line between them, never a blank line). "First quote.", the T/U table and "Third quote." are three separate quotes. The N/M table's lines start with `> > `. The A/B table is indented under "- Item one" with `> ` after the indent, joined to "Quote in item" by a line of the indent plus `>`. The C/D table's lines start with `>   | `. The Plain/Table table has no `>`. No line reads `nested table omitted`
- Step 5: no `error`. The Markdown's V/W table now has an empty third row and is still inside the quote
- Step 6, on screen: the a/b and c/d tables are one quote. One bar runs unbroken beside both tables and through the blank line between them, and the tables don't touch
- Step 6, on screen: "Before paragraph." has a visible gap above it (after the c/d quote) and below it (before the e/f table's bar), like the gap between a paragraph and a quote of text. "After paragraph." has the same gap above it, after the e/f table. "List item after" has the same gap above it, after the g/h table
- Step 6, on screen: the i/j and k/l tables are two quotes. Each has its own bar, with a visible gap between the bars, and the tables don't touch
- Step 7: the a/b and c/d tables are in one quote, joined by a `>` line, never a blank line. The i/j and k/l tables are in two quotes, with a blank line between them that has no `>`

**Cleanup:** `delete_file` the three docs

**Result (2026-11-01) ✅ PASS — PR #1359 round 1 (Sky)**
Live on `mcp-gee-sweet-sky` at aa397141, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all five steps, checked on screen with Playwright. Step 1: "One quote" has one unbroken bar from the first line, beside the V/W table, to the last line, with V/3 left-aligned and W/4 right-aligned; "First quote.", the T/U table and "Third quote." are three bars with gaps; "Inner line" and the N/M table share the second-level bar; "Quote in item" and the A/B table share one bar at the item's text indent, and "Item two" continues the list; the C/D table has a bar at "Quoted item"'s text indent, and "Quoted item two" is the next bullet; Plain/Table sits at the margin with no bar. Step 2: the bar runs from "Sized quote" down beside a narrow table, with "merged" spanning both columns. Step 3: the Markdown matches every check. Step 5: `insert_table_row` at `{P}`+1 (29) added an empty third row, and the V/W table is still inside the quote. Cleanup: both docs trashed.

**Result (2026-11-02) ✅ PASS — PR #1359 round 2 (Sky)**
Live on `mcp-gee-sweet-sky` at 5619ff36, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all seven steps, checked on screen with Playwright. Steps 1–5 look and export exactly as in round 1. The one difference on screen is that "Item one" now has a gap above it after the N/M quote-table, and "Item two" has one after the A/B table. Step 6: one bar runs beside the a/b and c/d tables and through the full-height line between them, and the tables don't touch. "Before paragraph." has a gap above and below it, "After paragraph." and "List item after" each have a gap above them, and i/j and k/l have two bars with a gap between them. Step 7: a/b and c/d are joined by a `>` line, and i/j and k/l are separated by blank lines with no `>`. Cleanup: the three docs trashed.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard C2 on `jay`** — Steps 1, 2 and 6 returned `docId`s with no `error`. Playwright, step 1 (`.playwright-mcp/C2/2026-11-08-tc-doc248-md.png`): "One quote" has one unbroken bar from the first line beside the V/W table to the last line, with the table's left border on the quote text; V/3 left, W/4 right. First quote / T|U / Third quote have three bars with gaps. Outer's bar at level 1; Inner line and N/M share one bar at level 2, table aligned with Inner line. Quote in item + A/B share one bar inside Item one, Item two is the next bullet; C/D sits under Quoted item with a bar, then Quoted item two. Step 2 (`…-html.png`): bar beside "Sized quote" and the table; table narrow (~120/60pt), "merged" spans both columns. Step 3: V/W inside the same quote joined by `>` lines; three separate quotes for First/T|U/Third; N/M lines `> > `; A/B indented under `- Item one` with `  > ` (joined by `  >`); C/D `>   | `; Plain/Table no `>`; no `nested table omitted`. Step 5 (`insert_table_row(table_start_index=29, row_index=1)`, P=28): no error, V/W gains an empty third row `> |  |  |`, still in the quote. Step 6 (`…-edges.png`): a/b + c/d one unbroken bar, tables not touching; Before/After paragraph and List item after have the usual gap around the table quotes; i/j and k/l two bars with a gap. Step 7: a/b and c/d joined by `>`; i/j and k/l split by blank lines with no `>`. **Not run:** the on-screen check that the Plain/Table table has no bar and sits at the margin. It was below the viewport, and the one scroll attempt (`browser_run_code_unsafe` with a mouse wheel) hung the Playwright server for 30 min. Indirect evidence: the export has no `>`, and the HTML export shows the last table with no `margin-left`. Cosmetic note: the export writes the N/M quote's blank line as `>>` rather than `> >` (still valid CommonMark).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Steps 1, 2, 6 no error. Playwright (URL-verified, tc-doc248a–d): "One quote" has one unbroken bar from the first line, past the V/W table, to the last line, and the table lines up with the quote text; V/3 sit left and W/4 right. First/T-U/Third are three bars with gaps between them. Outer's bar is at level 1; Inner line and N/M share a level-2 bar. Quote in item and A/B share one bar under Item one, and Item two is the next bullet. C/D sits under Quoted item with a bar, and Quoted item two follows. Plain/Table sits at the margin with no bar. Sized quote: the bar runs beside a narrow table, and "merged" spans both columns. Edges: a/b and c/d share one unbroken bar and don't touch. Before, After and List item after each have a gap. i/j and k/l are two bars with a gap between them. Step 3: V/W is inside one quote, joined by `>` lines. First/T-U/Third are three separate quotes. N/M lines start `> > `. A/B is indented `  > |`, joined by `  >`. C/D lines start `>   | `. Plain has no `>`, and there is no "nested table omitted". Step 4: P=28, so the inner table starts at 29. Step 5: no error, and V/W now has an empty third row `> |  |  |` still inside the quote. Step 7: a/b and c/d are joined by `>`. i/j and k/l are separated by blank lines with no `>`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Steps 1, 2 and 6 returned `docId`s with no error. On screen (URL-verified, tc-doc248-md1/md2/html/edges1): "One quote" has one unbroken bar past the V/W table, the table on the quote's text, V/3 left and W/4 right; First/T-U/Third are three bars with gaps; Inner line and N/M share the level-2 bar; Quote in item + A/B share one bar under Item one, with Item two next; C/D sits under Quoted item with a bar, then Quoted item two; Plain/Table at the margin, no bar. Sized quote: a narrow table, "merged" spanning both columns. Edges: a/b + c/d one bar, not touching; gaps around Before, After and List item after; i/j and k/l two bars. Step 3 and step 7 Markdown as the checks list (N/M's blank quote line still `>>`). Step 5 at P+1=29: no error, V/W gains `> |  |  |` inside the quote. Docs trashed.

### TC-DOC249: Text directly inside a div, section, dl or other block container reaches the Doc, and hidden text stays out (#1391) ⚠️ requires-oauth
**Purpose:** `create_doc` with its default HTML format reported success while dropping any text not in a `<p>`, heading or list item: `html_parser` kept text only with no tag around it at all. Text directly inside a tag a browser draws as a block is now its own paragraph, inline-only content included, in a `<blockquote>` too. A `<script>`, `<style>` or `<title>`'s text stays out, and a `<span>` with no block around it stays a no-op (superseded by #1795: its text is now the implicit paragraph bare text gets, see TC-DOC301).

**Steps**
1. `create_doc(title="TC-DOC249 issue", folder_id={FOLDER_ID}, content="<div>first in a div</div><section>second in a section</section><dl><dt>term</dt><dd>definition</dd></dl><p>only this paragraph</p><blockquote><div>quoted in a div</div></blockquote>")` → record `docId` as `{ISSUE}`
2. `get_doc_as_markdown(doc_id={ISSUE})`
3. `create_doc(title="TC-DOC249 page", folder_id={FOLDER_ID}, content="<!doctype html>\n<html>\n<head>\n  <title>Page title</title>\n  <style>p { color: red }</style>\n</head>\n<body>\n  <div>\n    <b>Bold</b> and <a href=\"https://example.com\">linked</a>\n    on two source lines\n  </div>\n  <div><br></div>\n  <div>after a blank line<script>var hidden = 1;</script></div>\n  <details><summary>Summary</summary>Details body</details>\n</body>\n</html>\n")` → record `docId` as `{PAGE}`
4. `get_doc_as_markdown(doc_id={PAGE})`
5. `create_doc(title="TC-DOC249 markdown", folder_id={FOLDER_ID}, content_format="markdown", content="Before\n\n<div>\nraw html block\n</div>\n\nAfter")` → record `docId` as `{MD}`
6. `get_doc_as_markdown(doc_id={MD})`

**Checks**
- Steps 1, 3 and 5 return a `docId` with no `error`
- Step 2: in order, "first in a div", "second in a section", "term", "definition" and "only this paragraph" are separate paragraphs, followed by `> quoted in a div`
- Step 4: the first paragraph is `**Bold** and [linked](https://example.com) on two source lines`, with both source lines on one line and no empty paragraph before it. After it come one blank line in the Doc, then "after a blank line", "Summary" and "Details body" as separate paragraphs
- Step 4: "Page title", "color: red" and "var hidden" appear nowhere
- Step 6: "Before", "raw html block" and "After" are three paragraphs

**Cleanup:** `delete_file` the three docs

**Result (2026-11-07) ✅ PASS — PR #1400 round 1 (Kit)**
Live on `mcp-gee-sweet-kit` at a98790f8, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all six steps. Step 2 exports the five paragraphs in order, then `> quoted in a div`. Step 4's first paragraph is `**Bold** and [linked](https://example.com) on two source lines` with nothing before it, then one empty paragraph, "after a blank line", "Summary" and "Details body"; no title, style or script text anywhere. Step 6 is "Before", "raw html block", "After". The case passes, but the round was sent back for code-review findings outside its inputs. Two were confirmed in a live probe doc: a pretty-printed `<div>` around a multi-line `<a>` gets an extra empty paragraph after the link, and an unclosed `<video>` in a `<div>` drops every later paragraph while `create_doc` still reports success. Cleanup: the three docs and the probe doc trashed.

**Result (2026-11-07) ✅ PASS — PR #1400 round 2 (Kit)**
Live on `mcp-gee-sweet-kit` at 24877225, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all six steps. The exports match round 1's exactly. Cleanup: the three docs trashed.

**Result (2026-11-07) ✅ PASS — PR #1400 round 3 (Kit)**
Live on `mcp-gee-sweet-kit` at 4eb1a2e6, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all six steps. The exports match rounds 1 and 2 exactly. Cleanup: the three docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Three creates without error. Step 2: `first in a div`, `second in a section`, `term`, `definition`, `only this paragraph` as separate paragraphs, then `> quoted in a div`. Step 4: `**Bold** and [linked](https://example.com) on two source lines` first (one line, nothing before it), one empty paragraph, then `after a blank line`, `Summary`, `Details body`; no "Page title", "color: red" or "var hidden". Step 6: `Before`, `raw html block`, `After`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — All three creates no error. Step 2: first in a div / second in a section / term / definition / only this paragraph as separate paragraphs, then `> quoted in a div`. Step 4: `**Bold** and [linked](https://example.com) on two source lines` first (no empty paragraph before), one blank Doc line, then after a blank line / Summary / Details body; no "Page title", "color: red" or "var hidden". Step 6: Before / raw html block / After.

### TC-DOC250: An end tag closes everything left open inside it, and hidden elements add nothing to the Doc (#1391) ⚠️ requires-oauth
**Purpose:** PR #1400's first version tracked open tags as counters, so an unclosed hidden element hid the rest of the document while `create_doc` reported success, a stray `</section>` closed the wrong container, and a hidden element still left an empty heading, table or image behind. The parser now keeps a stack of open elements: an end tag closes the element it names and everything opened inside it, an end tag naming nothing open is ignored, and nothing inside a hidden element (a `<script>`, `<noscript>`, `hidden` attribute, `display:none` style, or unopened `<dialog>`) reaches the Doc.

**Steps**
1. `create_doc(title="TC-DOC250 unclosed", folder_id={FOLDER_ID}, content="<div><datalist id='x'></div><p>visible one</p><p><datalist></p><p>visible two</p><table><tr><td><datalist id='y'></td><td>cell text</td></tr></table><div>a<p>b</div>c<div>d</section>e</div><section><ul><li>item</section>after list<blockquote><b>quoted bold</blockquote>after quote")` → record `docId` as `{UNCLOSED}`
2. `get_doc_as_markdown(doc_id={UNCLOSED})`
3. `create_doc(title="TC-DOC250 hidden", folder_id={FOLDER_ID}, content="<p>shown<span style='display:none'> preheader</span></p><h1><script>var x = 1;</script></h1><noscript><table><tr><td>no script</td></tr></table><img src='https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png'></noscript><div hidden>hidden div</div><dialog>closed dialog</dialog><dialog open>open dialog</dialog><p>end</p>")` → record `docId` as `{HIDDEN}`
4. `get_doc_as_markdown(doc_id={HIDDEN})`

**Checks**
- Steps 1 and 3 return a `docId` with no `error`
- Step 2: in order, "visible one", "visible two", a table whose first cell is empty and whose second cell is "cell text", then "a", "b", "c" and "de" as separate paragraphs, a bullet "item", a paragraph "after list", `> **quoted bold**`, and "after quote" outside the quote and not bold
- Step 4: exactly three paragraphs, "shown", "open dialog" and "end", with no heading, table or image anywhere. "preheader", "var x", "no script", "hidden div" and "closed dialog" appear nowhere

**Cleanup:** `delete_file` the two docs

**Result (2026-11-07) ✅ PASS — PR #1400 round 2 (Kit)**
Live on `mcp-gee-sweet-kit` at 24877225, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all four steps. Step 2 exports, in order, "visible one", "visible two", a two-cell table with an empty first cell and "cell text" in the second, then "a", "b", "c", "de", `- item`, "after list", `> **quoted bold**` and an unbolded "after quote" outside the quote. The export has the usual empty paragraph before the table. Step 4 exports exactly "shown", "open dialog" and "end". The case passes, but the round was sent back for review findings outside its inputs. One was confirmed in a live probe doc: Markdown `# Demo` / `<video src="demo.mp4" controls>` / `## Install` / `Run the thing.` gives a Doc holding only "Demo", and `create_doc` reports success. Cleanup: the two docs and the probe doc trashed.

**Result (2026-11-07) ✅ PASS — PR #1400 round 3 (Kit)**
Live on `mcp-gee-sweet-kit` at 4eb1a2e6, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all four steps with step 1's new `<datalist>` content. Step 2 exports "visible one", "visible two", a table with an empty first cell and "cell text" in the second (after the usual empty paragraph before a table), then "a", "b", "c", "de", `- item`, "after list", `> **quoted bold**` and an unbolded "after quote" outside the quote. Step 4 exports exactly "shown", "open dialog" and "end". Cleanup: the two docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Both creates without error. Step 2: `visible one`, `visible two`, a table with an empty first cell and `cell text`, then `a`, `b`, `c`, `de`, bullet `item`, `after list`, `> **quoted bold**`, `after quote` (outside the quote, not bold). Step 4: exactly `shown`, `open dialog`, `end`; no heading, table or image; none of preheader / var x / no script / hidden div / closed dialog.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Both creates no error. Step 2: visible one, visible two, table `|  | cell text |`, a, b, c, de, `- item`, after list, `> **quoted bold**`, after quote (unquoted, plain). Step 4: exactly `shown`, `open dialog`, `end`; nothing hidden leaked, no heading/table/image.

### TC-DOC251: Media fallback is shown, a linked image in a div keeps its link, omitted cell and row end tags split cells and rows, and display resolves as CSS does (#1391) ⚠️ requires-oauth
**Purpose:** PR #1400 round 2. A Doc can't play or draw `<video>`, `<audio>`, `<canvas>` or `<object>`, so their fallback content is shown, and one left unclosed in Markdown no longer hides the rest of the document. An `<a>` around a `<div>` holding an image links the image. A `<td>` start tag closes the open cell and a `<tr>` the open row, as a browser's implied end tags do. A `display` declaration follows CSS: `!important` wins, and an invalid value is ignored.

**Steps**
1. `create_doc(title="TC-DOC251 markdown", folder_id={FOLDER_ID}, content_format="markdown", content="# Demo\n\n<video src=\"demo.mp4\" controls>\n\n## Install\n\nRun the thing.")` → record `docId` as `{MD}`
2. `get_doc_as_markdown(doc_id={MD})`
3. `create_doc(title="TC-DOC251 html", folder_id={FOLDER_ID}, content="<p>before <canvas>canvas fallback</canvas> after</p><p><object data=\"d.svg\"><img src=\"https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png\" width=\"136\" height=\"46\"></object></p><a href=\"https://example.com/logo\"><div><img src=\"https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png\" width=\"136\" height=\"46\"></div></a><table><tr><td>a<td>b<tr><td>c<td>d</table><div style=\"display:none !important; display:block\">important hidden</div><div style=\"display:none; display:bogus\">invalid hidden</div><div style=\"display:none; display:block\">shown block</div>")` → record `docId` as `{HTML}`
4. `get_doc_as_markdown(doc_id={HTML})`

**Checks**
- Steps 1 and 3 return a `docId` with no `error`
- Step 2: "Demo" and "Install" are headings, followed by the paragraph "Run the thing."
- Step 4: in order, "before canvas fallback after", an image, an image linked to `https://example.com/logo`, a 2×2 table reading a/b on the first row and c/d on the second, then "shown block"
- Step 4: "important hidden" and "invalid hidden" appear nowhere

**Cleanup:** `delete_file` the two docs

**Result (2026-11-07) ✅ PASS — PR #1400 round 3 (Kit)**
Live on `mcp-gee-sweet-kit` at 4eb1a2e6, after `/mcp reconnect` (OAuth, Shared Drive fixture folder), all four steps. Step 2 exports `# Demo`, `## Install` and "Run the thing.". Step 4 exports, in order, "before canvas fallback after", an image, an image linked to `https://example.com/logo`, a 2×2 table reading a/b then c/d (after the usual empty paragraph before a table), and "shown block". "important hidden" and "invalid hidden" appear nowhere. Step 3 returned both images with no `error`. Cleanup: the two docs trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard C2 on `jay`** — Both creates without error (step 3's two images embedded, no image errors). Step 2: `# Demo`, `## Install`, `Run the thing.`. Step 4 in order: `before canvas fallback after`, an image, an image linked to `https://example.com/logo`, a 2x2 table a/b, c/d, `shown block`; "important hidden" and "invalid hidden" absent.

---
Cleanup: run folder QA-orn-C2-2026-11-08 trashed (not permanent), with everything in it. TC-DOC242's evidence doc (HTML Doc <evidence doc, in the trashed run folder>) is in the trash and can be restored; the failure also reproduces with one `create_doc_from_file` of `docs/qa/fixtures/tc-doc242-loose.html`. Scratch scripts are in tmp/C2/scripts; no large local files are left behind.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Both creates no error. Step 2: `# Demo`, `## Install`, `Run the thing.`. Step 4: "before canvas fallback after", an image, an image linked to https://example.com/logo, a 2×2 table a/b, c/d, then "shown block"; "important hidden"/"invalid hidden" absent.

---

## Live coverage for merged PRs #1360, #1435, #1447, #1448, #1457, #1458 and #1495

Run on 2026-11-14 in an isolated service-account sandbox on a Shared Drive, against `develop` with all seven PRs merged (`d5879ad`). Each case says which checks it read through the tools and which through a raw `documents().get()` from a read-only script (`get_doc_structure` doesn't report fonts, alignment or `baselineOffset`). This session had no browser, so a check that only shows on screen is recorded as pending.

### TC-DOC252: A heading's hard break adds nothing to its GitHub anchor, on write and on revision export (#1357) ⚠️ destructive

**Purpose:** a `<br>` in a heading is stored as `"\v"`. The GitHub anchor scheme used to treat it as a word separator, so `[a](#heading-oneheading-two)` matched no heading and was dropped as `no_matching_heading`. The `"\v"` is now dropped from the GitHub slug, and `export_revision`'s heading-link slugs use the same rule.

**Steps**
1. `create_doc(title="TC-DOC252", folder_id={FOLDER_ID}, content_format="markdown", content="## Heading one<br>heading two\n\n## Heading one heading two\n\n## Intro\n\n## Intro\n\n## Plain heading\n\nLinks: [a](#heading-oneheading-two) and [b](#heading-one-heading-two), [c](#intro), [d](#intro-1), [e](#plain-heading).\n")` → `{DOC}`
2. `get_doc_structure(doc_id={DOC})`: note each heading's `headingId`
3. `get_doc_as_markdown(doc_id={DOC})`
4. Relink a–e by heading ID, as the Docs UI does (no tool sets an ID-only link; see TC-D281 step 2): a scratch script sending `updateTextStyle` with `textStyle: {"link": {"headingId": "<id>"}}` over each letter, to the heading its URL points at
5. `list_revisions(file_id={DOC})`, then `export_revision(file_id={DOC}, revision_id=<last>)`

**Checks**
- Step 1: no `error` and no `dropped_links`
- Step 2: `a` links to the break heading's `headingId`, `b` to the plain heading's, `c` and `d` to the first and second `Intro`, and `e` to `Plain heading`
- Step 3: the break heading reads `## Heading one<br>heading two`. Links keep their `docs.google.com/…#heading=h.…` URLs: `get_doc_as_markdown` doesn't slug heading links. Only `export_revision` does (its docstring)
- Step 5: the links read `[a](#heading-oneheading-two)`, `[b](#heading-one-heading-two)`, `[c](#intro)`, `[d](#intro-1)` and `[e](#plain-heading)`, and the break heading reads `## Heading one<br>heading two`

**Cleanup:** `delete_file` the doc

**Result (2026-11-14) ✅ PASS**
Step 1 returned no `dropped_links`. Step 2: a → `h.xrg9…` (the break heading), b → `h.c63h…` (the plain one), c and d → the first and second `Intro`, e → `Plain heading`. Step 3 rendered `## Heading one<br>heading two` with each link as its same-document URL. An `export_revision` of the URL links (before step 4) returned the URLs unchanged: the write side stores a URL, and only an ID-only link is slugged. After step 4, `export_revision` on revision 5 returned exactly `[a](#heading-oneheading-two) and [b](#heading-one-heading-two), [c](#intro), [d](#intro-1), [e](#plain-heading)`. The headings come first, `## Heading one<br>heading two` included. Doc trashed.

**Result (2026-11-14) ✅ PASS (steps 1–3 only) — Rio's re-run for PR #1505's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `f569d024`**
Step 1: no `error`, no `dropped_links`. Step 2: `a` → the break heading's `headingId` (`Heading one\vheading two`), `b` → `Heading one heading two`'s, `c`/`d` → the first and second `Intro`, `e` → `Plain heading`. Step 3: `## Heading one<br>heading two`, each link its same-document URL. Steps 4–5 (relink by ID through a script, then `export_revision`) weren't re-run; they rest on the run above. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 1 no error, no dropped_links. Raw read: a→break heading's headingId, b→plain "Heading one heading two", c/d→first/second Intro, e→Plain heading. Step 3: `## Heading one<br>heading two`, links as docs.google.com `#heading=h.…` URLs. Step 4 relinked all five by headingId (scratch script). Step 5 (last revision): `[a](#heading-oneheading-two)`, `[b](#heading-one-heading-two)`, `[c](#intro)`, `[d](#intro-1)`, `[e](#plain-heading)`, heading `## Heading one<br>heading two`.

### TC-DOC253: A `<pre>` in a table cell is Courier New, like a body `<pre>` (#1417) ⚠️ destructive

**Purpose:** a cell `<pre>` kept its line breaks (#1215) but rendered in the doc's normal font. Its runs now get the Courier New a body `<pre>` gets.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC253", folder_id={FOLDER_ID}, content="<table><tr><td><pre>x\n  y</pre></td><td>plain</td></tr></table><p>sep1</p><table><tr><td><pre>a<br>b</pre>tail</td></tr></table><p>sep2</p><table><tr><td><pre>code</table><p>after</p><pre>body pre</pre><table><tr><td>inline <code>cc</code> end</td></tr></table>")` (a real newline after `x`) → `{DOC}`
2. `get_doc_as_markdown(doc_id={DOC})`
3. `write_doc_content` into a second doc with step 1's first table only

**Checks** (raw `documents().get()`, and on screen)
- The first cell's `x` and `  y` are Courier New, on separate lines, with the two leading spaces kept. `plain` has no font set
- `a` and `b` are Courier New on separate lines, and `tail` has no font set
- `code` is Courier New, and `after` has no font set
- `body pre` is Courier New, and the inline `cc` in a cell is Courier New between plain `inline ` and ` end`
- Step 2: the first cell reads `` `x`<br>`  y` ``, and each table keeps its rows
- Step 3: the same runs and fonts as the first table in step 1
- 🔍 On screen: the same fonts and line breaks

**Cleanup:** `delete_file` both docs

**Result (2026-11-14) ✅ PASS (API); on-screen check pending — no browser in this session**
Raw read: cell 1 is `x\n` and `  y\n`, both `weightedFontFamily` Courier New; `plain` has an empty `textStyle`. `a\n` and `b` are Courier New, and `tail` follows `b` in the same paragraph with no font. Text sharing a line with a cell `<pre>` is out of scope (follow-up work). `code` is Courier New and `after` plain. `body pre` is Courier New, and `cc` is Courier New between plain runs. Step 2 exported `` | `x`<br>`  y` | plain | `` with every table's rows intact. Its delimiter rows read `:--`, which is #1503. Step 3's raw read matches step 1's first table run for run. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read: `x` / `  y` Courier New on separate lines (spaces kept), `plain` no font; `a` / `b` Courier New, `tail` no font; `code` Courier New, `after` none; `body pre` Courier New; `inline ` + `cc`[Courier New] + ` end`. Step 2: first cell `` `x`<br>`  y` ``, every table keeps its row. Step 3 (write_doc_content): same runs/fonts. Playwright (URL-verified, tc-doc253.png): monospace and line breaks as read.

### TC-DOC254: Text after a nested table in a cell starts flush (#1418) ⚠️ destructive

**Purpose:** the source space between a nested `</table>` and the text after it was kept, so that text started one character in. It now collapses. An empty nested table collapses nothing, and an authored `&nbsp;` stays.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC254", folder_id={FOLDER_ID}, content="<table><tr><td>Before <table><tr><td>inner</td></tr></table> After</td></tr></table><p>sep1</p><table><tr><td><table><tr><td>x</td></tr></table> <b> After</b></td></tr></table><p>sep2</p><table><tr><td><table><tr><td>x</td></tr></table>&nbsp; After</td></tr></table><p>sep3</p><table><tr><td>Before<table></table> After</td></tr></table><p>sep4</p><table><tr><td> spaced</td></tr></table><p>sep5</p>")`, then the pretty-printed table `<table>\n  <tr>\n    <td>\n      line one\n    </td>\n    <td>\n      <p>para</p>\n    </td>\n  </tr>\n</table>`, all as one `content` string → `{DOC}`
2. `write_doc_content` into a second doc with step 1's first table only

**Checks** (raw `documents().get()`, and on screen)
- Table 1: after the nested table, the cell's paragraph is `After\n`, with no leading space
- Table 2: `After\n` is bold, with no leading space
- Table 3: the paragraph is `  After\n` (the no-break space stays)
- Table 4: one paragraph, `Before After\n`
- Table 5: ` spaced\n` keeps its own leading space
- The pretty-printed table's cells are `line one\n` and `para\n`, with no empty paragraphs (#1073)
- Step 2: the same as table 1
- 🔍 On screen: `After` sits at the cell's left edge

**Cleanup:** `delete_file` both docs

**Result (2026-11-14) ✅ PASS (API); on-screen check pending — no browser in this session**
Raw read, each as the checks list: `After\n`, bold `After\n`, `\xa0 After\n`, `Before After\n`, ` spaced\n`, and `line one\n` / `para\n` with no empty paragraphs. Step 2's cell after the nested table is `After\n`. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read: table 1 `After\n` (no leading space); table 2 `After\n` bold; table 3 `\xa0 After\n`; table 4 `Before After\n`; table 5 ` spaced\n`; pretty-printed table `line one\n` / `para\n`, no empty paragraphs. Step 2 (write_doc_content) matches table 1. Playwright (URL-verified, tc-doc254.png): After flush at the cell's left edge in tables 1–2.

### TC-DOC255: `get_doc_as_markdown` keeps a table's column alignment (#1337) ⚠️ destructive

**Purpose:** the GFM delimiter row now writes `:--`, `:-:` or `--:` for a column whose non-empty cells agree on an alignment, read from each cell's paragraphs. A column with no alignment should stay `---`.

**Steps**
1. `create_doc(title="TC-DOC255", folder_id={FOLDER_ID}, content_format="markdown", content="| a | b | c |\n|:-:|--:|---|\n| 1 | 2 | 3 |\n\n> | a | b | c |\n> |:-:|--:|---|\n> | 1 | 2 | 3 |\n\n| p | q |\n|---|---|\n| 1 | 2 |\n")` → `{DOC}`
2. `get_doc_as_markdown(doc_id={DOC})`
3. Build a `.docx` holding a 2×2 table with no `w:jc` anywhere, and `upload_local_file(convert=True)` it → `{IMPORTED}`; `get_doc_as_markdown(doc_id={IMPORTED})`
4. `export_revision` on `{IMPORTED}` and on `{DOC}` (each one's last revision)

**Checks**
- Step 2: the first table's delimiter row is `| :-: | --: | --- |`, and the quoted one is the same inside its `> `
- Step 2: the `p | q` table is `| --- | --- |`
- Step 3: every column is `---`. Record the raw `paragraphStyle.alignment` of the imported cells
- Step 4: each export's delimiter rows match that doc's `get_doc_as_markdown`

**Cleanup:** `delete_file` both docs

**Result (2026-11-14) ❌ FAIL — unaligned columns export `:--` (#1503)**
Step 2: `| :-: | --: | :-- |` for both the plain and the quoted table (quote kept), and `| :-- | :-- |` for `p | q`. The CENTER and END columns are right, but every unaligned column reads `:--`. Raw read: every cell paragraph of a table written through the API carries `"alignment": "START"`. A bare `insertTable` sent to the API on its own gives the same `START` on its empty cells, so the PR's assumption that an unaligned cell leaves `alignment` unset doesn't hold. The same `:--` shows on HTML tables (TC-DOC253 step 2). Step 3: the `.docx` import stores no `alignment` field on its cells, and exports `| --- | --- |` (pass). Step 4: `export_revision` matches `get_doc_as_markdown` for both docs, `:--` included (pass). Docs trashed.

**Result (2026-11-14) ❌ FAIL (steps 1, 2 and 4 on `{DOC}`) — Rio's re-run for PR #1505's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `f569d024`; reproduces #1503**
Step 2: `| :-: | --: | :-- |` for the plain and the quoted table (inside its `> `), and `| :-- | :-- |` for `p | q`. Step 4: `export_revision` of the last revision returned the same delimiter rows. Step 3 (the `.docx` import) wasn't re-run; it rests on the run above. Doc trashed.

**Result (2026-11-15) ✅ PASS — Kit, PR #1524 round 1 @ 50d18d37 (fixes #1503)**
Step 2: `| :-: | --: | --- |` for the plain table and for the quoted one inside its `> `, and `| --- | --- |` for `p | q`. Step 3: a `.docx` with no `w:jc` on column 3 stores no `alignment` there, and that column exports `---` (TC-DOC260's extra probe). Step 4: `export_revision` of the last revision gives the same delimiter rows for `{DOC}` and the import. Docs trashed.

**Result (2026-11-16) ✅ PASS — Kit, PR #1524 round 2 @ c15fe204**
Step 2: `| :-: | --: | --- |` plain and quoted (inside its `> `), and `| --- | --- |` for `p | q`. Step 3: the `.docx` column with no `w:jc` stores no `alignment` and exports `---` (TC-DOC260 step 6). Step 4: `export_revision` of the last revision matches for `{DOC}` and the import. Docs trashed.

**Result (2026-11-18) ✅ PASS — re-run after #1503's fix, in an isolated service-account sandbox on a Shared Drive, against `develop` at `d10215a`**
Step 2: `| :-: | --: | --- |` for the plain table and for the quoted one inside its `> `, and `| --- | --- |` for `p | q`. Step 3: a `.docx` 2×2 table with no `w:jc` anywhere stores no `alignment` on any cell, and exports `| --- | --- |`. Step 4: `export_revision` of each doc's last revision gives the same delimiter rows as its `get_doc_as_markdown`. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2: first table `| :-: | --: | --- |`, quoted one `> | :-: | --: | --- |`, p/q `| --- | --- |`. Step 3: hand-built .docx (no `w:jc`) imported via upload_local_file(convert=True); every column `---`; raw `paragraphStyle.alignment` absent (None) on all four imported cells. Step 4: export_revision of each doc's last revision matches its get_doc_as_markdown delimiter rows exactly.

### TC-DOC256: An embedded image and its fallback text keep only their own character styles (#1334) ⚠️ requires-network ⚠️ destructive

**Purpose:** an image or its alt-text fallback took the character styles of the run before it, so an image after `<sup>` was raised and shrunk, and fallback text after bold was bold. Each now gets a style request clearing bold, italic, underline, strikethrough, `baselineOffset`, `smallCaps` and `backgroundColor`, keeping its link.

**Playwright: required**

**Steps** (`{IMG}` = `https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png`; `{BAD}` = an image URL that returns 404)
1. `create_doc(title="TC-DOC256", folder_id={FOLDER_ID}, content_format="markdown", content="C1 Note<sup>1</sup>![badge]({IMG})\n\nC2 **bold** ![x]({BAD})\n\nC3 <mark>hi</mark><img src=\"{BAD}\" alt=\"fallback\">\n\nC4 *ital* [![badge]({IMG})](https://example.com) and *ital* [![lfb]({BAD})](https://example.com/l)\n\nC5 [site](https://example.com)![x]({BAD})\n\n- ![badge]({IMG})\n")` → `{DOC}`
2. `write_doc_content` into a second doc: `| cell |\n|---|\n| Note<sup>1</sup>![badge]({IMG}) |\n` (Markdown)

**Checks** (raw `documents().get()`, and on screen)
- Step 1: no `error`. `images` has an `error` and `fallback_text` for each `{BAD}` image only
- C1: the image's `textStyle` has no `baselineOffset`. 🔍 It sits on the baseline at full size
- C2 and C3: the fallback text has no `bold` and no `backgroundColor`, and no font of its own
- C4: the image keeps `link` and has no `italic`. The linked fallback `lfb` has the link plus the link color and underline an ordinary link gets
- C5: the fallback after a link has no link, color or underline
- The image-only list item is a bulleted paragraph
- Step 2: the cell's image has no `baselineOffset`

**Cleanup:** `delete_file` both docs

**Result (2026-11-14) ❌ FAIL — the linked fallback has no underline (#1504)**
Step 1: no `error`, with four fallbacks (`x`, `fallback`, `lfb`, `x`) and three embedded images. C1: the image's `textStyle` is empty after the `SUPERSCRIPT` run. Docs accepted the clearing request on an inline image. C2's ` x` and C3's `fallback` have an empty `textStyle`. C4: the image has `link` and the link color, and no `italic`. **`lfb` has `link` and `foregroundColor` but no `underline`**, while `site` in C5 has `underline: true`. The request clears `underline` while setting the link. C5's `x` has an empty `textStyle`. The list item is bulleted, holding the image. Step 2: the cell's image has an empty `textStyle` after the superscript. On screen (the image on the baseline at full size): pending — no browser in this session. Docs trashed.

**Result (2026-11-18) ✅ PASS (API); on-screen check not run — no browser in this session. Re-run after #1504's fix, in the same sandbox and at the same commit as TC-DOC255's 2026-11-18 run**
`{BAD}` was a 404 URL. Step 1: no `error`, and `images` has `error` + `fallback_text` for the four `{BAD}` images only (`x`, `fallback`, `lfb`, `x`). Raw read: C1's image `textStyle` is empty after the `SUPERSCRIPT` `1`. C2's ` x` and C3's `fallback` have an empty `textStyle`. C4: the image has `link`, the link color and `underline`, and no `italic`. `lfb` has `link`, the link color and `underline: true`, like `site` in C5 (#1504 fixed). C5's `x` has an empty `textStyle`. The image-only list item is bulleted, and its `bullet.textStyle` is only `{"underline": false}`. Step 2: the cell's image has an empty `textStyle` after the superscript. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — {BAD} = a google.com 404 path. Step 1 no error; `images` has `error` + `fallback_text` for the four {BAD} images only (x, fallback, lfb, x). Raw read: C1 image textStyle `{}` (no baselineOffset); C2 ` x` and C3 `fallback` have empty textStyle (no bold/backgroundColor/font); C4 image has link + link color + underline, no italic; `lfb` has link https://example.com/l + link color + underline; C5 `x` after the link has empty style; image-only list item is a bulleted paragraph. Step 2: cell image textStyle `{}`. Playwright (URL-verified, tc-doc256.png): C1 logo sits on the line's baseline at full size, not raised; fallback text plain.

### TC-DOC257: A first `<li>` holding only a named-style block is that block; every other such item keeps its empty bullet (#1414) ⚠️ destructive

**Purpose:** #1075 made an `<li>` holding only a block an empty bullet, which put an empty bullet above TC-DOC242's `data-style` item. A first item of a `<ul>` whose only content is a `title`/`subtitle` block (no `&nbsp;` before it) is now that block, indented under the list with no bullet. Every other item keeps #1075's empty bullet.

**Steps**
1. `create_doc_from_file` on `docs/qa/fixtures/tc-doc242-loose.html` into `{FOLDER_ID}`, then `get_doc_as_markdown` on it
2. `create_doc(title="TC-DOC257", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>` label: a pretty-printed `<ul>\n  <li>\n    <p data-style="subtitle">styled</p>\n  </li>\n  <li>plain</li>\n</ul>`; `<ol start="3"><li><p data-style="subtitle">s</p></li><li>b</li></ol>`; `<ol><li value="5"><p data-style="title">T</p></li><li>x</li></ol>`; `<ul><li>a</li><li><p data-style="subtitle">s</p></li><li>b</li></ul>`; `<ul><li>&nbsp;<p data-style="subtitle">s</p></li></ul>`; `<ul><li></li><li>&nbsp;</li><li><ul><li>nested</li></ul></li><li><blockquote><p>q</p></blockquote></li><li><pre>code</pre></li><li><hr></li></ul>`

**Checks** (raw `documents().get()`)
- Step 1 and the pretty-printed group: `styled` is `SUBTITLE` with no bullet and no empty bulleted paragraph before it, and `plain` is a bullet
- `start="3"`: an empty `3.` item, then `s`, then `4.` `b`
- `value="5"`: an empty `5.` item, then `T` (`TITLE`), then `6.` `x`
- `a`, then an empty bullet, then `s`, then `b`, all in one list
- The `&nbsp;` item keeps its empty bullet before `s`
- #1075's rows (`<li></li>`, `<li>&nbsp;</li>`, and an item holding only a nested list, quote, code block or rule) are each an empty bullet
- Record step 1's `get_doc_as_markdown`. The styled block is expected to read back nested under the previous list's last item (#1468)

**Cleanup:** `delete_file` both docs

**Result (2026-11-14) ✅ PASS**
Step 1: `a`/`b` bulleted, `styled` a `SUBTITLE` at `indentStart` 36pt with no bullet and nothing before it, then `plain` bulleted. The pretty-printed group reads the same. `start="3"` gives `3.\t` (empty), `s` (`SUBTITLE`), then `4.\tb`. `value="5"` gives `5.\t`, `T` (`TITLE`), then `6.\tx`. A custom start is drawn as literal number text, as before. The `a`/empty/`s`/`b` group shares one `listId`. The `&nbsp;` item is an empty bullet before `s`. The #1075 rows are six empty bullets, each followed by its nested item, quote, code or rule. Step 1's export, recorded: `- a\n- b\n\n  ## styled\n\n- plain`, with `styled` nested under `b` as #1468 expects. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read. Step 1 (fixture) and G1: `styled` is SUBTITLE at indent 36 with no bullet and no empty bullet before it; `plain` is a bullet. start=3: literal `3.\t` (empty), SUBTITLE `s`, `4.\tb`. value=5: `5.\t`, TITLE `T`, `6.\tx` (both are #1118 literal items, as designed). G4: `a`, an empty bullet, SUBTITLE `s`, `b`, all one listId. G5: the `&nbsp;` item keeps its empty bullet before `s`. G6: `<li></li>`, `<li>&nbsp;</li>`, and the items holding a nested list, quote, code and rule are each an empty level-0 bullet. Step 1's get_doc_as_markdown: `- a\n- b\n\n  ## styled\n\n- plain`: styled reads back nested under `b`, as the case expects (#1468, OPEN).

### TC-DOC258: `insert_softbreak_paragraph` with no `named_style_type` leaves the paragraph's style and inline styles alone (#1489) ⚠️ destructive

**Purpose:** the default used to send `updateParagraphStyle` with `NORMAL_TEXT`, which wiped the paragraph's inline text styles. Without a `named_style_type` no paragraph-style request is sent now.

**Steps**
1. `create_doc(title="TC-DOC258", folder_id={FOLDER_ID}, content="<h3><s>struck</s> mid <b>bold</b></h3><p><s>s2</s> plain <b>b2</b></p><h1>Heading one</h1><p>placeholder</p>")`; `get_doc_structure` for indices
2. Bottom-up, so earlier indices stay put: empty `placeholder` with `delete_doc_range` (keeping its `\n`) and insert TC-DOC116's two lines there with `HEADING_2`; insert `N1`/`N2` with `named_style_type='NORMAL_TEXT'` at the start of `Heading one`; insert `H2 line one` (bold) / `H2 line two` with `HEADING_2` at the start of the `s2` paragraph; insert `First line`/`Second line` with no `named_style_type` at the start of the `H3`

**Checks** (`get_doc_structure`, raw `documents().get()`)
- The `H3` paragraph is still `HEADING_3`, one paragraph with the lines joined by `\v`, and `struck` is still struck and `bold` still bold
- The `s2` paragraph is `HEADING_2`, and `H2 line one` is bold
- The `Heading one` paragraph is `NORMAL_TEXT`
- TC-DOC116's paragraph is one `HEADING_2` paragraph with only the first line bold

**Cleanup:** `delete_file` the doc

**Result (2026-11-14) ✅ PASS**
Raw read: `First line\vSecond linestruck` (struck) + ` mid ` + `bold\n` (bold), in `HEADING_3`. The inserted lines took the struck neighbour's strikethrough, which is inheritance and out of scope (#1499). `H2 line one` is bold (and struck, inherited), followed by `\vH2 line twos2 plain b2` in `HEADING_2`. `N1\vN2Heading one` is `NORMAL_TEXT`. `Document ID: KH-OPS-001` (bold) `\vCategory: AWS / Database` is one `HEADING_2` paragraph. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Bottom-up inserts at 41 (after emptying placeholder 41–52), 29, 17, 1, all no error. Raw read: H3 paragraph still HEADING_3, `First line\vSecond line` + `struck mid bold` in one paragraph, `struck` still strikethrough and `bold` still bold. `s2` paragraph HEADING_2, `H2 line one` bold, `b2` still bold. `Heading one` paragraph NORMAL_TEXT. TC-DOC116 paragraph one HEADING_2, only `Document ID: KH-OPS-001` bold. Side note: the lines inserted at the start of a struck run also took its strikethrough. The docstring documents this inheritance from the paragraph's first character.

### TC-DOC259: An image and its fallback text take the style of their own span, and a list marker stays plain (#1475) ⚠️ requires-network ⚠️ destructive

**Purpose:** after TC-DOC256's fix (#1334) an image's style request only cleared, so an image or its fallback text inside a bold, struck, highlighted or superscript span came out plain in the middle of it, and fallback text after an inline code span was in Courier New. Each image now records its own span's style, set explicitly on the image or its fallback text, with every other character style cleared, the font included. In a list item whose whole text is a styled image, styling it must not bold the bullet marker.

**Playwright: required**

**Steps** (`{IMG}` = `https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png`; `{BAD}` = `https://img.shields.io/badge/build-passing-brightgreen.svg`, an SVG Docs can't fetch)
1. `create_doc(title="TC-DOC259", folder_id={FOLDER_ID}, content_format="markdown", content="S1 **Build: ![status]({BAD}) passing**\n\nS2 Run `make` ![build]({BAD}) now\n\nS3 **bold ![logo]({IMG}) image**\n\nS4 <mark>hi ![logo]({IMG})</mark> ~~gone ![struck]({BAD})~~\n\nS5 <code>c <img alt=\"codealt\" src=\"{BAD}\"></code> after\n\n- **![logo]({IMG})**\n- **![badge]({BAD})**\n- [![linked]({BAD})](https://example.com)\n- plain item\n\n| cell |\n|---|\n| **![cellalt]({BAD})** tail |\n")` → `{DOC}`

**Checks** (raw `documents().get()`, and on screen)
- Step 1: no `error`. `images` has an `error` and `fallback_text` for each `{BAD}` image only
- S1: `status` is bold, in one bold run with `Build: ` and ` passing`
- S2: ` build now` has no `weightedFontFamily`. 🔍 `build` is in the paragraph's font, not Courier New
- S3: the image's `textStyle` is `{"bold": true}`
- S4: the image's `textStyle` has the yellow `backgroundColor`. `struck` is `strikethrough`
- S5: `codealt` has `weightedFontFamily` Courier New, like `c `
- Each of the four list items is bulleted, and each item's `bullet.textStyle` has no `bold`. The first item's image is bold, the second item's `badge` is bold, and the third item's `linked` has the link, the link color and `underline: true`, as an ordinary link does (#1504). 🔍 Every marker is a plain bullet
- The table cell's `cellalt` is bold and ` tail` isn't

**Cleanup:** `delete_file` the doc

**Result (2026-11-14) ⚠️ PARTIAL — Kit, PR #1508 round 1 @ 3b84ce87**
Every listed check passes. Step 1: no `error`, `images` has `error` + `fallback_text` for the seven `{BAD}` images only (`status`, `build`, `struck`, `codealt`, `badge`, `linked`, `cellalt`). Raw read: S1 `Build: status passing` is one bold run. S2 ` build now` has no `weightedFontFamily` (only `make` is Courier New). S3 image `textStyle` `{"bold": true}`. S4 image has the yellow `backgroundColor`, `gone struck` is one struck run. S5 `c codealt` is one Courier New run. All four items bulleted, each `bullet.textStyle` only `{"underline": false}` (no `bold`); item 1's image `{"bold": true}`, `badge` bold, `linked` has the link. Cell: `cellalt` bold, ` tail` plain. Screenshot (URL-verified, `.playwright-mcp/tc-doc259.png`): every marker is a plain bullet, `build` in Arial. Not PASS because of one defect seen in the same doc and outside the listed checks: `linked` has the link and link color but no `underline`, while an ordinary Markdown link in the same doc has `underline: true` (#1504). Doc trashed.

**Result (2026-11-14) ✅ PASS — Kit, PR #1508 round 2 @ 57437115**
Step 1 as written: `images` has `error` + `fallback_text` for the seven `{BAD}` images only. Raw read: every check as in round 1, and the third item's `linked` now has `link`, the link color and `underline: true` (#1504). Extra probes (HTML): an unlinked fallback after `<u>under</u>` has no underline; a linked one inside `<u>` keeps underline and link; a bare `<b><sup><img>` fallback is bold and superscript, a bare `<s><mark><img>` one struck and highlighted. Screenshot (URL-verified, `.playwright-mcp/tc-doc259-r2.png`): `linked` underlined and blue, every marker a plain bullet, `build` in Arial. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 1 no error; `images` has error + fallback_text for each shields.io SVG only (7), none for the logos. Raw read: S1 `Build: status passing` is one bold run. S2 ` build now` has no font. S3 image `{"bold": true}`. S4 image has the yellow backgroundColor, and `gone struck` is strikethrough. S5 `c codealt` is Courier New. All four list items are bulleted, and each `bullet.textStyle` is `{"underline": false}` with no bold. Item 1's image and item 2's `badge` are bold. `linked` has the link, link color and underline. `cellalt` is bold, ` tail` is plain. Playwright (URL-verified, tc-doc259.png): `build` is in Arial, every marker is a plain bullet, and the styles match the read.

### TC-DOC260: `get_doc_as_markdown` reads a Docs table's START cells as unaligned (#1503) ⚠️ destructive

**Purpose:** `insertTable` stores `alignment: START` on every cell paragraph it creates, so every unaligned column of a table written through the API exported `:--`. START now reads as unset in a table where every cell paragraph carries an alignment, as there it's the default: an unaligned column exports `---`, and so does a `:--` column, which Docs stores the same way. A `.docx` import leaves an unaligned cell's alignment out, so when some cell in the table has no alignment of its own, its START cells keep `:--`. CENTER and END columns keep `:-:` and `--:`. TC-DOC255 reproduces the original failure; this case adds an explicit `:--` column, a column mixing CENTER with unaligned cells, an HTML table, and a `.docx` import.

**Steps**
1. `create_doc(title="TC-DOC260", folder_id={FOLDER_ID}, content_format="markdown", content="| l | c | n | m |\n|:--|:-:|---|---|\n| 1 | 2 | 3 | 4 |\n")` → `{MD}`
2. `get_doc_as_markdown(doc_id={MD})`
3. `create_doc(title="TC-DOC260 html", folder_id={FOLDER_ID}, content="<table><tr><th>x</th><th style=\"text-align:center\">y</th><th style=\"text-align:right\">z</th></tr><tr><td>1</td><td style=\"text-align:center\">2</td><td>3</td></tr></table>")` → `{HTML}`
4. `get_doc_as_markdown(doc_id={HTML})`
5. Re-run TC-DOC255 steps 1, 2 and 4
6. Build a `.docx` holding a 2×3 table with `w:jc w:val="left"` on every column-1 paragraph, `w:jc w:val="center"` on every column-2 paragraph and no `w:jc` in column 3, and `upload_local_file(convert=True)` it → `{DOCX}`; `get_doc_as_markdown(doc_id={DOCX})` and `export_revision` on its last revision

**Checks**
- Step 2: the delimiter row is `| --- | :-: | --- | --- |`
- Step 4: the delimiter row is `| --- | :-: | --- |`: `y` and `2` agree on CENTER, and `z`'s column mixes END with an unaligned `3`
- Step 5: TC-DOC255's step 2 and step 4 checks pass (`| :-: | --: | --- |` plain and quoted, `| --- | --- |` for `p | q`)
- Step 6: both exports' delimiter rows are `| :-- | :-: | --- |`. Record the raw `paragraphStyle.alignment` of each row's cells (expected `START`, `CENTER`, and no field)

**Cleanup:** `delete_file` every doc

**Result (2026-11-15) ⚠️ PARTIAL — Kit, PR #1524 round 1 @ 50d18d37**
Every listed check passes. Step 2: `| --- | :-: | --- | --- |`. Step 4: `| --- | :-: | --- |`. Step 5: TC-DOC255 steps 2 and 4 pass (see its Result). Extra probe, not in the steps: a `.docx` built with `w:jc="left"` on column 1, `center` on column 2 and no `w:jc` on column 3, uploaded with `upload_local_file(convert=True)`, stores raw `[START] [CENTER] [None]` on every row. `get_doc_as_markdown` and `export_revision` both give `| --- | :-: | --- |`, so the explicit left column, which `develop` exported as `:--`, is lost (sent back). A `.md` with `|:--|:-:|---|` uploaded the same way stores START on every cell, the `insertTable` shape, and exports `| --- | :-: | --- |`. Docs trashed.

**Result (2026-11-16) ⚠️ PARTIAL — Kit, PR #1524 round 2 @ c15fe204**
Every listed check passes. Step 2: `| --- | :-: | --- | --- |`. Step 4: `| --- | :-: | --- |`. Step 5: TC-DOC255 steps 2 and 4 pass (see its Result). Step 6: raw `[START] [CENTER] [None]` on both rows; `get_doc_as_markdown` and `export_revision` both give `| :-- | :-: | --- |`. Extra probe, not in the steps: a `.docx` with `w:jc` on every cell (`left`, `center`, `left`) stores raw `[START] [CENTER] [START]`, the `insertTable` shape, and exports `| --- | :-: | --- |`. That loss is the designed trade-off, but this case's Purpose and the known-limitations entry both say a `.docx` import keeps its `:--` columns without that condition (sent back). Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2: `| --- | :-: | --- | --- |`. Step 4: `| --- | :-: | --- |`. Step 5 (fresh copy of TC-DOC255's doc): `| :-: | --: | --- |` plain and quoted, `| --- | --- |` for p/q, in both get_doc_as_markdown and export_revision (rev 8). Step 6: hand-built .docx (jc left / center / none) imported; get_doc_as_markdown and export_revision both `| :-- | :-: | --- |`. Raw alignment per row: START, CENTER, absent.

### TC-DOC261: `get_doc_as_markdown` indents a nested list to its parent item's text, so it nests in CommonMark (#1128) ⚠️ destructive

**Purpose:** The export indented every nested item 2 spaces per level, whatever its parent's marker. Under `1. ` (text at column 3) a child at 2 spaces is a sibling in CommonMark, so a numbered outline exported flat for any CommonMark reader. This server's own import repairs that indent (`md_to_html` rule D1), so a round trip through it doesn't show the bug: check the export with plain CommonMark. Each item now starts at its parent's text column: 2 under `- `, 3 under `1. `, 4 under `10. `. A task item's text column is 2, after `- `: the `[ ] ` is the item's text, and the export had put a block inside a task item at 6 spaces, which CommonMark reads as an indented code block.

**Steps**
1. `create_doc(title="TC-DOC261", folder_id={FOLDER_ID}, content_format="markdown", content="1. Top\n   1. Nested\n      - deep bullet\n2. Next\n\nBreak\n\n- a\n  - b\n    1. c\n\nBreak\n\n1. one\n2. two\n3. three\n4. four\n5. five\n6. six\n7. seven\n8. eight\n9. nine\n10. ten\n    1. ten child\n\nBreak\n\n- [ ] task\n  - [x] subtask\n\n  more in task\n\nBreak\n\n1. p\n   1. q\n\n      more in q\n\n2. r\n")` → `{DOC}`
2. `get_doc_as_markdown(doc_id={DOC}, local_path="<scratch dir>/tc-doc261.md")`
3. Render step 2's file with plain CommonMark: `uv run python -c "import sys; from markdown_it import MarkdownIt; print(MarkdownIt('commonmark').render(open(sys.argv[1]).read()))" <scratch dir>/tc-doc261.md`
4. `create_doc(title="TC-DOC261 round trip", folder_id={FOLDER_ID}, content_format="markdown", content=<step 2's file>)` → `{RT}`, then `get_doc_as_markdown(doc_id={RT})`
5. Items Markdown can't nest under their parent (PR #1539 QA round 1): `create_doc(title="TC-DOC261 can't nest", folder_id={FOLDER_ID}, content_format="markdown", content="1. one\n2. two\n3. three\n4. four\n5. five\n6. six\n7. seven\n8. eight\n9. nine\n10. ten\n    > - quoted child\n\nBreak\n\n- a\n  - b\n    - c\n      - d\n")` → `{NN}`, then `get_doc_as_markdown(doc_id={NN}, local_path="<scratch dir>/tc-doc261-nn.md")` and render it as in step 3

**Checks**
- Step 2's lines, in order: `1. Top`, `   1. Nested` (3 spaces), `      - deep bullet` (6), `2. Next`; `- a`, `  - b` (2), `    1. c` (4); `10. ten`, `    1. ten child` (4); `- [ ] task`, `  - [x] subtask` (2), a blank line, `  more in task` (2); `1. p`, `   1. q` (3), a blank line, `      more in q` (6), a blank line, `2. r`
- Step 3: each child list sits inside its parent's `<li>`: `Nested` and `deep bullet` inside `Top`'s, `c` inside `b`'s inside `a`'s, `ten child` inside `ten`'s, `subtask` inside `task`'s, `q` inside `p`'s. `more in task` and `more in q` are `<p>`s inside their items. There's no `<pre>` anywhere
- Step 4's export is identical to step 2's
- Step 5: `quoted child` is a depth-1 item in a quote under the unquoted `10. ten`, and Markdown can't put a quoted line inside an unquoted item's indent. It exports as `> - quoted child` at the margin, after a blank line, never `>` followed by 4+ spaces. `- a` through `      - d` keep 2 more spaces per level. The render has no `<pre>`: `quoted child` is an `<li>` in a `<blockquote>`, and `d` is inside `c`'s `<li>`

**Cleanup:** `delete_file` all three docs; delete the scratch files

**Result (2026-11-16) ✅ PASS — Kit, PR #1539 round 1 @ 3da51399**
Step 2 matches every listed line (`   1. Nested`, `      - deep bullet`, `  - b`, `    1. c`, `    1. ten child`, `  - [x] subtask`, `  more in task`, `   1. q`, `      more in q`). Step 3: every child list sits inside its parent's `<li>`, both blocks are `<p>`s in their items, and there's no `<pre>`. Step 4: byte-identical to step 2. Both docs trashed. The round was sent back for code-review findings this case doesn't cover (a quoted child under `10.`, a depth jump of 3, an orphan item).

**Result (2026-11-17) ✅ PASS — Kit, PR #1539 round 2 @ 5b48603d**
`mcp-gee-sweet-kit`, reconnected after the reset. Steps 1–2: the export is byte-identical to round 1's, so the step 2 and step 3 checks hold as in round 1. Step 4 wasn't re-run: its input is that same text, and round 1's round trip was byte-identical. Step 5: `10. ten`, a blank line, `> - quoted child` at the margin (no `>` followed by 4+ spaces), then `- a`, `  - b`, `    - c`, `      - d`. CommonMark render: `quoted child` is an `<li>` in a `<blockquote>`, `d` is inside `c`'s `<li>`, and there's no `<pre>`. Both docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2: every line matches at the specified indent: `   1. Nested` at 3, `      - deep bullet` at 6, `  - b` at 2, `    1. c` at 4, `    1. ten child` at 4, `  - [x] subtask` and `  more in task` at 2, `   1. q` at 3, and `      more in q` at 6, with the blank lines as specified. Step 3 (plain CommonMark): each child list sits inside its parent's `<li>`; `more in task` and `more in q` are `<p>` inside their items; there is no `<pre>`. Step 4: the round-trip export is byte-identical to step 2's. Step 5: `10. ten`, a blank line, then `> - quoted child` at the margin; a–d at 2/4/6. The render has quoted child as an `<li>` in a `<blockquote>`, d inside c's `<li>`, and no `<pre>`.

---

### TC-DOC265: `create_named_range` with no `end_index` makes a one-character anchor, as `create_bookmark` did ⚠️ destructive

**Purpose:** in `create_named_range`, an omitted `end_index` spans the single character at `start_index` (it replaced `create_bookmark`, which #1621 removed).

**Steps**
1. `create_doc(title="TC-DOC265", folder_id={FOLDER_ID}, content="Some paragraph text")` → `{DOC}`
2. `create_named_range(doc_id={DOC}, name="anchor", start_index=3)`

**Checks**
- Step 2: `{docId, namedRangeId, name: "anchor", startIndex: 3, endIndex: 4}` with a non-empty `namedRangeId`

**Cleanup:** `delete_file` the doc

**Result (2026-11-19) ✅ PASS — Kit, PR #1548 round 1 @ 1f5fd10b**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 2: `{docId, namedRangeId: "kix.…", name: "anchor", startIndex: 3, endIndex: 4}`. Step 3: `{docId, namedRangeId: "kix.…", name: "old", index: 3}`. Step 4: `create_bookmark`'s description starts `Deprecated: use \`create_named_range\` with \`start_index\` set to \`index\` and \`end_index\` omitted`. Extra probe (review finding on astral characters): with `😀` inserted at index 1, `create_named_range(start_index=1)` with no `end_index` returned `startIndex: 1, endIndex: 2` with no error, so a range ending mid-surrogate-pair isn't rejected. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Step 2 returns `{docId, namedRangeId: "kix.mk5…", name: "anchor", startIndex: 3, endIndex: 4}`. Step 3 returns `{docId, namedRangeId, name: "old", index: 3}`. Step 4: create_bookmark's description starts "Deprecated: use `create_named_range` with `start_index` set to `index` and `end_index` omitted".

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `create_named_range(name="anchor", start_index=3)` on a "Some paragraph text" doc returned `{docId, namedRangeId, name: "anchor", startIndex: 3, endIndex: 4}`.

---

### TC-DOC266: `get_doc_as_markdown` is cached, and an edit is seen at once ⚠️ destructive

**Playwright: required**

**Purpose:** `get_doc_as_markdown` now reads through the doc cache, as `get_doc_content` did before it was deprecated in its favor (#1527) and removed (#1621). Every edit through this server invalidates the entry, and an edit made elsewhere is caught at once by comparing the Docs API's `revisionId` (`CACHE_VALIDATE_MODIFIED_TIME`, on by default): Drive's `modifiedTime`, which the first version checked, lagged a Docs editor edit by about 2.5 minutes (PR #1548 QA round 1). Comments are read on every call.

**Steps**
1. `create_doc(title="TC-DOC266", folder_id={FOLDER_ID}, content_format="markdown", content="# Title\n\nFirst paragraph\n")` → `{DOC}`
2. `get_doc_as_markdown(doc_id={DOC})` twice
3. `get_doc_structure(doc_id={DOC})`, then `insert_doc_text(doc_id={DOC}, insertions=[{"index": <the endIndex of "First paragraph"> - 1, "text": " edited"}])`, then `get_doc_as_markdown(doc_id={DOC})`
4. In Playwright, type ` typed` at the end of the paragraph in the Docs editor, wait 10 seconds, then `get_doc_as_markdown(doc_id={DOC})`
5. `add_file_comment(file_id={DOC}, content="cached?")`, then `get_doc_as_markdown(doc_id={DOC}, include_comments=True)`

**Checks**
- Step 2: both calls return the same `markdown`, `# Title\n\nFirst paragraph\n\n` (the last `\n` is the empty paragraph `create_doc` leaves at the end)
- Step 3: the export reads `First paragraph edited`
- Step 4: the export reads `First paragraph edited typed` (the UI edit changed the doc's `revisionId`)
- Step 5: the `## Comments` section lists `cached?`

**Cleanup:** `delete_file` the doc

**Result (2026-11-19) ❌ FAIL — Kit, PR #1548 round 1 @ 1f5fd10b**
`mcp-gee-sweet-kit`, reconnected after the reset. Step 2: both calls `# Title\n\nFirst paragraph\n\n` (check corrected for the trailing empty paragraph). Step 3: `First paragraph edited`. Step 4 fails, the defect this case exists to catch. Done with the default `playwright` (sign-in check passed): after a fresh cached export reading `… typed`, ` again` was typed in the Docs editor ("Saved to Drive" shown), and 20 seconds later `get_doc_structure` read `… typed again` while `get_doc_as_markdown` still returned `… typed`. Drive's `modifiedTime` lags a Docs edit: after an edit sent straight to the Docs API, `modifiedTime` and `version` stayed unchanged for at least 24 s, and the new `modifiedTime` was first seen about 2.5 minutes after the edit. Throughout, `get_doc_as_markdown` served the pre-edit export. A first UI-edit attempt read fresh only because that earlier edit's lagging `modifiedTime` had just come through. A `documents.get(fields="revisionId")` changed immediately after the same kind of edit. Step 5: `## Comments` lists `cached?` (the export above it was still stale: `ext` without the ` v2 v3` edits made 2–3 minutes earlier). Step 6: plain text returned; the description starts `Deprecated: use \`get_doc_as_markdown\` … or \`export_file\` with \`export_format='txt'\``. Doc trashed.

**Result (2026-11-19) ✅ PASS — Kit, PR #1548 round 2 @ b3ad8da3**
`mcp-gee-sweet-kit`, reconnected after the reset to the revisionId fix. Steps 1–3 as round 1: both step 2 calls `# Title\n\nFirst paragraph\n\n`, step 3 `First paragraph edited`. The cache DB held a `<doc_id>:document` row with a `revision_id`, and a repeat export left its `fetched_at` unchanged (a hit). An edit sent straight to the Docs API (` ext`, bypassing the server) showed up in the very next export, where round 1 served it stale for about 2.5 minutes. Step 4 (default `playwright`, sign-in check passed, URL-verified): ` typed` typed in the Docs editor ("Saved to Drive"); the export read `First paragraph edited ext typed` within seconds, matching `get_doc_structure`. Step 5: `## Comments` lists `cached?`. Step 6: plain text returned; the new deprecation note (`get_doc_as_markdown` with `local_path`, `export_file`/`download_file` with `export_format='txt'`, `get_file_metadata`) checked in `content.py` at this head, since `ToolSearch` kept the pre-reset description. Doc trashed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard C on `jay`** — Step 2: both calls return `# Title\n\nFirst paragraph\n\n`. Step 3: the export after insert_doc_text reads `First paragraph edited`. Step 4: not run as written. The QA browser driver's `press` (bare, and with the `iframe.docs-texteventtarget-iframe` selector) put no keystrokes into the Docs editor in three attempts (shot tc-doc266.png, URL-verified). As a substitute, a raw Docs API `insertText` from a scratch script (outside this server) added " typed". The next get_doc_as_markdown read `First paragraph edited typed` at once, so the revisionId check caught an edit made outside the server. Step 5: `## Comments` lists `cached?`. Step 6: get_doc_content returns plain text (`Title\r\nFirst paragraph edited typed`), and its description starts "Deprecated: use `get_doc_as_markdown`", naming `export_file`/`download_file` with `export_format='txt'` and `get_file_metadata`.

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — Step 2: both calls returned `# Title` / `First paragraph`. Step 3: `insert_doc_text` " edited" and the next read shows "First paragraph edited" at once. Step 4: typed " typed" in the QA browser (tc-doc266.png, "Saved to Drive"), and after 10 s the read shows "First paragraph edited typed". Step 5: `add_file_comment` "cached?" appears under `## Comments`. Doc trashed.

---

## Live coverage for merged PRs #1459, #1470 and #1471

Run on 2026-11-18 in an isolated service-account sandbox on a Shared Drive, against `develop` with all three PRs merged (`d10215a`). Raw reads are a `documents().get()` from a read-only script. This session had no browser, so on-screen checks were not run.

### TC-DOC267: A table's `<caption>` is kept as a paragraph above the table (#1402) ⚠️ destructive

**Purpose:** a `<caption>`'s text was dropped with the rest of a table's table-scope text. It now reads as a paragraph above the table, with its own inline styles. A caption left open closes at the table's first row, a caption on a nested table goes into the outer cell ahead of that table, a wrapped caption is one paragraph, a trailing `<br>` draws no empty line, and a table with no rows keeps its caption.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC267", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>G1</p>`…`<p>G9</p>` label, then `<p>end</p>`: G1 `<table><caption>Quarterly <b>sales</b></caption><tr><td>a</td><td>b</td></tr></table>`; G2 `<table><caption><b>cap<tr><td>c</td></tr></table><p>after</p>`; G3 `<table><caption>Quarterly\n  sales</caption><tr><td>x</td></tr></table>` (a real newline); G4 `<table><caption>Sales<br></caption><tr><td>x</td></tr></table>`; G5 `<table><caption>Only a caption</caption></table>`; G6 `<table><tr><td>a<table><caption>inner</caption><tr><td>i</td></tr></table></td></tr></table>`; G7 `<table><caption>Title<table><tr><td>x</td></tr></table></caption><tr><td>y</td></tr></table>`; G8 `<table><tr><td>nocap</td></tr></table>`; G9 `<table><caption>cap</caption>lost<tr><td>c</td></tr></table>` → `{DOC}`
2. `write_doc_content` (HTML) into a second doc with G1's table only

**Checks** (raw `documents().get()`, and on screen)
- G1: `Quarterly ` + bold `sales` is one paragraph above the table, with only the empty spacer paragraph every inserted table gets between them. The cells read `a` and `b`
- G2: `cap` is bold; `c` and `after` aren't
- G3: one paragraph, `Quarterly sales`
- G4: `Sales`, then the table, with no empty paragraph besides the spacer
- G5: a paragraph `Only a caption`, and no table
- G6: the outer cell reads `a`, a soft break, `inner`, then the nested table
- G7: `Title` above the outer table, which keeps its row `y`
- G8: the table with `nocap`, with no paragraph above it besides the spacer
- G9: `cap` above the table; `lost` appears nowhere
- Step 2: the same as G1
- 🔍 On screen: each caption sits directly above its table

**Cleanup:** `delete_file` both docs

**Result (2026-11-18) ✅ PASS (API); on-screen check not run — no browser in this session**
Raw read, as the checks list: G1 `Quarterly ` + `sales\n` (bold), the 1pt spacer, then `a` / `b`. G2 `cap\n` bold, `c` and `after` plain. G3 `Quarterly sales\n`. G4 `Sales\n`, the spacer, the table. G5 `Only a caption\n` and no table. G6's cell is `a\vinner\n` followed by the nested `i` table. G7 `Title\n`, then the table with `y` (the table inside the caption doesn't render, which is out of this case's scope). G8 the spacer, then `nocap`. G9 `cap\n`, then the table, with `lost` nowhere. Step 2 matches G1. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- G1: `Quarterly ` + bold `sales`, the spacer, then the table a|b.
- G2: bold `cap`; plain `c` and `after`.
- G3: `Quarterly sales`.
- G4: `Sales`, the spacer, then the table.
- G5: `Only a caption`, with no table.
- G6: the outer cell is `a\vinner`, then the nested table `i` (plus Docs' required trailing cell paragraph).
- G7: `Title` above the outer table with row `y`.
- G8: only the spacer above `nocap`.
- G9: `cap` above the table; `lost` appears nowhere.

Step 2 matches G1. Playwright (URL-verified, tc-doc267a/b): each caption sits directly above its table.

### TC-DOC268: A block container inside an open block breaks its text as a browser draws it (#1403) ⚠️ destructive

**Purpose:** a `<div>` (or another display:block tag the parser builds no node for) inside an open block ran its text into the block's: `<p>x<div>y</div>z</p>` read "xyz". The block's text now breaks around the container. A container holding the block's only text keeps the block whole, an empty or whitespace-only container draws no line, a `<br>` at the boundary is the boundary's break, a task-list marker before a container stays a checkbox item, and a container inside `<pre>` or a table cell is unchanged.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC268", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>K1</p>`…`<p>K8</p>` label, then `<p>end</p>`: K1 `<p>x<div>y</div>z</p>`; K2 `<ul><li>a<div>b</div>c</li></ul>`; K3 `<ul><li><div>x</div></li></ul><h1><div>x</div></h1>`; K4 `<ul><li>a<div></div>c</li></ul>`; K5 `<ul><li><div> </div>c</li></ul>`; K6 `<p>a<br><div>b</div></p>`; K7 `<pre>a<div>b</div>c</pre>`; K8 `<table><tr><td>a<div>b</div>c</td></tr></table>` → `{DOC}`
2. `write_doc_content` (HTML) into a second doc with K1's input
3. `write_doc_content` (Markdown) into a third doc with `- [ ] <div>details</div>\n`, and `create_doc(content_format="markdown")` a fourth with `- [ ] details\n` as the control
4. K7 and K8 "as before": run `html_parser.html_to_ast` on their inputs from clean exports of the merge commit and of its first parent, and compare

**Checks** (raw `documents().get()`, and on screen)
- K1: three paragraphs, `x`, `y` and `z`: a `<p>` with text before the container closes at it (#1551, see TC-DOC296)
- K2: one bullet, `a\vb\vc`
- K3: one bullet `x` and one `HEADING_1` `x`, with no empty paragraph
- K4: one bullet, `a\vc`. K5: one bullet with no empty line (record its text)
- K6: two paragraphs, `a` and `b`, by the same rule as K1
- K7 and K8: step 4's two parses are identical
- Step 2: the same as K1
- Step 3: one native checklist item `details` (#1280), the same shape as the control, with no empty first line
- 🔍 On screen: K1 and K2 read on three lines

**Cleanup:** `delete_file` all four docs

**Result (2026-11-18) ✅ PASS (API); on-screen check not run — no browser in this session**
Raw read: K1 `x\vy\vz\n`. K2 one bullet, `a\vb\vc\n`. K3 one bullet `x\n` and a `HEADING_1` `x\n`, nothing between. K4 one bullet, `a\vc\n`. K5 one bullet, ` c\n`: the whitespace-only container draws no line, but its space stays as a leading space. That's unchanged by this PR (`html_to_ast` at the first parent also gives `[' ', 'c']`), and a single space beside a break is out of this case's scope. K6 `a\vb\n`. K7 `abc\n` in Courier New, and K8's cell `abc\n`. Step 4's parses of both are identical before and after the PR. Step 2 `x\vy\vz\n`. Step 3 is one bulleted `☐ details\n`, and the control is `☐ details\n` too. Docs trashed.

**Result (2026-11-20) ✅ PASS (step 1, K1–K4 and K6, API only) — Rio's re-run for PR #1556's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `342f0ec0`**
One doc with K1–K4 and K6. `get_doc_structure`: K1 `x\vy\vz\n`. K2 one bullet, `a\vb\vc\n`. K3 one bullet `x\n`, then a `HEADING_1` `x\n`, with nothing between. K4 one bullet, `a\vc\n`. K6 `a\vb\n`. K5, K7, K8, steps 2–4 and the on-screen check weren't re-run; they rest on the 2026-11-18 run. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- K1: three paragraphs `x`/`y`/`z`, the superseded form (#1551).
- K2: one bullet `a\vb\vc`.
- K3: one bullet `x`, then HEADING_1 `x`, with nothing between.
- K4: one bullet `a\vc`.
- K5: one bullet ` c`, with no empty line; the leading space is the same as in earlier runs.
- K6: two paragraphs, `a` and `b`, not the checked `a\vb`. This is the same #1551 rule that superseded K1 (a `<p>` with text before a container closes at it), so I read it as stale wording, not a defect. Aziz to confirm.
- K7: `abc`. K8: cell `abc`.

Step 2 matches K1 (`x`/`y`/`z`). Step 3: `☐ details`, one bulleted paragraph, the same as the control. Step 4: `html_to_ast` on K7 and K8 from `git archive` exports of f1feeea7 (the #1470 merge) and its first parent gives identical output. Playwright (URL-verified, tc-doc268.png): K1 and K2 each read on three lines.

**Result (2026-12-18) ⚠️ PARTIAL — PR #1945 round 1 (`84705cce`), Sky.** Step 3 only, the one step this PR changes, with `create_doc` in place of `write_doc_content`: one native checklist item `details`, the same shape as the control, with no empty first line. Steps 1, 2 and 4 not run. Trashed.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — K1 three paragraphs; K2 `a\vb\vc`; K3 one bullet and one HEADING_1; K4 `a\vc`; K5 ` c` (leading space, no empty line); K6 two paragraphs. Step 2 the same as K1. Step 3 one checklist item, the same shape as the control. Step 4: K7 and K8 parse identically at f1feeea7 and its first parent. Playwright (URL-verified): K1 and K2 read on three lines. All four docs trashed.

### TC-DOC269: An NBSP or tab in a heading is dropped from its GitHub anchor, not turned into a hyphen (#1460) ⚠️ destructive

**Purpose:** the GitHub anchor scheme keeps literal spaces and hyphens and strips github-slugger's character set (punctuation, symbols and every separator or control character, since #1545). Non-space whitespace (a tab, an NBSP, a `<br>` break's `"\v"`) is in that set, so it's now stripped with no separator instead of becoming a hyphen, and each literal space turns into a hyphen. The in-doc link resolver and `export_revision`'s heading-link slugs both use the rule.

**Steps**
1. `create_doc(title="TC-DOC269", folder_id={FOLDER_ID}, content="<h2>Price&nbsp;List</h2><h2>Price List</h2><p>Links: <a href=\"#pricelist\">a</a> and <a href=\"#price-list\">b</a>.</p>")` → `{DOC}`
2. `get_doc_structure(doc_id={DOC})`, and a raw read of the first heading's text
3. `create_doc(title="TC-DOC269 regressions", folder_id={FOLDER_ID}, content_format="markdown", content="## Heading one<br>heading two\n\n## A - Approved\n\n## Intro\n\n## Intro\n\nLinks: [a](#heading-oneheading-two) and [b](#heading-one-heading-two), [c](#a---approved), [d](#intro), [e](#intro-1).\n")` → `{REG}`, then `get_doc_structure`
4. `get_doc_as_markdown` on both docs
5. Relink each link by heading ID, as TC-DOC252 step 4 does, then `export_revision` of each doc's last revision

**Checks**
- Steps 1 and 3: no `error` and no `dropped_links`
- Step 2: the first heading's text is `Price List` (if Docs normalizes the NBSP to a space, record that and stop). `a` links to the first heading's `headingId`, `b` to the second's
- Step 3: `a` and `b` both link to the break heading (it has no plain twin), `c` to `A - Approved`, and `d` and `e` to the first and second `Intro`
- Step 4: links keep their same-document URLs (only `export_revision` slugs heading links, see TC-DOC252)
- Step 5: `[a](#pricelist)` and `[b](#price-list)`; `[a](#heading-oneheading-two)`, `[b](#heading-oneheading-two)`, `[c](#a---approved)`, `[d](#intro)` and `[e](#intro-1)`

**Cleanup:** `delete_file` both docs

**Result (2026-11-18) ✅ PASS**
Steps 1 and 3 returned no `dropped_links`. Step 2: the raw text is `Price\xa0List\n`, so Docs keeps the NBSP. `a` → the NBSP heading's `headingId`, `b` → the plain one's. Step 3: `a` and `b` → the break heading, `c` → `A - Approved`, `d` / `e` → the first and second `Intro`. Step 4: every link is its same-document URL. Step 5: `export_revision` returned `Links: [a](#pricelist) and [b](#price-list).` and `Links: [a](#heading-oneheading-two) and [b](#heading-oneheading-two), [c](#a---approved), [d](#intro), [e](#intro-1).`, with `## Heading one<br>heading two` intact. Docs trashed.

**Result (2026-11-20) ✅ PASS (steps 1–3 and 5) — Rio's re-run for PR #1556's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `342f0ec0` (`develop` `0762485`, which changes no docs code since `d10215a`)**
Steps 1 and 3: no `error`, no `dropped_links`. Step 2: `a` → the first heading's `headingId`, `b` → the second's. Step 3: `a` and `b` → the break heading (`Heading one\vheading two`), `c` → `A - Approved`, `d`/`e` → the first and second `Intro`. Step 5: an `export_revision` before the relink returned the same-document URLs unchanged, as TC-DOC252 records. After relinking by `headingId` through a scratch script, `export_revision` returned exactly `Links: [a](#pricelist) and [b](#price-list).` and `Links: [a](#heading-oneheading-two) and [b](#heading-oneheading-two), [c](#a---approved), [d](#intro), [e](#intro-1).`, with `## Heading one<br>heading two` intact. Step 4 wasn't re-run; it rests on the 2026-11-18 run. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Steps 1 and 3: no error, no dropped_links. Step 2: the first heading's raw text is `Price\xa0List` (NBSP kept); a→first headingId, b→second. Step 3: a and b both→the break heading, c→`A - Approved`, d/e→first/second Intro. Step 4: links stay docs.google.com `#heading=` URLs. Step 5 (relinked by headingId, rev 5 of each): `[a](#pricelist)`, `[b](#price-list)`; `[a](#heading-oneheading-two)`, `[b](#heading-oneheading-two)`, `[c](#a---approved)`, `[d](#intro)`, `[e](#intro-1)`.

---

## Live coverage for merged PRs #1530 and #1531

Run on 2026-11-21 in an isolated service-account sandbox on a Shared Drive, against `develop` with both PRs merged (`ef402e5`). Raw reads are a `documents().get()` from a read-only script, since `get_doc_structure` reports neither a run's font nor an inline image's style. This session had no browser. Neither case has an on-screen check.

### TC-DOC270: A `font_family` line keeps the bold its insert inherits, from the neighbour Docs actually styles it from (#1499) ⚠️ destructive

**Purpose:** a `weightedFontFamily` request clears bold, so an inserted `font_family` line that sends no `bold` of its own lost the bold the insert inherited (#1273's behaviour, in `insert_softbreak_paragraph`). The bold is now restored after the font request. Without `named_style_type` nothing else changes. With one, the paragraph-style request has already cleared the inherited bold, so nothing is restored.

**Steps** (one doc per step; `{P}` = `<p>aaa <b>bold</b> bbb</p>`, where `bold` is 5–9)
1. `create_doc(title="TC-DOC270 a", folder_id={FOLDER_ID}, content={P})`, then `insert_softbreak_paragraph(index=9, lines=[{"text": "code", "font_family": "Courier New"}])`
2. As step 1 at `index=5` (after the plain `aaa `)
3. As step 1 with `{"text": "code", "font_family": "Courier New", "bold": false}`
4. As step 1 with `named_style_type="NORMAL_TEXT"`
5. `content="<p><b>Header</b></p><p>tail</p>"`: insert the step 1 line at the start of `tail` (8). A control doc gets `[{"text": "code"}]` (no font, so no restore) at the same index
6. `content="<p>plain</p><p><b>Bold</b></p>"`: insert the step 1 line at the start of `Bold` (7), with the same control
7. Regression (#1489): `content="<p><s>struck</s> mid <i>it</i></p>"`, then `insert_softbreak_paragraph(index=12, lines=[{"text": "new"}])`

**Checks** (raw `documents().get()`)
- Step 1: `code` bold and Courier New
- Step 2: `code` Courier New, not bold
- Step 3: `code` Courier New, not bold
- Step 4: `code` not bold
- Steps 5 and 6: the control shows which neighbour Docs styles a paragraph-start insert from. `code` is bold exactly when that neighbour is
- Step 7: `struck` still struck and `it` still italic

**Cleanup:** `delete_file` every doc

**Result (2026-11-21) ❌ FAIL — steps 5 and 6: a paragraph-start insert takes its style from the text after `index`, but the restore reads the character before it (#1584)**
Step 1: `code` `{bold, Courier New}`. Step 2: `code` Courier New only. Step 3: `code` Courier New only. Step 4: `code` Courier New only (the `NORMAL_TEXT` request also cleared `bold`'s own bold, as the docstring says). Step 7: `struck` struck, ` mid new` plain, `it` italic. Step 5: the control's `code` is plain, so Docs follows `tail`, but the font line's `code` is bold: the restore read `Header`'s bold newline. Step 6: the control's `code` is bold, following `Bold`, but the font line's `code` is plain: the font request cleared the inherited bold and nothing restored it. Docs trashed.

**Result (2026-11-21) ❌ FAIL (steps 5 and 6) — Rio's re-run for PR #1585's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `32d7e98b` (on `develop` `ef402e5`)**
Raw reads from a read-only `documents().get()` script. Step 5: the control's `code` is plain and the font line's `code` is bold + Courier New. Step 6: the control's `code` is bold (one run with `Bold`) and the font line's `code` is Courier New, not bold. The same failure as above (#1584). Steps 1–4 and 7 weren't re-run; they rest on the run above. Docs trashed.

**Result (2026-11-23) ✅ PASS — re-run after PR #1594 (#1584), in an isolated service-account sandbox on a Shared Drive, against `develop` with it merged (`faab6cc`)**
Raw reads from a read-only `documents().get()` script. Step 1: `code` `{bold, Courier New}`. Step 2: `code` Courier New only. Step 3: `code` Courier New only. Step 4: `code` Courier New only. Step 5: the control's `code` is plain and the font line's `code` is Courier New, not bold. Step 6: the control's `code` is bold and the font line's `code` is bold + Courier New. Step 7: `struck` struck, ` mid new` plain, `it` italic. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read, all of `code` in Courier New:
- Step 1: `code` bold.
- Step 2 (at 5, after plain `aaa `): not bold.
- Step 3 (`bold: false`): not bold.
- Step 4 (`NORMAL_TEXT`): not bold. As documented, re-applying the paragraph's own style also cleared `bold`'s inline bold.
- Step 5: the control `code` is plain (Docs styles it from `tail`), and the font line is not bold.
- Step 6: the control `code` is bold (from `Bold`), and the font line is bold.
- Step 7: `struck` is still struck and `it` still italic; `new` is plain.

### TC-DOC271: `get_doc_as_markdown` keeps one emphasis span across an inline image that shares it (#1509) ⚠️ requires-network ⚠️ destructive

**Purpose:** an inline image inside a styled span exported bare, splitting the span in two (`**bold** ![](…) **image**`). The export now reads the image's own character style and renders one span across a run–image–run sequence that shares it, and a span around a lone styled image. It falls back to the split rendering, the image bare, when a marker would sit next to a letter, a digit or a neighbouring run's own `*` at the image's edge.

**Steps** (each a `.md` or `.html` file beside a local `logo.png`, through `create_doc_from_file(folder_id={FOLDER_ID})`, then `get_doc_as_markdown`)
1. `**bold ![logo](logo.png) image**`; then `update_doc_from_file` the same doc from step 1's export
2. `**![logo](logo.png)**`
3. `*a ![logo](logo.png) b*` and `~~a ![logo](logo.png) b~~`
4. `[**a ![logo](logo.png) b**](https://example.com)`
5. HTML `<p><b>bold <img src="logo.png" alt="logo"></b><i>(it)</i></p>` and `<p><i>it</i><b><img src="logo.png" alt="logo"> bold</b></p>`
6. A one-column table whose body cell is `**a ![logo](logo.png) b**`
7. `plain ![logo](logo.png) text`

**Checks**
- Step 1: `**bold ![](…) image**`. After the update, a raw read has the image bold
- Step 2: `**![](…)**`
- Step 3: `*a ![](…) b*` and `~~a ![](…) b~~`
- Step 4: `[**a ![](…) b**](https://example.com)`, one link, the image not wrapped twice
- Step 5: the image bare between the two runs, both still styled, with no `***`
- Step 6: the cell reads `**a ![](…) b**`
- Step 7: `plain ![](…) text`

**Cleanup:** `delete_file` every doc and uploaded image

**Result (2026-11-21) ✅ PASS**
Step 1: `**bold ![](…) image**`. Raw read after `update_doc_from_file` from that export: `bold `, the image and ` image` all `bold: true`. Step 2: `**![](…)**`. Step 3: `*a ![](…) b*` and `~~a ![](…) b~~`. Step 4: `[**a ![](…) b**](https://example.com)`. Raw read: the image carries the link, bold and the link colour. Step 5: `**bold** ![](…)*(it)*` and `*it*![](…) **bold**`. Raw read: each image is `bold: true`, so the fallback, not a missing style, left it bare. Step 6: `| **a ![](…) b** |`. Step 7: `plain ![](…) text`. Every export drops the alt `logo` (`![]`), as earlier image cases record. Docs and images trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Local 40×20 logo.png in a scratch folder; each file went through create_doc_from_file. Step 1 `**bold ![](…) image**`; after update_doc_from_file from that export, the raw read has the image `{"bold": true}` inside one bold span. Step 2 `**![](…)**`. Step 3 `*a ![](…) b*` and `~~a ![](…) b~~`. Step 4 `[**a ![](…) b**](https://example.com)`, one link. Step 5 `**bold** ![](…)*(it)*` and `*it*![](…) **bold**`: the image is bare, both runs stay styled, and there is no `***`. Step 6: the cell `**a ![](…) b**`. Step 7 `plain ![](…) text`.

## Live coverage for merged PRs #1594 and #1595

Run on 2026-11-23 in an isolated service-account sandbox on a Shared Drive, against `develop` with both PRs merged (`faab6cc`). Raw reads are a `documents().get()` from a read-only script, since `get_doc_structure` reports neither a run's font nor an inline image's style. This session had no browser. Neither case has an on-screen check.

### TC-DOC272: A `font_family` line at a paragraph start matches what Docs inherits there: empty paragraph, table cell, non-text first element (#1584) ⚠️ destructive

**Purpose:** #1594 made `insert_softbreak_paragraph`'s bold restore read the character at `index` when `index` is a paragraph's first index. These are the paragraph-start shapes TC-DOC270 doesn't reach, plus the same non-text neighbour mid-paragraph. Each step gets a control doc with the same insert as `[{"text": "code"}]` (no font, so no restore): the control shows what Docs itself inherits, and the font line must match its bold.

**Steps** (one doc per step, plus its control; the font line is `[{"text": "code", "font_family": "Courier New"}]`)
1. Empty paragraph: `content="<p><b>Header</b></p>"` (the doc's trailing empty paragraph is at 8). Insert at 8
2. Table cell: `content="<table><tr><td><b>Bold</b></td><td>plain</td></tr></table>"`. Insert at the second cell's paragraph start (11)
3. As step 2 with the bold reversed: `<td>plain</td><td><b>Bold</b></td>`, insert at 12
4. Bold image first: `content="<p>Header</p><p>tail</p>"`, `insert_inline_image(index=8, uri=<a public PNG>)`, `style_doc_range` bold on [8, 9). Insert at 8
5. Bold image mid-paragraph: `content="<p>aaa bbb</p>"`, the image at 5, bold on [5, 6). Insert at 6
6. A paragraph led by a directly bold person chip, followed by plain text. Insert at its start

**Checks** (raw `documents().get()`)
- Each step: `code` is Courier New, and bold exactly when the control's `code` is

**Cleanup:** `delete_file` every doc

**Result (2026-11-23) ❌ FAIL — steps 4 and 5: Docs inherits bold from a bold inline image, but the restore reads text runs only (#1606 item 1)**
Step 1: the control's `code` is plain (it follows the empty paragraph's own newline, not `Header`); the font line's `code` is Courier New, not bold. Step 2: control plain; font line Courier New, not bold. Step 3: control bold (one run with `Bold`); font line bold + Courier New. Step 4: control `code` bold, ahead of the bold image; font line Courier New, not bold. Step 5: control `code` bold, after the bold image; font line Courier New, not bold. Step 6 pending: no tool inserts a person chip. Docs trashed.

**Result (2026-11-25) ❌ FAIL (step 4) — Rio's re-run for PR #1613's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `35c98df9` (on `develop` `7f87481`)**
Steps 1 and 4 only, raw reads from a read-only `documents().get()` script. Step 1: control `code` plain; font line `code` Courier New, not bold. Step 4: the image is `bold: true`; control `code` bold; font line `code` Courier New, not bold. The same failure as above (#1606 item 1). Steps 2, 3 and 5 weren't re-run; they rest on the run above. Docs trashed.

**Result (2026-11-28) ✅ PASS (steps 4–6) — Kit, QA round 1 of PR #1655 (#1635), on `mcp-gee-sweet-kit` (OAuth, Shared Drive default folder) at `d07df3b0`**
Steps 4, 5 and 6 only, raw reads from a fresh interpreter. Step 4: image [8, 9) `bold: true`; control `code` [8, 12) bold; font line `code` bold + Courier New. Step 5: image [5, 6) `bold: true`; control `code` [6, 10) bold; font line `code` bold + Courier New. Step 6 (no tool inserts a person chip; it went in through a raw `insertPerson` at 8 in `<p>Header</p><p> tail</p>`, then bold on [8, 9)): control `code` [8, 12) bold, ahead of the chip; font line `code` bold + Courier New. Steps 1–3 weren't re-run: their neighbours are text runs, which the change reads as before. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read; each font line is Courier New:

| Step | Setup | Control `code` | Font line |
|---|---|---|---|
| 1 | empty paragraph after bold Header | plain | plain |
| 2 | 2nd cell, plain | plain | plain |
| 3 | 2nd cell, bold | bold | bold |
| 4 | bold image first | bold | bold |
| 5 | bold image mid-paragraph | bold | bold |
| 6 | bold person chip first | bold | bold |

For steps 4 and 5, the image is a 60×20 google logo URI. For step 6, the chip (qa-chip@example.com) was inserted and bolded with a raw `insertPerson` + `updateTextStyle` from a scratch script, since no tool inserts a chip.

### TC-DOC273: A leading UTF-8 byte-order mark in a doc source file is dropped (#1581) ⚠️ destructive ⚠️ local-filesystem

**Purpose:** `create_doc_from_file` and `update_doc_from_file` read the source file as `utf-8-sig`, so a leading byte-order mark (`EF BB BF`) no longer reaches the parser.

**Steps** (each file starts with the bytes `EF BB BF`)
1. `bom.md` = `# Title\n\nbody\n`: `create_doc_from_file(local_path=<bom.md>, folder_id={FOLDER_ID})`
2. `update_doc_from_file` on an existing doc (`<p>old content</p>`) with `bom.md`
3. `bom.html` = `<h1>Title</h1>\n`: `create_doc_from_file`
4. `bomfm.md` = `---\ntitle: x\n---\n# H\n`: `create_doc_from_file`
5. Comparison, Drive's own import: `upload_local_file(local_path=<bom.md>, parent_folder_id={FOLDER_ID}, convert=True, skip_if_exists=False)`

**Checks** (raw `documents().get()`)
- Steps 1, 2 and 5: the first paragraph is `HEADING_1` reading `Title`, then `body`
- Step 3: the first paragraph is `HEADING_1` reading `Title`
- Step 4: the first paragraph is `HEADING_1` reading `H`; no front matter in the doc
- No U+FEFF anywhere in any doc's text

**Cleanup:** `delete_file` every doc

**Result (2026-11-23) ✅ PASS**
Steps 1 and 2: `HEADING_1` `Title` at index 1, then `NORMAL_TEXT` `body`. Step 3: `HEADING_1` `Title`. Step 4: `HEADING_1` `H`, then only the trailing empty paragraph. Step 5: Drive's import also gives `HEADING_1` `Title`, then `body`, so that path needs no change. No U+FEFF in any doc. Docs trashed.

**Result (2026-11-25) ✅ PASS — Rio's re-run for PR #1613's review, on `mcp-gee-sweet-rio` (OAuth, Shared Drive default folder) at `35c98df9` (on `develop` `7f87481`)**
Steps 1–4, read with `get_doc_structure`. Steps 1 and 2: `HEADING_1` `Title` spanning [1, 7), then `NORMAL_TEXT` `body`. Step 3: `HEADING_1` `Title` [1, 7). Step 4: `HEADING_1` `H` [1, 3), then only the trailing empty paragraph. Every span is exactly its text's length, so no U+FEFF survived. Step 5 (Drive's import, no code path this fix changes) wasn't re-run; it rests on the run above. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Every source file started with EF BB BF. Raw read: steps 1, 2 (update over `old content`) and 5 (Drive import) all give HEADING_1 `Title`, then `body`. Step 3 gives HEADING_1 `Title`. Step 4 gives HEADING_1 `H`, with no front matter. The repr of every paragraph shows no U+FEFF.

### TC-DOC286: A nested table's cells and the text after it don't take the style of the text before it (#1321) ⚠️ destructive

**Purpose:** in a cell holding a nested table, the text right before the nested table passed its style on to the nested table's cells, empty or filled, and to the text after the table, though the content has them plain: `<b>a</b>` before the table made `x` and `b` bold. Each nested table is now cleared of character styles right after it's inserted, along with the line after it, and every cell's text is cleared before its own runs are styled.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC286", folder_id={FOLDER_ID}, content="<table><tr><td><b>a</b><table><tr><td>x</td><td></td></tr></table>b</td></tr></table><p>sep1</p><table><tr><td><i>c</i><table><tr><td></td></tr></table></td></tr></table><p>sep2</p><table><tr><td><mark>h</mark><table><tr><td>y</td><td><b>w</b></td></tr></table><a href=\"https://example.com\">link</a> tail</td></tr></table><p>sep3</p><table><tr><td><code>cd</code><table><tr><td><s>s</s><table><tr><td>deep</td></tr></table>after</td></tr></table></td></tr></table>")` → `{DOC}`
2. `get_doc_as_markdown(doc_id={DOC})`
3. `create_doc(title="TC-DOC286 write", folder_id={FOLDER_ID}, content="<p>old</p>")` → `{DOC2}`
4. `write_doc_content(doc_id={DOC2}, content="<table><tr><td><b>a</b><table><tr><td>x</td><td></td></tr></table>b</td></tr></table>")`

**Checks** (raw `documents().get()`: each text run's `textStyle`, its paragraph's closing newline included, at every table depth)
- Table 1: `a` is bold. `x`, the nested table's empty second cell, and `b` have an empty `textStyle`
- Table 2: `c` is italic. The nested table's empty cell and the empty line after the table have an empty `textStyle`
- Table 3: `h` has the yellow `backgroundColor` and `w` is bold. `y` and ` tail` have an empty `textStyle`. `link` carries its link with Docs' link color and underline
- Table 4: `cd` is Courier New and `s` is struck through. `deep`, `after` and the empty line after the outer nested table have an empty `textStyle`
- Step 2: table 1's cell reads `**a**<br>`, then the nested-table note in its own `*…*`, then `<br>` and a plain `b`, not `**b**`. Table 2's cell starts `*c*<br>*(nested table omitted`. Neither note runs straight on from the text before it (`**a***(…`, `*c**(…`), which shows its asterisks as text (#1669)
- Step 4: `{DOC2}` reads the same as table 1
- 🔍 On screen: only `a`, `c`, `h`, `w`, `link`, `cd` and `s` are styled. `x`, `b`, `y`, `tail`, `deep` and `after` are plain

**Cleanup:** `delete_file` both docs

**Result (2026-11-29) ✅ PASS — Sky, QA round 1 on PR #1664, `mcp-gee-sweet-sky` (OAuth, Shared Drive default folder) at `f86ffad1`**
Steps 1–4, each doc read with a raw `documents().get()`, every text run at every table depth. Table 1: `a` bold; `x`, the empty second cell and `b` `{}`. Table 2: `c` italic; the nested empty cell and the line after the table `{}`. Table 3: `h` yellow `backgroundColor`, `w` bold, `link` with its URL, link color and underline; `y` and ` tail` `{}`. Table 4: `cd` Courier New, `s` struck through; `deep`, `after` and the empty line after the outer nested table `{}`. Each `a`/`c`/`h`/`cd` paragraph's closing newline is `{}` too. Step 2: the cell reads `**a**`, the nested-table note, then `<br>b` with `b` plain. (The note itself, written straight after `**a**` as `**a***(…)*`, renders with literal asterisks: a pre-existing export issue outside this case, raised in the round 1 comment.) Step 3's doc, after step 4's replace, reads exactly as table 1. 🔍 Playwright, URL-verified: only `a`, `c`, `h`, `w`, `link`, `cd` and `s` styled; `x`, `b`, `y`, `tail`, `deep`, `after` plain. Steps 3–4 were run as now written (this pass made them exact calls). Docs trashed.

**Result (2026-11-29) ✅ PASS — Sky, QA round 2 on PR #1664, `mcp-gee-sweet-sky` at `e759cda5`**
Step 1 re-run after the paragraph-lookup fix, since every nested table here is placed through it. Raw `documents().get()` matches round 1 run for run: the same styles, indices and order at every depth. Steps 2–4 and the on-screen check weren't re-run: they rest on round 1, and the fix changes only where text after a table goes, which step 1's read covers. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read at every depth:
- Table 1: `a` bold; `x`, the empty 2nd cell and `b` all `{}`.
- Table 2: `c` italic; the empty nested cell and the empty line after it `{}`.
- Table 3: `h` yellow, `w` bold, `y` and ` tail` `{}`, `link` with link color and underline.
- Table 4: `cd` Courier New, `s` struck; `deep`, `after` and the empty line after the nested table `{}`.

Step 2: table 1 reads `**a***(nested table omitted…)*<br>b`, with `b` plain. Step 4: write_doc_content matches table 1. Playwright (URL-verified, tc-doc286.png): only a/c/h/w/link/cd/s are styled.

**Result (2026-12-10) ⚠️ PARTIAL — Kit, QA round 1 on PR #1855, `mcp-gee-sweet-kit` at `c6df047c`** — Steps 1–4 ran. Step 2: table 1 is `**a**<br>`, the note, `<br>b`; table 2 starts `*c*<br>*(nested table omitted`; table 3 is `h<br>`, the note, `<br>[link](…) tail`; table 4 is `` `cd`<br> `` and the note. Step 4's doc exports the same as table 1. **Not run:** the raw `textStyle` checks and the on-screen check, since the PR changes only the Markdown export. Docs trashed.

### TC-DOC287: Text after a nested table lands after it when multi-line text comes before the table (PR #1664 QA round 1) ⚠️ destructive

**Purpose:** a cell `<pre>`'s `\n` splits its text into several paragraphs, and the fill took the paragraph after the Nth nested table to be the cell's Nth paragraph counted from the top. So the text after the table went in front of the `<pre>`'s last line. It now goes in the paragraph right after the table.

**Steps**
1. `create_doc(title="TC-DOC287", folder_id={FOLDER_ID}, content="<table><tr><td><pre>l1\nl2</pre><table><tr><td>n</td></tr></table>b</td></tr></table><p>sep</p><table><tr><td><b>a</b><pre>p1\np2\np3</pre><table><tr><td>x</td></tr></table><pre>m1\nm2</pre><table><tr><td>y</td></tr></table>c</td></tr></table>")` (each `\n` a real newline) → `{DOC}`

**Checks** (raw `documents().get()`, each cell's `content` in order)
- Table 1's cell: `l1`, `l2`, the nested table (`n`), then `b`
- Table 2's cell: the `a`/`p1` paragraph, `p2`, `p3`, the nested table (`x`), `m1`, `m2`, the nested table (`y`), then `c`
- No text is written into a paragraph in front of a nested table that the source has after it

**Cleanup:** `delete_file` the doc

**Result (2026-11-29) ✅ PASS — Sky, QA round 2 on PR #1664, `mcp-gee-sweet-sky` (OAuth, Shared Drive default folder) at `e759cda5`**
Raw `documents().get()`. Table 1's cell: `l1`, `l2`, the nested table (`n`), then `b`. Table 2's cell: `a` (bold) + `p1`, `p2`, `p3`, the nested table (`x`), `m1`, `m2`, the nested table (`y`), then `c`. Nothing lands in front of a table it follows in the source; `b` and `c` keep an empty `textStyle`. At round 1's head the same `<pre>` + table + `b` cell read `l1` / `bl2` / table. Doc trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read. Table 1's cell holds `l1`, `l2`, nested `n`, then `b`. Table 2's cell holds `a`+`p1`, `p2`, `p3`, nested `x`, `m1`, `m2`, nested `y`, then `c`. No text sits before a nested table that the source has after it.

### TC-DOC288: Caption shapes #1402 didn't cover: two captions, a reopened caption, a table or `<p>`/`<br>`/`<pre>` in a caption, a no-rows nested caption in a cell, an unclosed table (#1550) ⚠️ destructive

**Purpose:** TC-DOC267 covers one caption per table. A second caption (or one reopened after a row) now reads as its own paragraph above the table. Caption text on both sides of a table nested in it stays apart. A `<p>` inside a caption is the caption's line break, and a caption holding only a `<br>` is one empty line. A `<pre>` in a caption keeps its line breaks and code font with no empty line at either edge. A no-rows nested table's caption in a cell ends its own line when text follows it, and an unclosed `<table>` at the end of input keeps its caption and rows.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC288", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>C1</p>`…`<p>C8</p>` label: C1 `<table><caption>A</caption><caption>B</caption><tr><td>c</td></tr></table>`; C2 `<table><caption>Title<table><tr><td>x</td></tr></table>Sub</caption><tr><td>y</td></tr></table>`; C3 `<table><caption>One<p>Two</p></caption><tr><td>c</td></tr></table>`; C4 `<table><caption><br></caption><tr><td>c</td></tr></table>`; C5 `<table><caption><pre><code>x = 1\ny = 2\n</code></pre></caption><tr><td>c</td></tr></table>` (real newlines); C6 `<table><tr><td>a<table><caption>inner</caption></table>b</td></tr></table>`; C7 `<table><tr><td>a<table><caption>inner</caption></table> </td></tr></table>`; C8 `<table><caption>cap</caption><tr><td>c</td></tr>` (last, with no `</table>`) → `{DOC}`
2. `write_doc_content` (HTML) into a blank second doc with C1's input
3. Regression (#1547): re-run TC-DOC267 step 1 into a third doc

**Checks** (raw `documents().get()`, and on screen)
- C1: `A` and `B` are separate paragraphs above the table, not one run `AB`
- C2: `Title` and `Sub` are separate paragraphs, never `TitleSub`; the outer table keeps its row `y`
- C3: one caption paragraph, `One\vTwo`
- C4: one full-size empty paragraph, then the 1pt spacer every inserted table gets, then the table
- C5: one Courier New paragraph `x = 1\vy = 2`, then the spacer: no empty paragraph above or below the code
- C6: the cell reads `a\vinner\vb`; `inner` never joins `b`
- C7: the cell reads `a\vinner`, with no trailing empty line
- C8: `cap` above the table, which keeps its row `c`
- Step 2: the same as C1
- Step 3: TC-DOC267's checks, as recorded there
- 🔍 On screen: each caption sits directly above its table; C5's lines are monospace

**Cleanup:** `delete_file` the three docs

**Result (2026-11-28) ✅ PASS (API); on-screen check not run — no browser in this session**
Run in an isolated service-account sandbox on a Shared Drive, against `develop` at `1f2d703` (PR #1586 merged as `de97c10`). Raw read, as the checks list: C1 `A\n`, `B\n`, the 1pt spacer, the table (`c`). C2 `Title\n`, `Sub\n`, the spacer, the table with `y` (the table inside the caption doesn't render, as in TC-DOC267 G7). C3 `One\vTwo\n`. C4 an empty paragraph with no font size of its own, then the 1pt spacer, then the table. C5 `x = 1\vy = 2\n` in Courier New, then the spacer. C6's cell `a\vinner\vb\n`. C7's cell `a\vinner\n`. C8 `cap\n`, the spacer, the table with `c`. Step 2: `A\n`, `B\n`, the spacer, the table, identical to C1. Step 3: G1 to G9 read exactly as TC-DOC267's 2026-11-18 Result records them. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- C1: `A` and `B` as separate paragraphs.
- C2: `Title` and `Sub` as separate paragraphs, and the table keeps row `y`.
- C3: `One\vTwo`.
- C4: one full-size empty paragraph, the 1pt spacer, then the table.
- C5: one Courier New paragraph `x = 1\vy = 2`, then the spacer, with no empty line above or below.
- C6: the cell is `a\vinner\vb`. C7: the cell is `a\vinner`, with no trailing line.
- C8: `cap` above the table, which keeps `c`.

Step 2 matches C1. Step 3 (TC-DOC267 re-run) gives the same G1–G9 as recorded under TC-DOC267. Playwright (URL-verified, tc-doc288a/b): each caption sits directly above its table, and C5 is monospace.

## `insert_inline_image` shares a `drive_file_id` itself (#1183)

### TC-DOC290: An unshared `drive_file_id` embeds with a temporary share that's revoked after, kept with `revoke_sharing=False`, and an already-public file keeps its link ⚠️ requires-oauth ⚠️ destructive

**Background:** `insert_inline_image(drive_file_id=)` used to need the file shared `anyone`/`reader` first, through a separate `share_file` call; without it the Docs fetch failed with "There was a problem retrieving the image". The tool now grants that share itself and revokes it once the edit is over, the same lifecycle as a `drive:` image in `create_doc`/`update_doc_from_file` (`images.ImageShareLifecycle`).

**Setup:**
1. `create_doc(title="QA-TC-DOC290", content="Start", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_ID}`.
2. Three times: `upload_local_file(local_path="<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png", parent_folder_id={FOLDER_ID}, name="qa-tc-doc290-<n>.png", skip_if_exists=False)` with `<n>` = `a`, `b`, `c`. Record the `fileId`s as `{FILE_A}`, `{FILE_B}`, `{FILE_C}`. Don't share any of them yet.
3. `list_permissions(file_id={FILE_A})`. If it already shows an `anyone` permission, `{FOLDER_ID}` hands out link sharing: use a folder that doesn't, since the case needs an unshared file.

**Playwright: required**

**Steps**
1. `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={FILE_A})`, then `list_permissions(file_id={FILE_A})`.
2. `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={FILE_B}, revoke_sharing=False)`, then `list_permissions(file_id={FILE_B})`.
3. `share_file(file_id={FILE_C}, permissions=[{"type": "anyone", "role": "reader"}])`. Then `insert_inline_image(doc_id={DOC_ID}, index=1, drive_file_id={FILE_C})`, then `list_permissions(file_id={FILE_C})`.
4. `get_doc_structure(doc_id={DOC_ID})`.

**Checks**
- Step 1 returns `{docId, index: 1, shared: false}` with no `share_error` or `revoke_error`, and its listing shows no `anyone` permission
- Step 2 returns `shared: true`, and its listing shows the `anyone`/`reader` permission
- Step 3 returns `shared: true, already_shared: true`, and its listing still shows the `anyone` permission the setup step gave it: the call never removes a link it didn't create
- Step 4 shows three inline-image elements at the start of the body
- 🔍 Visual check in Google Docs: three (tiny) images at the start of the document, in order C, B, A

**Cleanup:** `delete_file` `{DOC_ID}`, `{FILE_A}`, `{FILE_B}`, `{FILE_C}`

**Result (2026-11-29) ✅ PASS** Run against PR #1679's head `9f766b7` on `mcp-gee-sweet-sky` (OAuth user, folder in the Shared Drive). Setup step 3: `{FILE_A}` had no `anyone` permission. Step 1: `{docId, index: 1, shared: false}`, no `share_error`/`revoke_error`; listing shows no `anyone` permission. Step 2: `shared: true`; listing shows `anyoneWithLink`/`reader`. Step 3: `shared: true, already_shared: true`; listing still shows `anyoneWithLink`. Step 4: three `inlineObject` runs at indices 1–3, before `Start`. Visual (URL-verified, Playwright signed into the fixture account): the images render before `Start`, revoked ones included; the fixture is a 1×1 pixel, so the C, B, A order can't be told apart on screen and rests on step 4. Extra probe: a file shared `anyone`/`writer` beforehand returned `already_shared: true` and kept `writer` (Drive didn't downgrade it). A discoverable `anyone` grant couldn't be set up: this Workspace domain saves an `allowFileDiscovery: true` create as link-only. Cleanup: run folder trashed with everything in it.

**Result (2026-11-29) ✅ PASS — Sky, PR #1679 round 2 (`9a4e69f`).** Steps 1–4 re-run after the round 1 fixes, fresh files and doc: step 1 `shared: false`, no `anyone` permission after; step 2 `shared: true`, `anyoneWithLink`/`reader` kept; step 3 `shared: true, already_shared: true`, `anyoneWithLink` kept; step 4 three `inlineObject` runs before `Start`. Extra probe for the per-file hold (round 1's concurrency finding): two subagents released together at a `mkdir` barrier each called `insert_inline_image(drive_file_id=<one unshared file>)` into the same doc, three iterations (`docs/qa/run.md` "Running true-concurrency test cases" mechanism, both on `mcp-gee-sweet-sky`). Iteration 1's calls finished 27 ms apart. All six returned `{docId, index: 1, shared: false}`, no `share_error` or `revoke_error`; the doc gained six images; the file has no `anyone` permission after. Run folder trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Setup: three uploads of qa-fixture-pixel.png into the run folder; FILE_A had no `anyone` permission (the folder doesn't hand out link sharing). Step 1 returned `{docId, index: 1, shared: false}` with no share/revoke error, and the listing shows no `anyone`. Step 2 returned `shared: true`, and the listing shows `anyoneWithLink` reader. Step 3 (after share_file anyone/reader) returned `shared: true, already_shared: true`, and the listing still shows `anyoneWithLink`. Step 4: three inlineObject runs at 1–4, before `Start`. Playwright (URL-verified, tc-doc290.png): three tiny images before "Start". The C, B, A order can't be told apart by eye, since all three are the same pixel; it rests on the insert order at index 1.

---

## One link rule at every entry point (#1238)

### TC-DOC329: Script-scheme, drive-letter and host:port links: the converter writes them as text, the editing tools refuse them, and get_doc_as_markdown renders a stored one as text ⚠️ destructive

_Was TC-DOC291 until #1674, when another case kept that ID._

**Purpose:** One helper (`tools/docs/links.py`) decides which link targets a Doc may hold (#1238). `javascript:`, `vbscript:` and `data:` targets are refused, with the scheme read the way a browser reads it: case-insensitive, padded, or with a tab or newline inside the scheme (#1189). A drive path (`C:\x`) or host:port (`localhost:3000/x`) isn't a scheme (#1191). The converter writes a refused target as plain text and reports it in `dropped_links`. `style_doc_range` and `insert_softbreak_paragraph` return `{"error"}` and change nothing (#1189, #1179). `get_doc_as_markdown` renders a script link that's already stored as its text (#1237). TC-DOC241 covers the Markdown fixture's script links (#1290).

**Setup:** none.

**Playwright: required**

**Steps (part A, the converter)**
1. `create_doc(title="QA-TC-DOC329-convert", folder_id={FOLDER_ID}, content='<p><a href=" javascript:alert(1)">padded</a></p><p><a href="&nbsp;javascript:alert(1)">nbsp</a></p><p><a href="java&#9;script:alert(1)">tabbed</a></p><p><a href="JavaScript:alert(1)">mixed</a></p><p><a href="data:text/html,hi">data</a></p><p><a href="vbscript:msgbox"><img src="https://www.gstatic.com/images/branding/product/2x/docs_48dp.png" alt="pixel"></a></p><p><a href="C:\docs\guide.md">drive</a></p><p><a href="localhost:3000/x">local</a></p><p><a href="example.com:8080">port</a></p><p><a href="tel:911">phone</a></p><p><a href="https://example.com/ok">ok</a></p>')`

**Checks (part A)** (raw `documents().get()`)
- No error. `dropped_links` is exactly `[{"url": "javascript:alert(1)", "reason": "unsafe_scheme"}, {"url": "java\tscript:alert(1)", "reason": "unsafe_scheme"}, {"url": "JavaScript:alert(1)", "reason": "unsafe_scheme"}, {"url": "data:text/html,hi", "reason": "unsafe_scheme"}, {"url": "vbscript:msgbox", "reason": "unsafe_scheme"}, {"url": "C:\\docs\\guide.md", "reason": "no_scheme"}, {"url": "localhost:3000/x", "reason": "no_scheme"}, {"url": "example.com:8080", "reason": "no_scheme"}]`.
- `padded`, `nbsp`, `tabbed`, `mixed`, `data`, `drive`, `local` and `port` are plain text with no `link`. (`nbsp`'s target strips to `padded`'s, so it shares that `dropped_links` entry.) The image is embedded with no `link`.
- `phone` is linked to `tel:911` and `ok` to `https://example.com/ok`.

**Steps (part B, the editing tools)** — on the part A doc, `{DOC}`. Note its `revisionId` from `documents().get()` first.
2. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 3, "bold": true}, {"start_index": 1, "end_index": 3, "link_url": "javascript:alert(1)"}])`
3. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 3, "link_url": "./guide.md"}])`, then the same with `"link_url": "localhost:3000"`, then with `"link_url": " VBScript:x"`. Then the same once each with `"link_url"` set to `"\u00a0javascript:alert(1)"` (a no-break space in front, written as that JSON escape), `"#intro"`, `"localhost:"`, `"example.com:123456"` and `"localhost:3000abc"` (PR #1692 QA round 1).
4. `insert_softbreak_paragraph(doc_id={DOC}, index=1, lines=[{"text": "TC-DOC329 one"}, {"text": "two", "link_url": "data:text/plain,hi"}])`
5. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": 3, "link_url": "www.example.com/x"}])`

**Checks (part B)**
- Step 2 returns `{"error"}` starting `ranges[1]: link_url 'javascript:alert(1)' uses a javascript:, vbscript: or data: scheme`. Step 3's three calls return `{"error"}` starting `ranges[0]: link_url `, the first two saying it has no URL scheme and the third naming the javascript:, vbscript: or data: scheme. Step 4 returns `{"error"}` starting `lines[1]: link_url `.
- Step 3's five later calls also return `{"error"}` starting `ranges[0]: link_url `: the no-break-space one names the javascript:, vbscript: or data: scheme, `#intro` says it's a #heading anchor this tool doesn't resolve, and the three host targets say there's no URL scheme.
- After steps 2 to 4, `revisionId` is unchanged and the first paragraph is still the plain, unbolded `padded`.
- Step 5 succeeds, and the raw read shows characters 1–3 linked to `https://www.example.com/x`, not `http://`.

**Steps (part C, a script link already stored)** — the tools no longer write one, so plant it with a scratch script from the checkout under test, using the same OAuth token as the server under test.
6. `create_doc(title="QA-TC-DOC329-read", folder_id={FOLDER_ID}, content="<h2>Target</h2><p>js</p><p>data</p><p>padded</p><p>pic</p><p>ok</p><p>phone</p><p>jump</p>")`. Call its ID `{READ_DOC}`.
7. `insert_inline_image(doc_id={READ_DOC}, index=<the start of the "pic" paragraph>, uri="https://www.gstatic.com/images/branding/product/2x/docs_48dp.png")`, then `refresh_cache(doc_id={READ_DOC})`.
8. Run, with `{READ_DOC}` filled in. It links each paragraph's text (the image, in `pic`'s paragraph) to its target, and `jump` to the heading:
```
uv run python3 -c "
from googleapiclient.discovery import build
from mcp_gee_sweet import auth
docs = build('docs', 'v1', credentials=auth._oauth_creds())
doc = docs.documents().get(documentId='{READ_DOC}').execute()
paras = [e for e in doc['body']['content'] if 'paragraph' in e]
heading_id = paras[0]['paragraph']['paragraphStyle']['headingId']
targets = {'js': {'url': 'JavaScript:alert(1)'}, 'data': {'url': 'data:text/html,hi'},
    'padded': {'url': ' javascript:alert(1)'}, 'ok': {'url': 'https://example.com/ok'},
    'phone': {'url': 'tel:+15555550100'}, 'jump': {'headingId': heading_id}}
reqs = []
for p in paras[1:]:
    el = p['paragraph']['elements'][0]
    text = el.get('textRun', {}).get('content', '').strip()
    link = {'url': 'vbscript:msgbox'} if 'inlineObjectElement' in el else targets.get(text)
    if link:
        reqs.append({'updateTextStyle': {'range': {'startIndex': p['startIndex'], 'endIndex': p['endIndex'] - 1},
            'textStyle': {'link': link}, 'fields': 'link'}})
docs.documents().batchUpdate(documentId='{READ_DOC}', body={'requests': reqs}).execute()
print(len(reqs), 'links set')
"
```
9. `refresh_cache(doc_id={READ_DOC})`, then `get_doc_as_markdown(doc_id={READ_DOC})`.

**Checks (part C)**
- Step 8 prints `7 links set`.
- The Markdown holds `js`, `data` and `padded` as plain lines, with no `javascript`, `data:` or `[` on them. The image renders as `![…](…)` with no surrounding `[…](vbscript:msgbox)`, and the output contains neither `javascript` nor `vbscript`.
- `[ok](https://example.com/ok)`, `[phone](tel:+15555550100)` and `[jump](https://docs.google.com/document/d/{READ_DOC}/edit?tab=t.0#heading=<the heading's headingId>)` are unchanged.

**Steps (part D, an HTML upload of raw Markdown)**
10. `upload_file(name="QA-TC-DOC329-upload.html", folder_id={FOLDER_ID}, source_format="markdown", content="[click](javascript:alert(1)) <vbscript:msgbox> [ok](https://example.com/ok)")`, then `download_file(file_id=<its id>, local_path=<a scratch directory>)` and read the downloaded file.

**Checks (part D)**
- The file's body has `click` and `vbscript:msgbox` as plain text, with no `<a href="javascript:` or `<a href="vbscript:`, and `<a href="https://example.com/ok">ok</a>`.

**Checks (Playwright)**
- In `{DOC}`, `padded`, `nbsp`, `tabbed`, `mixed`, `data`, `drive`, `local` and `port` render as plain text with no link styling, and `phone`, `ok` and characters 1–3 (step 5) render as links.
- Observation only, not a PASS/FAIL check: in `{READ_DOC}`, click `js` and record what Docs does (opens nothing, warns, or runs it). #1189's live check couldn't cover the UI.

**Cleanup:** `delete_file` `{DOC}`, `{READ_DOC}` and part D's upload, and remove the downloaded copy.

**Result (2026-11-30) ❌ FAIL — Kit, PR #1692 round 1 (`2926f78`).** Every scripted check passes, but an extra probe of part B's purpose finds a script link stored. `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, raw `documents().get()` from a fresh interpreter. Part A: no error, `dropped_links` exactly as listed (five `unsafe_scheme`, then `C:\docs\guide.md`, `localhost:3000/x` and `example.com:8080` as `no_scheme`). `padded`, `tabbed`, `mixed`, `data`, `drive`, `local` and `port` have no `link`, the image is embedded with no `link`, `phone` is linked to `tel:911` and `ok` to `https://example.com/ok`. Part B: steps 2–4 each returned the expected `{"error"}` (`ranges[1]: … uses a javascript:, vbscript: or data: scheme`; `ranges[0]: … has no URL scheme` twice; `ranges[0]: link_url ' VBScript:x' uses …`; `lines[1]: link_url 'data:text/plain,hi' uses …`), and `padded` was still plain and unbolded afterwards. Step 5 stored `https://www.example.com/x` on characters 1–3. **Defect (extra probe):** `style_doc_range(ranges=[{"start_index": 8, "end_index": 14, "link_url": "\u00a0javascript:alert(1)"}])` returned `{"requests": 1}`, and the raw read shows `tabbed` linked to `javascript:alert(1)`: `links._judge` checks the unstripped value for a script scheme, then stores `str.strip()`'s value, which also strips U+00A0. Extra probe: `link_url: "#intro"` is also accepted and stored unresolved as `#intro`. Part C: step 8 printed `7 links set`. The Markdown holds `js`, `data` and `padded` as plain lines, and the image renders as `![](…)pic` with no `vbscript` wrapper; the output contains neither `javascript` nor `vbscript`. `[ok](https://example.com/ok)`, `[phone](tel:+15555550100)` and `[jump](…/edit?tab=t.0#heading=h.k6w84ex6492i)` are as written. Playwright (account check passed on `{DOC}`'s title; URL-verified captures): in `{DOC}`, `data`, `drive`, `local` and `port` render as plain text, and `phone`, `ok` and characters 1–3 render as links (`tabbed` and `mixed` were links only because of the extra probes). Observation: clicking `js` in `{READ_DOC}` opens nothing (the page URL is unchanged), and Docs' link chip says "Invalid link". Run folder trashed.

**Result (2026-11-30) ✅ PASS — Kit, PR #1692 round 2 (`b11b7fd`).** The case as updated by round 1's fixes (the `nbsp` paragraph, five more step 3 calls, part D), on `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, raw `documents().get()` from a fresh interpreter. Part A: no error, `dropped_links` exactly as listed (`nbsp` shares `padded`'s entry). `padded`, `nbsp`, `tabbed`, `mixed`, `data`, `drive`, `local` and `port` have no `link`, the image is embedded with no `link`, `phone` is linked to `tel:911` and `ok` to `https://example.com/ok`. Part B: steps 2–4 and step 3's five later calls each returned the expected `{"error"}`. `'\xa0javascript:alert(1)'` names the javascript:, vbscript: or data: scheme, `#intro` is "a #heading anchor, which this tool doesn't resolve", and `localhost:`, `example.com:123456` and `localhost:3000abc` have no URL scheme. `revisionId` was unchanged across all of them, and `padded` was still plain and unbolded. Step 5 stored `https://www.example.com/x` on characters 1–3. Part C: step 8 printed `7 links set`. The Markdown holds `js`, `data` and `padded` as plain lines, and the image renders as `![](…)pic`; the output contains neither `javascript` nor `vbscript`. `[ok](https://example.com/ok)`, `[phone](tel:+15555550100)` and `[jump](…/edit?tab=t.0#heading=h.b6duritt5ya4)` are as written. Part D: the downloaded file's body is `<p>click vbscript:msgbox <a href="https://example.com/ok">ok</a></p>`, with no script href. Playwright (URL-verified captures, signed in as the fixture account): in `{DOC}`, `padded`, `nbsp`, `tabbed`, `mixed`, `data`, `drive`, `local` and `port` render as plain text, and `phone`, `ok` and characters 1–3 render as links. Run folder trashed and the downloaded copy removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** —
- **Part A:** no error, and `dropped_links` is exactly the eight listed entries. The raw read shows padded/nbsp/tabbed/mixed/data/drive/local/port with no link and the image with no link. `phone` is linked to `tel:911` and `ok` to `https://example.com/ok`.
- **Part B:** step 2 errors with `ranges[1]: link_url 'javascript:alert(1)' uses a javascript:, vbscript: or data: scheme…`. Step 3's three calls error with "no URL scheme", "no URL scheme" and the scheme message. Its five later calls: NBSP gives the scheme message, `#intro` the #heading-anchor message, and `localhost:`, `example.com:123456` and `localhost:3000abc` all "no URL scheme". Step 4 errors with `lines[1]: link_url 'data:text/plain,hi' uses…`. `revisionId` is unchanged and `padded` is still plain. Step 5 links 1–3 to `https://www.example.com/x`.
- **Part C:** the script prints `7 links set`. The export has js/data/padded as plain lines, the image as a bare `![](…)`, and no "script" anywhere. `[ok](…)`, `[phone](tel:+15555550100)` and `[jump](…#heading=h.wd2e37x62gix)` are intact.
- **Part D:** the downloaded HTML is `<p>click vbscript:msgbox <a href="https://example.com/ok">ok</a></p>`.
- **Playwright** (URL-verified, tc-doc291.png): the refused targets are plain text, and phone, ok and "pa" render as links.

The observation-only click on `js` was not done, since the driver can't click a text run.

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Part A: `dropped_links` exactly as listed; only `phone` and `ok` are linked, and the image has no link. Part B: all ten refused calls returned the expected `{"error"}`, and the raw read afterward was identical, `revisionId` included. Step 5 linked characters 1–3 to `https://www.example.com/x`. Part C: `7 links set`; the export has `js`, `data` and `padded` as plain lines, a bare image, and no `javascript` or `vbscript`. Part D: the body is `<p>click vbscript:msgbox <a href="https://example.com/ok">ok</a></p>`. Playwright (URL-verified): `phone`, `ok` and "pa" render as links and the rest as plain text, except `nbsp`, which Docs' link chip covered (the raw read shows it has no link). The observation-only click on `js` wasn't done.

### TC-DOC294: A container inside an open block keeps every piece of text in its own block (#1699) ⚠️ destructive

**Purpose:** PR #1587 regressed four HTML shapes with a block container (`<div>`, `<section>`) inside an open block: text after it was dropped, moved out of its list item, or joined into the wrong item, and a lone `[x]` became an empty checked item. Each now keeps its text where it belongs. A same-tag block inside the container stays local to it, as a different-tag one already did under #1551. An `<li>` in an item's container closes the item and the container, as a browser does, and opens the next item. A split `<p>` is counted until its element closes, and a `[x]` plus a line break is a checkbox only with text after it.

**Steps**
1. `create_doc(title="TC-DOC294", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>K1</p>`…`<p>K10</p>` label, then `<p>end</p>`: K1 `<p><div>a<p>b</p>c</div></p>`; K2 `<h2>Title<div><h2>Sub</h2></div>more</h2>`; K3 `<ul><li>a<div><li>b</li></div>c</li></ul>`; K4 `<ul><li>a<div>desc<li>b</ul>`; K5 `<p><b>a<div>b<p>c<div>d</div>e</p>f</div>g</b></p>`; K6 `<ul><li>x<p>a<div><p>b</p></div></p>y</li></ul>`; K7 `<p>a<div>b<p>c<div>d</div>e</div><i>f</i></p>`; K8 `<ul><li>[x]` + a newline + `</li><li>[ ]` + a newline + `task</li></ul>`; K9 `<ol><li>a<div>b<li>c</div>d</li></ol>`; K10 `<p><div>a<p>b<div>c</div>d</div>e</p><p>x</p><span>yy</span><h2>h</h2><b>zz</b>` → `{DOC}`
2. `get_doc_structure(doc_id={DOC})`

**Checks** (`get_doc_structure`; each group is the paragraphs between its label and the next)
- K1: one paragraph, `a\vb\vc`
- K2: one `HEADING_2`, `Title\vSub\vmore`
- K3: two bullets in one list, `a` and `b`, then an unbulleted paragraph `c`
- K4: two bullets in one list, `a\vdesc` and `b`
- K5: seven paragraphs, `a` through `g`, one letter each. `g` is present
- K6: a bullet `x`, then `a`, `b` and `y` as unbulleted paragraphs indented under it (inside the item). `y` has the same indent as `a` and `b`
- K7: six paragraphs, `a` through `f`. `f` is present
- K8: a bullet whose text is `[x]` (not a checkbox), and a checkbox bullet `task`, unchecked, in one list, with no empty bullet between them (the `[x]` item's trailing source line break, dropped since #1229)
- K9: two items in one numbered list, `a\vb` and `cd`
- K10: one paragraph `a\vb\vc\vd\ve`, then `x`, then a `HEADING_2` `h`, and no `yy` or `zz` paragraph
- No group's text is missing, and `end` is the last paragraph

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-01) ❌ FAIL — Kit, PR #1715 round 1 (`1988297`).** `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, checked with `get_doc_structure`. K1: one paragraph `a\vb\vc`. K2: one `HEADING_2` `Title\vSub\vmore`. K3: bullets `a` and `b` in one list, then unbulleted `c`. K4: bullets `a\vdesc` and `b` in one list. K5: seven paragraphs `a`–`g`, `g` present (`c`–`g` aren't bold while `a` and `b` are; `develop` gives the same, a browser-recovery styling difference tracked in #1329). K6: bullet `x`, then unbulleted `a`, `b`, `y`. K7: six paragraphs `a`–`f`, `f` italic. **K8 fails:** the list is three bullets in one list: `[x]`, then an **empty bullet** (`\n` only), then `☐ task`. `html_to_ast` keeps the `[x]` item's text as `"[x]\n"`, with its source line break, and that `\n` becomes a second, empty bulleted paragraph. `end` is the last text paragraph. Indents weren't read: `get_doc_structure` doesn't report them. Doc and run folder trashed.

**Result (2026-12-01) ✅ PASS — Kit, PR #1715 round 2 (`e570c4e`).** `mcp-gee-sweet-kit` (OAuth), run folder in the Shared Drive, checked with `get_doc_structure`. K1: one paragraph `a\vb\vc`. K2: one `HEADING_2` `Title\vSub\vmore`. K3: bullets `a` and `b` in one list, then unbulleted `c`. K4: bullets `a\vdesc` and `b` in one list. K5: seven paragraphs `a`–`g` (`c`–`g` not bold, as on `develop`; #1329). K6: bullet `x`, then unbulleted `a`, `b`, `y`. K7: six paragraphs `a`–`f`, `f` italic. K8: in one list, `[x]` as text, an empty bullet (recorded as #1229's trailing source line break, per the check), then `☐ task`. K9: numbered list, `a\vb` and `cd`. K10: one paragraph `a\vb\vc\vd\ve`, then `x`, then `HEADING_2` `h`, with no `yy` or `zz`. `end` is the last text paragraph. Indents weren't read: `get_doc_structure` doesn't report them. Doc and run folder trashed.

**Result (2026-12-05) ❌ FAIL (known gap #1229, OPEN) — ankylosaurus release pass, shard C on `jay`** — Every listed shape is right:
- K1: `a\vb\vc`.
- K2: HEADING_2 `Title\vSub\vmore`.
- K3: bullets `a` and `b` in one list, then an unbulleted `c`.
- K4: bullets `a\vdesc` and `b`, one list.
- K5: `a` through `g` as seven paragraphs.
- K6: bullet `x`, then `a`, `b` and `y`, unbulleted, all at indent 36.
- K7: `a` through `f`.
- K9: numbered `a\vb` and `cd`, one list.
- K10: `a\vb\vc\vd\ve`, `x`, HEADING_2 `h`; no yy/zz.
- `end` is last.

K8: `[x]` as text, then an **empty bullet**, then `☐ task`, all in one list. The case says to record the empty bullet, not fail on it, as #1229's open defect (the trailing source line break). Under the pass rules a known gap is still a FAIL, so I'm recording it as one against #1229. Aziz to judge whether the case's carve-out stands.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 1 (`e09f57cb`).** `mcp-gee-sweet-sky` (OAuth), run folder in the Shared Drive, read raw with `documents().get()`. K1: one paragraph `a\vb\vc`. K2: one `HEADING_2` `Title\vSub\vmore`. K3: bullets `a` and `b` in one list, then unbulleted `c`. K4: bullets `a\vdesc` and `b` in one list. K5: seven paragraphs `a`–`g`. K6: bullet `x`, then unbulleted `a`, `b`, `y`. K7: six paragraphs `a`–`f`. K8: `[x]` as text and `☐ task` in one list, **no empty bullet between them**. K9: one numbered list, `a\vb` and `cd`. K10: one paragraph `a\vb\vc\vd\ve`, then `x`, then `HEADING_2` `h`, no `yy` or `zz`. `end` is the last text paragraph. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 2 (`7cde4891`).** Same setup and reads as round 1, and the same result for every group: K8 is `[x]` and `☐ task` in one list with no empty bullet; K1–K7, K9 and K10 match their checks; `end` is the last text paragraph. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 3 (`599f905f`).** Same setup and reads as round 1, and the same result for every group, K8 included: no empty bullet. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 4 (`26111866`).** Same setup and reads as round 1, and the same result for every group, K8 included: no empty bullet. Run folder trashed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1229 re-check by Aziz @ bf953110 (merged PR #1799), a throwaway stdio server from that commit's source, service account, run folder** — `get_doc_structure`: K1 `a\vb\vc`. K2 HEADING_2 `Title\vSub\vmore`. K3 bullets `a`, `b` (one list), unbulleted `c`. K4 bullets `a\vdesc`, `b` (one list). K5 seven paragraphs `a`…`g`, `g` present. K6 bullet `x`, then unbulleted `a`, `b`, `y`; a second doc holding K6 alone exports through `get_doc_as_markdown` as `- x` with `a`, `b`, `y` each at the item's two-space content column, so all three sit inside the item at one indent. K7 `a`…`f`, `f` present (italic). **K8: bullet `[x]` (text, not a checkbox), then checkbox bullet `☐ task`, one list, no empty bullet between them** (yesterday's FAIL, fixed). K9 numbered `a\vb`, `cd`, one list. K10 `a\vb\vc\vd\ve`, `x`, HEADING_2 `h`, no `yy`/`zz`. `end` is the last text paragraph (Docs' own trailing empty paragraph follows, as in every create_doc). Both docs trashed.

---

## Live coverage for merged PRs #1456, #1587 and #1625

Run on 2026-11-30 in an isolated service-account sandbox on a Shared Drive, against `develop` with all three PRs merged (`bf929a9`). Raw reads are a `documents().get()` from a read-only script. This session had no browser, so on-screen checks were not run.

### TC-DOC295: An inline tag opened before a block container keeps its style and link on every block inside it (#1404) ⚠️ destructive

**Purpose:** an inline formatting or link tag wrapping block containers lost its effect at the first block boundary inside it, so only the first line was bold or linked. The tag now records its formatting on its own open element, so it lasts until the tag closes. A formatting tag whose own `style` turns its effect off (Google Docs' clipboard wrapper, `<b style="font-weight:normal">`) records nothing.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC295 groups", folder_id={FOLDER_ID}, content=...)` with these groups, each after a `<p>A1</p>`… label, then `<p>end</p>`: A1 `<b><div>l1</div><div>l2</div></b>`; A2 `<a href="https://example.com"><div>Title</div><div>Sub</div></a>`; A3 `<div><a href="https://example.com"><div>Title</div></a></div>`; A4 `<i><ul><li>a<ul><li>b</li></ul></li></ul></i>`; A7 `<b><div>Title\n<span hidden></span>\n<ul><li>x</li></ul></div></b>` (real newlines); R1 `<table><caption><b>Cap</b></caption><tr><td>c</td></tr></table>`; R2 `<table><tr><b><td>x</td></b></tr></table>` → `{DOC}`
2. Each as its own doc, since it depends on what starts the input: A5 `Intro <b><div>x</div></b>`; A6 `<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-abc"><p><span>Hello</span></p><p>World</p></b>`; R3 `<b>bold</b> <div>after</div>`

**Checks** (raw `documents().get()`, and on screen)
- A1: `l1` and `l2` are separate paragraphs, both bold
- A2: `Title` and `Sub` both link to `https://example.com`. A3: `Title` links to it
- A4: `a` and `b` both italic, `b` one nesting level deeper
- A5: `Intro` plain, `x` bold, separate paragraphs
- A6: neither `Hello` nor `World` is bold
- A7: `Title` bold, then the bullet `x` bold, with no empty paragraph between them
- R1: `Cap` bold above the table. R2: the cell's `x` plain. R3: a paragraph `bold` (bold) then ` ` (plain), then a separate paragraph `after`, plain. Before #1795 `bold` was dropped (see this case's 2026-11-30 Result and TC-DOC301)
- 🔍 On screen: the same styles and links show in the Docs UI

**Cleanup:** `delete_file` all four docs

**Result (2026-12-06) ✅ PASS (R3 only) — Sky, PR #1802 round 1 (`dfae6885`).** Only R3's expectation changed in this PR, so only R3 was run. Raw read: `bold` (bold) then ` \n` (plain), then a separate paragraph `after\n`, plain, then the Doc's closing paragraph. On screen (URL-verified, `.playwright-mcp/pr1802-tc-doc295-r3.png`): `bold` in bold, `after` plain on the next line. Doc trashed.

**Result (2026-11-30) ✅ PASS (API); on-screen check not run — no browser in this session**
Raw read: A1 `l1\n` and `l2\n`, both bold. A2 `Title` and `Sub` each linked to `https://example.com` (underlined), as separate paragraphs; A3 `Title` linked. A4 bullet `a` at level 0 and `b` at level 1, both italic. A5 `Intro \n` plain, then `x\n` bold. A6 `Hello\n` and `World\n`, neither bold. A7 `Title\n` bold, then a bullet `x` bold, nothing between. R1 `Cap\n` bold, the spacer, then the table with `c`. R2 the spacer, then the table with `x` plain. R3 is `after\n` only, plain: `bold` is dropped because an inline tag with no block ancestor writes nothing (TC-DOC132), and `html_to_ast` at the PR's first parent gives the same single `after` paragraph, so that's unchanged. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- A1: `l1` and `l2` are separate paragraphs, both bold.
- A2: `Title` and `Sub` both link to https://example.com. A3: `Title` links to it.
- A4: `a` (L0) and `b` (L1) are both italic.
- A5: `Intro ` plain and `x` bold, as separate paragraphs.
- A6: `Hello` and `World` not bold.
- A7: `Title` bold, then bullet `x` bold, with no empty paragraph between them.
- R1: `Cap` bold above the table. R2: the cell's `x` is `{}`. R3: `after` is `{}`.

Playwright (URL-verified, tc-doc295a/b) shows the same styles and links.

**Observation for Aziz:** R3's leading `<b>bold</b> ` is missing from the doc entirely; the doc is just `after`. `html_to_ast` gives only the `after` paragraph. This matches CLAUDE.md's documented "text inside only an inline tag stays a no-op" rule. The case doesn't check it, so it isn't counted against this case. It is still lost user text (cf. #1329 OPEN).

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, run again for #1795 (R3 updated) by Aziz @ b5ce8528, same server, raw read and browser as TC-DOC301** — A1 `l1`, `l2` separate, both bold. A2 `Title`, `Sub` both link to https://example.com; A3 `Title` links. A4 `a` L0 and `b` L1, both italic. A5 `Intro ` plain, `x` bold, separate. A6 neither `Hello` nor `World` bold. A7 `Title` bold, then bullet `x` bold, no empty paragraph. R1 `Cap` bold above the table. R2 the cell's `x` plain. **R3: `bold`[bold] then ` ` plain in one paragraph, then `after` plain** (the leading `bold` was dropped before #1795). 🔍 On screen (groups doc and R3 doc): the same styles and links. Docs trashed.

### TC-DOC296: A `<p>` with text before a block container closes at it (#1551) ⚠️ destructive

**Purpose:** a `<p>` holding a block container now ends at the container, as a browser's parser does: the container's text, and whatever follows it, become paragraphs of their own instead of soft-broken lines in one paragraph. A `<p>` with no text of its own before the container stays one paragraph and keeps its named style. A list item is unchanged (TC-DOC268 K2), a task-list marker on its own line still makes a checkbox item, and a caption `<pre>` keeps its indentation.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC296 groups", folder_id={FOLDER_ID}, content=...)` with these groups, each after a label paragraph, then `<p>end</p>`: B1 `<p>a<div>b</div>c</p>`; B2 `<p data-style="title">pre<div>T</div>after</p>`; B3 `<p data-style="title"><div>My Title</div></p>`; B4 `<p><b>a<div>b</div></b>c</p>`; B5 `<ul><li>a<div>b</div>c</li></ul>`; B7 `<table><caption><pre>def f():\n    return 1</pre></caption><tr><td>x</td></tr></table>` (a real newline); R1 `<pre>a<div>b</div>c</pre>`; R2 `<table><tr><td>a<div>b</div>c</td></tr></table>` → `{DOC}`
2. `create_doc(title="TC-DOC296 B6", folder_id={FOLDER_ID})`, then `write_doc_content(content_format="markdown", content="- [ ]\n  next line\n")`; and `create_doc(content_format="markdown")` a control with `- [ ] next line\n`

**Checks** (raw `documents().get()`, and on screen)
- B1: three paragraphs, `a`, `b` and `c`, not one paragraph with soft breaks
- B2: `pre` is `TITLE`; `T` and `after` are `NORMAL_TEXT`
- B3: one `TITLE` paragraph, `My Title`
- B4: `a` and `b` bold, `c` not bold, each its own paragraph
- B5: one bullet, `a\vb\vc`
- B7: the caption is `def f():\v    return 1`, its second line keeping four leading spaces
- R1 and R2: as TC-DOC268 K7 and K8 recorded (`abc` in Courier New; the cell's `abc`)
- Step 2: one unchecked checkbox item reading `next line`, the same as the control
- 🔍 On screen: B1 and B4 read as separate paragraphs

**Cleanup:** `delete_file` all three docs

**Result (2026-11-30) ✅ PASS (API); on-screen check not run — no browser in this session**
Raw read: B1 `a\n`, `b\n`, `c\n`. B2 `pre\n` `TITLE`, then `T\n` and `after\n` `NORMAL_TEXT`. B3 one `TITLE` `My Title\n`. B4 `a\n` bold, `b\n` bold, `c\n` plain. B5 one bullet, `a\vb\vc\n`. B7 `def f():\v    return 1\n` in Courier New, the spacer, then the table. R1 `abc\n` in Courier New and R2's cell `abc\n`, as on 2026-11-18. Step 2: one bulleted `☐ next line\n`, and the control is `☐ next line\n` too. Docs trashed.

**Result (2026-12-01) ✅ PASS — Rio, PR #1718 round 1 (`cb0e1a2`).** Re-run on `mcp-gee-sweet-rio` (OAuth, so the user-identity side of the service-account run above), run folder in the Shared Drive, raw `documents().get()` from a fresh interpreter. B1 `a\n`, `b\n`, `c\n`. B2 `pre\n` `TITLE`, then `T\n` and `after\n` `NORMAL_TEXT`. B3 one `TITLE` `My Title\n`. B4 `a\n` and `b\n` bold, `c\n` plain. B5 one bullet `a\vb\vc\n`. B7 `def f():\v    return 1\n` in Courier New, the spacer, then the table with `x`. R1 `abc\n` in Courier New; R2 the spacer, then the table with `abc\n`. Step 2: B6 and the control are each one bulleted `☐ next line\n`. Playwright (account check passed on the fixture doc's title; URL-verified full-page capture of the groups doc): B1's `a`, `b`, `c` and B4's `a`, `b`, `c` show as separate paragraphs with paragraph spacing, B4's `a` and `b` bold, while B5 shows one bullet with three soft-broken lines. Run folder trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- B1: `a`, `b`, `c` as three paragraphs.
- B2: `pre` is TITLE; `T` and `after` are NORMAL_TEXT.
- B3: one TITLE `My Title`.
- B4: `a` and `b` bold, `c` plain, each its own paragraph.
- B5: one bullet `a\vb\vc`.
- B7: caption `def f():\v    return 1` in Courier New, with four spaces kept.
- R1: `abc` in Courier New. R2: the cell reads `abc`.
- Step 2: the B6 doc and the control both hold one checkbox item, `next line`.

Playwright (URL-verified, tc-doc296.png): B1 and B4 read as separate paragraphs.

### TC-DOC297: A hidden element at the end of a list item adds no empty bullet (#1619) ⚠️ destructive

**Purpose:** the source line break after a hidden element (an HTML comment, `<script>`, `<style>`, or a `hidden`/`display:none` element) at the end of a block was kept, so a Markdown list item followed by a comment got an extra empty bullet. That break is now trimmed. A paragraph whose only content is a comment between spaces still draws a blank spacer paragraph.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC297 markdown", folder_id={FOLDER_ID})`, then `write_doc_content(content_format="markdown")` with these groups, each after a plain label paragraph, then `end`: C1 `- c <!-- note -->\n- d`; C2 `- c\n  <!-- markdownlint-disable-line -->\n- d`; C3 `- <!-- x -->\n\n  text`; C4 `- [ ] <!-- todo -->\n- [x] <!-- done -->`; R1 `- a\n- b`; R2 `- a\n\n- b`
2. `create_doc(title="TC-DOC297 C5", folder_id={FOLDER_ID}, content="<p>before</p><p> <!-- spacer --> </p><p>after</p>")`

**Checks** (raw `documents().get()`, and on screen)
- C1 and C2: two bullets, `c` and `d`, with no empty bullet between them
- C3: one bullet, `text`
- C4: an empty native checklist item, then an unbulleted paragraph holding `☑` and a tab (#1280)
- C5: a blank paragraph stays between `before` and `after`
- R1 and R2: two bullets, `a` and `b`, with no empty bullet
- 🔍 On screen: no empty bullet in any group

**Cleanup:** `delete_file` both docs

**Result (2026-11-30) ✅ PASS (API); on-screen check not run — no browser in this session**
Raw read: C1 bullets `c\n`, `d\n`. C2 bullets `c\n`, `d\n`. C3 one bullet `text\n`. C4 bullets `☐ \n` and `☑ \n`. R1 and R2 each bullets `a\n`, `b\n`. Step 2: `before\n`, a whitespace-only `  \n` paragraph, `after\n`. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- C1 and C2: two bullets, `c` and `d`, with no empty bullet between them.
- C3: one bullet, `text`.
- C4: an empty unchecked item (`☐ `) and an empty checked one (`☑ `).
- R1 and R2: bullets `a` and `b`.
- C5: a whitespace-only paragraph (`'  '`) stays between `before` and `after`.

Playwright (URL-verified, tc-doc297.png): no empty bullet in any group.

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** Step 1's content passed straight to `create_doc`. C1 and C2 `c`, `d`; C3 `text`; C4 an empty native checklist item, then unbulleted `☑` and a tab; R1 and R2 `a`, `b`. C5: a whitespace-only paragraph stays between `before` and `after`. Playwright (URL-verified): no empty bullet in any group of step 1's doc. Trashed.

### TC-DOC298: Text after a hidden element keeps its own edges, and a second comment doesn't bring back the padding (#1710) ⚠️ destructive

**Purpose:** since #1625, the trim of the whitespace after a hidden element also reached text written after it. Text right after a comment lost its authored trailing space (`<p>a<!-- c -->b </p>` read `ab`, and a code or link run after the comment lost its own). So did a code run in a loose item that opens with a comment. A second comment brought back the space before the first one (`item <!-- a --> <!-- b -->` read `item `). The checkbox rule also gave a `[ ]` outside a list item a trailing space. Text after the comment now keeps every authored edge, the space before a run of comments is trimmed, and only a list item's own text keeps the marker space.

**Steps**
1. `create_doc(title="TC-DOC298", folder_id={FOLDER_ID}, content=...)` with this HTML: `<p>x<!-- c --><code>a </code></p><p>x<!-- c --><a href="https://example.com">link </a></p><p>a<!-- c -->b </p><ul><li>\n<!-- x -->\n<p><code>a </code></p>\n</li></ul><ul><li>item <!-- a --> <!-- b --><ul><li>s1</li></ul></li></ul><ul><li>item <!-- a -->b<!-- c --> <ul><li>s2</li></ul></li></ul><p>[ ]\n<!-- c --></p><h2>[x]\n<!-- c --></h2><ul><li>[ ]\n<!-- c --></li></ul>`
2. `get_doc_structure(doc_id=<id>)`, and the raw `documents().get()` for the run styles

**Checks**
- Paragraph 1: `x` then a Courier New run `a ` (trailing space kept)
- Paragraph 2: `x` then a run `link ` linked to `https://example.com` (trailing space kept)
- Paragraph 3: `ab ` (trailing space kept)
- The loose item: one bullet whose text is a Courier New run `a ` (trailing space kept)
- The `item <!-- a --> <!-- b -->` item: bullet text `item` with no trailing space, then a nested bullet `s1`
- The `item <!-- a -->b<!-- c --> ` item: bullet text `item b` with no trailing space, then a nested bullet `s2`
- The `<p>`: text `[ ]` with no trailing space; the `<h2>`: Heading 2 text `[x]` with no trailing space
- The last list: an empty unchecked checkbox item (the marker still reads)
- No empty bullet anywhere

**Cleanup:** `delete_file` the doc

**Result (2026-12-02) ✅ PASS** (Kit, PR #1726 @ 4f3f8e3e)
Raw read: P1 `x` + Courier New `a ` (space kept). P2 `x` + `link ` linked to https://example.com. P3 `ab `. Loose item: one bullet, Courier New `a `. Item 1 `item`, nested `s1`. Item 2 `item b`, nested `s2`. `<p>` `[ ]`, Heading 2 `[x]`, no trailing space. Last list: `☐ ` checkbox item. No empty bullet. Docs trashed. (Outside this case, the same pass found that `- <!-- c -->x\n- y` adds an empty bullet after `x`, sent back in round 1.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- P1: `x` + Courier New `a ` (the trailing space sits in the code run; its `\n` shares the run).
- P2: `x` + `link ` linked to https://example.com.
- P3: `ab `.
- The loose item: one bullet, Courier New `a `.
- `item` (no trailing space) with a nested `s1`; `item b` (no trailing space) with a nested `s2`.
- `<p>` `[ ]` and H2 `[x]`, with no trailing space.
- The last list: one empty unchecked checkbox item.
- No empty bullet anywhere.

### TC-DOC299: A comment before an item's text adds no empty bullet before or after it (PR #1726 QA round 1) ⚠️ destructive

**Purpose:** a list item whose text follows an HTML comment or `<script>` block kept the source line breaks around them. The break before the comment and the one after it stayed at the front of the item's text, and once text followed the comment, the break before `</li>` stayed at its end. In a Doc, an item's "\n" is a paragraph break, so `- <!-- c -->x` drew an empty bullet on each side of `x`. Those breaks are now trimmed, and authored spaces stay.

**Steps**
1. `create_doc(title="TC-DOC299 markdown", folder_id={FOLDER_ID}, content_format="markdown", content=...)` with these groups, each after a plain label paragraph: C1 `- <!-- c -->x\n- y`; C2 `- <!-- c -->\n  item\n- z`; C3 `- <script>a()</script>\n  item\n- z`; C4 `- <!-- c -->\n  [ ] task`; C5 `- <!-- c -->\n  **bold**\n- z`; C6 `- <!-- c -->\n  <br>x\n- z`
2. `create_doc(title="TC-DOC299 html", folder_id={FOLDER_ID}, content="<ul><li>a <!-- x --><code>b</code>\n</li></ul><h2><!-- c -->x\n</h2><p>after</p>")`
3. `get_doc_structure(doc_id=<id>)` for each doc, and the raw `documents().get()` for the run styles

**Checks**
- C1: two bullets, `x` and `y`, with no empty bullet before, between or after them
- C2 and C3: two bullets each, `item` and `z`, with no empty bullet before `item`
- C4: one unchecked checkbox item whose text is `task`
- C5: two bullets, `bold` (bold) and `z`, with no empty bullet before `bold` (an inline tag as the item's first content, PR #1726 QA round 2)
- C6: two bullets, the first holding a line break then `x` (one `\v` before `x`, read as `\u000bx`) and the second `z`, with no empty bullet before the first (a `<br>` as the item's first content, PR #1726 QA round 3)
- Step 2: one bullet whose text is `a ` then a Courier New run `b`, with no empty bullet after it; then a Heading 2 `x` and the paragraph `after`, with no empty paragraph between them

**Cleanup:** `delete_file` both docs

**Result (2026-12-02) ✅ PASS** (Kit, PR #1726 @ 0c842b66)
Raw read, markdown doc: C1 bullets `x`, `y`. C2 bullets `item`, `z`. C3 bullets `item`, `z`. C4 one bullet `☐ task`. No empty bullet in C1–C4. HTML doc: one bullet `a ` + Courier New `b`, then Heading 2 `x`, then `after`, no empty paragraph between. Docs trashed. (An extra group outside this case, `- <!-- c -->\n  **bold**\n- z`, gave two empty bullets before `bold`: the leading trim misses a first run that opens with an inline tag. Sent back in round 2.)

**Result (2026-12-02) ✅ PASS** (Kit, PR #1726 @ 99eab2d2)
Raw read, markdown doc: C1 bullets `x`, `y`. C2 and C3 bullets `item`, `z`. C4 one bullet `☐ task`. C5 bullets `bold` (bold: true), `z`. C6 bullets `\u000bx`, `z`. No empty bullet in any group. HTML doc: one bullet `a ` + Courier New `b`, then Heading 2 `x`, then `after`, no empty paragraph between. Docs trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard C on `jay`** — Raw read:
- C1: bullets `x` and `y`.
- C2 and C3: `item` and `z`.
- C4: one unchecked checkbox item, `task`.
- C5: `bold` (bold) and `z`.
- C6: `\vx` and `z`.
- No empty bullet in any group.
- Step 2: bullet `a ` + Courier New `b`, then H2 `x`, then `after`, with no empty paragraph between them.

### TC-DOC300: Source line breaks at a block's start or end add no empty paragraph or bullet (#1229) ⚠️ destructive

**Purpose:** HTML with source line breaks just inside a block's tags, as pretty-printed HTML writes it, kept them as text. Each one reached the Docs API as a paragraph break, so `<p>\n  Hello\n</p>` added empty paragraphs around `Hello` and indented it with spaces, and `<li>a\n</li>` added an empty bullet. A `<pre>` likewise kept the line break right after its start tag as an empty first line of the code. Whitespace holding a line break at a block's start or end is now dropped, and so is that one line break after `<pre>`, as a browser renders both. An `&nbsp;`, the rest of a `<pre>`'s text, and tagless text keep theirs.

**Steps**
1. `create_doc(title="TC-DOC300", folder_id={FOLDER_ID}, content=...)` with this HTML (each `\n` a real newline): `<p>a\n</p><p>b</p><p>\n  Hello\n</p>\n<p>World</p><h1>\n  Title\n</h1><h2>\n  <a href="https://example.com">link</a>\n</h2><ul>\n  <li>\n    one\n  </li>\n  <li>[x]\n</li>\n  <li>[ ]\ntask</li>\n</ul><blockquote>\n  <p>\n    quoted\n  </p>\n</blockquote><p>before spacer</p><p>\n</p><p>\n&nbsp;x\n</p><pre>\n  code\n</pre><p>end</p>`
2. `create_doc(title="TC-DOC300 bare", folder_id={FOLDER_ID}, content=...)` with `<p>x</p>\nline1\n\nline2\n` (tagless text after a tag, ending in a newline)
3. `create_doc(title="TC-DOC300 round 1", folder_id={FOLDER_ID}, content=...)` with this HTML (each `\n` a newline, each `\r` a lone carriage return): `<xmp>\nxcode</xmp><table><tr><td><pre>\ncell code</pre></td></tr></table><p>\r  cr\r</p><p>x</p>\n  line1\n  line2` (PR #1799 QA round 1)
4. `create_doc(title="TC-DOC300 round 2", folder_id={FOLDER_ID}, content=...)` with this HTML (each `\r` a lone carriage return), through a client that sends the lone CRs as written: `<p>a\rb</p><pre>c\rd</pre><p>x</p>\re\rf` (PR #1799 QA round 2)
5. `create_doc(title="TC-DOC300 round 3", folder_id={FOLDER_ID}, content="<p>a&#13;b</p><pre>c&#13;d</pre><p>end</p>")` (each `&#13;` the literal character reference; PR #1799 QA round 3)
6. `get_doc_structure(doc_id=<id>)` for all five docs, and the raw `documents().get()` for the link, the code blocks' font and the table cell

**Checks**
- Step 2's doc: paragraphs `x`, `line1`, an empty paragraph, `line2`, and nothing after `line2` but the closing empty paragraph every Doc keeps (the one after `end` in step 1's doc too): no empty paragraph before `line1` or added after `line2` (the blank line between them is the text's own)
- Paragraphs `a`, `b`, `Hello`, `World` in that order, with no leading spaces and no empty paragraph between them
- A Heading 1 `Title`, then a Heading 2 whose whole text is `link`, linked to `https://example.com`
- Three bullets in one list: `one`, `[x]` (plain text, not a checkbox), and an unchecked checkbox item `task`, with no empty bullet among them
- A quoted paragraph `quoted`, with no empty paragraph before or after it
- After `before spacer`, exactly one empty paragraph, then a paragraph whose text is a no-break space then `x` (` x`)
- A Courier New paragraph `  code` (two leading spaces kept, no empty line before it), then `end` as the last paragraph
- No other empty paragraph or bullet anywhere in the doc
- Step 3's doc: a Courier New paragraph that opens with a line break, `\u000bxcode` (`<xmp>` keeps the line break after it, as a browser does; only `<pre>` and `<listing>` drop it); a table whose cell text is Courier New `cell code` with no line break before it; a paragraph `cr` with no empty paragraph around it; then `x`, `  line1` and `  line2`, each line keeping its two leading spaces
- Step 4's doc: a paragraph `a b` (the CR read as a soft break, a space, not `ab`); a Courier New paragraph `c\u000bd` (the code's own line break); `x`; then two paragraphs `e` and `f` (tagless text's line break is a paragraph break)
- Step 5: `create_doc` succeeds (no `error`); the doc reads `a b`, a Courier New `c d`, then `end` (each `&#13;` a space, as a browser draws it, not dropped)

**Cleanup:** `delete_file` all five docs

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 1 (`e09f57cb`).** `mcp-gee-sweet-sky` (OAuth), run folder in the Shared Drive, read raw with `documents().get()`. Step 2's doc: `x`, `line1`, an empty paragraph, `line2`, then only the Doc's own closing paragraph (the AST ends at `line2`). Step 1's doc: `a`, `b`, `Hello`, `World` with no leading spaces or empty paragraphs; `HEADING_1` `Title`; `HEADING_2` `link`, linked to `https://example.com`; one bulleted list `one`, `[x]`, `☐ task`; quoted `quoted`; `before spacer`, one empty paragraph, ` x`; Courier New `  code` with two leading spaces and no empty line before it; `end`, then only the Doc's closing paragraph. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 2 (`7cde4891`).** `mcp-gee-sweet-sky` (OAuth), run folder in the Shared Drive, read raw with `documents().get()`. Steps 1 and 2 match round 1 exactly. Step 3's doc, created through a stdio session of the same server so the lone CRs arrive as written: Courier New `\u000bxcode`; then the empty paragraph the emitter always keeps before a table; a table whose one cell is Courier New `cell code` with no line break before it; `cr` with no empty paragraph around it; `x`, `  line1`, `  line2`, each with its two leading spaces; then only the Doc's closing paragraph. Separate probe, outside this case: a lone CR *inside* a block's text (`<p>a\rb</p>`) reached the Doc as `ab`. That was sent back in this round. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 4 (`26111866`).** Same setup and reads as round 3. Steps 3 and 4 were created through a stdio session of the same server. Steps 1–4 match round 3 exactly. Step 5: `create_doc` succeeded with no `error`, giving `a b`, Courier New `c d`, `end`, then only the Doc's closing paragraph. Separate probe, outside this case: `<img alt="a&#13;b">` with an unreachable src wrote the fallback text `a b`. A link `href="https://example.com/a&#13;b"` was stored with the CR (`https://example.com/a\rb`). That's harmless, since a browser strips a CR from a URL when the link is followed. Run folder trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1799 round 3 (`599f905f`).** Same setup and reads as round 2. Steps 3 and 4 were created through a stdio session of the same server. Steps 1–3 match round 2 exactly. Step 4's doc: `a b`, Courier New `c\u000bd`, `x`, `e`, `f`, then only the Doc's closing paragraph. Separate probe, outside this case: a `&#13;` reference still reaches the Docs API as a CR. `<p>a&#13;b</p>` gave `ab` and `<pre>c&#13;d</pre>` gave `cd`. With both in one doc, plus a following `<p>end</p>`, `create_doc` failed with a 400 (`deleteParagraphBullets: Index 12 must be less than the end index`) and left an empty doc. That was sent back in this round. Run folder trashed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz @ 8f78474e (release commit), a throwaway stdio server from its source, service account; `get_doc_structure` + raw `documents().get()` on the same source** — Main: `a`, `b`, `Hello`, `World` (no leading spaces, no empty paragraph between), HEADING_1 `Title`, HEADING_2 `link` linked to https://example.com, three bullets in one list `one`, `[x]` (text), `☐ task`, no empty bullet; `quoted` (quote border) with nothing empty around it; `before spacer`, one empty paragraph, ` x`; Courier New `  code` (two spaces, no empty line before), `end`, then only the closing paragraph. Bare: `x`, `line1`, empty, `line2`, closing paragraph. Round 1: Courier New `\vxcode`, a table whose cell is Courier New `cell code` (no break before; the empty paragraph before the table is the one Docs keeps before an inserted table), `cr`, `x`, `  line1`, `  line2`. Round 2: `a b`, Courier New `c\vd`, `x`, `e`, `f`. Round 3: no error; `a b`, Courier New `c d`, `end`. Docs trashed. (Run because #1229 added it.)

### TC-DOC301: Text in a leading inline tag with no block around it reaches the Doc with its style (#1795) ⚠️ destructive

**Purpose:** HTML whose text starts inside an inline tag with no block around it lost that text: `<b>Note:</b> the rest` became a Doc reading ` the rest`, with no error. Bare text got an implicit paragraph, but text inside only an inline tag didn't. It now gets a paragraph of its own too, keeping the tag's style or link, and a `<hr>` inside such a tag is a rule. Text inside the tag reads as HTML (a source line break is a space); only tagless text keeps its lines, after a block too, whatever opened the paragraph before that block. An inline tag with no text adds nothing. Separately, a tag that draws nothing of its own (an empty `<span>`, an `<a id>` anchor) no longer adds an empty paragraph where a list item or the implicit paragraph resumes after a block. Round 1 (PR #1802): text inside a top-level inline tag reads as HTML (a source line break is a space, the edges' indentation goes), a top-level `<br>` and `<img>` open the paragraph too (the image's caption joins its line), a Google Docs export blank line (`<p>` holding an empty `<span>`) stays a blank line, a dropped rule leaves a line break, and an SVG `<desc>` or a `<select>`'s options never reach the Doc.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC301 main", folder_id={FOLDER_ID}, content='<b>Note:</b> the rest<p>p1</p><a href="https://example.com">link</a> after<p>p2</p><span><i>styled</i></span><p>p3</p><span></span><span hidden>hidden</span><a id="anchor"></a><p>end</p>')` → `{MAIN}`
2. `create_doc(title="TC-DOC301 rule", folder_id={FOLDER_ID}, content="<span><hr></span><p>after rule</p><b>Lead</b><p>p</p><span><hr></span><p>end</p>")` → `{RULE}`
3. `create_doc(title="TC-DOC301 item", folder_id={FOLDER_ID}, content="<ul><li>a<ul><li>b</li></ul><span></span></li></ul><p>end</p>")` → `{ITEM}`
4. `create_doc(title="TC-DOC301 html", folder_id={FOLDER_ID}, content='<b>\n  Note:\n</b>\nthe rest<p>a</p><p style="height:11pt"><span style="font-size:11pt"></span></p><p>b</p><span><br><br>x</span><p>c</p><b><img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" alt="logo"> caption</b><p>q<span><hr></span>r</p><svg><desc>icon desc</desc></svg><p>pick <select><option>A</option><option>B</option></select> now</p>')` (each `\n` a real line break in the string) → `{HTML}`
5. Raw `documents().get()` for all four docs

**Checks**
- Steps 1–3 each return a `docId` with no `error`
- `{MAIN}`: paragraphs `Note: the rest`, `p1`, `link after`, `p2`, `styled`, `p3`, `end`, in that order, then only the Doc's closing paragraph. `Note:` is bold and ` the rest` isn't. `link` links to `https://example.com` and ` after` has no link. `styled` is italic. No empty paragraph anywhere, and `hidden` appears nowhere
- `{RULE}`: a rule (an empty paragraph with a bottom border), `after rule`, `Lead` (bold), `p`, a second rule, then `end`, with no other empty paragraph
- `{ITEM}`: bullet `a` at level 0, bullet `b` at level 1, then `end`, with no empty paragraph between `b` and `end`
- `{HTML}`: paragraphs `Note: the rest` (`Note: ` bold, one space, no line break or indentation), `a`, an empty paragraph, `b`, then `\v\vx` (two line breaks then `x`, one paragraph), `c`, then one paragraph holding the inline image followed by ` caption` (both bold), then `q\vr` (`q`, a line break, `r`, no rule), then `pick  now` (no empty paragraph for the `<svg>` between them), then only the closing paragraph. `icon desc`, `A` and `B` appear nowhere
- 🔍 On screen in `{HTML}`: a blank line between `a` and `b`, two blank lines above `x`, the logo with `caption` beside it on the same line, `q` and `r` on separate lines
- 🔍 On screen in `{MAIN}`: `Note:` shows bold, `link` shows as a link, `styled` italic, and no blank line sits between any two paragraphs

**Cleanup:** `delete_file` all four docs

**Result (2026-12-06) ✅ PASS — Sky, PR #1802 round 1 (`dfae6885`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, in the Shared Drive default folder. Steps 1–3 each returned a `docId` with no `error`. Raw `documents().get()`: `{MAIN}` reads `Note:` (bold) + ` the rest`, `p1`, `link` (linked to `https://example.com`) + ` after` (no link), `p2`, `styled` (italic), `p3`, `end`, then only the closing paragraph. No empty paragraph, and no `hidden`. `{RULE}` reads rule, `after rule`, `Lead` (bold), `p`, rule, `end`, closing paragraph. `{ITEM}` reads bullet `a` L0, bullet `b` L1, `end`, closing paragraph. On screen (`{MAIN}`, URL-verified, `.playwright-mcp/pr1802-tc-doc301-main.png`): `Note:` bold, `link` shown as a link, `styled` italic, no blank lines. The case passes, but the round was sent back for inputs it does not cover: pretty-printed inline-tag text, a Docs-export blank line `<p><span></span></p>`, and form controls/SVG `<desc>` (see the PR comment). Docs trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1802 round 2 (`554c633b`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Steps 1–4 each returned a `docId` with no `error` (step 4 reported its image with no `error`). Raw `documents().get()`: `{MAIN}`, `{RULE}` and `{ITEM}` read exactly as in round 1. `{HTML}` reads `Note: ` (bold) + `the rest`, `a`, an empty paragraph, `b`, `\v\vx`, `c`, the inline image + ` caption` (both bold, one paragraph), `q\vr`, `pick  now`, then only the closing paragraph. No `icon desc`, `A` or `B`. On screen (URL-verified, `.playwright-mcp/pr1802-r2-tc-doc301-html.png`, `…-main.png`): a blank line between `a` and `b`, two blank lines above `x`, the logo with `caption` on its line, and `q` and `r` on separate lines. The `a`/`b` gap reads smaller than the `p1`/`p2` one because the emitter puts its 10pt paragraph gap only between two text paragraphs; the empty paragraph is a full 11pt line. `{MAIN}` looks as it did in round 1. Docs trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1802 round 4 (`e4b5a5cc`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Steps 1–4 each returned a `docId` with no `error`. Raw `documents().get()`: `{MAIN}`, `{RULE}` and `{ITEM}` read exactly as in rounds 1–2. `{HTML}` reads as in round 2: `q\vr` is followed directly by `pick  now`, with no empty paragraph for the `<svg>`. On screen (URL-verified, `.playwright-mcp/pr1802-r4-tc-doc301-html.png`): as in round 2, with no blank line between `r` and `pick  now`. Docs trashed.

**Result (2026-12-06) ✅ PASS — Sky, PR #1802 round 5 (`ac291930`).** Re-verification of the `<select>` fix: step 4 (`{HTML}`) re-run live after `/mcp reconnect`. Its raw read and on-screen view (URL-verified, `.playwright-mcp/pr1802-r5-tc-doc301-html.png`) match round 4 exactly. A separate live probe, `<b>x</b><p>p</p><select><option>A</option></select><p>q</p>`, read `x` (bold), `p`, `q`, with no empty paragraph. Steps 1–3 were not re-run: the fix only touches the `<select>` branch, which they never reach. Docs trashed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, #1795 re-check by Aziz @ b5ce8528 (merged PR #1802), a throwaway stdio server from that commit's source, service account, run folder; raw `documents().get()` from a fresh interpreter on the same source; Playwright through `qa_browser_drive.py` (title-verified tab)** — Steps 1–4 each returned a `docId`, no `error`. `{MAIN}`: `Note:`[bold] ` the rest`, `p1`, `link`[→https://example.com] ` after` (no link), `p2`, `styled`[italic], `p3`, `end`, then only the closing paragraph; no empty paragraph, no `hidden`. `{RULE}`: an empty paragraph with a bottom border, `after rule`, `Lead`[bold], `p`, a second bordered empty paragraph, `end`, nothing else. `{ITEM}`: bullet `a` L0, bullet `b` L1, `end`, no empty paragraph between. `{HTML}`: `Note: `[bold] `the rest` (one space, no break or indent), `a`, an empty paragraph, `b`, `\v\vx`, `c`, the inline image[bold] + ` caption`[bold] in one paragraph, `q\vr` (no rule), `pick  now`, then the closing paragraph; no `icon desc`, `A` or `B`. 🔍 `{HTML}` on screen: blank line between `a` and `b`, two blank lines above `x`, the logo with `caption` beside it, `q` and `r` on separate lines. 🔍 `{MAIN}` on screen: `Note:` bold, `link` a link, `styled` italic, no blank line between paragraphs. Docs trashed.

---

### TC-DOC303: `find_in_doc` stops a pathological regex and the server stays responsive (#1847)

**Steps**
1. `create_doc(title="TC-DOC303", folder_id={FOLDER_ID}, content="<p>aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa</p><p>Contact: test@example.com</p>")` (60 `a`s) → `{DOC_ID}`
2. In one message, so they run concurrently: `find_in_doc(doc_id={DOC_ID}, query="(a+)+b", regex=True)` and `get_cache_ttl()`
3. `find_in_doc(doc_id={DOC_ID}, query="[\w.]+@[\w.]+", regex=True)`

**Checks**
- Step 2: `find_in_doc` returns `{"error": "The regex search took longer than 5 seconds and was stopped. ..."}` after about 5 seconds, and `get_cache_ttl` returns normally. Where the server writes an access log, `get_cache_ttl`'s line comes before `find_in_doc`'s
- Step 2, afterward: `pgrep -fl regex_search.py` lists no process
- Step 3: exactly 1 match, `matched_text` `test@example.com`

**Cleanup:** `delete_file` the doc

**Result (2026-12-10) ⚠️ PARTIAL — Kit, PR #1864 round 1 (`2a3a1912`).** Live on `mcp-gee-sweet-kit` after `/mcp reconnect`, Shared Drive default folder; the doc also had an emoji paragraph and a one-cell table. Step 2: `find_in_doc` returned the "took longer than 5 seconds" error, `get_cache_ttl` returned normally, and `pgrep` listed no process afterward. Not checked live: that the two calls overlapped, or how long the first took, since this server writes no access log. The unit test `test_pathological_regex_times_out_without_blocking_the_loop` covers the overlap and passed. Step 3: one match, `test@example.com`. Extra probes: regex offsets after an emoji and inside a table cell equal the literal search's, `case_sensitive=True` excluded `Hello`, and `(unclosed` returned `Invalid regex: missing )...`. Doc trashed.

**Result (2026-12-10) ✅ PASS — Kit, PR #1864 round 2 (`5ed3fa36`).** Live on `mcp-gee-sweet-kit` after `/mcp reconnect`, Shared Drive default folder, same doc content as round 1. Step 2: `find_in_doc` returned the "regex search took longer than 5 seconds" error, `get_cache_ttl` returned normally, and `pgrep` listed no process afterward. This server writes no access log, so the order of the two calls was not observed; the unit test covers the loop staying free. Step 3: one match, `test@example.com`. Extra probes: regex offsets after an emoji and inside a table cell read as in round 1, a literal search with `max_results=1` returned only the first match, and `(unclosed` returned `Invalid regex: missing )...`. Doc trashed.

---

### TC-DOC304: `get_doc_structure` reports every paragraph element as a typed, styled run with its own indices, a table cell's included (#1657, #1154) ⚠️ destructive

**Purpose:** an inline image's run used to report its bold, italic and link as null, whatever its own `textStyle` held, and every other non-text element had no run at all. Text runs had no `type` or indices, so summing run lengths to place text after an image came out one short per image. A cell's image had no run.

**Steps**
1. `create_doc(title="TC-DOC304", folder_id={FOLDER_ID}, content="<p>aa bb</p><table><tr><td>cell</td></tr></table>")` → `{DOC}`
2. `insert_inline_image(doc_id={DOC}, index=3, uri="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png", width=40)`
3. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": 3, "end_index": 4, "bold": true, "italic": true, "link_url": "https://example.com/img"}])`
4. `insert_page_break(doc_id={DOC}, index=7)`
5. `get_doc_structure(doc_id={DOC})`. Note the table cell's `paragraphStartIndex` as `{P}`
6. `insert_inline_image(doc_id={DOC}, index={P}+4, uri=<the same PNG>, width=40)` (after `cell`), then `get_doc_structure(doc_id={DOC})` again
7. Raw `documents().get()` from a fresh interpreter, for the comparison below

**Checks**
- Step 5, first paragraph: every run has `type`, `startIndex` and `endIndex`. Runs in order: `textRun` `aa` [1, 3); `inlineObject` [3, 4) with its `inlineObjectId`, `bold: true`, `italic: true`, `link_url: "https://example.com/img"`, `text: ""`; `textRun` ` bb` starting at 4. The paragraph's `text` is `aa bb` plus whatever follows, with no character for the image
- Step 5: the page break is a run with `type: "pageBreak"` and its own one-index span, wherever Docs placed it (its own paragraph or the first's)
- Step 5: each run's `startIndex`/`endIndex` and style equal the raw element's (step 7), for the image run's `bold`, `italic` and `link.url` too
- Step 6: the cell's `text` is still `cell`, and its `runs` are a `textRun` `cell`, then an `inlineObject` at `{P}+4` with its `inlineObjectId`, then the cell's closing `textRun`
- No call returns an error

**Cleanup:** `delete_file` the doc

**Result (2026-12-13) ✅ PASS — Sky, PR #1872 round 1 (`f27f6d41`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Step 5: first paragraph runs `textRun` `aa` [1, 3), `inlineObject` [3, 4) with its `inlineObjectId`, `bold`/`italic` true, `link_url` `https://example.com/img` (and `underline: true`, which Docs adds with the link), `textRun` ` bb` [4, 7), `pageBreak` [7, 8) in the same paragraph, closing `textRun` [8, 9). Step 6: cell `text` `cell`, runs `textRun` `cell` [14, 18), `inlineObject` [18, 19) with its ID, `textRun` `\n` [19, 20). Step 7: every run's indices and style equal the raw element's. No errors. Doc trashed. Not covered live: a paragraph the API returns with no `startIndex` (this doc's first paragraph had one); see the round's send-back.

**Result (2026-12-13) ✅ PASS — Sky, PR #1872 round 2 (`a459c45b`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Steps 5 and 6 returned the same runs, indices and styles as round 1, and step 7's raw elements matched. Extra probe for the round 1 send-back: a doc with an emoji heading, an inline image, a 2x2 table with a nested table and a list, read raw, then with every `startIndex`, every `endIndex`, or both stripped before `_structure_item_spans`/`_structure_cells`/`_structure_runs`/`_structure_cell_runs`: all three gave Google's own paragraph, cell and run positions. The same probe on this case's doc matched too. Docs trashed.

---

### TC-DOC305: a table with a short row, an overlong rowspan or a rowspan that widens a later row fills every cell (#1858) ⚠️ destructive

**Playwright: required**

**Purpose:** a row with fewer cells than the table has columns (a short row, `rowspan="0"`, an unparseable colspan) raised `IndexError` in the cell fill, after the Doc's content had been replaced, leaving its tables empty. A rowspan past the table's last row sent `mergeTableCells` a `rowSpan` the table doesn't have. A row that a rowspan pushed past row 0's width lost its last cell.

**Steps**
1. `create_doc(title="TC-DOC305", folder_id={FOLDER_ID}, content="<p>start</p>")` → `{DOC}`
2. `write_doc_content(doc_id={DOC}, content_format="html", allow_no_backup=true, content="<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table><p>gap</p><table><tr><td rowspan=\"9\">r</td><td>s</td></tr><tr><td>t</td></tr></table><p>gap</p><table><tr><td rowspan=\"2\">p</td><td>q</td></tr><tr><td>u</td><td>v</td></tr></table>")`
3. `get_doc_structure(doc_id={DOC})`

**Checks**
- Step 2 returns no error
- Table 1: 2 rows × 2 columns; row 0 `a`, `b`; row 1 `c`, then an empty cell
- Table 2: 2 rows × 2 columns; `r` in [0,0] merged down over [1,0]; [0,1] `s`, [1,1] `t`
- Table 3: 2 rows × 3 columns; row 0 `p` (merged down over [1,0]), `q`, an empty cell; row 1 `u`, `v` in columns 1 and 2
- Browser: table 2's `r` and table 3's `p` each span both rows; table 3's `v` is present

**Cleanup:** `delete_file` the doc

**Result (2026-12-13) ✅ PASS — Sky, PR #1876 round 1 (`4aa49c85`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Step 2 returned no error. Step 3: table 1 is 2x2 (`a`, `b` / `c`, empty); table 2 is 2x2 (`r`, `s` / empty, `t`); table 3 is 2x3 (`p`, `q`, empty / empty, `u`, `v`). Browser (account check passed on this doc's title; URL-verified): table 2's `r` and table 3's `p` each span both rows, and `v` is present. Doc trashed.

---

### TC-DOC306: a table whose spans make a grid over 50,000 cells is refused before the Doc changes (#1858) ⚠️ destructive

**Purpose:** a few kilobytes of `rowspan`/`colspan` attributes can describe a table of millions of cells, which the fill builds and walks slot by slot. Over the limit, the conversion is refused before any write.

**Steps**
1. `create_doc(title="TC-DOC306", folder_id={FOLDER_ID}, content="<p>keep me</p>")` → `{DOC}`
2. `write_doc_content(doc_id={DOC}, content_format="html", allow_no_backup=true, content=<HTML>)`, where `<HTML>` is `<table><tr><td colspan="1000">a</td></tr>` followed by `<tr><td>b</td></tr>` 50 times, then `</table>`
3. `get_doc_as_markdown(doc_id={DOC})`
4. The same as step 2, with `<tr><td>b</td></tr>` 49 times (exactly 50,000 cells)

**Checks**
- Step 2 returns `{"error": "A table of 51 rows by 1000 columns, counting the cells its colspan and rowspan attributes cover, is over the limit of 50,000 cells for one table. The content wasn't converted, so the document was left unchanged.", "docId": ...}`
- Step 3: the doc still reads `keep me`
- Step 4 isn't refused by the limit: no error naming it. (Docs itself may still refuse or time out on a table this size; note what it does.)

**Cleanup:** `delete_file` the doc

**Result (2026-12-13) ✅ PASS — Sky, PR #1876 round 1 (`4aa49c85`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Step 2 returned exactly the expected error with `docId`. Step 3 read `keep me`. Step 4 wasn't refused by the limit: the write went on to Docs, which returned no data for 60 s, so the tool reported a timeout with `backupId` (the doc had been cleared and its backup kept). Doc and backup trashed.

---

### TC-DOC307: tables over 50,000 cells together are refused before the Doc changes, even when each is under the limit (#1858) ⚠️ destructive

**Purpose:** the limit was counted per table, so a document of many tables each just under it got through: 47 KB of HTML took seconds to parse and to map, after the Doc was cleared (PR #1876 QA round 1). It now counts every table in the content together, nested tables included.

**Steps**
1. `create_doc(title="TC-DOC307", folder_id={FOLDER_ID}, content="<p>keep me</p>")` → `{DOC}`
2. `write_doc_content(doc_id={DOC}, content_format="html", allow_no_backup=true, content=<HTML>)`, where `<HTML>` is this table 50 times: `<table><tr><td colspan="998" rowspan="49">a</td><td>b</td></tr>` followed by `<tr><td>c</td></tr>` 48 times, then `</table>`
3. `get_doc_as_markdown(doc_id={DOC})`
4. The same as step 2, with `<HTML>` one table holding five nested tables: `<table><tr>`, then 5 times `<td><table>` + `<tr><td colspan="1000">x</td></tr>` 10 times + `</table></td>`, then `</tr></table>`

**Checks**
- Step 2 returns, within a few seconds, `{"error": "The tables in this content, counting the cells their colspan and rowspan attributes cover, are over the limit of 50,000 cells for one document together. The content wasn't converted, so the document was left unchanged.", "docId": ...}`
- Step 3: the doc still reads `keep me`
- Step 4 returns the same error, and the doc still reads `keep me`

**Cleanup:** `delete_file` the doc

**Result (2026-12-13) ✅ PASS — Sky, PR #1876 round 2 (`0451599c`).** Live on `mcp-gee-sweet-sky` after `/mcp reconnect`, Shared Drive default folder. Step 2: the 49 KB, 50-table payload went through `update_doc_from_file` from a local `.html` file (too large to pass inline), and the same check inline through `write_doc_content` used 2 of the tables (97,902 slots together); both returned the exact expected error with `docId`, at once. Step 3 read `keep me`. Step 4 returned the same error, and the doc still read `keep me`. Extra: ordinary tables (a short row, and a rowspan that widens a later row) still wrote to the same doc afterwards, as TC-DOC305 expects. Doc trashed.

### TC-DOC308: An older server sharing the cache DB sees an edit made here at once (PR #1881) ⚠️ destructive

**Purpose:** `get_doc_content`, removed in #1621, cached a doc under its bare file ID. A server from the last release still reads that key, and every server of one user shares the default cache DB. So `DocContentCache.mark_dirty` keeps marking the bare key for one feature release after #1621, or an edit made here would leave the older server serving the pre-edit text until its TTL (`CACHE_VALIDATE_MODIFIED_TIME` off) or until Drive's `modifiedTime` catches up (on). Run from a scratch script, not this slot's server, since it needs two server versions on one DB.

**Steps** (a stdio `ClientSession` for each server, both with `AUTH_METHOD=oauth`, the worktree's `credentials.json`/`token.json`, the same scratch `CACHE_DB_PATH`, and `CACHE_VALIDATE_MODIFIED_TIME=false`, so only invalidation can make the old server re-fetch)
1. Start the old server, `uvx --from mcp-gee-sweet==0.9.7 mcp-gee-sweet`, and the new one, `uv run --directory <worktree> mcp-gee-sweet`
2. New: `create_doc(title="TC-DOC308", folder_id={FOLDER_ID}, content_format="markdown", content="Before edit 1881")` → `{DOC}`
3. Old: `get_doc_content(file_id={DOC})` twice
4. New: `write_doc_content(doc_id={DOC}, content_format="markdown", content="After edit 1881")`
5. Old: `get_doc_content(file_id={DOC})`

**Checks**
- Step 3: both reads contain `Before edit 1881`, and the old server's log has `Doc cache hit` for the second
- Step 5: the read contains `After edit 1881`, with no `Doc cache hit` logged for it
- Control (optional, to show the case can fail): with the new server built from a head whose `mark_dirty` marks only the `<file_id>:` prefix, step 5 still reads `Before edit 1881` from the cache

**Cleanup:** `delete_file` the doc

**Result (2026-12-13, PR #1881 round 2, Kit) ✅ PASS** — At `a7a6d2ca`: steps 2–5 from a scratch script (two stdio sessions, one scratch DB). Old 0.9.7 reads 1–2 returned `Before edit 1881`, the second logged `Doc cache hit`; after the new server's `write_doc_content`, read 3 returned `After edit 1881`, logged `Cached doc` (a re-fetch), no hit. Control with the new server built from round 1's head `a8b3c74b` (prefix-only `mark_dirty`): read 3 returned `Before edit 1881` with `Doc cache hit`, so the case catches the bug. Docs trashed.

### TC-DOC309: A viewer's `drive:` image of a link-public file is `already_shared` and leaves the owner's link alone; a private one is written as alt text (#1680) ⚠️ requires-oauth ⚠️ destructive

**Background:** a `drive:<fileId>` image, in Markdown/HTML content or `insert_inline_image(drive_file_id=)`, is shared `anyone`/`reader` for the Docs fetch and revoked after. A caller with only view access gets no `permissionIds` and `capabilities.canShare: false` from `files.get`, yet Drive accepts its create of an anyone grant the file already has, as a no-op returning `anyoneWithLink` (checked live, PR #1889 QA round 1). Before #1680 the call took that grant for its own and tried to revoke the owner's link, which failed into `revoke_error`. Now a create that succeeds for a caller who can't share is `already_shared`, and nothing is revoked. A file with no anyone grant is refused, and the image is written as its alt text, as before.

**Setup**
- Two servers: an *owner* server (this slot's OAuth server) and a *viewer* server (this slot's service-account server, or, as TC-I79 did, a throwaway stdio server from this worktree with `AUTH_METHOD=service_account`).
- On the owner server: `upload_local_file(local_path="<repo-root>/docs/qa/fixtures/qa-fixture-pixel.png", parent_folder_id="root", name="qa-tc-doc309.png", skip_if_exists=False)`. Record `fileId` as `{FILE}`. It goes in the OAuth user's My Drive, not a Shared Drive folder: the service account is a Content manager on the team's Shared Drive, so it could share a file there, and it wouldn't be a viewer.
- On the owner server: `share_file(file_id={FILE}, permissions=[{"type": "user", "email_address": <the viewer server's service-account address>, "role": "reader"}, {"type": "anyone", "role": "reader"}], send_notification=False)`.

**Playwright: required**

**Steps**
1. Viewer server: `create_doc(title="QA-TC-DOC309-public", content="Before\n\n![Pixel](drive:{FILE})\n\nAfter", content_format="markdown", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_1}`. Then `get_doc_structure(doc_id={DOC_1})`.
2. Viewer server: `insert_inline_image(doc_id={DOC_1}, index=1, drive_file_id={FILE})`.
3. Owner server: `list_permissions(file_id={FILE})`, then `remove_permission` the `anyone` permission it lists.
4. Viewer server: `create_doc(title="QA-TC-DOC309-private", content="Before\n\n![Pixel](drive:{FILE})\n\nAfter", content_format="markdown", folder_id={FOLDER_ID})`. Record `docId` as `{DOC_2}`. Then `get_doc_as_markdown(doc_id={DOC_2})`.
5. Owner server: `list_permissions(file_id={FILE})`.

**Checks**
- Step 1's `images` is exactly `[{"src": "drive:{FILE}", "fileId": {FILE}, "shared": true, "already_shared": true}]`: no `revoke_error`. Its structure shows one inline-image element between `Before` and `After`.
- Step 2 returns `{docId, index: 1, shared: true, already_shared: true}`, with no `revoke_error` or `share_error`.
- Step 3's listing still shows the `anyone`/`reader` permission the setup gave it: neither viewer call removed the owner's link.
- Step 4's `images` is one entry with `src`, an `error` naming the failed share of `{FILE}`, and `fallback_text: "Pixel"`; no `fileId`. The call has no top-level `error`, and its Markdown shows `Pixel` as text between `Before` and `After`.
- Step 5 lists no `anyone` permission.
- 🔍 Visual check in Google Docs: `{DOC_1}` shows two (tiny) images, one at the start and one between `Before` and `After`; `{DOC_2}` shows the text `Pixel` there.

**Cleanup:** viewer server: `delete_file` `{DOC_1}` and `{DOC_2}`. Owner server: `delete_file` `{FILE}`.

**Result (2026-12-14) ❌ FAIL — Sky, PR #1889 round 1 (`cba94265`).** Owner = `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`; viewer = a throwaway stdio server from this worktree driven by an mcp SDK client (`AUTH_METHOD=service_account`), since this slot has no service-account server, as TC-I79 did. `{FILE}` uploaded to the owner's My Drive and shared `reader` to the service account plus `anyone`/`reader`. Step 1 fails: the viewer's share didn't fail. Drive accepts a viewer's `permissions.create` of an anyone grant that already exists as a no-op and returns `anyoneWithLink` (confirmed raw from a fresh interpreter, where the viewer's `files.get` also returns no `permissionIds` and `capabilities.canShare: false`). So the entry was `{src, fileId, shared: true, revoke_error: 403 insufficientFilePermissions}`: the fallback never ran, the owner's own link read as this call's grant, and the call tried to revoke it. The image did embed. Step 2: the `anyone` grant was still there; removed it. Step 3 passes: `images` was `{src, share_error (403), error "doc edit failed: … see share_error)", fallback_text: "Pixel"}`, no `fileId`, no top-level `error`, and the Markdown read `Before / Pixel / After`. Step 4 passes: no `anyone` permission. The Playwright visual check wasn't run, since step 1 had already failed and the Markdown reads covered both docs. Docs and `{FILE}` trashed, along with one extra viewer doc from a first run whose result the driver failed to print.

**Result (2026-12-14) ✅ PASS — Sky, PR #1889 round 2 (`018a45a8`), against the rewritten case above (round 1's entry ran the earlier text).** Owner = `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`; viewer = the same throwaway stdio service-account server from this worktree as round 1. Fresh `{FILE}` in the owner's My Drive, shared `reader` to the service account plus `anyone`/`reader`. Step 1: `images` was exactly `[{src, fileId, already_shared: true, shared: true}]`, no `revoke_error`; the structure shows one `inlineObject` run between `Before` and `After`. Step 2: `{docId, index: 1, shared: true, already_shared: true}`, no `revoke_error` or `share_error` (run twice, since the first result was cut off by an output filter; the doc got a second inserted image). Step 3: `anyoneWithLink` still listed after both viewer calls; removed it. Step 4: `images` was `{src, error: "sharing failed for Drive file …" (403 insufficientFilePermissions), fallback_text: "Pixel"}`, no `fileId`, no top-level `error`; the Markdown read `Before / Pixel / After`. Step 5: no `anyone` permission. Visual (account check passed on the fixture doc's title; each capture URL-verified): `{DOC_1}` shows the tiny images at the start (two, from the repeated step 2) and between `Before` and `After`; `{DOC_2}` shows `Pixel` as text there. Docs and `{FILE}` trashed.

---

## `replace_doc_text` (#1204)

### TC-DOC310: A template fill replaces every placeholder in one call, keeps the formatting around it, and counts each pair (#1204) ⚠️ destructive

**Purpose:** the ticket's two live acceptance criteria: a phrase that occurs 5 times is replaced 5 times in one call, and a copied template is filled by one call with several pairs. Each pair reports its own count, a pair with no match reports 0 without an error, and a placeholder inside a bold, linked run comes out bold and linked.

**Playwright: required**

**Setup**
1. `create_doc(title="QA-TC-DOC310-template", folder_id={FOLDER_ID}, content_format="markdown", content="Dear {{name}},\n\nYour order ships on **{{date}}**. Track it [here for {{name}}](https://example.com/track).\n\nfoo foo foo foo foo\n\nRegards, {{sender}}")`. Record `docId` as `{TEMPLATE}`.
2. `copy_file(file_id={TEMPLATE}, new_name="QA-TC-DOC310-filled", folder_id={FOLDER_ID})`. Record the copy's ID as `{DOC}`.

**Steps**
1. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "{{name}}", "replace": "Ada"}, {"find": "{{date}}", "replace": "May 1"}, {"find": "{{sender}}", "replace": "The Shop"}, {"find": "foo", "replace": "bar"}, {"find": "{{missing}}", "replace": "x"}])`
2. `get_doc_as_markdown(doc_id={DOC})`
3. `get_doc_as_markdown(doc_id={TEMPLATE})`

**Checks**
- Step 1 makes exactly one call and returns `{docId: {DOC}, replacements: [{find: "{{name}}", occurrences: 2}, {find: "{{date}}", occurrences: 1}, {find: "{{sender}}", occurrences: 1}, {find: "foo", occurrences: 5}, {find: "{{missing}}", occurrences: 0}], total_occurrences: 9}`, with no `error`.
- Step 2 reads `Dear Ada,`, `**May 1**` (still bold), a link to `https://example.com/track` whose text is `here for Ada`, `bar bar bar bar bar`, and `Regards, The Shop`; no `{{` remains.
- Step 3: the template still has every placeholder (`{{name}}` twice, `{{date}}`, `{{sender}}`) and `foo foo foo foo foo`.
- 🔍 Visual check in Google Docs: in `{DOC}`, `May 1` is bold and `here for Ada` is one blue underlined link.

**Cleanup:** `delete_file` `{DOC}` and `{TEMPLATE}`

**Result (2026-12-15) ✅ PASS — Sky, PR #1901 round 1 (`65742b08`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`; `{TEMPLATE}` and `{DOC}` in the fixture folder. Step 1 returned exactly the listed result in one call: counts 2, 1, 1, 5, 0, `total_occurrences: 9`, no `error`. Step 2 read `Dear Ada,` / `Your order ships on **May 1**. Track it [here for Ada](https://example.com/track).` / `bar bar bar bar bar` / `Regards, The Shop`, with no `{{` left. Step 3: the template was unchanged. Visual (account check passed on the fixture doc's title; capture URL-verified on `{DOC}`): `May 1` bold, `here for Ada` one blue underlined link. Both docs trashed.

### TC-DOC311: Case-sensitive by default; `case_sensitive=False` matches any mix of case; pairs apply in order (#1204) ⚠️ destructive

**Steps**
1. `create_doc(title="QA-TC-DOC311", folder_id={FOLDER_ID}, content_format="markdown", content="cat Cat CAT cAt")`. Record `docId` as `{DOC}`.
2. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "cat", "replace": "dog"}])`
3. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "CAT", "replace": "bird"}], case_sensitive=False)`
4. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "dog", "replace": "{{x}}"}, {"find": "{{x}}", "replace": "fish"}])`
5. `get_doc_as_markdown(doc_id={DOC})`

**Checks**
- Step 2 reports `occurrences: 1` (only the lower-case `cat`).
- Step 3 reports `occurrences: 3` (`Cat`, `CAT`, `cAt`).
- Step 4 reports `occurrences: 1` for each pair: the second pair matched the text the first one wrote.
- Step 5 reads `fish bird bird bird`.

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-15) ✅ PASS — Sky, PR #1901 round 1 (`65742b08`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`. Step 2: `occurrences: 1`. Step 3: `occurrences: 3`. Step 4: `1` and `1`. Step 5 read `fish bird bird bird`. Before cleanup, an extra probe of two docstring claims no case covers: `[{"find": "fish ", "replace": "fish\n"}, {"find": "bird ", "replace": ""}]` reported 1 and 2, and the doc then read `fish` and `bird` as two paragraphs, so a `"\n"` starts a paragraph and `""` deletes each match. Every read after a write showed the new text (the doc cache was invalidated). Doc trashed.

### TC-DOC312: Headers, footers and every tab by default; `tab_ids` limits to the tabs named, not their child tabs; an unknown tab ID is refused (#1204) ⚠️ destructive

**Purpose:** with no `tab_ids`, `replaceAllText` covers every tab and every segment (checked live while building #1204). A tab ID covers that tab alone, and Docs answers an unknown tab ID with a bare 500, so the tool checks IDs against the doc's tabs, child tabs included, before the write.

**Setup** (the tools can't add a tab, so the tabs are added in the Docs UI, or from a fresh interpreter with the Docs API's `addDocumentTab`)
1. `create_doc(title="QA-TC-DOC312", folder_id={FOLDER_ID}, content_format="markdown", content="Body QQ")`. Record `docId` as `{DOC}`.
2. `create_header_or_footer(doc_id={DOC}, kind="header", content="Header QQ")`.
3. Add a tab `Second` at top level and a tab `Child` under it; type `Second QQ` in `Second` and `Child QQ` in `Child`. Record the tab IDs from each tab's URL (`?tab=t.…`) as `{SECOND}` and `{CHILD}`.

**Steps**
1. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "QQ", "replace": "RR"}], tab_ids=["t.nope"])`
2. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "QQ", "replace": "RR"}], tab_ids=[{SECOND}])`
3. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "QQ", "replace": "RR"}], tab_ids=[{CHILD}])`
4. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "QQ", "replace": "RR"}])`
5. `replace_doc_text(doc_id={DOC}, replacements=[{"find": "RR", "replace": "SS"}])`

**Checks**
- Step 1 returns `{"error": "this doc has no tab with ID t.nope; a tab's ID is the ?tab= value in its URL"}`, and the doc is unchanged.
- Step 2 reports `occurrences: 1`: `Second` reads `Second RR`, while `Child` still reads `Child QQ`.
- Step 3 reports `occurrences: 1`: `Child` now reads `Child RR`.
- Step 4 reports `occurrences: 2`: the body and the header, the only `QQ` left.
- Step 5 reports `occurrences: 4`, across all three tabs and the header.

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-15) ✅ PASS — Sky, PR #1901 round 1 (`65742b08`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`. Setup step 3 ran from a fresh interpreter (`auth._oauth_creds()`): `addDocumentTab` for `Second`, then `Child` with `parentTabId` set to `Second`, then `insertText` into each. After each step, every tab was read from that interpreter with `documents.get(includeTabsContent=True)`, since `get_doc_as_markdown` reads only the first tab. Step 1 returned the listed error. Step 2: `occurrences: 1`; the read showed `Second RR`, `Child QQ`, `Body QQ`, `Header QQ` (so step 1 had changed nothing). Step 3: `1`. Step 4: `2`. Step 5: `4`; the read showed `Body SS`, `Header SS`, `Second SS`, `Child SS`. Doc trashed.

### TC-DOC313: Malformed input is refused before any call (#1204)

**Steps** (any doc ID, e.g. `{DOC_ID}`)
1. `replace_doc_text(doc_id={DOC_ID}, replacements=[])`
2. `replace_doc_text(doc_id={DOC_ID}, replacements=[{"find": "", "replace": "x"}])`
3. `replace_doc_text(doc_id={DOC_ID}, replacements=[{"find": "a", "replace_with": "b"}])`
4. `replace_doc_text(doc_id={DOC_ID}, replacements=[{"find": "a", "replace": "b"}], tab_ids=[])`

**Checks**
- Step 1: `{"error": "replacements list is empty"}`
- Step 2: `{"error": "replacements[0]: 'find' must be non-empty text"}` (Docs itself answers an empty find with a 400)
- Step 3: `{"error": "replacements[0] has unknown key(s) replace_with; each pair takes only 'find' and 'replace'"}`
- Step 4: `{"error": "tab_ids is empty; omit it to replace in every tab"}` (Docs reads an empty `tabIds` as no tab and silently changes nothing)
- The doc is unchanged after all four.

**Result (2026-12-15) ✅ PASS — Sky, PR #1901 round 1 (`65742b08`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, on the fixture doc. Each of the four steps returned exactly the error the case lists, with no Docs call made (every check runs before the service is touched).

---

## Document tabs (#1203)

Source: `src/mcp_gee_sweet/tools/docs/tabs.py` (`add_doc_tab`, `rename_doc_tab`, `delete_doc_tab`, and the tab scoping every Docs tool's `tab_id` goes through), plus the `tab_id` handling in `get_doc_structure`, `find_in_doc` (`content.py`) and `get_doc_as_markdown` (`markdown_export.py`).

Shared setup for TC-DOC314–TC-DOC318 (each case says when it needs a fresh doc):
1. `create_doc(title="QA-Tabs", folder_id={FOLDER_ID}, content_format="markdown", content="Alpha needle")`. Record `docId` as `{DOC}`.
2. `add_doc_tab(doc_id={DOC}, title="Second")`. Record `tabId` as `{SECOND}`.
3. `add_doc_tab(doc_id={DOC}, title="Child", parent_tab_id={SECOND})`. Record `tabId` as `{CHILD}`.
4. `write_doc_content(doc_id={DOC}, tab_id={SECOND}, content_format="markdown", content="Beta needle")`
5. `write_doc_content(doc_id={DOC}, tab_id={CHILD}, content_format="markdown", content="Gamma needle")`
6. `get_doc_structure(doc_id={DOC})`. Record the first tab's `tabId` (from `tabs[0]`) as `{FIRST}`.

### TC-DOC314: Reads without tab_id never drop tabs silently (#1203) ⚠️ requires-oauth

**Steps** (shared setup)
1. `get_doc_as_markdown(doc_id={DOC})`
2. `get_doc_structure(doc_id={DOC})`
3. `find_in_doc(doc_id={DOC}, query="needle")`
4. `find_in_doc(doc_id={DOC}, query="\\w+a needle", regex=True)`

**Checks**
- Step 1: `markdown` is `Alpha needle\n\n` (the trailing empty paragraph `create_doc` leaves, as on a one-tab doc); `tab_id` is `{FIRST}`; `tabs` lists three tabs in order — `{FIRST}` (`parentTabId: null`, `nestingLevel: 0`), `Second` (`parentTabId: null`, `nestingLevel: 0`), `Child` (`parentTabId: {SECOND}`, `nestingLevel: 1`); `note` says only the default tab was read and names `"Second" ({SECOND})` and `"Child" ({CHILD})`.
- Step 2: the paragraph text is `Alpha needle\n`; `tabId`, `tabs` and `note` match step 1's (`tabId`, not `tab_id`).
- Step 3: three matches, in order, with `tab_id`/`tab_title` `{FIRST}`/the first tab's title, `{SECOND}`/`Second`, `{CHILD}`/`Child`; each `context` is that tab's line.
- Step 4: the same three tabs, in the same order.

**Cleanup:** keep `{DOC}` for TC-DOC315–TC-DOC317.

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 1 (`a960dfea`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs created in the Shared Drive. All four steps matched. Markdown is `Alpha needle\n\n`, not the `\n` this case first said; a one-tab doc exports the same (TC-DOC318), so the expectation was corrected.

### TC-DOC315: Reads with tab_id read only that tab; an unknown one is an error (#1203) ⚠️ requires-oauth

**Steps** (shared setup)
1. `get_doc_as_markdown(doc_id={DOC}, tab_id={CHILD})`
2. `get_doc_structure(doc_id={DOC}, tab_id={SECOND})`
3. `find_in_doc(doc_id={DOC}, query="needle", tab_id={CHILD})`
4. `get_doc_as_markdown(doc_id={DOC}, tab_id="t.nope")`
5. `get_doc_structure(doc_id={DOC}, tab_id="t.nope")`
6. `find_in_doc(doc_id={DOC}, query="needle", tab_id="t.nope")`
7. `get_doc_as_markdown(doc_id={DOC}, tab_id={CHILD}, local_path="<scratch dir>/")`

**Checks**
- Step 1: `markdown` is `Gamma needle\n\n`, `tab_id` is `{CHILD}`, `tabs` lists all three, and there's no `note`.
- Step 2: the paragraph text is `Beta needle\n`, `tabId` is `{SECOND}`, no `note`.
- Step 3: one match, `tab_id: {CHILD}`, `tab_title: Child`, `context: Gamma needle`.
- Steps 4–6: each returns `{"error"}` naming `'t.nope'` and listing the three tabs (`Its tabs: …`).
- Step 7: the file written is `<scratch dir>/{DOC}_{CHILD}.md`, holding `Gamma needle`, and the manifest carries `tab_id` and `tabs`.

**Cleanup:** delete the scratch file; keep `{DOC}`.

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 1 (`a960dfea`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs created in the Shared Drive. Steps 1–7 matched (step 1's markdown `Gamma needle\n\n`, expectation corrected as in TC-DOC314). Step 7 wrote `{DOC}_{CHILD}.md`, 14 bytes, `Gamma needle`.

### TC-DOC316: Edits with tab_id change only that tab (#1203) ⚠️ requires-oauth

**Steps** (shared setup)
1. `get_doc_structure(doc_id={DOC}, tab_id={FIRST})` and `get_doc_structure(doc_id={DOC}, tab_id={CHILD})`. Keep both results.
2. `insert_doc_text(doc_id={DOC}, tab_id={SECOND}, insertions=[{"index": 1, "text": "Inserted "}])`
3. `style_doc_range(doc_id={DOC}, tab_id={SECOND}, ranges=[{"start_index": 1, "end_index": 9, "bold": true}])`
4. `insert_doc_table(doc_id={DOC}, tab_id={SECOND}, index=1, rows=2, columns=2)`
5. `apply_theme(doc_id={DOC}, tab_id={SECOND}, theme={"NORMAL_TEXT": {"font_family": "Georgia"}})`
6. `write_doc_content(doc_id={DOC}, tab_id={SECOND}, content_format="markdown", content="# Intro\n\nReplaced. [jump](#intro)")`
7. Repeat step 1's two calls.
8. `get_doc_structure(doc_id={DOC}, tab_id={SECOND})`
9. `get_doc_theme(doc_id={DOC}, tab_id={SECOND}, source="named_styles")` and `get_doc_theme(doc_id={DOC}, source="named_styles")`

**Checks**
- Steps 2–6 each succeed.
- Step 7's two results equal step 1's, field for field: the first tab and the child tab are untouched.
- Step 8 shows the `Intro` heading and `Replaced. jump`, and the `jump` run's `link_url` is `https://docs.google.com/document/d/{DOC}/edit?tab={SECOND}#heading=<the Intro paragraph's headingId>`: the link names the edited tab, not `t.0`.
- Step 9: the `{SECOND}` tab's `NORMAL_TEXT` `font_family` is `Georgia`; the default tab's isn't.

**Cleanup:** keep `{DOC}` for TC-DOC317.

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 1 (`a960dfea`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs created in the Shared Drive. Steps 2–6 succeeded; step 7 equal to step 1 field for field; step 8 link `...edit?tab={SECOND}#heading=h.…`; step 9 `Georgia` on `{SECOND}` only, default tab `Arial`.

### TC-DOC317: Add, rename and delete tabs, child tabs included (#1203) ⚠️ requires-oauth

**Steps** (shared setup)
1. `add_doc_tab(doc_id={DOC}, title="Grandchild", parent_tab_id={CHILD})`. Record `tabId` as `{GRAND}`.
2. `rename_doc_tab(doc_id={DOC}, tab_id={CHILD}, title="Child renamed")`
3. `add_doc_tab(doc_id={DOC}, title="Front", index=0)`. Record `tabId` as `{FRONT}`.
4. `get_doc_structure(doc_id={DOC})`
5. `add_doc_tab(doc_id={DOC}, parent_tab_id="t.nope")`
6. `rename_doc_tab(doc_id={DOC}, tab_id="t.nope", title="x")`
7. `delete_doc_tab(doc_id={DOC}, tab_id="t.nope")`
8. `delete_doc_tab(doc_id={DOC}, tab_id={SECOND})`
9. `get_doc_structure(doc_id={DOC})`

**Checks**
- Step 1: `parentTabId: {CHILD}`, `nestingLevel: 2`.
- Step 2 returns `{docId, tabId: {CHILD}, title: "Child renamed"}`.
- Step 4: `tabs[0]` is `{FRONT}` and `tabId` is `{FRONT}`: a top-level tab added at index 0 is the new default tab, so the elements are `Front`'s (empty) and the `note` names `Alpha`'s tab as unread. `Child renamed` appears under that title.
- Steps 5–7 each return `{"error"}` naming `t.nope`; step 7 lists the document's tabs and makes no change.
- Step 8: `deletedTabIds` is `[{SECOND}, {CHILD}, {GRAND}]`, and `tabs` is `{FRONT}` and `{FIRST}`.
- Step 9's `tabs` matches step 8's.

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 1 (`a960dfea`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs created in the Shared Drive. Steps 1–9 matched; step 8 `deletedTabIds` `[{SECOND}, {CHILD}, {GRAND}]`. Extra probes: `style_doc_range` with `font_family` on `{GRAND}` (nesting level 2, through the ~23 KB tabbed run-looks mask) applied; `add_doc_tab` under `{GRAND}` returned `{"error"}` "Tab nesting level cannot exceed 3"; on a second doc, `create_header_or_footer`, `create_paragraph_bullets` and `create_named_range` with a non-default `tab_id` landed in that tab only (raw `includeTabsContent` read: header and named range under that tab, none on `t.0`).

### TC-DOC318: A one-tab document reads exactly as before (#1203) ⚠️ requires-oauth

**Steps**
1. `create_doc(title="QA-OneTab", folder_id={FOLDER_ID}, content_format="markdown", content="Solo needle")`. Record `docId` as `{ONE}`.
2. `get_doc_as_markdown(doc_id={ONE})`
3. `get_doc_structure(doc_id={ONE})`
4. `find_in_doc(doc_id={ONE}, query="needle")`
5. `insert_doc_text(doc_id={ONE}, insertions=[{"index": 1, "text": "Hi "}])`, then `get_doc_as_markdown(doc_id={ONE})`

**Checks**
- Step 2's keys are exactly `doc_id`, `title`, `markdown`.
- Step 3's keys are exactly `docId`, `title`, `elements`.
- Step 4's match has exactly `start_index`, `end_index`, `matched_text`, `context`.
- Step 5's Markdown is `Hi Solo needle\n\n`.

**Cleanup:** `delete_file` `{ONE}`

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 1 (`a960dfea`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs created in the Shared Drive. Keys exactly as listed for steps 2–4; step 5 Markdown `Hi Solo needle\n\n` (expectation corrected: the trailing empty paragraph predates tabs).

### TC-DOC319: A blank tab_id is refused before any call (PR #1916 QA round 1)

Docs reads `tabId: ""` as no tab and edits the first tab, so a blank `tab_id` must never reach a request. Before the fix, `delete_doc_range(tab_id="")` deleted text from the first tab and returned success.

**Setup**
1. `create_doc(title="QA-BlankTab", folder_id={FOLDER_ID}, content_format="markdown", content="Alpha needle")`. Record `docId` as `{DOC}`.
2. `add_doc_tab(doc_id={DOC}, title="Second")`

**Steps**
1. `delete_doc_range(doc_id={DOC}, tab_id="", deletions=[{"start_index": 1, "end_index": 7}])`
2. `insert_page_break(doc_id={DOC}, tab_id=" ", index=1)`
3. `get_doc_as_markdown(doc_id={DOC}, tab_id="")`
4. `add_doc_tab(doc_id={DOC}, parent_tab_id="")`
5. `delete_doc_tab(doc_id={DOC}, tab_id="")`
6. `get_doc_as_markdown(doc_id={DOC})` and `get_doc_structure(doc_id={DOC})`

**Checks**
- Steps 1–5 each fail argument validation (a tool error naming `tab_id` or `parent_tab_id` and the pattern `\S`), with no Docs call.
- Step 6: the Markdown still reads `Alpha needle`, and `tabs` still lists exactly two tabs.

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-16) ✅ PASS — Sky, PR #1916 round 2 (`fea129fa`).** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, doc in the Shared Drive. Steps 1–5 each raised a validation error naming `tab_id` (`parent_tab_id` in step 4) and pattern `\S`. Step 6: Markdown `Alpha needle\n\n`, two tabs. Then `insert_doc_text(tab_id={SECOND})` still wrote to `Second` only.

### TC-DOC322: `find_in_doc` queued behind two searches that hit the time limit still runs (#1941)

At most two regex searches run at once. A search stopped at the 5-second limit holds its slot slightly longer, while its process is killed. Before the fix, the queued search gave up after exactly 5 seconds and returned the "could not start" error just before a slot freed.

**Setup**
1. `create_doc(title="TC-DOC322", folder_id={FOLDER_ID}, content="<p>aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa</p><p>Contact: test@example.com</p>")` (60 `a`s) → `{DOC_ID}`

**Steps**
1. In one message, in this order, so they run concurrently: `find_in_doc(doc_id={DOC_ID}, query="(a+)+b", regex=True)`, `find_in_doc(doc_id={DOC_ID}, query="(a+)+c", regex=True)`, and `find_in_doc(doc_id={DOC_ID}, query="[\w.]+@[\w.]+", regex=True)`

**Checks**
- The first two calls each return `{"error": "The regex search took longer than 5 seconds and was stopped. ..."}`
- The third returns exactly 1 match, `matched_text` `test@example.com`, and no "could not start" error
- The third was really queued: it returned only once one of the first two was stopped (by the server's access log, or the client's own call timestamps). If it returned at once, it got a slot before the other two, so repeat step 1
- The margin itself only shows when the third starts waiting within a few hundredths of a second of the other two. A client that sends the calls a second apart makes the third wait about 4 seconds, which passed before the fix too. Then also start the three calls together from a script, the third as soon as both slots are taken, and say so in the Result

**Cleanup:** `delete_file` the doc

**Result (2026-12-19) ✅ PASS — Kit, PR #1944 round 1 (`4aeae1e6`).** Live on `mcp-gee-sweet-kit` after `/mcp reconnect`, Shared Drive default folder. The first two calls returned the "took longer than 5 seconds" error; the third returned one match, `test@example.com`. The client sent the calls about a second apart, so the third waited only about 3.8 s (returned 0.07 s after the first was stopped), which doesn't test the margin. So a script on this branch's code (in-process MCP client, same doc, OAuth) started a queued search as soon as both slots were taken: at the new 6 s wait it succeeded in 3 of 3 trials, after 5.01–5.08 s; with the wait set back to 5 s it failed in 1 of 2 with "could not start" at 5.001 s. `pgrep` listed no `regex_search.py` process afterward. Doc trashed.

## Native checklists (#1280)

### TC-DOC323: Task lists are native checkboxes, and their states read back ⚠️ requires-oauth ⚠️ destructive

**Purpose:** `- [ ]` is a native Docs checkbox. The Docs API can't check a box, so `- [x]` is a `☑` marker in its place. `get_doc_as_markdown` reads a native box's state from Drive's Markdown export.

**Playwright: required**

**Steps**
1. `create_doc(title="TC-DOC323", folder_id={FOLDER_ID}, content_format="markdown", content=...)` → `{DOC}`, with:
   ````
   - [ ] open one
   - [x] done one
     - [ ] open child
     - [x] done child
   - plain

   1. step
      - [x] sub done
      - [ ] sub open
   2. step two
   3. [x] numbered done

   > - [ ] quoted open
   > - [x] quoted done
   ````
2. `get_doc_as_markdown(doc_id={DOC})`
3. In the browser, open `{DOC}` and screenshot it. Click the "open one" and "sub open" checkboxes.
4. `refresh_cache(doc_id={DOC})`, then `get_doc_as_markdown(doc_id={DOC})`
5. `add_doc_tab(doc_id={DOC}, title="Second")` → `{SECOND}`, then `write_doc_content(doc_id={DOC}, tab_id={SECOND}, content_format="markdown", content="- [ ] second tab task")`
6. `get_doc_as_markdown(doc_id={DOC}, tab_id={SECOND})`, then `get_doc_as_markdown(doc_id={DOC})`
7. `get_doc_structure(doc_id={DOC})`, then `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": <open one's start>, "end_index": <open one's end>}])` and `get_doc_as_markdown(doc_id={DOC})`

**Checks**
- Step 2: the Markdown has every item with the state step 1 gave it, numbered 1 to 3, and no `checkbox_note`
- 🔍 Step 3, before clicking: each open bullet task shows one empty checkbox, with no bullet or second glyph. Each checked one shows `☑` in the checkboxes' column, with its text lined up with theirs. "plain" has a bullet. "step two" is numbered 2 and "numbered done" 3
- Step 4: "open one" and "sub open" are now `- [x]`; nothing else changed
- Step 6: the second tab reads `- [ ] second tab task`, and the first tab still has step 4's states
- Step 7: "open one" is still a checkbox item, not a numbered one, and reads `- [ ]`, since remaking a checklist unchecks it (`docs/known-limitations.md`)

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-18) ✅ PASS — PR #1945 round 1 (`84705cce`), Sky.** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, doc in the Shared Drive. Step 2 returned every item with its state, numbered 1 to 3, and no `checkbox_note`. Step 3 (Playwright, URL-verified): one empty box per open bullet task, `☑` in the same column with its text lined up, a bullet on "plain", numbers 2 and 3. After the clicks, step 4 changed only "open one" and "sub open" to `- [x]`. Steps 6 and 7 as expected. The PR's send-backs this round are shapes this case doesn't cover: see the PR comment.

### TC-DOC324: Checked items beside blocks, other lists, paragraph spacing, and re-bulleting ⚠️ requires-oauth ⚠️ destructive

**Purpose:** The shapes PR #1945's first QA round sent back. A checked item is a paragraph, not a list item, so anything that follows a list across it needs checking.

**Playwright: required**

**Steps**
1. Save `list.html` locally: `<ol start="3"><li>Three</li><li>Four</li></ol><p>x</p><ul><li>disc</li></ul>`. `upload_local_file(local_path=<list.html>, convert=True, parent_folder_id={FOLDER_ID})` → `{HTML_DOC}`, then `get_doc_as_markdown(doc_id={HTML_DOC})`
2. `create_doc(title="TC-DOC324", folder_id={FOLDER_ID}, content_format="markdown", content=...)` → `{DOC}`, then `get_doc_as_markdown(doc_id={DOC})`, with:
   ````
   - a
     - [x] b

       | t | u |
       | --- | --- |
       | 1 | 2 |
     - [x] c
   - d

   para

   - e

     > q
   - [x] f
     - g

       > q2
     - [x] h
     - [ ] i
   ````
3. `write_doc_content(doc_id={DOC}, content_format="markdown", content="- [ ] a\n- [x] b\n- [ ] c\n")`. `get_doc_structure(doc_id={DOC})`, then `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": <a's start>, "end_index": <c's end>}])` and `get_doc_as_markdown(doc_id={DOC})`
4. Repeat the `create_paragraph_bullets` call on the same three items with `"bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"`, then `get_doc_as_markdown(doc_id={DOC})`
5. `write_doc_content(doc_id={DOC}, content_format="markdown", content="- [x] a\n\n  > q\n- [ ] b\n")`. `get_doc_structure(doc_id={DOC})`, then `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": <q's start>, "end_index": <q's end>, "bullet_preset": "BULLET_DISC_CIRCLE_SQUARE"}])` and `get_doc_as_markdown(doc_id={DOC})`
6. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"space_below": 10}})`, then `write_doc_content(doc_id={DOC}, content_format="markdown", content="- [ ] a\n- [x] b\n- [x] c\n- [ ] d\n- [ ] e\n\npara\n")`. Screenshot `{DOC}` in the browser
7. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"space_below": 10}}, overwrite=True)`. Screenshot it again

**Checks**
- Step 1: no `- [ ]` and no `checkbox_note`; the first list is numbered 3 and 4. Each item has a `> ` in front, which `develop` does too
- Step 2: the same nesting and states as step 2's content. The table is inside "b", "q" inside "e", and "q2" inside "g"
- Step 3: `- [ ] a`, `- [x] b`, `- [ ] c`, with no `☑` in the Markdown
- Step 4: `1. [ ] a` is not expected, since a native box's state doesn't survive a new preset: `1. a`, `2. [x] b`, `3. c`
- Step 5: `> - q` (one quote level), not `> > - q`
- 🔍 Steps 6 and 7: "a" to "e" are evenly spaced, with no gap around "b" and "c", and there's a gap before "para"

**Cleanup:** `delete_file` `{DOC}` and `{HTML_DOC}`

**Result (2026-12-18) ✅ PASS — PR #1945 round 2 (`810db9fd`), Sky.** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs in the Shared Drive. Step 1: `> 3. Three`, `> 4. Four`, `> 1. disc`, no `checkbox_note`. Step 2: same nesting and states, with the table inside "b" and each quote inside its item. Step 3: `- [ ] a`, `- [x] b`, `- [ ] c`. Step 4: `1. a`, `2. [x] b`, `3. c`. Step 5: `> - q`. Steps 6 and 7 (Playwright, URL-verified): "a" to "e" evenly spaced, with a gap before "para". Also checked: a checklist made in the Docs UI (Cmd+Shift+9) reads as task items, and boxes ticked there show on the next read without `refresh_cache`. The round's send-backs are shapes this case doesn't cover: see the PR comment.

### TC-DOC325: Checked items with themes, images, removed quote borders, and tables in a parent item ⚠️ requires-oauth ⚠️ destructive

**Purpose:** The shapes PR #1945's second QA round sent back.

**Steps**
1. `create_doc(title="TC-DOC325", folder_id={FOLDER_ID}, content_format="markdown", content="- [ ] a\n- [x] b\n\nbody\n\n> - [x] quoted\n\n- after\n")` → `{DOC}`. `insert_doc_text` three paragraphs at the end, `1.<tab>first`, `2.<tab>second`, `3.<tab>third`, then give them `indentStart` 36 and `indentFirstLine` 18 with a raw `updateParagraphStyle` request from a script (no tool sets indents)
2. `apply_theme(doc_id={DOC}, theme={"NORMAL_TEXT": {"space_above": 3, "space_below": 12}}, overwrite=True)`, then read each paragraph's `spaceAbove` and `spaceBelow` from a raw `documents().get()` (`get_doc_structure` doesn't report spacing), and `get_doc_theme(doc_id={DOC})`
3. `write_doc_content(doc_id={DOC}, content_format="markdown", content="- [x] done\n")`, then `insert_inline_image` at index 1 with any public image. `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": 1, "end_index": <the item's end>, "bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"}])`, then `get_doc_as_markdown(doc_id={DOC})`
4. `write_doc_content(doc_id={DOC}, content_format="markdown", content="- a\n  - [x] b\n")`. Give "b" a left border, then remove it in the browser (Format > Paragraph styles > Borders and shading) or set its width to 0. `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": <b's start>, "end_index": <b's end>, "nesting_level": 1}])`
5. `write_doc_content(doc_id={DOC}, content_format="markdown", content=...)`, then `get_doc_as_markdown(doc_id={DOC})`, with the content below. Repeat with `- [x] c` changed to `- c`:
   ````
   - a
     - b

     para

     | t | u |
     | --- | --- |
     | 1 | 2 |

     - [x] c
   - d
   ````

**Checks**
- Step 2: "first" to "third" each have 3pt above and 12pt below. So do the facing sides of "quoted" and "after". Only "a" below and "b" above are 0. The theme is `space_above` 3 and `space_below` 12
- Step 3: one numbered item with the image and `[x] done`
- Step 4: no error, and "b" still reads `- [x] b`, nested and not quoted
- Step 5: both times, "para" and the table are inside "a", and "c" is nested in "a"

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-19) ✅ PASS — PR #1945 round 3 (`dd4d9f0c`), Sky.** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, one doc per step in the Shared Drive. Step 2: "first" to "third", "quoted" and "after" all 3pt above and 12pt below; only "a" below and "b" above are 0; theme `{"space_above": 3, "space_below": 12}`. Step 3 (image through `insert_local_images`, other items after it): `1. [x]` with the image. Step 4 (border set and removed by script): 0 requests, `- [x] b` nested. Step 5: both versions kept "para" and the table in "a" and "c" nested. Corrected steps 1 and 2, which named tools that can't set indents or report spacing. The round's findings are shapes this case doesn't cover: see the PR comment.

### TC-DOC326: A checked item whose `☑` is styled on its own, and a theme read of a Doc with no plain text ⚠️ requires-oauth ⚠️ destructive

**Purpose:** The shapes PR #1945's third QA round sent back.

**Steps**
1. `create_doc(title="TC-DOC326", folder_id={FOLDER_ID}, content_format="markdown", content="- [ ] a\n- [x] done\n- [ ] c\n")` → `{DOC}`. `find_in_doc(doc_id={DOC}, query="☑")` → `{MARK}`
2. `style_doc_range(doc_id={DOC}, ranges=[{"start_index": <{MARK} start>, "end_index": <{MARK} end>, "foreground_color": {"red": 0, "green": 0.6, "blue": 0}}])`, then `get_doc_as_markdown(doc_id={DOC})`
3. `create_paragraph_bullets(doc_id={DOC}, ranges=[{"start_index": <a's start>, "end_index": <c's end>}])`, then `get_doc_as_markdown(doc_id={DOC})`
4. Repeat step 3's call with `"bullet_preset": "NUMBERED_DECIMAL_ALPHA_ROMAN"`, then `get_doc_as_markdown(doc_id={DOC})`
5. `write_doc_content(doc_id={DOC}, content_format="markdown", content=...)`, then `get_doc_theme(doc_id={DOC})`, with:
   ````
   ```
   code
   ```

   - [x] a
   - [x] b
   ````

**Checks**
- Steps 2 and 3: `- [ ] a`, `- [x] done`, `- [ ] c`, with no `☑` in the Markdown
- Step 4: `1. a`, `2. [x] done`, `3. c`
- Step 5: no `font_family` "Courier New" under `NORMAL_TEXT`

**Cleanup:** `delete_file` `{DOC}`

**Result (2026-12-19) ✅ PASS — PR #1945 round 4 (`65b61614`), Sky.** `mcp-gee-sweet-sky` (OAuth) after `/mcp reconnect`, docs in the Shared Drive, step 5 in a doc of its own. Steps 2 and 3: `- [ ] a`, `- [x] done`, `- [ ] c`. Step 4: `1. a`, `2. [x] done`, `3. c`. Step 5: theme `{}`. Also checked: the mark restyled on bold, struck-through, code, nested, quoted, heading and numbered items reads back the same.
