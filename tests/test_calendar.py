"""Tests for tools/calendar.py (list_calendars, create_event, list_events, find_free_slots, etc.)."""

import asyncio
import importlib
import threading
import time
from typing import Any
from unittest.mock import MagicMock

import pytest
from googleapiclient.errors import HttpError

from mcp_gee_sweet.tools import calendar as calendar_module


def _cannot_unsubscribe_owned_error():
    resp = MagicMock()
    resp.status = 403
    return HttpError(
        resp=resp,
        content=b'{"error": {"errors": [{"reason": "cannotUnsubscribeFromOwnedCalendar"}]}}',
    )


def _cannot_change_owner_acl_error():
    """The 403 Google returns for deleting or downgrading the primary owner's
    ACL rule (body shape captured live 2026-10-05, #459)."""
    resp = MagicMock()
    resp.status = 403
    return HttpError(
        resp=resp,
        content=b'{"error": {"errors": [{"domain": "calendar", "reason": "cannotChangeOwnerAcl", '
        b'"message": "Cannot change the access level of calendars primary owner."}], '
        b'"code": 403}}',
    )


def _cannot_change_own_acl_error():
    """The 403 Google returns for deleting or changing the authenticated
    account's own ACL rule (body shape captured live 2026-10-05, #890 QA round 1)."""
    resp = MagicMock()
    resp.status = 403
    return HttpError(
        resp=resp,
        content=b'{"error": {"errors": [{"domain": "calendar", "reason": "cannotChangeOwnAcl", '
        b'"message": "Cannot change your own access level."}], "code": 403}}',
    )


def _rejection(message):
    """A 4xx: the API ran nothing, so a write tool leaves its cache alone (#1265). A
    failure that may have landed (a 5xx, a timeout) invalidates instead; that's
    covered for every write tool in tests/test_cancelled_write_invalidation.py."""
    resp = MagicMock()
    resp.status = 404
    resp.reason = message
    return HttpError(resp=resp, content=b"{}")


def _make_tool_registry():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    return tool, captured


def _make_ctx(**services):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


_cal_tool, _cal_tools = _make_tool_registry()
calendar_module.register(_cal_tool)


class TestListCalendars:
    """list_calendars uses calendar_cache to avoid redundant API calls."""

    async def test_returns_cached_result_without_calling_api(self):
        """When the cache holds data, calendarList().list() must not be called."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cached_data = [{"id": "primary", "summary": "My Calendar"}]
        cache.get_list.return_value = cached_data
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_calendars"](ctx=ctx)

        assert result is cached_data
        cal_svc.calendarList.return_value.list.assert_not_called()

    async def test_cache_miss_calls_api_maps_fields_and_stores_in_cache(self):
        """On a cache miss the API is called, results are field-mapped, and stored via cache.store_list."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "cal-1",
                    "summary": "Work",
                    "timeZone": "America/Los_Angeles",
                    "accessRole": "owner",
                    "primary": True,
                }
            ]
        }
        cache = MagicMock()
        cache.get_list.return_value = None  # explicit cache miss
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_calendars"](ctx=ctx)

        assert len(result) == 1
        assert result[0]["id"] == "cal-1"
        assert result[0]["time_zone"] == "America/Los_Angeles"
        assert result[0]["access_role"] == "owner"
        cache.store_list.assert_called_once_with(result, epoch=cache.snapshot_epoch.return_value)


class TestCreateCalendar:
    """create_calendar inserts a new secondary calendar and invalidates the list cache."""

    async def test_builds_body_from_provided_fields_and_maps_response(self):
        """summary/description/timezone go in the insert body; response is field-mapped."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.insert.return_value.execute.return_value = {
            "id": "new-cal-1",
            "summary": "Team Events",
            "description": "Shared team calendar",
            "timeZone": "America/Los_Angeles",
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["create_calendar"](
            summary="Team Events",
            description="Shared team calendar",
            timezone="America/Los_Angeles",
            ctx=ctx,
        )

        body = cal_svc.calendars.return_value.insert.call_args.kwargs["body"]
        assert body == {
            "summary": "Team Events",
            "description": "Shared team calendar",
            "timeZone": "America/Los_Angeles",
        }
        assert result["id"] == "new-cal-1"
        assert result["time_zone"] == "America/Los_Angeles"

    async def test_omits_optional_fields_from_body_when_not_provided(self):
        """When description/timezone are omitted, the insert body must only have summary."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.insert.return_value.execute.return_value = {
            "id": "new-cal-2",
            "summary": "Minimal",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["create_calendar"](summary="Minimal", ctx=ctx)

        body = cal_svc.calendars.return_value.insert.call_args.kwargs["body"]
        assert body == {"summary": "Minimal"}

    async def test_marks_every_calendar_entry_dirty(self):
        """Every calendar write marks every calendar entry dirty, the list included
        (#1265): the new calendar's ID is only in the response."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.insert.return_value.execute.return_value = {
            "id": "new-cal-3",
            "summary": "Test",
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["create_calendar"](summary="Test", ctx=ctx)

        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """When calendars().insert() returns a 4xx, result must be {"error": ...} and cache stays clean."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.insert.return_value.execute.side_effect = _rejection(
            "quotaExceeded"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["create_calendar"](summary="Test", ctx=ctx)

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()


