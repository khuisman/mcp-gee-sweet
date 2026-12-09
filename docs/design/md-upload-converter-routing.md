# Routing Drive's Markdown Import Paths Through Our Converter (#1113)

**Date:** 2026-12-09
**Status:** Decisions taken (maintainer, 2026-12-09: the three recommendations below). Live probes P1 to P5 run on 2026-12-09; results are in each topic and in "Live probes" below.
**Snapshot commit:** `d8b77470` on `develop`. Code: `_upload_local_file`, `_sync_level._run_one` and `_converted_md_drive_state` in `src/mcp_gee_sweet/tools/drive/transfer.py`; `_create_doc_with_content`, `_replace_doc_content` and `_apply_doc_content` in `src/mcp_gee_sweet/tools/docs/content.py`.

## Problem

Three entry points turn a local `.md` into a Doc through Drive's native Markdown import (D4 in `docs/qa/tests/docs_markdown.md`, #1101):

| EP | Call | Write today |
|---|---|---|
| EP-5 | `upload_local_file(convert=True)` | `files.create` with `text/markdown` media and the Doc mimeType, then the #1415 restamp |
| EP-6 | `upload_local_folder(convert=True)` | the same, per file, through `_upload_local_file` |
| EP-7 | `sync_folder(convert_markdown=True)` | a new Doc: the same create and restamp. A re-upload or `resolve='keep_local'`: one `files.update` with media, which re-imports in place |

Drive's engine renders differently from `create_doc(content_format="markdown")`. `docs/known-limitations.md` lists about twenty differences. It also changes without a release of this server: fenced code blocks differed between two baselines. Local and `drive:` images aren't embedded, and relative and `#anchor` links break. #1044's re-run adds one more: a fenced block inside a list item lands at the margin (F2 in `docs/qa/results/2026-11-05-markdown.md`).

The ticket asks the design to cover five things: the `properties` markers, #814's revision-based change detection, `keep_local`'s same-file-ID re-upload, the `modifiedTime` restamp, and the Docs API cost of a large sync. Tracing the code turned up three more, each of which blocks a straight swap: where images go, the backup copy, and a write that is no longer one call. Each is covered below.

## Proposal in one paragraph

For a `.md` source only, each entry point keeps its Drive-side checks and skip logic, then writes through the Docs tools' own path. A new Doc goes through `_create_doc_with_content`, with the file's folder as `source_dir` and the conversion markers in the create body. A re-upload goes through `_replace_doc_content`, which keeps the file ID. Two property writes go around each write, one before and one after. They keep #814's change detection correct when a write takes several requests or fails partway through. `.csv`, `.xlsx`, `.docx`, `.html`, `.htm` and `.pptx` stay on Drive's import. HTML could go through our converter as well, but this ticket doesn't cover it (see "Out of scope").

## The five topics the ticket names

### 1. The `properties` markers

These don't change. `_convert_properties` (the source name, or its `sha256:` digest past the 124-byte cap) and `_converted_md_upload_properties` go into the `files.create` body as they do now. That needs `_create_doc_with_content` (through `_create_doc_file`) to take extra `properties`. That is a new keyword, and `create_doc`'s own callers don't pass it. Recognition (`_converted_md_source_name`, `_is_converted_md_entry`) and every `skip_if_exists` match stay exactly as they are. A Doc made by Drive's import and one made by our converter carry the same markers, so a folder holding both kinds syncs the same way.

The Doc keeps its `.md` name, as Drive's import leaves it today. `_create_doc_with_content`'s `title` is the file name, `.md` included.

### 2. #814's change detection with a multi-request write

#814 relies on one fact: an upload adds exactly one revision, the import, and `_converted_md_drive_state` finds it as the first revision after the baseline. A write through our converter is several Docs API requests: a clear on a re-upload, the phase-1 `batchUpdate`, the image-retry resends, `fill_tables`' batches, and the anchor pass.

**Measured (P2).** Three new Docs were written through `_create_doc_with_content` under OAuth: plain text with a nested list, two tables plus an anchor link plus a code block, and a local image. Each took 4–11 s and left exactly **two** revisions. Revision 1 is the empty Doc `files.create` made. The second is the whole fill, merged into one revision: its ID was 3 or 7, so the intermediate revisions were already gone when first listed, and its `modifiedTime` was within 0.1 s of the write's end. The image Doc's fill revision was listed 1.5 s after its write returned. The other two Docs were first polled 11–17 s after theirs, and both revisions were already there. Nothing changed on any of them over the next 150 s.

