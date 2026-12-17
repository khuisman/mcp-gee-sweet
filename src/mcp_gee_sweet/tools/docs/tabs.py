"""Docs document tabs: reading one tab, scoping every edit to one tab, and the tab tools.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

A `documents().get()` without `includeTabsContent` returns only the first tab's
content, with nothing saying other tabs exist (#1203). So a read that must not drop
content silently asks for `includeTabsContent=True` and picks a tab out of the
response with `select_tab`, which projects that tab's `documentTab` onto the
document's top level (`body`, `lists`, `inlineObjects`, `documentStyle`, ...), the
shape every reader in this package already walks. The default tab is the first one
in the response, the one a plain `get` returns. A response with no `tabs` key (one
fetched without `includeTabsContent`) is read as a document with one tab. An unknown
tab ID raises `TabNotFoundError`, a `ValueError` naming the document's tabs.

A read tool reports tabs only when it has something to say: on a document with one
tab and no `tab_id` passed, its result is what it was before tabs (`tab_report`
returns nothing). Otherwise the result lists every tab (`tabId`, `title`,
`parentTabId`, `nestingLevel`, in the document's order, child tabs after their
parent) and names the tab it read, and a read of the default tab of a document with
more than one, with no `tab_id`, carries a `note` naming the tabs it didn't read.

An edit with a `tab_id` goes through `tab_scoped_context(lc, tab_id)`, whose
`docs_service` is a `TabScopedDocs`: its `get` reads that tab (as above) and its
`batchUpdate` stamps the tab onto every request (`stamp_requests`), so a helper
written for the default tab edits the named one without knowing about tabs. Every
request kind is classified (`_LOCATION_REQUESTS`, `_TAB_ID_REQUESTS`,
`_TABS_CRITERIA_REQUESTS`, `_TAB_FREE_REQUESTS`, `_UNSCOPED_REQUESTS`), and stamping
refuses an unscoped kind or one it doesn't know, or a location request it finds no location in: an unstamped request
edits the default tab, which is the silent wrong-tab write this exists to prevent.
`tests/test_docs_tabs.py` checks the classification against the Docs discovery
document. A `tab_id` of None never builds a scoped service, so a call without one is
byte-for-byte the request it was before. `thread_http` unwraps a `ServiceView` to its
base service, so a scoped service shares the base's per-thread transport. Every tab ID
parameter is typed `TabId`/`OptionalTabId`, which refuse a blank one at validation:
Docs reads `tabId: ""` as no tab and edits the first one (PR #1916 QA round 1).
"""

import copy
import logging
from typing import TYPE_CHECKING, Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from ...auth import INJECTED, SpreadsheetContext, ToolContext, execute_in_thread
from ...http_transport import ServiceView
from ..params import NullableText, nullable
from .invalidation import doc_invalidating

logger = logging.getLogger(__name__)

# A tab ID parameter. A blank one is refused at validation: Docs reads `tabId: ""` as
# no tab and edits the first one (PR #1916 QA round 1).
if TYPE_CHECKING:
    TabId = str
    OptionalTabId = str | None
else:
    TabId = Annotated[str, Field(pattern=r"\S")]
    # The text "null" is None, as with params.NullableRef.
    OptionalTabId = nullable(TabId, null_text_is_none=True)

# Docs nests tabs three levels deep; the field masks allow more, as editing.py's does.
_MAX_TAB_DEPTH = 10

_TAB_PROPERTY_FIELDS = "tabProperties(tabId,title,parentTabId,nestingLevel,index)"

# Top-level Document fields that aren't a tab's content: everything else a field mask
# names lives under each tab's documentTab once includeTabsContent is on.
_DOCUMENT_LEVEL_FIELDS = frozenset({"documentId", "title", "revisionId", "suggestionsViewMode"})