class TestUpdateCalendar:
    """update_calendar uses patch semantics for core fields and calendarList for color."""

    async def test_only_summary_in_body_when_only_summary_provided(self):
        """If only summary is given, the patch body must not include description or timeZone."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.patch.return_value.execute.return_value = {
            "id": "cal-1",
            "summary": "Renamed",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_calendar"](calendar_id="cal-1", summary="Renamed", ctx=ctx)

        body = cal_svc.calendars.return_value.patch.call_args.kwargs["body"]
        assert body == {"summary": "Renamed"}

    async def test_color_id_patches_calendar_list_not_calendars_resource(self):
        """color_id must go through calendarList().patch(), not calendars().patch()."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.get.return_value.execute.return_value = {
            "id": "cal-1",
            "summary": "Existing",
        }
        cal_svc.calendarList.return_value.patch.return_value.execute.return_value = {"colorId": "5"}
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["update_calendar"](calendar_id="cal-1", color_id="5", ctx=ctx)

        cal_svc.calendars.return_value.patch.assert_not_called()
        cal_svc.calendarList.return_value.patch.assert_called_once_with(
            calendarId="cal-1", body={"colorId": "5"}
        )
        assert result["color_id"] == "5"

    async def test_no_fields_provided_falls_back_to_get_without_patching(self):
        """With no fields set, the tool must fetch via calendars().get(), not patch()."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.get.return_value.execute.return_value = {
            "id": "cal-1",
            "summary": "Unchanged",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["update_calendar"](calendar_id="cal-1", ctx=ctx)

        cal_svc.calendars.return_value.patch.assert_not_called()
        cal_svc.calendars.return_value.get.assert_called_once_with(calendarId="cal-1")
        assert result["summary"] == "Unchanged"
        assert result["color_id"] is None

    async def test_marks_cache_dirty_with_correct_calendar_id(self):
        """A successful update marks every calendar entry dirty: `primary` and the
        calendar's address are two entries for one calendar (#1265)."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.patch.return_value.execute.return_value = {
            "id": "cal-2",
            "summary": "Renamed",
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["update_calendar"](calendar_id="cal-2", summary="Renamed", ctx=ctx)

        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """When calendars().patch() returns a 4xx, result must be {"error": ...} and cache stays clean."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.patch.return_value.execute.side_effect = _rejection(
            "notFound"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["update_calendar"](
            calendar_id="cal-missing", summary="Renamed", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()


class TestDeleteCalendar:
    """delete_calendar returns a structured confirmation and invalidates the cache."""

    async def test_success_returns_confirmation_dict_and_marks_cache_dirty(self):
        """Result must be {calendar_id, action='deleted'} and cache is dirtied."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.delete.return_value.execute.return_value = None
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["delete_calendar"](calendar_id="cal-1", ctx=ctx)

        assert result == {"calendar_id": "cal-1", "action": "deleted"}
        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """If delete returns a 4xx, result has 'error' key and the cache must not be dirtied."""
        cal_svc = MagicMock()
        cal_svc.calendars.return_value.delete.return_value.execute.side_effect = _rejection(
            "Not Found"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["delete_calendar"](calendar_id="cal-missing", ctx=ctx)

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()


class TestAddCalendarToList:
    """add_calendar_to_list subscribes via calendarList().insert() and invalidates the cache."""

    async def test_builds_body_from_calendar_id_and_maps_response(self):
        """calendar_id goes in body['id']; response is field-mapped including color_id."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.insert.return_value.execute.return_value = {
            "id": "shared-cal@example.com",
            "summary": "Shared Calendar",
            "timeZone": "America/Los_Angeles",
            "accessRole": "reader",
            "primary": False,
            "colorId": "5",
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_to_list"](
            calendar_id="shared-cal@example.com", color_id="5", ctx=ctx
        )

        body = cal_svc.calendarList.return_value.insert.call_args.kwargs["body"]
        assert body == {"id": "shared-cal@example.com", "colorId": "5"}
        assert result["id"] == "shared-cal@example.com"
        assert result["access_role"] == "reader"
        assert result["color_id"] == "5"

    async def test_omits_color_id_from_body_when_not_provided(self):
        """When color_id is omitted, the insert body must only have 'id'."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.insert.return_value.execute.return_value = {
            "id": "shared-cal@example.com",
            "summary": "Shared Calendar",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["add_calendar_to_list"](calendar_id="shared-cal@example.com", ctx=ctx)

        body = cal_svc.calendarList.return_value.insert.call_args.kwargs["body"]
        assert body == {"id": "shared-cal@example.com"}

    async def test_marks_cache_dirty_with_calendar_id(self):
        """A subscription marks every calendar entry dirty, the list included (#1265)."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.insert.return_value.execute.return_value = {
            "id": "shared-cal@example.com",
            "summary": "Shared Calendar",
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["add_calendar_to_list"](calendar_id="shared-cal@example.com", ctx=ctx)

        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """When calendarList().insert() returns a 4xx, result must be {"error": ...} and cache stays clean."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.insert.return_value.execute.side_effect = _rejection(
            "notFound"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_to_list"](
            calendar_id="bad-cal@example.com", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()


class TestRemoveCalendarFromList:
    """remove_calendar_from_list returns a structured confirmation and invalidates the cache."""

    async def test_success_returns_confirmation_dict_and_marks_cache_dirty(self):
        """Result must be {calendar_id, action='removed_from_list'} and cache is dirtied."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.delete.return_value.execute.return_value = None
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_from_list"](calendar_id="cal-1", ctx=ctx)

        assert result == {"calendar_id": "cal-1", "action": "removed_from_list"}
        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """If delete returns a 4xx, result has 'error' key and the cache must not be dirtied."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.delete.return_value.execute.side_effect = _rejection(
            "Not Found"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_from_list"](calendar_id="cal-missing", ctx=ctx)

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()

    async def test_cannot_unsubscribe_from_owned_calendar_returns_actionable_message(self):
        """Google's cannotUnsubscribeFromOwnedCalendar 403 must map to a message pointing at delete_calendar."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.delete.return_value.execute.side_effect = (
            _cannot_unsubscribe_owned_error()
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_from_list"](calendar_id="owned-cal", ctx=ctx)

        assert "delete_calendar" in result["error"]
        cache.mark_all_dirty.assert_not_called()

    async def test_other_403_error_falls_back_to_raw_message(self):
        """A 403 for a different reason must not be swallowed by the owned-calendar special case."""
        resp = MagicMock()
        resp.status = 403
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.delete.return_value.execute.side_effect = HttpError(
            resp=resp, content=b'{"error": {"errors": [{"reason": "forbidden"}]}}'
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_from_list"](calendar_id="cal-1", ctx=ctx)

        assert "delete_calendar" not in result["error"]
        cache.mark_all_dirty.assert_not_called()


class TestListCalendarAcl:
    """list_calendar_acl uses acl().list() and field-maps the scope sub-dict."""

    async def test_maps_rules_including_scope_type_and_value(self):
        """Each rule's scope.{type,value} must be flattened into scope_type/scope_value."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "user:someone@example.com",
                    "role": "writer",
                    "scope": {"type": "user", "value": "someone@example.com"},
                },
                {
                    "id": "default",
                    "role": "freeBusyReader",
                    "scope": {"type": "default"},
                },
            ]
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)

        assert result[0] == {
            "id": "user:someone@example.com",
            "role": "writer",
            "scope_type": "user",
            "scope_value": "someone@example.com",
        }
        assert result[1] == {
            "id": "default",
            "role": "freeBusyReader",
            "scope_type": "default",
            "scope_value": None,
        }

    async def test_follows_next_page_token_across_pages(self):
        """A calendar with enough sharing rules to paginate must not be truncated."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.side_effect = [
            {
                "items": [
                    {
                        "id": "user:one@example.com",
                        "role": "reader",
                        "scope": {"type": "user", "value": "one@example.com"},
                    }
                ],
                "nextPageToken": "page2",
            },
            {
                "items": [
                    {
                        "id": "user:two@example.com",
                        "role": "writer",
                        "scope": {"type": "user", "value": "two@example.com"},
                    }
                ]
            },
        ]
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)

        assert cal_svc.acl.return_value.list.call_count == 2
        first_kwargs, second_kwargs = (
            c.kwargs for c in cal_svc.acl.return_value.list.call_args_list
        )
        assert first_kwargs["pageToken"] is None
        assert second_kwargs["pageToken"] == "page2"
        assert [r["id"] for r in result] == ["user:one@example.com", "user:two@example.com"]

    async def test_api_error_returns_error_list(self):
        """When acl().list() raises, result must be [{"error": ...}]."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.side_effect = Exception("Not Found")
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_calendar_acl"](calendar_id="cal-missing", ctx=ctx)

        assert result == [{"error": "Not Found"}]

    def _rule_page(self, emails, next_token=None):
        page = {
            "items": [
                {"id": f"user:{e}", "role": "reader", "scope": {"type": "user", "value": e}}
                for e in emails
            ]
        }
        if next_token:
            page["nextPageToken"] = next_token
        return page

    async def test_requests_the_max_page_size(self):
        """#615: 250 rules per page (the API max) keeps the page count down."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.return_value = self._rule_page([])
        ctx = _make_ctx(calendar_service=cal_svc)

        await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)

        assert cal_svc.acl.return_value.list.call_args.kwargs["maxResults"] == 250

    async def test_later_page_failure_keeps_earlier_rules_and_flags_partial(self):
        """#615: a page-2 failure must not discard page 1, and must say the list is incomplete."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.side_effect = [
            self._rule_page(["one@example.com", "two@example.com"], next_token="page2"),
            Exception("Backend Error"),
        ]
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)

        assert [r["id"] for r in result[:-1]] == ["user:one@example.com", "user:two@example.com"]
        last = result[-1]
        assert last["partial"] is True
        assert "Backend Error" in last["error"]
        assert "after 1 page" in last["error"]
        assert "2 rule(s)" in last["error"]

    async def test_never_ending_page_token_is_bounded_and_flagged_partial(self, monkeypatch):
        """#615: a nextPageToken that never goes falsy must stop at the page bound, not hang."""
        monkeypatch.setattr(calendar_module, "_LIST_CALENDAR_ACL_MAX_PAGES", 3)
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.return_value = self._rule_page(
            ["same@example.com"], next_token="again"
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)

        assert cal_svc.acl.return_value.list.call_count == 3
        assert len(result) == 4
        assert result[-1]["partial"] is True
        assert "stopped after 3 pages" in result[-1]["error"]

    async def test_oversized_response_raises_size_cap_error(self, monkeypatch):
        """#615: the fetch-all loop's result goes through the shared response-size cap."""
        from mcp_gee_sweet.tools import response_limits

        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 50)
        cal_svc = MagicMock()
        cal_svc.acl.return_value.list.return_value.execute.return_value = self._rule_page(
            ["one@example.com", "two@example.com"]
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        with pytest.raises(ValueError, match="list_calendar_acl"):
            await _cal_tools["list_calendar_acl"](calendar_id="cal-1", ctx=ctx)


class TestAddCalendarAcl:
    """add_calendar_acl validates role/scope_type before calling acl().insert()."""

    async def test_invalid_role_returns_error_without_calling_api(self):
        cal_svc = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="admin", scope_value="a@example.com", ctx=ctx
        )

        assert "error" in result
        cal_svc.acl.return_value.insert.assert_not_called()

    async def test_invalid_scope_type_returns_error_without_calling_api(self):
        cal_svc = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_type="everyone", ctx=ctx
        )

        assert "error" in result
        cal_svc.acl.return_value.insert.assert_not_called()

    async def test_missing_scope_value_for_non_default_scope_returns_error(self):
        cal_svc = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_type="user", scope_value=None, ctx=ctx
        )

        assert "error" in result
        cal_svc.acl.return_value.insert.assert_not_called()

    async def test_scope_value_with_default_scope_type_returns_error(self):
        """A stray scope_value alongside scope_type='default' must be rejected, not silently ignored."""
        cal_svc = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1",
            role="freeBusyReader",
            scope_type="default",
            scope_value="someone@example.com",
            ctx=ctx,
        )

        assert "error" in result
        cal_svc.acl.return_value.insert.assert_not_called()

    async def test_default_scope_type_omits_value_and_scope_value_not_required(self):
        """scope_type='default' must not require scope_value and body must omit 'value'."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.return_value = {
            "id": "default",
            "role": "freeBusyReader",
            "scope": {"type": "default"},
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="freeBusyReader", scope_type="default", ctx=ctx
        )

        body = cal_svc.acl.return_value.insert.call_args.kwargs["body"]
        assert body == {"role": "freeBusyReader", "scope": {"type": "default"}}
        assert result["scope_type"] == "default"
        assert result["scope_value"] is None

    async def test_builds_body_and_maps_response_for_user_scope(self):
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.return_value = {
            "id": "user:someone@example.com",
            "role": "writer",
            "scope": {"type": "user", "value": "someone@example.com"},
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1",
            role="writer",
            scope_type="user",
            scope_value="someone@example.com",
            send_notifications=False,
            ctx=ctx,
        )

        call_kwargs = cal_svc.acl.return_value.insert.call_args.kwargs
        assert call_kwargs["calendarId"] == "cal-1"
        assert call_kwargs["body"] == {
            "role": "writer",
            "scope": {"type": "user", "value": "someone@example.com"},
        }
        assert call_kwargs["sendNotifications"] is False
        assert result == {
            "id": "user:someone@example.com",
            "role": "writer",
            "scope_type": "user",
            "scope_value": "someone@example.com",
        }

    async def test_marks_cache_dirty_with_calendar_id(self):
        """Every calendar entry is marked dirty so a stale cached access_role isn't served."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.return_value = {
            "id": "user:someone@example.com",
            "role": "writer",
            "scope": {"type": "user", "value": "someone@example.com"},
        }
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1",
            role="writer",
            scope_type="user",
            scope_value="someone@example.com",
            ctx=ctx,
        )

        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.side_effect = _rejection(
            "Invalid sharee"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_value="bad", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()

    async def test_validation_error_does_not_mark_cache_dirty(self):
        """A rejected role must not reach the API call, and must not dirty the cache either."""
        cal_svc = MagicMock()
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="admin", scope_value="a@example.com", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()

    async def test_owner_downgrade_returns_actionable_message(self):
        """#459: Google's cannotChangeOwnerAcl 403 maps to a message naming the restriction."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.side_effect = (
            _cannot_change_owner_acl_error()
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_value="cal-1", ctx=ctx
        )

        assert result == {"error": calendar_module._CANNOT_CHANGE_OWNER_ACL_ERROR}
        cache.mark_all_dirty.assert_not_called()

    async def test_owner_downgrade_message_does_not_suggest_delete_calendar(self):
        """#890 QA round 1: an insert that tried to change a grant must not be pointed
        at delete_calendar, which an LLM caller could follow and destroy the calendar."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.side_effect = (
            _cannot_change_owner_acl_error()
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_value="cal-1", ctx=ctx
        )

        assert "delete_calendar" not in result["error"]

    async def test_own_rule_change_returns_actionable_message(self):
        """#890 QA round 1: changing the authenticated account's own rule returns
        cannotChangeOwnAcl, which gets its own message rather than passing through raw."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.side_effect = (
            _cannot_change_own_acl_error()
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_value="me@example.com", ctx=ctx
        )

        assert result == {"error": calendar_module._CANNOT_CHANGE_OWN_ACL_ERROR}
        assert "delete_calendar" not in result["error"]
        cache.mark_all_dirty.assert_not_called()

    async def test_other_403_error_falls_back_to_raw_message(self):
        """A 403 for a different reason must not be swallowed by the owner-rule special case."""
        resp = MagicMock()
        resp.status = 403
        cal_svc = MagicMock()
        cal_svc.acl.return_value.insert.return_value.execute.side_effect = HttpError(
            resp=resp, content=b'{"error": {"errors": [{"reason": "forbidden"}]}}'
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["add_calendar_acl"](
            calendar_id="cal-1", role="reader", scope_value="a@example.com", ctx=ctx
        )

        assert result["error"] != calendar_module._CANNOT_CHANGE_OWNER_ACL_ERROR
        assert "cannotChangeOwnerAcl" not in result["error"]


class TestRemoveCalendarAcl:
    """remove_calendar_acl calls acl().delete() and returns a structured confirmation."""

    async def test_success_returns_confirmation_dict_and_marks_cache_dirty(self):
        cal_svc = MagicMock()
        cal_svc.acl.return_value.delete.return_value.execute.return_value = None
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_acl"](
            calendar_id="cal-1", rule_id="user:someone@example.com", ctx=ctx
        )

        assert result == {
            "calendar_id": "cal-1",
            "rule_id": "user:someone@example.com",
            "action": "removed",
        }
        cal_svc.acl.return_value.delete.assert_called_once_with(
            calendarId="cal-1", ruleId="user:someone@example.com"
        )
        cache.mark_all_dirty.assert_called_once_with()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        cal_svc = MagicMock()
        cal_svc.acl.return_value.delete.return_value.execute.side_effect = _rejection("Not Found")
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_acl"](
            calendar_id="cal-1", rule_id="rule-missing", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()

    async def test_removing_owner_rule_returns_actionable_message(self):
        """#459: Google's cannotChangeOwnerAcl 403 maps to a message pointing at delete_calendar."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.delete.return_value.execute.side_effect = (
            _cannot_change_owner_acl_error()
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_acl"](
            calendar_id="cal-1", rule_id="user:cal-1", ctx=ctx
        )

        assert result == {"error": calendar_module._CANNOT_REMOVE_OWNER_ACL_ERROR}
        assert "delete_calendar" in result["error"]
        cache.mark_all_dirty.assert_not_called()

    async def test_removing_own_rule_returns_actionable_message(self):
        """#890 QA round 1: removing the authenticated account's own rule returns
        cannotChangeOwnAcl, which gets its own message rather than passing through raw."""
        cal_svc = MagicMock()
        cal_svc.acl.return_value.delete.return_value.execute.side_effect = (
            _cannot_change_own_acl_error()
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["remove_calendar_acl"](
            calendar_id="cal-1", rule_id="user:me@example.com", ctx=ctx
        )

        assert result == {"error": calendar_module._CANNOT_CHANGE_OWN_ACL_ERROR}
        cache.mark_all_dirty.assert_not_called()

    async def test_other_http_error_falls_back_to_raw_message(self):
        resp = MagicMock()
        resp.status = 404
        cal_svc = MagicMock()
        cal_svc.acl.return_value.delete.return_value.execute.side_effect = HttpError(
            resp=resp, content=b'{"error": {"errors": [{"reason": "notFound"}]}}'
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["remove_calendar_acl"](
            calendar_id="cal-1", rule_id="rule-1", ctx=ctx
        )

        assert result["error"] != calendar_module._CANNOT_REMOVE_OWNER_ACL_ERROR
        assert result["error"].startswith("<HttpError 404")


class TestCreateEvent:
    """create_event detects all-day events, passes attendees, and invalidates the cache."""

    def _cal_svc(self, event_id="evt-1"):
        mock = MagicMock()
        mock.events.return_value.insert.return_value.execute.return_value = {
            "id": event_id,
            "summary": "Test",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T11:00:00Z"},
            "htmlLink": "https://calendar.google.com/event?eid=abc",
            "status": "confirmed",
        }
        return mock

    async def test_ten_char_start_produces_date_key_not_datetime(self):
        """A 'YYYY-MM-DD' start string must result in body['start']['date'], not 'dateTime'."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Holiday",
            start="2026-07-04",
            end="2026-07-05",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.insert.call_args.kwargs["body"]
        assert "date" in body["start"]
        assert "dateTime" not in body["start"]

    async def test_full_rfc3339_start_produces_datetime_key(self):
        """A full datetime string must result in body['start']['dateTime']."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Meeting",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.insert.call_args.kwargs["body"]
        assert "dateTime" in body["start"]
        assert "date" not in body["start"]

    async def test_leaves_calendar_cache_alone_after_successful_insert(self):
        """calendar_cache holds no event data, so an event write doesn't invalidate it (#1265)."""
        cal_svc = self._cal_svc()
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["create_event"](
            calendar_id="cal-1",
            summary="Meeting",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
        )
        cache.mark_all_dirty.assert_not_called()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """When events().insert() returns a 4xx, result must be {"error": ...} and cache stays clean."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.insert.return_value.execute.side_effect = _rejection(
            "quotaExceeded"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Meeting",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
        )
        assert "error" in result
        cache.mark_all_dirty.assert_not_called()

    async def test_recurrence_is_passed_in_body_when_provided(self):
        """RRULE strings must appear in body['recurrence'] when recurrence param is given."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Weekly Standup",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T10:30:00Z",
            recurrence=["RRULE:FREQ=WEEKLY;BYDAY=MO"],
            ctx=ctx,
        )
        body = cal_svc.events.return_value.insert.call_args.kwargs["body"]
        assert body["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]

    async def test_recurrence_absent_from_body_when_not_provided(self):
        """When recurrence is omitted, body must not include a recurrence key."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["create_event"](
            calendar_id="primary",
            summary="One-Off",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.insert.call_args.kwargs["body"]
        assert "recurrence" not in body

    async def test_recurrence_included_in_response(self):
        """When the API echoes recurrence, it must appear in the returned dict."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.insert.return_value.execute.return_value = {
            "id": "evt-2",
            "summary": "Weekly",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T10:30:00Z"},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO"],
            "htmlLink": "https://example.com",
            "status": "confirmed",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Weekly",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T10:30:00Z",
            recurrence=["RRULE:FREQ=WEEKLY;BYDAY=MO"],
            ctx=ctx,
        )
        assert result["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]


def _meet_conference(
    status: str = "success", link: str | None = "https://meet.google.com/abc-defg-hij"
) -> dict[str, Any]:
    """conferenceData as events().insert() returns it after a Meet createRequest
    (shape captured live 2026-12-18, #161), trimmed to the fields read."""
    conf: dict[str, Any] = {
        "createRequest": {
            "requestId": "r",
            "conferenceSolutionKey": {"type": "hangoutsMeet"},
            "status": {"statusCode": status},
        },
    }
    if link:
        conf["entryPoints"] = [{"entryPointType": "video", "uri": link}]
    return conf


class TestCreateEventMeetLink:
    """create_meet_link asks for a Meet conference with conferenceDataVersion=1 (#161)."""

    def _cal_svc(self, **extra):
        mock = MagicMock()
        mock.events.return_value.insert.return_value.execute.return_value = {
            "id": "evt-1",
            "summary": "Sync",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T11:00:00Z"},
            "htmlLink": "https://calendar.google.com/event?eid=abc",
            "status": "confirmed",
            **extra,
        }
        return mock

    async def _create(self, cal_svc, **kwargs):
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())
        return await _cal_tools["create_event"](
            calendar_id="primary",
            summary="Sync",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
            **kwargs,
        )

    async def test_flag_sends_meet_create_request_with_conference_data_version_1(self):
        """Google drops conferenceData silently at version 0 (checked live), so the
        request and the version must travel together."""
        cal_svc = self._cal_svc(
            hangoutLink="https://meet.google.com/abc-defg-hij", conferenceData=_meet_conference()
        )
        await self._create(cal_svc, create_meet_link=True)

        insert_kwargs = cal_svc.events.return_value.insert.call_args.kwargs
        assert insert_kwargs["conferenceDataVersion"] == 1
        create_request = insert_kwargs["body"]["conferenceData"]["createRequest"]
        assert create_request["conferenceSolutionKey"] == {"type": "hangoutsMeet"}
        assert create_request["requestId"]

    async def test_each_call_gets_its_own_request_id(self):
        """A repeated requestId is the same request to Google, so every event needs a new one."""
        cal_svc = self._cal_svc(conferenceData=_meet_conference())
        await self._create(cal_svc, create_meet_link=True)
        await self._create(cal_svc, create_meet_link=True)

        ids = [
            c.kwargs["body"]["conferenceData"]["createRequest"]["requestId"]
            for c in cal_svc.events.return_value.insert.call_args_list
        ]
        assert len(set(ids)) == 2

    async def test_flag_off_sends_no_conference_data_and_no_version(self):
        """The default insert is unchanged: no conferenceData, no conferenceDataVersion."""
        cal_svc = self._cal_svc()
        result = await self._create(cal_svc)

        insert_kwargs = cal_svc.events.return_value.insert.call_args.kwargs
        assert "conferenceDataVersion" not in insert_kwargs
        assert "conferenceData" not in insert_kwargs["body"]
        assert result["meet_link"] is None
        assert "meet_link_status" not in result

    async def test_success_returns_meet_link_and_status(self):
        cal_svc = self._cal_svc(
            hangoutLink="https://meet.google.com/abc-defg-hij", conferenceData=_meet_conference()
        )
        result = await self._create(cal_svc, create_meet_link=True)

        assert result["meet_link"] == "https://meet.google.com/abc-defg-hij"
        assert result["meet_link_status"] == "success"

    async def test_pending_returns_status_with_no_link_yet(self):
        """Google may still be creating the conference; the event is created and
        the caller is told so, rather than getting an error."""
        cal_svc = self._cal_svc(conferenceData=_meet_conference(status="pending", link=None))
        result = await self._create(cal_svc, create_meet_link=True)

        assert result["id"] == "evt-1"
        assert result["meet_link"] is None
        assert result["meet_link_status"] == "pending"

    async def test_failure_status_is_reported(self):
        cal_svc = self._cal_svc(conferenceData=_meet_conference(status="failure", link=None))
        result = await self._create(cal_svc, create_meet_link=True)

        assert result["meet_link"] is None
        assert result["meet_link_status"] == "failure"

    async def test_response_without_conference_data_reports_no_status(self):
        """A response carrying no conferenceData (null included) doesn't crash."""
        cal_svc = self._cal_svc(conferenceData=None)
        result = await self._create(cal_svc, create_meet_link=True)

        assert result["meet_link"] is None
        assert result["meet_link_status"] is None

    async def test_unsupported_conference_type_returns_error(self):
        """A calendar that doesn't allow Meet answers 400 (message captured live);
        the tool returns it as {"error"} like any other insert failure."""
        resp = MagicMock()
        resp.status = 400
        resp.reason = "Invalid conference type value."
        cal_svc = MagicMock()
        cal_svc.events.return_value.insert.return_value.execute.side_effect = HttpError(
            resp=resp, content=b'{"error": {"message": "Invalid conference type value."}}'
        )
        result = await self._create(cal_svc, create_meet_link=True)

        assert "Invalid conference type value." in result["error"]

    async def test_get_event_returns_meet_link(self):
        """A pending link is read back later through get_event."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.get.return_value.execute.return_value = {
            "id": "evt-1",
            "hangoutLink": "https://meet.google.com/abc-defg-hij",
        }
        ctx = _make_ctx(calendar_service=cal_svc)
        result = await _cal_tools["get_event"](calendar_id="primary", event_id="evt-1", ctx=ctx)

        assert result["meet_link"] == "https://meet.google.com/abc-defg-hij"

    async def test_update_event_sends_no_conference_data_version(self):
        """A patch without the version keeps the event's conference (checked live);
        sending one would make Google read conferenceData from the patch."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.patch.return_value.execute.return_value = {
            "id": "evt-1",
            "hangoutLink": "https://meet.google.com/abc-defg-hij",
        }
        ctx = _make_ctx(calendar_service=cal_svc)
        result = await _cal_tools["update_event"](
            calendar_id="primary", event_id="evt-1", summary="Renamed", ctx=ctx
        )

        patch_kwargs = cal_svc.events.return_value.patch.call_args.kwargs
        assert "conferenceDataVersion" not in patch_kwargs
        assert "conferenceData" not in patch_kwargs["body"]
        assert result["meet_link"] == "https://meet.google.com/abc-defg-hij"


