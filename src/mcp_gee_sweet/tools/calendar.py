"""Calendar API tools.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Calendar API tools. `respond_to_event` (#1207) changes only the signed-in account's own
attendee entry: the one marked `self` whose address is the id of the account's `primary`
calendar (`_get_cached_calendar`, shared with `get_calendar`). `self` marks the entry of
the calendar the event was read from, so on a calendar shared with the account it's the
owner's, which is refused, never answered for them. The write sends that one entry with
`attendeesOmitted: true`, which leaves every other guest's entry alone, even for an
organizer (checked live). It sends the entry whole, changed only in `responseStatus` and
`comment`, since Google drops a field the entry leaves out (`optional`, `comment`;
checked live), and conditionally on the read's etag (`If-Match`), so a stale copy can't
undo a change made since; a 412 re-reads, up to `_RESPOND_ATTEMPTS`. Never patch
`attendees` without `attendeesOmitted`: that replaces the whole guest list.

`create_event`'s `create_meet_link` (#161) sends `conferenceData.createRequest` with a
fresh request ID and `conferenceDataVersion=1`. Never drop the version: at 0, the
default, Google accepts the request and silently discards the conference data (checked
live), so the event is created with no link and no error. Google may answer `pending`
and fill the link in later, so every shape reports the event's `meet_link` (its
`hangoutLink`), and `get_event` can fetch it. A patch sent without the version keeps the
event's existing conference (checked live), so `update_event` never sends one.
"""

import asyncio
import logging
import os
import re
import uuid
import weakref
from datetime import UTC, datetime
from typing import Any

from googleapiclient.errors import HttpError
from mcp.types import ToolAnnotations

from ..auth import INJECTED, ToolContext, execute_in_thread
from ..http_transport import invalidating
from .http_errors import http_error_has_reason
from .pagination import iter_pages
from .params import NullableRef, NullableText
from .response_limits import clamp_max_results, enforce_response_size_cap

logger = logging.getLogger(__name__)

_CANNOT_UNSUBSCRIBE_OWNED_ERROR = (
    "Google does not allow removing a calendar you own from your own calendar list "
    "(reason: cannotUnsubscribeFromOwnedCalendar). Use delete_calendar instead to "
    "permanently delete it."
)

# A calendar's ACL has two rules no one can change, both confirmed live on a
# secondary calendar (2026-10-05, #459). Any acl().delete() or acl().insert()
# touching them, even a no-op re-grant of 'owner', returns a 403:
# - the primary owner's rule (user:<calendar_id>): cannotChangeOwnerAcl
# - the authenticated account's own rule: cannotChangeOwnAcl
# The two owner-rule messages differ by tool on purpose: pointing an insert at
# delete_calendar would invite deleting the calendar to fix a sharing change.
_CANNOT_REMOVE_OWNER_ACL_ERROR = (
    "Google does not allow removing the access rule of a calendar's primary owner "
    "(reason: cannotChangeOwnerAcl). Use delete_calendar instead to permanently "
    "delete a calendar you own."
)
_CANNOT_CHANGE_OWNER_ACL_ERROR = (
    "Google does not allow changing the access level of a calendar's primary owner "
    "(reason: cannotChangeOwnerAcl); that rule always stays 'owner'."
)
_CANNOT_CHANGE_OWN_ACL_ERROR = (
    "Google does not allow changing or removing your own access rule on a calendar "
    "(reason: cannotChangeOwnAcl)."
)

_CALENDAR_ACL_ROLES = ("reader", "writer", "owner", "freeBusyReader")
_CALENDAR_ACL_SCOPE_TYPES = ("default", "user", "group", "domain")

# acl().list() page size (the API's max) and page bound: 100 pages of 250 is
# 25,000 rules, far past any real calendar, so hitting it means the API kept
# returning a nextPageToken rather than a genuinely huge ACL (#615).
_ACL_PAGE_SIZE = 250
_LIST_CALENDAR_ACL_MAX_PAGES = 100

# Caps how many events().list() calls list_all_events runs at once, across every
# concurrent invocation in this process, not just within one call (#626).
# Otherwise the fan-out width is implicitly however many calendars the account is
# subscribed to, with no bound — a Workspace account subscribed to many
# room/resource/shared calendars (tens to 100+) could trigger that many
# simultaneous calls, risking the Calendar API's per-user rate limit. Floored at
# 1: a zero-width semaphore would hang every call.
_LIST_ALL_EVENTS_MAX_CONCURRENCY = max(
    1, int(os.environ.get("LIST_ALL_EVENTS_MAX_CONCURRENCY", "20"))
)

# One semaphore per event loop: an asyncio.Semaphore binds to the loop that first
# waits on it, so a single module-level instance would break under a second loop
# (e.g. one per test). The server itself runs one loop, so in practice this is
# one process-wide semaphore shared by every list_all_events call.
_fan_out_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


# An RFC 3339 date-time, as the freebusy API accepts it (checked live, #1791):
# 'T' and 'Z' in either case, a fraction of any length, and an offset of 'Z' or
# ±hh:mm. A missing offset, a bare date, a space separator and a ±hhmm offset
# are all refused with a 400, so nothing Google takes is refused here.
_RFC3339_DATE_TIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})[Tt](\d{2}:\d{2}:\d{2})(?:\.(\d+))?([Zz]|[+-]\d{2}:\d{2})"
)


class _NotRfc3339Error(ValueError):
    """The text isn't shaped like an RFC 3339 date-time at all."""


def _parse_rfc3339(value: str) -> datetime:
    """Parse an RFC 3339 date-time into an aware datetime.

    Raises _NotRfc3339Error for text not shaped like one, and ValueError, with
    the value in its message, for one shaped right that names no real time (an
    impossible date, hour or offset). A fraction past microseconds is
    truncated, since datetime holds no finer precision.
    """
    m = _RFC3339_DATE_TIME.fullmatch(value)
    if not m:
        raise _NotRfc3339Error(f"not an RFC 3339 date-time: {value!r}")
    date, time, fraction, offset = m.groups()
    fraction = f".{fraction[:6]}" if fraction else ""
    offset = "+00:00" if offset in ("Z", "z") else offset
    try:
        return datetime.fromisoformat(f"{date}T{time}{fraction}{offset}")
    except ValueError as e:
        raise ValueError(f"{e}: {value!r}") from None


def _window_bound_error(name: str, value: str) -> str | None:
    """find_free_slots' message for a bound that doesn't parse, naming the
    parameter, or None when it parses. The format hint goes only with text
    that isn't RFC 3339; an impossible date in the right shape gets its own
    reason, since the caller already used the format."""
    try:
        _parse_rfc3339(value)
    except _NotRfc3339Error as e:
        return (
            f"{name}: {e}. Use RFC 3339 with an offset, e.g. "
            "'2026-06-01T09:00:00Z' or '2026-06-01T09:00:00-07:00'."
        )
    except ValueError as e:
        return f"{name}: {e}"
    return None


