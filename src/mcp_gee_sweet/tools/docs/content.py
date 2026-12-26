"""Docs content tools: create or replace a doc from Markdown/HTML, read its structure, find text.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Helpers (`_to_doc_requests`, `_html_to_doc_requests`) and tools (`create_doc`,
`write_doc_content`, `create_doc_from_file`, `update_doc_from_file`,
`get_doc_structure`, `find_in_doc`). `_apply_doc_content` is shared by
`create_doc`/`create_doc_from_file`/`write_doc_content`, and `create_doc`'s body,
`_create_doc_with_content`, by `upload_file`'s Markdown Doc (imported lazily, since this
module imports `drive/transfer.py`); `_replace_doc_content` (clear, then insert, as
separate `batchUpdate` calls because of the same-batch `insertText` style-inheritance
quirk) by `write_doc_content`/`update_doc_from_file`. Every caller converts first
(#1240): `_convert_doc_content` (Markdown → HTML → AST → phase-1 requests, one
`asyncio.to_thread` call) runs before the doc is created, read, copied, or cleared, so a
conversion that raises or is cancelled leaves it as it was; `_apply_doc_content` takes
that `ConvertedContent`. Never move a conversion step back after the create or the
clear. Every image's request is built with a placeholder URI. An image that isn't
embedded, because it failed to resolve or Docs couldn't fetch it (an SVG badge), is
written as its alt text, keeping its link (`emitter.image_fallback_requests`, #1099):
its insert is replaced in place, never popped, and its own style requests go
(`emitter.drop_image_style_requests`). An insert takes the character before it's style
(#1334), so an image's style request and its fallback text's name every field in
`_IMAGE_TEXT_STYLE_FIELDS`, setting the style of the image's own span (`Image`'s style
fields, from `html_parser._character_style`, or `_bare_character_style` for a bare
top-level `<img>`, #1475) and clearing the rest. A linked one leaves `underline` out
unless its span underlines it (`_LINKED_IMAGE_TEXT_STYLE_FIELDS`), since Docs underlines
what a link sets and clearing it took that away (#1504). In a list item's text a styled
one goes behind the marker guard (`emitter._marker_guarded`,
`ConvertedContent.list_item_image_ids`), or it restyles the bullet (#1383). That's safe
because the insert sits in the descending-position tail, and
`_positional_insert_tail_start` must count the fallback requests (`fallback_ids`) or the
K≥2 split degrades to whole-list retries. Every fallback goes through the edit's one
`emitter.ImageFallbacks`, shared by the body retry and `CellImages`; its `images` entry
gets `fallback_text` only once the batch carrying it has landed
(`ImageFallbacks.applied`). Never write fallback text in a heading
(`ConvertedContent.heading_image_ids`, any named style but `NORMAL_TEXT`): it changes
the heading's slug, and a `#slug` link to it is stripped. Classify an `Image.src` only
through `ast.image_source_kind` (URL, `drive:`, `data:`, local path); a `data:` URI is
never a local path, and a protocol-relative `//host/...` is a URL fetched over https
(`ast.image_url`). The `src` is stripped once, where `html_parser._image_src` builds the
`Image`; never classify an unstripped one. `find_in_doc` returns UTF-16 offsets usable
directly with `style_doc_range`. It runs a caller's regex, compile included, only
through `regex_search.search_regex`, a child process killed at `REGEX_TIMEOUT_SECONDS`
(#1847): never on the loop or in a thread, since a match holds the GIL. A literal query past
`_LITERAL_SEARCH_WORK_LIMIT` runs there too, reading the query as text (#1867),
sharing `_MAX_REGEX_SEARCHES`. The wait for the
child is in an anyio thread, never in the default executor Google API calls use, at
most `_MAX_REGEX_SEARCHES` at once. The wait for one of those slots is bounded by
`_SEARCH_SLOT_WAIT_SECONDS` (#1907), which must stay longer than the child's limit, or
a search queued behind stopped ones gives up just before a slot frees (#1941). `regex_search.py` is run by path, isolated (`-I`), so it
imports only the standard library. `get_doc_structure` and `find_in_doc` read with `includeTabsContent=True` and never
drop a tab silently (#1203): `get_doc_structure` maps one tab (`tabs.select_tab`) and
reports the rest with `tabs.tab_report`; `find_in_doc` searches every tab unless
`tab_id` names one, and in a multi-tab document (or with `tab_id`) each match carries
`tab_id` and `tab_title`, since its offsets are that tab's. A one-tab document read
without `tab_id` gets the result it got before tabs. `get_doc_structure` surfaces each paragraph's
`headingId` and `bullet` (`{listId, nestingLevel}`, a top-level item's absent level
normalized to `0`). Its runs, a table cell's included (`_structure_cell_runs`), are one
per paragraph element (`_structure_runs`), each with a `type`, its own indices from
`element_spans` (the paragraph's own start, a body item's or a cell's, worked out by
`_structure_item_spans`/`_structure_cells` through `_walk_body_items` when it has none,
never 0), and its own `textStyle` read through `_structure_run_style`, whatever the
element's kind: an image's or chip's style is what text inserted beside it takes (#1657,
#1154), so never hard-code a non-text element's style or skip one. After conversion,
`_has_pending_anchor_links(content_requests, tables)` gates `_resolve_heading_anchors`,
which rewrites a `#slug` link to `.../edit?tab=<tab>#heading=<headingId>` (the edited
tab, else the default tab's own ID, `t.0` only when the read names none) or strips it
when no heading matches confidently: a link to the wrong section is worse than no link
(`docs/design/heading-anchor-resolution.md`). Its walker,
`_walk_headings_and_anchor_runs`, must recurse into table cells and carry the offset
forward when an element has no `startIndex` (the doc's first element often doesn't). A
link written as plain text is reported, never silent (#1180): `_apply_doc_content`
returns an `AppliedContent` whose `response_fields()` every caller merges, adding
`dropped_links` (`{"url", "reason"}`) for each target `links.storable_link_url` refuses
(`emitter.unstorable_links`, with `links.link_refusal`'s `no_scheme` or `unsafe_scheme`)
and each anchor the anchor pass strips (`no_matching_heading`). Text can land before a
failure, so `DocEditError` carries the `AppliedContent` built so far and
`_doc_edit_failure_result` merges the same `response_fields()`; the anchor pass fills
its `stripped_out` list before it sends its write, so a write that raises after landing
still reports its anchors. A link target is tested stripped everywhere, since the
emitter stores it stripped. A scheme-less target that names a host (`//host/x` with a
host starting with a letter or digit; a `www.` host passing
`md_to_html.valid_gfm_domain`, the autolinker's own check) isn't dropped:
`storable_link_url` rewrites it to `https://`, never `http://`, and checks the `www.`
rule before the scheme match, since `www.host:8443` looks like a scheme. Markdown/HTML
images go through `_resolve_image_source`: a local path (uploaded), `drive:<file_id>`,
or a public `http(s)://` URL. A relative local path from a file
(`create_doc_from_file`/`update_doc_from_file`) is joined to that file's own folder as
the caller spelled it (`source_dir`, `_local_image_path`, #1121), then checked with
`check_read`; `_find_local_image` tries it as written, then percent-decoded. A local
image is uploaded to `folder_id`, else the server's default folder, else the doc's own
folder (`_image_folder`, #1139); `_replace_doc_content` reads the doc's parents only
when the content has a local image this server would upload (`_uploadable_local_image`:
readable under the access policy, and a file) and no folder was given, and refuses with
`{"error", "docId"}` before the backup and the clear when none is known or the lookup
fails; it never raises for that lookup, and a 404 or non-rate-limit 403 there means the
doc is unreachable, not that its folder is unknown (`_doc_unreachable`).
`create_doc_from_file` goes through `_create_doc_with_content` (with `source_dir`),
never a copy of it. Local and `drive:` sources are shared `anyone:reader` and revoked
after embedding unless `revoke_sharing=False`, through `images.ImageShareLifecycle`
(below). A `drive:` file's metadata read asks for `capabilities/canShare`, and
`share_image_file(can_share=False)` reads a create that succeeds as `already_shared`,
never revoked: Drive accepts a viewer's create of an anyone grant the file already has
as a no-op, and a viewer sees no `permissionIds` (#1680, checked live). One unfetchable
`insertInlineImage` fails the whole `batchUpdate`, so `_apply_doc_content` retries with
that request stripped (its index parsed from Google's error); see
`docs/design/image-conversion.md`.

History: docs/design/module-history.md#toolsdocscontentpy
"""

import asyncio
import codecs
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import anyio
import anyio.to_thread
from googleapiclient.errors import HttpError
from mcp.types import ToolAnnotations

from ...auth import (
    INJECTED,
    SpreadsheetContext,
    ToolContext,
    after_abandoned_calls,
    execute_in_thread,
    invalidating,
)
from ...auth import is_rejection as _was_rejected
from ...local_files import LocalFileAccessError, check_read, check_write, shown_path
from ..drive import _FolderInvalidation, _quota_error_text
from ..drive.transfer import _GOOGLE_DOC_MIME
from ..http_errors import http_error_has_reason, is_rate_limit_403, is_storage_quota_error
from ..params import NullableRef, NullableText
from ..response_limits import enforce_response_size_cap, write_capped_result_to_disk
from .anchors import compute_scheme_slugs, resolve_heading_anchor
from .ast import (
    IMAGE_SOURCE_DATA,
    IMAGE_SOURCE_DRIVE,
    IMAGE_SOURCE_LOCAL,
    IMAGE_SOURCE_URL,
    Image,
    Table,
    image_source_kind,
    image_url,
)
from .batch_retry import send_dropping_failed_images
from .doc_to_ast import literal_marker_length
from .emitter import (
    CellImages,
    ImageFallbacks,
    ast_to_requests,
    drop_image_style_requests,
    extract_images,
    fill_tables,
    heading_image_ids,
    iter_cell_leaves,
    list_item_image_ids,
    unstorable_links,
    without_paragraph_gaps,
)
from .html_parser import TableTooLargeError, html_to_ast
from .images import (
    ImageShareLifecycle,
    can_share_from_metadata,
    check_drive_image_metadata,
    downscale_drive_file,
    record_image_outcome,
    rewrite_too_large_error,
    share_image_file,
    upload_and_share_local_image,
)
from .indices import _collect_doc_paragraphs, decode_code_run_text, element_spans, utf16_len
from .markdown_export import _discard_temp_doc
from .md_to_html import _md_to_html
from .regex_search import REGEX_TIMEOUT_SECONDS, RegexSearchError, find_spans, search_regex
from .style import _add_or_clear_field, _own_paragraph_spacing_fields, _walk_body_items
from .tabs import (
    OptionalTabId,
    TabScopedDocs,
    iter_tabs,
    select_tab,
    tab_report,
    tab_scoped_context,
    tab_summary,
)

logger = logging.getLogger(__name__)


def _to_doc_requests(
    content: str,
    content_format: str = "html",
    start_index: int = 1,
    autolink_urls: bool = True,
) -> tuple[list[dict], list[Table]]:
    """Convert HTML or Markdown to Docs API batchUpdate requests via the AST pipeline.

    Returns (requests, tables) where tables is a list of Table AST nodes. Table cells
    are NOT filled here — call fill_tables() after executing the returned requests.
    autolink_urls only affects content_format="markdown" — see _md_to_html.
    """
    if content_format == "markdown":
        content = _md_to_html(content, autolink_urls=autolink_urls)
    else:
        content = content.removeprefix("\ufeff")  # as _convert_doc_content
    nodes = html_to_ast(content)
    return ast_to_requests(nodes, start_index)


def _html_to_doc_requests(
    html_content: str, start_index: int = 1
) -> tuple[list[dict], list[Table]]:
    return _to_doc_requests(html_content, "html", start_index)


@dataclass
class ConvertedContent:
    """The content of a doc edit, converted to phase-1 requests before anything
    touches the Doc (#1240): _convert_doc_content's result, which _apply_doc_content
    consumes.

    Every image gets a placeholder URI in `requests`, keyed by id(image), since
    which ones resolve isn't known until _apply_doc_content's upload and share step.
    That step swaps a resolved image's placeholder for its real URI and replaces an
    unresolved one's request with its fallback text (emitter.image_fallback_requests,
    #1099), dropping the image's style requests (`image_styles`), since the fallback
    text carries its own (with a marker guard for an image in a list item's text,
    `list_item_image_ids`). Its request sits in the descending-position tail, where
    text at the image's own position shifts none of the requests still to come. An
    image in a heading (`heading_image_ids`, emitter.heading_image_ids) gets no
    fallback text: its request is dropped, with its style requests. `images` keeps
    every Image alive, so each id(image) stays valid."""

    images: list[Image]
    requests: list[dict]
    tables: list[Table]
    image_styles: dict[int, list[dict]]
    placeholder_uris: dict[int, str]
    # (target, reason) of each link written as plain text (emitter.unstorable_links).
    unstorable_links: list[tuple[str, str]]
    heading_image_ids: set[int] = field(default_factory=set)
    list_item_image_ids: set[int] = field(default_factory=set)
    # id(request) -> field of each paragraph gap beside a table (#1427), for
    # without_paragraph_gaps.
    table_gaps: dict[int, str] = field(default_factory=dict)


def _convert_doc_content(
    content: str, content_format: str, autolink_urls: bool
) -> ConvertedContent:
    """Markdown → HTML → AST → phase-1 requests, as one pure step. Pure CPU that
    grows with the content (about 0.2s for a 50 KB document just for the Markdown
    parse), so callers run it through asyncio.to_thread, and before they create,
    copy, or clear a Doc, so a conversion that raises or is cancelled leaves the
    Doc as it was (#1240)."""
    html_content = (
        _md_to_html(content, autolink_urls=autolink_urls)
        if content_format == "markdown"
        # One leading U+FEFF — a byte-order mark pasted into an HTML string —
        # rides along as a stray character in the Doc's first paragraph
        # otherwise. Markdown drops its own inside _md_to_html (which
        # upload_file's raw-Markdown path calls too), and the file readers
        # drop one through utf-8-sig, so with this strip, one mark never
        # reaches a Doc whose content this server converts (#1607, #1637);
        # upload_file sends a text or html source as given. This step drops
        # one only, so a string keeps a second mark; a file, whose reader
        # already dropped one, loses two (#1678).
        else content.removeprefix("\ufeff")
    )
    nodes = html_to_ast(html_content)
    images = extract_images(nodes)
    placeholder_uris = {id(img): f"urn:mcp-gee-sweet:pending-image:{id(img)}" for img in images}
    image_styles: dict[int, list[dict]] = {}
    table_gaps: dict[int, str] = {}
    requests, tables = ast_to_requests(
        nodes,
        start_index=1,
        image_uris=placeholder_uris,
        image_styles=image_styles,
        table_gaps=table_gaps,
    )
    return ConvertedContent(
        images=images,
        requests=requests,
        tables=tables,
        image_styles=image_styles,
        placeholder_uris=placeholder_uris,
        unstorable_links=unstorable_links(nodes),
        heading_image_ids=heading_image_ids(nodes),
        list_item_image_ids=list_item_image_ids(nodes),
        table_gaps=table_gaps,
    )