class TestListEvents:
    """list_events clamps max_results and maps start/end correctly for all-day events."""

    async def test_max_results_above_2500_is_clamped_to_2500(self):
        """Passing max_results=9999 must result in maxResults=2500 in the API call."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {"items": []}
        ctx = _make_ctx(calendar_service=cal_svc)

        await _cal_tools["list_events"](calendar_id="primary", max_results=9999, ctx=ctx)

        list_kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert list_kwargs["maxResults"] == 2500

    async def test_max_results_zero_is_raised_to_1(self):
        """Passing max_results=0 must result in maxResults=1, not 0."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {"items": []}
        ctx = _make_ctx(calendar_service=cal_svc)

        await _cal_tools["list_events"](calendar_id="primary", max_results=0, ctx=ctx)

        list_kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert list_kwargs["maxResults"] == 1

    async def test_all_day_event_returns_date_string_not_datetime(self):
        """Events with start.date (no .dateTime) must use the date field in the output."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "evt-1",
                    "summary": "Independence Day",
                    "start": {"date": "2026-07-04"},
                    "end": {"date": "2026-07-05"},
                }
            ]
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_events"](calendar_id="primary", ctx=ctx)

        assert result[0]["start"] == "2026-07-04"
        assert result[0]["end"] == "2026-07-05"

    async def test_expand_recurring_false_sets_singleevents_false_and_omits_orderby(self):
        """expand_recurring=False must pass singleEvents=False and omit orderBy."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {"items": []}
        ctx = _make_ctx(calendar_service=cal_svc)

        await _cal_tools["list_events"](calendar_id="primary", expand_recurring=False, ctx=ctx)

        kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert kwargs["singleEvents"] is False
        assert "orderBy" not in kwargs

    async def test_expand_recurring_true_sets_singleevents_true_and_orderby_starttime(self):
        """Default expand_recurring=True must pass singleEvents=True and orderBy='startTime'."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {"items": []}
        ctx = _make_ctx(calendar_service=cal_svc)

        await _cal_tools["list_events"](calendar_id="primary", ctx=ctx)

        kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert kwargs["singleEvents"] is True
        assert kwargs["orderBy"] == "startTime"

    async def test_recurrence_included_in_list_events_response(self):
        """Events with a recurrence field must include it in the returned dict."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "evt-1",
                    "summary": "Weekly",
                    "start": {"dateTime": "2026-06-15T10:00:00Z"},
                    "end": {"dateTime": "2026-06-15T10:30:00Z"},
                    "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO"],
                }
            ]
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["list_events"](
            calendar_id="primary", expand_recurring=False, ctx=ctx
        )

        assert result[0]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]

    async def test_oversized_response_raises_size_cap_error(self, monkeypatch):
        """#1845: the shaped event list goes through the shared response-size cap
        its list_calendar_acl/list_all_events siblings already enforce."""
        from mcp_gee_sweet.tools import response_limits

        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 50)
        cal_svc = MagicMock()
        cal_svc.events.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "evt-1",
                    "summary": "Team sync",
                    "start": {"dateTime": "2026-07-04T10:00:00Z"},
                    "end": {"dateTime": "2026-07-04T11:00:00Z"},
                }
            ]
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        with pytest.raises(ValueError, match="list_events"):
            await _cal_tools["list_events"](calendar_id="primary", ctx=ctx)


