"""ASGI guard for the SSE stream a server shutdown cuts off (#868, #917).

On SIGTERM, sse_starlette's ``EventSourceResponse`` sees ``AppStatus.should_exit``
and cancels its own task group. Since sse-starlette 3.7.1 it sends its closing
``http.response.body`` (``more_body=False``) first, so the stream itself ends
cleanly on both transports. mcp's ``sse_app`` endpoint then still returns an
empty ``Response()``, which Starlette sends on the same connection, and uvicorn
rejects that second ``http.response.start``: before 3.7.1 as a start into an
open response (#868), now as a start after the response already completed. A
client disconnect doesn't hit this, because uvicorn turns every send after a
disconnect into a no-op.

``SingleResponseGuard`` drops that late second response, but only once
``AppStatus.should_exit`` is set. Before shutdown every message passes through
untouched, so uvicorn still reports a genuine double response (PR #911 QA
round 1). The guard no longer closes a cut-off stream itself: sse-starlette
3.7.1 sends the missing closing body for the SSE stream and for the
streamable-http ``GET /mcp`` stream that mcp's handler simply returns from
(#917, where uvicorn used to log "ASGI callable returned without completing
response").
"""

import logging

from sse_starlette.sse import AppStatus
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class SingleResponseGuard:
    """During shutdown, drop a second ``http.response.start`` on the same connection."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False
        discarding = False

        async def guarded_send(message: Message) -> None:
            nonlocal started, discarding
            if discarding:
                return
            if message["type"] == "http.response.start":
                if started and AppStatus.should_exit:
                    discarding = True
                    logger.debug(
                        "Dropping a second response on %s during shutdown (#868)",
                        scope.get("path"),
                    )
                    return
                started = True
            await send(message)

        await self.app(scope, receive, guarded_send)
