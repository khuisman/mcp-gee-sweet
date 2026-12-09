# Routing Drive's Markdown Import Paths Through Our Converter (#1113)

**Date:** 2026-12-09
**Status:** Proposed. Three decisions for the maintainer (below) and five live probes come before any implementation ticket.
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

#814 relies on one fact: an upload adds exactly one revision, the import, and `_converted_md_drive_state` finds it as the first revision after the baseline. A write through our converter is several Docs API requests: a clear on a re-upload, the phase-1 `batchUpdate`, the image-retry resends, `fill_tables`' batches, and the anchor pass. #814 measured that consecutive edits merge (revision 2 was replaced by revision 3), but it never measured a write spread over seconds of separate batches. If the write leaves two or more revisions, "the first revision after the baseline" is an intermediate one, and every later sync reports a Drive edit that never happened. That fails toward a conflict, not toward data loss, but it would happen on every Doc with a table.

**Proposed rule.** Add one property, `geeSweetFilledAt` (this machine's clock, stamped once the last write request returns). Identify the import as **the last revision after the baseline whose `modifiedTime` is at or before `filledAt + _CONVERTED_MD_CLOCK_SKEW`**, not the first one after the baseline. Then:

- No revision after the baseline yet, or the sync is within a settle window of `filledAt` (its length comes from probe P2): `pending`, as today.
- A revision after that cutoff: `changed`.
- Otherwise the identified revision is recorded as `geeSweetImportRevision`, and from then on the check is #814's ID comparison, unchanged.

A Doc without `filledAt` (one Drive's import made, or a write that failed partway) keeps today's first-revision-after-baseline rule. Drive's import adds a single revision, so that rule is correct for those Docs and they need no migration.

**Alternative considered:** poll `revisions.list` after the write until the write's last revision appears, and stamp it then, as `_await_import_write` does for `version`. That gives up the lazy, no-wait design #814 chose, and it still needs a time comparison against Drive's clock to know which revision is the last. It isn't recommended unless P2 shows the lazy rule can't tell the write's revisions apart.

**The window this leaves.** An edit made within the skew after the write, which Drive merges into the write's last revision, isn't detected. Today's rule has the same gap for the import (`_CONVERTED_MD_IMPORT_WINDOW` is 600 s), so this doesn't make it wider.

### 3. Property writes around a write that can fail partway

Drive's import is atomic: the `create()` or `update()` either lands or it doesn't. Ours isn't. Each re-upload is therefore wrapped in two `files.update` metadata calls:

1. **Before the clear** (after the existing planned-revision guard): `baseline` = the latest revision, `importRevision` = null, `filledAt` = null, `uploadedAt` = now. The source mtime is left alone.
2. **After the write succeeds:** `sourceMtime` = the planned local mtime, `filledAt` = now, plus `modifiedTime` (topic 4).

If the write fails partway, step 2 never runs. The old `sourceMtime` then reads as "local changed". `filledAt` is null, so the Drive side falls back to the `uploadedAt` window, which finds the partial write's revision and reads it as unchanged. The next sync uploads again, so a failed write retries itself instead of turning into a conflict. Probe P4 checks that a properties-only `files.update` adds no revision; if it did, step 1 would move the baseline it has just recorded.

**A new Doc whose write fails** after the create is removed, as `import_csv_to_sheet` does (#1574, `_discard_new_spreadsheet`): deleted, or trashed when `capabilities.canDelete` is false. The call returns `{"error"}` alone. `_create_doc_with_content` keeps the Doc today and returns `{"error", "docId"}`. That fits `create_doc`, whose caller named the Doc, but not a sync, where a half-written Doc that carries the markers would be matched and treated as this file's Doc from then on. `upload_local_file` gets the same rule, since it replaces an import that was all-or-nothing.

### 4. `keep_local`'s same-file-ID re-upload

`_replace_doc_content` clears and refills the Doc in place, so the file ID, sharing, comments and inbound links survive, as #860 requires. `keep_local` already goes through the re-upload path, so it needs nothing of its own beyond topic 3's property writes.

Something does change. `docs/known-limitations.md` tells a `keep_local` caller "the edit stays in the Doc's version history". That holds for Drive's in-place re-import. It doesn't hold for a Docs API clear: `docs/design/doc-replace-backup.md` measured that Docs merges the revision current before the clear into the clear's own revision "straight away, however old it is", on a Doc idle for 7 minutes. If that also happens when the previous revision is an hours-old edit by another user (probe P5), a `keep_local` through our converter destroys the Drive edit it overrides. See decision 2.

### 5. The `modifiedTime` restamp

For these Docs it goes away. There is no import, so `_await_import_write` has nothing to wait for. The Docs backend moves `modifiedTime` minutes after a Docs API edit (#814's measurement), so no restamp sent at write time would stick anyway. `modifiedTime` = the local mtime goes into step 2's update, at no extra cost, and is documented as overwritten minutes later. Change detection never reads it for these Docs (#814), so this is cosmetic, as it already is today. `_restamp_modified_time` stays for every other conversion type.

### 6. The Docs API cost of a large sync

| Write | Drive's import today | Our converter |
|---|---|---|
| New Doc | Drive: create, 1–2 `version` polls, restamp | Drive: create, post-write stamp. Docs: 1 `batchUpdate`, plus per table a `get` and fill batches, plus the anchor pass's `get` and `batchUpdate` when a `#slug` link is present. Each local image: upload, share, revoke, delete (topic 7) |
| Re-upload | Drive: revisions read, 1 update with media | Drive: revisions read, 2 property updates, a backup copy and its delete (decision 2). Docs: 2 `get`s, the clear `batchUpdate`, then as for a new Doc |

Google publishes a Docs API limit of 60 write requests a minute per user, the same ceiling `import_csv_to_sheet` hit in #1573 (confirm it in P1). Drive's per-user limit is far higher. So an initial sync of 500 plain `.md` files costs at least 500 Docs writes, at least 8 minutes, where it now takes Drive's time. Each later re-upload costs at least 2 writes. `sync_folder` runs each level's transfers in an unbounded task group, and `upload_local_folder` runs 4 at a time. Neither handles a 429 from Docs, and the Docs fill has no 429 handling of its own.

**Required, not optional:** one Docs write pause per call, the `_RateLimitPause` pattern from `files.py` (#1573). Every Docs `batchUpdate` the call makes goes through it, a 429 pauses every write and resends only the one that was refused, and a 5xx is never resent. It also needs a concurrency cap below the default executor's size, as `_CSV_WRITE_CONCURRENCY` has. That needs a hook into `_apply_doc_content`, `fill_tables` and `_resolve_heading_anchors` so one sender carries their writes. That hook is the biggest piece of code in this work. Without it, a sync of more than about 60 changed files fails partway on every run.

## Three problems the ticket didn't name

### 7. Images land in the synced folder

`_apply_doc_content` uploads a local image to `_image_folder(target_folder_id, parents)`, which for these paths is the folder being uploaded or synced. It uploads with `skip_if_exists=False` and never deletes the file. Under `sync_folder`:

- The uploaded copy is a Drive-only file on the next sync. Bidirectional downloads it next to the local original.
- The local image is usually synced itself, as a plain file. The embed then adds a second Drive file with the same name, and `drive_map` reports a `collision`, so that image fails on every sync from then on.
- Every re-upload adds another copy.

**Proposed:** after the embed, delete each image file the call uploaded (`lifecycle.created_file_ids`). Docs keeps its own copy of an embedded image (confirm with P3), and the delete follows #1574's delete-or-trash rule. The upload still goes to the target folder: a service account has no My Drive to use instead, and the folder's listing for this level was read before any write started. Under `upload_local_folder`, the same delete keeps a folder upload from gaining image files the caller never listed. A `drive:` source or a URL source uploads nothing, so nothing changes for it.

### 8. The backup copy lands in the synced folder too

`_replace_doc_content` copies the Doc next to itself before the clear and deletes the copy once the write lands. On a failure it keeps the copy, named `"<title> (backup before replace)"`, inside the synced folder, where the next sync finds it as a Drive-only Doc with no convert marker. It also costs one copy (2.5–4 s, measured in #878) and one delete for every re-upload. See decision 2.

### 9. Partial writes are visible

Between the clear and the last fill batch, a collaborator who opens the Doc sees it empty or half-written. With Drive's import they never see that. The window is seconds for most files but longer when the shared pause (topic 6) is holding writes back. This should be documented, not designed away: Docs has no transaction to put around several batches.

## Decisions for the maintainer

These change what gets built, so they're listed here instead of being settled in the proposal. Each has a recommendation, and none is settled yet.

1. **Replace Drive's engine for `.md`, or add a switch?** (a) Replace it outright: one engine for Markdown, D4 retired, the EP-5 to EP-7 QA columns back to C1–C16. (b) Add `engine=` (or similar), defaulting to ours, and keep Drive's as an opt-in for a fast bulk sync. **Recommendation: (a).** A switch doubles the QA matrix for EP-5 to EP-7, and Drive's rendering changes without a release, so its column can never stay green. The cost is topic 6. If the maintainer judges the slower large initial sync unacceptable, (b) is the fallback.
2. **Backup copy on a re-upload.** (a) Keep `_replace_doc_content`'s backup for every re-upload. (b) Skip it for a plain `upload` step and keep it for `keep_local`. (c) Skip it for both. **Recommendation: (b).** A plain upload only runs when the Doc is unchanged since our last write (#814), so its old content is what the previous local file rendered, and a failed write retries itself (topic 3). `keep_local` overrides a Drive edit, which may survive nowhere else (topic 4, P5). Under (b) a kept backup still lands in the synced folder after a failure, and the failure result names it, as `update_doc_from_file`'s does.
3. **Docs already made by Drive's import.** (a) Leave each one until its local file changes, so its next re-upload re-renders it through our converter. (b) Add an explicit way to re-render without a local change. **Recommendation: (a).** It needs no new surface, and the mixed state is visible only as rendering. Under (b), a re-render would overwrite any Drive edit that #814 can't see on a legacy Doc.

## Live probes before implementation

Per CLAUDE.md's "Verify a ticket's API premise live before implementing", each of these is a premise the proposal depends on. None has been run. This doc is static analysis of the code at the snapshot commit.

| # | Question | Decides |
|---|---|---|
| P1 | The Docs API's per-user write limit, as seen live: 429s under a burst of `batchUpdate`s from one identity, OAuth and a service account | topic 6's pause and concurrency cap |
| P2 | How many Drive revisions a `_create_doc_with_content` write leaves (a plain file, one with 2 tables and an anchor link, one with images), and how long until the last one appears in `revisions.list` | topic 2's rule and its settle window |
| P3 | Does an embedded image survive deleting the Drive file it was inserted from? | topic 7 |
| P4 | Does a properties-only `files.update` on a Doc add a revision or move `version` in a way `revisions.list` shows? | topic 3 |
| P5 | Is a Drive edit (by another user, hours old) still in the Doc's revision history after a `_replace_doc_content` clear? | topic 4, decision 2 |

## Proposed tickets, after the decisions and probes

1. A Docs write pause and concurrency cap for a multi-Doc call (topic 6). It also covers `create_doc`'s path, but by itself it changes nothing for a single Doc.
2. Uploaded image files are deleted after the embed (topic 7). For our converter in a folder-scoped call. Whether `create_doc` and `update_doc_from_file` should do the same is a separate question; this ticket doesn't change them.
3. The routing itself: `_upload_local_file` (EP-5, EP-6) and `_sync_level` (EP-7) send a `.md` through `_create_doc_with_content` or `_replace_doc_content`, with topics 1 to 5 and decision 2. It updates `known-limitations.md` (the Drive-import entry goes, and the `keep_local` history note changes), and the CLAUDE.md `transfer.py` bullets on the two conversion mechanisms and the restamp.
4. QA: retire D4, and the EP-5 to EP-7 columns of `docs_markdown.md` return to C1–C16. TC cases for a partial-write retry, image cleanup under bidirectional sync, a `keep_local` with a backup, and a 100-file sync under the pause.

Tickets 1 and 2 have no dependency on each other. Ticket 3 needs both.

## Out of scope

- **`.html`/`.htm` under `convert=True`.** Our converter takes HTML too, and the same rendering argument applies. It's a separate ticket, since it changes what a convert of an HTML file means and #814's properties are `.md`-only.
- **`.docx` and the Sheets and Slides conversions.** Our converter has no engine for them.
- **`upload_file(convert_to_doc=True)` for `html`/`text` content.** It stays on Drive's import. EP-8's Markdown moved to our converter in #1102.