class TestFindFreeSlots:
    """find_free_slots computes the complement of merged busy intervals."""

    def _cal_svc(self, calendars):
        """calendars: dict mapping cal_id -> list of (start, end) busy period tuples."""
        mock = MagicMock()
        mock.freebusy.return_value.query.return_value.execute.return_value = {
            "calendars": {
                cal_id: {"busy": [{"start": s, "end": e} for s, e in busy_periods]}
                for cal_id, busy_periods in calendars.items()
            }
        }
        return mock

    async def test_two_non_overlapping_busy_periods_produce_three_free_slots(self):
        """busy=[10-11, 14-15] in a 9-18 window → free=[9-10, 11-14, 15-18]."""
        cal_svc = self._cal_svc(
            {
                "primary": [
                    ("2026-06-15T10:00:00Z", "2026-06-15T11:00:00Z"),
                    ("2026-06-15T14:00:00Z", "2026-06-15T15:00:00Z"),
                ]
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        slots = result["free_slots"]
        assert len(slots) == 3
        assert slots[0] == {"start": "2026-06-15T09:00:00Z", "end": "2026-06-15T10:00:00Z"}
        assert slots[1] == {"start": "2026-06-15T11:00:00Z", "end": "2026-06-15T14:00:00Z"}
        assert slots[2] == {"start": "2026-06-15T15:00:00Z", "end": "2026-06-15T18:00:00Z"}

    async def test_overlapping_busy_periods_are_merged_before_free_slot_calculation(self):
        """busy=[10-12, 11-13] must be merged to [10-13] → free=[9-10, 13-18]."""
        cal_svc = self._cal_svc(
            {
                "primary": [
                    ("2026-06-15T10:00:00Z", "2026-06-15T12:00:00Z"),
                    ("2026-06-15T11:00:00Z", "2026-06-15T13:00:00Z"),
                ]
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        slots = result["free_slots"]
        assert len(slots) == 2
        assert slots[0]["end"] == "2026-06-15T10:00:00Z"
        assert slots[1]["start"] == "2026-06-15T13:00:00Z"

    async def test_no_busy_periods_means_full_window_is_free(self):
        """With an empty busy list, the entire window is returned as a single free slot."""
        cal_svc = self._cal_svc({"primary": []})
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        assert result["free_slots"] == [
            {"start": "2026-06-15T09:00:00Z", "end": "2026-06-15T18:00:00Z"}
        ]

    async def test_api_error_returns_error_dict(self):
        """An exception from freebusy().query() must return {"error": ...} without raising."""
        cal_svc = MagicMock()
        cal_svc.freebusy.return_value.query.return_value.execute.side_effect = Exception(
            "access denied"
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )
        assert "error" in result

    async def test_multi_calendar_busy_periods_are_merged_across_calendars(self):
        """TC-CAL32: busy periods from two calendars (primary=[10-11], secondary=[10:30-12],
        interleaving/overlapping) must be merged into one combined free-slot computation,
        not treated independently per calendar → free=[9-10, 12-18]."""
        cal_svc = self._cal_svc(
            {
                "primary": [("2026-06-15T10:00:00Z", "2026-06-15T11:00:00Z")],
                "secondary": [("2026-06-15T10:30:00Z", "2026-06-15T12:00:00Z")],
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "secondary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        assert result["busy"]["primary"] == [
            {"start": "2026-06-15T10:00:00Z", "end": "2026-06-15T11:00:00Z"}
        ]
        assert result["busy"]["secondary"] == [
            {"start": "2026-06-15T10:30:00Z", "end": "2026-06-15T12:00:00Z"}
        ]
        slots = result["free_slots"]
        assert len(slots) == 2
        assert slots[0] == {"start": "2026-06-15T09:00:00Z", "end": "2026-06-15T10:00:00Z"}
        assert slots[1] == {"start": "2026-06-15T12:00:00Z", "end": "2026-06-15T18:00:00Z"}

    def _cal_svc_with_error(self, good_busy, bad_cal_id, errors):
        """freebusy response: one readable calendar ('primary') plus one that the
        API reports per-calendar `errors` for (the #691 failure mode)."""
        mock = MagicMock()
        mock.freebusy.return_value.query.return_value.execute.return_value = {
            "calendars": {
                "primary": {"busy": [{"start": s, "end": e} for s, e in good_busy]},
                bad_cal_id: {"errors": errors},
            }
        }
        return mock

    async def test_unreadable_calendar_reports_full_error_shape(self):
        """#691: a calendar the freebusy API can't read now inlines
        {calendar_id, calendar_summary, error} — matching list_all_events'
        per-calendar error shape — instead of a bare {"error": "<reason>"}."""
        cal_svc = self._cal_svc_with_error(
            [("2026-06-15T10:00:00Z", "2026-06-15T11:00:00Z")],
            "cal-2",
            [{"domain": "global", "reason": "notFound"}],
        )
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "primary", "summary": "Me"},
            {"id": "cal-2", "summary": "Team Cal"},
        ]
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "cal-2"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        assert result["busy"]["cal-2"] == [
            {"calendar_id": "cal-2", "calendar_summary": "Team Cal", "error": "notFound (global)"}
        ]
        # The readable calendar is unaffected, and the error entry is excluded
        # from the free-slot computation.
        assert result["busy"]["primary"] == [
            {"start": "2026-06-15T10:00:00Z", "end": "2026-06-15T11:00:00Z"}
        ]
        assert result["free_slots"] == [
            {"start": "2026-06-15T09:00:00Z", "end": "2026-06-15T10:00:00Z"},
            {"start": "2026-06-15T11:00:00Z", "end": "2026-06-15T18:00:00Z"},
        ]

    async def test_error_shape_summary_falls_back_to_id_when_calendar_not_in_list(self):
        cal_svc = self._cal_svc_with_error(
            [], "cal-2", [{"domain": "global", "reason": "notFound"}]
        )
        cache = MagicMock()
        cache.get_list.return_value = [{"id": "primary", "summary": "Me"}]  # no cal-2
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "cal-2"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        assert result["busy"]["cal-2"] == [
            {"calendar_id": "cal-2", "calendar_summary": "cal-2", "error": "notFound (global)"}
        ]

    async def test_summary_fetch_failure_does_not_break_find_free_slots(self):
        """The best-effort summary lookup must never turn a working call into a
        failing one — a raising calendar-list fetch degrades to id fallback."""
        cal_svc = self._cal_svc_with_error([], "cal-2", [{"reason": "notFound"}])
        cache = MagicMock()
        cache.get_list.return_value = None  # force the live path...
        cal_svc.calendarList.return_value.list.return_value.execute.side_effect = Exception(
            "list blew up"
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "cal-2"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        # No domain in the error object → just the reason, no parenthetical.
        assert result["busy"]["cal-2"] == [
            {"calendar_id": "cal-2", "calendar_summary": "cal-2", "error": "notFound"}
        ]

    async def test_all_readable_path_never_fetches_the_calendar_list(self):
        """The summary fetch is gated on at least one calendar erroring — the
        common path stays a single freebusy API call."""
        cal_svc = self._cal_svc({"primary": [], "secondary": []})
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "secondary"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )

        cache.get_list.assert_not_called()
        cal_svc.calendarList.return_value.list.assert_not_called()

    async def test_empty_string_summary_matches_list_all_events(self):
        """#726: a calendar whose summary is "" reports "" here, exactly as
        list_all_events does, rather than substituting its id."""
        cache = MagicMock()
        cache.get_list.return_value = [{"id": "cal-2", "summary": ""}]
        cal_svc = self._cal_svc_with_error([], "cal-2", [{"reason": "notFound"}])
        cal_svc.events.return_value.list.return_value.execute.side_effect = Exception("notFound")
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        free = await _cal_tools["find_free_slots"](
            calendar_ids=["primary", "cal-2"],
            time_min="2026-06-15T09:00:00Z",
            time_max="2026-06-15T18:00:00Z",
            ctx=ctx,
        )
        all_events = await _cal_tools["list_all_events"](calendar_ids=["cal-2"], ctx=ctx)

        assert free["busy"]["cal-2"][0]["calendar_summary"] == ""
        assert all_events[0]["calendar_summary"] == ""


class TestFindFreeSlotsOffsets:
    """#1791: bounds and busy periods are compared as instants, not text, and
    every free slot is written in time_min's offset."""

    def _cal_svc(self, calendars):
        mock = MagicMock()
        mock.freebusy.return_value.query.return_value.execute.return_value = {
            "calendars": {
                cal_id: {"busy": [{"start": s, "end": e} for s, e in periods]}
                for cal_id, periods in calendars.items()
            }
        }
        return mock

    async def _free(self, calendars, time_min, time_max):
        ctx = _make_ctx(calendar_service=self._cal_svc(calendars))
        return await _cal_tools["find_free_slots"](
            calendar_ids=list(calendars), time_min=time_min, time_max=time_max, ctx=ctx
        )

    async def test_busy_in_utc_with_bounds_in_another_offset(self):
        """TC-CAL31 as observed live: 09:00-17:00 PT bounds, busy returned as
        21:00Z-22:00Z (14:00-15:00 PT). Text comparison dropped 15:00-17:00."""
        result = await self._free(
            {"primary": [("2026-07-01T21:00:00Z", "2026-07-01T22:00:00Z")]},
            "2026-07-01T09:00:00-07:00",
            "2026-07-01T17:00:00-07:00",
        )
        assert result["free_slots"] == [
            {"start": "2026-07-01T09:00:00-07:00", "end": "2026-07-01T14:00:00-07:00"},
            {"start": "2026-07-01T15:00:00-07:00", "end": "2026-07-01T17:00:00-07:00"},
        ]
        # The busy periods are reported as Google wrote them.
        assert result["busy"]["primary"] == [
            {"start": "2026-07-01T21:00:00Z", "end": "2026-07-01T22:00:00Z"}
        ]

    async def test_busy_periods_in_different_offsets_merge_by_instant(self):
        """10:00-11:00 PT (17:00Z-18:00Z) and 17:30Z-19:00Z overlap; in text order
        "...T10:00:00-07:00" sorts before "...T17:30:00Z" but "...T11:00:00-07:00"
        compares below the second start, so they didn't merge."""
        result = await self._free(
            {
                "a": [("2026-07-01T10:00:00-07:00", "2026-07-01T11:00:00-07:00")],
                "b": [("2026-07-01T17:30:00Z", "2026-07-01T19:00:00Z")],
            },
            "2026-07-01T16:00:00Z",
            "2026-07-01T20:00:00Z",
        )
        assert result["free_slots"] == [
            {"start": "2026-07-01T16:00:00Z", "end": "2026-07-01T17:00:00Z"},
            {"start": "2026-07-01T19:00:00Z", "end": "2026-07-01T20:00:00Z"},
        ]

    async def test_slots_use_time_min_offset_when_bounds_differ(self):
        result = await self._free(
            {"primary": []}, "2026-07-01T16:00:00Z", "2026-07-01T17:00:00-07:00"
        )
        assert result["free_slots"] == [
            {"start": "2026-07-01T16:00:00Z", "end": "2026-07-02T00:00:00Z"}
        ]

    async def test_lowercase_separators_and_long_fraction_are_accepted(self):
        """Google accepts 't', 'z' and a nanosecond fraction (checked live). As
        text, 't' sorts after every 'T', so the old code returned no slots."""
        result = await self._free(
            {"primary": []}, "2026-07-01t09:00:00.123456789z", "2026-07-01T17:00:00-07:00"
        )
        assert result["free_slots"] == [
            {"start": "2026-07-01T09:00:00.123456Z", "end": "2026-07-02T00:00:00Z"}
        ]

    async def test_busy_past_the_window_is_clipped(self):
        result = await self._free(
            {"primary": [("2026-07-01T16:00:00Z", "2026-07-01T20:00:00Z")]},
            "2026-07-01T09:00:00-07:00",
            "2026-07-01T10:00:00-07:00",
        )
        assert result["free_slots"] == []

    @pytest.mark.parametrize(
        "bad",
        [
            "2026-07-01T09:00:00",  # no offset
            "2026-07-01",  # bare date
            "2026-07-01 09:00:00Z",  # space separator
            "2026-07-01T09:00:00+0700",  # offset without colon
            "tomorrow",
        ],
    )
    async def test_unparseable_bound_is_refused_before_the_api_call(self, bad):
        cal_svc = self._cal_svc({"primary": []})
        ctx = _make_ctx(calendar_service=cal_svc)
        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"], time_min=bad, time_max="2026-07-01T17:00:00Z", ctx=ctx
        )
        assert result["error"].startswith("time_min: not an RFC 3339 date-time: ")
        assert "Use RFC 3339 with an offset" in result["error"]
        cal_svc.freebusy.assert_not_called()

    @pytest.mark.parametrize(
        "bad",
        [
            "2030-02-30T17:00:00-07:00",  # no Feb 30
            "2030-04-01T24:00:00Z",  # hour out of range
            "2030-04-01T17:00:00+25:00",  # offset out of range
        ],
    )
    async def test_impossible_bound_names_the_parameter_without_format_hint(self, bad):
        """PR #1819 round 1: a bound in the right shape that names no real time
        reports its own reason under the parameter's name, not a format hint the
        caller already followed."""
        cal_svc = self._cal_svc({"primary": []})
        ctx = _make_ctx(calendar_service=cal_svc)
        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2030-04-01T09:00:00-07:00",
            time_max=bad,
            ctx=ctx,
        )
        assert result["error"].startswith("time_max: ")
        assert result["error"].endswith(f": {bad!r}")
        assert "Use RFC 3339" not in result["error"]
        cal_svc.freebusy.assert_not_called()

    async def test_impossible_date_message(self):
        cal_svc = self._cal_svc({"primary": []})
        ctx = _make_ctx(calendar_service=cal_svc)
        result = await _cal_tools["find_free_slots"](
            calendar_ids=["primary"],
            time_min="2030-04-01T09:00:00-07:00",
            time_max="2030-02-30T17:00:00-07:00",
            ctx=ctx,
        )
        assert result == {
            "error": "time_max: day is out of range for month: '2030-02-30T17:00:00-07:00'"
        }


class TestListAllEvents:
    """list_all_events fans events().list() out across calendars via asyncio.gather."""

    def _events_list_side_effect(self, events_by_calendar, errors_by_calendar=None):
        errors_by_calendar = errors_by_calendar or {}

        def _list(**kwargs):
            cal_id = kwargs["calendarId"]
            resp = MagicMock()
            if cal_id in errors_by_calendar:
                resp.execute.side_effect = errors_by_calendar[cal_id]
            else:
                resp.execute.return_value = {"items": events_by_calendar.get(cal_id, [])}
            return resp

        return _list

    def _event(self, event_id, summary):
        return {
            "id": event_id,
            "summary": summary,
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T11:00:00Z"},
        }

    async def test_defaults_to_every_calendar_in_calendar_list(self):
        """With no calendar_ids, the calendar list (cache miss) supplies the target IDs."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.list.return_value.execute.return_value = {
            "items": [
                {"id": "cal-1", "summary": "Work"},
                {"id": "cal-2", "summary": "Home"},
            ]
        }
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [self._event("evt-1", "Standup")], "cal-2": []}
        )
        cache = MagicMock()
        cache.get_list.return_value = None
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](ctx=ctx)

        called_ids = {
            c.kwargs["calendarId"] for c in cal_svc.events.return_value.list.call_args_list
        }
        assert called_ids == {"cal-1", "cal-2"}
        assert len(result) == 1
        assert result[0]["id"] == "evt-1"
        assert result[0]["calendar_id"] == "cal-1"
        assert result[0]["calendar_summary"] == "Work"

    async def test_explicit_calendar_ids_restricts_the_fan_out(self):
        """When calendar_ids is given, only those calendars are queried."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.list.return_value.execute.return_value = {
            "items": [
                {"id": "cal-1", "summary": "Work"},
                {"id": "cal-2", "summary": "Home"},
            ]
        }
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [self._event("evt-1", "Standup")]}
        )
        cache = MagicMock()
        cache.get_list.return_value = None
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](calendar_ids=["cal-1"], ctx=ctx)

        called_ids = {
            c.kwargs["calendarId"] for c in cal_svc.events.return_value.list.call_args_list
        }
        assert called_ids == {"cal-1"}
        assert len(result) == 1

    async def test_flat_result_includes_calendar_id_and_summary_per_event(self):
        """Every event in the flat list carries its own calendar_id/calendar_summary."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {
                "cal-1": [self._event("evt-1", "Standup")],
                "cal-2": [self._event("evt-2", "Dentist")],
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](ctx=ctx)

        by_id = {e["id"]: e for e in result}
        assert by_id["evt-1"]["calendar_id"] == "cal-1"
        assert by_id["evt-1"]["calendar_summary"] == "Work"
        assert by_id["evt-2"]["calendar_id"] == "cal-2"
        assert by_id["evt-2"]["calendar_summary"] == "Home"

    async def test_group_by_calendar_returns_dict_keyed_by_summary(self):
        """group_by_calendar=True must return {summary: [events]} instead of a flat list."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {
                "cal-1": [self._event("evt-1", "Standup")],
                "cal-2": [self._event("evt-2", "Dentist")],
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](group_by_calendar=True, ctx=ctx)

        assert set(result.keys()) == {"Work", "Home"}
        assert result["Work"][0]["id"] == "evt-1"
        assert result["Home"][0]["id"] == "evt-2"

    async def test_one_calendar_erroring_does_not_abort_the_others(self):
        """A per-calendar exception is included inline; other calendars still return events."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [self._event("evt-1", "Standup")]},
            errors_by_calendar={"cal-2": Exception("notFound")},
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](ctx=ctx)

        errors = [e for e in result if "error" in e]
        events = [e for e in result if "error" not in e]
        assert len(events) == 1
        assert events[0]["id"] == "evt-1"
        assert len(errors) == 1
        assert errors[0] == {
            "calendar_id": "cal-2",
            "calendar_summary": "Home",
            "error": "notFound",
        }

    async def test_one_calendar_erroring_in_group_by_calendar_mode(self):
        """group_by_calendar=True must surface a failed calendar as {"error": ...} at its key."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [self._event("evt-1", "Standup")]},
            errors_by_calendar={"cal-2": Exception("notFound")},
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](group_by_calendar=True, ctx=ctx)

        assert result["Work"][0]["id"] == "evt-1"
        assert result["Home"] == {"error": "notFound", "calendar_id": "cal-2"}

    async def test_group_by_calendar_disambiguates_colliding_summaries(self):
        """Two calendars sharing a summary must not overwrite each other's events."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Work"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {
                "cal-1": [self._event("evt-1", "Standup")],
                "cal-2": [self._event("evt-2", "Retro")],
            }
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](group_by_calendar=True, ctx=ctx)

        assert set(result.keys()) == {"Work (cal-1)", "Work (cal-2)"}
        assert result["Work (cal-1)"][0]["id"] == "evt-1"
        assert result["Work (cal-2)"][0]["id"] == "evt-2"

    async def test_calendar_list_fetch_failure_with_explicit_calendar_ids_does_not_abort(self):
        """A broken calendarList().list() call must not abort a call that already has explicit IDs."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.list.return_value.execute.side_effect = Exception(
            "rate limited"
        )
        cache = MagicMock()
        cache.get_list.return_value = None
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [self._event("evt-1", "Standup")]}
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](calendar_ids=["cal-1"], ctx=ctx)

        assert result[0]["id"] == "evt-1"
        assert result[0]["calendar_summary"] == "cal-1"

    async def test_calendar_list_fetch_failure_without_calendar_ids_returns_top_level_error(self):
        """With no calendar_ids given, a broken calendarList().list() call can't be worked around."""
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.list.return_value.execute.side_effect = Exception(
            "rate limited"
        )
        cache = MagicMock()
        cache.get_list.return_value = None
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["list_all_events"](ctx=ctx)

        assert result == [{"error": "Failed to list calendars: rate limited"}]
        cal_svc.events.return_value.list.assert_not_called()

    async def test_default_time_min_is_computed_once_for_the_whole_batch(self):
        """Every concurrent calendar must query against the same 'now' instant, not each its own."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [], "cal-2": []}
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](ctx=ctx)

        time_mins = {c.kwargs["timeMin"] for c in cal_svc.events.return_value.list.call_args_list}
        assert len(time_mins) == 1

    async def test_max_results_per_calendar_above_2500_is_clamped(self):
        """Passing max_results_per_calendar=9999 must clamp maxResults to 2500 per call."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [{"id": "cal-1", "summary": "Work"}]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect({"cal-1": []})
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](max_results_per_calendar=9999, ctx=ctx)

        kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert kwargs["maxResults"] == 2500

    async def test_expand_recurring_false_sets_singleevents_false_and_omits_orderby(self):
        """expand_recurring=False must pass singleEvents=False and omit orderBy for every calendar."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [{"id": "cal-1", "summary": "Work"}]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect({"cal-1": []})
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](expand_recurring=False, ctx=ctx)

        kwargs = cal_svc.events.return_value.list.call_args.kwargs
        assert kwargs["singleEvents"] is False
        assert "orderBy" not in kwargs

    async def test_query_is_passed_through_as_q_to_every_calendar(self):
        """A free-text query must be forwarded as the 'q' kwarg on every events().list() call."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": "cal-1", "summary": "Work"},
            {"id": "cal-2", "summary": "Home"},
        ]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect(
            {"cal-1": [], "cal-2": []}
        )
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](query="dentist", ctx=ctx)

        for c in cal_svc.events.return_value.list.call_args_list:
            assert c.kwargs["q"] == "dentist"

    async def test_cache_hit_skips_calendar_list_api_call(self):
        """When calendar_cache.get_list() has data, calendarList().list() must not be called."""
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get_list.return_value = [{"id": "cal-1", "summary": "Work"}]
        cal_svc.events.return_value.list.side_effect = self._events_list_side_effect({"cal-1": []})
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](ctx=ctx)

        cal_svc.calendarList.return_value.list.assert_not_called()

    async def test_fan_out_concurrency_is_capped(self, monkeypatch):
        """Issue #466 / PR #625 QA round 1 (Kit): the real cap (20) sits below the
        default asyncio.to_thread ThreadPoolExecutor's own worker ceiling
        (min(32, os.cpu_count() + 4)) on any machine with >=16 CPUs, so on such a
        host the thread pool itself — not the semaphore — was the thing actually
        bounding peak observed concurrency; the original version of this test
        still passed with the semaphore effectively disabled (cap bumped to 1000),
        proving it wasn't testing what it claimed to. Fixed by patching the cap
        down to a value (3) below the executor's *minimum possible* size on any
        host (min(32, (os.cpu_count() or 1) + 4) >= 5 always), so the semaphore is
        provably the binding constraint here regardless of the runner's CPU count.
        The number of events().list() calls genuinely in flight at once (real OS
        threads via execute_in_thread) must never exceed that cap. The lock lives
        inside execute() itself, not list(): list() is evaluated eagerly on the
        event-loop thread while building the call chain, before execute_in_thread
        ever hands off to a worker thread."""
        cap = 3
        monkeypatch.setattr(calendar_module, "_LIST_ALL_EVENTS_MAX_CONCURRENCY", cap)
        n_calendars = cap + 5
        lock = threading.Lock()
        state = {"current": 0, "peak": 0}

        def _execute(**kwargs):
            with lock:
                state["current"] += 1
                state["peak"] = max(state["peak"], state["current"])
            time.sleep(0.05)
            with lock:
                state["current"] -= 1
            return {"items": []}

        def _list(**kwargs):
            resp = MagicMock()
            resp.execute.side_effect = _execute
            return resp

        cal_svc = MagicMock()
        cal_svc.events.return_value.list.side_effect = _list
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": f"cal-{i}", "summary": f"Cal {i}"} for i in range(n_calendars)
        ]
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["list_all_events"](ctx=ctx)

        assert state["peak"] <= cap
        assert state["peak"] >= 2  # sanity: genuinely concurrent, not serialized

    async def test_fan_out_cap_is_shared_across_concurrent_invocations(self, monkeypatch):
        """#626: two overlapping list_all_events calls share one budget instead of
        each getting its own. Cap 3 sits below the thread pool's minimum size (see
        the test above), so the semaphore is the binding constraint."""
        cap = 3
        monkeypatch.setattr(calendar_module, "_LIST_ALL_EVENTS_MAX_CONCURRENCY", cap)
        lock = threading.Lock()
        state = {"current": 0, "peak": 0}

        def _execute(**kwargs):
            with lock:
                state["current"] += 1
                state["peak"] = max(state["peak"], state["current"])
            time.sleep(0.05)
            with lock:
                state["current"] -= 1
            return {"items": []}

        def _list(**kwargs):
            resp = MagicMock()
            resp.execute.side_effect = _execute
            return resp

        cal_svc = MagicMock()
        cal_svc.events.return_value.list.side_effect = _list
        cache = MagicMock()
        cache.get_list.return_value = [
            {"id": f"cal-{i}", "summary": f"Cal {i}"} for i in range(cap)
        ]
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        # Each call alone fits within the cap; together they'd reach 2 * cap if
        # each had its own semaphore.
        await asyncio.gather(
            _cal_tools["list_all_events"](ctx=ctx), _cal_tools["list_all_events"](ctx=ctx)
        )

        assert state["peak"] <= cap
        assert state["peak"] >= 2


