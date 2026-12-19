"""Docs -> Markdown export tool (issue #300) — the read-side counterpart to
create_doc/write_doc_content's content_format='markdown' write path.

Deliberately does NOT reuse export_file(export_format='html') + an HTML->Markdown
library: Google's raw Docs HTML export is heavily styled (redundant inline spans),
which would need fragile cleanup heuristics to convert cleanly. Instead this walks
the Docs API structure into this project's own AST (doc_to_ast.py) and serializes
that AST to Markdown (ast_to_markdown.py) — symmetric with the write direction and
reuses the exact node types/mapping the write pipeline already trusts. See
docs/design/doc-to-markdown.md for the full decision writeup.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

The read side is `get_doc_as_markdown`, with opt-in `include_comments` for non-resolved
comments via the Drive `comments` resource. `get_doc_as_markdown` reads the document
through the doc cache (`markdown_export._read_document`, #1527), which holds the raw
`documents().get(includeTabsContent=True)` resource, every tab's content included, so
conversion and comments run on every call. It exports one tab, picked with
`tabs.select_tab` and reported with `tabs.tab_report` (#1203): never read without
`includeTabsContent`, which returns the first tab alone with nothing saying others exist,
and never cache such a resource under `cache._document_key`. Under
`CACHE_VALIDATE_MODIFIED_TIME` an entry is served only while the Docs API's `revisionId`
matches the one it was stored at, never against Drive's `modifiedTime`, which lags a
Docs edit by minutes and missed edits made outside this server (PR #1548 QA round 1). An
entry lasts at most `_REVISION_ID_MAX_AGE` (a revisionId is guaranteed for 24 hours),
one with `inlineObjects` at most `_IMAGE_DOCUMENT_MAX_AGE`, since its image URLs expire,
and a document over `cache.MAX_DOCUMENT_BYTES` isn't stored, since cache I/O runs on the
event loop. It walks `documents().get()` into the same AST the write side uses and
serializes that to Markdown, instead of cleaning up Google's styled HTML export
(`docs/design/doc-to-markdown.md`).

The Docs API doesn't say whether a checklist's box is checked (#1280), but Drive's own
Markdown export does, so for a document with a native checklist in any tab
`_read_document` reads that export too and records each state on its paragraph's `bullet`,
in the resource it caches. The export lists every tab's
checklist items in order, so states pair with items by position, and only when the two
counts match and the document wasn't edited between the two reads (`_edited_since`): a
guess would mark work done that isn't. When they can't be read, every
box reads as open, the result says so (`checkbox_note`), and the document isn't cached.

The read side is three modules, doc_to_ast.py, ast_to_markdown.py and
markdown_export.py, and each one's docstring holds the rules for its own part.

History: docs/design/module-history.md#toolsdocsdoc_to_astpy--docsast_to_markdownpy--docsmarkdown_exportpy
"""

import asyncio
import functools
import hashlib
import logging
import re
from typing import Any

import anyio
import anyio.lowlevel
from googleapiclient.http import MediaInMemoryUpload
from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread, thread_http
from ...cache import CACHE_VALIDATE_MODIFIED_TIME
from ...local_files import check_write
from ..drive.comments import _COMMENT_FIELDS, _map_comment
from ..drive.transfer import (
    _DOCX_MIME,
    _GOOGLE_DOC_MIME,
    _fetch_revision_export,
    _quota_error_detail,
)
from ..pagination import iter_pages
from ..params import NullableRef
from ..response_limits import enforce_response_size_cap, write_capped_result_to_disk
from .anchors import _github_style_slugify, _slugs_with_dedup
from .ast import BulletItem, Heading, NamedBlock, Run
from .ast_to_markdown import ast_to_markdown
from .doc_to_ast import _paragraph_to_node, checklist_bullets, document_to_ast
from .tabs import OptionalTabId, iter_tabs, select_tab, tab_report

logger = logging.getLogger(__name__)

# 1,000 pages of 100 comments: only a nextPageToken that never goes falsy reaches it.
_COMMENTS_MAX_PAGES = 1000

# Image fetches per revision export, run concurrently.
_REVISION_IMAGE_CONCURRENCY = 8

# googleapiclient retries a 5xx or 429 this many times, with exponential backoff.
_CLEANUP_RETRIES = 3

