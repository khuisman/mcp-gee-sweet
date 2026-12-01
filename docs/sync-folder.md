# `sync_folder` reference

`sync_folder` syncs files between a Google Drive folder and a local directory. Its tool description
covers what a caller needs to pick the tool and call it. This page holds the full rules behind it.
The tool isn't available when the server runs with `LOCAL_FILE_ACCESS=off`
([configuration](configuration.md#local-file-access)).

## Matching

Files are matched by name. For a Google Workspace file (Doc, Sheet, Slides) the export extension is
appended to form the local name: a Doc called `Notes` with `export_format='docx'` matches the local
file `Notes.docx`. Workspace files are skipped entirely when no `export_format` is given, except a
Doc produced by `convert_markdown`, which keeps its `.md` name and matches its local `.md` file
directly, whatever `export_format` is ([below](#convert_markdown)).

A name that isn't a single ordinary filename (it contains `/` or `\`, is `.` or `..`, and so on),
for a file or a subfolder on either side, is never synced. It's listed under `failed` (action
`unsafe_name` in a `dry_run`), unless it exists only on the side this direction wouldn't act on,
where it's skipped as usual.

A `.gee-sweet-partial-*` temp file that an interrupted download left locally is never synced. It's
listed under `skipped` (a `skip` action under `dry_run`).

## Deciding the action

For each matched name:

| Situation | Action |
|---|---|
| Drive only, direction includes download | download |
| Drive only, direction is `upload` | skip |
| Local only, direction includes upload | upload |
| Local only, direction is `download` | skip |
| Both sides, mtimes within 5 s | skip (already in sync) |
| Both sides, mtimes within 5 s, byte sizes differ | conflict, for every direction (content diverged, recency unknown) |
| Both sides, mtimes within 5 s, sizes match, md5 differs | conflict, for every direction (`use_checksum=True` only) |
| Both sides, local newer by more than 5 s | upload, if direction includes upload |
| Both sides, Drive newer by more than 5 s | download, if direction includes download |
| Both sides, the newer side is one the direction can't copy from | skip, listed under `conflicts` |

Modified times are compared in UTC. When a file is uploaded, its Drive `modifiedTime` is set to the
local file's mtime, so later syncs stay accurate. A `convert_markdown` Doc is the exception: its
changes are tracked through Drive properties and revision history instead
([below](#convert_markdown)).

### Why equal mtimes with different sizes are a conflict

Equal mtimes don't guarantee equal content. A rename in place (`mv` keeps the mtime) leaves a name
pointing at different bytes with an unchanged timestamp, which a plain equal-mtime skip would hide
for good. Drive's `size` is already in the folder listing, so the check costs one `stat` and runs
during `dry_run` too. It's always a conflict, never a transfer: the mtimes agree, so which side is
newer is unknown, and a directional sync already reports a conflict rather than overwrite a target it
can tell is newer. It applies only to non-Workspace files, since Workspace and `convert_markdown`
files report no `size`. A same-size content edit that also keeps the mtime still reads as in sync
unless `use_checksum=True`: hashing every within-tolerance pair by default would make every sync
read every file.

## `direction`

| Value | Behaviour |
|---|---|
| `bidirectional` (default) | The newer side wins. Drive-only files are downloaded, local-only files uploaded. |
| `upload` | Only pushes local changes to Drive. Drive-only and Drive-newer files are left alone. |
| `download` | Only pulls Drive changes locally. Local-only and local-newer files are left alone. |

## `use_checksum`

With `use_checksum=True`, every name present on both sides is checked for a content match (the local
file's md5 against Drive's `md5Checksum`) before the direction decision runs. A match is always in
sync, however far apart the modified times are. That includes a pair whose mtimes are within
tolerance and whose sizes match: a mismatch there means a same-size, mtime-preserving content change,
reported as a conflict for every direction. A within-tolerance pair whose sizes already differ is
reported by the size check without being read.

Every such file is read, so this costs a full read of the folder's matched content on every sync
(run concurrently, a few files at a time). It's skipped during `dry_run`, so a preview never turns
into a full read of every file: an affected step's reason ends in
`(checksum not verified in dry_run)`, since the real run may decide differently.

It catches the cases mtime alone gets wrong:

- A local overwrite that keeps the mtime hides a real change.
- A local regeneration that rewrites the same bytes reads as "local newer".
- A file created by `upload_file` (inline content, no local mtime to stamp) carries its upload time
  as `modifiedTime`, so a same-content local copy reads as changed.

A local read failure for one file (deleted, permission denied) puts that name under `failed` instead
of stopping the call. Only files with a real `md5Checksum` are hashed: Workspace files and
`convert_markdown` Docs have none and always use the mtime comparison. When the mtimes disagree, a
checksum mismatch changes nothing by itself; the name falls through to the same mtime-based decision
as with `use_checksum=False`.

## `recursive`

By default (`recursive=False`) only files directly inside `folder_id` and `local_path` are
considered. Subfolders on either side are ignored.

With `recursive=True`, subfolders matched by name (the same rules as files) are walked to any depth.
A subfolder present on one side only is descended into, and created on the missing side, only when
`direction` would create it there:

- A Drive-only subfolder is downloaded (its local directory created) when the direction includes
  download, and left alone under `upload`.
- A local-only subfolder is uploaded (a Drive folder created) when the direction includes upload,
  and left alone under `download`.

A subfolder left alone this way is listed under `folders_skipped` (relative path, with a trailing
`/`).

## `local_path`

A missing `local_path` plans as empty. It's created only at the first local write (a download, or a
Drive-only subfolder), so a `dry_run` or an upload-only sync never creates it.

## `dry_run`

With `dry_run=True` no file or folder is created or transferred, `local_path` included. `uploaded`,
`downloaded`, `skipped`, `conflicts` and `failed` are always empty in this mode, since nothing was
done to report there. The result instead has an `actions` list with `{name, action, reason}` for every
file considered at every level visited: the complete picture of what a real run would do and why.

## `convert_markdown`

With `convert_markdown=True`, local `.md` files are uploaded through Drive's own import conversion,
landing as Google Docs (still named `<name>.md`) instead of raw text files. It's the same mechanism as
`upload_local_file`'s `convert` parameter, and a Doc created either way is recognized here.

Drive's importer renders the Markdown, not this server's converter: `-` bullets at every level,
fenced code in a gray monospace box with a language label (`None` when it has no recognized
language), at the page margin even inside a list item, quotes without a border, and nested numbering
`1.` rather than `a.`. The full list is in
[known limitations](known-limitations.md). Leading YAML front matter is left out of the Doc.

On later syncs the converted Doc is matched back to its local `.md` file directly, independent of
`export_format` and of whether the later sync passes `convert_markdown=True` again, so edits
round-trip instead of re-uploading a duplicate every run. Matching is limited to Docs carrying an
internal Drive property this tool sets on conversion: a Doc a person happened to name `<name>.md` is
never mistaken for one and never has its content overwritten.

There is no reverse conversion. If the Doc is edited in Drive, or has no local counterpart at all,
that entry is listed under `conflicts` instead of downloaded.

A converted Doc's changes aren't judged from `modifiedTime`, which Drive updates minutes behind a
Docs edit. The local `.md` is compared with the mtime recorded at its last upload, and a Drive edit is
detected from the Doc's revision history (one extra metadata call per converted Doc per sync). A Doc
edited in Drive is a conflict even when the local `.md` changed too, rather than being overwritten by
the upload; clear it with [`resolve`](#resolve). A local change made within seconds of the previous
upload waits for a later sync. A Doc converted by an older version of this tool keeps the
`modifiedTime` comparison until it's next re-uploaded.

A `.md` previously synced with `convert_markdown=False` can't be promoted to a Doc in place. That
entry is listed under `failed` with a message saying so; delete it in Drive and sync again to convert
it.

## `resolve`

`resolve` clears `convert_markdown` conflicts one Doc at a time, keeping the Doc's file ID, and so its
sharing, comments and links. It maps a name exactly as `conflicts` reports it (`sub/notes.md` under
`recursive`) to one of:

- **`keep_drive`**: accept the Doc's current Drive version as the new baseline. Nothing in Drive
  changes, and the local `.md` is recorded as matching it, so use this only once the local file holds
  exactly the Doc's content (carry the Drive edits in first). If the local file has edits of its own,
  merge them and use `keep_local` instead, or those edits never reach Drive. From then on, a local
  change uploads as usual. It also moves a Doc converted by an older version of this tool onto the
  revision-history check.
- **`keep_local`**: re-upload the local `.md` over the Drive version, in place. The Drive edits are
  overwritten (they stay in the Doc's version history). Not allowed with `direction='download'`.

Every name must be a `convert_markdown` Doc with a matching local `.md` that this sync would list
under `conflicts`. Otherwise the call returns an error listing each bad name and changes nothing;
there's no folder-wide form. With `dry_run=True`, `actions` previews each one as a `keep_drive` or
`keep_local` action. If the Doc is edited in Drive again between the plan and the write, it stays
under `conflicts`. Checking the names costs one read-only planning pass before a real run.

## `result_local_path`

With `result_local_path` set, the result is written to that file or directory instead of returned
inline, bypassing the response-size cap (`MAX_TOOL_RESPONSE_CHARS`,
[configuration](configuration.md)). This suits a large recursive sync or preview whose result would
otherwise go over it. The call returns a manifest (`{local_path, bytes_written, folder_id, dry_run}`)
instead of the sync result.

It must not be `local_path` or a path inside it: `local_path` is scanned as sync input on every call,
so a manifest written there would show up as a new local-only file on the next sync (and be uploaded
on a real run). A path that resolves inside `local_path` raises `ValueError`. A path ending in `/` is
a directory, created if missing. A file in place of a parent directory, or at a path ending in `/`,
raises `ValueError`; an existing file at a plain file path is replaced. Both checks run before any
transfer or local write.

## Progress

Transfers within each level run concurrently. If the caller supplied a `progressToken`, a
`notifications/progress` update is sent as each upload or download completes. Skips and conflicts
send none, and neither does a `dry_run`, since nothing is transferred. `progress` is a running count
of transferred files with no `total` (a recursive walk doesn't know the file count up front); the
message adds the running byte total, e.g. `notes.txt: upload_ok, 40231 bytes so far`.

## Result

- `uploaded`, `downloaded`, `skipped`, `conflicts`, `failed`: relative paths (the file name at the
  top level, `subdir/name` for a nested match under `recursive`). Always empty under `dry_run`.
- `folders_skipped`: relative subfolder paths not entered. Always empty without `recursive`.
- `resolved`: the names `resolve` was applied to. A `keep_local` name is also under `uploaded`.
- `size_bytes`: bytes transferred, uploads plus downloads.
- `dry_run`: the flag as passed.
- `actions`: under `dry_run` only, `{name, action, reason}` for every file considered at every level.

Each `failed` entry is `{name, error}`, plus a `fileId` in one case: a `convert_markdown` upload whose
`create()` succeeded in Drive but whose follow-up metadata call failed. That `fileId` names a real,
already-created Drive file, not something the next sync will create again.

A result over the response-size cap raises `ValueError`; a recursive sync or preview over many files
is the most likely way to reach it. Pass `result_local_path` to write it to disk instead.