async def _convert_in_thread(
    content: str, content_format: str, autolink_urls: bool
) -> ConvertedContent:
    """_convert_doc_content off the event loop, so a large document doesn't stall
    every other connection's tool calls while it converts."""
    return await asyncio.to_thread(_convert_doc_content, content, content_format, autolink_urls)


def _conversion_error_text(e: Exception, outcome: str) -> str:
    """The error for a content conversion that raised; `outcome` says what that
    left the Doc as ("no document was created", ...). The one expected failure is a
    table too large to write (TableTooLargeError, #1858), whose message is the
    error. Any other hit is a bug: the traceback is logged here, since the caller
    returns the error instead of raising it, and the type is always named ("list
    index out of range" alone says little)."""
    if isinstance(e, TableTooLargeError):
        return f"{e} The content wasn't converted, so {outcome}."
    logger.error("Converting doc content failed (%s)", outcome, exc_info=e)
    detail = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
    return f"Couldn't convert the content, so {outcome}: {detail}"


# Each regex search, and the long literal searches that join it (#1867), holds a thread
# and a child process, so a core, for up to its time limit.
_MAX_REGEX_SEARCHES = 2

# A literal search scans the same worst case a regex does, query length times text
# length (#1867), so find_in_doc reads lazily until this much scan work is behind it
# and hands the rest to the child process; the in-process part stays within a few
# hundredths of a second (5e7 work measured 0.17 s in #1867).
_LITERAL_SEARCH_WORK_LIMIT = 10_000_000


@cache
def _regex_limiter() -> anyio.CapacityLimiter:
    # Built at first use: one needs a running event loop.
    return anyio.CapacityLimiter(_MAX_REGEX_SEARCHES)


# How long a search waits for one of the limiter's slots before giving up
# (#1907): without a limit, two searches that keep hitting the child's time
# limit can hold both slots for as long as they keep coming, and every other
# search waits behind them — before #1886 a large literal search ran in
# process, in milliseconds. The margin over the child's limit covers killing
# and reaping a stopped child, which happens before its slot frees: with equal
# limits, a search queued behind two stopped ones gave up just short (#1941).
_SEARCH_SLOT_WAIT_SECONDS = REGEX_TIMEOUT_SECONDS + 1.0


async def _search_regex_in_child(
    query: str, flags: int, texts: list[str], max_results: int, literal: bool = False
) -> list[tuple[int, int, int]]:
    """search_regex in an anyio thread, holding one of `_regex_limiter()`'s
    slots, waiting at most `_SEARCH_SLOT_WAIT_SECONDS` for one (#1907).
    Raises RegexSearchError."""
    kind = "text" if literal else "regex"
    limiter = _regex_limiter()
    with anyio.move_on_after(_SEARCH_SLOT_WAIT_SECONDS) as scope:
        await limiter.acquire()
    if scope.cancelled_caught:
        raise RegexSearchError(
            f"The {kind} search could not start: every search slot stayed busy "
            f"for {_SEARCH_SLOT_WAIT_SECONDS:g} seconds. The server is busy "
            "with other searches: try again."
        )
    try:
        return await anyio.to_thread.run_sync(
            search_regex, query, flags, texts, max_results, literal
        )
    finally:
        limiter.release()


_FAILED_INSERT_IMAGE_INDEX_RE = re.compile(r"requests\[(\d+)\]\.insertInlineImage")
_FAILED_REQUEST_PREFIX_RE = re.compile(r"^Invalid requests\[\d+\]\.")


def _failed_insert_image_request_index(error: HttpError) -> int | None:
    """Extract the failing request's index from a batchUpdate HttpError whose
    message names an insertInlineImage request specifically (#333) — e.g.
    'Invalid requests[28].insertInlineImage: There was a problem retrieving the
    image...'. Returns None for any other error shape, so the caller re-raises
    instead of misinterpreting an unrelated failure as an image-fetch problem.

    Matches the status code plus error.reason — which HttpError fills from the
    JSON body's error.message — rather than str(error), whose display wrapper
    could change independently of the API's own error body (#510). Body shape
    confirmed live: {"error": {"code": 400, "message": "Invalid
    requests[N].insertInlineImage: ...", "status": "INVALID_ARGUMENT"}}, naming
    only the first failing image even when several in the same batch are
    unfetchable.
    """
    if error.resp.status != 400 or not isinstance(error.reason, str):
        return None
    match = _FAILED_INSERT_IMAGE_INDEX_RE.search(error.reason)
    return int(match.group(1)) if match else None


def _failed_insert_image_message(error: HttpError) -> str:
    """Caller-facing text for an image dropped by _apply_doc_content's retry: the
    API's own message minus its 'Invalid requests[N].' lead-in, since N indexes
    whichever internal retry batch failed and means nothing to the caller."""
    return rewrite_too_large_error(_FAILED_REQUEST_PREFIX_RE.sub("", error.reason))


_POSITIONAL_INSERT_KEYS = ("insertTable", "insertInlineImage")


def _record_embed_failure(entry: dict[str, Any], e: HttpError) -> None:
    """Record on an image's outcome entry that Docs couldn't fetch it at the embed step.

    fileId/shared are left as-is: a local-path/drive: source was genuinely uploaded and
    shared even though embedding it failed, so that's still real information for the
    caller, and it still goes through the normal revoke_sharing-respecting cleanup rather
    than being silently orphaned. An https:// source never had either field set, and is
    the one source kind #400's pre-validation doesn't cover, so this is its only chance
    to learn the size-limit cause at all."""
    entry["error"] = f"doc edit failed: {_failed_insert_image_message(e)}"


def _positional_insert_tail_start(
    requests: list[dict],
    image_styles: dict[int, list[dict]] | None = None,
    fallback_ids: set[int] | None = None,
) -> int:
    """Index where ast_to_requests's trailing stage-3 pass (the descending-position
    insertTable + insertInlineImage requests — see its docstring) begins: the start
    of the maximal suffix made up only of those two request kinds, each image's own
    style requests (#977, #1334, a marker guard's included), each table's
    placeholder delete (#1097), and the fallback-text requests that replaced an
    image (#1099). `image_styles` is the id(insert) -> style requests map
    ast_to_requests filled; a style request counts only by identity, and so does a
    fallback request (`fallback_ids`). A placeholder delete counts by its position,
    right after its own insertTable."""
    tail_ids = {id(style) for styles in (image_styles or {}).values() for style in styles} | (
        fallback_ids or set()
    )

    def in_tail(i: int) -> bool:
        request = requests[i]
        if id(request) in tail_ids or any(key in request for key in _POSITIONAL_INSERT_KEYS):
            return True
        return "deleteContentRange" in request and i > 0 and "insertTable" in requests[i - 1]

    start = len(requests)
    while start > 0 and in_tail(start - 1):
        start -= 1
    return start


def _uploadable_local_image(src: str, source_dir: Path | None) -> bool:
    """True when `src` is a local image _resolve_image_source would upload: a local
    path (image_source_kind) the access policy lets this server read and that is a
    file. Only such an image needs a folder, so only one can make
    _replace_doc_content refuse (#1232 QA round 1): one the policy refuses, or that
    doesn't exist, fails at resolution whatever the folder, and is written as its
    alt text. Reads the filesystem, so callers run it via asyncio.to_thread."""
    if image_source_kind(src) != IMAGE_SOURCE_LOCAL:
        return False
    return _find_local_image(src, source_dir)[0] is not None


def _find_local_image(src: str, source_dir: Path | None) -> tuple[str | None, str]:
    """(the path of the file a local-path src names, "") or (None, the error).

    Tries the path as written first, then percent-decoded (PR #1310 QA round 2):
    markdown-it keeps "images/my%20diagram.png" as written, and GitHub resolves it
    to "images/my diagram.png". As written goes first, so a file whose name really
    holds a "%" still wins. Each candidate goes through check_read before its stat
    (#796); a policy refusal is the error when no candidate is a readable file."""
    candidates = [src]
    decoded = unquote(src)
    if decoded != src:
        candidates.append(decoded)
    refusal: str | None = None
    for candidate in candidates:
        path = _local_image_path(candidate, source_dir)
        try:
            if check_read(path).is_file():
                return path, ""
        except LocalFileAccessError as e:
            refusal = refusal or str(e)
    if refusal is not None:
        return None, refusal
    path = _local_image_path(src, source_dir)
    looked_in = f" (looked for {shown_path(path)})" if path != src else ""
    return None, f"No file found at {shown_path(src)}{looked_in}"


def _local_image_path(src: str, source_dir: Path | None) -> str:
    """The path a local-path Image.src names. A relative one is relative to
    `source_dir`, the folder of the .md/.html file it came from (#1121), as a
    README's images are; with no source file, it stays relative to the server's
    working directory. source_dir is the file's own spelling of its folder, not the
    resolved one, so a symlinked file's images are found next to the link."""
    if source_dir is None or Path(src).is_absolute():
        return src
    return str(source_dir / src)