def _format_rfc3339(value: datetime, zulu: bool) -> str:
    """Format an aware datetime as RFC 3339, writing a zero offset as 'Z' when
    `zulu` (the reference time the caller gave was written that way)."""
    text = value.isoformat()
    if zulu and text.endswith("+00:00"):
        text = text[: -len("+00:00")] + "Z"
    return text


def _list_all_events_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _fan_out_semaphores.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(_LIST_ALL_EVENTS_MAX_CONCURRENCY)
        _fan_out_semaphores[loop] = semaphore
    return semaphore


def _acl_error(e: Exception, *, removing: bool) -> dict[str, str]:
    """{"error": ...} for a failed add_calendar_acl (removing=False) or
    remove_calendar_acl (removing=True) call, rewriting Google's two
    unchangeable-rule 403s into messages naming the restriction (#459)."""
    if http_error_has_reason(e, 403, "cannotChangeOwnAcl"):
        return {"error": _CANNOT_CHANGE_OWN_ACL_ERROR}
    if http_error_has_reason(e, 403, "cannotChangeOwnerAcl"):
        return {
            "error": _CANNOT_REMOVE_OWNER_ACL_ERROR if removing else _CANNOT_CHANGE_OWNER_ACL_ERROR
        }
    return {"error": str(e)}


def _shape_acl_rule(r: dict[str, Any]) -> dict[str, Any]:
    scope = r.get("scope") or {}
    return {
        "id": r.get("id"),
        "role": r.get("role"),
        "scope_type": scope.get("type"),
        "scope_value": scope.get("value"),
    }


def _shape_calendar_list_entry(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": c["id"],
        "summary": c.get("summary", ""),
        "time_zone": c.get("timeZone"),
        "access_role": c.get("accessRole"),
        "primary": c.get("primary", False),
    }


def _invalidate_calendars(lc) -> None:
    """The invalidation for every write that changes a calendar or its list entry.

    It marks every calendar entry, not just the written ID: `get_calendar` caches
    under the caller's own spelling, so `primary` and the primary calendar's address
    are two entries for one calendar, and a write may name only one of them (some
    responses don't name the calendar at all). The entries are small and calendar
    writes are rare. Event writes don't call this: the cache holds no event data."""
    lc.calendar_cache.mark_all_dirty()


async def _get_cached_calendar_list(lc) -> list[dict[str, Any]]:
    """Cache-first calendarList().list(), shaped for callers.

    Shared by list_calendars and list_all_events. Propagates any fetch error to
    the caller rather than catching it, matching list_calendars' own prior
    (uncaught) behavior.
    """
    cache = lc.calendar_cache
    cached = cache.get_list()
    if cached is not None:
        return cached

    # Taken after the lookup and before the fetch, so a write's invalidation landing
    # mid-fetch isn't overwritten by the older list (#1032, #1265).
    epoch = cache.snapshot_epoch()
    result = await execute_in_thread(
        lc.calendar_service.calendarList().list().execute,
        lc.calendar_service,
    )
    calendars = [_shape_calendar_list_entry(c) for c in result.get("items", [])]
    cache.store_list(calendars, epoch=epoch)
    return calendars


async def _get_cached_calendar(lc, calendar_id: str) -> dict[str, Any]:
    """Cache-first calendarList().get(), shaped for callers.

    Shared by get_calendar and respond_to_event, which reads the signed-in
    account's own address as the id of `primary`. Propagates any fetch error
    to the caller."""
    cache = lc.calendar_cache
    cached = cache.get(calendar_id)
    if cached is not None:
        return cached

    epoch = cache.snapshot_epoch()
    c = await execute_in_thread(
        lc.calendar_service.calendarList().get(calendarId=calendar_id).execute,
        lc.calendar_service,
    )
    result = {
        "id": c["id"],
        "summary": c.get("summary", ""),
        "description": c.get("description"),
        "time_zone": c.get("timeZone"),
        "access_role": c.get("accessRole"),
        "primary": c.get("primary", False),
    }
    cache.store(calendar_id, result, epoch=epoch)
    return result


# respond_to_event's answers and send_updates values, as the API spells them.
_EVENT_RESPONSES = ("accepted", "declined", "tentative")
_SEND_UPDATES = ("all", "externalOnly", "none")

# How many times respond_to_event re-reads the event after a 412: the event
# changed between its read and its write, so the write carried a stale copy of
# the attendee entry and was refused.
_RESPOND_ATTEMPTS = 3


def _not_attendee_error(event: dict[str, Any], calendar_id: str) -> str:
    """respond_to_event's message for an event with no attendee entry for the
    calendar it was read from. An organizer with no entry of their own gets
    their own message, since they sent the invitation rather than received it."""
    if (event.get("organizer") or {}).get("self"):
        return (
            f"You organize this event on calendar '{calendar_id}' but aren't on its "
            "guest list, so there's no invitation to answer. Nothing was changed."
        )
    return (
        f"You aren't a guest of this event on calendar '{calendar_id}', so there's no "
        "invitation to answer. respond_to_event doesn't add you as a guest. "
        "Nothing was changed."
    )


def _summary_by_id(calendars: list[dict[str, Any]]) -> dict[str, str]:
    """Map calendar id to summary for a shaped calendar list (from
    _get_cached_calendar_list). Shared by find_free_slots and list_all_events so
    both report the same calendar_summary: a calendar whose summary is "" keeps
    "", and only a calendar missing from the list falls back to its id, at the
    caller's .get(cid, cid) (#726)."""
    return {c["id"]: c.get("summary", "") for c in calendars}


def _event_time(e: dict[str, Any], key: str) -> str | None:
    """An event's start or end as dateTime (timed) or date (all-day). `or {}`
    rather than a .get() default, so an explicit null doesn't crash (#627)."""
    t = e.get(key) or {}
    return t.get("dateTime") or t.get("date")


