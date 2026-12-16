r"""Docs text-range editing tools.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Text-range editing tools (`insert_doc_text`, `delete_doc_range`, `insert_page_break`,
`insert_softbreak_paragraph`). `insert_softbreak_paragraph` joins lines with `"\v"` in a
single `insertText` (the API keeps it one paragraph, like Shift+Enter) and sets
`namedStyleType` explicitly over the inserted span. `insert_doc_text` reads the body
first (fields-masked, with `revisionId`) whenever it has a body insertion (one with no
truthy `segment_id`: Docs reads an empty or null one as the body). When one lands in the
collapsed paragraphs after a final table (`emitter.collapsed_trailing_paragraph`: every
paragraph from the table to the end carries the collapse signature, recognized by it,
never by being empty) it ends the batch with an `updateParagraphStyle` naming
`lineSpacing,spaceAbove,spaceBelow` with no values, which clears them, from the first of
them to the body's end as they stand after every insertion, and sends the batch with
`writeControl.targetRevisionId` set to the read's revision, so an edit made since is
transformed against it instead of leaving the range stale (#1439).

`replace_doc_text` (#1204) sends one `replaceAllText` per pair, in the caller's order, in
one `batchUpdate`, and reads each pair's count from its reply's `occurrencesChanged`,
which Docs leaves out when nothing matched (checked live), so a missing count is 0. It
refuses an empty `find` before any call (Docs answers it with a 400) and an empty
`tab_ids` (Docs reads `tabIds: []` as no tab and changes nothing, answering 200). Each
`tab_ids` entry is checked against the doc's tabs, child tabs included, before the
write, because Docs answers an unknown tab ID with a bare 500. A child tab's ID is only
reachable with `includeTabsContent=True`, read field-masked to tab IDs alone
(`_TAB_IDS_FIELDS`).

History: docs/design/module-history.md#toolsdocseditingpy
"""

import logging
from dataclasses import replace
from typing import Any

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..params import NullableRef
from .emitter import collapsed_trailing_paragraph
from .indices import utf16_len
from .invalidation import doc_invalidating
from .style import (
    _NAMED_STYLE_TYPES,
    _font_family_error,
    _font_family_requests,
    _is_paragraph_start,
    _link_url_error,
    _Look,
    _read_for_run_looks,
    _RunLooks,
    _text_style_and_fields,
    _write_error,
)
from .tabs import OptionalTabId, tab_scoped_context

logger = logging.getLogger(__name__)

# Only what collapsed_trailing_paragraph reads: each body element's range, whether
# it's a table, and the paragraph spacing; plus the revision the read saw.
_TRAILING_PARAGRAPH_FIELDS = (
    "revisionId,body/content(startIndex,endIndex,table/rows,"
    "paragraph/paragraphStyle(lineSpacing,spaceAbove,spaceBelow))"
)


def _tab_ids_fields(depth: int) -> str:
    """A field mask that reads only tab IDs, `depth` levels of child tabs deep."""
    inner = "tabProperties(tabId)"
    for _ in range(depth):
        inner = f"tabProperties(tabId),childTabs({inner})"
    return f"tabs({inner})"


# Docs nests child tabs a few levels deep; reading well past that costs nothing, since
# a mask over levels a doc doesn't have returns nothing for them.
_TAB_IDS_FIELDS = _tab_ids_fields(10)


def _doc_tab_ids(doc: dict) -> set[str]:
    """Every tab ID in a `documents.get(includeTabsContent=True)` response, child tabs
    included."""
    found: set[str] = set()
    stack = list(doc.get("tabs") or [])
    while stack:
        tab = stack.pop()
        tab_id = (tab.get("tabProperties") or {}).get("tabId")
        if tab_id:
            found.add(tab_id)
        stack.extend(tab.get("childTabs") or [])
    return found


_REPLACEMENT_KEYS = frozenset({"find", "replace"})