class TestListAllEventsConcurrencyEnv:
    """#626: LIST_ALL_EVENTS_MAX_CONCURRENCY overrides the fan-out cap."""

    @pytest.fixture
    def reload_calendar(self, monkeypatch):
        def _reload(value):
            if value is None:
                monkeypatch.delenv("LIST_ALL_EVENTS_MAX_CONCURRENCY", raising=False)
            else:
                monkeypatch.setenv("LIST_ALL_EVENTS_MAX_CONCURRENCY", value)
            importlib.reload(calendar_module)
            return calendar_module._LIST_ALL_EVENTS_MAX_CONCURRENCY

        yield _reload
        monkeypatch.delenv("LIST_ALL_EVENTS_MAX_CONCURRENCY", raising=False)
        importlib.reload(calendar_module)

    def test_default_is_20(self, reload_calendar):
        assert reload_calendar(None) == 20

    def test_env_var_overrides_the_cap(self, reload_calendar):
        assert reload_calendar("50") == 50

    def test_values_below_one_are_floored_to_one(self, reload_calendar):
        """A zero-width semaphore would hang every call."""
        assert reload_calendar("0") == 1


class TestUpdateEvent:
    """update_event uses patch semantics — only provided fields go in the API body."""

    def _cal_svc(self):
        mock = MagicMock()
        mock.events.return_value.patch.return_value.execute.return_value = {
            "id": "evt-1",
            "summary": "New Title",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T11:00:00Z"},
            "htmlLink": "https://example.com",
            "status": "confirmed",
        }
        return mock

    async def test_only_summary_in_body_when_only_summary_provided(self):
        """If only summary is given, the patch body must not include start, end, or attendees."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            summary="New Title",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert "summary" in body
        assert "start" not in body
        assert "end" not in body
        assert "attendees" not in body

    async def test_all_day_start_and_end_clear_the_stored_date_time(self):
        """PR #1774 QA round 1: a patch merges into the stored start/end, so moving a
        timed event to all-day has to null its dateTime, or Calendar refuses the mix
        ("Invalid start time.")."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            start="2026-12-21",
            end="2026-12-22",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert body["start"] == {"date": "2026-12-21", "dateTime": None}
        assert body["end"] == {"date": "2026-12-22", "dateTime": None}

    async def test_timed_start_and_end_clear_the_stored_date(self):
        """The reverse: an all-day event moved to a time has its date nulled, and the
        timezone rides along on each."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            start="2026-12-21T10:00:00",
            end="2026-12-21T11:00:00",
            timezone="America/New_York",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert body["start"] == {
            "dateTime": "2026-12-21T10:00:00",
            "date": None,
            "timeZone": "America/New_York",
        }
        assert body["end"] == {
            "dateTime": "2026-12-21T11:00:00",
            "date": None,
            "timeZone": "America/New_York",
        }

    async def test_leaves_calendar_cache_alone_after_successful_patch(self):
        """calendar_cache holds no event data, so an event patch doesn't invalidate it (#1265)."""
        cal_svc = self._cal_svc()
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        await _cal_tools["update_event"](
            calendar_id="cal-2",
            event_id="evt-1",
            summary="New Title",
            ctx=ctx,
        )
        cache.mark_all_dirty.assert_not_called()

    async def test_recurrence_in_body_when_provided(self):
        """When recurrence is provided, body must include it for the API call."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            recurrence=["RRULE:FREQ=DAILY;COUNT=5"],
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert body["recurrence"] == ["RRULE:FREQ=DAILY;COUNT=5"]

    async def test_empty_recurrence_list_removes_recurrence(self):
        """Passing recurrence=[] must send an empty list to clear the recurring rule."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            recurrence=[],
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert body["recurrence"] == []

    async def test_recurrence_absent_from_body_when_not_provided(self):
        """When recurrence is omitted, body must not include a recurrence key."""
        cal_svc = self._cal_svc()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            summary="Title only",
            ctx=ctx,
        )
        body = cal_svc.events.return_value.patch.call_args.kwargs["body"]
        assert "recurrence" not in body

    async def test_recurrence_included_in_response(self):
        """When the API echoes recurrence, it must appear in the returned dict."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.patch.return_value.execute.return_value = {
            "id": "evt-1",
            "summary": "Weekly",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T10:30:00Z"},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO"],
            "htmlLink": "https://example.com",
            "status": "confirmed",
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["update_event"](
            calendar_id="primary",
            event_id="evt-1",
            recurrence=["RRULE:FREQ=WEEKLY;BYDAY=MO"],
            ctx=ctx,
        )
        assert result["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]


class TestDeleteEvent:
    """delete_event returns a structured confirmation; calendar_cache holds no event data."""

    async def test_success_returns_confirmation_dict_and_leaves_cache_alone(self):
        """Result must be {calendar_id, event_id, action='deleted'}; the cache isn't touched."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.delete.return_value.execute.return_value = None
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["delete_event"](calendar_id="cal-1", event_id="evt-1", ctx=ctx)

        assert result == {"calendar_id": "cal-1", "event_id": "evt-1", "action": "deleted"}
        cache.mark_all_dirty.assert_not_called()

    async def test_api_rejection_returns_error_dict_without_marking_cache_dirty(self):
        """If delete returns a 4xx, result has 'error' key and the cache must not be dirtied."""
        cal_svc = MagicMock()
        cal_svc.events.return_value.delete.return_value.execute.side_effect = _rejection(
            "Not Found"
        )
        cache = MagicMock()
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["delete_event"](
            calendar_id="cal-1", event_id="evt-missing", ctx=ctx
        )

        assert "error" in result
        cache.mark_all_dirty.assert_not_called()