def _shape_event(e: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """Shape a raw Calendar API event resource. Shared by list_events,
    list_all_events, and get_event; `extra` carries fields only some callers
    need (e.g. calendar_id/calendar_summary, created/updated). An `extra` key
    that collides with a shaped field raises ValueError instead of silently
    overwriting it (#627)."""
    shaped = {
        "id": e["id"],
        "summary": e.get("summary", ""),
        "start": _event_time(e, "start"),
        "end": _event_time(e, "end"),
        "location": e.get("location"),
        "description": e.get("description"),
        "organizer": (e.get("organizer") or {}).get("email"),
        "attendees": [
            {"email": a.get("email"), "response": a.get("responseStatus")}
            for a in e.get("attendees") or []
        ],
        "recurrence": e.get("recurrence"),
        "html_link": e.get("htmlLink"),
        "meet_link": e.get("hangoutLink"),
        "status": e.get("status"),
    }
    if collisions := shaped.keys() & extra.keys():
        raise ValueError(
            f"_shape_event: extra keys collide with shaped fields: {sorted(collisions)}"
        )
    shaped.update(extra)
    return shaped


def _shape_written_event(e: dict[str, Any]) -> dict[str, Any]:
    """The shorter shape create_event and update_event return for the event the
    API just wrote, shared so a shape fix lands in both (#890 QA round 1)."""
    return {
        "id": e["id"],
        "summary": e.get("summary", ""),
        "start": _event_time(e, "start"),
        "end": _event_time(e, "end"),
        "recurrence": e.get("recurrence"),
        "html_link": e.get("htmlLink"),
        "meet_link": e.get("hangoutLink"),
        "status": e.get("status"),
    }


def _meet_create_request() -> dict[str, Any]:
    """The conferenceData that asks Google to create a Meet link for a new event.
    The request ID is fresh per call: Google treats a repeated one as the same
    request, so reusing it could hand one event's conference to another."""
    return {
        "createRequest": {
            "requestId": uuid.uuid4().hex,
            "conferenceSolutionKey": {"type": "hangoutsMeet"},
        }
    }


def _event_time_patch(value: str, timezone: str | None) -> dict[str, str | None]:
    """An event start or end for events.patch: a 'YYYY-MM-DD' value is all-day, any
    other a date-time. The other form's field is sent as null, since a patch merges
    into the stored object, and a timed event patched with only a date (or the
    reverse) keeps both and is refused with "Invalid start time." (PR #1774 QA
    round 1)."""
    if len(value) == 10:
        obj: dict[str, str | None] = {"date": value, "dateTime": None}
    else:
        obj = {"dateTime": value, "date": None}
    if timezone:
        obj["timeZone"] = timezone
    return obj


def register(tool):
    @tool(annotations=ToolAnnotations(title="List Calendars", read_only_hint=True), default=True)
    async def list_calendars(ctx: ToolContext = INJECTED) -> list[dict[str, Any]]:
        """
        List all calendars accessible to the authenticated user.

        Returns:
            List of calendars with id, summary, time_zone, access_role, and primary flag.
            Results are cached; call refresh_cache(calendar_id=...) to invalidate
            (if it isn't listed, through run_read_tool where available).
        """
        lc = ctx.request_context.lifespan_context
        return await _get_cached_calendar_list(lc)

    @tool(annotations=ToolAnnotations(title="Get Calendar", read_only_hint=True))
    async def get_calendar(calendar_id: str, ctx: ToolContext = INJECTED) -> dict[str, Any]:
        """
        Fetch metadata for a single calendar.

        Args:
            calendar_id: The calendar ID, or 'primary' for the user's primary calendar.

        Returns:
            Calendar metadata: id, summary, description, time_zone, access_role, primary.
        """
        lc = ctx.request_context.lifespan_context
        try:
            return await _get_cached_calendar(lc, calendar_id)
        except Exception as e:
            return {"error": str(e)}

    @tool(annotations=ToolAnnotations(title="Create Calendar", destructive_hint=True))
    async def create_calendar(
        summary: str,
        description: NullableText = None,
        timezone: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Create a new secondary calendar owned by the authenticated user.

        Args:
            summary: Calendar title.
            description: Optional calendar description.
            timezone: IANA timezone name (e.g. 'America/Los_Angeles'). Defaults to
                      the account's timezone if omitted.

        Returns:
            Created calendar: id, summary, description, time_zone.
        """
        lc = ctx.request_context.lifespan_context

        body: dict[str, Any] = {"summary": summary}
        if description:
            body["description"] = description
        if timezone:
            body["timeZone"] = timezone

        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                c = await execute_in_thread(
                    lc.calendar_service.calendars().insert(body=body).execute,
                    lc.calendar_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("Created calendar %s", c["id"])
        return {
            "id": c["id"],
            "summary": c.get("summary", ""),
            "description": c.get("description"),
            "time_zone": c.get("timeZone"),
        }

    @tool(annotations=ToolAnnotations(title="Update Calendar", destructive_hint=True))
    async def update_calendar(
        calendar_id: str,
        summary: NullableText = None,
        description: NullableText = None,
        timezone: NullableRef = None,
        color_id: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Update fields on an existing calendar using patch semantics. Only the
        fields you provide are changed; omitted fields are left as-is.

        Note: color_id is set via the authenticated user's calendar list entry
        (calendarList().patch()), not the calendar resource itself — it is a
        per-user setting, not a property of the calendar shared with others.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            summary: New calendar title.
            description: New calendar description. Pass "" to clear it; omit it
                         to leave it unchanged.
            timezone: New IANA timezone name (e.g. 'America/Los_Angeles').
            color_id: New color ID from the palette returned by the Calendar API's
                      colors().get() endpoint (predefined IDs, typically '1'-'24').

        Returns:
            Updated calendar: id, summary, description, time_zone, color_id.
        """
        lc = ctx.request_context.lifespan_context

        patch: dict[str, Any] = {}
        if summary is not None:
            patch["summary"] = summary
        if description is not None:
            patch["description"] = description
        if timezone is not None:
            patch["timeZone"] = timezone

        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                if patch:
                    c = await execute_in_thread(
                        lc.calendar_service.calendars()
                        .patch(calendarId=calendar_id, body=patch)
                        .execute,
                        lc.calendar_service,
                    )
                else:
                    c = await execute_in_thread(
                        lc.calendar_service.calendars().get(calendarId=calendar_id).execute,
                        lc.calendar_service,
                    )

                result_color_id = None
                if color_id is not None:
                    list_entry = await execute_in_thread(
                        lc.calendar_service.calendarList()
                        .patch(calendarId=calendar_id, body={"colorId": color_id})
                        .execute,
                        lc.calendar_service,
                    )
                    result_color_id = list_entry.get("colorId")
        except Exception as e:
            return {"error": str(e)}

        logger.debug("Updated calendar %s", calendar_id)
        return {
            "id": c.get("id", calendar_id),
            "summary": c.get("summary", ""),
            "description": c.get("description"),
            "time_zone": c.get("timeZone"),
            "color_id": result_color_id,
        }

    @tool(annotations=ToolAnnotations(title="Delete Calendar", destructive_hint=True))
    async def delete_calendar(calendar_id: str, ctx: ToolContext = INJECTED) -> dict[str, Any]:
        """
        Permanently delete a calendar. For calendars you own, this deletes the
        calendar entirely for all users it is shared with — use with caution.
        To only stop seeing a calendar in your own list, use
        remove_calendar_from_list instead.

        Args:
            calendar_id: The calendar ID to delete.

        Returns:
            Confirmation with calendar_id and action 'deleted'.
        """
        lc = ctx.request_context.lifespan_context
        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                await execute_in_thread(
                    lc.calendar_service.calendars().delete(calendarId=calendar_id).execute,
                    lc.calendar_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("Deleted calendar %s", calendar_id)
        return {"calendar_id": calendar_id, "action": "deleted"}

    @tool(annotations=ToolAnnotations(title="Add Calendar To List", destructive_hint=True))
    async def add_calendar_to_list(
        calendar_id: str,
        color_id: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Subscribe the authenticated user (or service account) to a calendar,
        adding it to their calendar list so it appears in list_calendars.

        This does not create or share a calendar — it only adds an existing,
        already-accessible calendar to your own list. For service accounts,
        this is the required step before a calendar shared with the service
        account's email will show up in list_calendars.

        Args:
            calendar_id: The calendar ID to subscribe to (e.g. the owner's email
                         for a personal calendar, or a `...@group.calendar.google.com` ID).
            color_id: Optional color ID from the palette returned by the Calendar
                      API's colors().get() endpoint (predefined IDs, typically '1'-'24').

        Returns:
            The new calendar list entry: id, summary, time_zone, access_role,
            primary, color_id.
        """
        lc = ctx.request_context.lifespan_context

        body: dict[str, Any] = {"id": calendar_id}
        if color_id is not None:
            body["colorId"] = color_id

        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                c = await execute_in_thread(
                    lc.calendar_service.calendarList().insert(body=body).execute,
                    lc.calendar_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("Added calendar %s to calendar list", c["id"])
        return {
            "id": c["id"],
            "summary": c.get("summary", ""),
            "time_zone": c.get("timeZone"),
            "access_role": c.get("accessRole"),
            "primary": c.get("primary", False),
            "color_id": c.get("colorId"),
        }

    @tool(annotations=ToolAnnotations(title="Remove Calendar From List", destructive_hint=True))
    async def remove_calendar_from_list(
        calendar_id: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Unsubscribe from a calendar, removing it from the authenticated user's
        calendar list. The calendar itself is not deleted and is unaffected for
        any other user it's shared with — use delete_calendar to permanently
        delete a calendar you own.

        Args:
            calendar_id: The calendar ID to remove from the list.

        Returns:
            Confirmation with calendar_id and action 'removed_from_list'.
        """
        lc = ctx.request_context.lifespan_context
        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                await execute_in_thread(
                    lc.calendar_service.calendarList().delete(calendarId=calendar_id).execute,
                    lc.calendar_service,
                )
        except Exception as e:
            if http_error_has_reason(e, 403, "cannotUnsubscribeFromOwnedCalendar"):
                return {"error": _CANNOT_UNSUBSCRIBE_OWNED_ERROR}
            return {"error": str(e)}

        logger.debug("Removed calendar %s from calendar list", calendar_id)
        return {"calendar_id": calendar_id, "action": "removed_from_list"}

    @tool(annotations=ToolAnnotations(title="List Calendar ACL", read_only_hint=True))
    async def list_calendar_acl(
        calendar_id: str, ctx: ToolContext = INJECTED
    ) -> list[dict[str, Any]]:
        """
        List the access control rules (sharing entries) on a calendar. Every
        page is fetched (250 rules each), up to a 100-page safety bound.

        Args:
            calendar_id: The calendar ID, or 'primary'.

        Returns:
            List of ACL rules, each with id, role, scope_type, and scope_value.
            If the first page fails, returns [{"error": ...}]. If a later page
            fails (or the page bound is hit), returns the rules already fetched
            followed by one final {"error": ..., "partial": True} entry, so a
            truncated list is never mistaken for a complete one.
            Raises ValueError if the response exceeds the safety cap (set by the server's
            MAX_TOOL_RESPONSE_CHARS).
        """
        lc = ctx.request_context.lifespan_context
        rules: list[dict[str, Any]] = []
        pages_read = 0
        try:
            async for page in iter_pages(
                lambda token: lc.calendar_service.acl().list(
                    calendarId=calendar_id, maxResults=_ACL_PAGE_SIZE, pageToken=token
                ),
                lc.calendar_service,
                max_pages=_LIST_CALENDAR_ACL_MAX_PAGES,
            ):
                rules.extend(_shape_acl_rule(r) for r in page.get("items", []))
                pages_read += 1
        except Exception as e:
            if not pages_read:
                return [{"error": str(e)}]
            rules.append(
                {
                    "error": f"Listing stopped after {pages_read} page(s), so the "
                    f"{len(rules)} rule(s) above are incomplete: {e!s}",
                    "partial": True,
                }
            )
        enforce_response_size_cap(rules, tool_name="list_calendar_acl", local_path_available=False)
        return rules

    @tool(annotations=ToolAnnotations(title="Add Calendar ACL", destructive_hint=True))
    async def add_calendar_acl(
        calendar_id: str,
        role: str,
        scope_type: str = "user",
        scope_value: NullableRef = None,
        send_notifications: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Grant access to a calendar by adding an access control rule.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            role: Access role to grant. One of: 'reader', 'writer', 'owner', 'freeBusyReader'.
            scope_type: Who the rule applies to. One of: 'user', 'group', 'domain', 'default'
                        ('default' grants public access to all users and must not have a
                        scope_value).
            scope_value: Email address (for 'user'/'group') or domain name (for 'domain').
                         Required unless scope_type is 'default', in which case it must be
                         omitted.
            send_notifications: Whether to send a notification email to the grantee.
                                 Defaults to True.

        Returns:
            Created ACL rule: id, role, scope_type, scope_value. Google rejects any
            change to the calendar's primary-owner rule or to the authenticated
            account's own rule; that returns an {"error": ...} naming which one.
        """
        lc = ctx.request_context.lifespan_context

        if role not in _CALENDAR_ACL_ROLES:
            return {
                "error": f"Invalid role '{role}'. Must be one of: {', '.join(_CALENDAR_ACL_ROLES)}"
            }
        if scope_type not in _CALENDAR_ACL_SCOPE_TYPES:
            return {
                "error": f"Invalid scope_type '{scope_type}'. "
                f"Must be one of: {', '.join(_CALENDAR_ACL_SCOPE_TYPES)}"
            }
        if scope_type != "default" and not scope_value:
            return {"error": f"scope_value is required when scope_type is '{scope_type}'."}
        if scope_type == "default" and scope_value:
            return {"error": "scope_value must not be set when scope_type is 'default'."}

        scope: dict[str, str] = {"type": scope_type}
        if scope_value:
            scope["value"] = scope_value

        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                r = await execute_in_thread(
                    lc.calendar_service.acl()
                    .insert(
                        calendarId=calendar_id,
                        body={"role": role, "scope": scope},
                        sendNotifications=send_notifications,
                    )
                    .execute,
                    lc.calendar_service,
                )
        except Exception as e:
            return _acl_error(e, removing=False)

        logger.debug("Added ACL rule %s to calendar %s", r.get("id"), calendar_id)
        return _shape_acl_rule(r)

    @tool(annotations=ToolAnnotations(title="Remove Calendar ACL", destructive_hint=True))
    async def remove_calendar_acl(
        calendar_id: str, rule_id: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Revoke an access control rule from a calendar.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            rule_id: The ACL rule ID to remove (from list_calendar_acl).

        Returns:
            Confirmation with calendar_id, rule_id, and action 'removed'. The
            calendar's primary-owner rule and the authenticated account's own
            rule can't be removed; that returns an {"error": ...} naming which one.
        """
        lc = ctx.request_context.lifespan_context
        try:
            with invalidating(lambda: _invalidate_calendars(lc)):
                await execute_in_thread(
                    lc.calendar_service.acl()
                    .delete(calendarId=calendar_id, ruleId=rule_id)
                    .execute,
                    lc.calendar_service,
                )
        except Exception as e:
            return _acl_error(e, removing=True)

        logger.debug("Removed ACL rule %s from calendar %s", rule_id, calendar_id)
        return {"calendar_id": calendar_id, "rule_id": rule_id, "action": "removed"}

    @tool(annotations=ToolAnnotations(title="List Events", read_only_hint=True), default=True)
    async def list_events(
        calendar_id: str,
        time_min: NullableRef = None,
        time_max: NullableRef = None,
        query: NullableText = None,
        max_results: int = 50,
        expand_recurring: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]]:
        """
        List events in a calendar.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            time_min: Only events that end after this time, RFC 3339 format,
                      e.g. '2026-01-01T00:00:00Z', so an event already under way
                      is included. Defaults to the current UTC time.
            time_max: Only events that start before this time, RFC 3339 format.
            query: Free-text search terms to find events matching summary, description,
                   location, attendee names/emails.
            max_results: Maximum number of events to return (default 50, max 2500).
            expand_recurring: When True (default), recurring events are expanded into
                              individual instances. When False, each recurring series is
                              returned as a single master event — useful for retrieving
                              the master event ID needed to update all instances at once.

        Returns:
            List of events with id, summary, start, end, location, description,
            organizer, attendees, recurrence, html_link, meet_link (the Google
            Meet URL, or None), and status.
            Raises ValueError if the response exceeds the safety cap (set by the server's
            MAX_TOOL_RESPONSE_CHARS) — narrow the time window or lower max_results.
        """
        lc = ctx.request_context.lifespan_context
        max_results = clamp_max_results(max_results, 2500)

        kwargs: dict[str, Any] = {
            "calendarId": calendar_id,
            "maxResults": max_results,
            "singleEvents": expand_recurring,
        }
        if expand_recurring:
            kwargs["orderBy"] = "startTime"
        kwargs["timeMin"] = time_min or datetime.now(UTC).isoformat()
        if time_max:
            kwargs["timeMax"] = time_max
        if query:
            kwargs["q"] = query

        try:
            result = await execute_in_thread(
                lc.calendar_service.events().list(**kwargs).execute,
                lc.calendar_service,
            )
        except Exception as e:
            return [{"error": str(e)}]

        events = [_shape_event(e) for e in result.get("items", [])]
        # No local_path offramp on this tool, so the error can't offer one; the
        # hint names this tool's own shrink knobs instead, in the #1430/#1465
        # complete-sentence form list_all_events' hint already uses.
        enforce_response_size_cap(
            events,
            tool_name="list_events",
            hint="Narrow the time window or lower max_results. ",
            local_path_available=False,
        )
        return events

    @tool(annotations=ToolAnnotations(title="Get Event", read_only_hint=True))
    async def get_event(
        calendar_id: str, event_id: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Fetch a single event by calendar ID and event ID.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            event_id: The event ID.

        Returns:
            Full event details: id, summary, start, end, location, description,
            organizer, attendees, recurrence, html_link, meet_link (the Google
            Meet URL, or None), status, created, updated.
        """
        lc = ctx.request_context.lifespan_context
        try:
            e = await execute_in_thread(
                lc.calendar_service.events().get(calendarId=calendar_id, eventId=event_id).execute,
                lc.calendar_service,
            )
        except Exception as ex:
            return {"error": str(ex)}

        return _shape_event(e, created=e.get("created"), updated=e.get("updated"))

    @tool(annotations=ToolAnnotations(title="Create Event", destructive_hint=True), default=True)
    async def create_event(
        calendar_id: str,
        summary: str,
        start: str,
        end: str,
        description: NullableText = None,
        location: NullableText = None,
        attendees: list[str] | None = None,
        timezone: NullableRef = None,
        recurrence: list[str] | None = None,
        create_meet_link: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Create a new event in a calendar.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            summary: Event title.
            start: Start datetime in RFC 3339 format, e.g. '2026-06-01T10:00:00-07:00'.
                   Use 'YYYY-MM-DD' for all-day events.
            end: End datetime in RFC 3339 format. Use 'YYYY-MM-DD' for all-day events.
            description: Optional event description.
            location: Optional location string.
            attendees: Optional list of attendee email addresses.
            timezone: IANA timezone name (e.g. 'America/Los_Angeles'). Required when
                      start/end are date-only (all-day events) or when recurrence is
                      set with datetime start/end.
            recurrence: RFC 5545 recurrence rules, e.g.
                        ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR"] for Mon/Wed/Fri weekly,
                        ["RRULE:FREQ=DAILY;COUNT=5"] for 5 occurrences,
                        ["RRULE:FREQ=MONTHLY;UNTIL=20261231T000000Z"] until a date.
                        EXDATE and RDATE lines are also accepted in the array.
            create_meet_link: When True, Google creates a Google Meet link for the
                              event. Requires a calendar that allows Google Meet
                              conferences; on one that doesn't, the call fails
                              and no event is created.

        Returns:
            Created event: id, summary, start, end, recurrence, html_link,
            meet_link, status. meet_link is the event's Google Meet URL, or None
            when it has none. With create_meet_link, the result also has
            meet_link_status: 'success' once the link exists, or 'pending' while
            Google is still creating it (call get_event later to read meet_link;
            if it isn't listed, through run_read_tool where available),
            or 'failure' if Google couldn't create it (the event is created
            without one).
        """
        lc = ctx.request_context.lifespan_context

        is_all_day = len(start) == 10  # 'YYYY-MM-DD'
        if is_all_day:
            start_obj: dict[str, str] = {"date": start}
            end_obj: dict[str, str] = {"date": end}
            if timezone:
                start_obj["timeZone"] = timezone
                end_obj["timeZone"] = timezone
        else:
            start_obj = {"dateTime": start}
            end_obj = {"dateTime": end}
            if timezone:
                start_obj["timeZone"] = timezone
                end_obj["timeZone"] = timezone

        body: dict[str, Any] = {"summary": summary, "start": start_obj, "end": end_obj}
        if description:
            body["description"] = description
        if location:
            body["location"] = location
        if attendees:
            body["attendees"] = [{"email": email} for email in attendees]
        if recurrence:
            body["recurrence"] = recurrence
        insert_kwargs: dict[str, Any] = {}
        if create_meet_link:
            body["conferenceData"] = _meet_create_request()
            # Without it Google drops conferenceData silently (module docstring).
            insert_kwargs["conferenceDataVersion"] = 1

        # No cache invalidation: calendar_cache holds no event data (#1265).
        try:
            e = await execute_in_thread(
                lc.calendar_service.events()
                .insert(calendarId=calendar_id, body=body, **insert_kwargs)
                .execute,
                lc.calendar_service,
            )
        except Exception as ex:
            return {"error": str(ex)}

        logger.debug("Created event %s in calendar %s", e["id"], calendar_id)
        shaped = _shape_written_event(e)
        if create_meet_link:
            create_request = (e.get("conferenceData") or {}).get("createRequest") or {}
            shaped["meet_link_status"] = (create_request.get("status") or {}).get("statusCode")
        return shaped

    @tool(annotations=ToolAnnotations(title="Update Event", destructive_hint=True), default=True)
    async def update_event(
        calendar_id: str,
        event_id: str,
        summary: NullableText = None,
        start: NullableRef = None,
        end: NullableRef = None,
        description: NullableText = None,
        location: NullableText = None,
        attendees: list[str] | None = None,
        timezone: NullableRef = None,
        recurrence: list[str] | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Update fields on an existing event using a partial update (patch semantics).
        Only the fields you provide are changed; omitted fields are left as-is.

        **Recurring event scope** — the Calendar API controls which instances are
        updated based on which event ID you pass:
        - This event only: pass the instance event ID (e.g. "base_id_20260601T100000Z").
          The API creates an exception override for that occurrence.
        - All events in the series: pass the master (recurring) event ID. Use
          list_events(expand_recurring=False) to retrieve master event IDs.
        - This and following: not directly supported by the API. As a workaround, update
          the master event's RRULE to add an UNTIL date before the target instance, then
          create a new event starting from that date.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            event_id: The event ID to update (instance ID for single-occurrence changes,
                      master ID for all-occurrence changes).
            summary: New event title.
            start: New start datetime (RFC 3339) or date ('YYYY-MM-DD').
            end: New end datetime (RFC 3339) or date ('YYYY-MM-DD'). To switch an
                 event between timed and all-day, pass both start and end in the
                 new form.
            description: New description. Pass "" to clear it; omit it to leave
                         it unchanged.
            location: New location. Pass "" to clear it; omit it to leave it
                      unchanged.
            attendees: Replacement attendee list (full replacement, not append).
            timezone: IANA timezone set on the start and end passed in this call
                      (ignored when neither is passed). It's how a start or end
                      written without an offset is read; an offset in the value
                      wins.
            recurrence: RFC 5545 recurrence rules to replace the event's RRULE, e.g.
                        ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR"]. Pass an empty list ([])
                        to remove recurrence and make the event a one-time occurrence.

        Returns:
            Updated event: id, summary, start, end, recurrence, html_link,
            meet_link, status. An event's Google Meet link is kept.
        """
        lc = ctx.request_context.lifespan_context
        patch: dict[str, Any] = {}

        if summary is not None:
            patch["summary"] = summary
        if description is not None:
            patch["description"] = description
        if location is not None:
            patch["location"] = location
        if attendees is not None:
            patch["attendees"] = [{"email": email} for email in attendees]
        if recurrence is not None:
            patch["recurrence"] = recurrence

        if start is not None:
            patch["start"] = _event_time_patch(start, timezone)
        if end is not None:
            patch["end"] = _event_time_patch(end, timezone)

        # No cache invalidation: calendar_cache holds no event data (#1265).
        try:
            e = await execute_in_thread(
                lc.calendar_service.events()
                .patch(calendarId=calendar_id, eventId=event_id, body=patch)
                .execute,
                lc.calendar_service,
            )
        except Exception as ex:
            return {"error": str(ex)}

        logger.debug("Updated event %s in calendar %s", event_id, calendar_id)
        return _shape_written_event(e)

    @tool(annotations=ToolAnnotations(title="Delete Event", destructive_hint=True), default=True)
    async def delete_event(
        calendar_id: str, event_id: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Delete or cancel an event.

        Args:
            calendar_id: The calendar ID, or 'primary'.
            event_id: The event ID to delete.

        Returns:
            Confirmation with calendar_id, event_id, and action 'deleted'.
        """
        lc = ctx.request_context.lifespan_context
        # No cache invalidation: calendar_cache holds no event data (#1265).
        try:
            await execute_in_thread(
                lc.calendar_service.events()
                .delete(calendarId=calendar_id, eventId=event_id)
                .execute,
                lc.calendar_service,
            )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("Deleted event %s from calendar %s", event_id, calendar_id)
        return {"calendar_id": calendar_id, "event_id": event_id, "action": "deleted"}

    @tool(
        annotations=ToolAnnotations(
            title="Respond To Event", destructive_hint=False, idempotent_hint=True
        )
    )
    async def respond_to_event(
        calendar_id: str,
        event_id: str,
        response: str,
        comment: NullableText = None,
        send_updates: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Answer an invitation: accept, decline or mark tentative. Only the signed-in
        account's own guest entry changes; every other guest's entry and response
        is left exactly as it was.

        **Recurring events** — pass an instance event ID (e.g.
        "base_id_20260601T100000Z", from list_events) to answer that one
        occurrence, or the recurring event's own ID (from
        list_events(expand_recurring=False)) to answer the whole series.
        Answering the series also replaces an answer given to one occurrence.

        Args:
            calendar_id: The calendar the invitation is on, usually 'primary'. It
                         must be the signed-in account's own: an event read from
                         someone else's calendar can't be answered for them.
            event_id: The event ID (an instance ID for one occurrence of a
                      recurring event, the recurring event's ID for the series).
            response: 'accepted', 'declined' or 'tentative'.
            comment: Optional note sent with the answer. Pass "" to clear a
                     note given before; omit it to keep it.
            send_updates: Who Google emails about the answer: 'all',
                          'externalOnly' or 'none'. Omit it for Google's own
                          default.

        Returns:
            calendar_id, event_id, summary, start, end, attendee_email (the guest
            entry answered), response, comment, html_link. An event the signed-in
            account isn't a guest of returns {"error": ...} and changes nothing;
            the account is never added as a guest.
        """
        lc = ctx.request_context.lifespan_context

        if response not in _EVENT_RESPONSES:
            return {
                "error": f"Invalid response '{response}'. "
                f"Must be one of: {', '.join(_EVENT_RESPONSES)}"
            }
        if send_updates is not None and send_updates not in _SEND_UPDATES:
            return {
                "error": f"Invalid send_updates '{send_updates}'. "
                f"Must be one of: {', '.join(_SEND_UPDATES)}"
            }

        try:
            own_address = (await _get_cached_calendar(lc, "primary"))["id"]
        except Exception as e:
            return {
                "error": "Couldn't read the signed-in account's own address "
                f"(its 'primary' calendar), so nothing was answered: {e!s}"
            }

        patch_kwargs: dict[str, Any] = {"calendarId": calendar_id, "eventId": event_id}
        if send_updates is not None:
            patch_kwargs["sendUpdates"] = send_updates

        # No cache invalidation: calendar_cache holds no event data (#1265).
        for _ in range(_RESPOND_ATTEMPTS):
            try:
                event = await execute_in_thread(
                    lc.calendar_service.events()
                    .get(calendarId=calendar_id, eventId=event_id)
                    .execute,
                    lc.calendar_service,
                )
            except Exception as e:
                return {"error": str(e)}

            own = next((a for a in event.get("attendees") or [] if a.get("self")), None)
            if own is None:
                return {"error": _not_attendee_error(event, calendar_id)}
            if (own.get("email") or "").lower() != own_address.lower():
                return {
                    "error": f"On calendar '{calendar_id}' this event's invitation is "
                    f"addressed to {own.get('email')}, not to the signed-in account "
                    f"({own_address}). respond_to_event only answers as the signed-in "
                    "account. Nothing was changed."
                }

            # The whole entry goes back, changed only in the answer: Google drops
            # any field of the entry the write leaves out (checked live). With
            # attendeesOmitted, the other guests' entries aren't part of the write.
            entry = dict(own)
            entry["responseStatus"] = response
            if comment is not None:
                entry["comment"] = comment
            request = lc.calendar_service.events().patch(
                **patch_kwargs, body={"attendeesOmitted": True, "attendees": [entry]}
            )
            # The entry is a copy of what was just read, so the write must land on
            # that same version of the event, or it would undo a change made since.
            if etag := event.get("etag"):
                request.headers["If-Match"] = etag
            try:
                updated = await execute_in_thread(request.execute, lc.calendar_service)
            except HttpError as e:
                if e.resp.status == 412:
                    continue
                return {"error": str(e)}
            except Exception as e:
                return {"error": str(e)}
            break
        else:
            return {
                "error": f"The event kept changing while it was being answered "
                f"({_RESPOND_ATTEMPTS} attempts), so nothing was changed. Try again."
            }

        answered = next((a for a in updated.get("attendees") or [] if a.get("self")), {})
        if answered.get("responseStatus") != response:
            return {
                "error": f"Google accepted the write but the response reads "
                f"'{answered.get('responseStatus')}', not '{response}'.",
                "response": answered.get("responseStatus"),
            }

        logger.debug("Answered event %s in calendar %s: %s", event_id, calendar_id, response)
        return {
            "calendar_id": calendar_id,
            "event_id": updated.get("id", event_id),
            "summary": updated.get("summary", ""),
            "start": _event_time(updated, "start"),
            "end": _event_time(updated, "end"),
            "attendee_email": answered.get("email"),
            "response": answered.get("responseStatus"),
            "comment": answered.get("comment"),
            "html_link": updated.get("htmlLink"),
        }

    @tool(annotations=ToolAnnotations(title="Find Free Slots", read_only_hint=True), default=True)
    async def find_free_slots(
        calendar_ids: list[str],
        time_min: str,
        time_max: str,
        timezone: str = "UTC",
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Query busy times for a list of calendars and return free slots within the window.

        Args:
            calendar_ids: List of calendar IDs to check (use 'primary' for the user's
                          primary calendar).
            time_min: Start of the window to check, RFC 3339 format with an
                      offset, e.g. '2026-06-01T09:00:00Z' or
                      '2026-06-01T09:00:00-07:00'.
            time_max: End of the window to check, RFC 3339 format with an offset.
            timezone: IANA timezone name for the query (default 'UTC'). Google
                      writes the busy periods in this zone.

        Returns:
            busy: dict mapping each calendar_id to its list of busy periods
                  ({start, end} each in RFC 3339). A calendar the freebusy API
                  couldn't read (bad id, no access, etc.) maps instead to a
                  single-element list holding {calendar_id, calendar_summary,
                  error} — the same per-calendar error shape list_all_events uses,
                  rather than aborting the whole query. calendar_summary falls
                  back to the id when the calendar isn't in the user's list.
            free_slots: list of free periods ({start, end}) across all calendars,
                        computed as the complement of the union of all busy times.
                        Every slot is written in time_min's offset, whatever
                        offsets the bounds and busy periods were given in.
        """
        lc = ctx.request_context.lifespan_context

        # Times are compared as instants, never as text: text order matches time
        # order only when every timestamp has the same offset, and Google writes
        # busy periods in `timezone`, not the bounds' offset (#1791).
        for name, value in (("time_min", time_min), ("time_max", time_max)):
            if error := _window_bound_error(name, value):
                return {"error": error}
        window_start = _parse_rfc3339(time_min)
        window_end = _parse_rfc3339(time_max)

        body: dict[str, Any] = {
            "timeMin": time_min,
            "timeMax": time_max,
            "timeZone": timezone,
            "items": [{"id": cid} for cid in calendar_ids],
        }

        try:
            result = await execute_in_thread(
                lc.calendar_service.freebusy().query(body=body).execute,
                lc.calendar_service,
            )
        except Exception as e:
            return {"error": str(e)}

        calendars_busy = result.get("calendars", {})
        busy: dict[str, list[dict[str, str]]] = {}

        # Only pay for calendar summaries when at least one calendar errored — the
        # common (all-readable) path stays a single freebusy API call. Best-effort:
        # a failure here must never turn a working find_free_slots into a failing
        # one, so it degrades to no summaries (calendar_summary falls back to the
        # id, exactly as list_all_events does for a not-in-list calendar). #691.
        summary_by_id: dict[str, str] = {}
        if any(calendars_busy.get(cid, {}).get("errors") for cid in calendar_ids):
            try:
                summary_by_id = _summary_by_id(await _get_cached_calendar_list(lc))
            except Exception:
                summary_by_id = {}

        for cid in calendar_ids:
            cal_data = calendars_busy.get(cid, {})
            errors = cal_data.get("errors")
            if errors:
                detail = "; ".join(
                    err.get("reason", "unknown")
                    + (f" ({err['domain']})" if err.get("domain") else "")
                    for err in errors
                )
                busy[cid] = [
                    {
                        "calendar_id": cid,
                        "calendar_summary": summary_by_id.get(cid, cid),
                        "error": detail,
                    }
                ]
            else:
                busy[cid] = [
                    {"start": p["start"], "end": p["end"]} for p in cal_data.get("busy", [])
                ]

        # Compute union of all busy intervals to derive free slots
        all_busy: list[tuple[datetime, datetime]] = []
        for periods in busy.values():
            for p in periods:
                if "error" not in p:
                    all_busy.append((_parse_rfc3339(p["start"]), _parse_rfc3339(p["end"])))

        all_busy.sort(key=lambda x: x[0])
        merged: list[tuple[datetime, datetime]] = []
        for start, end in all_busy:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))

        out_zone = window_start.tzinfo
        zulu = time_min.endswith(("Z", "z"))

        def _slot(start: datetime, end: datetime) -> dict[str, str]:
            return {
                "start": _format_rfc3339(start.astimezone(out_zone), zulu),
                "end": _format_rfc3339(end.astimezone(out_zone), zulu),
            }

        free_slots: list[dict[str, str]] = []
        cursor = window_start
        for busy_start, busy_end in merged:
            slot_end = min(busy_start, window_end)
            if cursor < slot_end:
                free_slots.append(_slot(cursor, slot_end))
            cursor = max(cursor, busy_end)
        if cursor < window_end:
            free_slots.append(_slot(cursor, window_end))

        return {"busy": busy, "free_slots": free_slots}

    @tool(annotations=ToolAnnotations(title="List All Events", read_only_hint=True))
    async def list_all_events(
        time_min: NullableRef = None,
        time_max: NullableRef = None,
        query: NullableText = None,
        calendar_ids: list[str] | None = None,
        max_results_per_calendar: int = 50,
        expand_recurring: bool = True,
        group_by_calendar: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        List events across multiple calendars in one call, fanning out to each
        calendar in parallel instead of requiring one list_events call per calendar.
        At most LIST_ALL_EVENTS_MAX_CONCURRENCY (default 20) calendars are queried at
        once, shared across every concurrent list_all_events call on this server.

        Args:
            time_min: Only events that end after this time, RFC 3339 format,
                      e.g. '2026-01-01T00:00:00Z', so an event already under way
                      is included. Defaults to the current UTC time.
            time_max: Only events that start before this time, RFC 3339 format.
            query: Free-text search terms to find events matching summary, description,
                   location, attendee names/emails.
            calendar_ids: Calendar IDs to query. Defaults to every calendar in the
                          authenticated user's calendar list (list_calendars).
            max_results_per_calendar: Maximum number of events to return per calendar
                                       (default 50, max 2500).
            expand_recurring: When True (default), recurring events are expanded into
                              individual instances. When False, each recurring series is
                              returned as a single master event.
            group_by_calendar: When False (default), returns a flat list of events sorted
                               by calendar. When True, returns a dict keyed by calendar
                               summary instead (disambiguated with " (calendar_id)" suffix
                               when two calendars share the same summary).

        Returns:
            A flat list of events (each including calendar_id and calendar_summary),
            or if group_by_calendar=True, a dict mapping calendar summary to that
            calendar's event list. A calendar that fails to query is included inline
            as {calendar_id, calendar_summary, error} rather than aborting the batch.
            If the calendar list itself fails to load and calendar_ids wasn't given
            (so there's no way to know what to query), returns a single top-level
            {"error": ...} instead of raising.
            Raises ValueError if the response exceeds the safety cap (set by the server's
            MAX_TOOL_RESPONSE_CHARS) —
            narrow the time window, pass calendar_ids, or lower max_results_per_calendar.
        """
        lc = ctx.request_context.lifespan_context
        max_results_per_calendar = clamp_max_results(max_results_per_calendar, 2500)
        resolved_time_min = time_min or datetime.now(UTC).isoformat()

        try:
            all_calendars = await _get_cached_calendar_list(lc)
        except Exception as e:
            # calendar_ids explicit: this call only needed the list for display
            # names, so fall back to bare calendar_ids instead of aborting.
            if calendar_ids is None:
                error_result: dict[str, Any] = {"error": f"Failed to list calendars: {e!s}"}
                return error_result if group_by_calendar else [error_result]
            all_calendars = []

        summary_by_id = _summary_by_id(all_calendars)
        target_ids = calendar_ids if calendar_ids is not None else [c["id"] for c in all_calendars]

        summary_counts: dict[str, int] = {}
        for cid in target_ids:
            summary = summary_by_id.get(cid, cid)
            summary_counts[summary] = summary_counts.get(summary, 0) + 1

        def _group_key(calendar_id: str) -> str:
            summary = summary_by_id.get(calendar_id, calendar_id)
            if summary_counts.get(summary, 0) > 1:
                return f"{summary} ({calendar_id})"
            return summary

        semaphore = _list_all_events_semaphore()

        async def _fetch_one(calendar_id: str) -> dict[str, Any]:
            kwargs: dict[str, Any] = {
                "calendarId": calendar_id,
                "maxResults": max_results_per_calendar,
                "singleEvents": expand_recurring,
                "timeMin": resolved_time_min,
            }
            if expand_recurring:
                kwargs["orderBy"] = "startTime"
            if time_max:
                kwargs["timeMax"] = time_max
            if query:
                kwargs["q"] = query

            calendar_summary = summary_by_id.get(calendar_id, calendar_id)
            try:
                async with semaphore:
                    result = await execute_in_thread(
                        lc.calendar_service.events().list(**kwargs).execute,
                        lc.calendar_service,
                    )
            except Exception as e:
                return {
                    "calendar_id": calendar_id,
                    "calendar_summary": calendar_summary,
                    "error": str(e),
                }

            events = [
                _shape_event(e, calendar_id=calendar_id, calendar_summary=calendar_summary)
                for e in result.get("items", [])
            ]
            return {
                "calendar_id": calendar_id,
                "calendar_summary": calendar_summary,
                "events": events,
            }

        # return_exceptions=True: each _fetch_one already catches its own errors and
        # returns a tagged dict, but this also lets any genuinely unexpected exception
        # finish alongside the rest of the batch instead of orphaning in-flight tasks.
        raw = await asyncio.gather(*(_fetch_one(cid) for cid in target_ids), return_exceptions=True)
        per_calendar: list[dict[str, Any]] = [
            r
            if not isinstance(r, BaseException)
            else {
                "calendar_id": cid,
                "calendar_summary": summary_by_id.get(cid, cid),
                "error": str(r),
            }
            for cid, r in zip(target_ids, raw, strict=True)
        ]

        if group_by_calendar:
            grouped: dict[str, Any] = {}
            for entry in per_calendar:
                key = _group_key(entry["calendar_id"])
                grouped[key] = (
                    {"error": entry["error"], "calendar_id": entry["calendar_id"]}
                    if "error" in entry
                    else entry["events"]
                )
            enforce_response_size_cap(
                grouped, tool_name="list_all_events", local_path_available=False
            )
            return grouped

        flat: list[dict[str, Any]] = []
        for entry in per_calendar:
            if "error" in entry:
                flat.append(
                    {
                        "calendar_id": entry["calendar_id"],
                        "calendar_summary": entry["calendar_summary"],
                        "error": entry["error"],
                    }
                )
            else:
                flat.extend(entry["events"])
        enforce_response_size_cap(flat, tool_name="list_all_events", local_path_available=False)
        return flat