# How long a cached document holding images is served (#1527). Its image URLs
# (contentUri) last about 30 minutes from the read that issued them, so an entry
# older than half that is refetched rather than served with URLs about to expire.
_IMAGE_DOCUMENT_MAX_AGE = 15 * 60

# The Docs API guarantees a returned revisionId only for 24 hours, so a cached
# document is never compared by one older than that, whatever the TTL.
_REVISION_ID_MAX_AGE = 24 * 60 * 60


async def _fetch_open_comments(drive_service, doc_id: str) -> list[dict[str, Any]]:
    """Paginate through every non-deleted, non-resolved comment on doc_id,
    mapped via drive/comments.py's own _map_comment for one shared shape with
    list_file_comments' own output."""
    comments: list[dict[str, Any]] = []
    async for response in iter_pages(
        lambda token: drive_service.comments().list(
            fileId=doc_id,
            pageSize=100,
            pageToken=token,
            includeDeleted=False,
            fields=f"comments({_COMMENT_FIELDS}),nextPageToken",
        ),
        drive_service,
        max_pages=_COMMENTS_MAX_PAGES,
    ):
        comments.extend(_map_comment(c) for c in response.get("comments", []))
    return [c for c in comments if not c["resolved"]]


def _iter_text_styles(node: Any):
    """Every textStyle dict under `node`: text runs' and inline images' alike."""
    if isinstance(node, dict):
        ts = node.get("textStyle")
        if isinstance(ts, dict):
            yield ts
        for value in node.values():
            yield from _iter_text_styles(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_text_styles(item)


def _rendered_heading_slugs(document: dict) -> dict[str, str]:
    """headingId -> '#slug' fragment for each paragraph that renders as a
    Markdown heading, in document order.

    Classified by doc_to_ast's own _paragraph_to_node rather than by
    namedStyleType, since a paragraph with a headingId doesn't always render as
    a heading: one in a table cell renders as cell text (PR #988 QA round 1).
    Counting it would shift every later duplicate's -1/-2 suffix onto the
    wrong heading. TITLE/SUBTITLE render as H1/H2, so they count, and so does
    a bulleted heading, which renders as a heading inside its item
    ("- # Title", #1302)."""
    ids: list[str] = []
    texts: list[str] = []
    for elem in document.get("body", {}).get("content", []):
        para = elem.get("paragraph")
        if not para:
            continue
        heading_id = para.get("paragraphStyle", {}).get("headingId")
        if not heading_id:
            continue
        # Only headings are kept, and only headingId paragraphs are seen: no list numbers.
        node = _paragraph_to_node(para, document, list_counter=None)
        if isinstance(node, BulletItem):
            if node.heading_level is None:
                continue
        elif not isinstance(node, Heading | NamedBlock):
            continue
        ids.append(heading_id)
        # The raw heading text is slugified as-is: the write side's resolver
        # (anchors.py, which sees the "\v" a hard break leaves in the raw
        # doc — this side's runs carry it as a "\n" once doc_to_ast has
        # normalized it) runs the same _github_style_slugify over the same
        # characters, which strips that non-space whitespace either way, so
        # a hard-break heading and a plain heading with the same words slug
        # differently and their exported links stay distinct. The full
        # story lives in docs/design/heading-anchor-resolution.md (#1357).
        texts.append("".join(r.text for r in node.runs if isinstance(r, Run)).strip())
    slugs = _slugs_with_dedup(texts, _github_style_slugify)
    return {heading_id: slug for heading_id, slug in zip(ids, slugs, strict=True) if slug}


def _stabilize_internal_links(document: dict) -> None:
    """Rewrite links to a heading in a revision's temporary Doc as '#slug'
    anchors, and drop links to a bookmark, in place.

    The temporary Doc's ID and every heading/bookmark ID in it are new on each
    import (measured live, #959), so the same-document URL doc_to_ast builds
    would differ between any two exports and point at a deleted Doc. A heading
    link becomes a GitHub-style slug of the heading's text, deduplicated like
    anchors.py's resolver expects, so it survives a round trip through the
    write side. A heading link whose target doesn't render as a heading is
    dropped, and so is every bookmark link: a bookmark has no text to name it,
    and any '#fragment' made up for one could be resolved by the write side's
    fuzzy matcher to some heading (PR #988 QA round 1). A link to the wrong
    place is worse than none."""
    slugs = _rendered_heading_slugs(document)
    for ts in _iter_text_styles(document.get("body", {})):
        link = ts.get("link")
        if not link or link.get("url"):
            continue
        heading_id = (link.get("heading") or {}).get("id") or link.get("headingId")
        slug = slugs.get(heading_id) if heading_id else None
        if slug:
            ts["link"] = {"url": f"#{slug}"}
        else:
            del ts["link"]


async def _stabilize_images(drive_service, document: dict) -> None:
    """Replace each inline image's contentUri in a revision's temporary Doc with
    `image:sha256-<hash>` of its bytes, in place.

    The contentUri is new on every import, but the bytes are the same
    (measured live, #959), so hashing them keeps two exports diffable and still
    shows a changed image. The URL itself isn't kept: it stops serving once the
    temporary Doc is deleted (PR #988 QA round 1). A failed fetch gets
    `image:unavailable` instead."""
    objects = [
        props
        for obj in document.get("inlineObjects", {}).values()
        if (
            props := obj.get("inlineObjectProperties", {})
            .get("embeddedObject", {})
            .get("imageProperties", {})
        ).get("contentUri")
    ]
    if not objects:
        return
    sem = asyncio.Semaphore(_REVISION_IMAGE_CONCURRENCY)

    async def _hash(uri: str) -> str:
        async with sem:
            resp, content = await asyncio.to_thread(lambda: thread_http(drive_service).request(uri))
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        return hashlib.sha256(content).hexdigest()[:16]

    uris = [props["contentUri"] for props in objects]
    hashes = await asyncio.gather(*(_hash(u) for u in uris), return_exceptions=True)
    for props, uri, digest in zip(objects, uris, hashes, strict=True):
        if isinstance(digest, BaseException) and not isinstance(digest, Exception):
            raise digest
        if isinstance(digest, Exception):
            logger.warning("Couldn't fetch revision image %s: %s", uri, digest)
            props["contentUri"] = "image:unavailable"
        else:
            props["contentUri"] = f"image:sha256-{digest}"


async def _discard_temp_doc(drive_service, file_id: str, can_delete: bool) -> str | None:
    """Delete (or, without permanent-delete permission, trash) a temporary Doc:
    a revision export's import here, or _replace_doc_content's pre-clear backup
    (#878). Returns an error string instead of raising, so a failed cleanup
    never hides the calling tool's own outcome."""
    try:
        if can_delete:
            request = drive_service.files().delete(fileId=file_id, supportsAllDrives=True)
        else:
            # A Content manager on a Shared Drive can trash but not delete (#876).
            request = drive_service.files().update(
                fileId=file_id, body={"trashed": True}, fields="id", supportsAllDrives=True
            )
        # Retried on a 5xx or 429: a failed removal leaves a stray copy in Drive.
        await execute_in_thread(
            functools.partial(request.execute, num_retries=_CLEANUP_RETRIES), drive_service
        )
    except Exception as e:
        logger.warning("Couldn't remove temporary Doc %s: %s", file_id, e)
        return str(e)
    return None


async def export_doc_revision_markdown(
    drive_service,
    docs_service,
    file_id: str,
    revision_id: str,
    docx_url: str,
    folder_id: str | None,
) -> dict[str, Any]:
    """A Google Doc revision as Markdown, through get_doc_as_markdown's own
    converter (#959). Returns {"markdown"}, plus "warning" if the temporary
    Doc couldn't be removed.

    The Docs API reads only a document's current state, and Drive exports an
    old revision only as a file. Google's own Markdown and HTML exports lose
    code blocks, blockquotes, inline code and list structure (measured live),
    so the revision is exported as DOCX, imported into a temporary Google Doc,
    read with document_to_ast/ast_to_markdown, and the temporary Doc removed.
    See docs/design/doc-revision-export.md."""
    docx = await _fetch_revision_export(drive_service, docx_url, revision_id)
    body: dict[str, Any] = {
        "name": f"export_revision temp ({file_id} r{revision_id})",
        "mimeType": _GOOGLE_DOC_MIME,
    }
    if folder_id:
        body["parents"] = [folder_id]

    temp: dict[str, Any] = {}
    cleanup_error: str | None = None
    try:
        # Shielded, so a cancellation can't land after Drive created the Doc but
        # before its ID is recorded for cleanup (the PR #877 rule).
        with anyio.CancelScope(shield=True):
            try:
                temp = await execute_in_thread(
                    drive_service.files()
                    .create(
                        body=body,
                        # Resumable: Drive takes a multipart upload only up to 5 MB, and
                        # a revision with embedded images can exceed it.
                        media_body=MediaInMemoryUpload(docx, mimetype=_DOCX_MIME, resumable=True),
                        fields="id,capabilities(canDelete)",
                        supportsAllDrives=True,
                    )
                    .execute,
                    drive_service,
                )
            except Exception as e:
                raise ValueError(
                    f"Couldn't import revision {revision_id} into a temporary Doc: "
                    f"{_quota_error_detail(e, drive_service)}"
                ) from e
        await anyio.lowlevel.checkpoint()
        document = await execute_in_thread(
            docs_service.documents().get(documentId=temp["id"]).execute,
            docs_service,
        )
        await _stabilize_images(drive_service, document)
    finally:
        if temp.get("id"):
            with anyio.CancelScope(shield=True):
                cleanup_error = await _discard_temp_doc(
                    drive_service,
                    temp["id"],
                    temp.get("capabilities", {}).get("canDelete", True),
                )

    _stabilize_internal_links(document)
    result: dict[str, Any] = {
        "markdown": ast_to_markdown(document_to_ast(document)),
    }
    if cleanup_error:
        result["warning"] = (
            f"Couldn't remove the temporary Doc {temp['id']} this export created; "
            f"delete it manually ({cleanup_error})."
        )
    return result


_CHECKBOX_NOTE = (
    "This document has a checklist, but which of its boxes are checked couldn't be read, "
    "so every native checkbox is written as open ([ ])."
)
_TASK_LINE = re.compile(r"[ >]*[-*+] \[([ xX])\](?:\s|$)")
_FENCE_LINE = re.compile(r"[ >]*(?:[-*+] |\d+\. )?(`{3,}|~{3,})")


def _exported_checkbox_states(markdown: str) -> list[bool]:
    """Each checklist item's state in Drive's Markdown export, in order. The export
    escapes a "- [x]" that is only text, except in a fenced code block, skipped here."""
    states: list[bool] = []
    fence: str | None = None
    for line in markdown.splitlines():
        if match := _FENCE_LINE.match(line):
            if fence is None:
                fence = match.group(1)
            elif match.group(1).startswith(fence):
                fence = None
        elif fence is None and (match := _TASK_LINE.match(line)):
            states.append(match.group(1) != " ")
    return states


def _tab_contents(document: dict) -> list[dict]:
    """Each tab's documentTab, or the document itself when it was read without tabs."""
    return [tab.get("documentTab") or {} for tab in iter_tabs(document)] or [document]


async def _read_checkbox_states(drive_service, doc_id: str) -> list[bool] | None:
    """Each checklist item's state from Drive's Markdown export (#1280), or None when
    the export fails. Best-effort: one Drive refuses (over 10 MB, or downloads turned
    off for viewers) mustn't fail a read the Docs API already answered."""
    try:
        exported = await execute_in_thread(
            drive_service.files().export(fileId=doc_id, mimeType="text/markdown").execute,
            drive_service,
        )
        return _exported_checkbox_states(exported.decode("utf-8"))
    except Exception as e:
        logger.warning("Couldn't read checkbox states of %s: %s", doc_id, e)
        return None


async def _edited_since(docs_service, doc_id: str, document: dict) -> bool:
    """Whether the Doc changed after `document` was read, so an export read since can
    list other items than it does (PR #1945 QA round 1: swapped items took each other's
    states, the counts being equal). The API gives a revisionId only to someone who can
    edit the Doc; for anyone else the text itself is read again and compared."""
    revision_id = document.get("revisionId")
    fields = {"fields": "revisionId"} if revision_id else {"includeTabsContent": True}
    try:
        current = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id, **fields).execute,
            docs_service,
        )
    except Exception as e:
        logger.warning("Couldn't check %s for edits during the read: %s", doc_id, e)
        return True
    if revision_id:
        return current.get("revisionId") != revision_id
    return [t.get("body") for t in _tab_contents(current)] != [
        t.get("body") for t in _tab_contents(document)
    ]