class TestShapeEvent:
    """#627: _shape_event's null guards and kwarg-collision guard."""

    def test_explicit_nulls_do_not_crash(self):
        """The API can return null for start/end/organizer/attendees, not just omit them."""
        shaped = calendar_module._shape_event(
            {"id": "evt-1", "start": None, "end": None, "organizer": None, "attendees": None}
        )

        assert shaped["start"] is None
        assert shaped["end"] is None
        assert shaped["organizer"] is None
        assert shaped["attendees"] == []

    def test_all_day_event_uses_date(self):
        shaped = calendar_module._shape_event(
            {"id": "evt-1", "start": {"date": "2026-06-15"}, "end": {"date": "2026-06-16"}}
        )

        assert shaped["start"] == "2026-06-15"
        assert shaped["end"] == "2026-06-16"

    def test_extra_fields_are_appended(self):
        shaped = calendar_module._shape_event({"id": "evt-1"}, calendar_id="cal-1")

        assert shaped["calendar_id"] == "cal-1"

    def test_extra_key_colliding_with_a_shaped_field_raises(self):
        """A colliding extra must fail loudly rather than overwrite the real value."""
        with pytest.raises(ValueError, match="summary"):
            calendar_module._shape_event({"id": "evt-1", "summary": "Real"}, summary="Oops")