So today's rule breaks on every new Doc, not only one with a table. A new Doc has no baseline, so the rule takes revision 1 (the empty create) as the import, and then the latest revision (the fill) reads as a Drive edit. Every later sync would report a conflict.

**No baseline for these Docs.** #814 stamps the latest revision from before a re-upload and looks for the import after it. That can't work for a re-upload through our converter, because the clear destroys that revision. `doc-replace-backup.md` measured the revision current before a clear merging into the clear's own revision, its ID a 404 at once, on Docs written 5 s and 7 minutes earlier, and P5 saw the same. So `baseline in ids` would be false on every re-upload of a Doc with content, and `_converted_md_drive_state` would always take its pruned-baseline branch. The rules below therefore don't use a baseline. They place our write by time alone, through **the write's revisions: those whose `modifiedTime` is at or after `uploadedAt - _CONVERTED_MD_CLOCK_SKEW`**. That holds whether the write cleared the Doc (re-upload), didn't need to (an empty Doc), or made it (a new Doc). Topic 3's step 1 sets `baseline` to null, so a value left by an earlier Drive import can't be read by mistake.

**Rule.** Add one property, `geeSweetFilledAt` (this machine's clock, stamped once the last write request returns). Among the write's revisions, identify the import as **the last one whose `modifiedTime` is at or before `filledAt + _CONVERTED_MD_CLOCK_SKEW`**. A new Doc's empty create revision is passed over, because the fill's revision comes after it and inside the cutoff. Then:

- No such revision yet, or the sync is within 60 s of `filledAt` (`_CONVERTED_MD_FILL_SETTLE`; P2 saw a fill revision listed 1.5 s after its write, so this is generous): `pending`, as today.
- A revision after that cutoff: `changed`.
- Otherwise the identified revision is recorded as `geeSweetImportRevision`, and from then on the check is #814's ID comparison, unchanged.

The cutoff is `filledAt`, not `uploadedAt`, so a write of any length is placed correctly. Today's check that a candidate more than `_CONVERTED_MD_IMPORT_WINDOW` after `uploadedAt` means `changed` doesn't apply to these Docs: `filledAt + skew` replaces it. A slow write that succeeds, held back by topic 6's pause, therefore never reads as a Drive edit.

Which rule applies is read from a marker, never guessed from the history: `geeSweetWriter` = `converter`, stamped in the create body of a new Doc and in topic 3's step 1 of a re-upload. A Doc without it was last written by Drive's import, which adds a single revision and clears nothing, so it keeps today's first-revision-after-baseline rule and needs no migration. A Doc with the marker and no `filledAt` is an unfinished write (topic 3).

**Alternative considered:** poll `revisions.list` after the write until the write's last revision appears, and stamp it then, as `_await_import_write` does for `version`. That gives up the lazy, no-wait design #814 chose, and it still needs a time comparison against Drive's clock to know which revision is the last. P2 shows the lazy rule can tell the write's revision apart, so this isn't needed.

**A later edit can merge into the write's revision (P5).** The service account's edit, made 6 minutes after the OAuth user's fill, didn't get a revision of its own. The fill's revision 3 was replaced by revision 4, timestamped at the edit and attributed to the OAuth user. That goes further than #814's measurement, where an edit 20 s after an import got its own revision. Detection still holds either way, because the merge gives a new ID and a later timestamp. If the import revision was recorded before the edit, 4 ≠ 3 reads as changed. If the first sync comes after the edit, the write's only remaining revision after the create is past `filledAt + skew`, so it reads as changed too. The attribution can't be trusted, though: a merged revision names whoever wrote first, so "surfacing who edited" (#814's out-of-scope item) shouldn't be built on `lastModifyingUser`.

**The window this leaves.** An edit merged into the write's revision within the skew (60 s) isn't detected. Today's rule has the same gap for the import (`_CONVERTED_MD_IMPORT_WINDOW` is 600 s), so this makes it narrower, not wider.

### 3. Property writes around a write that can fail partway

Drive's import is atomic: the `create()` or `update()` either lands or it doesn't. Ours isn't. Each re-upload is therefore wrapped in two `files.update` metadata calls:

1. **Before the clear** (after the existing planned-revision guard, and after the Doc's write budget is granted, topic 6): `writer` = `converter`, `baseline` = null, `importRevision` = null, `filledAt` = null, `stoppedAt` = null, `uploadedAt` = now, and `sourceMtime` = the epoch (`1970-01-01T00:00:00.000000Z`), a value any local file is newer than.
2. **After the write succeeds:** `sourceMtime` = the planned local mtime, `filledAt` = now, plus `modifiedTime` (topic 5).

A new Doc gets step 1's values in its `files.create` body, and step 2 after the fill.

**Where a failed write stopped is observed, never predicted.** The round-2 version of this doc stamped a predicted end (`writeBy`: a deadline plus `HTTP_TIMEOUT_SECONDS`). That doesn't bound a request: the timeout limits each socket operation, not the request, and a token refresh, its resend and the connect can all come first (`decision-http-socket-timeout.md`). No fixed margin is safe, so the doc no longer predicts one. Instead, a write that fails stamps `geeSweetStoppedAt` (this machine's clock, in a shielded, best-effort `files.update`), but only when it knows that nothing it sent can still land:

- **Known:** the failure came from outside a Docs request (an image step, the conversion of a cell), or the last Docs request was answered with a 4xx (`is_rejection`: it ran nothing). Every earlier request got its reply, so each revision the write made has a `modifiedTime` before that reply arrived, and so before `stoppedAt`, give or take the clock skew.
- **Not known:** the last Docs request got no reply (a socket timeout, a transport error), got a 5xx, or was abandoned by a cancellation. Any of these may still be applied after the call returns, so no time can be stamped as its end. `stoppedAt` stays null.

Rio's round-3 alternative was to treat a late revision as ours when it was made by this identity. P5 rules that out: a merged revision names whoever wrote first, so the service account's edit showed under the OAuth user's name.

If the write fails partway, step 2 never runs, and the Doc carries the marker with no `filledAt`: **an unfinished write**. `_converted_md_drive_state` gets a branch for it, ahead of the baseline branch, with two cases:

- **`stoppedAt` set:** the Drive side reads as unchanged when the latest revision is at or before `stoppedAt + _CONVERTED_MD_CLOCK_SKEW`, since every revision from `uploadedAt - skew` to there is the partial write's, however many it left. A later revision reads as changed. The import revision is never recorded in this state. The epoch `sourceMtime` reads as "local changed", even when the local file is older than the last good upload (a rollback), which would otherwise be a conflict. So the next sync uploads again, and a failed write retries itself instead of turning into a conflict. That step gets its own reason ("the last upload didn't finish; uploading again"), not the "changed Ns after the last upload" wording an epoch stamp would otherwise produce.
- **`stoppedAt` null** (a write that ended unobserved, a process killed mid-write, or a `stoppedAt` stamp that failed): the write's own revisions can't be told from a Drive edit, so it's a `conflict` with its own reason: "the last upload of this file was interrupted, so a Drive edit since then can't be told apart from the partial upload; re-sync with resolve 'keep_local' to upload the file again". `keep_local` is the right answer in nearly every case, and it keeps a backup copy (decision 2), so a Drive edit made meanwhile isn't lost. `keep_drive` is refused for this state, since it would record a half-written Doc as matching the file. That's a new eligibility rule in `_apply_resolve`.

The cost of the `stoppedAt` case is a window: a Drive edit made between `uploadedAt` and `stoppedAt + skew`, which is the write's own run time plus 60 s, is overwritten by the retry. The Doc is half-written at that point anyway, and today's rule has a 600 s window for the import revision. The cost of the null case is a conflict the caller resolves by hand. It's limited to a write that ends with no answer to its last request or with a cancellation, which is rarer than a refusal.

**Measured (P4).** A properties-only `files.update` adds no revision: on all three P2 Docs the revision list was unchanged 30 s after it. It does move `version` (6 to 7) and `modifiedTime` (to the update's own time), neither of which this change detection reads. So step 1 and step 2 put no revision of their own among the write's revisions.

**A new Doc whose write fails** after the create is removed, as `import_csv_to_sheet` does (#1574, `_discard_new_spreadsheet`): deleted, or trashed when `capabilities.canDelete` is false. The call returns `{"error"}` alone. `_create_doc_with_content` keeps the Doc today and returns `{"error", "docId"}`. That fits `create_doc`, whose caller named the Doc, but not a sync, where a half-written Doc that carries the markers would be matched and treated as this file's Doc from then on. `upload_local_file` gets the same rule, since it replaces an import that was all-or-nothing.

### 4. `keep_local`'s same-file-ID re-upload

`_replace_doc_content` clears and refills the Doc in place, so the file ID, sharing, comments and inbound links survive, as #860 requires. `keep_local` already goes through the re-upload path, so it needs nothing of its own beyond topic 3's property writes.

Something does change. `docs/known-limitations.md` tells a `keep_local` caller "the edit stays in the Doc's version history". That holds for Drive's in-place re-import. It doesn't hold for a Docs API clear: `docs/design/doc-replace-backup.md` measured that Docs merges the revision current before the clear into the clear's own revision "straight away, however old it is", on a Doc idle for 7 minutes.

**Measured (P5).** The service account edited a Doc the OAuth user had written through `_create_doc_with_content`. Ten minutes later the OAuth user replaced its content through `_replace_doc_content`. The revision holding the service account's edit was gone from the list at once, `revisions.get` on it answered 404, and it was still a 404 two minutes later. So a `keep_local` through our converter does destroy the Drive edit it overrides, and only the backup copy keeps it. That is why decision 2 keeps the backup for `keep_local`. P5 used a 10-minute-old edit, not one hours old, but `doc-replace-backup.md` already found the merge happens "however old it is".

### 5. The `modifiedTime` restamp

For these Docs it goes away. There is no import, so `_await_import_write` has nothing to wait for. The Docs backend moves `modifiedTime` minutes after a Docs API edit (#814's measurement), so no restamp sent at write time would stick anyway. `modifiedTime` = the local mtime goes into step 2's update, at no extra cost, and is documented as overwritten minutes later. Change detection never reads it for these Docs (#814), so this is cosmetic, as it already is today. `_restamp_modified_time` stays for every other conversion type.

### 6. The Docs API cost of a large sync

| Write | Drive's import today | Our converter |
|---|---|---|
| New Doc | Drive: create, 1–2 `version` polls, restamp | Drive: create, post-write stamp. Docs: 1 `batchUpdate`, plus per table a `get` and fill batches, plus the anchor pass's `get` and `batchUpdate` when a `#slug` link is present. Each local image: upload, share, revoke, delete (topic 7) |
| Re-upload | Drive: revisions read, 1 update with media | Drive: revisions read, 2 property updates, a backup copy and its delete (decision 2). Docs: 2 `get`s, the clear `batchUpdate`, then as for a new Doc |

Google publishes a Docs API limit of 60 write requests a minute per user, the same figure as the Sheets limit `import_csv_to_sheet` hit in #1573. Drive's per-user limit is far higher.

**Measured (P1).** 120 one-character `batchUpdate`s, 8 in flight, against one scratch Doc per identity. The service account had 92 land before its first refusal, 7.7 s in; OAuth had 73 land, 5.6 s in. After that 28 and 30 were refused. Every refusal was a 429 naming the limit "Quota group for write operations per minute per user" of `docs.googleapis.com`. So the limit is enforced per user and is refused with a 429. A short burst gets past 60 before the first refusal, but the sustained rate over a minute wasn't measured, so the design plans for 60. Because the limit counts per user, two concurrent calls from one identity share it.

So an initial sync of 500 plain `.md` files costs at least 500 Docs writes, about 8 minutes at 60 a minute, where it now takes Drive's time. Each later re-upload costs at least 2 writes. `sync_folder` runs each level's transfers in an unbounded task group, and `upload_local_folder` runs 4 at a time. Neither handles a 429 from Docs, and the Docs fill has no 429 handling of its own.

**A Doc waits for its budget before it starts writing.** The number of Docs writes a Doc needs is known from its conversion before any write: a clear on a re-upload, the phase-1 batch, each table's fill batches, the anchor pass. A Doc reserves that many from the call's write budget (a token bucket at 60 a minute) before topic 3's step 1, so the wait for quota falls before `uploadedAt`, not inside the write. An image-retry resend or a 429 can still cost writes the reservation didn't cover. Those go through the pause below. A write held up that way takes longer, but its length changes nothing for change detection: a successful write is placed by `filledAt`, and a failed one by its observed `stoppedAt` (topic 3).

**Required, not optional:** one Docs write pause per call, the `_RateLimitPause` pattern from `files.py` (#1573). Every Docs `batchUpdate` the call makes goes through it, a 429 pauses every write and resends only the one that was refused, and a 5xx is never resent. It also needs a concurrency cap below the default executor's size, as `_CSV_WRITE_CONCURRENCY` has. That needs a hook into `_apply_doc_content`, `fill_tables` and `_resolve_heading_anchors` so one sender carries their writes. That hook is the biggest piece of code in this work. Without it, a sync of more than about 60 changed files fails partway on every run.

## Three problems the ticket didn't name

### 7. Images land in the synced folder

`_apply_doc_content` uploads a local image to `_image_folder(target_folder_id, parents)`, which for these paths is the folder being uploaded or synced. It uploads with `skip_if_exists=False` and never deletes the file. Under `sync_folder`:

- The uploaded copy is a Drive-only file on the next sync. Bidirectional downloads it next to the local original.
- The local image is usually synced itself, as a plain file. The embed then adds a second Drive file with the same name, and `drive_map` reports a `collision`, so that image fails on every sync from then on.
- Every re-upload adds another copy.

**Proposed:** after the embed, delete each image file the call uploaded (`lifecycle.created_file_ids`), following #1574's delete-or-trash rule. The upload still goes to the target folder: a service account has no My Drive to use instead, and the folder's listing for this level was read before any write started. Under `upload_local_folder`, the same delete keeps a folder upload from gaining image files the caller never listed.

**Measured (P3).** P2's image Doc embedded a local PNG, which was uploaded to the scratch folder. That Drive file was then deleted outright (not trashed). Ten minutes later the Doc's inline object still had its `contentUri`, which still served the PNG, and a `files.copy` of the Doc made after the delete still held the image. Docs keeps its own copy of an embedded image, so deleting the uploaded file is safe.

**`auto_downscale`.** None of the three tools takes the parameter, so the routed paths pass `False`. An image over Google's limits is then refused before any upload (`prepare_local_image`) and written as its alt text, so no resized copy is ever made. A `drive:` source or a URL source uploads nothing under `False`. If a later ticket exposes `auto_downscale` on these tools, it creates files in two places. An oversized local image uploads resized bytes to the target folder. An oversized `drive:` image is copied by `downscale_drive_file` as `"<name> (resized)"` next to its original, which can be any folder, the synced one included. Both go into `lifecycle.created_file_ids`, so the same delete covers them.

### 8. The backup copy lands in the synced folder too

`_replace_doc_content` copies the Doc next to itself before the clear and deletes the copy once the write lands. On a failure it keeps the copy, named `"<title> (backup before replace)"`, inside the synced folder, where the next sync finds it as a Drive-only Doc with no convert marker. It also costs one copy (2.5–4 s, measured in #878) and one delete for every re-upload. See decision 2.

### 9. Partial writes are visible

Between the clear and the last fill batch, a collaborator who opens the Doc sees it empty or half-written. With Drive's import they never see that. The window is seconds for most files (4–11 s in P2). It is longer when a 429 holds a write back. A Doc's budget is granted before its clear, so the wait for quota itself never falls inside it. This should be documented, not designed away: Docs has no transaction to put around several batches.

## Decisions (maintainer, 2026-12-09)

These change what gets built, so they were put to the maintainer rather than settled in the proposal. **The maintainer took the recommendation on all three:** 1(a), 2(b), 3(a). The options are kept below for the record.

1. **Replace Drive's engine for `.md`, or add a switch?** (a) Replace it outright: one engine for Markdown, D4 retired, the EP-5 to EP-7 QA columns back to C1–C16. (b) Add `engine=` (or similar), defaulting to ours, and keep Drive's as an opt-in for a fast bulk sync. **Recommendation: (a).** A switch doubles the QA matrix for EP-5 to EP-7, and Drive's rendering changes without a release, so its column can never stay green. The cost is topic 6. If the maintainer judges the slower large initial sync unacceptable, (b) is the fallback.
2. **Backup copy on a re-upload.** (a) Keep `_replace_doc_content`'s backup for every re-upload. (b) Skip it for a plain `upload` step and keep it for `keep_local`. (c) Skip it for both. **Recommendation: (b).** A plain upload only runs when the Doc is unchanged since our last write (#814), so its old content is what the previous local file rendered, and a failed write retries itself (topic 3). `keep_local` overrides a Drive edit, and P5 showed the clear removes that edit from the revision history, so the backup is the only copy left (topic 4). Under (b) a kept backup still lands in the synced folder after a failure, and the failure result names it, as `update_doc_from_file`'s does.
3. **Docs already made by Drive's import.** (a) Leave each one until its local file changes, so its next re-upload re-renders it through our converter. (b) Add an explicit way to re-render without a local change. **Recommendation: (a).** It needs no new surface, and the mixed state is visible only as rendering. Under (b), a re-render would overwrite any Drive edit that #814 can't see on a legacy Doc.

## Live probes

Per CLAUDE.md's "Verify a ticket's API premise live before implementing", each of these is a premise the proposal depends on. All five ran on 2026-12-09, from a fresh interpreter on `develop` at the snapshot commit. P2, P3 and P5 ran through the real `_create_doc_with_content` and `_replace_doc_content` (`auth._build_context()`), the rest through `googleapiclient` directly. Each used a scratch folder in the team's Shared Drive, trashed afterwards. OAuth was the Workspace user, and the service account is Content manager on the Shared Drive. Each probe ran once, so none of the counts is a distribution.

| # | Question | Result | Decides |
|---|---|---|---|
| P1 | The Docs API's per-user write limit under a burst of `batchUpdate`s, OAuth and a service account | 429 "write operations per minute per user", after 73 (OAuth) and 92 (SA) writes landed in 6–8 s | topic 6: the pause and cap are needed |
| P2 | How many Drive revisions a `_create_doc_with_content` write leaves (plain; 2 tables, an anchor link and code; an image), and when they're listed | Two: the empty create and one merged fill revision, listed as soon as 1.5 s after the write, stable for 150 s | topic 2's rule; a 60 s settle window |
| P3 | Does an embedded image survive deleting the Drive file it was inserted from? | Yes: `contentUri` still served the PNG 10 min later, and a copy made after the delete held it | topic 7 |
| P4 | Does a properties-only `files.update` on a Doc add a revision? | No (it moves `version` and `modifiedTime`, which this detection doesn't read) | topic 3 |
| P5 | Is another user's Drive edit still in the history after a `_replace_doc_content` clear? | No: its revision 404s at once and 2 min later. Also, that edit had merged into the earlier fill revision | topic 4, decision 2; topic 2's merge note |

## Proposed tickets

1. A Docs write pause and concurrency cap for a multi-Doc call (topic 6). It also covers `create_doc`'s path, but by itself it changes nothing for a single Doc.
2. Uploaded image files are deleted after the embed (topic 7). For our converter in a folder-scoped call. Whether `create_doc` and `update_doc_from_file` should do the same is a separate question; this ticket doesn't change them.
3. The routing itself: `_upload_local_file` (EP-5, EP-6) and `_sync_level` (EP-7) send a `.md` through `_create_doc_with_content` or `_replace_doc_content`, with topics 1 to 5 and decision 2. It updates `known-limitations.md` (the Drive-import entry goes, and the `keep_local` history note changes), and the CLAUDE.md `transfer.py` bullets on the two conversion mechanisms and the restamp.
4. QA: retire D4, and the EP-5 to EP-7 columns of `docs_markdown.md` return to C1–C16. TC cases for a partial-write retry, image cleanup under bidirectional sync, a `keep_local` with a backup, and a 100-file sync under the pause.

Tickets 1 and 2 have no dependency on each other. Ticket 3 needs both.

## Out of scope

- **`.html`/`.htm` under `convert=True`.** Our converter takes HTML too, and the same rendering argument applies. It's a separate ticket, since it changes what a convert of an HTML file means and #814's properties are `.md`-only.
- **`.docx` and the Sheets and Slides conversions.** Our converter has no engine for them.
- **`upload_file(convert_to_doc=True)` for `html`/`text` content.** It stays on Drive's import. EP-8's Markdown moved to our converter in #1102.
