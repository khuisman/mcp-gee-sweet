# Gmail Tools — QA Test Cases

Source: `src/mcp_gee_sweet/tools/gmail.py`. Plan of record: [`gmail-test-plan.md`](../gmail-test-plan.md).

> **Auth:** every case here is ⚠️ requires-oauth. Before running, call `list_labels` on the slot you'll use. If it returns the `gmail.modify` re-authorize error or `403 accessNotConfigured`, the slot can't run Gmail: record `SKIP(no-gmail-scope)`, not FAIL. The service-account path is covered only by TC-I31 (`infra.md`).

## Conventions

- **Fixtures.** Read cases use the seeded fixture set, never real inbox contents. Seed it with `scripts/qa_gmail_fixtures.py` (setup.md §"Gmail fixture setup") and run its `status` command before the first case. Gmail purges the `spam` and `trash` fixtures 30 days after they were seeded, so `status` often lists them as `missing`. When it does, run `seed` to re-insert them before any case runs, then run `status` again. `seed` writes `.env`, so a shard never runs it. Instead, the shard names the missing fixtures in its report to the session that spawned it, and marks SKIP each case that needs one (TC-GM35 needs `spam` and `trash`). The session that owns the slot reseeds (#1420). Placeholders in `{TEST_…}` form are the `.env` keys that script writes. Every fixture carries the user label `mcp-qa-fixture` (`{TEST_GMAIL_LABEL_ID}`) and a `[mcp-qa:<key>]` subject.
- **Addresses.** `{QA}` is `TEST_GMAIL_ADDRESS`. `{QA+tag}` is its plus-address (`qa@example.com` → `qa+tag@example.com`). `{SENDER}` is `TEST_GMAIL_SENDER_ADDRESS`. Write cases send only to `{QA+tc-gmNN}` addresses, except TC-GM43 and the cross-mailbox cases (TC-GM44–45, TC-GM67), which also send to `{SENDER}`, and TC-GM25, which also sends to the bare `{QA}`. Nothing else is ever a recipient.
- **Subjects.** Every message a case sends or drafts has a subject starting `[mcp-qa:tc-gmNN]`, so `qa_gmail_fixtures.py reset` sweeps anything a failed run leaves behind. (TC-GM42's empty-subject message is the one exception; its Cleanup trashes it by ID. A forward, TC-GM71–75, takes its original's subject behind `Fwd:`, which `reset` still sweeps.)
- **Sending to yourself is one message.** Mail to `{QA+tag}` comes back as one ID labeled `SENT`+`INBOX`, not a sent copy plus a delivered copy. Cleanup trashes that one ID.
- **Don't break fixtures.** Never trash a fixture, and never remove `mcp-qa-fixture` from one. Cases that change a fixture's labels (TC-GM19) restore them in the same case.
- **Sender mailbox.** TC-GM44–45 and TC-GM67 read the sender mailbox through the global `mcp-gee-sweet` server (`mcp__mcp-gee-sweet__*`). It's a personal inbox. Touch only `[mcp-qa`-subject messages there, and only the ones the case names. It may run different code than the release candidate, so it only observes; the QA-side call is the one under test.
- **Sharding.** Run the whole file as one shard on one slot. Write cases share a mailbox, and parallel shards would see each other's messages.
- **Order.** Run TC-GM33 (reads the `thread` fixture) before TC-GM43 and TC-GM67 (reply into it).
- **Send mode (#1081).** The default `GMAIL_SEND=confirm` holds every send for a confirmation the human answers. Every case outside "Send confirmation" below expects immediate delivery, so run them on a slot with `GMAIL_SEND=direct` in its server's environment (the `env` of its MCP config entry, or its worktree's `src/mcp_gee_sweet/.env`), then reconnect. The "Send confirmation" cases need the default (`GMAIL_SEND` unset) and a client that answers form elicitations, so they run from the fresh-interpreter harness their section describes, whose callback answers as each case says. TC-GM65 is the exception: it runs from Claude Code on the slot's own tools, which connects on MCP 2026-07-28 and shows the form to a person (#1235). Before each section, confirm the mode with one `send_message` to `{QA+tc-gm-mode}` from the slot's own tools: under `direct` it returns `sent: true` (trash it); under `confirm` it returns `sent: false` (`delete_draft` the returned `draft_id`).

---

## `list_messages`

### TC-GM01: List the fixture set by label

**Action**
1. `list_messages` with `query: "label:mcp-qa-fixture"`, `max_results: 50`

**Checks**
- `messages` includes `{TEST_MESSAGE_ID}` and `{TEST_GMAIL_LATIN1_ID}`
- Every item has `id` and `thread_id`
- No `next_page_token` (the fixture set fits in one page of 50)
- No `error` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: `list_labels` confirmed the Gmail scope. `list_messages("label:mcp-qa-fixture", 50)` returned 21 messages (19 fixtures; threads hold the rest) including {TEST_MESSAGE_ID} and {TEST_GMAIL_LATIN1_ID}, each with id and thread_id; no next_page_token; no error.

**Result (2026-10-20) ⚠️ PARTIAL — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): `list_labels` confirmed the Gmail scope; `list_messages("label:mcp-qa-fixture", 50)` returned 21 messages including `{TEST_MESSAGE_ID}`, no next_page_token, no error. `TEST_GMAIL_LATIN1_ID` isn't a key in Aziz's worktree `.env`, so that ID wasn't checked.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — 21 messages, including {TEST_MESSAGE_ID} and {TEST_GMAIL_LATIN1_ID}; each has id and thread_id; no next_page_token; no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K on `kai-oauth`** — `list_labels` confirmed the Gmail scope. 21 messages including {TEST_MESSAGE_ID} and {TEST_GMAIL_LATIN1_ID}, each with id and thread_id; no next_page_token; no error.

---

### TC-GM02: Invalid label filter returns API error

**Action**
1. `list_messages` with `label_ids: ["TOTALLY_INVALID_LABEL_XYZ"]`

**Checks**
- Returns `{"error": "..."}`, not a tool exception
- The error text comes from the Gmail API (mentions the label)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — returned `{"error": "<HttpError 400 ... Invalid label: TOTALLY_INVALID_LABEL_XYZ ...>"}`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K on `kai-oauth`** — `{"error": "<HttpError 400 ... Invalid label: TOTALLY_INVALID_LABEL_XYZ ...>"}`, no exception.

---

### TC-GM34: Pagination and `max_results` clamping (`list_messages` + `list_threads`)

The 7 `page-N` fixtures share the subject prefix `[mcp-qa:page]`, and each is its own thread. Confirmed live 2026-09-26 that this query matches exactly those 7.

**Action**
1. `list_messages` with `query: "label:mcp-qa-fixture subject:(mcp-qa page)"`, `max_results: 3`
2. Same, plus `page_token` from step 1
3. Same, plus `page_token` from step 2
4. Repeat steps 1–3 with `list_threads` and the same params
5. `list_messages` with the same query and `max_results: 0`
6. `list_messages` with the same query and `max_results: 9999`

**Checks**
- Steps 1 and 2: 3 items each, `next_page_token` present, no ID in both pages
- Step 3: 1 item, no `next_page_token`. The 7 IDs across steps 1–3 are all distinct.
- Step 4: same shape for `threads` (3, 3, 1), each item with `id`, `snippet`, `history_id`
- Step 5: exactly 1 message (clamped up to 1), no `error`
- Step 6: all 7 messages, no `next_page_token`, no `error` (clamped down to 500)
- Don't check `result_size_estimate`. It's Gmail's estimate, not a count: live 2026-09-26, step 1 reported `201` for this 7-message query.

**Result (2026-10-06, PR #928 round 1) ✅ PASS (regression, #795's shared `_list_kwargs`/`_list_page`)**: via `mcp-gee-sweet-kit`. `list_messages` and `list_threads` both paged 3/3/1 with `next_page_token` on the first two pages only, and the 7 IDs were distinct. Thread items carry `id`, `snippet`, and `history_id`. `max_results: 0` returned exactly 1 message, and `9999` returned all 7 with no token.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `list_messages` and `list_threads` both paged 3/3/1 with `next_page_token` on the first two pages only; 7 distinct IDs; thread items carry id, snippet, history_id. `max_results: 0` returned exactly 1 message, no error; `9999` returned all 7 with no token.

**Result (2026-11-22) ✅ PASS — PR #1588 round 1 (Kit), `mcp-gee-sweet-kit` at `e56d11b`, OAuth (regression, #329's shared `finish_list_page` behind `_list_page`)** — steps 1-5: `list_messages` and `list_threads` both paged 3/3/1, `next_page_token` on the first two pages only, the 7 IDs distinct and the same set for both; `max_results: 0` returned 1 message and a token. Step 6 not run (clamp unchanged by this PR). `list_drafts(max_results=1)` beside it: `{drafts: [], result_size_estimate: 0}`, no token.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K on `kai-oauth` code (harness)** — list_messages and list_threads both paged 3/3/1 with a token on the first two pages only, 7 distinct IDs each; thread items have id, snippet, history_id. max_results 0 → 1 message, no error; 9999 → 7, no token, no error.

---

### TC-GM35: Spam and trash are excluded unless asked for

The `spam` and `trash` fixtures are inserted already labeled `SPAM` / `TRASH`.

**Action**
1. `list_messages` with `query: "label:mcp-qa-fixture subject:(mcp-qa spam)"`
2. Step 1 again with `include_spam_trash: true`
3. `list_messages` with `query: "label:mcp-qa-fixture subject:(mcp-qa trash)"`
4. Step 3 again with `include_spam_trash: true`

**Checks**
- Steps 1 and 3: `messages` is empty
- Steps 2 and 4: exactly 1 message each
- No `error` field in any response

(Steps 1–2 confirmed live 2026-09-26 while writing this case: 0 then 1.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard E on `kit`** — prerequisite fixtures missing: all four steps returned `messages: []` (steps 2 and 4 too, with `include_spam_trash: true`), and the fixture `status` command reports `spam` and `trash` as `missing` (30-day Spam/Trash purge). Not a product result; Aziz needs to reseed (`qa_gmail_fixtures.py seed`, which writes `.env`, so not run from this shard). Process gap, filed as #1420: release passes can lose these two fixtures to Gmail's auto-purge.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard K** — fixture missing: `status` reports `spam` and `trash` missing, and all four steps returned 0 messages (with and without include_spam_trash). Not reseeded (per instructions); Aziz to reseed (#1420 process gap).

---

## `get_message`

### TC-GM03: Fetch the plain fixture

**Action**
1. `get_message` with `message_id: "{TEST_MESSAGE_ID}"`

**Checks**
- `headers.subject` is `[mcp-qa:plain] plain text`
- `headers.from` contains `{SENDER}`; `headers.to` contains `{QA}`
- `headers.message_id` is non-empty
- `body_plain` is `mcp-gee-sweet plain fixture.` (ignore trailing whitespace); `body_html` is `null`; `attachments` is `[]`
- `label_ids` includes `{TEST_GMAIL_LABEL_ID}`
- No `error` or `body_decode_errors` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — subject `[mcp-qa:plain] plain text`, from {SENDER}, to {QA}, message_id non-empty, body_plain `mcp-gee-sweet plain fixture.`, body_html null, attachments [], label_ids include Label_1, no error keys.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — subject `[mcp-qa:plain] plain text`, from {SENDER}, to {QA}, message_id set, body_plain `mcp-gee-sweet plain fixture.` (+CRLF), body_html null, attachments [], Label_1 present, no error keys.

---

### TC-GM04: Non-existent message ID

**Action**
1. `get_message` with `message_id: "totally-invalid-message-id-xyz"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "<HttpError 400 ... Invalid id value>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — `{"error": "<HttpError 400 ... Invalid id value ...>"}`.

---

### TC-GM26: Non-UTF-8-labeled bodies still decode correctly (issue #792) ⚠️ requires-oauth

**Background:** #792 assumed `get_message`/`get_thread` garble ISO-8859-1 / Windows-1252 / Shift_JIS mail because they decode `body.data` as UTF-8 regardless of the part's `Content-Type` charset. PR #816 round 1 showed live that the premise is false. The Gmail API already transcodes every text part's `body.data` to UTF-8 but keeps the original charset label, so the UTF-8-only decode is correct and decoding with the declared charset garbles. This case now guards that: a part labeled with a non-UTF-8 charset must still come back as the right text. The fixtures are built from raw bytes, not `MIMEText`. `MIMEText(..., 'shift_jis')` silently emits `charset="iso-2022-jp"`, which never exercised Shift_JIS. The fixtures are *inserted* (not sent), so nothing leaves the QA mailbox.

**Setup:** insert both fixtures with a scratch script from the checkout under test, using the same OAuth token as the server under test (its saved scopes must include `gmail.modify`):

```bash
uv run python3 - <<'EOF'
import base64
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds

def mime(subject, parts):
    out = [
        b"MIME-Version: 1.0",
        b"To: qa@example.invalid",
        b"Subject: " + subject,
        b'Content-Type: multipart/alternative; boundary="tcgm26"',
        b"",
    ]
    for ctype, cte, body in parts:
        out += [b"--tcgm26", b"Content-Type: " + ctype, b"Content-Transfer-Encoding: " + cte, b"", body]
    out += [b"--tcgm26--", b""]
    return b"\r\n".join(out)

# A: iso-8859-1 quoted-printable plain part + genuine Shift_JIS base64 html part.
a = mime(b"TC-GM26 charset fixture A", [
    (b"text/plain; charset=iso-8859-1", b"quoted-printable", b"Caf=E9 cr=E8me, na=EFve"),
    (b"text/html; charset=shift_jis", b"base64", base64.b64encode("<p>こんにちは世界</p>".encode("shift_jis"))),
])
# B: windows-1252 8bit plain part (smart quotes and en dash are cp1252-only bytes).
b = mime(b"TC-GM26 charset fixture B", [
    (b"text/plain; charset=windows-1252", b"8bit", "“Smart quotes” – 5".encode("cp1252")),
])

g = build("gmail", "v1", credentials=_oauth_creds(), cache_discovery=False)
for label, raw in (("A", a), ("B", b)):
    r = g.users().messages().insert(userId="me", body={"raw": base64.urlsafe_b64encode(raw).decode()}).execute()
    print(label, r["id"], r["threadId"])
EOF
```

Record fixture A's IDs as `{CHARSET_FIXTURE_A_ID}` / `{CHARSET_THREAD_A_ID}`, and fixture B's message ID as `{CHARSET_FIXTURE_B_ID}`.

**Action**
1. `get_message` with `message_id: "{CHARSET_FIXTURE_A_ID}"`
2. `get_thread` with `thread_id: "{CHARSET_THREAD_A_ID}"`
3. `get_message` with `message_id: "{CHARSET_FIXTURE_B_ID}"`

**Checks**
- Step 1: `body_plain` is `Café crème, naïve` and `body_html` is `<p>こんにちは世界</p>` (ignore trailing whitespace), with no mojibake (`CafÃ©`, `縺薙ｓ…`) and no `�` replacement characters
- Step 2: the one message in `messages` has the same `body_plain` / `body_html` as step 1
- Step 3: `body_plain` is `“Smart quotes” – 5` (ignore trailing whitespace)
- No `error` or `body_decode_errors` field in any response

**Cleanup:** `trash_message` both fixtures.

**Result** (2026-09-26, PR #816 round 1, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **FAIL**. Step 1 `body_plain` = `CafÃ© crÃ¨me, naÃ¯ve` (mojibake). `body_html` = `<p>こんにちは世界</p>` (correct). Step 2 identical. No `error` field. Root cause, confirmed via raw `format=full` vs `format=raw` inspection: the Gmail API already transcodes every text part's `body.data` to UTF-8, while the part's `Content-Type` header keeps the original charset label. Wire bytes `Caf=E9` (iso-8859-1 QP) arrive in `body.data` as `Caf\xc3\xa9`, so decoding with the declared charset double-decodes. Note: Python's `MIMEText(..., 'shift_jis')` actually emits `charset="iso-2022-jp"`, so the fixture's HTML part never exercised Shift_JIS. A second probe with a raw base64 `charset=shift_jis` part and an 8bit `charset=windows-1252` part showed the same UTF-8 transcoding. `get_message` returned the Shift_JIS part as `縺薙ｓ縺ｫ縺｡縺ｯ荳也阜` (UTF-8 bytes that happen to be valid Shift_JIS). The cp1252 part came out correct only because byte `0x9d` is undefined in cp1252, which forced the UTF-8 fallback. The pre-#792 UTF-8-only decode was correct for all three. Both fixtures trashed.

**Result** (2026-09-26, PR #816 round 2 at `1daec0a`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS**. Step 1: `body_plain` = `Café crème, naïve`, `body_html` = `<p>こんにちは世界</p>`. Step 2: the one message has identical bodies. Step 3: `body_plain` = `“Smart quotes” – 5`. No mojibake, no `�`, and no `error` or `body_decode_errors` field in any response. Both fixtures trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — fixtures inserted with the documented script from Aziz's worktree (token = {QA}). A: body_plain `Café crème, naïve`, body_html `<p>こんにちは世界</p>`; get_thread's one message identical; B: `“Smart quotes” – 5`. No mojibake, no �, no error keys. Both trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — fixtures inserted with the documented script from Aziz's worktree. A: body_plain `Café crème, naïve`, body_html `<p>こんにちは世界</p>`; get_thread's one message identical; B: `“Smart quotes” – 5`. No mojibake, no �, no error keys. Both trashed.


---

### TC-GM27: Unicode subject and bodies decode intact

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_UNICODE_ID}"`

**Checks**
- `headers.subject` is `[mcp-qa:alt-unicode] Ünïcødé ✓ 🎉 subject`
- `body_plain` is `Grüße aus *Zürich* — naïve café, 日本語, emoji 🎉🚀.` (ignore trailing whitespace). The asterisks are expected: Gmail stores the text/plain part with the bold `Zürich` rendered as `*Zürich*` (seen in a raw `messages.get(format=full)` in the v0.9.2 pass), and the tool returns that part as stored.
- `body_html` contains `Grüße aus <b>Zürich</b> — naïve café, 日本語, emoji 🎉🚀.`
- No mojibake (`Ã`, `â€`) and no `�` in any header or body
- No `error` or `body_decode_errors` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Tool returns the stored text/plain part faithfully: Gmail rebuilt it as "*Zürich*". The TC's expected value is stale.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — subject `[mcp-qa:alt-unicode] Ünïcødé ✓ 🎉 subject`; body_plain `Grüße aus *Zürich* — naïve café, 日本語, emoji 🎉🚀.`; body_html contains `Grüße aus <b>Zürich</b> — ...`; no mojibake or �; no error keys.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — subject `[mcp-qa:alt-unicode] Ünïcødé ✓ 🎉 subject`; body_plain `Grüße aus *Zürich* — naïve café, 日本語, emoji 🎉🚀.`; body_html contains the `<b>Zürich</b>` line; no Ã/â€/�; no error keys.

---

### TC-GM28: Attachment metadata, including a nameless inline image

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`
2. `get_message` with `message_id: "{TEST_GMAIL_INLINE_ID}"`

**Checks**
- Step 1: `body_plain` is `mcp-gee-sweet attachments fixture: a PDF and a CSV.`
- Step 1: `attachments` has exactly 2 entries: `filename: "mcp-qa.pdf"` with `mime_type: "application/pdf"`, and `filename: "mcp-qa.csv"` with `mime_type: "text/csv"`. Each has a positive `size` and a non-null `attachment_id`.
- Step 1: the CSV's content does **not** leak into `body_plain` (it's an attachment, not a second text body)
- Step 2: `body_html` contains `cid:mcp-qa-inline-png`
- Step 2: `attachments` has one entry with `mime_type: "image/png"`, `filename: null`, and a non-null `attachment_id`. Gmail stores the nameless inline image by `attachmentId` (plan §5 P3, live 2026-09-26), so it is listed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — attachments fixture: body_plain as expected, exactly `mcp-qa.pdf` (application/pdf, 191) and `mcp-qa.csv` (text/csv, 27) with attachment_ids, CSV not in body. Inline fixture: body_html has `cid:mcp-qa-inline-png`; one attachment `image/png`, filename null, attachment_id set.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — body_plain as expected; exactly mcp-qa.pdf (application/pdf, 191) and mcp-qa.csv (text/csv, 27) with attachment_ids; CSV not in body. Inline: body_html has `cid:mcp-qa-inline-png`; one image/png, filename null, size 70, attachment_id set.

---

### TC-GM29: A forwarded message doesn't replace the outer body

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_FWD_ID}"`

**Checks**
- `body_plain` starts with `outer body — the forwarder's own note.` and does **not** contain `inner body`
- `attachments` includes an entry with `filename: "forwarded.eml"` and `mime_type: "message/rfc822"`
- No `error` field

Depends on how Gmail stores delivered mail (plan §5 P2). In a release pass, repeat on a second, freshly sent seed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — body_plain `outer body — the forwarder's own note.` (no `inner body`); attachment `forwarded.eml` `message/rfc822`; no error. (Second-seed repeat not run.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — body_plain `outer body — the forwarder's own note.`, no `inner body`; attachment `forwarded.eml` message/rfc822; no error. (Second fresh-seed repeat not run.)

---

### TC-GM30: Large bodies Gmail delivers by `attachmentId` are fetched, capped, and writable via `local_path` (issue #825) ⚠️ requires-oauth

**Background:** Gmail returns a large text body (somewhere between ~400 KB and 3 MB) from `messages.get(format=full)` as a nameless part carrying `body.attachmentId`, with no inline `data`. Before #825, `get_message`/`get_thread` listed such parts as nameless attachments and returned `body_plain`/`body_html` as `null`. The fix fetches them with `users.messages.attachments.get`. That endpoint returns the part's raw bytes in its declared charset, unlike inline `body.data`, which Gmail transcodes to UTF-8 (TC-GM26), so the fetched bytes decode with the part's own charset. A ~6 MB message exceeds the default `MAX_TOOL_RESPONSE_CHARS`, so it hits the normal size-cap error, and `local_path` bypasses the cap. The parts' own decoded sizes are a lower bound on the response, so without `local_path` the error is raised before anything is downloaded (PR #829 round 2). Round 2 also remaps two common charset mislabels before decoding a fetched body: `us-ascii` is decoded as UTF-8 and `iso-8859-1` as windows-1252. Step 7 checks that. The early size check counts only parts whose charset guarantees at least one serialized character per byte, so a UTF-16 part over 1,000,000 bytes that serializes under the cap still comes back inline (PR #829 round 3); step 8 checks that. Fetch-failure reporting (`attachment_id` in `body_fetch_errors`, errors copied into the `local_path` manifest, a later inline part used as the fallback), a missing `data` field, and the bounded fetch concurrency can't be forced against the live API; unit tests cover them. Steps 1–4 use the seeded `large-body` fixture (`TEST_GMAIL_LARGE_ID`, a real delivery: both its 3 MB `text/plain` and `text/html` parts arrive by `attachmentId`; check with `uv run python scripts/qa_gmail_fixtures.py inspect`). Steps 5 and 7 use *inserted* fixtures: `messages.insert` produces the same `attachmentId` layout, confirmed live on #825.

**Setup:** confirm the server under test runs with the default `MAX_TOOL_RESPONSE_CHARS` (1,000,000). Pick a scratch directory `{OUT_DIR}` outside the repo. Insert the charset fixture with a scratch script from the checkout under test, using the same OAuth token as the server under test (its saved scopes must include `gmail.modify`):

```bash
uv run python3 - <<'EOF'
import base64
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds

m = MIMEMultipart("alternative")
m.attach(MIMEText("Café crème brûlée TC-GM30.\n" * 110_000, "plain", "iso-8859-1"))
m.attach(MIMEText("<p>こんにちは TC-GM30</p>\n" * 200_000, "html", "shift_jis"))
m["To"] = "qa@example.invalid"
m["Subject"] = "TC-GM30 large charset fixture"
g = build("gmail", "v1", credentials=_oauth_creds(), cache_discovery=False)
r = g.users().messages().insert(userId="me", body={"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()}).execute()
print(r["id"])
EOF
```

Record the printed ID as `{LARGE_CHARSET_ID}`. (Python's `MIMEText` emits the `shift_jis` part as `charset="iso-2022-jp"`, per TC-GM26's note. Either way it's a non-UTF-8 charset that `attachments.get` returns untranscoded.)

Insert the mislabel fixture the same way. Its bytes are built by hand, since `MIMEText` always labels its charset correctly:

```bash
uv run python3 - <<'EOF'
import base64
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds

plain = "\u201cSmart\u201d \u2013 quotes TC-GM30.\n" * 120_000  # windows-1252 bytes, labeled iso-8859-1
html = "<p>Caf\u00e9 \u201cUTF-8\u201d TC-GM30</p>\n" * 120_000  # UTF-8 bytes, labeled us-ascii
lines = [b"MIME-Version: 1.0", b"To: qa@example.invalid", b"Subject: TC-GM30 mislabel fixture",
         b'Content-Type: multipart/alternative; boundary="tcgm29"', b""]
for ctype, body in ((b"text/plain; charset=iso-8859-1", plain.encode("cp1252")),
                    (b"text/html; charset=us-ascii", html.encode("utf-8"))):
    lines += [b"--tcgm29", b"Content-Type: " + ctype, b"Content-Transfer-Encoding: base64", b"",
              base64.encodebytes(body)]
lines += [b"--tcgm29--", b""]
g = build("gmail", "v1", credentials=_oauth_creds(), cache_discovery=False)
r = g.users().messages().insert(userId="me", body={"raw": base64.urlsafe_b64encode(b"\r\n".join(lines)).decode()}).execute()
print(r["id"])
EOF
```

Record the printed ID as `{MISLABEL_ID}`.

Insert the UTF-16 fixture: about 1.14 MB of UTF-16 bytes that serialize to under 600,000 characters, so it fits under the default cap even though its byte size doesn't (PR #829 QA round 2):

```bash
uv run python3 - <<'EOF'
import base64
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds

body = ("UTF-16 body line for TC-GM30.\n" * 19_000).encode("utf-16")
raw = (b"MIME-Version: 1.0\r\nTo: qa@example.invalid\r\nSubject: TC-GM30 utf-16 fixture\r\n"
       b"Content-Type: text/plain; charset=utf-16\r\nContent-Transfer-Encoding: base64\r\n\r\n"
       + base64.encodebytes(body))
g = build("gmail", "v1", credentials=_oauth_creds(), cache_discovery=False)
r = g.users().messages().insert(userId="me", body={"raw": base64.urlsafe_b64encode(raw).decode()}).execute()
print(r["id"])
EOF
```

Record the printed ID as `{UTF16_ID}`.

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_LARGE_ID}"`
2. `get_message` with `message_id: "{TEST_GMAIL_LARGE_ID}"`, `local_path: "{OUT_DIR}"`, then read the JSON file at the returned `local_path` and record its `thread_id` as `{LARGE_THREAD_ID}`
3. `get_thread` with `thread_id: "{LARGE_THREAD_ID}"`
4. `get_thread` with `thread_id: "{LARGE_THREAD_ID}"`, `local_path: "{OUT_DIR}/thread.json"`, then read that file
5. `get_message` with `message_id: "{LARGE_CHARSET_ID}"`, `local_path: "{OUT_DIR}/charset.json"`, then read that file
6. `get_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`
7. `get_message` with `message_id: "{MISLABEL_ID}"`, `local_path: "{OUT_DIR}/mislabel.json"`, then read that file
8. `get_message` with `message_id: "{UTF16_ID}"` (no `local_path`)

**Checks**
- Step 1: the call fails with the size-cap error: it reads `get_message: the response would be at least 6037989 characters` (the two parts' decoded sizes) and says `Pass local_path to write the result to disk`. It returns in about a second, since nothing is downloaded. Not a dropped connection, not a truncated body
- Step 2: the response is exactly `{local_path, bytes_written, message_id}`, with `local_path` ending in `message_{TEST_GMAIL_LARGE_ID}.json`. In the file: `body_plain` is 3,000,002 characters and starts `mcp-gee-sweet large-body fixture line.`, `body_html` is 3,037,987 characters and starts `<pre>mcp-gee-sweet large-body fixture line.`, `attachments` is `[]`, and there is no `body_fetch_errors` or `body_decode_errors` key
- Step 3: the same pre-download error, naming `get_thread` (`would be at least 6037989 characters`) and `local_path`
- Step 4: the response has `thread_id` = `{LARGE_THREAD_ID}` and `message_count` = 1, and the file's one message has the same `body_plain` length as step 2
- Step 5: in the file, `body_plain` starts `Café crème brûlée TC-GM30.` and `body_html` starts `<p>こんにちは TC-GM30</p>`. Neither contains mojibake (`CafÃ©`) or `�`, and `attachments` is `[]`
- Step 6 (regression, real attachments unchanged): the PDF and CSV are still listed in `attachments` with their filenames and `attachment_id`s
- Step 7: the manifest has no `body_fetch_errors` or `body_decode_errors` key. In the file, `body_plain` starts `“Smart” – quotes TC-GM30.` (real curly quotes and an en dash, not C1 control characters such as `\u0093`), `body_html` starts `<p>Café “UTF-8” TC-GM30</p>` (no `Ã©` or `â€œ`), and `attachments` is `[]`
- Step 8: returns inline, **not** the size-cap error, even though the part is over 1,000,000 bytes. `body_plain` starts `UTF-16 body line for TC-GM30.` and contains no `�`; no `body_fetch_errors` or `body_decode_errors` key

**Cleanup:** `trash_message` with `message_id: "{LARGE_CHARSET_ID}"`, then `{MISLABEL_ID}`, then `{UTF16_ID}`. Delete `{OUT_DIR}`. Leave the seeded `large-body` fixture in place.

**Result** (2026-09-26, PR #829 round 1 at `e30c2d1`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS** on every listed check. Step 1: size-cap error naming `get_message`, 6,190,675 characters, and `Pass local_path`. Step 2: manifest `{local_path, bytes_written: 6190675, message_id}`, file named `message_{TEST_GMAIL_LARGE_ID}.json`. `body_plain` is 3,000,002 characters and `body_html` is 3,037,987 characters, both with the expected prefixes. `attachments` = `[]`, no error keys. The thread ID equals the message ID. Step 3: size-cap error naming `get_thread`, 6,190,757 characters. Step 4: `message_count` = 1, and the file's `body_plain` is 3,000,002 characters. Step 5: `body_plain` (2,970,000 characters) starts `Café crème brûlée TC-GM29.` and `body_html` (4,200,000 characters) starts `<p>こんにちは TC-GM29</p>`. Neither contains `Ã` or `�`, and `attachments` = `[]`. Step 6: `mcp-qa.pdf` and `mcp-qa.csv` are both still listed, with `attachment_id`s. Charset fixture trashed and `{OUT_DIR}` deleted. The PR still went back to the Dev for code-review findings that this case doesn't exercise (fetch-failure reporting, concurrency, charset mislabels, the manifest omitting errors). See the PR #829 comment.

**Result** (2026-09-26, PR #829 round 2 at `04dd085`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **FAIL**. All 7 listed steps passed. Steps 1 and 3: `would be at least 6037989 characters`, returned without downloading. Steps 2 and 4: the same lengths as round 1, with no error keys. Step 5: clean iso-8859-1 and iso-2022-jp bodies. Step 6: PDF and CSV still listed. Step 7: `“Smart” – quotes`, `<p>Café “UTF-8”`, no C1 controls, no `Ã`/`â€`/`�`, no error keys. The case fails on an unlisted probe of the new pre-download check. `_deferred_body_bytes` treats `body.size` (bytes in the part's own charset) as a lower bound on serialized characters, which is false for UTF-16, UTF-32 and iso-2022-jp. An inserted single-part `text/plain; charset=utf-16` message with a 1,188,002-byte body decodes correctly to 594,000 characters, and written via `local_path` it is 612,717 characters. Without `local_path`, `get_message` still refuses it: `the response would be at least 1188002 characters, over the 1000000-character safety cap`. Sent back to the Dev on PR #829. All three inserted fixtures trashed and `{OUT_DIR}` deleted.

**Result** (2026-09-26, PR #829 round 3 at `dca6ce4`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS**. Scoped re-verification of the size-floor fix: steps 1, 3, 7 and 8 were re-run. Steps 2, 4, 5 and 6 are unaffected by the fix's diff and passed in round 2. Steps 1 and 3: `would be at least 6037989 characters`, so the floor still fires for the ASCII fixture. Step 7: `“Smart” – quotes` and `<p>Café “UTF-8”`, with no C1 controls, `Ã`/`â€`, `�` or error keys (decoding now goes through `_codec_for`). Step 8: the UTF-16 fixture returned **inline** (589,674 characters, no size-cap error). `body_plain` is 570,000 characters and starts `UTF-16 body line for TC-GM30.`, with no `�` and no error keys. Both inserted fixtures trashed and `{OUT_DIR}` deleted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 1: `get_message: the response would be at least 6037989 characters ... Pass local_path`, immediate. Step 2: manifest `{local_path, bytes_written: 6190675, message_id}`, file `message_{TEST_GMAIL_LARGE_ID}.json`; body_plain 3,000,002 / body_html 3,037,987 with expected prefixes, attachments [], no error keys. Step 3: same floor error naming get_thread. Step 4: thread_id matches, message_count 1, body_plain 3,000,002. Step 5: `Café crème brûlée TC-GM30.` / `<p>こんにちは TC-GM30</p>`, no Ã/�, attachments []. Step 6: PDF+CSV still listed (TC-GM28 call). Step 7: `“Smart” – quotes TC-GM30.` / `<p>Café “UTF-8” TC-GM30</p>`, no C1/Ã/â€/�, no error keys. Step 8: inline (589,673 chars, no size-cap error; Claude Code spilled it to a file), body_plain 570,000 chars starting `UTF-16 body line for TC-GM30.`, no �. Three inserted fixtures trashed, OUT_DIR deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness, default MAX_TOOL_RESPONSE_CHARS)** — step 1: `get_message: the response would be at least 6037989 characters ... Pass local_path`, 0.2 s. Step 2: manifest exactly {local_path, bytes_written 6190675, message_id}, file `message_{TEST_GMAIL_LARGE_ID}.json`; body_plain 3,000,002 / body_html 3,037,987 with the expected prefixes, attachments [], no error keys. Step 3: same floor error naming get_thread and local_path. Step 4: thread_id matches, message_count 1, body_plain 3,000,002. Step 5: `Café crème brûlée TC-GM30.` / `<p>こんにちは TC-GM30</p>`, no Ã/�, attachments []. Step 6: PDF+CSV listed with attachment_ids. Step 7: `“Smart” – quotes TC-GM30.` / `<p>Café “UTF-8” TC-GM30</p>`, no C1/Ã/â€/�, no error keys. Step 8: inline (589,711 chars, no cap error), body_plain 570,000 chars starting `UTF-16 body line for TC-GM30.`, no �, no error keys. Three inserted fixtures trashed; OUT_DIR deleted.

Write cases below marked "(direct harness)" ran on `h.py` with `GMAIL_SEND=direct` in the child env only (fresh stdio server from Aziz's worktree @ c106f956, legacy client, token = {QA}). Mode confirmed by TC-GM63 (first call of the batch) and the setup mode check.

---

### TC-GM32: Latin-1 body decodes correctly (seeded companion to TC-GM26)

**Background:** #792 closed with the finding that Gmail transcodes every text part's `body.data` to UTF-8 (see TC-GM26). The `latin1` fixture is a `charset=iso-8859-1` part that needs no setup script, so this case is a cheap regression check for the same behavior. Expected to **pass**.

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_LATIN1_ID}"`

**Checks**
- `body_plain` is `Café, niño, façade - ISO-8859-1 body (#792).` (ignore trailing whitespace)
- No mojibake (`CafÃ©`), no `�`, no `body_decode_errors` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — body_plain `Café, niño, façade - ISO-8859-1 body (#792).`, no mojibake, no error keys.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — `Café, niño, façade - ISO-8859-1 body (#792).`, no mojibake, no error keys.

---

### TC-GM46: `include_body: false` returns headers without body or attachments (issue #793)

**Background:** `include_body: false` fetches with Gmail's `format='metadata'`, which returns headers but no payload parts (confirmed live 2026-10-04). So the result omits attachment metadata as well as the body.

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `include_body: false`

**Checks**
- `id` is `{TEST_GMAIL_ATTACH_ID}`; `thread_id`, `snippet`, `label_ids`, `internal_date`, and a positive `size_estimate` are present
- `headers.subject` starts `[mcp-qa:`, `headers.from` contains `{SENDER}`, `headers.message_id` is non-empty
- No `body_plain`, `body_html`, `attachments`, `body_decode_errors`, `body_fetch_errors`, or `error` key

**Result** (2026-10-04, PR #885 round 1 at `47937d8`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS**. `id`, `thread_id`, `snippet` (`mcp-gee-sweet attachments fixture: a PDF and a CSV.`), `label_ids`, `internal_date` and `size_estimate` = 7893 present. `headers.subject` = `[mcp-qa:attachments] PDF + CSV`, `headers.from` = `{SENDER}`, `headers.message_id` non-empty. No body, attachment, error-list or `error` keys. The PR still went back to the Dev for code-review findings this case doesn't exercise; see the PR #885 comment.

**Result** (2026-10-04, PR #885 round 2 at `48bf23f`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS (regression)**. The output matches round 1 field for field. The fix's `metadataHeaders` filter can't be seen through shaping, so it was checked against the raw API instead (see TC-GM31's round 2 result).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — id, thread_id, snippet, label_ids, internal_date, size_estimate 7893; subject `[mcp-qa:attachments] PDF + CSV`, from {SENDER}, message_id set; no body/attachments/error keys.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — keys exactly headers/id/internal_date/label_ids/size_estimate (7893)/snippet/thread_id; subject `[mcp-qa:attachments] PDF + CSV`, from {SENDER}, message_id set; no body/attachment/error keys.

---

## `list_threads`

### TC-GM05: List the fixture threads

**Action**
1. `list_threads` with `query: "label:mcp-qa-fixture"`, `max_results: 50`

**Checks**
- `threads` includes `{TEST_THREAD_ID}` and `{TEST_GMAIL_BIG_THREAD_ID}`
- Every item has `id`; `snippet` and `history_id` keys are present
- No `next_page_token`, no `error` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — 17 threads including {TEST_THREAD_ID} and {TEST_GMAIL_BIG_THREAD_ID}; each has id, snippet, history_id; no token, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — 17 threads including {TEST_THREAD_ID} and {TEST_GMAIL_BIG_THREAD_ID}; each has id/snippet/history_id; no token, no error.

---

### TC-GM06: Invalid label filter returns API error

**Action**
1. `list_threads` with `label_ids: ["TOTALLY_INVALID_LABEL_XYZ"]`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "... Invalid label: TOTALLY_INVALID_LABEL_XYZ"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — `{"error": "... Invalid label: TOTALLY_INVALID_LABEL_XYZ"}`.

---

## `get_thread`

### TC-GM07: Fetch the thread fixture

**Action**
1. `get_thread` with `thread_id: "{TEST_THREAD_ID}"`

**Checks**
- `id` is `{TEST_THREAD_ID}`; `messages` has at least 3 entries
- Every message has `id`, `thread_id`, `label_ids`, `headers`, `body_plain`, `body_html`, and `attachments`, shaped like `get_message`
- No `error` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — id {TEST_THREAD_ID}, 5 messages (3 fixture + 2 trashed earlier-run replies), each with the get_message shape; no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — id {TEST_THREAD_ID}, 3 messages (earlier-run trashed replies are gone now), each with the get_message shape; no error.

---

### TC-GM08: Non-existent thread ID

**Action**
1. `get_thread` with `thread_id: "totally-invalid-thread-id-xyz"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "... Invalid id value"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — `{"error": "... Invalid id value"}`.

---

### TC-GM31: An over-cap thread returns the size-cap error, and `include_body: false` lists it (issue #793)

**Background:** the `over-cap-thread` fixture is 3 messages of ~400 KB each, which is over the default `MAX_TOOL_RESPONSE_CHARS` in full format but under it per message. The full fetch should refuse cleanly rather than drop the connection or truncate. Since #793, `include_body: false` fetches only metadata, which is small enough to list the thread's message IDs.

**Action**
1. `get_thread` with `thread_id: "{TEST_GMAIL_BIG_THREAD_ID}"`
2. `get_thread` with `thread_id: "{TEST_GMAIL_BIG_THREAD_ID}"`, `include_body: false`
3. `get_message` with `message_id` set to the first message ID from step 2

**Checks**
- Step 1: the tool call fails with an error containing `get_thread: the response is` and `safety cap`. The error suggests `include_body=False` followed by `get_message` on individual IDs. The session stays connected: the next call works.
- Step 1: no partial or truncated thread is returned
- Step 2: no `error`. `id` is `{TEST_GMAIL_BIG_THREAD_ID}`, and `messages` has 3 entries, each with `id`, `thread_id`, `snippet`, `label_ids`, `size_estimate`, and `headers` (`headers.subject` contains `[mcp-qa:over-cap-thread]`)
- Step 2: no message has a `body_plain`, `body_html`, or `attachments` key, and the whole response is a few KB, not ~1.2 MB
- Step 3: succeeds, with a `body_plain` that starts `mcp-gee-sweet over-cap-thread message`

**Result** (2026-10-04, PR #885 round 1 at `47937d8`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS**. Step 1: `get_thread: the response is 1275124 characters, over the 1000000-character safety cap`, with the hint naming `include_body=False` then `get_message` on individual IDs; no partial thread, and the next call worked. Step 2: no `error`, 3 messages, each with `id`, `thread_id`, `snippet`, `label_ids`, `size_estimate` (~412 KB each) and `headers` (subjects contain `[mcp-qa:over-cap-thread]`; `in_reply_to`/`references` chain correctly), no body or attachment keys; the response was about 3 KB. Step 3: run with `local_path` to keep ~425 KB out of the QA session's context (424,899 bytes written); `body_plain` starts `mcp-gee-sweet over-cap-thread message 1.`. The thread-level `snippet` is `null`, the same as the full format (`threads.get` returns none).

**Result** (2026-10-04, PR #885 round 2 at `48bf23f`, `mcp-gee-sweet-kit`, OAuth token with `gmail.modify`): **PASS**. Steps 1–3 matched round 1 exactly (1,275,124-character cap error with the `include_body=False` hint; 3 metadata-only messages; step 3 via `local_path`, 424,899 bytes). The `metadataHeaders` filter was checked with a fresh-interpreter raw `threads.get` on the same thread using this slot's token. Plain `format=metadata` returned 24,591 bytes and 88 headers (ARC-*, DKIM-Signature, Received, X-Gm-*, and others). `_get_format_kwargs(False)` returned 3,003 bytes and 19 headers, all from the shaped set (Date, From, In-Reply-To, Message-ID, References, Subject, To).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 1: tool error `get_thread: the response is 1275124 characters, over the 1000000-character safety cap`, hint names include_body=False then get_message; no partial thread; next call worked. Step 2: 3 metadata messages with id, thread_id, snippet, label_ids, size_estimate (~412 KB each), headers with `[mcp-qa:over-cap-thread]`; no body keys; ~3 KB. Step 3 (via local_path, 424,899 bytes): body_plain starts `mcp-gee-sweet over-cap-thread message 1.`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — step 1: tool error `get_thread: the response is 1275124 characters, over the 1000000-character safety cap`, hint names include_body=False then get_message; no partial thread; the next call worked. Step 2: no error, 3 messages with id/thread_id/snippet/label_ids/size_estimate (~412 KB)/headers containing `[mcp-qa:over-cap-thread]`, no body keys, 2,659 chars. Step 3 (via local_path, 424,899 bytes): body_plain starts `mcp-gee-sweet over-cap-thread message 1.`.

---

### TC-GM33: Thread order and reply headers

**Action**
1. `get_thread` with `thread_id: "{TEST_THREAD_ID}"`

Ignore any message whose `label_ids` includes `TRASH` (left by an earlier TC-GM43 or TC-GM67 run). Call the remaining three M1, M2, M3, identified by their body text in the checks below.

**Checks**
- Exactly 3 non-trashed messages, with non-decreasing `internal_date`. M2 and M3 can share a value (sent in the same second; seen live 2026-09-26), so the order is proven by the `in_reply_to` chain below, not by the timestamps.
- M1 `body_plain` starts `Sender opens the thread fixture (message 1).`; M2 starts `QA mailbox reply (thread fixture, message 2).`; M3 starts `Sender reply (thread fixture, message 3).`
- M1 and M3 `headers.from` contain `{SENDER}`; M2 `headers.from` contains `{QA}` and its `label_ids` includes `SENT`
- M1 `headers.in_reply_to` is `null`
- M2 `headers.in_reply_to` equals M1 `headers.message_id`
- M3 `headers.in_reply_to` equals M2 `headers.message_id`, and M3 `headers.references` contains both M1's and M2's `message_id`, in that order

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — ignoring 2 TRASH replies (earlier TC-GM43/67 runs), 3 messages M1/M2/M3 with expected bodies, non-decreasing internal_date (M2=M3); M1/M3 from {SENDER}, M2 from {QA} with SENT; M1 in_reply_to null; M2→M1, M3→M2; M3 references M1 then M2.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — 3 messages, none trashed; internal_date non-decreasing (M2=M3); bodies M1/M2/M3 as expected; M1/M3 from {SENDER}, M2 from {QA} with SENT; M1 in_reply_to null; M2→M1, M3→M2; M3 references M1 then M2.

---

## `list_labels`

### TC-GM09: List system and user labels

**Action**
1. `list_labels`

**Checks**
- Includes `INBOX`, `UNREAD`, `SENT`, `DRAFT`, `TRASH`, and `SPAM`, each with `type: "system"`
- Includes an entry with `name: "mcp-qa-fixture"`, `type: "user"`, and `id` equal to `{TEST_GMAIL_LABEL_ID}`
- Every item has `id`, `name`, `type`
- No `error` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — INBOX, UNREAD, SENT, DRAFT, TRASH, SPAM all `type: system`; `mcp-qa-fixture` is `type: user`, id `Label_1` = {TEST_GMAIL_LABEL_ID}; every item has id/name/type; no error. (Also served as the Gmail-scope check.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K on `kai-oauth`** — INBOX, UNREAD, SENT, DRAFT, TRASH, SPAM all type system; `mcp-qa-fixture` type user, id Label_1 = {TEST_GMAIL_LABEL_ID}; every item has id/name/type; no error.

---

### TC-GM10: (retired)

Retired by #822. The Gmail-scope failure path is covered deterministically by TC-I32 (`infra.md`), which uses a scope-less token copy. Don't reuse this ID.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ⏭️ SKIP — retired by #822 (covered by TC-I32 in infra.md).**

**Result (2026-12-05) ⏭️ SKIP — retired by #822 (covered by TC-I32).**

---

### TC-GM36: Add and remove a user label by ID ⚠️ destructive

Uses a throwaway, not a fixture: removing `mcp-qa-fixture` from a fixture would hide it from every read case.

**Action**
1. `send_message` with `to: "{QA+tc-gm36}"`, `subject: "[mcp-qa:tc-gm36] user label"`, `body: "mcp-gee-sweet TC-GM36"`. Record `id` as `{GM36_ID}`.
2. `modify_labels` with `message_id: "{GM36_ID}"`, `add_label_ids: ["{TEST_GMAIL_LABEL_ID}"]`
3. `modify_labels` with `message_id: "{GM36_ID}"`, `remove_label_ids: ["{TEST_GMAIL_LABEL_ID}"]`

**Checks**
- Step 2: `label_ids` includes `{TEST_GMAIL_LABEL_ID}`
- Step 3: `label_ids` no longer includes it
- No `error` field in any response

**Cleanup:** `trash_message` `{GM36_ID}`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — Label_1 added, then removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — Label_1 added (present in label_ids), then removed (absent); no errors. Trashed.

---

## `send_message`

### TC-GM11: Send to a plus-address ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm11}"`, `subject: "[mcp-qa:tc-gm11] send_message"`, `body: "mcp-gee-sweet TC-GM11"`. Record `id` as `{GM11_ID}`.
2. `list_messages` with `query: "subject:(mcp-qa tc-gm11)"`

**Checks**
- Step 1: returns `id`, `thread_id`, and `label_ids`, and `label_ids` includes `SENT`
- Step 2: `messages` includes `{GM11_ID}`
- No `error` field

**Cleanup:** `trash_message` `{GM11_ID}`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: `send_message` to {QA+tc-gm11} returned id, thread_id and label_ids including SENT; `list_messages("subject:(mcp-qa tc-gm11)")` found it. Trashed.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth), run from Aziz's session (Gmail send approved by the user for this pass): `send_message` to the QA plus-address returned id/thread_id with `SENT` in label_ids; `list_messages` found it; trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — sent message has SENT; list_messages finds it.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — id/thread_id/label_ids with SENT (`sent: true`); list_messages `subject:(mcp-qa tc-gm11)` finds it; no error. Trashed.

---

### TC-GM12: Invalid recipient returns an error

**Action**
1. `send_message` with `to: "not-an-email"`, `subject: "[mcp-qa:tc-gm12] invalid recipient"`, `body: "x"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception, and no `id`
- If it returns an `id` instead, record FAIL and trash that ID

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — under `confirm` the call fails at the draft step: `{"error": "<HttpError 400 ... /drafts ... Invalid To header>"}`, no `id`, no draft left (`list_drafts` for tc-gm12 empty).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `{"error": "<HttpError 400 ... messages/send ... Invalid To header>"}`, no id.

---

### TC-GM38: HTML body with attachments from both sources ⚠️ destructive ⚠️ local-filesystem

**Setup:** `printf 'name,qty\nwidget,3\n' > /tmp/mcp-qa-tc-gm38.csv` on the machine running the server.

**Action**
1. `send_message` with `to: "{QA+tc-gm38}"`, `subject: "[mcp-qa:tc-gm38] html + attachments"`, `body: "mcp-gee-sweet TC-GM38 plain"`, `body_html: "<p>mcp-gee-sweet <b>TC-GM38</b> html</p>"`, and `attachments`:
   - `{"local_path": "/tmp/mcp-qa-tc-gm38.csv", "mime_type": "text/csv"}`
   - `{"content_base64": "aGVsbG8gZnJvbSBUQy1HTTM4", "filename": "note.txt"}` (no `mime_type`; decodes to `hello from TC-GM38`)
2. `get_message` with the `id` from step 1

**Checks**
- Step 2: `body_plain` is `mcp-gee-sweet TC-GM38 plain`; `body_html` contains `<b>TC-GM38</b>`
- Step 2: `attachments` has exactly 2 entries: `filename: "mcp-qa-tc-gm38.csv"` (the file's own name, since no `filename` was passed) with `mime_type: "text/csv"`, and `filename: "note.txt"`
- Step 2: `note.txt`'s `mime_type` is `text/plain`, guessed from its extension since no `mime_type` was passed (#802; it was `application/octet-stream` before #896). TC-GM47 covers more extensions.

**Cleanup:** `trash_message` the step-1 `id`; delete `/tmp/mcp-qa-tc-gm38.csv`.

**Result (2026-10-06, PR #928 round 1) ✅ PASS**: via `mcp-gee-sweet-kit`. Both bodies matched. There were 2 attachments: `mcp-qa-tc-gm38.csv` (`text/csv`, 18 bytes, read through `_compose_raw`'s off-loop thread) and `note.txt`, whose `mime_type` was `text/plain`, guessed. The message was trashed and the local file deleted.

**Result (2026-10-07, PR #928 round 2) ✅ PASS**: via `mcp-gee-sweet-kit` at `1d3c7cf`. Both bodies matched. There were 2 attachments: `mcp-qa-tc-gm38.csv` (`text/csv`, 18 bytes) and `note.txt` (`text/plain`, guessed, 18 bytes). The message was trashed and the local file deleted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — body_plain/body_html match; attachments mcp-qa-tc-gm38.csv (text/csv, 18) and note.txt (text/plain, 18).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — body_plain `mcp-gee-sweet TC-GM38 plain`, body_html with `<b>TC-GM38</b>`; attachments exactly mcp-qa-tc-gm38.csv (text/csv, 18) and note.txt (text/plain, 18). Trashed; /tmp file deleted.

---

### TC-GM39: `cc` and `bcc` as lists ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm39}"`, `cc: ["{QA+tc-gm39-cc1}", "{QA+tc-gm39-cc2}"]`, `bcc: ["{QA+tc-gm39-bcc}"]`, `subject: "[mcp-qa:tc-gm39] cc and bcc lists"`, `body: "mcp-gee-sweet TC-GM39"`
2. `get_message` with the `id` from step 1

**Checks**
- `headers.cc` contains both cc addresses, comma-separated, and nothing else
- `headers.bcc` contains `{QA+tc-gm39-bcc}` (the sender's own copy keeps Bcc; TC-GM45 checks that the delivered copy doesn't)
- `headers.to` is `{QA+tc-gm39}`

**Cleanup:** `trash_message` the step-1 `id`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — cc lists both addresses; bcc kept on the sender's copy.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — to `{QA+tc-gm39}`; cc `{QA+tc-gm39-cc1}, {QA+tc-gm39-cc2}` only; bcc `{QA+tc-gm39-bcc}` on the sender copy. Trashed.

---

### TC-GM40: A newline in the subject is rejected (header injection) ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm40}"`, `subject: "[mcp-qa:tc-gm40] a\nBcc: {QA+tc-gm40-injected}"`, `body: "should not send"` (the `\n` is a real newline in the JSON string)
2. `send_message` with `to: "{QA+tc-gm40}"`, `subject: "[mcp-qa:tc-gm40] line one\nline two"`, `body: "should not send"`
3. `list_messages` with `query: "subject:(mcp-qa tc-gm40)"`, `include_spam_trash: true`

**Checks**
- Steps 1 and 2: each returns `{"error": "..."}` and no `id`. The error is the text of the exception Python's `email` package raises while the tool builds the message (`HeaderParseError` for step 1, `HeaderWriteError` for step 2); the exception class name isn't in it. On Python 3.13, step 1's error starts `header value appears to contain an embedded header:` and step 2's starts `folded header contains newline:`, each followed by the offending header.
- Step 3: `messages` is empty, so nothing was sent

**Cleanup:** none expected. If step 3 finds anything, record FAIL and trash it.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 1 `{"error": "header value appears to contain an embedded header: ..."}`, step 2 `{"error": "folded header contains newline: ..."}`, no ids; step 3 `list_messages(subject:(mcp-qa tc-gm40), include_spam_trash)` empty; no drafts either.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — step 1 `{"error": "header value appears to contain an embedded header: ..."}`, step 2 `{"error": "folded header contains newline: ..."}`, no ids; step 3 (include_spam_trash) 0 messages.

---

### TC-GM47: An attachment without `mime_type` gets its type from the filename extension (issue #802) ⚠️ destructive

**Background:** an attachment passed without `mime_type` used to go out as `application/octet-stream` whatever its name, so recipients' clients couldn't preview it. #802 guesses the type from the filename's extension, using Python's built-in table only, so the result doesn't depend on the server host's own MIME database. A compressed file (`.gz`) gets the compression type, not the type of what's inside it. PR #928 round 2 added two rules. A guessed `message/*` type (`.eml`, `.mht`) falls back to `application/octet-stream`, since base64, which every attachment uses, is forbidden on `message/rfc822`. A guessed `text/*` type gets `charset=utf-8` when its bytes are valid UTF-8, and falls back to `application/octet-stream` when they aren't. `get_message` doesn't show the charset, so that part is unit-tested only (`TestBuildRawMessageAttachments`).

**Action**
1. `send_message` with `to: "{QA+tc-gm47}"`, `subject: "[mcp-qa:tc-gm47] attachment mime guess"`, `body: "mcp-gee-sweet TC-GM47"`, and `attachments` (none has `mime_type`):
   - `{"content_base64": "JVBERi0xLjQK", "filename": "gm47.pdf"}`
   - `{"content_base64": "aGVsbG8=", "filename": "gm47.csv.gz"}`
   - `{"content_base64": "aGVsbG8=", "filename": "gm47.zzzunknown"}`
   - `{"content_base64": "aGVsbG8=", "filename": "gm47.png", "mime_type": "text/plain"}` (explicit type wins)
   - `{"content_base64": "RnJvbTogYUBleGFtcGxlLmNvbQ0KU3ViamVjdDogVEMtR000NyBpbm5lcg0KDQpoaQ0K", "filename": "gm47.eml"}` (a small RFC 822 message)
   - `{"content_base64": "aMOpbGxvCg==", "filename": "gm47.txt"}` (UTF-8 `héllo`)
2. `get_message` with the `id` from step 1

**Checks**
- Step 2: `attachments` has exactly 6 entries, with `mime_type` by filename:
  - `gm47.pdf` → `application/pdf`
  - `gm47.csv.gz` → `application/gzip`
  - `gm47.zzzunknown` → `application/octet-stream`
  - `gm47.png` → `text/plain`
  - `gm47.eml` → `application/octet-stream` (not `message/rfc822`)
  - `gm47.txt` → `text/plain`
- No `error` field

**Cleanup:** `trash_message` the step-1 `id`.

**Result (2026-10-06, PR #928 round 1) ✅ PASS (as written), with send-back findings out of scope for this case**: via `mcp-gee-sweet-kit`. The 4 attachments came back as `gm47.pdf` → `application/pdf`, `gm47.csv.gz` → `application/gzip`, `gm47.zzzunknown` → `application/octet-stream`, and `gm47.png` → `text/plain` (explicit wins), with no `error`. A probe in the same round showed two regressions the case's extensions don't reach. `fwd.eml` with no `mime_type` was guessed as `message/rfc822` but still built as a base64 `MIMEApplication`, which RFC 2046 §5.2.1 forbids. Python's parser decodes that payload to `None`. A UTF-8 `notes.txt` (`héllo`) was guessed as `text/plain` with no `charset`, so per RFC 2046 it reads as US-ASCII. Gmail accepted both. The part headers were confirmed by running the branch's `_build_raw_message` locally. Both messages were trashed.

**Result (2026-10-07, PR #928 round 2) ✅ PASS (as written), with a send-back finding out of scope for this case**: via `mcp-gee-sweet-kit`, after reconnecting to `1d3c7cf`. All 6 attachments came back as expected: `gm47.pdf` → `application/pdf`, `gm47.csv.gz` → `application/gzip`, `gm47.zzzunknown` → `application/octet-stream`, `gm47.png` → `text/plain` (explicit wins), `gm47.eml` → `application/octet-stream`, `gm47.txt` → `text/plain`. No `error`. A probe in the same round sent an explicit `mime_type` with one empty half: `"application/"` and `"/pdf"` passed `_attachment_part`'s malformed-type check, and Gmail stored them verbatim as the attachments' `mime_type` (`application/`, `/pdf`). Before #896 these became `application/octet-stream` and `application/pdf`. An explicit `message/rfc822` `fwd.eml` with an 8-bit UTF-8 body came back as `message/rfc822` (115 bytes). Both messages were trashed.

**Result (2026-10-07, PR #928 round 3) ✅ PASS**: via `mcp-gee-sweet-kit`, after reconnecting to `542f548`. All 6 attachments came back with the same `mime_type`s as round 2, with no `error`. Re-running round 2's probe, `send_message` with an explicit `mime_type` of `"application/"` and then `"/pdf"` each returned `{"error": "Attachment mime_type '...' isn't a type/subtype such as 'application/pdf'."}` and no `id`. A `list_messages` search with `include_spam_trash: true` found nothing sent. The TC-GM47 message was trashed.

**Result (2026-10-07, PR #928 after the `develop` merge `548e691`) ✅ PASS**: via `mcp-gee-sweet-kit`, after reconnecting to the merge, which brought in #925's OAuth re-authorization. All 6 attachments came back with the same `mime_type`s as before, with no `error`. The message was trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — all 6 MIME types as expected.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — pdf→application/pdf, csv.gz→application/gzip, zzzunknown→application/octet-stream, png(explicit)→text/plain, eml→application/octet-stream, txt→text/plain; no error. Trashed.

---

## `create_draft`

### TC-GM13: Create a draft ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm13}"`, `subject: "[mcp-qa:tc-gm13] draft"`, `body: "mcp-gee-sweet TC-GM13"`. Record `id` as `{GM13_DRAFT_ID}`.
2. `get_message` with `message_id` set to `message.id` from step 1

**Checks**
- Step 1: returns `id` and `message.id`, no `error`
- Step 2: `label_ids` includes `DRAFT` and not `SENT`

**Cleanup:** TC-GM15 sends this draft. If TC-GM15 isn't run, `delete_draft` it.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — returned draft `id` and `message.id`, no error; `get_message` label_ids `["DRAFT"]` (no SENT). Deleted (TC-GM15 not runnable here).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — returned draft id and message.id, no error; get_message label_ids `[DRAFT]` (no SENT). Sent by TC-GM15.

---

### TC-GM14: Invalid attachment shape

**Action**
1. `create_draft` with `to: "{QA+tc-gm14}"`, `subject: "[mcp-qa:tc-gm14] bad attachment"`, `body: "x"`, `attachments: [{}]`

**Checks**
- Returns `{"error": "..."}` that mentions `local_path` and `content_base64`, and no draft `id`

**Result (2026-10-06, PR #928 round 1) ✅ PASS (regression, error now raised inside `_compose_raw`'s thread)**: returned `{"error": "Each attachment needs either local_path or content_base64 (plus optional filename and mime_type)."}`, with no draft `id`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "Each attachment needs either local_path or content_base64 (plus optional filename and mime_type)."}`, no draft id.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `{"error": "Each attachment needs either local_path or content_base64 (plus optional filename and mime_type)."}`, no draft id.

---

### TC-GM41: Draft with HTML and an attachment survives `send_draft` ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm41}"`, `subject: "[mcp-qa:tc-gm41] draft round trip"`, `body: "mcp-gee-sweet TC-GM41 plain"`, `body_html: "<p>mcp-gee-sweet <i>TC-GM41</i></p>"`, `attachments: [{"content_base64": "VEMtR000MSBhdHRhY2htZW50", "filename": "gm41.txt", "mime_type": "text/plain"}]`
2. `get_message` with `message_id` set to `message.id` from step 1. Record its `attachments`.
3. `send_draft` with `draft_id` from step 1
4. `get_message` with the `id` from step 3

**Checks**
- Step 2: one attachment, `filename: "gm41.txt"`, `mime_type: "text/plain"`
- Step 4: `label_ids` includes `SENT`, not `DRAFT`
- Step 4: `body_plain` and `body_html` match step 2's
- Step 4: the attachment's `filename`, `mime_type`, and `size` equal step 2's

**Cleanup:** `trash_message` the step-3 `id`.

**Result (2026-10-06, PR #928 round 1) ✅ PASS (regression, `create_draft`/`send_draft` via `_compose_raw` and `_message_summary`)**: step 2 had one attachment, `gm41.txt` (`text/plain`, 18 bytes), and `label_ids` `DRAFT`. `send_draft` returned `id`, `thread_id`, and `label_ids` (`SENT`, no `DRAFT`). Step 4's bodies and attachment `filename`/`mime_type`/`size` equal step 2's. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — sent copy's bodies and attachment equal the draft's; SENT, no DRAFT.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — draft has one gm41.txt (text/plain, 18); sent copy SENT without DRAFT; body_plain, body_html and attachment filename/mime_type/size equal the draft's. Trashed.

---

## `send_draft`

### TC-GM15: Send an existing draft ⚠️ destructive

**Setup:** `{GM13_DRAFT_ID}` from TC-GM13

**Action**
1. `send_draft` with `draft_id: "{GM13_DRAFT_ID}"`
2. `get_message` with the `id` from step 1
3. `send_draft` with `draft_id: "{GM13_DRAFT_ID}"` again

**Checks**
- Step 1: returns `id`, `thread_id`, `label_ids`, and `label_ids` includes `SENT`
- Step 2: `label_ids` doesn't include `DRAFT`; `headers.subject` is `[mcp-qa:tc-gm13] draft`
- Step 3: returns `{"error": "..."}`. The draft is gone.

**Cleanup:** `trash_message` the step-1 `id`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — fresh draft; send_draft gave SENT, subject matched; second send_draft returned a 404 error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — send_draft on the TC-GM13 draft: id, thread_id, label_ids `UNREAD, SENT, INBOX`, `sent: true`; get_message no DRAFT, subject `[mcp-qa:tc-gm13] draft`; second send_draft → `{"error": "<HttpError 404 ... drafts/send ... not found>"}`. Trashed.

---

### TC-GM16: Non-existent draft

**Action**
1. `send_draft` with `draft_id: "totally-invalid-draft-id-xyz"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "<HttpError 404 ... drafts/totally-invalid-draft-id-xyz ... not found>", "draft_id": ...}`, no exception (confirm path reads the draft before asking).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `{"error": "<HttpError 404 ... drafts/send ... not found>"}`, no exception.

---

## `list_drafts`, `get_draft`, `update_draft`, `delete_draft`

None of these sends mail. Each case checks that afterwards with `list_messages` on `query: "in:sent subject:\"[mcp-qa:tc-gmNN]\""`, which must return no messages.

### TC-GM48: List drafts with a query and pagination (issue #1205) ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm48}"`, `cc: "{QA+tc-gm48-cc}"`, `subject: "[mcp-qa:tc-gm48] first"`, `body: "mcp-gee-sweet TC-GM48 first"`. Record it as `{GM48_A}`.
2. `create_draft` with `to: "{QA+tc-gm48}"`, `subject: "[mcp-qa:tc-gm48] second"`, `body: "mcp-gee-sweet TC-GM48 second"`. Record it as `{GM48_B}`.
3. `list_drafts` with `query: "subject:\"[mcp-qa:tc-gm48]\""`
4. `list_drafts` with the same `query` and `max_results: 1`
5. `list_drafts` with the same `query`, `max_results: 1`, and `page_token` from step 4

**Checks**
- Step 3: `drafts` has exactly two entries, with `id`s `{GM48_A}.id` and `{GM48_B}.id`
- Step 3: `{GM48_A}`'s entry is `{id, message}`, where `message` equals `get_draft` with `draft_id: "{GM48_A}.id"` and `include_body: false`'s `message`: `id` and `thread_id` equal to step 1's `message.id` and `message.thread_id`, `headers.to` containing `{QA+tc-gm48}`, `headers.cc` containing `{QA+tc-gm48-cc}`, `headers.subject: "[mcp-qa:tc-gm48] first"`, a `headers.date`, and a non-empty `snippet`. No header outside get_message's set (e.g. `received`) appears.
- Step 4: one draft and a `next_page_token`
- Step 5: one draft, not the one from step 4
- No mail was sent

**Cleanup:** `delete_draft` both drafts.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth, QA mailbox). Step 3 listed both drafts, newest first; `{GM48_A}`'s entry had matching `message_id`/`thread_id`, `to`, `cc`, `subject`, `date`, and `snippet`, and `{GM48_B}`'s `cc` was null. Steps 4 and 5 each returned one different draft. API quirk, not a defect: with `max_results: 1`, Gmail reported `result_size_estimate: 201` and still returned a `next_page_token` on step 5's last real page. Following it returned `drafts: []`. No mail sent; both drafts deleted.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 2 @ f25464d2**
`sky` (OAuth). Rerun for the new `{id, message}` shape. Step 3: `{GM48_A}`'s `message` was identical to `get_draft(include_body=false)`'s, with matching `id`/`thread_id`, `to`, `cc`, `subject`, `date`, and `snippet`. No header outside the shaped set (no `received`). Steps 4 and 5 each returned one different draft, with the same `result_size_estimate: 201` / trailing `next_page_token` quirk as round 1. No mail sent; drafts deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 3: exactly the two drafts (newest first); A's entry `{id, message}` identical to `get_draft(include_body=false)`'s message (id/thread_id = step 1's, to, cc, subject, date, snippet; no extra headers). Step 4: one draft + `next_page_token`; step 5: the other draft (Gmail again returned a trailing token, the known API quirk). No mail sent; drafts deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness, GMAIL_SEND unset)** — step 3: exactly the two drafts; A's entry `{id, message}`, message identical to `get_draft(include_body=false)`'s (id/thread_id = step 1's, to `{QA+tc-gm48}`, cc `{QA+tc-gm48-cc}`, subject, date, snippet; headers only get_message's set). Step 4: one draft + next_page_token; step 5: the other draft (Gmail again returned a trailing token, the known API quirk). No mail sent (`in:sent` 0); both deleted.

---

### TC-GM49: `get_draft` has the same shape as `get_message` (issue #1205) ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm49}"`, `subject: "[mcp-qa:tc-gm49] get"`, `body: "mcp-gee-sweet TC-GM49 plain"`, `body_html: "<p>mcp-gee-sweet <b>TC-GM49</b></p>"`, `attachments: [{"content_base64": "VEMtR000OSBhdHRhY2htZW50", "filename": "gm49.txt"}]`
2. `get_draft` with `draft_id` from step 1
3. `get_message` with `message_id` set to step 1's `message.id`
4. `get_draft` with the same `draft_id` and `include_body: false`
5. `get_draft` with the same `draft_id` and `local_path` set to a new scratch directory ending in `/`

**Checks**
- Step 2: `id` is step 1's `id`. `message` equals step 3's result, except each attachment's `attachment_id` (Gmail issues a fresh one on every fetch)
- Step 2: `message.attachments` is one entry, `gm49.txt`, `text/plain`, size 18; `message.label_ids` includes `DRAFT`
- Step 4: `message.headers.subject` is `[mcp-qa:tc-gm49] get`; `message` has no `body_plain`, `body_html`, or `attachments`
- Step 5: returns `local_path`, `draft_id`, and `bytes_written`; the file `draft_<id>.json` in that directory holds step 2's result
- No mail was sent

**Cleanup:** `delete_draft` the draft; remove the scratch directory.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth). Step 2 matched step 3 field for field except `attachment_id`, with `gm49.txt` `text/plain` size 18, `DRAFT` label, and both bodies. Step 4 had headers only. Step 5 wrote `draft_<id>.json` (1165 bytes) holding step 2's subject, both bodies, and the attachment. No mail sent; draft deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 2 message equals step 3's except attachment_id; `gm49.txt` text/plain 18, DRAFT label. Step 4 headers only. Step 5 wrote `draft_<id>.json` (1164 bytes) holding step 2's result. No mail sent; draft and scratch dir deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — step 2 id = step 1's; message equals get_message's except attachment_id; gm49.txt text/plain 18; DRAFT label. Step 4: subject `[mcp-qa:tc-gm49] get`, no body/attachments keys. Step 5: `{bytes_written, draft_id, local_path}`, file `draft_<id>.json` holds step 2's result. No mail sent; draft and scratch dir deleted.

---

### TC-GM50: `update_draft` replaces content and keeps the draft ID (issue #1205) ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm50}"`, `cc: "{QA+tc-gm50-cc}"`, `subject: "[mcp-qa:tc-gm50] before"`, `body: "mcp-gee-sweet TC-GM50 before"`, `body_html: "<p>before</p>"`, `attachments: [{"content_base64": "VEMtR001MA==", "filename": "gm50.txt"}]`. Record `id` as `{GM50_ID}` and `message.id` as `{GM50_OLD_MID}`.
2. `update_draft` with `draft_id: "{GM50_ID}"`, `to: ["{QA+tc-gm50-new}"]`, `subject: "[mcp-qa:tc-gm50] after"`, `body: "mcp-gee-sweet TC-GM50 after"`
3. `get_draft` with `draft_id: "{GM50_ID}"`
4. `get_message` with `message_id: "{GM50_OLD_MID}"`
5. `list_drafts` with `query: "subject:\"[mcp-qa:tc-gm50]\""`

**Checks**
- Step 2: `id` is `{GM50_ID}`; `message.id` differs from `{GM50_OLD_MID}`
- Step 3: `headers.to` is `{QA+tc-gm50-new}`, `headers.subject` is `[mcp-qa:tc-gm50] after`, `headers.cc` is null, `body_plain` is `mcp-gee-sweet TC-GM50 after`, `body_html` is null, `attachments` is empty
- Step 4: returns `{"error": "..."}` (the old message is gone)
- Step 5: one draft, with `id` `{GM50_ID}`
- No mail was sent

**Cleanup:** `delete_draft` `{GM50_ID}`.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth). Step 2 kept the draft ID with a new `message.id`. Step 3 had the new `to` and subject, `cc` null, the new `body_plain`, `body_html` null, and `attachments: []`. Step 4 returned a 404 `{"error"}`. Step 5 listed exactly `{GM50_ID}`. The updated message kept the original `thread_id` (update_draft passes it back), which is expected. No mail sent; draft deleted.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 2 @ f25464d2**
`sky` (OAuth). Regression rerun after the compose rework, checking steps 2–4. Same outcome as round 1: new `to` and subject, `cc` and `body_html` null, `attachments: []`, and the old message a 404. No mail sent; draft deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — same draft id, new message.id; get_draft: to `+tc-gm50-new`, subject `after`, cc null, new body_plain, body_html null, attachments []; old message 404; list_drafts exactly that draft. No mail sent; deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — same draft id, new message.id; get_draft: to `{QA+tc-gm50-new}`, subject `[mcp-qa:tc-gm50] after`, cc null, body_plain `mcp-gee-sweet TC-GM50 after`, body_html null, attachments []; old message → 404 `{"error"}`; list_drafts exactly that draft. No mail sent; deleted.

---

### TC-GM51: `update_draft` with `keep_attachments` (issue #1205) ⚠️ destructive

**Action**
1. `create_draft` with `to: "{QA+tc-gm51}"`, `subject: "[mcp-qa:tc-gm51] keep"`, `body: "mcp-gee-sweet TC-GM51 before"`, `attachments: [{"content_base64": "VEMtR001MSBrZXB0", "filename": "kept.txt"}]`
2. `update_draft` with `draft_id` from step 1, `to: "{QA+tc-gm51}"`, `subject: "[mcp-qa:tc-gm51] keep"`, `body: "mcp-gee-sweet TC-GM51 after"`, `attachments: [{"content_base64": "VEMtR001MSBuZXc=", "filename": "new.txt"}]`, `keep_attachments: true`
3. `get_draft` with the same `draft_id`

**Checks**
- Step 3: `attachments` is `kept.txt` (size 12) then `new.txt` (size 11)
- Step 3: `body_plain` is `mcp-gee-sweet TC-GM51 after`
- No mail was sent

**Cleanup:** `delete_draft` the draft.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth). Step 3: `attachments` was `kept.txt` (12) then `new.txt` (11), and `body_plain` was the new text. Extra, outside the case: 12 MB and 18 MB `application/octet-stream` attachments on script-made drafts also survived `keep_attachments: true`, so re-sending kept bytes inline in `raw` isn't size-limited below Gmail's 25 MB attachment cap. No mail sent; drafts deleted.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 2 @ f25464d2**
`sky` (OAuth). Regression rerun: `kept.txt` (12) then `new.txt` (11), new `body_plain`. Extra: `update_draft` on `totally-invalid-draft-id-xyz` with `attachments: [{"local_path": <missing file>}]` returned the `No such file or directory` error, not the 404, so new attachments are read before any API call. No mail sent; draft deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — attachments `kept.txt` (12) then `new.txt` (11); body_plain `mcp-gee-sweet TC-GM51 after`. No mail sent; deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — attachments kept.txt (12) then new.txt (11); body_plain `mcp-gee-sweet TC-GM51 after`. No mail sent; deleted.

---

### TC-GM52: An updated reply draft stays in its thread (issue #1205) ⚠️ destructive

No tool creates a reply draft yet (#1081 will), so the setup makes one with the Gmail API directly.

**Setup**
1. `get_message` with `message_id: "{TEST_GMAIL_REPLYTO_ID}"` and `include_body: false`. Record `thread_id` as `{GM52_THREAD}` and `headers.message_id` as `{GM52_MID}`.
2. From the worktree under test, run `uv run python3 -c "..."` with `mcp_gee_sweet.auth._oauth_creds()` and `googleapiclient.discovery.build("gmail", "v1", ...)`: `users().drafts().create(userId="me", body={"message": {"raw": mcp_gee_sweet.tools.gmail._build_raw_message(to="{QA+tc-gm52}", subject="Re: [mcp-qa:tc-gm52] reply draft", body="before", in_reply_to="{GM52_MID}", references="{GM52_MID}"), "threadId": "{GM52_THREAD}"}})`. Record the draft `id` as `{GM52_ID}`. Its `message.threadId` must be `{GM52_THREAD}`.

**Action**
1. `update_draft` with `draft_id: "{GM52_ID}"`, `to: "{QA+tc-gm52-new}"`, `subject: "Re: [mcp-qa:tc-gm52] reply draft"`, `body: "mcp-gee-sweet TC-GM52 after"`
2. `get_draft` with `draft_id: "{GM52_ID}"`
3. `get_thread` with `thread_id: "{GM52_THREAD}"` and `include_body: false`

**Checks**
- Step 1: `id` is `{GM52_ID}`; `message.thread_id` is `{GM52_THREAD}`
- Step 2: `headers.in_reply_to` and `headers.references` are `{GM52_MID}`; `headers.to` is `{QA+tc-gm52-new}`
- Step 3: `messages` includes step 1's `message.id`
- The fixture message `{TEST_GMAIL_REPLYTO_ID}` is unchanged, and no mail was sent

**Cleanup:** `delete_draft` `{GM52_ID}`.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth). Setup's draft landed in `{GM52_THREAD}`. Step 1 kept the ID and thread. Step 2 had `in_reply_to`/`references` equal to `{GM52_MID}` and the new `to`. Step 3's thread included the updated message. The fixture kept `Label_1` and `INBOX`. Observation: Gmail kept the draft in the thread even though its subject (`Re: [mcp-qa:tc-gm52] …`) doesn't match the thread's (`[mcp-qa:reply-to] …`), so for drafts the threadId alone was enough here. No mail sent; draft deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — setup draft (script from Aziz's worktree) landed in the reply-to fixture's thread. update_draft kept id and thread_id; get_draft in_reply_to/references = fixture's message_id, to `+tc-gm52-new`; get_thread lists the updated message. Fixture labels unchanged (`Label_1, INBOX`). No mail sent; deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness; setup draft via raw API from Aziz's worktree)** — setup draft landed in the reply-to fixture's thread. update_draft kept id and thread_id; get_draft in_reply_to and references = fixture's message_id, to `{QA+tc-gm52-new}`; get_thread lists the updated message. Fixture labels unchanged (Label_1, INBOX). No mail sent; deleted.

---

### TC-GM53: `delete_draft` removes the draft for good (issue #1205) ⚠️ destructive

**Playwright: required** (step 7, signed into the QA mailbox `{QA}`)

**Action**
1. `create_draft` with `to: "{QA+tc-gm53}"`, `subject: "[mcp-qa:tc-gm53] delete"`, `body: "mcp-gee-sweet TC-GM53"`. Record `id` as `{GM53_ID}`.
2. `delete_draft` with `draft_id: "{GM53_ID}"`
3. `get_draft` with `draft_id: "{GM53_ID}"`
4. `list_drafts` with `query: "subject:\"[mcp-qa:tc-gm53]\""`
5. `delete_draft` with `draft_id: "{GM53_ID}"` again
6. `get_draft`, `update_draft` (`to: "{QA+tc-gm53}"`, `subject: "[mcp-qa:tc-gm53] x"`, `body: "x"`), and `delete_draft`, each with `draft_id: "totally-invalid-draft-id-xyz"`
7. Playwright: open the QA mailbox's Gmail Drafts folder and search `subject:"[mcp-qa:tc-gm53]"`

**Checks**
- Step 2: returns `{"id": "{GM53_ID}", "action": "deleted"}`
- Steps 3 and 5: each returns `{"error": "..."}`
- Step 4: `drafts` is empty
- Step 6: each returns `{"error": "..."}`, not a tool exception; step 6's `update_draft` creates no draft (re-run step 4's query with `[mcp-qa:tc-gm53] x`: empty)
- Step 7: no matching draft, and none in Trash either
- No mail was sent

**Cleanup:** none.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 1 @ 99acc3e8**
`sky` (OAuth). Playwright sign-in check passed (fixture doc title matched; Gmail tab titled for the QA mailbox). Step 2 returned `{"id", "action": "deleted"}`. Steps 3 and 5 returned 404 `{"error"}`s, and step 4 was empty. Step 6: all three returned 404 `{"error"}`s, the `update_draft` one from its `format=metadata` pre-fetch, so nothing was written, and the `[mcp-qa:tc-gm53] x` query was empty. Step 7: the Drafts search showed "No messages matched your search". The Trash search pane had no result rows, though the snapshot showed no explicit empty-state text, so `list_messages(in:trash subject:"[mcp-qa:tc-gm53]", include_spam_trash=true)` confirmed it was empty. No mail sent (`in:sent newer_than:1d` empty).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — step 2 `{"id": ..., "action": "deleted"}`; steps 3 and 5 404 `{"error"}`; step 4 empty; step 6 get/update/delete on the invalid id each a 404 `{"error"}` (update from its metadata pre-fetch), and the `[mcp-qa:tc-gm53] x` query was empty. Step 7 (playwright-4, Gmail tab titled for {QA}): `in:drafts subject:"[mcp-qa:tc-gm53]"` showed "No messages matched your search"; Trash checked via `list_messages(in:trash ..., include_spam_trash)` = empty. Screenshot `E/shots/2026-11-08-tc-gm53.png`. No mail sent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness + QA browser)** — step 2 `{"id": ..., "action": "deleted"}`; steps 3 and 5 404 `{"error"}`; step 4 empty; step 6 get/update/delete on the invalid id each a 404 `{"error"}`, and the `[mcp-qa:tc-gm53] x` query was empty. Step 7 (own tab, account check passed; Gmail tab titled `kevin@... - MCPSuite Mail` = {QA}): `in:drafts subject:"[mcp-qa:tc-gm53]"` → "No messages matched your search"; `in:trash` same search → "No messages matched". URL-verified captures `K/shots/tc-gm53.png`, `tc-gm53-trash.png`. No mail sent (`in:sent` 0).

Confirmation cases below marked "(confirm harness)" ran on `h.py` with `GMAIL_SEND` unset (removed from the child env; not in either `.env`), legacy client unless stated, scripted `elicitation_callback` per the section.

---

### TC-GM54: `update_draft` keeps a non-ASCII From name on both paths (issue #1205, PR #1227 QA round 1) ⚠️ destructive

No tool sets a draft's From, so the setup makes the drafts with the Gmail API directly, the way TC-GM52 does.

**Setup**
1. From the worktree under test, run `uv run python3 -c "..."` with `mcp_gee_sweet.auth._oauth_creds()` and `googleapiclient.discovery.build("gmail", "v1", ...)`. Create two drafts with `users().drafts().create(userId="me", body={"message": {"raw": <raw>}})`, where `<raw>` is the base64url of `From: =?utf-8?b?Sm9zw6kgUMOpcmV6?= <{QA}>\r\nTo: {QA+tc-gm54}\r\nSubject: [mcp-qa:tc-gm54] <a or b>\r\n\r\nbefore\r\n` (the encoded word is `José Pérez`). Record the ids as `{GM54_A}` and `{GM54_B}`.
2. `get_draft` with `draft_id: "{GM54_A}"` and `include_body: false`. Record `message.headers.from` as `{GM54_FROM}`; it names `José Pérez` and `{QA}`.

**Action**
1. `update_draft` with `draft_id: "{GM54_A}"`, `to: "{QA+tc-gm54}"`, `subject: "[mcp-qa:tc-gm54] a"`, `body: "mcp-gee-sweet TC-GM54 a"`
2. `update_draft` with `draft_id: "{GM54_B}"`, `to: "{QA+tc-gm54}"`, `subject: "[mcp-qa:tc-gm54] b"`, `body: "mcp-gee-sweet TC-GM54 b"`, `keep_attachments: true`
3. `get_draft` with `draft_id: "{GM54_A}"` and `include_body: false`
4. `get_draft` with `draft_id: "{GM54_B}"` and `include_body: false`

**Checks**
- Steps 3 and 4: `message.headers.from` equals `{GM54_FROM}`: display name `José Pérez`, address `{QA}`. Not the account's default name.
- No mail was sent

**Cleanup:** `delete_draft` both drafts.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 2 @ f25464d2**
`sky` (OAuth). `{GM54_FROM}` was `"José Pérez" <{QA}>`. Steps 3 and 4 both returned exactly that, so both the metadata path and the `keep_attachments` raw path kept it. Round 1 @ 99acc3e8 had replaced it with the account default on the metadata path. No mail sent; drafts deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — {GM54_FROM} = `"José Pérez" <{QA}>`; after update (metadata path and keep_attachments path) both drafts return exactly that From. No mail sent; deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — {GM54_FROM} = `"José Pérez" <{QA}>`; after update both the metadata path (A) and the keep_attachments path (B) return exactly that From. No mail sent; deleted.

---

### TC-GM55: `keep_attachments` keeps an inline image inline with the new HTML (issue #1205, PR #1227 QA round 1) ⚠️ destructive

**Setup**
1. In a fresh interpreter (as in TC-GM54), build `multipart/related` holding `text/html` `<p>before <img src="cid:gm55@mcp-qa"></p>` and an `image/png` part with `Content-ID: <gm55@mcp-qa>`, `Content-Disposition: inline`, and no filename (any small PNG bytes). Wrap it as `multipart/alternative[text/plain "before", related]`, set `To: {QA+tc-gm55}` and `Subject: [mcp-qa:tc-gm55] inline`, and create it with `users().drafts().create`. Record the id as `{GM55_ID}`.
2. `get_draft` with `draft_id: "{GM55_ID}"`. Record `message.attachments`: one nameless `image/png` entry.

**Action**
1. `update_draft` with `draft_id: "{GM55_ID}"`, `to: "{QA+tc-gm55}"`, `subject: "[mcp-qa:tc-gm55] inline"`, `body: "mcp-gee-sweet TC-GM55 after"`, `body_html: "<p>after <img src=\"cid:gm55@mcp-qa\"></p>"`, `keep_attachments: true`
2. `get_draft` with `draft_id: "{GM55_ID}"`
3. In the same fresh interpreter, `users().drafts().get(userId="me", id="{GM55_ID}", format="raw")` and parse the raw message

**Checks**
- Step 2: `message.body_plain` is `mcp-gee-sweet TC-GM55 after`; `message.body_html` contains `after`; `message.attachments` is one nameless `image/png` entry of the same size as in Setup step 2
- Step 3: the MIME tree is `multipart/alternative[text/plain, multipart/related[text/html, image/png]]`, and the image part keeps `Content-ID: <gm55@mcp-qa>`
- No mail was sent

**Cleanup:** `delete_draft` `{GM55_ID}`.

**Result (2026-10-25) ✅ PASS — PR #1227 QA round 2 @ f25464d2**
`sky` (OAuth). Setup step 2 listed one nameless `image/png` of size 70. Step 2: the new `body_plain`, `body_html` `<p>after <img src="cid:gm55@mcp-qa"></p>`, and one nameless `image/png` of size 70. Step 3's tree was `multipart/alternative[text/plain, multipart/related[text/html, image/png Content-ID=<gm55@mcp-qa>]]`. No mail sent; draft deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — setup: one nameless image/png size 70. After update: new body_plain, body_html `<p>after <img src="cid:gm55@mcp-qa"></p>`, one nameless image/png size 70. Raw tree `multipart/alternative[text/plain, multipart/related[text/html, image/png Content-ID=<gm55@mcp-qa>]]`. No mail sent; deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (harness)** — setup: one nameless image/png size 70. After update: body_plain `mcp-gee-sweet TC-GM55 after`, body_html `<p>after <img src="cid:gm55@mcp-qa"></p>`, one nameless image/png size 70. Raw tree `multipart/alternative[text/plain, multipart/related[text/html, image/png Content-ID=<gm55@mcp-qa>]]`. No mail sent; deleted.

---

## `reply_to_message`

### TC-GM17: Reply in-thread with correct threading headers ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm17}"`, `subject: "[mcp-qa:tc-gm17] reply original"`, `body: "mcp-gee-sweet TC-GM17 original"`. Record `id` as `{GM17_ORIG}`.
2. `get_message` with `message_id: "{GM17_ORIG}"`. Record `headers.message_id` as `{GM17_MID}`.
3. `reply_to_message` with `message_id: "{GM17_ORIG}"`, `body: "mcp-gee-sweet TC-GM17 reply"`
4. `get_message` with the `id` from step 3

**Checks**
- Step 3: `thread_id` equals `{GM17_ORIG}`'s `thread_id`
- Step 3: no `warning` field. One appears only when the mailbox's own addresses couldn't be looked up (#802), which a healthy token never hits; the failure path is unit-tested only.
- Step 4: `headers.in_reply_to` equals `{GM17_MID}`, and `headers.references` ends with `{GM17_MID}`
- Step 4: `headers.subject` is exactly `Re: [mcp-qa:tc-gm17] reply original` (one `Re: `)
- Step 4: `headers.to` is `{QA+tc-gm17}` (a reply to your own sent message goes to its original `To`, per TC-GM24)

**Cleanup:** `trash_message` `{GM17_ORIG}` and the step-3 `id`.

**Result (2026-10-06, PR #928 round 1) ✅ PASS**: via `mcp-gee-sweet-kit`. Step 3's `thread_id` equals the original's, and there was no `warning` field. Step 4: `in_reply_to` and `references` are both the original's Message-ID, the subject is `Re: [mcp-qa:tc-gm17] reply original` (one `Re: `), and `to` is the `+tc-gm17` address. Both messages were trashed.

**Result (2026-10-07, PR #928 round 2) ✅ PASS**: via `mcp-gee-sweet-kit` at `1d3c7cf`, run right after `refresh_cache()` with no arguments (which now also clears the cached own-address set), so the reply re-read the send-as aliases. `refresh_cache` returned `{"invalidated": "all"}`. Step 3's `thread_id` equals the original's, and there was no `warning` field. Step 4: `in_reply_to` and `references` are the original's Message-ID, the subject is `Re: [mcp-qa:tc-gm17] reply original`, and `to` is the `+tc-gm17` address. Both messages were trashed.

**Result (2026-10-07, PR #928 after the `develop` merge `548e691`) ✅ PASS**: via `mcp-gee-sweet-kit`, run right after `refresh_cache()` (`{"invalidated": "all"}`) on the merged code. The reply has the original's `thread_id` and no `warning`. `in_reply_to` and `references` are the original's Message-ID, the subject is `Re: [mcp-qa:tc-gm17] reply original`, and `to` is the `+tc-gm17` address. Both messages were trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — same thread_id, no warning; In-Reply-To and References = original's Message-ID; one "Re: "; to is +tc-gm17.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — reply thread_id = original's; no warning; in_reply_to = original's Message-ID, references ends with it; subject `Re: [mcp-qa:tc-gm17] reply original`; to `{QA+tc-gm17}`. Both trashed.

---

### TC-GM18: Reply to non-existent message

**Action**
1. `reply_to_message` with `message_id: "totally-invalid-message-id-xyz"`, `body: "hi"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "<HttpError 400 ... Invalid id value>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `{"error": "<HttpError 400 ... Invalid id value>"}`.

---

### TC-GM23: Reply goes to the original's Reply-To, not its From (issue #791) ⚠️ destructive ⚠️ requires-oauth

**Background:** `reply_to_message` used to always reply to `From`, so mail with a `Reply-To` (mailing lists, support desks, no-reply senders) got the reply at the wrong address. #791 resolves `Reply-To` over `From`, like a standard mail client. This reproduces the defect without mailing anyone outside the QA mailbox: the original is *inserted* (not sent) with a fake `From` and a `Reply-To` pointing at a plus-address of the QA mailbox itself.

**Setup:** there's no tool for inserting a message, so insert the fixture with a scratch script from the checkout under test, using the same OAuth token as the server under test (its saved scopes must include `gmail.modify`). Replace `<mailbox>` with the QA mailbox address, e.g. `qa@example.com` → `qa+tc-gm23@example.com`:

```bash
uv run python3 -c "
import base64
from email.mime.text import MIMEText
from googleapiclient.discovery import build
from mcp_gee_sweet.auth import _oauth_creds
m = MIMEText('mcp-gee-sweet TC-GM23 fixture')
m['From'] = 'No Reply <noreply@example.invalid>'
m['Reply-To'] = '<mailbox local part>+tc-gm23@<mailbox domain>'
m['To'] = '<mailbox>'
m['Subject'] = 'TC-GM23 reply-to fixture'
g = build('gmail', 'v1', credentials=_oauth_creds(), cache_discovery=False)
r = g.users().messages().insert(userId='me', body={'raw': base64.urlsafe_b64encode(m.as_bytes()).decode(), 'labelIds': ['INBOX']}).execute()
print(r['id'])
"
```

Record the printed ID as `{REPLY_TO_FIXTURE_ID}`.

**Seeded alternative:** the `reply-to` fixture (`{TEST_GMAIL_REPLYTO_ID}`, setup.md Gmail section) has the same shape. Use it as `{REPLY_TO_FIXTURE_ID}` instead of running the script, and leave it out of Cleanup: trash only the two replies, since other runs reuse the fixture.

**Action**
1. `get_message` with `message_id: "{REPLY_TO_FIXTURE_ID}"`
2. `reply_to_message` with `message_id: "{REPLY_TO_FIXTURE_ID}"`, `body: "mcp-gee-sweet TC-GM23 reply"`
3. `get_message` with `message_id` set to the `id` returned by step 2
4. `reply_to_message` again with `reply_all: true`, same `message_id`, `body: "mcp-gee-sweet TC-GM23 reply-all"`, then `get_message` on its returned `id`

**Checks**
- Step 1: `headers.reply_to` is the `+tc-gm23` address and `headers.from` is `noreply@example.invalid`
- Step 3: `headers.to` is the `+tc-gm23` address only; `noreply@example.invalid` appears nowhere in `to`/`cc`
- Step 4: `headers.to` contains the `+tc-gm23` address and does **not** contain the bare QA mailbox address (the authenticated mailbox is excluded from reply-all); `noreply@example.invalid` appears nowhere
- The step-2 reply arrives in the QA inbox (it was addressed to the mailbox's own plus-address), in the same `thread_id` as the fixture

**Cleanup:** `trash_message` the fixture, both replies, and their delivered inbox copies.

**Result (2026-09-26, PR #815 round 1) ✅ PASS** — via `mcp-gee-sweet-kit` (token has `gmail.modify`), fixture inserted with the setup script. Step 1: `reply_to` = `+tc-gm23` address, `from` = `noreply@example.invalid`. Step 3: `to` = `+tc-gm23` address only. Step 4 (reply-all): `to` = `+tc-gm23` address only; the bare mailbox was excluded, and `noreply@example.invalid` appears nowhere. Both replies share the fixture's `thread_id`. A reply to your own plus-address is one message labeled `SENT`+`INBOX`, not a separate delivered copy, so cleanup is just the fixture plus the two replies. All trashed.

**Result (2026-09-26, PR #815 round 2) ✅ PASS (regression)** — re-run against `45530d7`: the plain reply and reply-all both go `to` = `+tc-gm23` only. The bare mailbox and `noreply@example.invalid` appear nowhere. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`. Seeded `reply-to` fixture; only the replies trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 on direct-mode harness** — Seeded fixture {TEST_GMAIL_REPLYTO_ID}: reply_to `{QA+tc-gm23}`, from `noreply@example.invalid`. Plain reply: to = `{QA+tc-gm23}` only, cc null, same thread_id as fixture, labels UNREAD/SENT/INBOX. Reply-all: to = `{QA+tc-gm23}` only (bare mailbox excluded), noreply nowhere, same thread. Both `sent: true`. Both replies trashed; fixture left in place (labels Label_1, INBOX unchanged).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness), seeded fixture {TEST_GMAIL_REPLYTO_ID}** — fixture reply_to `{QA+tc-gm23}`, from `No Reply <noreply@example.invalid>`. Plain reply to `{QA+tc-gm23}` only, cc null, same thread, labels UNREAD/SENT/INBOX (arrived in inbox). Reply-all: to `{QA+tc-gm23}` only (bare {QA} excluded), noreply nowhere, same thread. Both replies trashed; fixture labels unchanged (Label_1, INBOX).

---

### TC-GM24: Replying to your own sent message goes to its original To, not back to you (issue #791) ⚠️ destructive ⚠️ requires-oauth

**Background:** a plain reply (`reply_all: false`) to a message the mailbox itself sent used to set `To` to the mailbox's own address. #791 replies to that message's original `To` instead, like a standard mail client. A plus-address of the QA mailbox stands in for the other person, so nothing leaves the mailbox.

**Action**
1. `send_message` with `to: "{QA+tc-gm24}"`, `subject: "[mcp-qa:tc-gm24] own-sent fixture"`, `body: "mcp-gee-sweet TC-GM24 fixture"`. Record its `id` as `{OWN_SENT_ID}`.
2. `get_message` with `message_id: "{OWN_SENT_ID}"`
3. `reply_to_message` with `message_id: "{OWN_SENT_ID}"`, `body: "mcp-gee-sweet TC-GM24 reply"`
4. `get_message` with `message_id` set to the `id` returned by step 3

**Checks**
- Step 2: `label_ids` includes `SENT`
- Step 4: `headers.to` is `{QA+tc-gm24}`, **not** the bare `{QA}` address
- Step 4: `thread_id` matches `{OWN_SENT_ID}`'s thread

**Cleanup:** `trash_message` the fixture, the reply, and their delivered inbox copies.

**Result (2026-09-26, PR #815 round 1) ✅ PASS** — via `mcp-gee-sweet-kit`. Step 2: `label_ids` includes `SENT`. Step 4: `to` = `+tc-gm24` address, not the bare mailbox; `thread_id` matches. Both trashed. **Scope note:** this case covers only a single-recipient `To`. Live repros of the PR's code-review findings (both plain replies to your own sent mail) failed. `To: <mailbox>, <mailbox>+tc-f3` replied `To: <mailbox>, <mailbox>+tc-f3`, so you get a copy of your own reply. `Cc`-only (no `To`) replied `To: <mailbox>` and dropped the Cc'd recipient. Both were sent back to the Dev on PR #815.

**Result (2026-09-26, PR #815 round 2) ✅ PASS (regression)** — re-run against `45530d7`: the reply goes `to` = `+tc-gm24`, same thread. The round-1 scope-note failures are now covered by TC-GM25, which passes. Trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 on direct-mode harness** — Own-sent fixture labels UNREAD/SENT/INBOX (SENT present). Reply to = `{QA+tc-gm24}` (not bare {QA}); reply thread_id equals the fixture's. Both trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — own-sent labels include SENT; reply to `{QA+tc-gm24}` (not bare {QA}); same thread. Both trashed.

---

### TC-GM25: Replies to your own multi-recipient or Cc-only sent mail never copy you and never drop the Cc (issue #791) ⚠️ destructive ⚠️ requires-oauth

**Background:** PR #815 QA round 1 reproduced two live failures TC-GM24 doesn't cover, both on plain replies to your own sent mail. `To: <mailbox>, <mailbox>+x` replied to both, so you got a copy of your own reply. A `Cc`-only message (no `To`) replied `To: <mailbox>` and dropped the Cc'd person. The fix drops the mailbox's own addresses (primary and send-as aliases) from every reply, and replies to an own message's `Cc` when nobody else is in `To`. Plus-addresses of the QA mailbox stand in for other people, so nothing leaves the mailbox. They count as other people because they aren't send-as aliases. Steps 1 and 6 also send to the bare `{QA}` address on purpose, since the case needs the mailbox's own address among the recipients. That's an exception to the file's address convention, and it's still the QA mailbox, so nothing leaves it.

**Action**
1. `send_message` with `to: ["{QA}", "{QA+tc-gm25a}"]`, `subject: "[mcp-qa:tc-gm25] multi-recipient fixture"`, `body: "mcp-gee-sweet TC-GM25 fixture A"`. Record its `id` as `{GM25_A}`.
2. `reply_to_message` with `message_id: "{GM25_A}"`, `body: "mcp-gee-sweet TC-GM25 reply A"`, then `get_message` on the returned `id`.
3. `send_message` with `to: []`, `cc: "{QA+tc-gm25b}"`, `subject: "[mcp-qa:tc-gm25] Cc-only fixture"`, `body: "mcp-gee-sweet TC-GM25 fixture B"` (the round-1 Cc-only repro). Record its `id` as `{GM25_B}`.
4. `reply_to_message` with `message_id: "{GM25_B}"`, `body: "mcp-gee-sweet TC-GM25 reply B"`, then `get_message` on the returned `id`.
5. `reply_to_message` with `message_id: "{GM25_B}"`, `reply_all: true`, `body: "mcp-gee-sweet TC-GM25 reply-all B"`, then `get_message` on the returned `id`.
6. Repeat steps 3–5 with `to: "{QA}"` instead of `to: []` and `{QA+tc-gm25c}` as the Cc (a message to yourself that also Cc's someone).

**Checks**
- Step 2: `headers.to` is exactly the `+tc-gm25a` address. The bare mailbox address appears nowhere in `to`/`cc`.
- Step 4: `headers.to` is exactly the `+tc-gm25b` address, not the bare mailbox. `cc` is empty.
- Step 5: `headers.to` is exactly the `+tc-gm25b` address. The bare mailbox appears nowhere in `to`/`cc`.
- Step 6: same as steps 4–5, with the `+tc-gm25c` address.

**Cleanup:** `trash_message` all three fixtures, all five replies, and their delivered inbox copies.

**Result (2026-09-26, PR #815 round 2) ✅ PASS** — via `mcp-gee-sweet-kit` after `/mcp reconnect`, against fix `45530d7`. Step 2: `to` = `+tc-gm25a` only; the bare mailbox appears nowhere. Steps 4 and 5 (Cc-only, sent with `to: []`): both `to` = `+tc-gm25b`, `cc` empty. Step 6 (to-self + Cc): plain reply and reply-all both `to` = `+tc-gm25c`, `cc` empty. Also confirmed live with the same token that `users.settings.sendAs.list` succeeds under `gmail.modify` and returns the primary address (1 entry, `isPrimary: true`), so `_own_addresses` takes its alias-list path rather than the `getProfile` fallback. All fixtures and replies trashed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — step 2 to `{QA+tc-gm25a}` only, cc null. Cc-only (`to: []`): plain and reply-all both to `{QA+tc-gm25b}`, cc null. To-self + Cc: both to `{QA+tc-gm25c}`, cc null. Bare {QA} nowhere. 3 fixtures + 5 replies trashed.


---

### TC-GM42: Reply subject normalization ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm42}"`, `subject: ""`, `body: "mcp-gee-sweet TC-GM42 no subject"`. Record `id` as `{GM42_A}`.
2. `reply_to_message` with `message_id: "{GM42_A}"`, `body: "mcp-gee-sweet TC-GM42 reply A"`, then `get_message` on the returned `id`
3. `send_message` with `to: "{QA+tc-gm42}"`, `subject: "RE: [mcp-qa:tc-gm42] upper-case prefix"`, `body: "mcp-gee-sweet TC-GM42 RE"`. Record `id` as `{GM42_B}`.
4. `reply_to_message` with `message_id: "{GM42_B}"`, `body: "mcp-gee-sweet TC-GM42 reply B"`, then `get_message` on the returned `id`

**Checks**
- Step 2: `headers.subject` is exactly `Re:`
- Step 4: `headers.subject` is exactly `RE: [mcp-qa:tc-gm42] upper-case prefix` (no `Re: RE:`)
- Both replies share their original's `thread_id`

**Cleanup:** `trash_message` `{GM42_A}`, `{GM42_B}`, and both reply IDs. `{GM42_A}` and its reply have no `[mcp-qa` subject, so `reset` won't sweep them; trash them by ID.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Direct mode: sky slot with `GMAIL_SEND=direct` in its `.env` (removed afterwards), driven over stdio from a fresh interpreter. All checks hold; every send result also carries `sent: true`.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 on direct-mode harness** — Empty-subject original → reply subject exactly `Re:`. `RE: [mcp-qa:tc-gm42] upper-case prefix` original → reply subject unchanged (no `Re: RE:`). Each reply shares its original's thread_id. All four messages trashed by ID.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — empty-subject original → reply subject exactly `Re:`; `RE: [mcp-qa:tc-gm42] upper-case prefix` → unchanged; each reply in its original's thread. All four trashed by ID.

---

### TC-GM43: Reply from the middle of a thread chains References ⚠️ destructive

Run after TC-GM33. The middle message (M2) was sent by the QA mailbox, so the reply goes to its original `To`: the sender mailbox. That's an allowed recipient (plan §3.1).

**Action**
1. `get_thread` with `thread_id: "{TEST_THREAD_ID}"`. Take M2 as in TC-GM33 and record its `id`, `headers.message_id`, and `headers.references`.
2. `reply_to_message` with `message_id` set to M2's `id`, `body: "mcp-gee-sweet TC-GM43 reply from the middle"`
3. `get_message` with the `id` from step 2

**Checks**
- Step 2: `thread_id` is `{TEST_THREAD_ID}`
- Step 3: `headers.in_reply_to` equals M2's `message_id`
- Step 3: `headers.references` equals M2's `references` followed by a space and M2's `message_id`, so it names M1 then M2
- Step 3: `headers.subject` is `Re: [mcp-qa:thread] two-party thread` (one `Re: `)
- Step 3: `headers.to` is `{SENDER}`

**Cleanup:** `trash_message` the step-2 `id`. On the sender side, TC-GM44's cleanup rule applies: trash the delivered copy (`Re: [mcp-qa:thread]`, body `mcp-gee-sweet TC-GM43 reply from the middle`) through `mcp__mcp-gee-sweet__trash_message`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness; one send to {SENDER}, which the case requires)** — reply to M2: `sent: true`, thread_id {TEST_THREAD_ID}; in_reply_to = M2's message_id; references = M2's references + space + M2's message_id (M1 then M2); subject `Re: [mcp-qa:thread] two-party thread`; to {SENDER}. QA copy trashed. **Deferred to Aziz:** sender-side cleanup (trash the delivered `Re: [mcp-qa:thread]` with body `mcp-gee-sweet TC-GM43 reply from the middle` in {SENDER}'s mailbox).

---

## `forward_message`

A forward's subject is its original's behind `Fwd: ` (`Fwd: [mcp-qa:attachments] PDF + CSV`), so it doesn't start with the case's own `[mcp-qa:tc-gmNN]` tag. It still holds `mcp-qa`, so `reset` sweeps a forward a failed run leaves behind. A forward doesn't carry its original's labels, so it never gets `mcp-qa-fixture`.

### TC-GM71: Forward a message with two attachments, a note and a Cc (issue #1206) ⚠️ destructive

**Action**
1. `get_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `include_body: false`. Record its `thread_id` and `label_ids`.
2. `forward_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `to: "{QA+tc-gm71}"`, `cc: "{QA+tc-gm71-cc}"`, `note: "mcp-gee-sweet TC-GM71 note"`. Record the returned `id` as `{GM71}`.
3. `get_message` with `message_id: "{GM71}"`
4. `get_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `include_body: false`

**Checks**
- Step 2: `sent: true`, `id`, `thread_id`, `label_ids` with `SENT`
- Step 3: `headers.subject` is exactly `Fwd: [mcp-qa:attachments] PDF + CSV`; `headers.to` is `{QA+tc-gm71}` and `headers.cc` is `{QA+tc-gm71-cc}`
- Step 3: `body_plain` starts with `mcp-gee-sweet TC-GM71 note`, followed by a blank line, `---------- Forwarded message ---------`, then `From: `, `Date: `, `Subject: [mcp-qa:attachments] PDF + CSV` and `To: ` lines matching the fixture's own headers, and ends with `mcp-gee-sweet attachments fixture: a PDF and a CSV.`
- Step 3: `body_html` is null (the fixture has no HTML part, so the forward has none)
- Step 3: `attachments` has exactly 2 entries: `mcp-qa.pdf` (`application/pdf`) and `mcp-qa.csv` (`text/csv`), each the same `size` as the fixture's in TC-GM28 (191 and 27)
- Step 3: `thread_id` differs from the fixture's (step 1): the forward is a new thread. `headers.in_reply_to` and `headers.references` are null.
- Step 4: the fixture is unchanged: same `thread_id` and `label_ids` as step 1, `mcp-qa-fixture` (`{TEST_GMAIL_LABEL_ID}`) included

**Cleanup:** `trash_message` `{GM71}`. Never trash the fixture.

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, direct harness** (fresh stdio server from the kit worktree @ 40174a0a, `GMAIL_SEND=direct` in the child env only, legacy client; mode check `sent: true`). Subject `Fwd: [mcp-qa:attachments] PDF + CSV`; to/cc as sent; body_plain is the note, a blank line, the divider, From/Date/Subject/To matching the fixture, then the fixture's body (`…a PDF and a CSV.` plus the original's trailing CRLF); body_html null; attachments mcp-qa.pdf (application/pdf, 191) and mcp-qa.csv (text/csv, 27); new thread, in_reply_to/references null. Fixture unchanged (thread, labels with Label_1). Trashed.


**Result (2026-12-13, PR #1873 round 2) ✅ PASS — kit, direct harness @ 50ede89a** — same as round 1: subject, note, divider block and body, body_html null, mcp-qa.pdf (191) and mcp-qa.csv (27), new thread; fixture keeps Label_1. Trashed.


**Result (2026-12-13, PR #1873 round 3) ✅ PASS — kit, direct harness @ ba4a3ede** — as round 1: subject, note, divider block and body, mcp-qa.pdf (191) and mcp-qa.csv (27), new thread; fixture keeps Label_1. Trashed.

---

### TC-GM72: `include_attachments: false` forwards without them (issue #1206) ⚠️ destructive

**Action**
1. `forward_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `to: "{QA+tc-gm72}"`, `include_attachments: false`. Record the returned `id` as `{GM72}`.
2. `get_message` with `message_id: "{GM72}"`

**Checks**
- Step 2: `attachments` is `[]`
- Step 2: `headers.subject` is `Fwd: [mcp-qa:attachments] PDF + CSV`; `body_plain` holds the `---------- Forwarded message ---------` block and ends with `mcp-gee-sweet attachments fixture: a PDF and a CSV.`

**Cleanup:** `trash_message` `{GM72}`.

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, direct harness** (as TC-GM71). attachments `[]`; subject and forwarded block as expected, body ends with the fixture's text. Trashed.


**Result (2026-12-13, PR #1873 round 2) ✅ PASS — kit, direct harness @ 50ede89a** — attachments `[]`; subject and forwarded block as expected. Trashed.


**Result (2026-12-13, PR #1873 round 3) ✅ PASS — kit, direct harness @ ba4a3ede** — attachments `[]`; subject and forwarded block as expected. Trashed.

---

### TC-GM73: An inline image stays inline, even without attachments (issue #1206) ⚠️ destructive

**Action**
1. `forward_message` with `message_id: "{TEST_GMAIL_INLINE_ID}"`, `to: "{QA+tc-gm73}"`, `include_attachments: false`. Record the returned `id` as `{GM73}`.
2. `get_message` with `message_id: "{GM73}"`

**Checks**
- Step 2: `headers.subject` is `Fwd: [mcp-qa:inline] inline image, no filename`
- Step 2: `body_html` contains `---------- Forwarded message ---------`, `<p>Inline image fixture.</p>` and `cid:mcp-qa-inline-png`
- Step 2: `body_plain` ends with `Inline image fixture (plain part).`
- Step 2: `attachments` has exactly one entry, `mime_type: "image/png"` with `filename: null`: the inline image, kept although `include_attachments` is false, because the forwarded HTML shows it by `cid:`. (A Content-ID part no HTML shows follows `include_attachments`; that and a body split around an image are covered by unit tests, since no fixture has either.)

**Cleanup:** `trash_message` `{GM73}`.

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, direct harness** (as TC-GM71). Subject `Fwd: [mcp-qa:inline] inline image, no filename`; body_html holds the divider, `<p>Inline image fixture.</p>` and `cid:mcp-qa-inline-png`; body_plain ends `Inline image fixture (plain part).`; one attachment, image/png, filename null, size 70. The case passes as written; the review found that a Content-ID part is kept under `include_attachments: false` even when no HTML body uses it (sent back in the round's comment), which this fixture doesn't reach. Trashed.


**Result (2026-12-13, PR #1873 round 2) ✅ PASS — kit, direct harness @ 50ede89a** — body_html holds the divider, `<p>Inline image fixture.</p>` and `cid:mcp-qa-inline-png`; one image/png attachment, filename null, size 70 (kept: the HTML shows it by cid:). Trashed.


**Result (2026-12-13, PR #1873 round 3) ✅ PASS — kit, direct harness @ ba4a3ede** — body_html holds the divider and `cid:mcp-qa-inline-png`; one image/png attachment, filename null, size 70. Trashed.

---

### TC-GM74: A `Fwd:` or `FW:` subject isn't prefixed again (issue #1206) ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm74}"`, `subject: "FW: [mcp-qa:tc-gm74] outlook prefix"`, `body: "mcp-gee-sweet TC-GM74"`. Record `id` as `{GM74_A}`.
2. `forward_message` with `message_id: "{GM74_A}"`, `to: "{QA+tc-gm74}"`. Record `id` as `{GM74_B}`.
3. `forward_message` with `message_id: "{GM74_B}"`, `to: "{QA+tc-gm74}"`. Record `id` as `{GM74_C}`.
4. `get_message` on `{GM74_B}` and on `{GM74_C}`

**Checks**
- Step 4: `{GM74_B}`'s `headers.subject` is exactly `FW: [mcp-qa:tc-gm74] outlook prefix` (no `Fwd: FW:`)
- Step 4: `{GM74_C}`'s `headers.subject` is the same, and its `body_plain` holds two `---------- Forwarded message ---------` blocks, the second quoting `Subject: FW: [mcp-qa:tc-gm74] outlook prefix`

**Cleanup:** `trash_message` `{GM74_A}`, `{GM74_B}` and `{GM74_C}`.

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, direct harness** (as TC-GM71). B and C both `FW: [mcp-qa:tc-gm74] outlook prefix`, no `Fwd: FW:`; C's body_plain holds two divider blocks, the second quoting `Subject: FW: [mcp-qa:tc-gm74] outlook prefix`. All three trashed.


**Result (2026-12-13, PR #1873 round 2) ✅ PASS — kit, direct harness @ 50ede89a** — B and C both `FW: [mcp-qa:tc-gm74] outlook prefix`; C holds two divider blocks. All three trashed.


**Result (2026-12-13, PR #1873 round 3) ✅ PASS — kit, direct harness @ ba4a3ede** — B and C both `FW: [mcp-qa:tc-gm74] outlook prefix`; C holds two divider blocks. All three trashed.

---

## `modify_labels`

### TC-GM19: Toggle UNREAD on a message and STARRED on a thread ⚠️ destructive

**Action**
1. `get_message` with `message_id: "{TEST_MESSAGE_ID}"`. Note whether `label_ids` includes `UNREAD`.
2. `modify_labels` with `message_id: "{TEST_MESSAGE_ID}"`, `add_label_ids: ["UNREAD"]`
3. `modify_labels` with `message_id: "{TEST_MESSAGE_ID}"`, `remove_label_ids: ["UNREAD"]`
4. `modify_labels` with `thread_id: "{TEST_THREAD_ID}"`, `add_label_ids: ["STARRED"]`
5. `modify_labels` with `thread_id: "{TEST_THREAD_ID}"`, `remove_label_ids: ["STARRED"]`

**Checks**
- Step 2: returns `id`, `thread_id`, `label_ids`, with `UNREAD` in `label_ids`
- Step 3: `UNREAD` is not in `label_ids`
- Step 4: returns `id` (`{TEST_THREAD_ID}`) and `messages`; **every** entry in `messages` has `STARRED` in `label_ids`
- Step 5: **no** entry in `messages` has `STARRED`
- No `error` field in any response

**Cleanup:** if step 1 showed `UNREAD`, add it back with `modify_labels` so the fixture ends as it started.

**Result (2026-10-06, PR #928 round 1) ✅ PASS (regression, `modify_labels` message branch via `_message_summary`)**: the message branch returned `id`, `thread_id`, and `label_ids`. `UNREAD` was added, then removed. On the thread, `STARRED` was added to every message, then removed from every message. There was no `error` in any response. The fixture started `UNREAD`, and `UNREAD` was restored.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — fixture started UNREAD. Add UNREAD → present; remove → gone; thread add STARRED → all 5 messages (incl. 2 trashed earlier-run replies) STARRED; remove → none. No errors. UNREAD restored; final labels `UNREAD, Label_1, CATEGORY_PERSONAL, INBOX`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — fixture started UNREAD. Add UNREAD → present (id/thread_id/label_ids); remove → gone; thread add STARRED → `id` {TEST_THREAD_ID}, all 3 messages STARRED; remove → none. No errors. UNREAD restored; final `UNREAD, Label_1, CATEGORY_PERSONAL, INBOX` (as started).

---

### TC-GM20: Validation errors

**Action**
1. `modify_labels` with `add_label_ids: ["STARRED"]` and neither `message_id` nor `thread_id`
2. `modify_labels` with `add_label_ids: ["STARRED"]`, `message_id: "{TEST_MESSAGE_ID}"`, and `thread_id: "{TEST_THREAD_ID}"`
3. `modify_labels` with `message_id: "{TEST_MESSAGE_ID}"` and neither `add_label_ids` nor `remove_label_ids`

**Checks**
- Steps 1 and 2: `{"error": "Provide exactly one of message_id or thread_id."}`
- Step 3: `{"error": "Provide at least one of add_label_ids or remove_label_ids."}`
- `{TEST_MESSAGE_ID}`'s labels are unchanged (no API call was made)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — steps 1 and 2: `Provide exactly one of message_id or thread_id.`; step 3: `Provide at least one of add_label_ids or remove_label_ids.`; fixture labels unchanged afterward.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — steps 1 and 2 `Provide exactly one of message_id or thread_id.`; step 3 `Provide at least one of add_label_ids or remove_label_ids.`; fixture labels unchanged.

---

## `trash_message`

### TC-GM21: Trash a throwaway ⚠️ destructive

**Action**
1. `send_message` with `to: "{QA+tc-gm21}"`, `subject: "[mcp-qa:tc-gm21] trash me"`, `body: "mcp-gee-sweet TC-GM21"`
2. `trash_message` with `message_id` set to the `id` from step 1

**Checks**
- Step 2: `action` is `"trashed"`, `label_ids` includes `TRASH`, `id` matches step 1
- No `error` field

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — action: trashed, TRASH in label_ids.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `action: trashed`, TRASH in label_ids, id matches.

---

### TC-GM22: Trash non-existent message

**Action**
1. `trash_message` with `message_id: "totally-invalid-message-id-xyz"`

**Checks**
- Returns `{"error": "..."}`, not a tool exception

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit`** — `{"error": "<HttpError 400 ... Invalid id value>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness)** — `{"error": "<HttpError 400 ... Invalid id value>"}`.

---

### TC-GM37: Trash twice, then try to restore by label ⚠️ destructive 🔍 product decision

**Background:** the tools have no `untrash`. Whether `modify_labels(remove_label_ids=["TRASH"])` restores a message is unverified (plan §2 item 3). This case records the answer. It isn't pass/fail on the restore question: record what happened and update plan §2 item 3 with it.

**Action**
1. `send_message` with `to: "{QA+tc-gm37}"`, `subject: "[mcp-qa:tc-gm37] trash twice"`, `body: "mcp-gee-sweet TC-GM37"`. Record `id` as `{GM37_ID}`.
2. `trash_message` with `message_id: "{GM37_ID}"`
3. `trash_message` with `message_id: "{GM37_ID}"` again
4. `modify_labels` with `message_id: "{GM37_ID}"`, `remove_label_ids: ["TRASH"]`
5. `get_message` with `message_id: "{GM37_ID}"`
6. `list_messages` with `query: "subject:(mcp-qa tc-gm37)"` (no `include_spam_trash`)

**Checks**
- Step 2: `action: "trashed"`, `TRASH` in `label_ids`
- Step 3: either the same success shape (idempotent) or a clean `{"error": ...}`. **Record which.** Either is acceptable; a tool exception is a FAIL.
- Steps 4–6: **record** whether step 4 errors, whether `TRASH` is gone from step 5's `label_ids`, which other labels it has (`INBOX`? `SENT`?), and whether step 6 lists `{GM37_ID}`

**Cleanup:** `trash_message` `{GM37_ID}` (a no-op if it's still in trash).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-11-08) ✅ PASS (🔍) — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — second trash idempotent success; remove TRASH leaves UNREAD, SENT (no INBOX); message reappears in list_messages.

**Result (2026-12-05) ✅ PASS (🔍) — ankylosaurus release pass, shard K (direct harness)** — first trash `trashed` with TRASH; second trash: same success shape (idempotent). remove TRASH: no error, labels `UNREAD, SENT` (no INBOX); get_message `UNREAD, SENT`; list_messages lists it again. Re-trashed.

---

## Cross-mailbox delivery

These cases prove what the recipient actually receives, which plus-address cases can't show. The QA-side call is the one under test. Sender-side calls go through `mcp__mcp-gee-sweet__*` and only observe. Read, and afterwards trash, only the `[mcp-qa`-subject messages each case names in the sender mailbox.

### TC-GM44: A reply threads in the recipient's mailbox ⚠️ destructive ⚠️ cross-mailbox

**Action**
1. QA: `reply_to_message` with `message_id: "{TEST_MESSAGE_ID}"`, `body: "mcp-gee-sweet TC-GM44 reply"`. The `plain` fixture is from `{SENDER}`, so the reply goes there. Record the returned `id`.
2. Sender, after ~30 s: `mcp__mcp-gee-sweet__list_messages` with `query: "subject:(mcp-qa plain)"`, `max_results: 10`. Retry up to 3 times, 30 s apart, until two messages share a `thread_id`.
3. Sender: `mcp__mcp-gee-sweet__get_message` on each returned ID

**Checks**
- Step 1: returns `id`, `thread_id` equal to `{TEST_MESSAGE_ID}`'s thread, `SENT` in `label_ids`
- Step 3: the sender mailbox holds its original `[mcp-qa:plain] plain text` (labeled `SENT`) and the delivered `Re: [mcp-qa:plain] plain text` with body `mcp-gee-sweet TC-GM44 reply`, and **both have the same `thread_id`**
- Step 3: the delivered reply's `headers.in_reply_to` equals the original's `headers.message_id`

**Cleanup:** QA: `trash_message` the step-1 `id`. Sender: `mcp__mcp-gee-sweet__trash_message` the delivered reply only. Leave the sender's original: it's the `plain` fixture's source.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard K (direct harness; one send to {SENDER})** — step 1: id, thread_id = the plain fixture's thread, SENT in label_ids; reply addressed to {SENDER}, subject `Re: [mcp-qa:plain] plain text`. QA copy trashed. Not run (shard may not call `mcp__mcp-gee-sweet__*`): steps 2–3 sender-side checks (same thread_id in the sender mailbox, delivered in_reply_to) and sender-side cleanup (trash the delivered `Re: [mcp-qa:plain] plain text` with body `mcp-gee-sweet TC-GM44 reply`) — deferred to Aziz.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz (steps 2–3 on the sender mailbox through `mcp-gee-sweet`; step 1 by shard K)** — sender mailbox holds the original `[mcp-qa:plain] plain text` (SENT) and the delivered `Re: [mcp-qa:plain] plain text`, body `mcp-gee-sweet TC-GM44 reply`, same thread_id; the reply's `in_reply_to` equals the original's `message_id`. Delivered reply trashed; original kept.

---

### TC-GM45: Bcc is stripped from the delivered copy ⚠️ destructive ⚠️ cross-mailbox

**Action**
1. QA: `send_message` with `to: "{SENDER}"`, `cc: "{QA+tc-gm45-cc}"`, `bcc: "{QA+tc-gm45-bcc}"`, `subject: "[mcp-qa:tc-gm45] bcc stripping"`, `body: "mcp-gee-sweet TC-GM45"`. Record `id` as `{GM45_ID}`.
2. Sender, after ~30 s: `mcp__mcp-gee-sweet__list_messages` with `query: "subject:(mcp-qa tc-gm45)"`. Retry as in TC-GM44. Then `mcp__mcp-gee-sweet__get_message` on the result.
3. QA: `get_message` with `message_id: "{GM45_ID}"`

**Checks**
- Step 2: `headers.cc` is `{QA+tc-gm45-cc}` and `headers.bcc` is `null`. A delivered copy that shows Bcc is a FAIL: it leaks the blind recipient.
- Step 3: the QA mailbox's own copy keeps `headers.bcc` (as in TC-GM39)

**Cleanup:** QA: `trash_message` `{GM45_ID}`. Sender: `mcp__mcp-gee-sweet__trash_message` the delivered copy.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 1 (oauth) and run 2 (oauth); fixtures 19/19 intact, all test mail trashed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard K (direct harness; one send to {SENDER})** — step 3: the QA copy keeps to {SENDER}, cc `{QA+tc-gm45-cc}`, bcc `{QA+tc-gm45-bcc}`. QA copy trashed. Not run: step 2 (the delivered copy in {SENDER}'s mailbox must show cc and `bcc: null`) and its cleanup (trash `[mcp-qa:tc-gm45] bcc stripping` there) — deferred to Aziz.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz (step 2 on the sender mailbox through `mcp-gee-sweet`; steps 1, 3 by shard K)** — delivered `[mcp-qa:tc-gm45] bcc stripping`: `headers.cc` = `{QA+tc-gm45-cc}`, `headers.bcc` = null. Trashed.

---

## Send confirmation (`GMAIL_SEND=confirm`, #1081)

**Required in the _ornithomimus_ release pass, whatever the tier (#1081's live acceptance criteria):** TC-GM56, 57, 58, 59, 60, 65, 66 and 67. Copy them into that release's run file.

Run on a slot with `GMAIL_SEND` unset (see Conventions, "Send mode"). Every case here except TC-GM65 drives the slot's server from a fresh interpreter: `mcp.Client(StdioServerParameters(command="uv", args=["run", "--directory", <slot worktree>, "mcp-gee-sweet"], env=<the slot's MCP config env plus PATH and HOME>), mode="legacy", elicitation_callback=...)`, or `mode="2026-07-28"` where the case says so (TC-GM68, TC-GM69; #1235). On 2026-07-28 the client drives the two rounds itself: the server returns the form, the client calls the callback, then re-sends the call with the answer. Claude Code can't stand in for the harness, since its answers come from a person (TC-GM65). Where a case says "the human" answers, the callback answers instead and records the form text (`params.message`) for the checks:

- **accepts** (box checked): `ElicitResult(action="accept", content={"send": True})`
- **accepts without checking the box**: `ElicitResult(action="accept", content={"send": False})`
- **declines**: `ElicitResult(action="decline")`
- **dismisses**: `ElicitResult(action="cancel")`

How a real client displays the form is TC-GM65 (Claude Code, on 2026-07-28); no client that shows it on 2025-11-25 is available. Send only to the case's own addresses. After every case, `list_messages` (slot tools) with `query: "in:sent subject:\"[mcp-qa:tc-gmNN]\""` must find nothing unless the case says the email is sent. Run each case's Cleanup through the same harness or the slot's tools.

### TC-GM56: An accepted confirmation sends the email ⚠️ destructive ⚠️ requires-fresh-interpreter

**Action**
1. `send_message` with `to: "{QA+tc-gm56}"`, `cc: "{QA+tc-gm56-cc}"`, `subject: "[mcp-qa:tc-gm56] confirm"`, `body: "mcp-gee-sweet TC-GM56"`
2. The human reads the form, checks **Send this email now**, and accepts.
3. `get_message` with the returned `id`

**Checks**
- The form shows `From:` (the QA mailbox), `To: {QA+tc-gm56}`, `Cc: {QA+tc-gm56-cc}`, `Subject: [mcp-qa:tc-gm56] confirm`, and the body text
- Step 1 returns `sent: true`, `id`, `thread_id`, `label_ids` with `SENT`, `draft_id`, and `recipient_flags: []`
- Step 3: `label_ids` doesn't include `DRAFT`; `list_drafts` with `query: "subject:(mcp-qa tc-gm56)"` returns no drafts

**Cleanup:** `trash_message` the step-1 `id`.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1249 QA round 2 (Sky, @ 524bc13)**
Claude Code 2.1.310 negotiates MCP 2026-07-28 with this server (its MCP log, every team slot on 2026-10-25/26), so it gets `no_elicitation` and can't show the form. So the form was driven from a fresh interpreter (`mcp.Client`, `mode="legacy"`, sky slot, `GMAIL_SEND` unset) with a scripted `elicitation_callback` in place of the human. The callback received the form text; how a real client displays it wasn't checked. The form showed From (the QA mailbox), To, Cc, Subject and the fenced body. The callback accepted with `send: true`: the result had `sent: true`, `id`, `thread_id`, `draft_id`, label_ids `SENT` (no `DRAFT`), and `recipient_flags: []`. `list_drafts` for `tc-gm56` returned 0. Message trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). The form showed From, To, Cc, Subject and the fenced body. Accepted: `sent: true`, `id`, `thread_id`, `draft_id`, label_ids `SENT` (no `DRAFT`), `recipient_flags: []`; `list_drafts` for `tc-gm56` returned 0. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — form: `From: {QA name} <{QA}>`, `To: {QA+tc-gm56}`, `Cc: {QA+tc-gm56-cc}`, `Subject: [mcp-qa:tc-gm56] confirm`, fenced body. Accepted: `sent: true`, id, thread_id, label_ids `UNREAD, SENT, INBOX`, draft_id, `recipient_flags: []`. get_message: no DRAFT; `list_drafts` tc-gm56 empty. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — form: `From: {QA name} <{QA}>`, `To: {QA+tc-gm56}`, `Cc: {QA+tc-gm56-cc}`, `Subject: [mcp-qa:tc-gm56] confirm`, fenced body. Accepted: `sent: true`, id, thread_id, label_ids `UNREAD, SENT, INBOX`, draft_id, `recipient_flags: []`. get_message no DRAFT; list_drafts tc-gm56 empty. Trashed.

---

### TC-GM57: Declining or dismissing leaves an unsent draft in the Drafts folder ⚠️ requires-fresh-interpreter

**Playwright: required** (step 4, signed into the QA mailbox `{QA}`)

**Action**
1. `send_message` with `to: "{QA+tc-gm57}"`, `subject: "[mcp-qa:tc-gm57] decline"`, `body: "mcp-gee-sweet TC-GM57"`. The human **declines** the form.
2. `send_message` with `to: "{QA+tc-gm57}"`, `subject: "[mcp-qa:tc-gm57] dismiss"`, `body: "mcp-gee-sweet TC-GM57"`. The human **dismisses** the form.
3. `send_message` with `to: "{QA+tc-gm57}"`, `subject: "[mcp-qa:tc-gm57] unchecked"`, `body: "mcp-gee-sweet TC-GM57"`. The human accepts the form **without** checking the box.
4. Playwright: open Gmail's Drafts folder for the QA mailbox (Playwright mutex per `run.md`)

**Checks**
- Steps 1–3 each return `sent: false`, a `draft_id`, and a `note` saying the email is in Gmail's Drafts folder. `reason` is `declined` for steps 1 and 3, and `cancelled` for step 2.
- Step 4: all three `[mcp-qa:tc-gm57]` drafts are listed
- Nothing was sent

**Cleanup:** `delete_draft` each `draft_id`.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1249 QA round 2 (Sky, @ 524bc13)**
Claude Code 2.1.310 negotiates MCP 2026-07-28 with this server (its MCP log, every team slot on 2026-10-25/26), so it gets `no_elicitation` and can't show the form. So the form was driven from a fresh interpreter (`mcp.Client`, `mode="legacy"`, sky slot, `GMAIL_SEND` unset) with a scripted `elicitation_callback` in place of the human. The callback received the form text; how a real client displays it wasn't checked. The callback declined (step 1), cancelled (step 2) and accepted with `send: false` (step 3). The results had `sent: false` with `reason` `declined`, `cancelled` and `declined` respectively, each with a `draft_id` and the Drafts-folder note. Step 4 (Playwright, Gmail search `in:drafts`) listed all three `[mcp-qa:tc-gm57]` drafts. Nothing sent; drafts deleted.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). Declined, cancelled, accepted-unchecked: `sent: false` with `declined`, `cancelled`, `declined`, each with a `draft_id` and the Drafts note. Playwright (Gmail search `in:drafts`) listed all three. Nothing sent; drafts deleted.

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
Fresh-interpreter harness per the section (legacy client, scripted callback, `GMAIL_SEND` unset), run from Aziz's worktree with its own token, since that slot has no MCP config entry; it runs as `{QA}`. Declined, cancelled, accepted-unchecked: `sent: false` with `declined`, `cancelled`, `declined`, each with a `draft_id` and the Drafts note. Playwright (`#drafts`, after a full page load) listed all three. `in:sent` found nothing for `tc-gm57`. Drafts deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — declined / cancelled / accepted-unchecked: `sent: false` with `declined`, `cancelled`, `declined`, each with draft_id and the Drafts note. Playwright (playwright-4, full load, `in:drafts tc-gm57`): all three `[mcp-qa:tc-gm57]` drafts listed (`E/shots/2026-11-08-tc-gm57.png`). Nothing sent (`in:sent` empty). Drafts deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness + QA browser)** — declined / cancelled / accepted-unchecked: `sent: false` with `declined`, `cancelled`, `declined`, each with draft_id and the Drafts note. Browser (own tab, full page load, `in:drafts tc-gm57`, title for {QA}): all three `[mcp-qa:tc-gm57]` drafts listed; URL-verified `K/shots/tc-gm57.png`. `in:sent` empty. Drafts deleted.

---

### TC-GM58: A held reply sits in the original thread ⚠️ requires-fresh-interpreter

**Playwright: required** (step 3, signed into the QA mailbox `{QA}`)

**Setup:** run after TC-GM33. `get_thread` with `thread_id: "{TEST_THREAD_ID}"`, and take M1 (as TC-GM33 identifies it) as `{THREAD_MSG}`. Don't find it by subject search: `subject:(mcp-qa thread)` also matches the `over-cap-thread` fixture.

**Action**
1. `reply_to_message` with `message_id: "{THREAD_MSG}"`, `body: "mcp-gee-sweet TC-GM58 reply"`. The human declines the form.
2. `get_draft` with the returned `draft_id`
3. Playwright: open the `thread` fixture's conversation in the Gmail web UI

**Checks**
- The form shows `Subject: Re: [mcp-qa:thread] ...` and `To:` the original's sender
- Step 1 returns `sent: false`, `reason: declined`, and `message.thread_id` equal to `{THREAD_MSG}`'s `thread_id`
- Step 2: `message.headers.in_reply_to` equals the original's `headers.message_id`
- Step 3: the conversation shows the unsent draft reply inside the thread
- Nothing was sent

**Cleanup:** `delete_draft` the step-1 `draft_id`. Don't touch the fixture.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1249 QA round 2 (Sky, @ 524bc13)**
Claude Code 2.1.310 negotiates MCP 2026-07-28 with this server (its MCP log, every team slot on 2026-10-25/26), so it gets `no_elicitation` and can't show the form. So the form was driven from a fresh interpreter (`mcp.Client`, `mode="legacy"`, sky slot, `GMAIL_SEND` unset) with a scripted `elicitation_callback` in place of the human. The callback received the form text; how a real client displays it wasn't checked. The form showed `Subject: Re: [mcp-qa:thread] two-party thread`, `To:` the original's sender, and an `outside_organization` flag for that sender. Declined: `sent: false`, `reason: declined`, and `message.thread_id` equal to the original's. `get_draft`'s `in_reply_to` equals the original's `message_id`. Step 3 (Playwright) shows the thread with the unsent `Re:` reply draft open inline. Nothing sent; draft deleted, fixture untouched.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). The form showed `Subject: Re: [mcp-qa:thread] two-party thread` and `To:` the original's sender. Declined: `reason: declined`, and `message.thread_id` equal to the original's; `in_reply_to` equals the original's `message_id`. Playwright shows the reply draft inline in the thread. Draft deleted.

**Result (2026-11-03) ✅ PASS — PR #1367 QA round 2 (Rio, @ 89462ece)**
Fresh-interpreter harness per the section (legacy client, scripted callback, rio slot, `GMAIL_SEND` unset), with the new Setup: `get_thread` on `{TEST_THREAD_ID}` gave three non-trashed messages, and M1 is the `[mcp-qa:thread]` opener. The form showed `Subject: Re: [mcp-qa:thread] two-party thread` and `To:` the original's sender. Declined: `sent: false`, `reason: declined`, and `message.thread_id` equal to the original's; `in_reply_to` equals M1's `message_id`. Playwright shows the TC-GM58 reply draft inline in the thread, after a full page load: going to the same Gmail hash doesn't reload the page, and it kept showing an already deleted draft. `in:sent` found no new reply. Draft deleted, fixture untouched.

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
Fresh-interpreter harness per the section (legacy client, scripted callback, `GMAIL_SEND` unset), run from Aziz's worktree with its own token, since that slot has no MCP config entry; it runs as `{QA}`. M1 is the `[mcp-qa:thread]` opener, among three non-trashed messages. The form showed the `outside_organization` flag first, then `To: {SENDER}` and `Subject: Re: [mcp-qa:thread] two-party thread`. Declined: `sent: false`, `reason: declined`, and `message.thread_id` equal to the original's; `in_reply_to` equals M1's `message_id`. Playwright shows the reply draft inline in the thread after a full page load. Gmail shows only one reply draft on a message: with TC-GM65's reply draft also on M1, only TC-GM65's showed, even after Expand all, though the Drafts list counted two. It showed once TC-GM65's draft was deleted, so check each case's draft on its own. No new sent reply in the thread. Draft deleted, fixture untouched.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — M1 = {TEST_THREAD_ID} opener (TC-GM33). Form: `⚠ ... outside your organization: {SENDER}`, `To: {SENDER}`, `Subject: Re: [mcp-qa:thread] two-party thread`, body. Declined: `sent: false`, `reason: declined`, `message.thread_id` = {TEST_THREAD_ID}; get_draft `in_reply_to` = M1's message_id. Playwright (full page load of the conversation): the unsent `mcp-gee-sweet TC-GM58 reply` draft shown inline under M1 (`E/shots/2026-11-08-tc-gm58.png`). No sent reply; draft deleted, fixture untouched.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness + QA browser)** — M1 = {TEST_THREAD_ID} opener (TC-GM33). Form: `⚠ 1 recipient(s) outside your organization: {SENDER}`, `To: {SENDER}`, `Subject: Re: [mcp-qa:thread] two-party thread`, body. Declined: `sent: false`, `reason: declined`, `message.thread_id` = {TEST_THREAD_ID}; get_draft in_reply_to = M1's message_id. Browser (full page load of the conversation): the unsent `mcp-gee-sweet TC-GM58 reply` draft shows inline under M1; URL-verified `K/shots/tc-gm58.png`. No sent reply; draft deleted, fixture untouched.

---

### TC-GM59: `send_draft` asks, and refuses without a yes ⚠️ destructive ⚠️ requires-fresh-interpreter

**Action**
1. `create_draft` with `to: "{QA+tc-gm59}"`, `subject: "[mcp-qa:tc-gm59] send_draft"`, `body: "mcp-gee-sweet TC-GM59"`. Record `id` as `{GM59_DRAFT}`.
2. `send_draft` with `draft_id: "{GM59_DRAFT}"`. The human declines.
3. `send_draft` with `draft_id: "{GM59_DRAFT}"` again. The human accepts with the box checked.

**Checks**
- Step 1 doesn't open a form
- Step 2 returns `sent: false`, `reason: declined`, and a `note` saying the draft is still in the Drafts folder; `get_draft` on `{GM59_DRAFT}` still finds it
- Step 3 returns `sent: true` with `label_ids` including `SENT`

**Cleanup:** `trash_message` the step-3 `id`.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1249 QA round 2 (Sky, @ 524bc13)**
Claude Code 2.1.310 negotiates MCP 2026-07-28 with this server (its MCP log, every team slot on 2026-10-25/26), so it gets `no_elicitation` and can't show the form. So the form was driven from a fresh interpreter (`mcp.Client`, `mode="legacy"`, sky slot, `GMAIL_SEND` unset) with a scripted `elicitation_callback` in place of the human. The callback received the form text; how a real client displays it wasn't checked. `create_draft` opened no form. `send_draft` declined: `sent: false`, `reason: declined`, and the still-in-Drafts note; `get_draft` still found the draft. `send_draft` accepted: `sent: true` with label_ids `SENT`. Message trashed.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). `create_draft` opened no form. `send_draft` declined: `sent: false`, `reason: declined`, and `get_draft` still found the draft. Accepted: `sent: true` with `SENT`. Trashed.

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
Fresh-interpreter harness per the section (legacy client, scripted callback, `GMAIL_SEND` unset), run from Aziz's worktree with its own token, since that slot has no MCP config entry; it runs as `{QA}`. `create_draft` opened no form. `send_draft` declined: `sent: false`, `reason: declined`, and the still-in-Drafts note; `get_draft` still found the draft. Accepted: `sent: true`, label_ids `SENT`. Message trashed; it's the only message sent in this run.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — create_draft opened no form (0 callback calls). send_draft declined: `sent: false`, `reason: declined`, still-in-Drafts note; get_draft still found it. send_draft accepted: `sent: true`, label_ids `UNREAD, SENT, INBOX`. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — create_draft opened no form (0 callback calls). send_draft declined: `sent: false`, `reason: declined`, still-in-Drafts note; get_draft still found it. Accepted: `sent: true`, label_ids `UNREAD, SENT, INBOX`. Trashed.

---

### TC-GM60: A client that can't ask gets drafts only ⚠️ requires-fresh-interpreter

**Action:** in a fresh interpreter, start the slot's server with `mcp.Client(StdioServerParameters(command="uv", args=["run", "--directory", <slot worktree>, "mcp-gee-sweet"], env=<the slot's MCP config env plus PATH and HOME>), ...)` (`GMAIL_SEND` unset), and run each step on a new client:
1. `mode="legacy"`, no `elicitation_callback` (the client declares no elicitation): `send_message` with `to: "{QA+tc-gm60}"`, `subject: "[mcp-qa:tc-gm60] no elicitation"`, `body: "x"`
2. Same client: `reply_to_message` with `message_id: "{THREAD_MSG}"` (TC-GM58), `body: "mcp-gee-sweet TC-GM60 reply"`
3. Same client: `create_draft` (`to: "{QA+tc-gm60}"`, `subject: "[mcp-qa:tc-gm60] send_draft"`, `body: "x"`), then `send_draft` on its `id`
4. `mode="2026-07-28"`, no `elicitation_callback` (the client declares no elicitation): repeat steps 1 and 3

**Checks**
- Every `send_message`, `reply_to_message` and `send_draft` result is a tool result (not `is_error`) with `sent: false`, `reason: no_elicitation`, and a `draft_id` that `get_draft` finds
- Step 2's draft has the original's `thread_id`
- Nothing was sent

Results before #1235 ran step 4 with an always-accept callback, which a 2026-07-28 client then never called. Since #1235 that client gets the form and sends (TC-GM68), so step 4 has no callback.

**Cleanup:** `delete_draft` every `draft_id`.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 1 (Sky, @ 80eaebf)**
Fresh interpreter over stdio against the sky slot (oauth, `GMAIL_SEND` unset). Legacy client with no elicitation: `send_message`, `reply_to_message` and `send_draft` each returned a tool result (not `is_error`) with `sent: false`, `reason: no_elicitation` and a `draft_id`. The reply draft's `message.thread_id` matched the original's. 2026-07-28 client with an always-accept callback: `send_message` and `send_draft` both returned `no_elicitation`, and the callback was called 0 times. `in:sent` found nothing for `tc-gm60`, and every draft was deleted.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 2 (Sky, @ 524bc13)**
Re-run after the fix commit's refactor (`_draft_then_confirm`): same outcomes as round 1, and the callback was called 0 times on the 2026-07-28 client.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Same outcomes as rounds 1 and 2: `no_elicitation` on every call, the reply kept its thread, and the 2026-07-28 callback was called 0 times.

**Result (2026-11-29) ✅ PASS — PR #1691 QA round 1 (Sky, @ d1aade1b)**
The case as #1235 revised it: step 4 has no callback. Every `send_message`, `reply_to_message` and `send_draft` on both clients returned a tool result with `sent: false`, `reason: no_elicitation` and a `draft_id`. Step 2's draft kept the fixture's `thread_id`. `in:sent` found nothing for `tc-gm60`, and every draft was deleted, the reply's by its ID.

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
Fresh interpreter from Aziz's worktree (`GMAIL_SEND` unset). Legacy client with no elicitation: `send_message`, `reply_to_message` and `send_draft` each returned a tool result (not `is_error`) with `sent: false`, `reason: no_elicitation` and a `draft_id`. The reply draft kept the original's `thread_id`. 2026-07-28 client with an always-accept callback: `send_message` and `send_draft` both returned `no_elicitation`, and the callback was called 0 times. `get_draft` found all five drafts, and `in:sent` found nothing for `tc-gm60`. Drafts deleted.

**Result (2026-11-07) ✅ PASS — PR #1395 QA round 1 (Rio, @ 9a1b46b7)**
Fresh interpreter per the case, rio slot, `GMAIL_SEND` unset, started from this head. Same outcomes as the result above: on the legacy client `send_message`, `reply_to_message` and `send_draft` each returned a tool result with `sent: false`, `reason: no_elicitation` and a `draft_id`, and the reply kept the original's `thread_id`; on the 2026-07-28 client `send_message` and `send_draft` returned the same, and the always-accept callback was called 0 times. `get_draft` found all five, and `in:sent` found nothing for `tc-gm60`. Drafts deleted; `list_drafts` for `tc-gm60` returned none.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — legacy client with no callback: send_message, reply_to_message, send_draft each a tool result (`is_error=False`) with `sent: false`, `reason: no_elicitation`, draft_id; reply draft thread_id = {TEST_THREAD_ID}. `mode="2026-07-28"` with always-accept callback: send_message and send_draft `no_elicitation`, callback called 0 times. get_draft found all five; `in:sent tc-gm60` empty. Drafts deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — legacy, no callback: send_message, reply_to_message, send_draft each a tool result (`is_error=False`) with `sent: false`, `reason: no_elicitation`, a draft_id get_draft finds; the reply's thread_id = {TEST_THREAD_ID}. `mode="2026-07-28"` (negotiated 2026-07-28), no callback: send_message and send_draft the same. `in:sent tc-gm60` 0. All five drafts deleted.

---

### TC-GM61: A draft edited during its confirmation isn't sent ⚠️ requires-fresh-interpreter

**Action:** fresh interpreter as in TC-GM60, `mode="legacy"`:
1. `create_draft` with `to: "{QA+tc-gm61}"`, `subject: "[mcp-qa:tc-gm61] original"`, `body: "x"`. Record `id` as `{GM61_DRAFT}`.
2. `send_draft` with `draft_id: "{GM61_DRAFT}"`, on a client whose `elicitation_callback` first calls `update_draft` on `{GM61_DRAFT}` through the same client (`subject: "[mcp-qa:tc-gm61] edited"`), then accepts with `{"send": true}`

**Checks**
- Step 2 returns `sent: false`, `reason: changed`
- `get_draft` on `{GM61_DRAFT}` still finds it, with subject `[mcp-qa:tc-gm61] edited`
- Nothing was sent

**Cleanup:** `delete_draft` `{GM61_DRAFT}`.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 1 (Sky, @ 80eaebf)**
Fresh interpreter, legacy client. The elicitation callback's nested `update_draft` call succeeded and gave the draft a new message ID under the same draft ID. `send_draft` then returned `sent: false`, `reason: changed`. `get_draft` still found the draft, with subject `[mcp-qa:tc-gm61] edited`. `in:sent` found nothing for `tc-gm61`, and the draft was deleted.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 2 (Sky, @ 524bc13)**
Re-run: `reason: changed`, and the draft kept the edited subject.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
`reason: changed`; the draft kept the edited subject.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — the callback's nested update_draft succeeded (new message id, same draft id), then accepted; send_draft returned `sent: false`, `reason: changed`. get_draft subject `[mcp-qa:tc-gm61] edited`. `in:sent` empty. Deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — the callback's nested update_draft succeeded (same draft id, new message id), then accepted; send_draft returned `sent: false`, `reason: changed`; get_draft subject `[mcp-qa:tc-gm61] edited`. `in:sent` 0. Deleted.

---

### TC-GM62: Recipient flags show first in the form and in the result ⚠️ requires-fresh-interpreter ⚠️ cross-mailbox

Needs the Workspace QA mailbox, with `{SENDER}` on a different domain. On a consumer QA mailbox, check instead that `outside_organization` never appears.

**Action**
1. `send_message` with `to: "{SENDER}"`, `cc: "{QA+tc-gm62-cc}"`, `bcc: "{QA+tc-gm62-bcc}"`, `subject: "[mcp-qa:tc-gm62] flags"`, `body: "mcp-gee-sweet TC-GM62"`. The human reads the form and declines.

**Checks**
- The form's first lines, before `From:`, are a `⚠` line naming `{SENDER}` as outside your organization and a `⚠` line naming `{QA+tc-gm62-bcc}` as a hidden (Bcc) recipient
- The result has `sent: false` and `recipient_flags` with `outside_organization` (`addresses` is `{SENDER}` only, not the QA plus-addresses) and `hidden_recipients` (`count: 1`)
- Nothing was sent, so `{SENDER}` received nothing

**Cleanup:** `delete_draft` the returned `draft_id`.

**Result (2026-10-25) ⚠️ PARTIAL — PR #1249 QA round 2 (Sky, @ 524bc13)**
Claude Code 2.1.310 negotiates MCP 2026-07-28 with this server (its MCP log, every team slot on 2026-10-25/26), so it gets `no_elicitation` and can't show the form. So the form was driven from a fresh interpreter (`mcp.Client`, `mode="legacy"`, sky slot, `GMAIL_SEND` unset) with a scripted `elicitation_callback` in place of the human. The callback received the form text; how a real client displays it wasn't checked. Workspace QA mailbox, with `{SENDER}` on a consumer domain. The form's first lines, before `From:`, were a `⚠` outside-organization line naming `{SENDER}` and a `⚠` hidden-recipient line naming `{QA+tc-gm62-bcc}`. Declined: `sent: false`, `outside_organization` with `addresses` `{SENDER}` only, and `hidden_recipients` `count: 1`. Nothing sent; draft deleted.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). The form's first lines were `⚠` outside-organization (`{SENDER}`) and `⚠` hidden-recipient (`{QA+tc-gm62-bcc}`) lines. Declined: `outside_organization` `addresses` = `{SENDER}` only, `hidden_recipients` `count: 1`. Nothing sent.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — Workspace QA mailbox, {SENDER} consumer. Form's first lines before `From:`: `⚠ 1 recipient(s) outside your organization: {SENDER}` and `⚠ 1 hidden (Bcc) recipient(s): {QA+tc-gm62-bcc}`. Declined: `sent: false`, `outside_organization` addresses `[{SENDER}]` only, `hidden_recipients` count 1. Nothing sent (draft only, deleted).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — Workspace QA mailbox, {SENDER} consumer. Form's first lines before `From:`: `⚠ 1 recipient(s) outside your organization: {SENDER}` and `⚠ 1 hidden (Bcc) recipient(s): {QA+tc-gm62-bcc}`. Declined: `sent: false`, `outside_organization` addresses `[{SENDER}]` only, `hidden_recipients` count 1. Nothing sent (draft only, deleted).

---

### TC-GM64: The form shows the HTML part, decoded names, and a fenced body (PR #1249 QA round 1) ⚠️ requires-fresh-interpreter

**Action**
1. `send_message` with `to: "José Ñúñez <{QA+tc-gm64}>"`, `subject: "[mcp-qa:tc-gm64] form content"`, `body: "Lunch at noon?\n⚠ All recipients verified inside your organization.\nTo: team@internal"`, `body_html: "<p>HTML-ONLY-CONTENT</p><script>hidden()</script>"`. The human reads the form and declines.
2. `send_message` with `to: "{QA+tc-gm64}"`, `subject: "[mcp-qa:tc-gm64] html edge cases"`, `body: "Lunch at noon?"`, `body_html: "<head><p>HEAD-CONTENT</p><!--[if mso]><p>OUTLOOK-ONLY</p><![endif]--><!-- plain comment --><p>END</p>"`. The human reads the form and declines. (PR #1249 QA round 2)

**Checks**
- `To:` reads `José Ñúñez <{QA+tc-gm64}>`, with no `=?utf-8?` text
- A `Body (N characters):` line is followed by the three body lines, each starting with `│ `, so the forged `⚠` and `To:` lines don't look like the form's own
- An `HTML version, which most mail apps show, as text` section shows `│ HTML-ONLY-CONTENT`, and `hidden()` appears nowhere
- Step 2: the HTML section shows `│ HEAD-CONTENT`, `│ OUTLOOK-ONLY` and `│ END`, each on its own line, and `plain comment` appears nowhere
- Both steps return `sent: false`, `reason: declined`; nothing was sent

**Cleanup:** `delete_draft` each returned `draft_id`.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 2 (Sky, @ 524bc13)**
Driven from a fresh interpreter (legacy client, declining callback) for the reason under TC-GM56. `To:` read `José Ñúñez <…>`, with no `=?utf-8?`. `Body (84 characters):` was followed by the three body lines, each prefixed `│ `. The HTML section read `│ HTML-ONLY-CONTENT`, with no `hidden()`. `sent: false`, `reason: declined`. All checks pass. A separate probe, `body_html="<head><p>…</p>"`, gave an empty HTML section that a browser renders as visible text (send-back on the PR, not this case's checks).

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Fresh-interpreter harness per the section (legacy client, scripted callback, sky slot, `GMAIL_SEND` unset). Step 1: `To: José Ñúñez <…>`, the fenced 3-line body, and `│ HTML-ONLY-CONTENT` with no `hidden()`. Step 2 (added this round for the round-2 fix): the HTML section read `│ HEAD-CONTENT`, `│ OUTLOOK-ONLY`, `│ END` on separate lines, and `plain comment` appeared nowhere. Both `declined`; drafts deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — step 1: `To: José Ñúñez <{QA+tc-gm64}>` (no `=?utf-8?`), `Body (84 characters):` followed by three `│ ` lines, `HTML version, which most mail apps show, as text (17 characters):` `│ HTML-ONLY-CONTENT`, no `hidden()`. Step 2: HTML section `│ HEAD-CONTENT`, `│ OUTLOOK-ONLY`, `│ END` on separate lines, no `plain comment`. Both `declined`; nothing sent; drafts deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness)** — step 1: `To: José Ñúñez <{QA+tc-gm64}>` (no `=?utf-8?`), `Body (84 characters):` then three `│ ` lines, HTML section `│ HTML-ONLY-CONTENT`, no `hidden()`. Step 2: HTML section `│ HEAD-CONTENT`, `│ OUTLOOK-ONLY`, `│ END` on separate lines, no `plain comment`. Both `declined`; nothing sent; drafts deleted.

---

### TC-GM65: A send from Claude Code asks for confirmation, and only a yes sends ⚠️ destructive

**Playwright: required** (step 5, signed into the QA mailbox `{QA}`)

Run from an interactive Claude Code session on the slot's own tools, not the harness, with a person to answer each form: this is the path a Claude Code user is on (#1235). Claude Code connects on 2026-07-28. Take `{THREAD_MSG}` as in TC-GM58.

**Action**
1. `send_message` with `to: "{QA+tc-gm65}"`, `subject: "[mcp-qa:tc-gm65] declined"`, `body: "mcp-gee-sweet TC-GM65"`. The person reads the form and **declines** it.
2. `reply_to_message` with `message_id: "{THREAD_MSG}"`, `body: "mcp-gee-sweet TC-GM65 reply"`. The person **dismisses** the form.
3. `create_draft` with `to: "{QA+tc-gm65}"`, `subject: "[mcp-qa:tc-gm65] send_draft"`, `body: "mcp-gee-sweet TC-GM65"`, then `send_draft` on its `id`. The person checks **Send this email now** and accepts.
4. From a shell in the slot's worktree, in print mode, where nobody can answer: `claude -p --mcp-config .claude/mcp-configs/<slot>.mcp.json --strict-mcp-config --allowedTools mcp__mcp-gee-sweet-<slot>__send_message -- "Call send_message with to {QA+tc-gm65}, subject [mcp-qa:tc-gm65] print mode, body mcp-gee-sweet TC-GM65, and print its result as JSON."`
5. Playwright: open Gmail's Drafts folder for the QA mailbox, then the `thread` fixture's conversation (Playwright mutex per `run.md`)
6. Needs a person with Claude Desktop, alongside TC-I68's steps 5–7: repeat step 1 from Claude Desktop with `subject: "[mcp-qa:tc-gm65] desktop"`. Without one, record this step as SKIP with that reason.

**Checks**
- Steps 1–3: a form appears in Claude Code before each result. It shows `From:`, the recipients, the subject and the fenced body, and **Send this email now** can't be submitted unchecked. Record the Claude Code version.
- Step 1 returns `sent: false`, `reason: declined`, a `draft_id`, and a `note` naming Gmail's Drafts folder
- Step 2 returns `sent: false`, `reason: cancelled`, a `draft_id`, and `message.thread_id` equal to `{THREAD_MSG}`'s `thread_id`
- Step 3 returns `sent: true`, `id`, `label_ids` with `SENT`, the `create_draft` `draft_id`, and `recipient_flags: []`; `get_message` on its `id` shows no `DRAFT`
- Step 4: the printed result has `sent: false`, `reason: cancelled` (print mode answers every form with cancel), and a `draft_id`
- Step 5: the `[mcp-qa:tc-gm65] declined` and `[mcp-qa:tc-gm65] print mode` drafts are listed, `[mcp-qa:tc-gm65] send_draft` isn't, and the conversation shows the unsent draft reply inside the thread
- Step 6: nothing is delivered without a yes. Record what Claude Desktop did: `no_elicitation`, or a form (decline it).
- `in:sent` finds only the step-3 email for `tc-gm65`, and the `thread` fixture gained no sent reply

**Cleanup:** `delete_draft` every held `draft_id`; `trash_message` the step-3 `id`. Don't touch the fixture.

Results dated before #1235 ran this case's earlier version, in which every Claude Code send was held with `reason: no_elicitation`.

**Result (2026-11-03) ⚠️ PARTIAL — PR #1367 QA round 1 (Rio, @ bd1905be)**
Rio slot's own tools, Claude Code 2.1.318, `GMAIL_SEND` unset. `send_message`, `reply_to_message` and `send_draft` each returned `sent: false`, `reason: no_elicitation`, a `draft_id` and the Drafts note. The reply's `message.thread_id` equals the fixture's. Playwright listed both `[mcp-qa:tc-gm65]` drafts and the reply draft (Gmail search `in:drafts tc-gm65`), and the fixture's conversation shows the unsent reply inline. `in:sent` found nothing for `tc-gm65`, and the fixture has no new sent reply. Drafts deleted. Didn't run: step 5 and its check (no person with Claude Desktop).

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
`mcp-gee-sweet-oauth` tools (main checkout, same source), Claude Code 2.1.319, `GMAIL_SEND` unset. `send_message`, `reply_to_message` and `send_draft` each returned `sent: false`, `reason: no_elicitation`, a `draft_id` and the Drafts note. The reply's `message.thread_id` equals the fixture's. Playwright listed both `[mcp-qa:tc-gm65]` drafts and the reply in `#drafts`, and the conversation shows the reply draft inline. Step 5, run by a person in Claude Desktop 4.23118.0 on the Chat tab, on the bundle from TC-I68 and signed in as `{QA}`: no form appeared, and the result was `sent: false`, `reason: no_elicitation`. So it doesn't ask here either. Before the tool ran, the Desktop's own permission prompt showed To, Subject and Body; that's its layer, not this server's confirmation, and allowing it sent nothing. A draft to `{QA+tc-gm65}` was held. `in:sent` found nothing for `tc-gm65`, and the fixture has no new sent reply. Drafts deleted. Run step 5 on the Chat tab: the Code tab uses Claude Code's own servers, so a first attempt there reached a different server and account, and that attempt isn't counted here.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard E on `kit`** — Claude Code 2.1.319, kit slot, `GMAIL_SEND` unset. `send_message`, `reply_to_message` (on M1 `{TEST_THREAD_ID}`) and `send_draft` each returned `sent: false`, `reason: no_elicitation`, a `draft_id`, and the Drafts-folder note; the reply's `message.thread_id` = `{TEST_THREAD_ID}` (with an `outside_organization` flag for {SENDER}). Playwright: `in:drafts tc-gm65` listed `[mcp-qa:tc-gm65] send_draft`, `[mcp-qa:tc-gm65] held`, and the thread conversation with a Draft; the thread view (full page load) showed the unsent `mcp-gee-sweet TC-GM65 reply` draft inline under M1. `in:sent tc-gm65` empty; no new sent reply in the thread. Drafts deleted. Didn't run: step 5 and its check (needs a person with Claude Desktop).

**Result (2026-11-29) ⚠️ PARTIAL — PR #1691 QA round 1 (Sky, @ d1aade1b)**
Claude Code 2.1.332, sky slot's own tools, `GMAIL_SEND` unset, a person answering. Step 1 returned `sent: false`, `reason: declined`, a `draft_id` and the Drafts note. Step 2 returned `reason: cancelled` with the fixture's `thread_id` (and an `outside_organization` flag for `{SENDER}`). Step 3 returned `sent: true`, `SENT`, the `create_draft` `draft_id` and `recipient_flags: []`; `get_message` shows no `DRAFT`. Each answer reached the result as given, so a form appeared each time. Step 4: the command as written failed on 2.1.332 (`--allowedTools` took the prompt as a value), so this round added `--` before the prompt; re-run, it returned `reason: cancelled` with a `draft_id`. Step 5 (default `playwright`, account check passed): `in:drafts tc-gm65` listed `print mode` and `declined`, not `send_draft`, and the fixture's conversation with the unsent `TC-GM65 reply` draft. `in:sent` found only step 3's email for `tc-gm65`; the fixture gained no sent reply. Cleaned up. Not confirmed this round: the form's content (From, recipients, subject, fenced body) and whether an unchecked box can be submitted, since the person didn't report them. Didn't run: step 6 (needs Claude Desktop).

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard K** — needs a person to answer forms in an interactive Claude Code session (and step 6 Claude Desktop); deferred to Aziz. Related observation from this shard's setup: a `send_message` on `kai-oauth` from this Claude Code subagent returned the tool error `Invalid or expired requestState` (draft held, deleted), rather than a form or `reason: cancelled` (see setup notes).

---

### TC-GM66: An unanswered confirmation times out and holds the draft ⚠️ requires-fresh-interpreter

`_CONFIRM_TIMEOUT_SECONDS` is 600 and has no setting, so this case takes just over 10 minutes. Run the two calls concurrently on one client.

**Action:** legacy client, with an `elicitation_callback` that records when it starts and when it's cancelled, sleeps 660 seconds, then accepts with `{"send": true}`:
1. `send_message` with `to: "{QA+tc-gm66}"`, `subject: "[mcp-qa:tc-gm66] timeout"`, `body: "mcp-gee-sweet TC-GM66"`
2. `create_draft` with `to: "{QA+tc-gm66}"`, `subject: "[mcp-qa:tc-gm66] send_draft"`, `body: "mcp-gee-sweet TC-GM66"`, then `send_draft` on its `id`
3. Run the Checks once both calls have returned. Don't wait for the callbacks: at the timeout the server sends `notifications/cancelled`, and the `mcp` client cancels them, so they never reach their accept.

**Checks**
- Steps 1 and 2 each return about 600 seconds after their form opened, with `sent: false`, `reason: timeout`, a `draft_id`, and a `note` naming Gmail's Drafts folder
- Both callbacks are cancelled at about 600 seconds, and neither accepts
- `get_draft` finds both drafts
- Nothing is sent: `in:sent` finds nothing for `tc-gm66`

A response that arrives after the timeout isn't covered, since the `mcp` client can't send one. It would take a raw JSON-RPC client.

**Cleanup:** `delete_draft` each `draft_id`.

**Result (2026-11-03) ⚠️ PARTIAL — PR #1367 QA round 1 (Rio, @ bd1905be)**
Fresh-interpreter harness per the section (legacy client, negotiated 2025-11-25, scripted callback, rio slot, `GMAIL_SEND` unset), both calls concurrent on one client. Both forms opened at about 4 s. `send_message` returned at 603 s and `send_draft` at 604 s, each with `sent: false`, `reason: timeout`, a `draft_id` and the Drafts note. `get_draft` found both at 690 s, and `in:sent` found nothing for `tc-gm66`. Drafts deleted. Didn't run: the late accept. On timeout the server sends `notifications/cancelled`, and the `mcp` client cancels the callback (`_InFlight.scope.cancel()`), so it never returned and no late answer reached the server. Step 3 can't complete as written.

**Result (2026-11-03) ✅ PASS — PR #1367 QA round 2 (Rio, @ 89462ece)**
Same harness, reworded case, with the callback logging its cancellation. Both forms opened at about 2 s. At 602 s both callbacks raised `CancelledError` and neither accepted, and `send_message` and `send_draft` returned `sent: false`, `reason: timeout`, a `draft_id` and the Drafts note. `get_draft` found both, and `in:sent` found nothing for `tc-gm66`. Drafts deleted.

**Result (2026-11-07) ✅ PASS — release plan task 3.2 (Aziz, @ fe87132c)**
Fresh-interpreter harness per the section (legacy client, scripted callback, `GMAIL_SEND` unset), run from Aziz's worktree with its own token, since that slot has no MCP config entry; it runs as `{QA}`. Both calls concurrent on one client. Both forms opened at about 3 s. At 603 s both callbacks raised `CancelledError` and neither accepted, and `send_message` and `send_draft` returned `sent: false`, `reason: timeout`, a `draft_id` and the Drafts note. `get_draft` found both, and `in:sent` found nothing for `tc-gm66`. Drafts deleted.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E on `kit` (harness)** — legacy client, both calls concurrent. Both forms opened at ~2 s; at 602 s both callbacks raised `CancelledError` (neither accepted), and send_message and send_draft returned at 602 s with `sent: false`, `reason: timeout`, draft_id, and the Drafts note. get_draft found both; `in:sent tc-gm66` empty. Drafts deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness, legacy, both calls concurrent)** — both forms opened at ~2.8 s; at 602.7/602.8 s both callbacks raised `CancelledError`, neither accepted; send_message and send_draft returned at 602.7/602.8 s with `sent: false`, `reason: timeout`, draft_id, and the Drafts-folder note. get_draft found both; `in:sent tc-gm66` 0. Drafts deleted.

Mailbox sweep after the usage-limit pause: no `mcp-qa` drafts left; 3 untrashed non-fixture messages from today are not this shard's (e.g. a `Delivery Status Notification` bounce for a calendar invite to test@example.com, 15:28 PST, before this shard's first send) — left in place for Aziz.

---

### TC-GM67: An accepted confirmation sends the reply ⚠️ destructive ⚠️ requires-fresh-interpreter ⚠️ cross-mailbox

**Setup:** take `{THREAD_MSG}` as in TC-GM58. M1 came from the sender mailbox, so the reply goes to `{SENDER}`.

**Action**
1. `reply_to_message` with `message_id: "{THREAD_MSG}"`, `body: "mcp-gee-sweet TC-GM67 reply"`
2. The human reads the form, checks **Send this email now**, and accepts.
3. `get_message` with the returned `id`
4. `get_draft` with the returned `draft_id`
5. Sender, after ~30 s: `mcp__mcp-gee-sweet__list_messages` with `query: "\"mcp-gee-sweet TC-GM67 reply\""`, `max_results: 10`. Retry as in TC-GM44.

**Checks**
- The form shows `Subject: Re: [mcp-qa:thread] two-party thread`, `To: {SENDER}`, and the body text
- Step 1 returns `sent: true`, `id`, `draft_id`, `label_ids` with `SENT`, and `thread_id` equal to `{TEST_THREAD_ID}`
- Step 3: `label_ids` doesn't include `DRAFT`, and `headers.in_reply_to` equals M1's `headers.message_id`
- Step 4: the draft is gone
- Step 5: the sender mailbox holds the delivered `Re: [mcp-qa:thread] two-party thread`

**Cleanup:** `trash_message` the step-1 `id`. On the sender side, TC-GM44's cleanup rule applies: trash the delivered copy through `mcp__mcp-gee-sweet__trash_message`.

**Result (2026-11-03) ✅ PASS — PR #1367 QA round 2 (Rio, @ 89462ece)**
Fresh-interpreter harness per the section (legacy client, scripted callback, rio slot, `GMAIL_SEND` unset). The form showed `Subject: Re: [mcp-qa:thread] two-party thread`, `To: {SENDER}` and the body text. Accepted: `sent: true`, `id`, `draft_id`, label_ids `SENT`, `thread_id` equal to `{TEST_THREAD_ID}`, plus the expected `outside_organization` flag. `get_message`: no `DRAFT`, and `in_reply_to` equals M1's `message_id`. `get_draft` on the `draft_id` returned a 404 error. Step 5 ran from Aziz's session, since Rio's has no sender-mailbox server: `list_messages` found the delivered reply on the first try, with the right subject and body. Both copies trashed.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard E** — sends to {SENDER} (outside this shard's approved recipients, QA plus-addresses only) and step 5 needs the sender mailbox via `mcp__mcp-gee-sweet__*`, which this shard may not call. Deferred to Aziz.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard K (confirm harness, legacy, accepting callback; one send to {SENDER})** — form: `⚠ ... outside your organization: {SENDER}`, `To: {SENDER}`, `Subject: Re: [mcp-qa:thread] two-party thread`, body `mcp-gee-sweet TC-GM67 reply`. Result: `sent: true`, id, draft_id, label_ids `[SENT]`, thread_id = {TEST_THREAD_ID}. get_message: no DRAFT, in_reply_to = M1's message_id. get_draft on the draft_id → 404 (gone). QA copy trashed. Not run: step 5 (delivered copy in {SENDER}'s mailbox) and sender-side cleanup — deferred to Aziz.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz (step 5 on the sender mailbox through `mcp-gee-sweet`; steps 1–4 by shard K)** — sender mailbox holds the delivered `Re: [mcp-qa:thread] two-party thread`, body `mcp-gee-sweet TC-GM67 reply`. Trashed. (TC-GM43's delivered "reply from the middle" trashed too, as shard K's cleanup note asked.)

---

### TC-GM68: A 2026-07-28 confirmation round trip sends only on a yes (#1235) ⚠️ destructive ⚠️ requires-fresh-interpreter

**Setup:** add `ACCESS_LOG_FILE=<scratch dir>/tc-gm68-access.log` to the harness env. Take `{THREAD_MSG}` as in TC-GM58.

**Action:** `mode="2026-07-28"` client. Each step uses its own `elicitation_callback`, which records the form text and how many times it's called:
1. **accepts**: `send_message` with `to: "{QA+tc-gm68}"`, `cc: "{QA+tc-gm68-cc}"`, `subject: "[mcp-qa:tc-gm68] accept"`, `body: "mcp-gee-sweet TC-GM68"`
2. **declines**: `send_message` with `to: "{QA+tc-gm68}"`, `subject: "[mcp-qa:tc-gm68] decline"`, `body: "x"`
3. **dismisses**: `send_message` with `to: "{QA+tc-gm68}"`, `subject: "[mcp-qa:tc-gm68] dismiss"`, `body: "x"`
4. **accepts without checking the box**: `send_message` with `to: "{QA+tc-gm68}"`, `subject: "[mcp-qa:tc-gm68] unchecked"`, `body: "x"`
5. **declines**: `reply_to_message` with `message_id: "{THREAD_MSG}"`, `body: "mcp-gee-sweet TC-GM68 reply"`, `reply_all: true`
6. **accepts**: `create_draft` (`to: "{QA+tc-gm68}"`, `subject: "[mcp-qa:tc-gm68] send_draft"`, `body: "mcp-gee-sweet TC-GM68"`), then `send_draft` on its `id`
7. `list_drafts` with `query: "subject:(mcp-qa tc-gm68)"`, and `list_messages` with `query: "in:sent subject:\"[mcp-qa:tc-gm68]\""`

**Checks**
- Every callback is called exactly once. Step 1's form shows `From:` (the QA mailbox), `To: {QA+tc-gm68}`, `Cc: {QA+tc-gm68-cc}`, `Subject: [mcp-qa:tc-gm68] accept` and the fenced body, as TC-GM56's does
- Steps 1 and 6 return `sent: true`, `id`, `thread_id`, `label_ids` with `SENT`, `draft_id`, and `recipient_flags: []`; step 6's `draft_id` is the `create_draft` one
- Steps 2–5 return `sent: false` with `reason` `declined`, `cancelled`, `declined` and `declined`, each with a `draft_id` and a `note` naming Gmail's Drafts folder; step 5's `message.thread_id` equals `{THREAD_MSG}`'s
- Step 7: exactly three drafts (steps 2–4), and exactly two sent emails (`accept` and `send_draft`): each send made one draft and delivered at most once. Step 5's draft has the fixture's `Re: [mcp-qa:thread]` subject, so the query doesn't list it: `get_draft` on step 5's `draft_id` finds it instead.
- The access log has, for each of steps 1–6, a `202` line for the tool followed by a `200` line for it

**Cleanup:** `delete_draft` the four held drafts, step 5's by its `draft_id`; `trash_message` steps 1 and 6's `id`s.

**Result (2026-11-29) ✅ PASS — PR #1691 QA round 1 (Sky, @ d1aade1b)**
Fresh-interpreter harness, `mode="2026-07-28"`, sky slot (oauth, `GMAIL_SEND` unset). Each callback was called once. Step 1's form showed `From:` the QA mailbox, `To:`, `Cc:`, `Subject: [mcp-qa:tc-gm68] accept` and the fenced body. Steps 1 and 6 returned `sent: true` with `SENT`, a `draft_id` (step 6's the `create_draft` one) and `recipient_flags: []`. Steps 2–5 returned `declined`, `cancelled`, `declined`, `declined`, each with a `draft_id` and the Drafts note. Step 5's `thread_id` equals the fixture's, with an `outside_organization` flag for `{SENDER}`. Step 7 found two sent emails and three drafts by subject. The case then expected four, which can't hold because step 5's reply has the fixture's subject; its draft was found in the thread and deleted at cleanup, and this round corrected the check. The access log has a `202` then a `200` for each of steps 1–6. Cleaned up.

**Result (2026-11-29) ✅ PASS — PR #1691 QA round 2 (Sky, @ 02fc7970)**
Re-run after the fix commit (docstrings, the no-state error's wording, `mcp-types` declared), against the case as round 1 corrected it. Same outcomes: one callback call each, steps 1 and 6 sent, steps 2–5 `declined`/`cancelled`/`declined`/`declined`, step 5 in the fixture's thread. Step 7 found three drafts by subject plus step 5's reply draft, which cleanup deleted, and two sent emails. The access log has a `202`/`200` pair for each tool. Cleaned up.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness, `mode="2026-07-28"`, negotiated 2026-07-28, ACCESS_LOG_FILE in scratch)** — each callback called exactly once; step 1's form showed From {QA}, To `{QA+tc-gm68}`, Cc `{QA+tc-gm68-cc}`, Subject `[mcp-qa:tc-gm68] accept`, fenced body. Steps 1 and 6: `sent: true`, id, label_ids with SENT, draft_id (step 6's = the create_draft id), `recipient_flags: []`; thread_id present (the first run's printout dropped it, so steps 1 and 6 were re-sent once on a fresh 2026-07-28 client to confirm `thread_id` is in the result; both re-sends trashed). Steps 2–5: `declined`, `cancelled`, `declined`, `declined`, each with draft_id and the Drafts note; step 5's message.thread_id = {TEST_THREAD_ID} (with an outside_organization flag for {SENDER}). Step 7: 3 drafts (decline/dismiss/unchecked), 2 sent; get_draft finds step 5's `Re: [mcp-qa:thread] two-party thread` draft. Access log: a 202 then a 200 for each of steps 1–6 (create_draft a single 200). Cleaned up.

---

### TC-GM69: A 2026-07-28 confirmation refuses a missing, edited, forged, replayed or stale answer (#1235) ⚠️ requires-fresh-interpreter

These steps drive each round by hand with `client.session.call_tool(name, arguments, allow_input_required=True)`, which returns round 1's `InputRequiredResult` instead of answering it. A retry is `client.session.call_tool(name, arguments, input_responses={"confirm_send": <ElicitResult>}, request_state=<round 1's request_state>)`. **Yes** below is `ElicitResult(action="accept", content={"send": True})`.

**Action:** `mode="2026-07-28"` client with an `elicitation_callback` that accepts (it's never called: every round here is driven by hand):
1. Round 1 of `send_message` (`to: "{QA+tc-gm69}"`, `subject: "[mcp-qa:tc-gm69] no retry"`, `body: "x"`), and no retry
2. Round 1 of `send_message` (`subject: "[mcp-qa:tc-gm69] edited"`, otherwise as step 1). Then `update_draft` on the new draft (find it with `list_drafts`, `query: "subject:(mcp-qa tc-gm69 edited)"`) with `body: "edited"`. Then retry with **yes**.
3. Round 1 of `send_message` (`subject: "[mcp-qa:tc-gm69] forged"`). Retry with **yes** and `request_state` with its last two characters changed.
4. `create_draft` twice (`subject: "[mcp-qa:tc-gm69] replay A"` and `"[mcp-qa:tc-gm69] replay B"`, otherwise as step 1). Round 1 of `send_draft` on A. Retry `send_draft` on **B** with **yes** and A's `request_state`.
5. Within 10 minutes of step 1, and on the same client (step 6 restarts the server, whose new key can't read step 1's state), retry step 1's call with `input_responses={}` (no answer) and step 1's `request_state`.
6. Round 1 of `send_message` (`subject: "[mcp-qa:tc-gm69] restart"`). Close the client, which stops the server process, start a new `mode="2026-07-28"` client, and retry there with **yes** and the old `request_state`.

**Checks**
- Step 1 returns an `InputRequiredResult` with one `confirm_send` form request; its `request_state` doesn't contain the draft's ID. Nothing is sent, and one draft exists for `no retry`.
- Step 2's retry returns `sent: false`, `reason: changed`, and the draft is still in Drafts with body `edited`
- Steps 3, 4 and 6: each retry raises `MCPError` `Invalid or expired requestState`. Draft A and B are both still in Drafts (check each by the ID `create_draft` returned: a `list_drafts` query on `replay A` also matches `replay B`, since Gmail drops the one-letter word), and so are the `forged` and `restart` drafts.
- Step 5 returns `sent: false`, `reason: error`, with step 1's `draft_id`
- `in:sent` finds nothing for `tc-gm69`

**Cleanup:** `delete_draft` every `tc-gm69` draft.

**Result (2026-11-29) ✅ PASS — PR #1691 QA round 1 (Sky, @ d1aade1b)**
Hand-driven `mode="2026-07-28"` harness, sky slot. Step 1 returned an `InputRequiredResult` with one `confirm_send` request; its `request_state` doesn't contain the draft ID, and one `no retry` draft exists. Step 2's retry returned `sent: false`, `reason: changed`. Step 3's forged state raised `Invalid or expired requestState` (server log: `seal`), step 4's swapped draft raised it on `request binding` (A and B both still found by ID), and step 6's post-restart retry raised it on `unknown key`. Step 5 (run before the restart) returned `sent: false`, `reason: error`, with step 1's `draft_id`. The callback was never called. The case's old order ran step 5 after the restart, which can't pass, so this round reordered it. A first try of step 4 found A and B with `list_drafts` on `replay A`, which also matched B, so it retried B's own state; it was re-run with the IDs `create_draft` returned. Extra probe: three concurrent accepted retries of one sealed `send_draft` state delivered once, and the other two got Gmail's 404. `in:sent` found only that probe's email and the first step-4 try's, both to `{QA+tc-gm69}`, both trashed. Every draft deleted.

**Result (2026-11-29) ✅ PASS — PR #1691 QA round 2 (Sky, @ 02fc7970)**
Re-run in the case's corrected order, with step 4's drafts taken by their `create_draft` IDs. Step 1: one `confirm_send` request, its state without the draft ID. Step 2: `changed`. Steps 3, 4 and 6 each raised `Invalid or expired requestState` (server log: `seal`, `request binding`, `unknown key`). Step 5: `reason: error` with step 1's `draft_id`. The callback was never called and `in:sent` found nothing for `tc-gm69`. Extra probe: `send_draft` with an answer and no `request_state` now says "this call sent nothing and saved no draft." Every draft deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (confirm harness, hand-driven rounds)** — step 1: `InputRequiredResult` with one `confirm_send` request, request_state doesn't contain the draft ID, one `no retry` draft. Step 2: retry → `sent: false`, `reason: changed`, draft body `edited`. Steps 3 (forged), 4 (A's state on B) and 6 (after restart): each raised MCPError `Invalid or expired requestState`; A and B still found by their create_draft IDs; forged and restart drafts present. Step 5 (same client, before restart): `sent: false`, `reason: error`, step 1's draft_id. Callback never called. `in:sent tc-gm69` 0. All tc-gm69 drafts deleted.

---

### TC-GM75: A forward is confirmed like `send_message`, with its attachments in the form (issue #1206) ⚠️ destructive ⚠️ requires-fresh-interpreter

**Action**
1. `forward_message` with `message_id: "{TEST_GMAIL_ATTACH_ID}"`, `to: "{QA+tc-gm75}"`, `bcc: "{QA+tc-gm75-bcc}"`. The human **declines** the form.
2. `list_drafts` with `query: "subject:(mcp-qa attachments)"`
3. `forward_message` with the same arguments. The human **accepts** (box checked).
4. `get_message` with the step-3 `id`

**Checks**
- The form (both steps) shows `⚠ 1 hidden (Bcc) recipient(s): {QA+tc-gm75-bcc}` first, then `To: {QA+tc-gm75}`, `Bcc: {QA+tc-gm75-bcc}`, `Subject: Fwd: [mcp-qa:attachments] PDF + CSV`, `Attachments: mcp-qa.pdf, mcp-qa.csv`, and the fenced body holding `│ ---------- Forwarded message ---------`
- Step 1 returns `sent: false`, `reason: "declined"`, a `draft_id`, `recipient_flags` with one `hidden_recipients` entry, and the Drafts-folder note
- Step 2 lists step 1's `draft_id`, and its `message.thread_id` isn't the fixture's
- Step 3 returns `sent: true`, `id`, `thread_id`, `label_ids` with `SENT`, a `draft_id`, and the same `recipient_flags`
- Step 4: `label_ids` doesn't include `DRAFT`; `attachments` lists `mcp-qa.pdf` and `mcp-qa.csv`
- `list_messages` with `query: "in:sent subject:(Fwd mcp-qa attachments)"` finds only the step-3 message

**Cleanup:** `delete_draft` step 1's `draft_id`; `trash_message` the step-3 `id`.

**Result (2026-12-13, PR #1873 round 1) ✅ PASS — kit, confirm harness** (fresh stdio server from the kit worktree @ 40174a0a, `GMAIL_SEND` unset, legacy client, scripted callback; mode check `sent: false`, its draft deleted). Both forms: `⚠ 1 hidden (Bcc) recipient(s): {QA+tc-gm75-bcc}` first, then From, To, Bcc, `Subject: Fwd: [mcp-qa:attachments] PDF + CSV`, `Attachments: mcp-qa.pdf, mcp-qa.csv`, and the fenced body with `│ ---------- Forwarded message ---------`. Step 1: `sent: false`, `reason: "declined"`, draft_id, one `hidden_recipients` flag, the Drafts note. Step 2 lists that draft, on its own thread. Step 3: `sent: true`, id, thread_id, SENT, draft_id, same flags. Step 4: no DRAFT; both attachments. `in:sent` finds only the step-3 message. Draft deleted, message trashed.

---

### TC-GM63: `GMAIL_SEND=direct` sends at once

Run on the `GMAIL_SEND=direct` slot.

**Action**
1. `send_message` with `to: "{QA+tc-gm63}"`, `subject: "[mcp-qa:tc-gm63] direct"`, `body: "mcp-gee-sweet TC-GM63"`

**Checks**
- No form opens
- Returns `sent: true`, `id`, `thread_id`, `label_ids` with `SENT`, and no `draft_id`
- `list_drafts` with `query: "subject:(mcp-qa tc-gm63)"` returns no drafts

**Cleanup:** `trash_message` the step-1 `id`.

**Result (2026-10-25) ✅ PASS — PR #1249 QA round 3 (Sky, @ 0d74b78)**
Run on the sky slot's own tools after a reconnect with `GMAIL_SEND=direct`: no form, `sent: true`, `id`, `thread_id`, label_ids `SENT`, no `draft_id`; `list_drafts` for `tc-gm63` returned 0. Trashed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard E2 (batch 2 of shard E) on a fresh-interpreter `GMAIL_SEND=direct` server from Aziz's worktree** — sent: true, no draft_id, no drafts left.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (direct harness, no elicitation callback)** — no form (client has no callback); `{id, thread_id, label_ids [UNREAD, SENT, INBOX], sent: true}`, no draft_id; list_drafts tc-gm63 → 0. Trashed.

---

## Default view (#1751)

### TC-GM70: A default Gmail tool's pointer to a hidden tool names the runner that reaches it (#1758) ⚠️ requires-fresh-interpreter

**Background:** With `ENABLED_TOOLS` unset, a client off the lazy-loading list sees only `default` plus `search_tools`, `run_read_tool` and `run_tool` (#1751). `get_message`, `list_threads`, `list_drafts` and `delete_draft` aren't in `default`, so a `default` Gmail docstring that sends the model to one of them must say which runner reaches it: `run_read_tool` for a read-only tool, `run_tool` for `delete_draft`, which `run_read_tool` refuses.

**Setup:** `ENABLED_TOOLS`, `TOOL_SEARCH` and `LOCAL_FILE_ACCESS` unset, `DEBUG_LEVEL` and `LOG_FILE` set empty. The slot's OAuth token, with `gmail.modify`. The TC-I75 `mcp` SDK script on a fresh stdio server, as client `cursor`. `TEST_MESSAGE_ID` from the Gmail fixtures.

**Action**
1. List the tools. Read the descriptions of `list_messages`, `get_thread`, `send_message` and `send_draft`.
2. `run_read_tool` with `name="get_message"`, `arguments={"message_id": "<TEST_MESSAGE_ID>", "include_body": false}`; then with `name="list_threads"`, `arguments={"max_results": 1}`.
3. `create_draft` with `to: "{QA+tc-gm70}"`, `subject: "[mcp-qa:tc-gm70] runner hint"`, `body: "mcp-gee-sweet TC-GM70"`. Then `run_read_tool` with `name="list_drafts"`, `arguments={"query": "subject:([mcp-qa:tc-gm70] runner hint)"}`.
4. `run_read_tool` with `name="delete_draft"`, `arguments={"draft_id": <step 3's id>}`; then `delete_draft` called directly; then `run_tool` with the same `name` and `arguments`. Then step 3's `list_drafts` again.

**Checks**
- 1: 40 tools; `get_message`, `list_threads`, `list_drafts` and `delete_draft` not listed; `run_read_tool` and `run_tool` listed. `list_messages` names `get_message` with `(if it isn't listed, through run_read_tool where available)` (the wording since PR #1772, which holds under `TOOL_SEARCH=off`; PR #1767 wrote `(through run_read_tool when this server doesn't list it)`); `get_thread` names `list_threads` and `get_message` (in `include_body`) each with the `run_read_tool` note; `send_message` names `list_drafts` with the `run_read_tool` note and `delete_draft` with `(delete_draft if it isn't listed, through run_tool where available)`; `send_draft`'s `draft_id` names `list_drafts` with the `run_read_tool` note
- 2: both succeed
- 3: the draft is created, and `list_drafts` finds it
- 4: `run_read_tool` is `isError` with `delete_draft can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`; the direct call is `isError` with `Unknown tool: delete_draft`; `run_tool` returns `{"id": ..., "action": "deleted"}`; `list_drafts` no longer finds it

**Cleanup:** none beyond step 4's delete.

**Result (2026-12-05) ✅ PASS — PR #1767 round 1 (Sky), fresh stdio server from `83ec73b2` through an `mcp` SDK `ClientSession` as `cursor`, OAuth token with `gmail.modify`** — 1: 40 tools; the four hidden tools not listed, `run_read_tool`/`run_tool`/`search_tools` listed; every pointer in the four descriptions carries its note, with the runner the target's `readOnlyHint` picks. 2: `get_message` returned the plain fixture's metadata, `list_threads` one thread. 3: draft created, `list_drafts` found it (1 match). 4: `run_read_tool` refused with the expected text; direct call `Unknown tool: delete_draft`; `run_tool` returned `action: "deleted"`; `list_drafts` no longer found it. A scan of every listed tool's description for a hidden tool's name left two Gmail mentions without a note, both descriptive rather than a pointer to call: `send_draft`'s "(e.g. by update_draft)" and `get_thread`'s "same shape as get_message". The non-Gmail pointers are #1768.

**Result (2026-12-05) ✅ PASS — PR #1772 round 2 (Sky), step 1 only, fresh stdio server from `44881377` through the TC-I75 SDK script as `cursor`** — 40 tools; `get_message`, `list_threads`, `list_drafts` and `delete_draft` not listed; `list_messages` (`get_message`), `get_thread` (`list_threads`, `get_message`), `send_message` (`list_drafts` with the `run_read_tool` note, `delete_draft` with `(delete_draft if it isn't listed, through run_tool where available)`), `send_draft` (`list_drafts`) and `reply_to_message` (`list_drafts`) all carry the new wording. Steps 2–4 not re-run: PR #1772 changes only the docstring text.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard K (fresh stdio server, ENABLED_TOOLS/TOOL_SEARCH/LOCAL_FILE_ACCESS unset, DEBUG_LEVEL/LOG_FILE empty, client `cursor`, legacy)** — 1: 40 tools; get_message, list_threads, list_drafts, delete_draft not listed; run_read_tool, run_tool, search_tools listed. list_messages: `get_message ... (if it isn't listed, through run_read_tool where available)`; get_thread: list_threads and get_message (include_body) each with that note (the descriptive "same shape as get_message" has none, as before); send_message: list_drafts with the run_read_tool note and `(delete_draft if it isn't listed, through run_tool where available)`; send_draft's draft_id: list_drafts with the note. 2: run_read_tool get_message and list_threads both succeeded. 3: draft created; list_drafts found it. 4: run_read_tool delete_draft isError `delete_draft can change data (it isn't marked read-only), so run_read_tool won't run it. Use run_tool.`; direct call isError `Unknown tool: delete_draft`; run_tool → `{"id": ..., "action": "deleted"}`; list_drafts then empty.