class TestGetEvent:
    """get_event shapes through _shape_event (#627) plus created/updated."""

    async def test_returns_shared_shape_plus_created_and_updated(self):
        raw = {
            "id": "evt-1",
            "summary": "Standup",
            "start": {"dateTime": "2026-06-15T10:00:00Z"},
            "end": {"dateTime": "2026-06-15T10:15:00Z"},
            "organizer": {"email": "boss@example.com"},
            "attendees": [{"email": "a@example.com", "responseStatus": "accepted"}],
            "created": "2026-06-01T00:00:00Z",
            "updated": "2026-06-02T00:00:00Z",
        }
        cal_svc = MagicMock()
        cal_svc.events.return_value.get.return_value.execute.return_value = raw
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["get_event"](calendar_id="cal-1", event_id="evt-1", ctx=ctx)

        assert result == {
            **calendar_module._shape_event(raw),
            "created": "2026-06-01T00:00:00Z",
            "updated": "2026-06-02T00:00:00Z",
        }
        assert result["organizer"] == "boss@example.com"
        assert result["attendees"] == [{"email": "a@example.com", "response": "accepted"}]

    async def test_null_organizer_does_not_crash(self):
        cal_svc = MagicMock()
        cal_svc.events.return_value.get.return_value.execute.return_value = {
            "id": "evt-1",
            "organizer": None,
            "start": None,
        }
        ctx = _make_ctx(calendar_service=cal_svc)

        result = await _cal_tools["get_event"](calendar_id="cal-1", event_id="evt-1", ctx=ctx)

        assert result["organizer"] is None
        assert result["start"] is None


class TestCreateUpdateEventNullTimes:
    """create_event/update_event share _event_time, so a null start/end doesn't crash (#627)."""

    async def test_create_event_null_start_end(self):
        cal_svc = MagicMock()
        cal_svc.events.return_value.insert.return_value.execute.return_value = {
            "id": "evt-1",
            "start": None,
            "end": None,
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["create_event"](
            calendar_id="cal-1",
            summary="X",
            start="2026-06-15T10:00:00Z",
            end="2026-06-15T11:00:00Z",
            ctx=ctx,
        )

        assert result["start"] is None
        assert result["end"] is None

    async def test_update_event_null_start_end(self):
        cal_svc = MagicMock()
        cal_svc.events.return_value.patch.return_value.execute.return_value = {
            "id": "evt-1",
            "start": None,
            "end": {"date": "2026-06-16"},
        }
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=MagicMock())

        result = await _cal_tools["update_event"](
            calendar_id="cal-1", event_id="evt-1", summary="Y", ctx=ctx
        )

        assert result["start"] is None
        assert result["end"] == "2026-06-16"


def _http_error(status):
    resp = MagicMock()
    resp.status = status
    resp.reason = f"status {status}"
    return HttpError(resp=resp, content=b"{}")