async def _resolve_image_source(
    drive_service,
    src: str,
    target_folder_id: str | None,
    auto_downscale: bool = False,
    source_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve an Image.src (#333) to a fetchable URI for insertInlineImage.

    Three source kinds:
      - a public http(s) URL: used as-is — no upload, no share, nothing to revoke, and
        (per #400's scope boundary — see docs/decisions/decision-pillow-image-
        dependency.md) no size pre-validation either, since that would mean fetching
        arbitrary external content just to check it.
      - "drive:<file_id>": an already-uploaded Drive file, shared anyone:reader — the
        same requirement a fresh local upload needs below, since the Docs backend
        fetches inline images as an anonymous HTTP request regardless of the caller's
        own access (confirmed live in #332's insert_local_images).
      - anything else: treated as a local filesystem path, uploaded to Drive first,
        then shared the same way as the drive: case. A relative path is relative to
        source_dir when the content came from a file (_local_image_path, #1121).

    The drive: and local-path kinds are both checked against Google Docs' ~25-
    megapixel and ~50MB inline-image limits (#400, #562) before ever being embedded —
    a drive: file's dimensions and size come straight from Drive's own metadata (no
    download needed); a local file's are read directly off disk. The default
    (auto_downscale=False) returns {"error": ...} naming the limit and the image's
    actual size, before any
    upload/share happens. auto_downscale=True instead resizes it: a drive: source gets
    a new " (resized)" copy created alongside the original (left untouched); a
    local-path source uploads the resized bytes directly instead of the original file.

    Returns {"uri": ...} for an http(s) source, or {"uri": ..., "file_id": ...,
    "permission_id": ...} for a drive:/local source (plus "downscaled": True for a
    local file auto_downscale resized) — the permission_id is the
    just-granted anyone:reader permission, for the caller to revoke once the doc edit
    that embeds this image is over, whether it succeeded or not (revoking any earlier
    would break the embed, since Docs fetches the image at insertion time, not upload
    time; #789). Returns
    {"error": ...} on failure. If this call *uploaded* a local file and only the
    sharing step afterward failed, the error also carries {"file_id": ...} so the
    caller isn't left with an untracked orphan (#649, mirrors #420's fix in
    drive/transfer.py). A "drive:" source's sharing failure deliberately does NOT
    carry file_id — that file is the caller's own pre-existing artifact, not an
    orphan this call created, and surfacing it in a failed-image outcome would let a
    caller with orphan-reclaim logic delete a file it never made (PR #652 QA round 1).

    A "data:" URI is none of these (ast.image_source_kind): Docs takes an inline
    image only by URL, so it's an error, never read as a local path.
    """
    kind = image_source_kind(src)
    if kind == IMAGE_SOURCE_URL:
        return {"uri": image_url(src)}

    if kind == IMAGE_SOURCE_DATA:
        return {"error": "a data: URI image can't be embedded: Docs takes an image only by URL"}

    if kind == IMAGE_SOURCE_DRIVE:
        file_id = src[len("drive:") :]
        if not file_id:
            return {"error": "'drive:' reference has no file ID"}

        try:
            drive_metadata = await execute_in_thread(
                drive_service.files()
                .get(
                    fileId=file_id,
                    fields=(
                        "name,parents,imageMediaMetadata,size,webContentLink,"
                        "permissionIds,capabilities/canShare"
                    ),
                    supportsAllDrives=True,
                )
                .execute,
                drive_service,
            )
        except Exception as e:
            return {"error": f"failed to get Drive file metadata: {e}"}

        size_error = check_drive_image_metadata(drive_metadata)
        if size_error is not None:
            if not auto_downscale:
                return size_error
            return await downscale_drive_file(
                drive_service, file_id, drive_metadata, target_folder_id
            )
        # A "drive:" file pre-existed this call, so a sharing failure never reports
        # it as an orphan (created_here=False) — see the docstring.
        return await share_image_file(
            drive_service,
            file_id,
            drive_metadata.get("webContentLink"),
            drive_metadata.get("permissionIds"),
            created_here=False,
            can_share=can_share_from_metadata(drive_metadata),
        )
    else:
        path, not_found = _find_local_image(src, source_dir)
        if path is None:
            return {"error": not_found}
        if not target_folder_id:
            # Reached only when folder_id, the server's default folder and the doc's
            # own folder are all unknown (_image_folder).
            return {
                "error": "no Drive folder to upload this local image to: pass folder_id "
                "(the server has no default folder, and the doc's own folder isn't known)"
            }

        return await upload_and_share_local_image(
            drive_service, path, target_folder_id, auto_downscale=auto_downscale
        )


_SOURCE_FILE_FORMATS = {".md": "markdown", ".html": "html", ".htm": "html"}


def _read_doc_source_file(
    local_path: str, content_format: str | None, *, format_overridable: bool
) -> tuple[str, str] | dict[str, Any]:
    """Shared file reading for create_doc_from_file / update_doc_from_file (#567):
    returns (content, content_format), or {"error": ...} for a missing file, a path
    that isn't a regular file, an unreadable or non-UTF-8 file, or an extension with
    no inferable format. A leading byte-order mark is dropped (utf-8-sig),
    where a plain utf-8 read would keep it and break the first Markdown
    heading (#1581). A file that isn't UTF-8 gets its byte positions counted from
    the file's true start, mark included, and a UTF-16 or UTF-32 file is told to be
    re-saved as UTF-8 (#1607, #1637). content_format=None infers it from the extension.
    format_overridable says whether the calling tool takes a content_format
    parameter, so the error only suggests one when it exists.

    Reads the file, so callers run it via asyncio.to_thread."""
    try:
        path = check_read(local_path)
    except LocalFileAccessError as e:
        return {"error": str(e)}
    if not path.exists():
        return {"error": f"File not found: {local_path}"}
    if not path.is_file():
        return {"error": f"Not a regular file: {local_path}"}
    if content_format is None:
        # The caller's own suffix, not the resolved one: a symlink keeps its link name.
        ext = Path(local_path).suffix.lower()
        inferred = _SOURCE_FILE_FORMATS.get(ext)
        if inferred is None:
            hint = ", or pass content_format explicitly." if format_overridable else ""
            return {"error": f"Unsupported file extension '{ext}'. Use .md or .html/.htm{hint}"}
        content_format = inferred
    try:
        # utf-8-sig drops a leading byte-order mark (some editors write one),
        # which would otherwise break the first Markdown heading or ride along
        # at the start of an HTML source (#1581) — the same fix
        # import_csv_to_sheet took in #1575.
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        # utf-8-sig's error positions count from after a byte-order mark, so a
        # file that starts with one reports a byte 3 too low; the file-position
        # wording needs the mark added back (#1607). A UTF-16 file's mark (FF FE /
        # FE FF) makes the first byte itself invalid, which reads as "invalid
        # start byte at byte 0" — name the encoding instead, and suggest the
        # re-save that makes the file readable.
        try:
            with path.open("rb") as f:
                head = f.read(4)
        except OSError:
            head = b""
        if head[:4] in (codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE):
            # Tested before the UTF-16 marks: the UTF-32 LE mark (FF FE 00 00)
            # starts with the UTF-16 LE one, so head[:2] alone would name the
            # file UTF-16. The BE mark (00 00 FE FF) matches neither UTF-16
            # mark; without this it gets the generic decode error (#1637).
            return {
                "error": (
                    f"File is not valid UTF-8: {local_path} (its first bytes are a UTF-32 "
                    "byte-order mark; re-save the file as UTF-8)"
                )
            }
        if head[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
            return {
                "error": (
                    f"File is not valid UTF-8: {local_path} (its first bytes are a UTF-16 "
                    "byte-order mark; re-save the file as UTF-8)"
                )
            }
        offset = len(codecs.BOM_UTF8) if head.startswith(codecs.BOM_UTF8) else 0
        return {
            "error": f"File is not valid UTF-8: {local_path} ({e.reason} at byte {e.start + offset})"
        }
    except OSError as e:
        return {"error": f"Could not read file {local_path}: {e.strerror or e}"}
    return content, content_format


# A bound on the backup copy (all attempts), since it runs shielded from
# cancellation and a cancel waits for shielded work. Measured at 2.5-4 s for a
# 20 KB doc; a doc with many images takes longer.
_BACKUP_COPY_TIMEOUT = 60

# A 429 on the copy is retried this many times, with exponential backoff. A 429
# means Drive ran nothing; a 5xx isn't retried, since the copy may already exist
# and a retry would make another one.
_BACKUP_COPY_RATE_LIMIT_RETRIES = 3


def _no_backup_reason(e: BaseException) -> str | None:
    """Why a failed backup copy lets the replace go ahead without one, or None if
    the failure must stop it (#1018). Decided by Drive's error reason, not the
    status: rateLimitExceeded and userRateLimitExceeded are 403s too, and they
    stop it. insufficientFilePermissions is what Drive returns when the caller can
    edit the doc but not add a file to its folder (measured live, 2026-10-14).
    teamDriveFileLimitExceeded and numChildrenInNonRootLimitExceeded are a Shared
    Drive's and a My Drive folder's item limits (documented reasons; they can't be
    produced in QA)."""
    if is_storage_quota_error(e):
        # Worded for both causes: a service account with no storage, and a user
        # whose destination is full (#1009).
        return "there's no Drive storage quota left for the copy"
    if http_error_has_reason(e, 403, "insufficientFilePermissions"):
        return "this account can't add a file to the document's folder"
    if http_error_has_reason(e, 403, "teamDriveFileLimitExceeded"):
        return "the document's Shared Drive is at its item limit"
    if http_error_has_reason(e, 403, "numChildrenInNonRootLimitExceeded"):
        return "the document's folder is at its item limit"
    return None


def _opt_in_no_backup_reason(e: BaseException) -> str | None:
    """Why a failed backup copy lets the replace go ahead without one only when the
    caller passed allow_no_backup=True, or None (#1035). cannotCopyFile is what a
    writer gets when downloadRestrictions' restrictedForWriters is set (measured
    live, 2026-10-14); the same writer also gets cannotExportFile, so the backup is
    never made another way. It isn't worded as the owner's choice, since a Shared
    Drive doc has no owner (PR #1042 QA round 1). activeItemCreationLimitExceeded is
    the account's item-creation cap (a documented reason; it can't be produced in
    QA)."""
    if http_error_has_reason(e, 403, "cannotCopyFile"):
        return "the document's sharing settings don't allow this account to copy it"
    if http_error_has_reason(e, 403, "activeItemCreationLimitExceeded"):
        return "this account is at its limit for creating Drive items"
    return None


async def _can_edit(drive_service, doc_id: str) -> bool | None:
    """The doc's capabilities.canEdit for this account, or None if it can't be
    read. On None the caller goes on as if it could edit: a clear it can't make
    gets a 4xx, which still leaves the doc unchanged."""
    try:
        file = await execute_in_thread(
            drive_service.files()
            .get(fileId=doc_id, fields="capabilities(canEdit)", supportsAllDrives=True)
            .execute,
            drive_service,
        )
    except Exception as e:
        logger.debug("Couldn't read doc %s's capabilities: %s", doc_id, e)
        return None
    can_edit = file.get("capabilities", {}).get("canEdit")
    return can_edit if isinstance(can_edit, bool) else None


def _describe(e: BaseException) -> str:
    """str(e), or the exception's type name when that's empty (a TimeoutError)."""
    return str(e) or type(e).__name__


async def _copy_for_backup(drive_service, doc_id: str, name: str) -> dict[str, Any]:
    """files.copy of `doc_id` named `name`, next to the source. Retries a 429
    only, within _BACKUP_COPY_TIMEOUT for every attempt together."""
    request = drive_service.files().copy(
        fileId=doc_id,
        body={"name": name},
        fields="id,name,parents,capabilities(canDelete)",
        supportsAllDrives=True,
    )
    with anyio.fail_after(_BACKUP_COPY_TIMEOUT):
        for attempt in range(_BACKUP_COPY_RATE_LIMIT_RETRIES + 1):
            try:
                return await execute_in_thread(request.execute, drive_service)
            except HttpError as e:
                if int(e.resp.status) != 429 or attempt == _BACKUP_COPY_RATE_LIMIT_RETRIES:
                    raise
            await anyio.sleep(2**attempt)
    raise AssertionError("unreachable")


def _image_folder(folder_id: str | None, doc_parents: list[str] | None) -> str | None:
    """The folder a local image in a doc's content is uploaded to (#1139): folder_id
    (the caller's, else the server's default), else the doc's own folder, so a
    server with no default folder still has somewhere to put it. None only when the
    doc's folder isn't known either (a file shared with this account from a folder
    it can't see)."""
    return folder_id or (doc_parents[0] if doc_parents else None)


async def _doc_parents(drive_service, doc_id: str) -> tuple[list[str] | None, Exception | None]:
    """The doc's parent folders as Drive reports them, for _image_folder, and None;
    or (None, the exception) when the lookup fails, so the caller can refuse with the
    documented {"error", "docId"} instead of raising (#1232 QA round 1), as _can_edit
    does for its own Drive read. _doc_unreachable says which failures are about the
    doc itself rather than its folder."""
    try:
        metadata = await execute_in_thread(
            drive_service.files()
            .get(fileId=doc_id, fields="parents", supportsAllDrives=True)
            .execute,
            drive_service,
        )
    except Exception as e:
        return None, e
    return metadata.get("parents"), None


def _doc_unreachable(e: Exception) -> bool:
    """True when a Drive read of the doc failed because the doc isn't there or this
    account can't read it: a 404, or a 403 that isn't a rate limit. That's the doc's
    problem, not a missing folder, so the replace reports it as such; it's the first
    read of the doc when the folder lookup runs (PR #1310 QA round 2)."""
    if not isinstance(e, HttpError):
        return False
    if e.resp.status == 404:
        return True
    return e.resp.status == 403 and not is_rate_limit_403(e)


async def _create_doc_file(
    lc: SpreadsheetContext, file_body: dict[str, Any], target_folder_id: str | None
) -> dict[str, Any]:
    """Drive files.create for create_doc / create_doc_from_file. The folder is
    marked dirty right after the create, not after the content step: the Doc is in
    the folder from here on, however the content step ends (PR #1029 QA round 1).
    That includes a create that fails after Drive applied it, and a cancelled one
    that lands after the call unwinds (#907, #1030)."""
    drive_service = lc.drive_service
    request = drive_service.files().create(
        supportsAllDrives=True,
        body=file_body,
        fields="id, name, parents, webViewLink",
    )
    invalidate = _FolderInvalidation(lc, target_folder_id)
    with invalidating(invalidate):
        doc = await execute_in_thread(request.execute, drive_service)
        invalidate.found(doc.get("parents"))
    return doc


async def _create_doc_with_content(
    lc: SpreadsheetContext,
    title: str,
    content: str | None,
    content_format: str,
    target_folder_id: str | None,
    *,
    autolink_urls: bool,
    revoke_sharing: bool,
    auto_downscale: bool,
    source_dir: Path | None = None,
    raise_http_errors: bool = False,
) -> dict[str, Any]:
    """create_doc's body: creates the Doc, then writes `content` through
    _apply_doc_content. Shared with upload_file's Markdown-to-Doc path (#1102), so
    that tool renders Markdown with our converter rather than Drive's HTML import,
    and with create_doc_from_file, which passes the file's folder as `source_dir`
    for a relative image path (#1121).

    Returns create_doc's response: docId, title, folder, web_link, and
    AppliedContent's response_fields (images, dropped_links); {"error"} when the
    create hits the storage quota or the content can't be converted (nothing is
    created then); and {"error", "docId"} plus those fields when the content step
    fails after the create. raise_http_errors=True raises the create's quota error
    instead, for upload_file, a Drive tool, which ends on it like every other (#1340)."""
    converted = None
    if content:
        try:
            converted = await _convert_in_thread(content, content_format, autolink_urls)
        except Exception as e:
            return {"error": _conversion_error_text(e, "no document was created")}

    drive_service = lc.drive_service
    file_body: dict[str, Any] = {
        "name": title,
        "mimeType": _GOOGLE_DOC_MIME,
    }
    if target_folder_id:
        file_body["parents"] = [target_folder_id]

    try:
        doc = await _create_doc_file(lc, file_body, target_folder_id)
    except HttpError as e:
        if is_storage_quota_error(e) and not raise_http_errors:
            return {"error": _quota_error_text(drive_service)}
        raise

    doc_id = doc.get("id")
    parents = doc.get("parents")
    logger.debug(
        "Doc created with ID: %s%s",
        doc_id,
        f" in folder {target_folder_id}" if target_folder_id else " in root",
    )

    applied = AppliedContent()
    if converted is not None:
        try:
            # Drive's files.create response always carries the new file's id.
            applied = await _apply_doc_content(
                lc,
                doc_id,  # pyright: ignore[reportArgumentType]
                converted,
                target_folder_id=_image_folder(target_folder_id, parents),
                revoke_sharing=revoke_sharing,
                auto_downscale=auto_downscale,
                source_dir=source_dir,
            )
        except DocEditError as e:
            return _doc_edit_failure_result(e, doc_id)  # pyright: ignore[reportArgumentType]

    result: dict[str, Any] = {
        "docId": doc_id,
        "title": doc.get("name", title),
        "folder": parents[0] if parents else "root",
        "web_link": doc.get("webViewLink"),
    }
    result.update(applied.response_fields())
    return result


async def _doc_end_index(docs_service, doc_id: str) -> tuple[dict[str, Any], int]:
    """The doc and its body's endIndex (2 for an empty doc)."""
    doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id).execute,
        docs_service,
    )
    body_content = doc.get("body", {}).get("content", [])
    return doc, body_content[-1].get("endIndex", 2) if body_content else 2


async def _replace_doc_content(
    lc: SpreadsheetContext,
    doc_id: str,
    content: str,
    content_format: str,
    *,
    autolink_urls: bool,
    revoke_sharing: bool,
    auto_downscale: bool,
    allow_no_backup: bool,
    folder_id: str | None = None,
    source_dir: Path | None = None,
) -> dict[str, Any]:
    """Shared body for write_doc_content / update_doc_from_file (#341): clears an
    existing doc's content, then replaces it via _apply_doc_content. Extracted so
    the clear-then-insert mechanism (including the same-batch insertText
    style-inheritance quirk below) has exactly one implementation instead of two
    copies that could drift out of sync.

    The flags are keyword-only (#567), here and in _apply_doc_content: as
    positional bools, swapping two at a call site would type-check and silently do
    the wrong thing.

    A doc with content is copied with Drive before the clear (#878), and the copy
    is deleted once the new content is in. If anything after the copy fails or is
    cancelled, the copy is kept and a failure result names it as "backupId". Drive's
    revision history can't serve this: Docs merges the revision current before the
    clear into the clear's own revision at once, so its ID is a 404 straight away
    (measured live; see docs/design/doc-replace-backup.md). A failed copy leaves the
    doc untouched and returns an error, except for the reasons _no_backup_reason
    accepts (storage quota, no right to add to the doc's folder, a full Shared
    Drive; #1018): a caller who can edit the doc could write it before #878, so it
    replaces without a backup, and both a success and a failure say so. The reasons
    _opt_in_no_backup_reason accepts (sharing settings block copying, the
    account's item-creation cap) do the same only with allow_no_backup=True, and
    otherwise refuse with an error that names the flag (#1035). An account that
    can't edit the doc is refused for that instead, whatever the flag says.

    The doc is unchanged, and the copy removed, only when a step before the clear
    fails or the clear gets a 4xx. A clear that fails any other way (a 5xx, a
    timeout, a transport error) may have landed, so the copy is kept and the error
    says the content may have been cleared (PR #1017 QA round 1).

    The content is converted first, before the doc is read, copied, or cleared, so
    a conversion that raises or is cancelled leaves the doc as it was (#1240).

    A local image is uploaded to folder_id, else the server's default folder, else
    the doc's own folder (#1139). The doc's folder is looked up only when it's
    needed: when the content has a local image this server would upload
    (_uploadable_local_image: the access policy allows reading it and it's a file).
    When none of the three is known, or the lookup fails, the call refuses before
    the doc is touched, since the replace would otherwise drop every such image. A
    local image that can't be read anyway (a missing file, LOCAL_FILE_ACCESS=off)
    doesn't cause the refusal: a folder wouldn't help it, and it's written as its alt
    text (#1232 QA round 1). source_dir is the folder of the file the content was
    read from, for a relative image path (#1121).
    """
    try:
        converted = await _convert_in_thread(content, content_format, autolink_urls)
    except Exception as e:
        return {
            "error": _conversion_error_text(e, "the document was left unchanged"),
            "docId": doc_id,
        }

    docs_service = lc.docs_service
    drive_service = lc.drive_service
    doc_cache = lc.doc_cache

    image_folder = folder_id or lc.folder_id
    if image_folder is None and await asyncio.to_thread(
        lambda: any(_uploadable_local_image(img.src, source_dir) for img in converted.images)
    ):
        parents, parents_error = await _doc_parents(drive_service, doc_id)
        if parents_error is not None and _doc_unreachable(parents_error):
            return {
                "error": (
                    f"Couldn't read the document (it doesn't exist, or this account "
                    f"can't open it), so it was left unchanged: {_describe(parents_error)}"
                ),
                "docId": doc_id,
            }
        image_folder = _image_folder(None, parents)
        if image_folder is None:
            reason = (
                f"looking up the document's own folder failed ({_describe(parents_error)})"
                if parents_error is not None
                else "this account can't see the document's own folder"
            )
            return {
                "error": (
                    f"The content has a local image, but there's no Drive folder to upload "
                    f"it to: no folder_id was passed, the server has no default folder, and "
                    f"{reason}. Pass folder_id. The document was left unchanged."
                ),
                "docId": doc_id,
            }
    doc, end_index = await _doc_end_index(docs_service, doc_id)
    own_spacing = _own_paragraph_spacing_fields(doc)
    if own_spacing:
        converted.requests = without_paragraph_gaps(
            converted.requests, converted.table_gaps, own_spacing
        )

    backup: dict[str, Any] = {}
    no_backup_reason: str | None = None
    opt_in_reason: str | None = None
    if end_index > 2:
        backup_name = f"{doc.get('title') or doc_id} (backup before replace)"
        # Shielded, so a cancellation can't land after Drive made the copy but
        # before its ID is recorded (the PR #877 rule); bounded inside by
        # _BACKUP_COPY_TIMEOUT.
        # The copy lands next to the doc, so that folder's listing changes too,
        # even when the copy fails after Drive made it (#1030).
        backup_folders = _FolderInvalidation(lc)
        with anyio.CancelScope(shield=True):
            try:
                with invalidating(backup_folders):
                    backup = await _copy_for_backup(drive_service, doc_id, backup_name)
                    backup_folders.found(backup.get("parents"))
            except Exception as e:
                no_backup_reason = _no_backup_reason(e)
                opt_in_reason = _opt_in_no_backup_reason(e)
                if no_backup_reason is None and opt_in_reason is None:
                    error = (
                        f"Couldn't back up the document before replacing its content, "
                        f"so it was left unchanged: {_describe(e)}"
                    )
                    if not _was_rejected(e):
                        # Drive may have made the copy and lost the response.
                        error += (
                            f". A copy named {backup_name!r} may still have been created "
                            f"next to the document; check for it and delete it"
                        )
                    return {"error": error, "docId": doc_id}
                if no_backup_reason is not None:
                    logger.warning(
                        "Replacing doc %s without a backup: %s", doc_id, no_backup_reason
                    )

        if opt_in_reason is not None:
            # Outside the shield: nothing was created, so a cancel here loses
            # nothing. A reader gets cannotCopyFile too (copyRequiresWriterPermission),
            # and the flag can't help it, so it's told the real problem (PR #1042 QA
            # round 1).
            if await _can_edit(drive_service, doc_id) is False:
                return {
                    "error": (
                        f"This account can't edit the document, so it was left unchanged "
                        f"(Drive also refused the backup copy: {opt_in_reason})."
                    ),
                    "docId": doc_id,
                }
            if not allow_no_backup:
                return {
                    "error": (
                        f"Couldn't back up the document before replacing its content "
                        f"({opt_in_reason}), so it was left unchanged. To replace it "
                        f"without a backup, retry with allow_no_backup=True. Its previous "
                        f"content then can't be recovered with export_revision: Docs "
                        f"merges the revision from before the replace into the "
                        f"replace's own."
                    ),
                    "docId": doc_id,
                }
            no_backup_reason = opt_in_reason
            logger.warning("Replacing doc %s without a backup: %s", doc_id, no_backup_reason)

        # Re-read after the copy, which takes seconds: a concurrent edit meanwhile
        # would otherwise survive the clear (the doc grew) or make it fail (it
        # shrank).
        try:
            _, end_index = await _doc_end_index(docs_service, doc_id)
        except BaseException as e:
            return await _unchanged_result(lc, backup, doc_id, e)

    def _failed(e: BaseException, cleared: str) -> dict[str, Any]:
        """The result for a failure once the clear was sent; `cleared` is "yes",
        "maybe", or "no" (the doc was empty by the time the clear would run)."""
        doc_cache.mark_dirty(doc_id)
        if not isinstance(e, Exception):
            if backup.get("id"):
                logger.warning(
                    "Replacing doc %s was cancelled; kept its backup copy %s", doc_id, backup["id"]
                )
            raise e
        if isinstance(e, DocEditError):
            result = _doc_edit_failure_result(e, doc_id)
        else:
            result = {"error": f"doc edit failed: {_describe(e)}", "docId": doc_id}
        state = {
            "yes": "The document's previous content was cleared first",
            "maybe": "The document's previous content may have been cleared",
        }.get(cleared)
        if backup.get("id"):
            if state:
                result["error"] += (
                    f". {state}; a full copy of it is kept as {backup['name']!r} (backupId)."
                )
            else:
                result["error"] += (
                    f". A full copy of the document from before this call is kept as "
                    f"{backup['name']!r} (backupId)."
                )
            result["backupId"] = backup["id"]
        elif no_backup_reason and state:
            result["error"] += (
                f". {state} and couldn't be backed up ({no_backup_reason}), so the "
                f"document may be empty or partly written."
            )
        return result

    if end_index > 2:
        # The document's final paragraph mark can't be deleted by the Docs API (only
        # everything before it), so an explicit textStyle override left there by prior
        # content — e.g. the font_size:1 collapse applied to a blank paragraph before a
        # table, see _build_blank_para_before_table_collapses in emitter.py — would
        # otherwise survive this "clear" and can leak into newly-inserted content below.
        # Its paragraph style survives the same way: a doc ending in a heading made every
        # new paragraph that heading, and a table's placeholder with it (PR #1201 QA
        # round 1). Reset both before deleting, while the original index range is still
        # valid; bullets first, since deleteParagraphBullets adds indent.
        final_mark = {"startIndex": end_index - 1, "endIndex": end_index}
        clear_requests = [
            {"updateTextStyle": {"range": final_mark, "textStyle": {}, "fields": "*"}},
            {"deleteParagraphBullets": {"range": final_mark}},
            {
                "updateParagraphStyle": {
                    "range": final_mark,
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                    "fields": "*",
                }
            },
            {"deleteContentRange": {"range": {"startIndex": 1, "endIndex": end_index - 1}}},
        ]
        # Sent as its own batchUpdate, not combined with the insert below: live testing
        # showed the Docs API resolves a same-batch insertText's inherited formatting
        # from a pre-batch snapshot, so contamination survived even after the clear
        # request above ran earlier in that same batch. A separate call forces the
        # insert to see the already-cleared document state.
        try:
            # A cancelled call's clear can still land after it returns (#907).
            with after_abandoned_calls(lambda: doc_cache.mark_dirty(doc_id)):
                await execute_in_thread(
                    docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": clear_requests})
                    .execute,
                    docs_service,
                )
        except BaseException as e:
            if _was_rejected(e):
                return await _unchanged_result(lc, backup, doc_id, e)
            return _failed(e, "maybe")
        cleared = "yes"
    else:
        cleared = "no"

    lifecycle = ImageShareLifecycle(lc, doc_id, revoke_sharing=revoke_sharing)
    try:
        applied = await _apply_doc_content(
            lc,
            doc_id,
            converted,
            target_folder_id=image_folder,
            revoke_sharing=revoke_sharing,
            auto_downscale=auto_downscale,
            lifecycle=lifecycle,
            source_dir=source_dir,
        )
    except BaseException as e:
        if lifecycle.edit_completed and not isinstance(e, Exception):
            # Cancelled during the image-share revoke, after the new content had
            # fully landed (PR #1029 QA round 1): the doc was replaced, so the
            # backup isn't needed.
            warning = await _discard_backup(lc, backup)
            if warning:
                logger.warning(
                    "Replacing doc %s was cancelled after it finished: %s", doc_id, warning
                )
            raise
        return _failed(e, cleared)
    # _apply_doc_content's lifecycle already marked the doc dirty, before the link
    # lookup below, which can still raise with the doc already replaced (PR #1017
    # QA round 2).

    no_backup_warning = (
        f"The document's previous content was replaced without a backup copy ({no_backup_reason})."
        if no_backup_reason and cleared == "yes"
        else None
    )

    # The backup's removal and the link lookup are independent, so they run
    # together. The removal catches its own errors; a lookup error is re-raised
    # after the removal finishes.
    warning: str | None = None
    metadata: dict[str, Any] = {}
    lookup_error: Exception | None = None

    async def _remove_backup() -> None:
        nonlocal warning
        warning = await _discard_backup(lc, backup)

    async with anyio.create_task_group() as tg:
        tg.start_soon(_remove_backup)
        try:
            metadata = await execute_in_thread(
                drive_service.files()
                .get(fileId=doc_id, fields="webViewLink", supportsAllDrives=True)
                .execute,
                drive_service,
            )
        except Exception as e:
            lookup_error = e
    if lookup_error is not None:
        if no_backup_warning:
            # The caller must still learn the old content is gone; the lookup
            # error alone wouldn't say so (PR #1034 QA round 1).
            raise RuntimeError(
                f"{no_backup_warning} The new content was written, but looking up "
                f"the document's link failed: {_describe(lookup_error)}"
            ) from lookup_error
        raise lookup_error

    logger.debug("Replaced content in doc %s", doc_id)
    result: dict[str, Any] = {"docId": doc_id, "web_link": metadata.get("webViewLink")}
    result.update(applied.response_fields())
    if warning:
        result["warning"] = warning
    elif no_backup_warning:
        result["warning"] = no_backup_warning
    return result


async def _unchanged_result(
    lc: SpreadsheetContext, backup: dict[str, Any], doc_id: str, e: BaseException
) -> dict[str, Any]:
    """_replace_doc_content's result when it stopped before changing the doc: the
    backup isn't needed, so it's removed. A cancellation is re-raised after."""
    warning = await _discard_backup(lc, backup)
    if not isinstance(e, Exception):
        raise e
    result: dict[str, Any] = {
        "error": f"Couldn't clear the document, so it was left unchanged: {_describe(e)}",
        "docId": doc_id,
    }
    if warning:
        result["warning"] = warning
    return result


async def _discard_backup(lc: SpreadsheetContext, backup: dict[str, Any]) -> str | None:
    """Remove _replace_doc_content's backup copy, if one was made. Shielded, so a
    cancellation doesn't leave the copy behind. Returns a warning for the caller's
    result if the removal failed, else None."""
    if not backup.get("id"):
        return None
    with anyio.CancelScope(shield=True):
        cleanup_error = await _discard_temp_doc(
            lc.drive_service,
            backup["id"],
            backup.get("capabilities", {}).get("canDelete", True),
        )
    # A listing read while the copy existed still shows it; a failed removal may
    # have landed too (#1030).
    _FolderInvalidation(lc, *backup.get("parents", []))()
    if not cleanup_error:
        return None
    return (
        f"Couldn't remove the backup copy {backup['id']} made before replacing "
        f"the content; delete it manually ({cleanup_error})."
    )


# dropped_links "reason" value for an anchor the anchor pass strips (#1180); a
# target the Docs API can't store takes links.link_refusal's reason.
_DROPPED_NO_MATCHING_HEADING = "no_matching_heading"


@dataclass
class AppliedContent:
    """What _apply_doc_content reports back for the calling tool's response.

    images is the per-image outcome list (None if the content had no images).
    dropped_links lists each link written as plain text instead (#1180), as
    {"url", "reason"}: "no_scheme" or "unsafe_scheme" for a target that isn't
    storable (links.link_refusal), "no_matching_heading" for a "#slug" anchor
    _resolve_heading_anchors found no heading for."""

    images: list[dict[str, Any]] | None = None
    dropped_links: list[dict[str, str]] = field(default_factory=list)

    def response_fields(self) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if self.images is not None:
            fields["images"] = self.images
        if self.dropped_links:
            fields["dropped_links"] = self.dropped_links
        return fields


class DocEditError(Exception):
    """_apply_doc_content's doc edit raised after its images were resolved (#789).
    Carries what the edit had to report so far as an AppliedContent: the per-image
    outcome list, which would otherwise be lost with the exception, so the calling
    tool can return it alongside the error the way insert_local_images does, and
    the dropped links (#1180), since text can land before the failure (a split
    image retry commits its prefix, and the anchor pass runs after the body and
    tables are written). The original exception is chained as __cause__."""

    def __init__(self, cause: Exception, applied: AppliedContent):
        super().__init__(f"doc edit failed: {cause}")
        self.applied = applied


def _doc_edit_failure_result(e: DocEditError, doc_id: str) -> dict[str, Any]:
    """The tool response for a DocEditError: the error, the doc's ID (the doc
    exists, possibly partly written), and the same fields a success reports
    (AppliedContent.response_fields), so every file ID an image step created or
    shared, and every dropped link, reaches the caller."""
    result: dict[str, Any] = {"error": str(e), "docId": doc_id}
    result.update(e.applied.response_fields())
    return result


async def _apply_doc_content(
    lc: SpreadsheetContext,
    doc_id: str,
    converted: ConvertedContent,
    *,
    target_folder_id: str | None,
    revoke_sharing: bool,
    auto_downscale: bool = False,
    lifecycle: ImageShareLifecycle | None = None,
    source_dir: Path | None = None,
) -> AppliedContent:
    """Shared content-insertion body for create_doc / create_doc_from_file /
    write_doc_content (#333): takes the content already converted by
    _convert_doc_content (the caller converts before it creates or clears the doc,
    #1240), resolves any markdown/HTML
    images to fetchable URIs (uploading + temporarily sharing local paths and
    drive: references, matching insert_local_images's own lifecycle), runs the
    phase-1 batchUpdate, fills tables, resolves heading anchors, and finally
    best-effort revokes each image's temporary share (revoke_sharing=True, the
    default) once the doc edit is over — revoking any earlier would break the
    embed, since Docs fetches the image at insertion time, not upload time. The
    revoke runs whether the edit succeeded, raised, or was cancelled (#789), and
    both the image-resolution phase and the revoke are shielded from cancellation
    so a share that was granted is always known and always revoked. A failed edit
    raises DocEditError carrying the outcome list (the original exception chained
    as its cause); a cancellation propagates as-is. Either way the touched file IDs
    are also logged as a warning. That lifecycle, and the doc and folder cache
    invalidation that goes with it, is images.ImageShareLifecycle's (#908), shared
    with insert_local_images. A caller that needs to know how far a cancelled call
    got passes its own `lifecycle` (built for this doc_id and revoke_sharing) and
    reads its edit_completed afterward.

    auto_downscale (#400) and source_dir (#1121, the folder of the file the content
    was read from) are passed straight through to _resolve_image_source for each
    image — see that function's own docstring for the per-source-kind behavior and
    the http(s) scope boundary.

    An image that doesn't resolve, or that Docs can't fetch at the embed step (an
    SVG badge, an unreachable URL), is written as its fallback text instead, with its
    link (emitter.image_fallback_requests, #1099), and its outcome entry reports that
    text as fallback_text once it has landed.

    Returns an AppliedContent for the caller to fold into its own response
    (response_fields()): the links written as plain text (#1180), and the per-image
    outcome list (None if the content had no images at all) — each entry has src, plus either
    fileId + shared (+ revoke_error if a revoke attempt failed, + downscaled if
    auto_downscale resized it, + already_shared if the file was link-shared before
    this call, so its link was left in place) on success, or error
    on failure (also carrying fileId if the underlying Drive file was already
    created/found before a subsequent sharing failure — #649). Mirrors
    insert_local_images's own outcome shape for consistency.
    """
    dropped_links = [{"url": url, "reason": reason} for url, reason in converted.unstorable_links]
    # Filled by the anchor pass before it sends its write, so a write that raises
    # after it may have landed still reports the anchors it strips.
    stripped_anchors: list[str] = []

    images = converted.images
    docs_service = lc.docs_service
    drive_service = lc.drive_service
    # The lifecycle records, for the shielded revoke and the warning log: in
    # .shares, the (outcome_entry, file_id, permission_id) of each image this call
    # shared, revoked once the doc edit below is over, whether it succeeded or
    # raised (#789) — a retry-removed image (see below) stays there, since it was
    # still uploaded and shared; in .created_file_ids, the files this call itself
    # created (a local upload, or a drive: source's resized copy), as opposed to a
    # caller's pre-existing drive: file, which the failed-edit warning must never
    # present as an orphan (PR #877 QA round 1).
    if lifecycle is None:
        lifecycle = ImageShareLifecycle(lc, doc_id, revoke_sharing=revoke_sharing)
    image_outcomes = lifecycle.outcomes
    # All keyed by id(img) — the only value guaranteed unique per image.
    # Neither a resolved URI nor a computed document position is safe to key on:
    # two images can resolve to the identical URI (the same picture used twice),
    # and two images with no separating content can land at the identical
    # position (PR #502 review round 1, finding #2) — either would make a
    # same-key lookup below silently pick the wrong image's outcome entry.
    # entry_by_id holds every image's outcome entry, resolved or not.
    entry_by_id: dict[int, dict[str, Any]] = {}
    real_uri_by_id: dict[int, str] = {}
    image_by_id = {id(img): img for img in images}
    # The fallback text written in place of images that aren't embedded (#1099),
    # shared by the body below and the table fill (CellImages).
    fallbacks = ImageFallbacks(converted.list_item_image_ids)

    if images:
        # Each drive: file is held against concurrent image edits until its revoke
        # has landed (images._hold_file). Only synchronous bookkeeping runs between
        # here and lifecycle.edit(), which releases it.
        await lifecycle.hold(
            img.src[len("drive:") :]
            for img in images
            if image_source_kind(img.src) == IMAGE_SOURCE_DRIVE and img.src[len("drive:") :]
        )
        results = await lifecycle.resolve(
            _resolve_image_source(
                drive_service, img.src, target_folder_id, auto_downscale, source_dir
            )
            for img in images
        )
        for img, result in zip(images, results, strict=True):
            entry: dict[str, Any] = {"src": img.src}
            entry_by_id[id(img)] = entry
            if isinstance(result, BaseException):
                entry["error"] = str(result)
            # record_image_outcome also surfaces a created-but-unshared orphan's
            # file_id (#649), so the caller isn't left with no record of it.
            elif record_image_outcome(entry, result):
                real_uri_by_id[id(img)] = result["uri"]
                file_id = result.get("file_id")
                permission_id = result.get("permission_id")
                if file_id and permission_id:
                    entry["shared"] = True
                    lifecycle.shares.append((entry, file_id, permission_id))
                elif result.get("already_shared"):
                    # Public before this call: still shared, and never revoked —
                    # that link isn't this call's to remove (PR #842 QA round 1).
                    entry["shared"] = True
            file_id = entry.get("fileId")
            if file_id and (
                image_source_kind(img.src) != IMAGE_SOURCE_DRIVE
                or file_id != img.src[len("drive:") :]
            ):
                lifecycle.created_file_ids.add(file_id)
            image_outcomes.append(entry)

    # Everything from here to the revoke can raise (the content batchUpdate, a
    # non-image retry failure, fill_tables, anchor resolution) or be cancelled, and
    # by now every local-path/drive: image above is already shared
    # anyone:reader. So the lifecycle revokes on every exit, not only after success
    # (#789): revoking after a failed edit is harmless, since a doc that did embed
    # an image holds its own copy and one that didn't never needed the share.
    # The resolved cell images and the fill that places them (#1073), filled in once the
    # edit has built its requests. A resolved cell image was uploaded and shared, so one
    # that never landed would otherwise read as embedded, whichever way the edit ends.
    cell_uris: dict[int, str] = {}
    cell_images: CellImages | None = None

    def _record_fallbacks() -> None:
        # Body and cell fallbacks alike, once their batch has landed.
        for img_id, text in fallbacks.shown_texts().items():
            entry_by_id[img_id]["fallback_text"] = text

    def _mark_unplaced_cell_images(reason: str) -> None:
        _record_fallbacks()
        embedded = cell_images.embedded if cell_images is not None else set()
        for img_id in cell_uris.keys() - embedded:
            entry_by_id[img_id].setdefault("error", f"not embedded: {reason}")

    def _applied() -> AppliedContent:
        anchor_drops = [
            {"url": anchor, "reason": _DROPPED_NO_MATCHING_HEADING}
            for anchor in dict.fromkeys(stripped_anchors)
        ]
        return AppliedContent(
            images=image_outcomes or None, dropped_links=dropped_links + anchor_drops
        )

    try:
        async with lifecycle.edit():
            image_styles = converted.image_styles
            tables = converted.tables

            # Swap each resolved image's placeholder URI for the real one, recording
            # which image produced that exact request *object* (by its own id()) so the
            # retry below can trace a failure back to the right image without relying
            # on URI or position, both of which two images can share (see the comment
            # above). An unresolved image's request is replaced by its fallback text
            # (#1099), and its style request goes, since the fallback carries its own:
            # in the descending-position tail, text at the image's position moves no
            # request still to come, just as dropping it wouldn't (ConvertedContent).
            # An image in a heading gets no fallback text, so its request is just
            # dropped (emitter.heading_image_ids).
            # The retry's list copies and slices copy references, not the dicts, so
            # id() still matches — deep-copying any of them would silently break this
            # lookup.
            placeholder_to_img_id = {
                placeholder: img_id for img_id, placeholder in converted.placeholder_uris.items()
            }
            request_id_to_img_id: dict[int, int] = {}
            unresolved_img_by_request: dict[int, int] = {}
            unresolved_style_ids: set[int] = set()
            for req in converted.requests:
                inline = req.get("insertInlineImage")
                if inline is None:
                    continue
                img_id = placeholder_to_img_id.get(inline["uri"])
                if img_id is None:
                    continue
                if img_id in real_uri_by_id:
                    request_id_to_img_id[id(req)] = img_id
                    inline["uri"] = real_uri_by_id[img_id]
                else:
                    unresolved_img_by_request[id(req)] = img_id
                    unresolved_style_ids.update(id(r) for r in image_styles[id(req)])
            content_requests: list[dict] = []
            for req in converted.requests:
                if id(req) in unresolved_style_ids:
                    continue
                img_id = unresolved_img_by_request.get(id(req))
                if img_id is None:
                    content_requests.append(req)
                elif img_id not in converted.heading_image_ids:
                    position = req["insertInlineImage"]["location"]["index"]
                    content_requests.extend(fallbacks.requests(image_by_id[img_id], position))

            async def _batch_update(requests: list[dict]) -> None:
                await execute_in_thread(
                    docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    docs_service,
                )

            # Table cells are filled after phase 1, from live indices (#1073). The fill
            # gets its own copy of the cell images' URIs, and reports back only through
            # on_dropped and its embedded set.
            cell_uris.update(
                (id(leaf), real_uri_by_id[id(leaf)])
                for table in tables
                for leaf in iter_cell_leaves(table)
                if id(leaf) in real_uri_by_id
            )

            def _cell_image_dropped(image: Image, e: Exception) -> None:
                entry = entry_by_id.get(id(image))
                if entry is not None:
                    # The index reader below returns None for anything else.
                    assert isinstance(e, HttpError)
                    _record_embed_failure(entry, e)

            cell_images = CellImages(
                dict(cell_uris),
                _batch_update,
                lambda e: (
                    _failed_insert_image_request_index(e) if isinstance(e, HttpError) else None
                ),
                _cell_image_dropped,
                fallbacks,
            )

            if content_requests:
                # A resolved image's URI is only proven *reachable to us*, not necessarily
                # fetchable by Google's own (unauthenticated, separate-network-path)
                # image-fetching service at insertion time — confirmed live (#333 QA,
                # TC-DOC102 Case 8's deliberately unreachable URL): a single bad
                # insertInlineImage request makes the Docs API reject the *entire*
                # batchUpdate, silently losing every other request in the same call
                # (text, styles, tables, and every other image) even though only one
                # request was actually invalid. Since a rejected batchUpdate executes
                # nothing at all, the remaining requests' positions are untouched by a
                # failed attempt — so a bad request can simply be stripped and the
                # exact same list retried, with no position recomputation needed.
                # Google's own error message gives the failing request's index
                # directly ("Invalid requests[N].insertInlineImage: ..."), which is
                # what makes this retry possible without re-deriving that index
                # some other way.
                #
                # Only the first failing image is named per error (confirmed live), so K
                # bad images need K retries. Resending the whole document each time would
                # be K+1 full-size round trips (#510). So: the first retry (K=1, the common
                # case) is still one atomic call of the whole remaining list. Only if that
                # names a *second* bad image does the list split: everything ahead of
                # ast_to_requests's trailing descending-position insertTable/
                # insertInlineImage pass (the "prefix": text, styles, bullets) is sent once
                # on its own, then only that small tail is retried per further bad image.
                # That boundary is the only safe split point: every prefix request must run
                # before any positional insert, while within the tail each insert lands at
                # or before every insert already applied, so dropping one never shifts the
                # rest. The loop itself is batch_retry.send_dropping_failed_images, shared
                # with the table fill (#1073), which splits its batches differently.
                #
                # Residual partial-write window (K>=2 only): once the prefix has committed,
                # a tail retry failing for any *non*-image reason raises with the text
                # already in the doc but no tables or images (and fill_tables never runs).
                # Every path through K<=1 stays all-or-nothing.
                #
                # A dropped image's error is recorded on its outcome entry as it's dropped.
                # If a later call raises instead, those entries are kept: the raise
                # becomes a DocEditError carrying the whole outcome list (#789), so an
                # image dropped before the failure still reports its own error too.

                def _drop_failed_image(requests: list[dict], e: Exception) -> int | None:
                    """Replace the insertInlineImage request `e` names in `requests`
                    (the batch that raised `e`) with its image's fallback text
                    (#1099), or pop it for an image in a heading, drop the image's
                    style requests (the fallback text carries its own), record the
                    failure on its image's outcome entry, and return the index it
                    was at. None if `e` isn't an image-fetch failure, so the caller
                    re-raises."""
                    if not isinstance(e, HttpError):
                        return None
                    bad_index = _failed_insert_image_request_index(e)
                    if bad_index is None or bad_index >= len(requests):
                        return None
                    bad_request = requests[bad_index]
                    if "insertInlineImage" not in bad_request:
                        return None
                    # Left in place, the image's style would land on whatever
                    # character now sits at its position. Matched by identity: the
                    # list holds the same dict objects ast_to_requests recorded.
                    bad_index = drop_image_style_requests(
                        requests, bad_index, image_styles[id(bad_request)]
                    )
                    img_id = request_id_to_img_id.get(id(bad_request))
                    if img_id is None or img_id in converted.heading_image_ids:
                        requests.pop(bad_index)
                    else:
                        # At the image's own position, in the descending tail, so no
                        # request after it moves (see the placeholder swap above).
                        position = bad_request["insertInlineImage"]["location"]["index"]
                        requests[bad_index : bad_index + 1] = fallbacks.requests(
                            image_by_id[img_id], position
                        )
                    entry = entry_by_id.get(img_id) if img_id is not None else None
                    if entry is not None:
                        _record_embed_failure(entry, e)
                    return bad_index

                def _body_split_point(remaining: list[dict], _index: int) -> int:
                    tail_start = _positional_insert_tail_start(
                        remaining, image_styles, fallbacks.request_ids
                    )
                    # Fail-safe: split only if every image request really is in the
                    # tail. If ast_to_requests ever emits something after its
                    # positional-insert pass, the boundary scan comes up short —
                    # fall back to whole-list retries rather than committing an
                    # image-bearing prefix whose image failures couldn't be retried.
                    if any("insertInlineImage" in r for r in remaining[:tail_start]):
                        return 0
                    return tail_start

                content_requests = await send_dropping_failed_images(
                    content_requests,
                    _batch_update,
                    _drop_failed_image,
                    _body_split_point,
                    fallbacks.applied,
                )
            await fill_tables(docs_service, doc_id, tables, cell_images)
            _mark_unplaced_cell_images("its table cell wasn't found in the document")
            if _has_pending_anchor_links(content_requests, tables):
                await _resolve_heading_anchors(docs_service, doc_id, stripped_out=stripped_anchors)
    except Exception as e:
        # The body batch or the fill can fail with some cell images placed (a split
        # batch lands its head first) or none. A cancellation isn't caught: its last
        # batch still runs to completion and may place images after this point.
        _mark_unplaced_cell_images("the doc edit failed before it was placed")
        # The outcome list rides on the error so the calling tool can return it; a
        # raise alone would lose every file ID (#789). The lifecycle has already
        # revoked the shares and logged the touched files.
        raise DocEditError(e, _applied()) from e
    return _applied()


def _table_has_pending_anchor_link(table: Table) -> bool:
    """True if any cell in `table` (recursing into nested tables) carries a
    Run or Image with a same-document '#slug' link_url. Tested on the stripped
    target, which is what the emitter stores, so " #slug" counts (PR #1272)."""
    return any(
        leaf.link_url is not None and leaf.link_url.strip().startswith("#")
        for leaf in iter_cell_leaves(table)
    )


def _has_pending_anchor_links(requests: list[dict], tables: list[Table]) -> bool:
    """True if any updateTextStyle request in `requests` sets a same-document
    '#slug' hyperlink, or any not-yet-filled table cell carries one — the
    leftover shape a converted GitHub/GitLab-style heading-anchor link takes
    before resolution. Used to skip the anchor-resolution pass (an extra
    documents().get() + batchUpdate) entirely for the common case of content
    with no such links. `tables` must be checked separately from `requests`:
    fill_tables() builds and executes its own requests for table cell content
    after this function is called, so a table-only anchor link is otherwise
    invisible to this guard."""
    if any(
        req.get("updateTextStyle", {})
        .get("textStyle", {})
        .get("link", {})
        .get("url", "")
        .startswith("#")
        for req in requests
    ):
        return True
    return any(_table_has_pending_anchor_link(t) for t in tables)


def _walk_headings_and_anchor_runs(
    content: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], list[tuple[str, int, int]]]:
    """Recursively walk document body content, including table cells,
    collecting (heading_text, heading_id) pairs and (anchor_url, start, end)
    runs for any run or inline image whose link_url starts with '#'.

    Mirrors _collect_doc_paragraphs's two correctness properties: it recurses
    into table cells (a heading or an anchor link living inside a table cell
    is otherwise invisible), and it reads element offsets through
    indices.element_spans, which carries the running offset forward when a
    ParagraphElement's own startIndex is absent (the Docs API omits it on a
    document's very first element) rather than dropping that element."""
    headings: list[tuple[str, str]] = []
    anchor_runs: list[tuple[str, int, int]] = []

    for elem in content:
        if "paragraph" in elem:
            para = elem["paragraph"]
            pstyle = para.get("paragraphStyle", {})
            is_heading = pstyle.get("namedStyleType", "NORMAL_TEXT") != "NORMAL_TEXT"
            heading_id = pstyle.get("headingId")

            text_parts: list[str] = []
            for run_start, run_end, pe in element_spans(para, elem.get("startIndex", 1)):
                tr = pe.get("textRun")
                if tr and tr.get("content"):
                    text_parts.append(tr["content"])
                    link_url = tr.get("textStyle", {}).get("link", {}).get("url", "")
                else:
                    # A linked image carries its link on the inlineObjectElement's
                    # own textStyle (#977).
                    link_url = (
                        pe.get("inlineObjectElement", {})
                        .get("textStyle", {})
                        .get("link", {})
                        .get("url", "")
                    )
                if link_url.startswith("#"):
                    anchor_runs.append((link_url, run_start, run_end))

            if is_heading and heading_id:
                # A list item's stand-in (#1118) has its number in the heading's text.
                text = "".join(text_parts)
                text = text[literal_marker_length(para) :]
                headings.append((text.strip(), heading_id))
        elif "table" in elem:
            for row in elem["table"].get("tableRows", []):
                for cell in row.get("tableCells", []):
                    sub_headings, sub_anchor_runs = _walk_headings_and_anchor_runs(
                        cell.get("content", [])
                    )
                    headings.extend(sub_headings)
                    anchor_runs.extend(sub_anchor_runs)

    return headings, anchor_runs


async def _resolve_heading_anchors(
    docs_service, doc_id: str, *, stripped_out: list[str] | None = None
) -> dict[str, Any]:
    """Rewrite same-document '#slug' hyperlinks left over from markdown/HTML
    conversion (GitHub/GitLab-style heading anchors, issue #409) into working
    Docs heading-jump links, or strip them to plain text when no heading
    matches with reasonable confidence — a dead-looking link is bad, but a
    link silently pointing at the wrong section is worse.

    Runs as a second pass after the doc's content already exists: the target
    heading's headingId is generated server-side and isn't knowable until
    the heading paragraph has actually been created. Returns a summary dict,
    whose "stripped" anchors _apply_doc_content reports as dropped links (#1180);
    matched and unmatched links are both handled here, nothing propagates as an error.
    The stripped anchors also go into `stripped_out` before the write is sent, so a
    caller still has them if that write raises after it landed (a timeout).
    """
    # A heading link names the heading's tab: the edited one, else the default tab,
    # which isn't t.0 once the document's first tab has been deleted (#1203).
    doc, _tabs, link_tab = select_tab(
        await execute_in_thread(
            docs_service.documents().get(documentId=doc_id, includeTabsContent=True).execute,
            docs_service,
        ),
        None,
    )
    if isinstance(docs_service, TabScopedDocs):
        link_tab = docs_service.tab_id

    heading_pairs, anchor_runs = _walk_headings_and_anchor_runs(
        doc.get("body", {}).get("content", [])
    )
    heading_texts = [text for text, _ in heading_pairs]
    heading_ids = [heading_id for _, heading_id in heading_pairs]

    if not anchor_runs:
        return {"resolved": [], "stripped": []}

    resolved: list[dict[str, str]] = []
    stripped: list[str] = []
    requests: list[dict[str, Any]] = []
    # heading_texts is the same for every anchor in this document — compute
    # each slugify scheme's full slug list once and reuse it per anchor,
    # rather than paying that cost again for every anchor (issue #454).
    scheme_slugs = compute_scheme_slugs(heading_texts)
    for anchor, start, end in anchor_runs:
        match_idx = resolve_heading_anchor(anchor, heading_texts, scheme_slugs)
        text_style: dict[str, Any] = {}
        fields: list[str] = []
        if match_idx is not None:
            heading_url = (
                f"https://docs.google.com/document/d/{doc_id}"
                f"/edit?tab={link_tab or 't.0'}#heading={heading_ids[match_idx]}"
            )
            _add_or_clear_field(text_style, fields, "link", {"url": heading_url})
            resolved.append({"anchor": anchor, "heading": heading_texts[match_idx]})
        else:
            # _add_or_clear_field(..., None) omits "link" from textStyle while
            # still naming it in fields — see that helper's own docstring
            # (#408/#448) for why an empty textStyle here is correct, not a
            # bug, and the single place this "omit but mask" contract lives.
            _add_or_clear_field(text_style, fields, "link", None)
            stripped.append(anchor)
        requests.append(
            {
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end},
                    "textStyle": text_style,
                    "fields": ",".join(fields),
                }
            }
        )

    if stripped_out is not None:
        stripped_out.extend(stripped)
    await execute_in_thread(
        docs_service.documents()
        .batchUpdate(documentId=doc_id, body={"requests": requests})
        .execute,
        docs_service,
    )

    return {"resolved": resolved, "stripped": stripped}


def _structure_run_style(text_style: dict) -> dict[str, Any]:
    """The character-style fields get_doc_structure reports for a run, read from a
    ParagraphElement's own `textStyle`: one reader for a text run and every other
    element, so an image's bold or link reads the way a text run's does (#1657)."""
    font_size = text_style.get("fontSize")
    link = text_style.get("link")
    return {
        "bold": text_style.get("bold"),
        "italic": text_style.get("italic"),
        "underline": text_style.get("underline"),
        "strikethrough": text_style.get("strikethrough"),
        "font_size": font_size.get("magnitude") if isinstance(font_size, dict) else None,
        "link_url": link.get("url") if isinstance(link, dict) else None,
    }


def _structure_element_details(kind: str, payload: dict) -> dict[str, Any]:
    """The identifying fields get_doc_structure reports for a non-text element of
    `kind`, beside its type, indices and style (#1657). Only fields the Docs API
    documents for the kind; an absent one reads as None."""
    if kind == "inlineObjectElement":
        return {"inlineObjectId": payload.get("inlineObjectId")}
    if kind == "person":
        props = payload.get("personProperties") or {}
        return {
            "personId": payload.get("personId"),
            "name": props.get("name"),
            "email": props.get("email"),
        }
    if kind == "richLink":
        props = payload.get("richLinkProperties") or {}
        return {
            "richLinkId": payload.get("richLinkId"),
            "title": props.get("title"),
            "uri": props.get("uri"),
            "mimeType": props.get("mimeType"),
        }
    if kind == "dateElement":
        props = payload.get("dateElementProperties") or {}
        return {"dateId": payload.get("dateId"), "displayText": props.get("displayText")}
    if kind == "dropdown":
        props = payload.get("dropdownProperties") or {}
        return {"dropdownId": payload.get("dropdownId"), "displayValue": props.get("displayValue")}
    if kind == "footnoteReference":
        return {
            "footnoteId": payload.get("footnoteId"),
            "footnoteNumber": payload.get("footnoteNumber"),
        }
    if kind == "autoText":
        return {"autoTextType": payload.get("type")}
    return {}


def _structure_runs(para: dict, para_start: int) -> list[dict[str, Any]]:
    """get_doc_structure's runs for one paragraph, one per ParagraphElement, each
    with a `type`, its own startIndex/endIndex, its text, and its own `textStyle`
    read through `_structure_run_style` (#1154, #1657). A text run is type
    "textRun". Every other element (an inline image, person chip, rich link, date,
    dropdown, footnote reference, autoText, page or column break, horizontal rule,
    equation, or a kind added later) has empty text and the fields that identify
    it. Docs styles text inserted beside such an element from that style (#1635),
    so leaving it out or reporting it unstyled misled, and summing run lengths to
    place text skipped the index each one takes. Offsets come from
    indices.element_spans, which works out a missing index."""
    runs: list[dict[str, Any]] = []
    for start, end, pe in element_spans(para, para_start):
        tr = pe.get("textRun")
        if isinstance(tr, dict):
            ts = tr.get("textStyle") or {}
            runs.append(
                {
                    "type": "textRun",
                    "startIndex": start,
                    "endIndex": end,
                    "text": decode_code_run_text(tr.get("content", ""), ts),
                    **_structure_run_style(ts),
                }
            )
            continue
        kind = next(
            (
                k
                for k, v in pe.items()
                if k not in ("startIndex", "endIndex") and isinstance(v, dict)
            ),
            None,
        )
        if kind is None:
            continue
        payload = pe[kind]
        runs.append(
            {
                # "inlineObject", not the element's own key, is the name #1070 shipped.
                "type": "inlineObject" if kind == "inlineObjectElement" else kind,
                **_structure_element_details(kind, payload),
                "startIndex": start,
                "endIndex": end,
                "text": "",
                **_structure_run_style(payload.get("textStyle") or {}),
            }
        )
    return runs


def _structure_item_spans(items: list, start: int) -> Iterator[tuple[dict, int, int]]:
    """Each body or cell content item as (item, start, end), the span worked out
    the way every other body walk works it out: an item's own startIndex and
    endIndex when present, else carried forward from the item before it, through
    `style._walk_body_items` (#1636, #1728). get_doc_structure reads its paragraph
    and run positions from it, so an index-less paragraph doesn't start at 0
    (PR #1872 QA round 1)."""
    offset = start
    for item in items or []:
        item_start = item.get("startIndex", offset)
        offset = _walk_body_items([item], offset, lambda *_: None)
        yield item, item_start, item.get("endIndex", offset)


def _structure_cells(table: dict, table_start: int) -> Iterator[tuple[int, int, dict, int, int]]:
    """Each cell of `table` as (row, col, cell, start, end). A row's or cell's own
    startIndex and endIndex are trusted when present; a missing one is worked out
    as `style._walk_body_items` works it out, each row and cell taking one index
    for its own marker, so an index-less cell's runs don't start at 0 (PR #1872
    QA round 1)."""
    cell_offset = table_start + 1
    for r, row in enumerate(table.get("tableRows") or []):
        cell_offset = row.get("startIndex", cell_offset) + 1
        for c, cell in enumerate(row.get("tableCells") or []):
            cell_start = cell.get("startIndex", cell_offset)
            content_end = _walk_body_items(
                cell.get("content") or [], cell_start + 1, lambda *_: None
            )
            cell_offset = cell.get("endIndex", content_end)
            yield r, c, cell, cell_start, cell_offset
        if row.get("endIndex") is not None:
            cell_offset = row["endIndex"]


def _structure_column_widths(table: dict) -> list[dict[str, Any]]:
    """Each column's width, as an entry set_doc_table_column_widths takes back."""
    widths: list[dict[str, Any]] = []
    properties = (table.get("tableStyle") or {}).get("tableColumnProperties") or []
    for index, column in enumerate(properties):
        if column.get("widthType") == "FIXED_WIDTH":
            width = (column.get("width") or {}).get("magnitude")
            widths.append({"column_index": index, "width_pt": width})
        else:
            widths.append({"column_index": index, "evenly_distributed": True})
    return widths


def _structure_cell_runs(cell: dict, cell_start: int) -> list[dict[str, Any]]:
    """The runs of every paragraph directly in a table cell, in order, the same
    shape as a body paragraph's (`_structure_runs`), so an image in a cell has an
    index a caller can target (#1154). A nested table's own paragraphs aren't
    included: the cell's text never held them. Positions come from
    `_structure_item_spans`, starting one past the cell's own marker."""
    runs: list[dict[str, Any]] = []
    for item, start, _end in _structure_item_spans(cell.get("content") or [], cell_start + 1):
        para = item.get("paragraph")
        if isinstance(para, dict):
            runs.extend(_structure_runs(para, start))
    return runs


def register(tool):
    @tool(
        annotations=ToolAnnotations(title="Create Document", destructive_hint=True),
        default=True,
        sa_limitation="no_drive_storage_quota",
    )
    async def create_doc(
        title: str,
        content: NullableText = None,
        folder_id: NullableRef = None,
        content_format: str = "html",
        autolink_urls: bool = True,
        revoke_sharing: bool = True,
        auto_downscale: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Create a new Google Doc, optionally with initial content.

        Content is interpreted as HTML by default. Pass content_format='markdown' to supply
        Markdown instead (headings, bold, italic, lists, links, tables, fenced code blocks,
        task list items, and images are all supported). A table nested inside a table
        cell needs HTML. In HTML, a line break inside a tag's text is a
        space, as a browser shows it: use <p> or <br> (or Markdown) for line structure.
        Plain text with no tags at all keeps each line as its own paragraph.

        Images: a markdown "![alt](src)" (or an HTML <img src=...>) is embedded inline,
        table cells included. `src` may be a local filesystem path (uploaded to Drive:
        to folder_id, else the server's default folder, else the new doc's own folder),
        a "drive:<file_id>" reference to an already-uploaded file, or a public http(s)
        URL. A local-path or drive: image is temporarily shared anyone-with-link/reader,
        since Docs fetches inline images anonymously, and that share is revoked once
        the image is embedded (see revoke_sharing).

        An image that can't be embedded (an SVG badge, an unreachable URL, a data:
        URI, a source that couldn't be resolved) is written as its alt text, keeping
        its link, or as its file name when the alt is empty; its "images" entry has
        an "error" and that "fallback_text". In a heading it's left out instead, so
        the heading and a "#slug" link to it stay as written.

        Google Docs refuses an inline image over ~25 megapixels or ~50MB. A local-path
        or drive: image over either fails before any upload or share, with an error
        naming the limit and its actual size, unless auto_downscale=True. An oversized
        public http(s) image can't be checked first; it fails at the embed step.

        Args:
            title: The new doc's title
            content: Optional content for the document body
            folder_id: Google Drive folder to create the document in. Defaults to the
                server's default folder, else the root of My Drive.
            content_format: 'html' (default) or 'markdown'
            autolink_urls: When content_format='markdown', whether a bare http(s)://
                URL, www. address or email address becomes a hyperlink, as in GitHub
                Markdown (default True). To keep just one as text, wrap it in backticks.
            revoke_sharing: Whether a local-path/drive: image's temporary share is
                revoked after it's embedded (default True). A file already link-shared
                before the call keeps its link and is reported already_shared: true.
            auto_downscale: Resize an oversized local-path/drive: image instead of
                failing it (default False). A drive: source gets a new " (resized)"
                copy next to the untouched original, or where local images go
                when its folder isn't visible (a Shared Drive folder, for a
                service identity). A local-path source uploads resized bytes.

        Returns:
            docId, title, folder (its folder's ID) and web_link.
            Includes "images" (per-image outcomes) when content contained any images.
            Includes "dropped_links" when a link was written as plain text instead:
            a list of {"url", "reason"}, where reason is "no_scheme" (a relative
            path such as ./guide.md, C:/x.pdf, or localhost:3000), "unsafe_scheme"
            (javascript:, vbscript:, data:), or "no_matching_heading" (a "#slug" no
            heading matches). A scheme-less //host/x or www.host links over https.
            If the content can't be converted, returns {"error"} and creates no doc.
            If writing the content fails after the doc was created, returns
            {"error", "docId"} instead, plus "images" and "dropped_links" when
            present, with any temporary image share already revoked.

        Note:
            A service identity (a service account, or ADC that resolves to one)
            has no My Drive storage, so a file it creates must go in a Shared
            Drive. A user identity (OAuth, or ADC with user credentials) can use
            My Drive or a Shared Drive. server://auth-status shows the current
            auth method.

            With a service identity, pass a Shared Drive folder_id, or have a
            user create the doc in Drive and fill it with write_doc_content.
        """
        lc = ctx.request_context.lifespan_context
        return await _create_doc_with_content(
            lc,
            title,
            content,
            content_format,
            folder_id or lc.folder_id,
            autolink_urls=autolink_urls,
            revoke_sharing=revoke_sharing,
            auto_downscale=auto_downscale,
        )

    @tool(
        annotations=ToolAnnotations(title="Create Document from File", destructive_hint=True),
        local_only=True,
        sa_limitation="no_drive_storage_quota",
    )
    async def create_doc_from_file(
        local_path: str,
        title: NullableText = None,
        folder_id: NullableRef = None,
        autolink_urls: bool = True,
        revoke_sharing: bool = True,
        auto_downscale: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Create a Google Doc from a local .md or .html file.
        Not available when the server runs with LOCAL_FILE_ACCESS=off.

        The file format is inferred from the extension: .md files are parsed as
        Markdown, .html / .htm files as HTML. The document title defaults to the
        filename without extension if not supplied.

        Images in the file are embedded inline the same way create_doc's own content_format='markdown'
        path handles them — see that tool's docstring for the src conventions, the
        revoke_sharing tradeoff, the auto_downscale size-limit behavior, and the
        alt-text fallback. A relative local image path is relative to the file's own
        folder, as in a README.

        For .md files specifically, upload_local_file(convert=True) is a Drive-native
        alternative: one API call using Drive's own import converter, versus this
        tool's local parse-and-rebuild pipeline. This tool supports more Markdown
        features (tables, nested lists, task items, fenced code blocks, inline
        images) at the cost of more Docs API calls; Drive's importer is a single
        call but its fidelity is whatever Drive's own converter does.

        Args:
            local_path: Absolute or relative path to the local file.
            title: Document title. Defaults to the filename stem.
            folder_id: Optional Google Drive folder ID for the doc and its local images.
                Defaults to the server's default folder, else the root of My Drive.
            autolink_urls: For .md files, whether a bare http(s):// URL, www. address
                or email address becomes a real hyperlink (default True). Set False to
                leave them as plain text; to suppress just one, wrap it in backticks
                instead. No effect on .html files.
            revoke_sharing: Whether a local-path/drive: image's temporary share is
                revoked after it's embedded (default True). A file already link-shared
                before the call keeps its link and is reported already_shared: true.
            auto_downscale: Resize an oversized local-path/drive: image instead of
                failing it (default False) — see create_doc.

        Returns:
            docId, title, folder (its folder's ID) and web_link.
            Includes "images" (per-image outcomes) when the file contained any images.
            Includes "dropped_links" when a link was written as plain text instead
            (see create_doc).
            If the content can't be converted, returns {"error"} and creates no doc.
            If writing the content fails after the doc was created, returns
            {"error", "docId"} instead, plus "images" and "dropped_links" when
            present, with any temporary image share already revoked.

        Note:
            A service identity (a service account, or ADC that resolves to one)
            has no My Drive storage, so a file it creates must go in a Shared
            Drive. A user identity (OAuth, or ADC with user credentials) can use
            My Drive or a Shared Drive. server://auth-status shows the current
            auth method.
        """
        source = await asyncio.to_thread(
            _read_doc_source_file, local_path, None, format_overridable=False
        )
        if isinstance(source, dict):
            return source
        content, content_format = source
        lc = ctx.request_context.lifespan_context
        # The same body as create_doc, which converts before it creates (#1240).
        return await _create_doc_with_content(
            lc,
            title or Path(local_path).stem,
            content,
            content_format,
            folder_id or lc.folder_id,
            autolink_urls=autolink_urls,
            revoke_sharing=revoke_sharing,
            auto_downscale=auto_downscale,
            source_dir=Path(local_path).parent,
        )

    @tool(
        annotations=ToolAnnotations(title="Write Document Content", destructive_hint=True),
        default=True,
    )
    async def write_doc_content(
        doc_id: str,
        content: str,
        content_format: str = "html",
        autolink_urls: bool = True,
        revoke_sharing: bool = True,
        auto_downscale: bool = False,
        allow_no_backup: bool = False,
        folder_id: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Replace the full content of an existing Google Doc.

        Content is interpreted as HTML by default. Pass content_format='markdown' to supply
        Markdown instead. Headings, paragraphs, lists, links, tables, fenced code blocks,
        task list items, and images are all supported. Each table is inserted where it
        appears in the content. In HTML, a line break inside a tag's text is a space, as a
        browser shows it: use <p> or <br> (or Markdown) for line structure. Plain text with
        no tags at all keeps each line as its own paragraph.

        Images are embedded inline the same way create_doc's own content_format='markdown'
        path handles them — see that tool's docstring for the src conventions, the
        revoke_sharing tradeoff, the auto_downscale size-limit behavior, and the
        alt-text fallback. A local-path image is uploaded to folder_id, else the
        server's default folder, else the doc's own folder. If the content has a
        local-path image this server can read and none of those is known (or the
        doc's folder can't be looked up), the call returns an error and leaves the
        doc unchanged. A local-path image it can't read (a missing file, or one
        LOCAL_FILE_ACCESS refuses) doesn't stop the call: it's written as its alt
        text, like any image that can't be embedded. A relative path that doesn't
        exist as written is also tried percent-decoded ("my%20pic.png").

        Args:
            doc_id: The Google Doc file ID.
            content: Content to write into the document body.
            content_format: 'html' (default) or 'markdown'
            autolink_urls: When content_format='markdown', whether a bare http(s):// URL,
                www. address or email address becomes a hyperlink (default True). To
                keep just one as text, wrap it in backticks.
            revoke_sharing: Whether a local-path/drive: image's temporary share is
                revoked after it's embedded (default True). A file already link-shared
                before the call keeps its link and is reported already_shared: true.
            auto_downscale: Resize an oversized local-path/drive: image instead of
                failing it (default False) — see create_doc.
            allow_no_backup: Replace the content even when Drive refuses the backup
                copy (below) because the doc's sharing settings don't allow this
                account to copy it, or the account is at its item-creation limit
                (default False: the call refuses and leaves the doc unchanged). It
                has no effect when the account can't edit the doc.
            folder_id: Optional Google Drive folder ID to upload local-path images
                into. Defaults to the server's default folder, else the doc's own
                folder.
            tab_id: Optional ID of the one tab to replace ("t.abc123", as in a tab
                URL's ?tab=). Default: the first tab.

        Returns:
            Confirmation with the document ID and web link. Includes "images" (per-image
            outcomes) when content contained any images.
            Includes "dropped_links" when a link was written as plain text instead
            (see create_doc).
            Includes "warning" if the backup copy (below) couldn't be removed, or
            if the content was replaced without one.
            Before clearing a doc that has content, a copy of it is made next to it in
            Drive and deleted once the new content is in. If the copy fails, nothing
            changes and an error is returned, except for storage quota, no permission
            to add a file to the doc's folder, or a folder or Shared Drive item limit,
            where the replace goes ahead without a backup. When sharing settings don't
            allow copying or the account is at its item-creation limit, it goes ahead
            without a backup only with allow_no_backup=True. If writing the new content
            fails, returns {"error", "docId", "backupId"}, plus "images" and
            "dropped_links" when there are any, with any temporary image share
            revoked: the doc may be empty or partly written, and
            backupId is the kept copy of its previous content (absent when there was
            no backup, so it can't be recovered). Content that can't be converted
            leaves the doc unchanged and returns {"error", "docId"}.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        return await _replace_doc_content(
            lc,
            doc_id,
            content,
            content_format,
            autolink_urls=autolink_urls,
            revoke_sharing=revoke_sharing,
            auto_downscale=auto_downscale,
            allow_no_backup=allow_no_backup,
            folder_id=folder_id,
        )

    @tool(
        annotations=ToolAnnotations(title="Update Document from File", destructive_hint=True),
        local_only=True,
    )
    async def update_doc_from_file(
        doc_id: str,
        local_path: str,
        content_format: NullableRef = None,
        autolink_urls: bool = True,
        revoke_sharing: bool = True,
        auto_downscale: bool = False,
        allow_no_backup: bool = False,
        folder_id: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Replace an existing Google Doc's content in place from a local .md or .html file.
        Not available when the server runs with LOCAL_FILE_ACCESS=off.

        The server reads local_path itself, as create_doc_from_file does, then
        replaces the doc's content as write_doc_content does, keeping the doc's ID,
        URL, permissions, and Drive location.

        Images in the file are embedded inline the same way create_doc's own content_format='markdown'
        path handles them — see that tool's docstring for the src conventions, the
        revoke_sharing tradeoff, the auto_downscale size-limit behavior, and the
        alt-text fallback. A relative local image path is relative to the file's own
        folder, as in a README. A local-path image is uploaded to folder_id, else the
        server's default folder, else the doc's own folder. If the file has a
        local-path image this server can read and none of those is known (or the
        doc's folder can't be looked up), the call returns an error and leaves the
        doc unchanged. A local-path image it can't read (a missing file, or one
        LOCAL_FILE_ACCESS refuses) doesn't stop the call: it's written as its alt
        text, like any image that can't be embedded. A relative path that doesn't
        exist as written is also tried percent-decoded ("my%20pic.png").

        Args:
            doc_id: The Google Doc file ID to update in place.
            local_path: Absolute or relative path to the local file.
            content_format: 'markdown' or 'html'. Defaults to inferring from
                local_path's extension (.md -> markdown, .html/.htm -> html); pass
                explicitly to override the extension-based guess.
            autolink_urls: For markdown content, whether a bare http(s):// URL, www.
                address or email address becomes a hyperlink (default True). To keep
                just one as text, wrap it in backticks.
            revoke_sharing: Whether a local-path/drive: image's temporary share is
                revoked after it's embedded (default True). A file already link-shared
                before the call keeps its link and is reported already_shared: true.
            auto_downscale: Resize an oversized local-path/drive: image instead of
                failing it (default False) — see create_doc.
            allow_no_backup: Replace the content even when Drive refuses the backup
                copy (below) because the doc's sharing settings don't allow this
                account to copy it, or the account is at its item-creation limit
                (default False: the call refuses and leaves the doc unchanged). It
                has no effect when the account can't edit the doc.
            folder_id: Optional Google Drive folder ID to upload local-path images
                into. Defaults to the server's default folder, else the doc's own
                folder.
            tab_id: Optional ID of the one tab to replace ("t.abc123", as in a tab
                URL's ?tab=). Default: the first tab.

        Returns:
            Confirmation with the document ID and web link. Includes "images" (per-image
            outcomes) when the file contained any images.
            Includes "dropped_links" when a link was written as plain text instead
            (see create_doc).
            Includes "warning" if the backup copy (below) couldn't be removed, or
            if the content was replaced without one.
            Before clearing a doc that has content, a copy of it is made next to it in
            Drive and deleted once the new content is in. If the copy fails, nothing
            changes and an error is returned, except for storage quota, no permission
            to add a file to the doc's folder, or a folder or Shared Drive item limit,
            where the replace goes ahead without a backup. When sharing settings don't
            allow copying or the account is at its item-creation limit, it goes ahead
            without a backup only with allow_no_backup=True. If writing the new content
            fails, returns {"error", "docId", "backupId"}, plus "images" and
            "dropped_links" when there are any, with any temporary image share
            revoked: the doc may be empty or partly written, and
            backupId is the kept copy of its previous content (absent when there was
            no backup, so it can't be recovered). Content that can't be converted
            leaves the doc unchanged and returns {"error", "docId"}.
        """
        source = await asyncio.to_thread(
            _read_doc_source_file, local_path, content_format, format_overridable=True
        )
        if isinstance(source, dict):
            return source
        content, content_format = source

        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        return await _replace_doc_content(
            lc,
            doc_id,
            content,
            content_format,
            autolink_urls=autolink_urls,
            revoke_sharing=revoke_sharing,
            auto_downscale=auto_downscale,
            allow_no_backup=allow_no_backup,
            folder_id=folder_id,
            source_dir=Path(local_path).parent,
        )

    @tool(
        annotations=ToolAnnotations(title="Get Document Structure", read_only_hint=True),
        default=True,
    )
    async def get_doc_structure(
        doc_id: str,
        local_path: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Return the full structural map of a Google Doc body with element indices.

        Every batchUpdate operation (insert, delete, style, table) requires knowing
        the startIndex and endIndex of the target element. This tool exposes those
        indices alongside paragraph styles, text run formatting, and table cell positions.

        Args:
            doc_id: The Google Doc file ID.
            local_path: Optional local filesystem path (file or directory) to write the
                result to instead of returning it inline. Bypasses the response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's.
            tab_id: Optional ID of the document tab to map, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from this tool's own tabs list. Each
                tab has its own indices: pass the same tab_id to the edit tools
                that use them. Default: the document's default (first) tab.

        Returns:
            Dictionary with docId, title, and an elements list for one tab. For a
            document with more than one tab, or when tab_id is passed, it also has
            tabId (the tab mapped) and tabs (every tab's tabId, title, parentTabId
            — null for a top-level tab — and nestingLevel, child tabs right after
            their parent); without tab_id it has a note naming the tabs that
            weren't mapped. If local_path is set, returns {local_path, doc_id,
            bytes_written} instead. Returns {"error"} if the document can't be read,
            or if tab_id names no tab of the document. Raises ValueError if the
            response exceeds a safety cap (set by the server's
            MAX_TOOL_RESPONSE_CHARS) and local_path is not set: pass local_path.
            Each element has:
            - type: "paragraph" | "table" | "sectionBreak" | "tableOfContents"
            - startIndex, endIndex
            Paragraphs also include namedStyleType, text, headingId (Google's internal
            ID for this heading, present only when namedStyleType is HEADING_1..6,
            TITLE or SUBTITLE — e.g. "h.abc123"; null otherwise), a runs list (one
            run per paragraph element, each with type, startIndex, endIndex, text,
            bold, italic, underline, strikethrough, font_size, link_url: a text
            run is type "textRun"; every non-text element has empty text, its
            own style and index, and is type "inlineObject" (an inline image,
            with inlineObjectId), "person"
            (personId, name, email), "richLink" (richLinkId, title, uri,
            mimeType), "dateElement" (dateId, displayText), "dropdown"
            (dropdownId, displayValue), "footnoteReference" (footnoteId,
            footnoteNumber), "autoText" (autoTextType), "pageBreak",
            "columnBreak", "horizontalRule" or "equation"; text typed next to
            one of these takes its style), and
            bullet (null for a non-list paragraph; otherwise {listId,
            nestingLevel} — nestingLevel is 0 for a top-level list item, absent
            from the raw API response in that case, normalized to 0 here so
            every list paragraph reports a level). Use this to detect a
            markdown-to-Doc conversion that flattened an intended nested list —
            sibling paragraphs that should differ in depth but share
            the same nestingLevel — then fix it with create_paragraph_bullets
            (if it isn't listed, through run_tool where available).
            Tables include rows, columns, columnWidths (one entry per column:
            {column_index, width_pt} for a fixed width in points, or
            {column_index, evenly_distributed: true} for an equal share of the
            width the fixed columns leave; to give other tables the same widths,
            pass the list as columns to set_doc_table_column_widths (if it isn't
            listed, through run_tool where available)),
            and a cells list (each cell has row, col,
            startIndex, endIndex, paragraphStartIndex, text, and runs: the runs
            of the cell's own paragraphs, shaped as above, so an image in a cell
            has an index too; a table nested in the cell isn't included).

        Note:
            headingId is the piece needed to build a working in-doc jump link: set
            link_url via style_doc_range to
            f"https://docs.google.com/document/d/{doc_id}/edit?tab={tab}#heading={heading_id}"
            — an ordinary URL, no special Link-object field required. {tab} is
            the heading's own tab: its tabId here, or "t.0" when the result has
            none (a document with one tab).
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        lc = ctx.request_context.lifespan_context
        try:
            # Every tab (#1203): without includeTabsContent the API returns only the
            # first tab's content, with nothing saying others exist.
            doc, tabs, read_tab_id = select_tab(
                await execute_in_thread(
                    lc.docs_service.documents()
                    .get(documentId=doc_id, includeTabsContent=True)
                    .execute,
                    lc.docs_service,
                ),
                tab_id,
            )
        except Exception as e:
            return {"error": str(e)}

        elements = []
        # The body's first item, its section break, has no startIndex: it starts at 0.
        body_items = doc.get("body", {}).get("content", [])
        for elem, elem_start, elem_end in _structure_item_spans(body_items, 0):
            if "paragraph" in elem:
                para = elem["paragraph"]
                pstyle = para.get("paragraphStyle", {})
                named_style = pstyle.get("namedStyleType", "NORMAL_TEXT")
                # The API only ever populates headingId for a paragraph the Docs UI
                # would offer as a "Headings & bookmarks" link target (HEADING_1..6,
                # and TITLE/SUBTITLE) — no client-side filtering needed here.
                heading_id = pstyle.get("headingId")
                bullet = para.get("bullet")
                bullet_info = (
                    {
                        "listId": bullet.get("listId"),
                        "nestingLevel": bullet.get("nestingLevel", 0),
                    }
                    if bullet
                    else None
                )
                runs = _structure_runs(para, elem_start)
                elements.append(
                    {
                        "type": "paragraph",
                        "startIndex": elem_start,
                        "endIndex": elem_end,
                        "namedStyleType": named_style,
                        "headingId": heading_id,
                        "bullet": bullet_info,
                        "text": "".join(r["text"] for r in runs),
                        "runs": runs,
                    }
                )
            elif "table" in elem:
                table = elem["table"]
                cells = []
                for r, c, cell, cell_start, cell_end in _structure_cells(table, elem_start):
                    content = cell.get("content", [])
                    para_start = next(
                        (
                            start
                            for _item, start, _end in _structure_item_spans(content, cell_start + 1)
                        ),
                        None,
                    )
                    cell_runs = _structure_cell_runs(cell, cell_start)
                    cells.append(
                        {
                            "row": r,
                            "col": c,
                            "startIndex": cell_start,
                            "endIndex": cell_end,
                            "paragraphStartIndex": para_start,
                            "text": "".join(run["text"] for run in cell_runs).strip(),
                            "runs": cell_runs,
                        }
                    )
                elements.append(
                    {
                        "type": "table",
                        "startIndex": elem_start,
                        "endIndex": elem_end,
                        "rows": table.get("rows", 0),
                        "columns": table.get("columns", 0),
                        "columnWidths": _structure_column_widths(table),
                        "cells": cells,
                    }
                )
            elif "sectionBreak" in elem:
                elements.append(
                    {
                        "type": "sectionBreak",
                        "startIndex": elem_start,
                        "endIndex": elem_end,
                    }
                )
            elif "tableOfContents" in elem:
                elements.append(
                    {
                        "type": "tableOfContents",
                        "startIndex": elem_start,
                        "endIndex": elem_end,
                    }
                )

        logger.debug("get_doc_structure: %d elements in doc %s", len(elements), doc_id)
        structure = {
            "docId": doc.get("documentId"),
            "title": doc.get("title"),
            "elements": elements,
            **tab_report(tabs, read_tab_id, tab_id),
        }
        if local_path:
            return await write_capped_result_to_disk(
                structure,
                local_path,
                default_filename=f"{doc_id}_structure.json",
                manifest_extra={"doc_id": doc_id},
            )
        enforce_response_size_cap(structure, tool_name="get_doc_structure")
        return structure

    @tool(annotations=ToolAnnotations(title="Find in Document", read_only_hint=True), default=True)
    async def find_in_doc(
        doc_id: str,
        query: str,
        regex: bool = False,
        case_sensitive: bool = False,
        max_results: int = 50,
        local_path: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        Search a Google Doc's text and return match locations as document
        character offsets.

        Matches feed directly into style_doc_range's ranges — e.g. to link up
        bare URLs already sitting in a doc: find_in_doc(doc_id,
        query=r'https?://[^\\s<>"]+(?<![.,;:!?)])', regex=True), then
        style_doc_range with link_url per match. The trailing negative
        lookbehind keeps a URL followed by sentence punctuation (or an
        unmatched closing paren) from swallowing it into the link.

        It searches the body of every tab (or the one tab_id names), table cells
        included. Headers, footers and footnotes aren't searched. So a preview here can
        show fewer matches than replace_doc_text (if it isn't listed, through
        run_tool where available) changes, since that tool covers all of them. The
        two also differ on case: this search ignores it by default, and that tool
        matches it unless case_sensitive=False.

        Args:
            doc_id: The Google Doc file ID.
            query: Text to search for. Interpreted literally by default; pass
                regex=True to treat it as a Python regular expression.
            regex: Whether query is a regular expression (default False).
            case_sensitive: Whether the search is case-sensitive (default False).
            max_results: Maximum number of matches to return (default 50).
            local_path: Optional local filesystem path (file or directory) to write the
                result to instead of returning it inline. Bypasses the response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's.
            tab_id: Optional ID of the one document tab to search, e.g. "t.abc123"
                from a tab URL's ?tab=t.abc123. Default: every tab.

        Returns:
            List of matches, each with start_index/end_index (document offsets
            usable directly as a style_doc_range range), matched_text, and
            context (the containing paragraph's full text). In a document with
            more than one tab, or when tab_id is passed, each match also has
            tab_id and tab_title: offsets count from the start of that tab, so
            pass the same tab_id to style_doc_range. Matches come in tab order,
            child tabs right after their parent. A zero-length regex match (e.g.
            "x*" with no "x" present) is skipped. max_results bounds the match
            count, not the response size: matched context can still be large. If
            local_path is set, returns {local_path, doc_id, query, match_count,
            bytes_written} instead.

            Returns {"error": ...} when tab_id names no tab of the document, when
            query is an invalid regex, when the Docs API call fails (e.g. doc_id
            doesn't exist), when the search runs longer than 5 seconds, or when
            no search slot frees up within 6 seconds because the server is busy
            with other searches. Both limits cover every regex search and a
            literal search with a long query or a large document. Each is
            counted separately, so such a search can take about 11 seconds in
            total. Raises ValueError if the response exceeds a safety cap (set by
            the server's MAX_TOOL_RESPONSE_CHARS) and local_path is not set: lower
            max_results, or pass local_path.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        lc = ctx.request_context.lifespan_context
        docs_service = lc.docs_service

        try:
            # Every tab (#1203): without includeTabsContent the API returns only the
            # first tab's content, with nothing saying others exist.
            doc = await execute_in_thread(
                docs_service.documents().get(documentId=doc_id, includeTabsContent=True).execute,
                docs_service,
            )
            # (tab ID, tab title, body) for each tab searched. The tab is None for a
            # one-tab document searched without tab_id, whose matches are as before tabs.
            all_tabs = iter_tabs(doc)
            if tab_id is not None:
                tab_doc, summaries = select_tab(doc, tab_id)[:2]
                title = next(t["title"] for t in summaries if t["tabId"] == tab_id)
                bodies = [(tab_id, title, tab_doc.get("body", {}))]
            elif len(all_tabs) > 1:
                bodies = [
                    (
                        tab_summary(tab)["tabId"],
                        tab_summary(tab)["title"],
                        (tab.get("documentTab") or {}).get("body", {}),
                    )
                    for tab in all_tabs
                ]
            else:
                bodies = [(None, None, select_tab(doc, None)[0].get("body", {}))]
        except Exception as e:
            return {"error": str(e)}

        paragraphs: list[tuple[str, list[int]]] = []
        paragraph_tabs: list[tuple[str | None, str | None]] = []

        def paragraph_texts() -> Iterator[str]:
            for body_tab_id, body_tab_title, body in bodies:
                for paragraph in _collect_doc_paragraphs(body.get("content", [])):
                    paragraphs.append(paragraph)
                    paragraph_tabs.append((body_tab_id, body_tab_title))
                    yield paragraph[0]

        flags = 0 if case_sensitive else re.IGNORECASE
        if regex:
            # In a child process: a thread wouldn't do, since a match holds the GIL (#1847).
            # Waited for in an anyio thread, never the executor API calls run in.
            try:
                spans = await _search_regex_in_child(
                    query, int(flags), list(paragraph_texts()), max_results
                )
            except RegexSearchError as e:
                return {"error": str(e)}
        else:
            # A literal search scans the same worst case a regex does — query length times
            # text length on repetitive text (#1867) — so it reads lazily, as before, while
            # the scan work stays under _LITERAL_SEARCH_WORK_LIMIT, and hands the rest to
            # the child process a regex runs in (#1847): a match holds the GIL, so a thread
            # alone would still stop the loop.
            pattern = re.compile(re.escape(query), flags)
            spans: list[tuple[int, int, int]] = []
            work = 0
            texts = paragraph_texts()
            for i, text in enumerate(texts):
                if len(spans) >= max_results:
                    break
                work += len(query) * len(text)
                if work >= _LITERAL_SEARCH_WORK_LIMIT:
                    rest = [text, *texts]
                    try:
                        spans.extend(
                            (i + j, start, end)
                            for j, start, end in await _search_regex_in_child(
                                query,
                                int(flags),
                                rest,
                                max_results - len(spans),
                                True,
                            )
                        )
                    except RegexSearchError as e:
                        return {"error": str(e)}
                    break
                spans.extend(
                    (i, start, end)
                    for _, start, end in find_spans(pattern, [text], max_results - len(spans))
                )

        results: list[dict[str, Any]] = []
        for para, start_char, end_char in spans:
            para_text, para_indices = paragraphs[para]
            match: dict[str, Any] = {
                "start_index": para_indices[start_char],
                "end_index": para_indices[end_char - 1] + utf16_len(para_text[end_char - 1]),
                "matched_text": para_text[start_char:end_char],
                "context": para_text.rstrip("\n"),
            }
            match_tab_id, match_tab_title = paragraph_tabs[para]
            if match_tab_id is not None:
                match["tab_id"] = match_tab_id
                match["tab_title"] = match_tab_title
            results.append(match)

        if local_path:
            return await write_capped_result_to_disk(
                results,
                local_path,
                default_filename="find_in_doc_results.json",
                manifest_extra={
                    "doc_id": doc_id,
                    "query": query,
                    "match_count": len(results),
                },
            )

        enforce_response_size_cap(results, tool_name="find_in_doc")
        return results