def _has_inline_objects(document: dict) -> bool:
    """Whether any tab of `document` (or the document itself, read without tabs)
    holds an image, whose URLs expire."""
    return bool(document.get("inlineObjects")) or any(
        (tab.get("documentTab") or {}).get("inlineObjects") for tab in iter_tabs(document)
    )


async def _read_document(lc, doc_id: str) -> tuple[dict, bool]:
    """The Docs API document resource for get_doc_as_markdown, every tab's content
    included (#1203), from the doc cache when it holds a current one (#1527), else
    fetched and stored. With it, whether its checkboxes' states are known (#1280); one
    whose states aren't is never stored, so the next read tries again.

    When CACHE_VALIDATE_MODIFIED_TIME is on, a cached document is served only if
    the Docs API still reports the revisionId it was stored at. Not Drive's
    modifiedTime, which lags a Docs edit by minutes, so an edit in the Docs
    editor, another client's, or a write that doesn't mark the doc cache dirty
    (a converted `.md` re-upload, an older server version sharing the DB) would
    be served stale meanwhile (PR #1548 QA round 1). Every Docs edit's
    doc_cache.mark_dirty(doc_id) also invalidates it. An entry lasts at most
    _REVISION_ID_MAX_AGE, the time a revisionId stays valid, and one holding
    images at most _IMAGE_DOCUMENT_MAX_AGE, since its image URLs expire."""
    docs_service = lc.docs_service
    doc_cache = lc.doc_cache
    revision_id = None
    if CACHE_VALIDATE_MODIFIED_TIME:
        current = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id, fields="revisionId").execute,
            docs_service,
        )
        revision_id = current.get("revisionId")
        # No revisionId to compare (none returned): read live rather than trust the entry.
        if revision_id is not None:
            document = doc_cache.get_document(doc_id, current_revision_id=revision_id)
            if document is not None:
                return document, True
    else:
        document = doc_cache.get_document(doc_id)
        if document is not None:
            return document, True
    # After the cache read, not before it: a lookup that finds an expired row marks
    # it dirty itself, which would also cancel this call's own store. Before the
    # fetch, so an edit's mark_dirty landing during it stops the pre-edit document
    # being stored over it (#1032).
    epoch = doc_cache.snapshot_epoch()
    # Every tab's content (#1203): without includeTabsContent the API returns only the
    # first tab, with nothing saying others exist. The caller picks a tab (select_tab).
    # Read again, once, when an edit lands between it and the export of its checkboxes.
    document: dict = {}
    for _ in range(2):
        document = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id, includeTabsContent=True).execute,
            docs_service,
        )
        bullets = [b for tab in _tab_contents(document) for b in checklist_bullets(tab)]
        if not bullets:
            break
        states = await _read_checkbox_states(lc.drive_service, doc_id)
        if states is None:
            return document, False
        if await _edited_since(docs_service, doc_id, document):
            continue
        if len(states) != len(bullets):
            logger.warning(
                "Checkbox states of %s not used: %d checklist items, %d in Drive's export",
                doc_id,
                len(bullets),
                len(states),
            )
            return document, False
        for bullet, checked in zip(bullets, states, strict=True):
            bullet["checked"] = checked
        break
    else:
        logger.warning("Checkbox states of %s not used: it was edited during the read", doc_id)
        return document, False
    doc_cache.store_document(
        doc_id,
        document,
        max_age=_IMAGE_DOCUMENT_MAX_AGE if _has_inline_objects(document) else _REVISION_ID_MAX_AGE,
        epoch=epoch,
    )
    return document, True


