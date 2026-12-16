"""Docs named-range tool.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Helper (`_create_named_range`) and tools (`create_named_range`, whose omitted
`end_index` spans one character, #1527), extracted out of `content.py` (#371) since
they're fully self-contained. Its output isn't a link target (only UI-created
bookmarks/headings are).
"""

import logging
from typing import Any

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..params import NullableRef
from .invalidation import doc_invalidating
from .tabs import tab_scoped_context

logger = logging.getLogger(__name__)


async def _create_named_range(
    docs_service, doc_cache, doc_id: str, name: str, start_index: int, end_index: int
) -> dict[str, Any]:
    """The body of create_named_range.

    Returns {"error": ...} on any API failure or a success response with no
    usable reply — never raises, matching every sibling tool in this file.
    """
    try:
        with doc_invalidating(doc_cache, doc_id):
            response = await execute_in_thread(
                docs_service.documents()
                .batchUpdate(
                    documentId=doc_id,
                    body={
                        "requests": [
                            {
                                "createNamedRange": {
                                    "name": name,
                                    "range": {
                                        "startIndex": start_index,
                                        "endIndex": end_index,
                                    },
                                }
                            }
                        ]
                    },
                )
                .execute,
                docs_service,
            )
        replies = response.get("replies") or []
        named_range_id = (
            replies[0].get("createNamedRange", {}).get("namedRangeId") if replies else None
        )
        if not named_range_id:
            return {"error": "Docs API returned no namedRangeId for createNamedRange"}
    except Exception as e:
        return {"error": str(e)}

    return {
        "docId": doc_id,
        "namedRangeId": named_range_id,
        "name": name,
        "startIndex": start_index,
        "endIndex": end_index,
    }


def register(tool):
    @tool(annotations=ToolAnnotations(title="Create Named Range", destructive_hint=True))
    async def create_named_range(
        doc_id: str,
        name: str,
        start_index: int,
        end_index: int | None = None,
        tab_id: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Create a named range over a span of content in a Google Doc, or over the
        single character at start_index as a named anchor point.

        Not a Docs bookmark: nothing can link to a named range, and it doesn't
        appear in the Docs UI. To link to a spot, link to a heading: its URL is
        …/edit?tab=<tabId>#heading=<headingId>, with the heading's tab and
        headingId from get_doc_structure (t.0 when it reports no tabId).

        No tool in this server reads or uses named ranges; they're for other
        Docs API clients, which can find the range by name without tracking raw
        indices: the Docs API shifts its bounds as content is inserted or
        deleted elsewhere in the doc.

        Use get_doc_structure to find start/end indices for the target span.

        Args:
            doc_id: The Google Doc file ID.
            name: Name for the range. Not required to be unique; 1-256 UTF-16 code units.
            start_index: Start of the range (inclusive).
            end_index: End of the range (exclusive). If omitted, the range is the
                single character at start_index (end_index = start_index + 1).
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId, namedRangeId, name, startIndex, endIndex.

        Note:
            A link can target only a heading or a bookmark made in the Docs UI;
            the Docs API has no request that creates a bookmark.
        """
        if end_index is None:
            end_index = start_index + 1
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        result = await _create_named_range(
            lc.docs_service, lc.doc_cache, doc_id, name, start_index, end_index
        )
        if "error" not in result:
            logger.debug(
                "create_named_range: %r [%d, %d) in doc %s -> %s",
                name,
                start_index,
                end_index,
                doc_id,
                result["namedRangeId"],
            )
        return result