class TestGetCalendar:
    """get_calendar reads through _get_cached_calendar, which respond_to_event shares."""

    async def test_cache_hit_skips_the_api(self):
        cal_svc = MagicMock()
        cache = MagicMock()
        cache.get.return_value = {"id": "me@example.com"}
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["get_calendar"](calendar_id="primary", ctx=ctx)

        assert result == {"id": "me@example.com"}
        cal_svc.calendarList.return_value.get.assert_not_called()

    async def test_cache_miss_fetches_shapes_and_stores_under_the_callers_spelling(self):
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.get.return_value.execute.return_value = {
            "id": "me@example.com",
            "summary": "Me",
            "timeZone": "UTC",
            "accessRole": "owner",
            "primary": True,
        }
        cache = MagicMock()
        cache.get.return_value = None
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["get_calendar"](calendar_id="primary", ctx=ctx)

        assert result == {
            "id": "me@example.com",
            "summary": "Me",
            "description": None,
            "time_zone": "UTC",
            "access_role": "owner",
            "primary": True,
        }
        cache.store.assert_called_once_with(
            "primary", result, epoch=cache.snapshot_epoch.return_value
        )

    async def test_fetch_error_returns_error_dict(self):
        cal_svc = MagicMock()
        cal_svc.calendarList.return_value.get.return_value.execute.side_effect = _rejection(
            "Not Found"
        )
        cache = MagicMock()
        cache.get.return_value = None
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)

        result = await _cal_tools["get_calendar"](calendar_id="nope", ctx=ctx)

        assert "error" in result
        cache.store.assert_not_called()


class TestRespondToEvent:
    """respond_to_event changes only the signed-in account's own attendee entry (#1207)."""

    ME = "me@example.com"

    def _event(self, own=None, others=None, organizer_self=False, etag='"etag-1"'):
        own_entry = (
            own
            if own is not None
            else {
                "email": self.ME,
                "self": True,
                "responseStatus": "needsAction",
                "optional": True,
                "additionalGuests": 1,
                "comment": "old note",
            }
        )
        attendees = list(others or [{"email": "a@example.com", "responseStatus": "accepted"}])
        if own_entry:
            attendees.insert(1, own_entry)
        event = {
            "id": "evt-1",
            "summary": "Sync",
            "start": {"dateTime": "2027-01-20T10:00:00Z"},
            "end": {"dateTime": "2027-01-20T10:30:00Z"},
            "htmlLink": "https://calendar.example/evt-1",
            "organizer": {"email": "org@example.com", "self": organizer_self},
            "attendees": attendees,
        }
        if etag:
            event["etag"] = etag
        return event

    def _setup(self, event=None, patch_results=None, own_address=ME):
        """A service whose get returns `event` and whose patch requests run
        `patch_results` in turn (an exception raises; a dict is the reply; None
        echoes the body's answer onto the event)."""
        event = event if event is not None else self._event()
        cal_svc = MagicMock()
        cal_svc.events.return_value.get.return_value.execute.return_value = event
        requests = []
        results = list(patch_results or [None])

        def patch(**kwargs):
            request = MagicMock()
            request.headers = {}
            request.kwargs = kwargs
            outcome = results.pop(0) if results else None

            def execute(**_):
                if isinstance(outcome, BaseException):
                    raise outcome
                if outcome is not None:
                    return outcome
                sent = kwargs["body"]["attendees"][0]
                return dict(
                    event,
                    attendees=[
                        dict(sent) if a.get("self") else a for a in event.get("attendees", [])
                    ],
                )

            request.execute = execute
            requests.append(request)
            return request

        cal_svc.events.return_value.patch.side_effect = patch
        cache = MagicMock()
        cache.get.return_value = {"id": own_address}
        ctx = _make_ctx(calendar_service=cal_svc, calendar_cache=cache)
        return ctx, cal_svc, requests

    async def _respond(self, ctx, **kwargs):
        args = {"calendar_id": "primary", "event_id": "evt-1", "response": "accepted"}
        args.update(kwargs)
        return await _cal_tools["respond_to_event"](**args, ctx=ctx)

    async def test_sends_only_the_own_entry_whole_with_attendees_omitted(self):
        ctx, _, requests = self._setup()

        result = await self._respond(ctx)

        assert len(requests) == 1
        body = requests[0].kwargs["body"]
        assert body["attendeesOmitted"] is True
        assert body["attendees"] == [
            {
                "email": self.ME,
                "self": True,
                "responseStatus": "accepted",
                "optional": True,
                "additionalGuests": 1,
                "comment": "old note",
            }
        ]
        assert requests[0].kwargs["calendarId"] == "primary"
        assert requests[0].kwargs["eventId"] == "evt-1"
        assert "sendUpdates" not in requests[0].kwargs
        assert result == {
            "calendar_id": "primary",
            "event_id": "evt-1",
            "summary": "Sync",
            "start": "2027-01-20T10:00:00Z",
            "end": "2027-01-20T10:30:00Z",
            "attendee_email": self.ME,
            "response": "accepted",
            "comment": "old note",
            "html_link": "https://calendar.example/evt-1",
        }

    async def test_the_write_is_conditional_on_the_etag_it_read(self):
        ctx, _, requests = self._setup()

        await self._respond(ctx)

        assert requests[0].headers == {"If-Match": '"etag-1"'}

    async def test_no_etag_sends_no_precondition(self):
        ctx, _, requests = self._setup(event=self._event(etag=None))

        await self._respond(ctx)

        assert "If-Match" not in requests[0].headers

    @pytest.mark.parametrize("response", ["accepted", "declined", "tentative"])
    async def test_each_response_is_sent(self, response):
        ctx, _, requests = self._setup()

        result = await self._respond(ctx, response=response)

        assert requests[0].kwargs["body"]["attendees"][0]["responseStatus"] == response
        assert result["response"] == response

    async def test_comment_sets_the_note(self):
        ctx, _, requests = self._setup()

        result = await self._respond(ctx, response="declined", comment="out sick")

        assert requests[0].kwargs["body"]["attendees"][0]["comment"] == "out sick"
        assert result["comment"] == "out sick"

    async def test_empty_comment_clears_the_note(self):
        ctx, _, requests = self._setup()

        await self._respond(ctx, comment="")

        assert requests[0].kwargs["body"]["attendees"][0]["comment"] == ""

    @pytest.mark.parametrize("send_updates", ["all", "externalOnly", "none"])
    async def test_send_updates_is_passed_through(self, send_updates):
        ctx, _, requests = self._setup()

        await self._respond(ctx, send_updates=send_updates)

        assert requests[0].kwargs["sendUpdates"] == send_updates

    async def test_invalid_response_is_refused_before_any_call(self):
        ctx, cal_svc, requests = self._setup()

        result = await self._respond(ctx, response="needsAction")

        assert "Invalid response" in result["error"]
        cal_svc.events.return_value.get.assert_not_called()
        assert requests == []

    async def test_invalid_send_updates_is_refused_before_any_call(self):
        ctx, cal_svc, requests = self._setup()

        result = await self._respond(ctx, send_updates="true")

        assert "Invalid send_updates" in result["error"]
        cal_svc.events.return_value.get.assert_not_called()
        assert requests == []

    async def test_event_with_no_attendees_is_refused_and_unchanged(self):
        event = self._event(own={}, others=[])
        del event["attendees"]
        ctx, _, requests = self._setup(event=event)

        result = await self._respond(ctx)

        assert "aren't a guest" in result["error"]
        assert "Nothing was changed" in result["error"]
        assert requests == []

    async def test_event_where_the_account_isnt_a_guest_is_refused(self):
        ctx, _, requests = self._setup(event=self._event(own={}))

        result = await self._respond(ctx)

        assert "aren't a guest" in result["error"]
        assert requests == []

    async def test_organizer_not_on_the_guest_list_gets_its_own_message(self):
        ctx, _, requests = self._setup(event=self._event(own={}, organizer_self=True))

        result = await self._respond(ctx)

        assert "organize this event" in result["error"]
        assert requests == []

    async def test_an_entry_for_someone_elses_calendar_is_refused(self):
        """The `self` entry is the calendar's own: on a calendar shared with the
        account, it's the owner's, which this tool never answers for."""
        own = {"email": "boss@example.com", "self": True, "responseStatus": "needsAction"}
        ctx, _, requests = self._setup(event=self._event(own=own))

        result = await self._respond(ctx, calendar_id="boss@example.com")

        assert "boss@example.com" in result["error"]
        assert "only answers as the signed-in account" in result["error"]
        assert requests == []

    async def test_own_address_matches_ignoring_case(self):
        ctx, _, requests = self._setup(own_address="Me@Example.com")

        result = await self._respond(ctx)

        assert "error" not in result
        assert len(requests) == 1

    async def test_unreadable_own_address_answers_nothing(self):
        ctx, cal_svc, requests = self._setup()
        cache = ctx.request_context.lifespan_context.calendar_cache
        cache.get.return_value = None
        cal_svc.calendarList.return_value.get.return_value.execute.side_effect = _rejection(
            "Not Found"
        )

        result = await self._respond(ctx)

        assert "signed-in account's own address" in result["error"]
        cal_svc.events.return_value.get.assert_not_called()
        assert requests == []

    async def test_event_read_error_returns_error_dict(self):
        ctx, cal_svc, requests = self._setup()
        cal_svc.events.return_value.get.return_value.execute.side_effect = _rejection("Not Found")

        result = await self._respond(ctx)

        assert "error" in result
        assert requests == []

    async def test_a_412_rereads_the_event_and_retries(self):
        ctx, cal_svc, requests = self._setup(patch_results=[_http_error(412), None])

        result = await self._respond(ctx)

        assert result["response"] == "accepted"
        assert len(requests) == 2
        assert cal_svc.events.return_value.get.return_value.execute.call_count == 2

    async def test_412_on_every_attempt_gives_up_without_changing_anything(self):
        attempts = calendar_module._RESPOND_ATTEMPTS
        ctx, _, requests = self._setup(patch_results=[_http_error(412)] * attempts)

        result = await self._respond(ctx)

        assert "kept changing" in result["error"]
        assert len(requests) == attempts

    async def test_another_http_error_is_returned_without_retrying(self):
        ctx, _, requests = self._setup(patch_results=[_http_error(403)])

        result = await self._respond(ctx)

        assert "error" in result
        assert len(requests) == 1

    async def test_an_answer_google_didnt_keep_is_reported(self):
        ignored = self._event()
        ctx, _, _ = self._setup(patch_results=[ignored])

        result = await self._respond(ctx)

        assert "reads 'needsAction'" in result["error"]
        assert result["response"] == "needsAction"