def register(tool):
    @tool(
        annotations=ToolAnnotations(title="Get Document as Markdown", read_only_hint=True),
        default=True,
    )
    async def get_doc_as_markdown(
        doc_id: str,
        include_comments: bool = False,
        local_path: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Export a Google Doc's content as GitHub-flavored Markdown.

        The inverse of create_doc/write_doc_content's content_format='markdown'
        path — writes Markdown from the document's own structure, rather than
        converting Docs' own HTML export.
        Supports headings, bold/italic/strikethrough/links, nested bullet and
        numbered lists, task-list checkboxes, blockquotes, inline code and code
        blocks, images, and tables (including nested tables, best-effort — see
        Known limitations below).

        Args:
            doc_id: The Google Doc file ID.
            include_comments: When True, appends a "## Comments" section listing
                every open (non-resolved) comment's author, quoted anchor text,
                content, and replies, via the same Drive comments resource
                list_file_comments uses. Default False.
            local_path: Optional local filesystem path to write the Markdown to
                instead of returning it inline. The file holds the raw Markdown
                text (UTF-8), byte-identical to the inline markdown field,
                including the comments section when include_comments is True.
                A directory path writes <doc_id>.md inside it (<doc_id>_<tab_id>.md
                with tab_id); a path ending in
                '/' is a directory, created if missing. A file in place of a parent
                directory, or at a path ending in '/', raises ValueError; an existing
                file at a plain file path is replaced.
                Bypasses the response-size cap.
            tab_id: Optional ID of the document tab to export, e.g. "t.abc123"
                from a tab URL's ?tab=t.abc123, or from this tool's own tabs
                list. Default: the document's default (first) tab.

        Returns:
            Dictionary with doc_id, title, and markdown (the full Markdown
            text) — or {local_path, doc_id, title, bytes_written} if local_path
            is set. One tab is exported. For a document with more than one tab,
            or when tab_id is passed, the result also has tab_id (the tab
            exported) and tabs (every tab's tabId, title, parentTabId and
            nestingLevel, child tabs right after their parent); without tab_id
            it has a note naming the tabs that weren't exported. A document with
            one tab, read without tab_id, returns only the fields above.
            A checkbox_note is added when the document has a checklist whose
            checked boxes couldn't be read; every box is then written as open.
            Returns {"error"} if the document can't be read, or if tab_id names
            no tab of the document. The
            document is cached, comments aside, which are read on every call;
            call refresh_cache(doc_id=doc_id) to invalidate, or
            refresh_cache() to clear all caches (refresh_cache if it isn't listed,
            through run_read_tool where available).
            Raises ValueError if the response exceeds a safety cap (set by the server's
            MAX_TOOL_RESPONSE_CHARS) and local_path is
            not set.

        Known limitations:
            - A table nested inside another table's cell has no Markdown table
              syntax to express it — that cell renders a placeholder note
              instead (the write side has the same gap: a nested table needs
              HTML content).
            - Inline images resolve to Drive's temporary contentUri, which
              expires (roughly 30 minutes) — re-export if the Markdown is
              consumed well after generation. A cached document with images is
              reused for at most 15 minutes, so its URLs have about 15 left.
            - One tab per call: pass tab_id for each other tab in the tabs list.
            - namedStyleType TITLE/SUBTITLE map to H1/H2; Markdown has no
              equivalent to Docs' distinct Title/Subtitle paragraph styles.
            - Merged table cells (colspan/rowspan) render best-effort: GFM
              pipe tables have no merge concept, so a spanned cell's text
              lands in its first column and the rest render blank.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        lc = ctx.request_context.lifespan_context
        try:
            whole_document, states_read = await _read_document(lc, doc_id)
            document, tabs, read_tab_id = select_tab(whole_document, tab_id)
        except Exception as e:
            return {"error": str(e)}
        tab_fields = tab_report(tabs, read_tab_id, tab_id, id_key="tab_id")
        if not states_read and checklist_bullets(document):
            tab_fields["checkbox_note"] = _CHECKBOX_NOTE

        nodes = document_to_ast(document)

        comments = None
        if include_comments:
            comments = await _fetch_open_comments(lc.drive_service, doc_id)

        markdown = ast_to_markdown(nodes, comments=comments)
        result: dict[str, Any] = {
            "doc_id": doc_id,
            "title": document.get("title"),
            "markdown": markdown,
            **tab_fields,
        }

        if local_path:
            return await write_capped_result_to_disk(
                markdown,
                local_path,
                default_filename=f"{doc_id}.md" if tab_id is None else f"{doc_id}_{tab_id}.md",
                manifest_extra={"doc_id": doc_id, "title": result["title"], **tab_fields},
            )

        enforce_response_size_cap(result, tool_name="get_doc_as_markdown")
        return result
