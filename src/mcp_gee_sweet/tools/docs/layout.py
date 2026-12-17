"""Docs header and footer tool.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

`create_header_or_footer`, through `_create_header_or_footer` (#1527). The reply is
keyed by the request's own name (`createHeader`/`createFooter`).
"""

import logging
from typing import Any, Literal

from googleapiclient.errors import HttpError
from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..params import NullableText
from .invalidation import doc_invalidating
from .tabs import OptionalTabId, tab_scoped_context

logger = logging.getLogger(__name__)


async def _create_header_or_footer(
    lc, doc_id: str, kind: str, content: str | None
) -> dict[str, Any]:
    """The body of create_header_or_footer.

    Returns {"id": <headerId or footerId>}, plus "warning" if the content insert
    failed; {"id": None, "warning": ...} if the ID couldn't be found (no content
    is inserted then); or {"error": ...}."""
    if kind not in ("header", "footer"):
        return {"error": f"kind must be 'header' or 'footer', got {kind!r}"}
    request_name = "createHeader" if kind == "header" else "createFooter"
    id_field = f"{kind}Id"

    segment_id = None
    try:
        with doc_invalidating(lc.doc_cache, doc_id):
            response = await execute_in_thread(
                lc.docs_service.documents()
                .batchUpdate(
                    documentId=doc_id,
                    body={"requests": [{request_name: {"type": "DEFAULT"}}]},
                )
                .execute,
                lc.docs_service,
            )
        replies = response.get("replies") or []
        if replies:
            # The reply is keyed by the request's own name (checked live, #1527).
            segment_id = (replies[0].get(request_name) or {}).get(id_field)
    except HttpError as e:
        if "already exists" not in str(e).lower():
            return {"error": str(e)}
    except Exception as e:
        return {"error": str(e)}

    # The doc already had one, or the reply didn't name it: read it from documentStyle.
    lookup_error = None
    if segment_id is None:
        try:
            doc = await execute_in_thread(
                lc.docs_service.documents().get(documentId=doc_id, fields="documentStyle").execute,
                lc.docs_service,
            )
            segment_id = doc.get("documentStyle", {}).get(
                "defaultHeaderId" if kind == "header" else "defaultFooterId"
            )
        except Exception as e:
            lookup_error = str(e)

    if segment_id is None:
        # Never a silent None: say why there's no ID, and that content wasn't written
        # (PR #1548 QA round 1).
        reason = (
            f"its ID couldn't be read ({lookup_error})"
            if lookup_error
            else "the doc reports no default " + kind
        )
        warning = f"{kind.capitalize()} not confirmed: {reason}."
        if content:
            warning += " The content was not inserted."
        return {"id": None, "warning": warning}

    if content:
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(
                        documentId=doc_id,
                        body={
                            "requests": [
                                {
                                    "insertText": {
                                        "text": content,
                                        "location": {"index": 0, "segmentId": segment_id},
                                    }
                                }
                            ]
                        },
                    )
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {
                "id": segment_id,
                "warning": f"{kind.capitalize()} created but content insert failed: {e}",
            }

    logger.debug("create %s: %sId=%s in doc %s", kind, kind, segment_id, doc_id)
    return {"id": segment_id}


def register(tool):
    @tool(
        annotations=ToolAnnotations(title="Create Document Header or Footer", destructive_hint=True)
    )
    async def create_header_or_footer(
        doc_id: str,
        kind: Literal["header", "footer"],
        content: NullableText = None,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add a page header or footer to a Google Doc, shown on every page.

        Creates the doc's default header or footer and optionally inserts plain
        text into it. If the doc already has one, the text is inserted at its
        start. To add more text later, call insert_doc_text with the returned
        headerId or footerId as an insertion's segment_id: its text starts at
        index 0 (get_doc_structure reads only the body). style_doc_range can't target a header or footer. The Docs API can't
        create a first-page-only header or footer; add one in the Docs UI.

        Args:
            doc_id: The Google Doc file ID.
            kind: "header" or "footer".
            content: Optional plain text content to insert into it.
            tab_id: Optional ID of the document tab to add it to (each tab has
                its own headers and footers), e.g. "t.abc123" from a tab URL's
                ?tab=t.abc123. Default: the document's default (first) tab.

        Returns:
            Confirmation with docId, kind, and headerId (for a header) or footerId
            (for a footer), the segment_id for later insert_doc_text
            insertions into it. Includes "warning" if
            it was created but the content insert failed, or if its ID couldn't be
            read (the ID is then null and no content was inserted).
        """
        result = await _create_header_or_footer(
            tab_scoped_context(ctx.request_context.lifespan_context, tab_id), doc_id, kind, content
        )
        if "error" in result:
            return result
        out = {"docId": doc_id, "kind": kind, f"{kind}Id": result["id"]}
        if "warning" in result:
            out["warning"] = result["warning"]
        return out