def _replacements_error(replacements: list[dict]) -> str | None:
    """Why `replace_doc_text`'s `replacements` can't be sent, or None."""
    if not replacements:
        return "replacements list is empty"
    for i, pair in enumerate(replacements):
        if not isinstance(pair, dict):
            return f"replacements[{i}] must be an object with 'find' and 'replace'"
        unknown = sorted(set(pair) - _REPLACEMENT_KEYS)
        if unknown:
            return (
                f"replacements[{i}] has unknown key(s) {', '.join(unknown)}; "
                "each pair takes only 'find' and 'replace'"
            )
        find = pair.get("find")
        if not isinstance(find, str) or not find:
            return f"replacements[{i}]: 'find' must be non-empty text"
        if not isinstance(pair.get("replace"), str):
            return f"replacements[{i}]: 'replace' must be text ('' deletes the match)"
    return None


def _in_body(op: dict) -> bool:
    """An insertion goes to the body unless it names a header or footer: the Docs API
    reads an empty or null segmentId as the body."""
    return not op.get("segment_id")


async def _trailing_paragraph_reset(
    docs_service, doc_id: str, sorted_ops: list[dict]
) -> tuple[dict, str | None] | None:
    """The request that gives text inserted into the collapsed paragraphs after a
    doc's final table their line spacing back, with the revision ID it was computed
    against, or None when no insertion goes there (#1439).

    The emitter collapses the paragraph after a final table
    (`_build_trailing_para_after_table_collapse`, #1100), and inserted text takes its
    1% line spacing and overprints the table. The request clears lineSpacing,
    spaceAbove and spaceBelow by naming them with no value, so the text takes its
    named style's (checked live), from the first collapsed paragraph's start to the
    body's end once the insertions have landed. It goes after every insertText, so
    its range counts all of them. Header and footer insertions neither land there nor
    move the body.

    The range comes from this read, so the caller sends the batch with the read's
    revision as `targetRevisionId`: an edit made since is then transformed against
    the batch instead of leaving the range stale (PR #1631 QA round 1).
    """
    body_ops = [op for op in sorted_ops if _in_body(op)]
    if not body_ops:
        return None
    doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id, fields=_TRAILING_PARAGRAPH_FIELDS).execute,
        docs_service,
    )
    found = collapsed_trailing_paragraph((doc.get("body") or {}).get("content") or [])
    if found is None:
        return None
    start, end = found
    # The final paragraph's own newline can't take text, so the last index into the
    # collapsed run is end - 1.
    if not any(start <= op["index"] <= end - 1 for op in body_ops):
        return None
    shift = sum(utf16_len(op["text"]) for op in body_ops if op["index"] < start)
    added = sum(utf16_len(op["text"]) for op in body_ops)
    request = {
        "updateParagraphStyle": {
            "range": {"startIndex": start + shift, "endIndex": end + added},
            "paragraphStyle": {},
            "fields": "lineSpacing,spaceAbove,spaceBelow",
        }
    }
    return request, doc.get("revisionId")


