import logging
from typing import Any

from mcp.types import ToolAnnotations

from ..auth import INJECTED, ToolContext
from .params import NullableRef

logger = logging.getLogger(__name__)


def register(tool):
    @tool(annotations=ToolAnnotations(title="Get Cache TTL", read_only_hint=True))
    async def get_cache_ttl(ctx: ToolContext = INJECTED) -> dict[str, Any]:
        """
        Read the cache TTL currently in effect for the calling client.

        Under stdio and streamable-http it is one TTL for the whole server
        process. Under SSE each connection keeps its own, starting at CACHE_TTL.

        Returns:
            {"ttl_seconds": <int>}. All five cache namespaces are always kept in
            sync by set_cache_ttl, so a single value represents all of them.
        """
        lc = ctx.request_context.lifespan_context
        return {"ttl_seconds": lc.cache.get_ttl()}

    @tool(annotations=ToolAnnotations(title="Set Cache TTL"))
    async def set_cache_ttl(ttl_seconds: int, ctx: ToolContext = INJECTED) -> dict[str, Any]:
        """
        Change the cache time-to-live at runtime, without restarting the server.

        Under stdio and streamable-http every client shares one set of caches, so
        the change applies to all of them until the process exits. Under SSE it
        applies to this connection only, and a reconnect starts again at
        CACHE_TTL; a re-authorization within the connection keeps it.

        The TTL decides when this connection treats a cached entry as expired.
        Connections of the same Google account share the entries, so one this
        connection expires is refetched by the others too: a TTL of 0 here
        makes them refetch as well. Use get_cache_ttl first if you need to
        restore the previous value afterward.

        Args:
            ttl_seconds: New TTL in seconds, applied to all five cache namespaces
                (sheet structure, sheet data, Drive folders, docs, calendars).
                Must be >= 0; 0 effectively disables TTL-based caching (every
                entry is immediately eligible for expiry).

        Returns:
            Confirmation with the new TTL. Set CACHE_TTL in the environment/.env
            for the TTL the server (or, under SSE, each connection) starts with.
        """
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be >= 0")

        lc = ctx.request_context.lifespan_context
        previous = lc.cache.get_ttl()
        for cache in (
            lc.cache,
            lc.sheet_data_cache,
            lc.drive_folder_cache,
            lc.doc_cache,
            lc.calendar_cache,
        ):
            cache.set_ttl(ttl_seconds)

        logger.warning(
            "Cache TTL changed %ds -> %ds (for every client under stdio and "
            "streamable-http; for this connection only under SSE)",
            previous,
            ttl_seconds,
        )
        return {"ttl_seconds": ttl_seconds}

    @tool(annotations=ToolAnnotations(title="Refresh Cache", read_only_hint=True))
    async def refresh_cache(
        spreadsheet_id: NullableRef = None,
        doc_id: NullableRef = None,
        folder_id: NullableRef = None,
        calendar_id: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Invalidate caches, forcing a fresh fetch on next use.

        Args:
            spreadsheet_id: Invalidate sheet structure and data cache for this spreadsheet.
            doc_id: Invalidate doc content cache for this Google Doc file ID.
            folder_id: Invalidate Drive folder listing cache for this folder ID.
            calendar_id: Invalidate calendar metadata cache for this calendar ID.
            If none are provided, invalidates all caches (sheets, data, folders,
            docs, calendars, and the Gmail mailbox's own send-as addresses).

        Returns:
            Confirmation of what was invalidated
        """
        lc = ctx.request_context.lifespan_context

        if any([spreadsheet_id, doc_id, folder_id, calendar_id]):
            invalidated = []
            if spreadsheet_id:
                lc.cache.mark_dirty(spreadsheet_id)
                lc.sheet_data_cache.mark_dirty(spreadsheet_id)
                invalidated.append(f"spreadsheet:{spreadsheet_id}")
            if doc_id:
                lc.doc_cache.mark_dirty(doc_id)
                invalidated.append(f"doc:{doc_id}")
            if folder_id:
                lc.drive_folder_cache.mark_dirty(folder_id)
                invalidated.append(f"folder:{folder_id}")
            if calendar_id:
                lc.calendar_cache.mark_dirty(calendar_id)
                invalidated.append(f"calendar:{calendar_id}")
            return {"invalidated": invalidated}
        else:
            lc.cache.mark_all_dirty()
            lc.sheet_data_cache.mark_all_dirty()
            lc.drive_folder_cache.mark_all_dirty()
            lc.doc_cache.mark_all_dirty()
            lc.calendar_cache.mark_all_dirty()
            lc.gmail_own_addresses = None
            lc.gmail_primary_address = None
            return {"invalidated": "all"}