# Request kinds whose position fields (Location, Range, EndOfSegmentLocation,
# TableCellLocation, TableRange) carry the tab.
_LOCATION_REQUESTS = frozenset(
    {
        "createFooter",
        "createFootnote",
        "createHeader",
        "createNamedRange",
        "createParagraphBullets",
        "deleteContentRange",
        "deleteParagraphBullets",
        "deleteTableColumn",
        "deleteTableRow",
        "insertComment",
        "insertDate",
        "insertDropdown",
        "insertInlineImage",
        "insertPageBreak",
        "insertPerson",
        "insertRichLink",
        "insertSectionBreak",
        "insertTable",
        "insertTableColumn",
        "insertTableRow",
        "insertText",
        "mergeTableCells",
        "pinTableHeaderRows",
        "unmergeTableCells",
        "updateParagraphStyle",
        "updateSectionStyle",
        "updateTableCellStyle",
        "updateTableColumnProperties",
        "updateTableRowStyle",
        "updateTextStyle",
    }
)
# Location requests whose one position, sectionBreakLocation, is optional: without it
# the header or footer goes on the first tab.
_SECTION_REQUESTS = frozenset({"createFooter", "createHeader"})
# Request kinds with a top-level tabId.
_TAB_ID_REQUESTS = frozenset(
    {
        "createDropdownDefinition",
        "deleteDropdownDefinition",
        "deleteFooter",
        "deleteHeader",
        "deletePositionedObject",
        "replaceImage",
        "updateDocumentStyle",
        "updateDropdownDefinitionProperties",
        "updateDropdownProperties",
        "updateNamedStyle",
    }
)
# Request kinds limited to tabs by tabsCriteria; without one they run in every tab.
_TABS_CRITERIA_REQUESTS = frozenset(
    {"deleteNamedRange", "replaceAllText", "replaceNamedRangeContent"}
)
# Request kinds that act on tabs themselves, sent as written.
_TAB_FREE_REQUESTS = frozenset({"addDocumentTab", "deleteTab", "updateDocumentTabProperties"})
# Request kinds that name no tab (comments and suggestions, addressed by ID). No tool
# sends them through a tab-scoped service; stamping refuses them, as any other kind.
_UNSCOPED_REQUESTS = frozenset(
    {
        "acceptSuggestion",
        "addCommentReply",
        "deleteComment",
        "deleteCommentReply",
        "deleteSuggestion",
        "rejectSuggestion",
        "updateCommentPost",
    }
)

# The keys under which a request holds a Location, Range or EndOfSegmentLocation.
# TableCellLocation and TableRange reach theirs through tableStartLocation.
_POSITION_KEYS = frozenset(
    {"location", "range", "endOfSegmentLocation", "sectionBreakLocation", "tableStartLocation"}
)


class TabNotFoundError(ValueError):
    """A tab ID the document doesn't have."""


def iter_tabs(doc: dict) -> list[dict]:
    """Every Tab in a documents.get(includeTabsContent=True) response, in the
    document's order, each child tab right after its parent."""
    found: list[dict] = []

    def walk(tabs: list) -> None:
        for tab in tabs or []:
            found.append(tab)
            walk(tab.get("childTabs") or [])

    walk(doc.get("tabs") or [])
    return found


def tab_summary(tab: dict) -> dict[str, Any]:
    """The {tabId, title, parentTabId, nestingLevel} a tool reports for a Tab."""
    props = tab.get("tabProperties") or {}
    return {
        "tabId": props.get("tabId"),
        "title": props.get("title"),
        "parentTabId": props.get("parentTabId"),
        "nestingLevel": props.get("nestingLevel", 0),
    }


def _describe_tab(summary: dict[str, Any]) -> str:
    return f'"{summary["title"]}" ({summary["tabId"]})'


def _project(doc: dict, tab: dict) -> dict:
    projected = {key: value for key, value in doc.items() if key != "tabs"}
    projected.update(tab.get("documentTab") or {})
    return projected


def select_tab(doc: dict, tab_id: str | None) -> tuple[dict, list[dict[str, Any]], str | None]:
    """The document projected onto one tab, every tab's summary, and the ID of the
    tab read.

    `tab_id` None reads the default tab, the first. A response with no `tabs` (one
    fetched without includeTabsContent) is one tab, returned as it is, with an empty
    summary list. Raises TabNotFoundError for a tab ID the document doesn't have.
    """
    tabs = iter_tabs(doc)
    if not tabs:
        if tab_id is not None:
            raise TabNotFoundError(f"Tab {tab_id!r} not found: the document's tabs weren't read")
        return doc, [], None
    summaries = [tab_summary(tab) for tab in tabs]
    if tab_id is None:
        return _project(doc, tabs[0]), summaries, summaries[0]["tabId"]
    for tab, summary in zip(tabs, summaries, strict=True):
        if summary["tabId"] == tab_id:
            return _project(doc, tab), summaries, tab_id
    raise TabNotFoundError(
        f"Tab {tab_id!r} not found in the document. Its tabs: "
        + ", ".join(_describe_tab(s) for s in summaries)
        + ". A tab's ID is the ?tab= value in its URL."
    )