def register(tool):
    @tool(
        annotations=ToolAnnotations(title="Insert Document Text", destructive_hint=True),
        default=True,
    )
    async def insert_doc_text(
        doc_id: str,
        insertions: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Insert text at one or more positions in a Google Doc.

        All indices are interpreted as positions in the document before any of
        the insertions in this call. Insertions are applied high-index-first so
        earlier indices are not shifted by later ones.

        Use get_doc_structure to obtain the correct target indices.

        Args:
            doc_id: The Google Doc file ID.
            insertions: List of insertion dicts. Required keys:
                index (int): document position to insert at.
                text (str): text to insert. "\\n" creates a new paragraph.
              Optional keys:
                segment_id (str): segmentId of the header or footer to insert into
                    (the headerId / footerId returned by create_header_or_footer;
                    if it isn't listed, through run_tool where available).
                    Omit to insert into the document body.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of insertions applied. When text goes
            into the collapsed empty paragraph that create_doc and the other content
            writers leave after a doc's final table, that text gets the doc's normal
            line spacing back, and the result's trailingParagraphReset is true.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not insertions:
            return {"error": "insertions list is empty"}
        try:
            sorted_ops = sorted(insertions, key=lambda x: x["index"], reverse=True)
            requests = []
            for op in sorted_ops:
                location: dict[str, Any] = {"index": op["index"]}
                if not _in_body(op):
                    location["segmentId"] = op["segment_id"]
                requests.append({"insertText": {"location": location, "text": op["text"]}})
            reset = await _trailing_paragraph_reset(lc.docs_service, doc_id, sorted_ops)
            body: dict[str, Any] = {"requests": requests}
            if reset:
                reset_request, revision_id = reset
                requests.append(reset_request)
                if revision_id:
                    body["writeControl"] = {"targetRevisionId": revision_id}
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents().batchUpdate(documentId=doc_id, body=body).execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}
        logger.debug("insert_doc_text: %d insertions in doc %s", len(sorted_ops), doc_id)
        result: dict[str, Any] = {"docId": doc_id, "insertions": len(sorted_ops)}
        if reset:
            result["trailingParagraphReset"] = True
        return result

    @tool(
        annotations=ToolAnnotations(title="Delete Document Range", destructive_hint=True),
        default=True,
    )
    async def delete_doc_range(
        doc_id: str,
        deletions: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete one or more content ranges from a Google Doc.

        All indices are interpreted as positions in the document before any of
        the deletions in this call. Deletions are applied high-index-first so
        earlier indices are not shifted by later ones.

        Use get_doc_structure to obtain the correct start/end indices.

        Args:
            doc_id: The Google Doc file ID.
            deletions: List of {"start_index": int, "end_index": int}.
                The range [start_index, end_index) is deleted (end_index is exclusive).
                Do not include the document's final newline (last endIndex - 1).
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of deletions applied.

        Note:
            Including a paragraph's trailing paragraph mark in the deleted range
            merges that paragraph into the next one, and the merged result inherits
            the *next* paragraph's style (e.g. deleting through a NORMAL_TEXT
            paragraph's newline when the following paragraph is HEADING_1 leaves the
            surviving content styled as HEADING_1). Text inserted afterward at that
            position silently picks up the same inherited style. Follow a
            paragraph-mark-inclusive delete with an explicit updateParagraphStyle
            (style_doc_range's named_style_type, or insert_softbreak_paragraph's
            named_style_type; insert_softbreak_paragraph if it isn't listed,
            through run_tool where available) rather than assuming the original
            style survived.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not deletions:
            return {"error": "deletions list is empty"}
        try:
            sorted_ops = sorted(deletions, key=lambda x: x["start_index"], reverse=True)
            requests = [
                {
                    "deleteContentRange": {
                        "range": {
                            "startIndex": op["start_index"],
                            "endIndex": op["end_index"],
                        }
                    }
                }
                for op in sorted_ops
            ]
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}
        logger.debug("delete_doc_range: %d deletions in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "deletions": len(requests)}

    @tool(annotations=ToolAnnotations(title="Replace Document Text", destructive_hint=True))
    async def replace_doc_text(
        doc_id: str,
        replacements: list[dict],
        case_sensitive: bool = True,
        tab_ids: list[str] | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Find and replace text everywhere it occurs in a Google Doc, for one or more
        find/replace pairs in a single call. Fills a template in one call: copy_file
        the template doc, then pass one pair per placeholder, e.g.
        [{"find": "{{name}}", "replace": "Ada"}, {"find": "{{date}}", "replace": "May 1"}].

        Matching is literal text, not a regular expression. It covers the body,
        table cells, headers, footers and footnotes, in every tab of the doc unless
        tab_ids limits it. The replacement takes the formatting of the text it
        replaces (bold, links, font), so a template's styling survives. A "\\n" in
        replace starts a new paragraph.

        The pairs apply in the order given, all in one edit: a later pair also sees
        the text an earlier one wrote, so a replace value that contains a later
        pair's find text is replaced again. To swap two strings, go through a
        placeholder that occurs nowhere else. If any pair fails, none is applied.

        find_in_doc searches less of a doc: each tab's body, without headers,
        footers or footnotes, ignoring case by default. A find_in_doc preview can show fewer matches than this
        tool replaces, so read the occurrence counts it returns.

        Args:
            doc_id: The Google Doc file ID.
            replacements: List of {"find": str, "replace": str}. find is the text to
                match (non-empty); replace is its replacement ("" deletes each match).
            case_sensitive: Whether find must match case exactly (default True).
                False matches any mix of upper and lower case.
            tab_ids: Optional list of tab IDs to limit the replacement to, e.g. the
                "t.abc123" in a doc URL's ?tab=t.abc123. A tab ID covers that tab
                only, not its child tabs. Omit to replace in every tab.

        Returns:
            {docId, replacements: [{find, occurrences}, ...] in the order given,
            total_occurrences}. A pair with no match reports 0 occurrences and isn't
            an error. Returns {"error": ...} for an empty or malformed pair, an empty
            tab_ids, a tab ID the doc doesn't have, or a failed Docs API call.
        """
        problem = _replacements_error(replacements)
        if problem:
            return {"error": problem}
        if tab_ids is not None:
            if not tab_ids:
                return {"error": "tab_ids is empty; omit it to replace in every tab"}
            if not all(isinstance(t, str) and t for t in tab_ids):
                return {"error": "every tab_ids entry must be a non-empty tab ID"}
        lc = ctx.request_context.lifespan_context
        try:
            if tab_ids is not None:
                doc = await execute_in_thread(
                    lc.docs_service.documents()
                    .get(documentId=doc_id, includeTabsContent=True, fields=_TAB_IDS_FIELDS)
                    .execute,
                    lc.docs_service,
                )
                missing = [t for t in dict.fromkeys(tab_ids) if t not in _doc_tab_ids(doc)]
                if missing:
                    return {
                        "error": f"this doc has no tab with ID {', '.join(missing)}; "
                        "a tab's ID is the ?tab= value in its URL"
                    }
            requests = []
            for pair in replacements:
                request: dict[str, Any] = {
                    "containsText": {"text": pair["find"], "matchCase": case_sensitive},
                    "replaceText": pair["replace"],
                }
                if tab_ids is not None:
                    request["tabsCriteria"] = {"tabIds": list(tab_ids)}
                requests.append({"replaceAllText": request})
            with doc_invalidating(lc.doc_cache, doc_id):
                response = await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}
        replies = response.get("replies") or []
        counts = []
        for i, pair in enumerate(replacements):
            reply = replies[i] if i < len(replies) else {}
            # Docs leaves occurrencesChanged out when nothing matched.
            occurrences = (reply.get("replaceAllText") or {}).get("occurrencesChanged", 0)
            counts.append({"find": pair["find"], "occurrences": occurrences})
        total = sum(c["occurrences"] for c in counts)
        logger.debug(
            "replace_doc_text: %d pairs, %d occurrences in doc %s", len(counts), total, doc_id
        )
        return {"docId": doc_id, "replacements": counts, "total_occurrences": total}

    @tool(annotations=ToolAnnotations(title="Insert Page Break", destructive_hint=True))
    async def insert_page_break(
        doc_id: str,
        index: int,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Insert an explicit page break at a specific index in a Google Doc.

        Use get_doc_structure to find a suitable insertion index.

        Args:
            doc_id: The Google Doc file ID.
            index: Document body index where the page break should be inserted.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and the insertion index.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)

        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(
                        documentId=doc_id,
                        body={"requests": [{"insertPageBreak": {"location": {"index": index}}}]},
                    )
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("insert_page_break: at index %d in doc %s", index, doc_id)
        return {"docId": doc_id, "index": index}

    @tool(annotations=ToolAnnotations(title="Insert Soft-Break Paragraph", destructive_hint=True))
    async def insert_softbreak_paragraph(
        doc_id: str,
        index: int,
        lines: list[dict],
        named_style_type: NullableRef = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Insert a single paragraph built from multiple lines joined by soft line
        breaks (Shift+Enter in the Docs UI). The paragraph's style is left
        untouched unless a named_style_type is passed, in which case it is set
        explicitly over the whole paragraph.

        Use this for metadata/header-style blocks that must render as one tight
        paragraph with no blank line between rows — e.g. a document header block:
            Document ID: KH-OPS-001   (bold)
            Category: AWS / Database
            Source: ...
        insert_doc_text with "\\n" between lines creates separate paragraphs with a
        blank line between them instead.

        Passing a named_style_type applies the Docs API behaviour documented
        on style_doc_range: when it's the style the paragraph already has,
        updateParagraphStyle re-applies the named style's own text properties
        over the paragraph's runs, clearing any inline text styles the paragraph
        carried; a different style keeps them. It also sidesteps
        delete_doc_range's paragraph-merge style-inheritance gotcha (see its
        docstring). To replace existing content with a soft-break block, delete
        it first with delete_doc_range, then call this tool at the same index
        passing named_style_type (e.g. NORMAL_TEXT): the deletion's merge
        leaves the position styled by the paragraph it merged into, so the
        original style cannot be assumed to have survived.

        Either way, set the styles you want on the line dicts rather than
        relying on the paragraph's previous formatting: inserted lines inherit
        the inline style of their neighbour (bold, italic, strikethrough, link
        included) — the character before index, or at a paragraph's first
        index the character at index, the paragraph's own first character —
        and a line can set a field to false to
        clear an inherited style. A font_family line keeps the bold and font
        weight the insert inherited, and the bold and weight of its paragraph's
        named style, unless the line sets bold itself, as style_doc_range keeps a
        run's. With a named_style_type, a line with no weight of its own shows
        that style's, and when it's the style the paragraph already has, the
        paragraph-style request
        takes the inherited bold and weight away first, so only that named style's
        bold and weight are kept then.

        Args:
            doc_id: The Google Doc file ID.
            index: Document position to insert at. Use get_doc_structure to find it.
            lines: List of line dicts, each with:
                text (str): the line's text (required, non-empty).
                Optional per-line text style, applied only to that line's own span
                (same vocabulary as style_doc_range's text-style fields):
                  bold, italic, underline, strikethrough (bool)
                  font_size (float): size in points
                  font_family (str | null): font family name (e.g. "Courier New",
                      "Consolas"); null clears it, so the line takes its named
                      style's font. A name Docs doesn't recognise renders as Arial.
                  foreground_color (dict): {"red": 0-1, "green": 0-1, "blue": 0-1}
                  link_url (str | null): set a hyperlink (null to clear); a
                      target style_doc_range refuses returns {"error"} here too,
                      before anything is inserted.
            named_style_type: Optional paragraph style applied to the whole
                paragraph the inserted block ends up in (per Docs API
                updateParagraphStyle semantics, this covers the entire paragraph
                touched by the insert, not just the newly-inserted span):
                NORMAL_TEXT, HEADING_1 … HEADING_6, TITLE, SUBTITLE.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, start_index, end_index (the inserted block's
            span), and line_ranges — a parallel list of {start_index, end_index}
            per line, usable directly with style_doc_range for any styling beyond
            what this call already applied.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)

        if not lines:
            return {"error": "lines list is empty"}
        for line in lines:
            if not line.get("text"):
                return {"error": "every line must have non-empty 'text'"}
        if named_style_type is not None and named_style_type not in _NAMED_STYLE_TYPES:
            return {
                "error": f"invalid named_style_type {named_style_type!r}; must be one of: "
                f"{', '.join(sorted(_NAMED_STYLE_TYPES))}"
            }

        joined_text = "\v".join(line["text"] for line in lines)
        end_index = index + utf16_len(joined_text)

        for i, line in enumerate(lines):
            if "font_family" in line:
                problem = _font_family_error(line["font_family"], nullable=True)
                if problem:
                    return {"error": f"lines[{i}]: {problem}"}
            if "link_url" in line:
                problem = _link_url_error(line["link_url"])
                if problem:
                    return {"error": f"lines[{i}]: {problem}"}

        # #1499 item 4: inserted text takes its neighbour's own bold and font weight,
        # and a font_family line's font request would change both (_RunLooks), so the
        # neighbour's are read once, before the insert, and kept on each such line,
        # as style_doc_range keeps a run's (#1273, #1038), along with the weight the
        # paragraph's named style gives it (PR #1681 QA round 1). At a paragraph's first
        # index the neighbour is the character at index itself — the paragraph's own
        # first character — not the one before it (#1584). With named_style_type, the
        # updateParagraphStyle request goes out first: the line shows that style's
        # weight, and when it's the style the paragraph already has, the request also
        # takes the inserted text's own bold and weight away, so the line keeps none
        # (both checked live, PR #1681 QA round 2).
        neighbour: _Look | None = None
        revision_id: str | None = None
        if any(
            isinstance(line.get("font_family"), str) and line.get("bold") is not True
            for line in lines
        ):
            try:
                doc = await _read_for_run_looks(lc.docs_service, doc_id)
            except Exception as e:
                return {"error": f"failed to fetch doc: {e}"}
            run_looks = _RunLooks.from_document(doc)
            probe = index if _is_paragraph_start(doc, index) else index - 1
            neighbour = run_looks.at(probe)
            if named_style_type is not None:
                inherited = run_looks.named_weight(named_style_type)
                if run_looks.style_at(index) == named_style_type:
                    neighbour = _Look(index, index, inherited=inherited)
                else:
                    neighbour = replace(neighbour, inherited=inherited)
            revision_id = doc.get("revisionId")

        requests: list[dict[str, Any]] = [
            {"insertText": {"location": {"index": index}, "text": joined_text}},
        ]
        # #1489: only touch the paragraph's style when asked to — an unasked
        # updateParagraphStyle re-applies the named style's text properties
        # over the paragraph's runs and wipes its existing inline styles.
        if named_style_type is not None:
            requests.append(
                {
                    "updateParagraphStyle": {
                        "range": {"startIndex": index, "endIndex": end_index},
                        "paragraphStyle": {"namedStyleType": named_style_type},
                        "fields": "namedStyleType",
                    }
                }
            )

        line_ranges: list[dict[str, int]] = []
        cursor = index
        for i, line in enumerate(lines):
            line_start = cursor
            line_end = line_start + utf16_len(line["text"])
            line_ranges.append({"start_index": line_start, "end_index": line_end})
            rng = {"startIndex": line_start, "endIndex": line_end}

            text_style, fields = _text_style_and_fields(line)
            if "weightedFontFamily" in text_style:
                looks = []
                if neighbour is not None:
                    looks = [replace(neighbour, start=line_start, end=line_end)]
                requests.extend(_font_family_requests(rng, text_style, fields, looks))
            elif fields:
                # A link-clear-only line legitimately produces an empty text_style
                # with fields=["link"] — see _text_style_and_fields's own docstring
                # (#408), the single source of truth for this contract rather than
                # a second copy of the same prose (issue #448).
                requests.append(
                    {
                        "updateTextStyle": {
                            "range": rng,
                            "textStyle": text_style,
                            "fields": ",".join(fields),
                        }
                    }
                )

            cursor = line_end + (1 if i < len(lines) - 1 else 0)  # +1 for the "\v" separator

        # The insert's index and the kept look come from the read, so the batch goes
        # only against the revision it read (#1289).
        body: dict[str, Any] = {"requests": requests}
        if revision_id:
            body["writeControl"] = {"requiredRevisionId": revision_id}
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents().batchUpdate(documentId=doc_id, body=body).execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": _write_error(e, bool(revision_id))}

        logger.debug(
            "insert_softbreak_paragraph: %d lines at index %d in doc %s",
            len(lines),
            index,
            doc_id,
        )
        return {
            "docId": doc_id,
            "start_index": index,
            "end_index": end_index,
            "line_ranges": line_ranges,
        }