def tab_report(
    summaries: list[dict[str, Any]],
    read_tab_id: str | None,
    requested: str | None,
    *,
    id_key: str = "tabId",
) -> dict[str, Any]:
    """The tab fields a read tool adds to its result: none for a one-tab document
    read without a tab_id (its result is what it was before tabs); otherwise `tabs`
    and the read tab's ID under `id_key` (the casing of the tool's other keys), plus
    a `note` naming the unread tabs when a document with more than one tab was read
    without a tab_id."""
    if requested is None and len(summaries) <= 1:
        return {}
    report: dict[str, Any] = {id_key: read_tab_id, "tabs": summaries}
    if requested is None:
        unread = [s for s in summaries if s["tabId"] != read_tab_id]
        report["note"] = (
            f"This document has {len(summaries)} tabs and only the default tab, "
            f"{_describe_tab(summaries[0])}, was read. Not read: "
            + ", ".join(_describe_tab(s) for s in unread)
            + ". Pass tab_id to read one of them."
        )
    return report


def _split_top_level(fields: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(fields):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(fields[start:i].strip())
            start = i + 1
    parts.append(fields[start:].strip())
    return [p for p in parts if p]


def _field_name(part: str) -> str:
    return part.split("(", 1)[0].split("/", 1)[0].strip()


def tabbed_fields(fields: str) -> str:
    """A documents.get field mask rewritten for includeTabsContent=True: document-level
    fields stay where they are, and the rest move into every tab's documentTab, with
    each tab's properties added so select_tab can find it."""
    top: list[str] = []
    content: list[str] = []
    for part in _split_top_level(fields):
        (top if _field_name(part) in _DOCUMENT_LEVEL_FIELDS else content).append(part)
    node = _TAB_PROPERTY_FIELDS
    if content:
        node += f",documentTab({','.join(content)})"
    tab = node
    for _ in range(_MAX_TAB_DEPTH - 1):
        tab = f"{node},childTabs({tab})"
    return ",".join([*top, f"tabs({tab})"])


def tab_fields_only() -> str:
    """A field mask for the document's tab tree alone, with its documentId and title."""
    return tabbed_fields("documentId,title")


def _stamp_positions(value: Any, tab_id: str) -> int:
    """Set tabId on every Location/Range/EndOfSegmentLocation under `value`; the
    number found."""
    found = 0
    if isinstance(value, dict):
        for key, child in value.items():
            if key in _POSITION_KEYS and isinstance(child, dict):
                child.setdefault("tabId", tab_id)
                found += 1
            found += _stamp_positions(child, tab_id)
    elif isinstance(value, list):
        for child in value:
            found += _stamp_positions(child, tab_id)
    return found


def stamp_requests(requests: list[dict], tab_id: str) -> list[dict]:
    """Copies of `requests`, each scoped to tab `tab_id`.

    Raises ValueError for a request kind this module doesn't classify, or a
    location request with no position in it: either would land in the default tab.
    """
    stamped = copy.deepcopy(requests)
    for request in stamped:
        for kind, params in request.items():
            if kind in _TAB_FREE_REQUESTS:
                continue
            if not isinstance(params, dict):
                raise ValueError(f"Can't scope a {kind!r} request to a tab: it has no fields")
            if kind in _LOCATION_REQUESTS:
                if kind in _SECTION_REQUESTS:
                    # Unset means the document's first section; in a tab, that's the
                    # section break at the tab's index 0 (checked live).
                    params.setdefault("sectionBreakLocation", {"index": 0})
                if not _stamp_positions(params, tab_id):
                    raise ValueError(
                        f"Can't scope a {kind!r} request to tab {tab_id!r}: it names no position"
                    )
            elif kind in _TAB_ID_REQUESTS:
                params.setdefault("tabId", tab_id)
            elif kind in _TABS_CRITERIA_REQUESTS:
                params.setdefault("tabsCriteria", {"tabIds": [tab_id]})
            else:
                raise ValueError(f"Can't scope a {kind!r} request to tab {tab_id!r}")
    return stamped


class _ProjectingRequest:
    """A documents.get request whose execute() returns the document projected onto
    one tab. `method` mirrors the wrapped request's, so execute_in_thread still
    knows it's a read."""

    def __init__(self, inner: Any, tab_id: str):
        self._inner = inner
        self._tab_id = tab_id
        self.method = getattr(inner, "method", "GET")

    def execute(self, **kwargs: Any) -> dict:
        return select_tab(self._inner.execute(**kwargs), self._tab_id)[0]


class _TabScopedDocuments:
    def __init__(self, documents: Any, tab_id: str):
        self._documents = documents
        self._tab_id = tab_id

    def get(self, *, documentId: str, fields: str | None = None, **kwargs: Any) -> Any:
        kwargs.pop("includeTabsContent", None)
        if fields is not None:
            kwargs["fields"] = tabbed_fields(fields)
        return _ProjectingRequest(
            self._documents.get(documentId=documentId, includeTabsContent=True, **kwargs),
            self._tab_id,
        )

    def batchUpdate(self, *, documentId: str, body: dict, **kwargs: Any) -> Any:
        scoped = dict(body)
        scoped["requests"] = stamp_requests(body.get("requests") or [], self._tab_id)
        return self._documents.batchUpdate(documentId=documentId, body=scoped, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._documents, name)


class TabScopedDocs(ServiceView):
    """A Docs service whose every read and edit is one tab's (see the module
    docstring)."""

    def __init__(self, base: Any, tab_id: str):
        super().__init__(base)
        self.tab_id = tab_id

    def documents(self) -> _TabScopedDocuments:
        return _TabScopedDocuments(self.base_service.documents(), self.tab_id)


def tab_scoped_context(lc: SpreadsheetContext, tab_id: str | None) -> SpreadsheetContext:
    """`lc` itself for no tab, else a shallow copy whose docs_service edits that tab.
    Every other field is shared with `lc`."""
    if tab_id is None:
        return lc
    if not tab_id.strip():
        # Never reached through a tool, whose OptionalTabId refuses it first.
        raise ValueError("tab_id is blank; omit it to use the document's default tab")
    scoped = copy.copy(lc)
    scoped.docs_service = TabScopedDocs(lc.docs_service, tab_id)
    return scoped


async def _tab_batch_update(lc: SpreadsheetContext, doc_id: str, request: dict) -> dict:
    """One tab request's reply. Raises on a failed call: Docs answers an unknown tab
    or parent tab ID with a 400 that names it (checked live)."""
    with doc_invalidating(lc.doc_cache, doc_id):
        response = await execute_in_thread(
            lc.docs_service.documents()
            .batchUpdate(documentId=doc_id, body={"requests": [request]})
            .execute,
            lc.docs_service,
        )
    replies = response.get("replies") or [{}]
    return replies[0] or {}


def register(tool):
    @tool(annotations=ToolAnnotations(title="Add Document Tab"))
    async def add_doc_tab(
        doc_id: str,
        title: NullableText = None,
        parent_tab_id: OptionalTabId = None,
        index: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add an empty tab to a Google Doc, optionally as a child of another tab.

        Args:
            doc_id: The Google Doc file ID.
            title: The new tab's title. Default: Docs names it ("Tab 2", ...).
            parent_tab_id: Optional ID of the tab to nest the new one under, e.g.
                "t.abc123" from get_doc_structure's tabs list. Docs nests tabs up to
                three levels deep. Default: a top-level tab.
            index: Optional zero-based position among its sibling tabs. Default:
                after the last one. A top-level tab added at index 0 becomes the
                document's default tab, the one every Docs tool reads and edits when
                no tab_id is passed.

        Returns:
            {docId, tabId, title, parentTabId, index, nestingLevel} for the new
            tab: pass its tabId as tab_id to write_doc_content or another edit tool
            to fill it. Returns {"error"} if the call fails, e.g. parent_tab_id
            names no tab of the document.
        """
        lc = ctx.request_context.lifespan_context
        properties: dict[str, Any] = {}
        if title is not None:
            properties["title"] = title
        if parent_tab_id is not None:
            properties["parentTabId"] = parent_tab_id
        if index is not None:
            properties["index"] = index
        try:
            reply = await _tab_batch_update(
                lc, doc_id, {"addDocumentTab": {"tabProperties": properties}}
            )
        except Exception as e:
            return {"error": str(e)}
        added = reply.get("addDocumentTab", {}).get("tabProperties") or {}
        if not added.get("tabId"):
            return {"error": "Docs API returned no tabId for addDocumentTab"}
        return {
            "docId": doc_id,
            "tabId": added["tabId"],
            "title": added.get("title"),
            "parentTabId": added.get("parentTabId"),
            "index": added.get("index", 0),
            "nestingLevel": added.get("nestingLevel", 0),
        }

    @tool(annotations=ToolAnnotations(title="Rename Document Tab", idempotent_hint=True))
    async def rename_doc_tab(
        doc_id: str,
        tab_id: TabId,
        title: str,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Rename one tab of a Google Doc.

        Args:
            doc_id: The Google Doc file ID.
            tab_id: The tab's ID, e.g. "t.abc123" from a tab URL's ?tab=t.abc123,
                or from get_doc_structure's tabs list.
            title: The tab's new title.

        Returns:
            {docId, tabId, title}. Returns {"error"} if the call fails, e.g.
            tab_id names no tab of the document.
        """
        lc = ctx.request_context.lifespan_context
        try:
            await _tab_batch_update(
                lc,
                doc_id,
                {
                    "updateDocumentTabProperties": {
                        "tabProperties": {"tabId": tab_id, "title": title},
                        "fields": "title",
                    }
                },
            )
        except Exception as e:
            return {"error": str(e)}
        return {"docId": doc_id, "tabId": tab_id, "title": title}

    @tool(annotations=ToolAnnotations(title="Delete Document Tab", destructive_hint=True))
    async def delete_doc_tab(
        doc_id: str,
        tab_id: TabId,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete one tab of a Google Doc, with its content and every tab nested
        under it.

        Args:
            doc_id: The Google Doc file ID.
            tab_id: The tab's ID, e.g. "t.abc123" from a tab URL's ?tab=t.abc123,
                or from get_doc_structure's tabs list.

        Returns:
            {docId, deletedTabIds, tabs}: deletedTabIds is the tab and its child
            tabs, and tabs is the document's remaining tabs (tabId, title,
            parentTabId, nestingLevel). Deleting the first tab makes the next one
            the default tab, the one every Docs tool reads and edits when no tab_id
            is passed. Returns {"error"} if the call fails, e.g. tab_id names no tab
            of the document or it's the document's only tab. Revision history
            (list_revisions) keeps the deleted content.
        """
        lc = ctx.request_context.lifespan_context
        docs_service = lc.docs_service
        try:
            before = await execute_in_thread(
                docs_service.documents()
                .get(documentId=doc_id, includeTabsContent=True, fields=tab_fields_only())
                .execute,
                docs_service,
            )
            summaries = [tab_summary(tab) for tab in iter_tabs(before)]
            if not any(s["tabId"] == tab_id for s in summaries):
                # Raises TabNotFoundError, naming the document's tabs.
                select_tab(before, tab_id)
            deleted = _with_descendants(summaries, tab_id)
            await _tab_batch_update(lc, doc_id, {"deleteTab": {"tabId": tab_id}})
        except Exception as e:
            return {"error": str(e)}
        return {
            "docId": doc_id,
            "deletedTabIds": deleted,
            "tabs": [s for s in summaries if s["tabId"] not in deleted],
        }


def _with_descendants(summaries: list[dict[str, Any]], tab_id: str) -> list[str]:
    """`tab_id` and the ID of every tab nested under it, in document order."""
    found = {tab_id}
    for summary in summaries:
        if summary["parentTabId"] in found:
            found.add(summary["tabId"])
    return [s["tabId"] for s in summaries if s["tabId"] in found]
