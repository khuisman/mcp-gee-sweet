"""String tool parameters reach the tool as written (#1569).

mcp's `FuncMetadata.pre_parse_json` runs json.loads on a string argument unless its
field annotation is exactly `str`. A `str | None` parameter therefore rejected text
that parses as a JSON array or object, and read the text `null` as None. These tests
go through the server's own registry (the test process runs with ENABLED_TOOLS=all)
and mcp's own argument handling."""

import types
import typing
from types import SimpleNamespace
from typing import Annotated
from unittest.mock import MagicMock

import pytest
from mcp.server.mcpserver import Context
from pydantic import TypeAdapter

from mcp_gee_sweet import server
from mcp_gee_sweet.tools.params import NullableText

_NULLABLE_METADATA = typing.get_args(NullableText)[1:]

# Text a `str | None` field mangled: rejected (array, object) or dropped (null).
_JSON_LOOKING = ["[1, 2]", '["agenda", "notes"]', '{"a": 1}', "{}", "null", " null "]


def _registered_fields():
    for name, tool in sorted(server.mcp._tool_manager._tools.items()):
        for field, info in tool.fn_metadata.arg_model.model_fields.items():
            yield name, field, info, tool


def _is_optional_str(annotation) -> bool:
    """`str | None` in either spelling, with any `Annotated` metadata."""
    if typing.get_origin(annotation) is Annotated:
        annotation = typing.get_args(annotation)[0]
    if typing.get_origin(annotation) not in (typing.Union, types.UnionType):
        return False
    return set(typing.get_args(annotation)) == {str, type(None)}


def _nullable_text_fields():
    return [
        pytest.param(tool, field, info, id=f"{name}.{field}")
        for name, field, info, tool in _registered_fields()
        if all(m in info.metadata for m in _NULLABLE_METADATA)
    ]


class TestNoPreParsedTextParameters:
    def test_no_registered_field_is_optional_str(self):
        # A new `x: str | None = None` fails here: declare it `NullableText = None`
        # (None means not given) or `OptionalText = ""` ("" means not given), from
        # tools/params.py. Checked on the registered field, since renamed_params
        # republishes a signature.
        offenders = [
            f"{name}.{field}"
            for name, field, info, _ in _registered_fields()
            if _is_optional_str(info.annotation)
        ]
        assert offenders == []

    def test_the_guard_recognizes_both_spellings(self):
        assert _is_optional_str(str | None)
        assert _is_optional_str(typing.Optional[str])  # noqa: UP045
        assert _is_optional_str(Annotated[str | None, "meta"])
        assert not _is_optional_str(str)
        assert not _is_optional_str(str | list[str] | None)

    def test_every_former_str_or_none_field_is_covered(self):
        # The fields #1569 converted, a sample from each service, so the parametrized
        # check below can't pass by finding no fields at all.
        ids = {p.id for p in _nullable_text_fields()}
        assert {
            "create_event.description",
            "update_event.summary",
            "create_doc.content",
            "send_message.body_html",
            "list_messages.query",
            "add_chart.title",
            "copy_sheet.sheet",  # widened by renamed_params
            "add_file_comment.doc_id",  # an old name renamed_params adds
            "search_files.query",
        } <= ids


@pytest.mark.parametrize(("tool", "field", "info"), _nullable_text_fields())
class TestNullableTextFields:
    """Every NullableText field, through mcp's pre-parse and the field's own validation."""

    def _parse(self, tool, field, info, value):
        pre_parsed = tool.fn_metadata.pre_parse_json({field: value})[field]
        adapter = TypeAdapter(Annotated[(info.annotation, *info.metadata)])
        return adapter.validate_python(pre_parsed)

    def test_annotation_is_exactly_str(self, tool, field, info):
        assert info.annotation is str

    @pytest.mark.parametrize("text", _JSON_LOOKING)
    def test_json_looking_text_arrives_as_written(self, tool, field, info, text):
        assert self._parse(tool, field, info, text) == text

    def test_null_is_none(self, tool, field, info):
        assert self._parse(tool, field, info, None) is None

    def test_empty_string_stays_a_value(self, tool, field, info):
        assert self._parse(tool, field, info, "") == ""

    def test_omitted_is_none(self, tool, field, info):
        assert info.default is None

    def test_schema_still_allows_null(self, tool, field, info):
        prop = tool.parameters["properties"][field]
        assert prop["anyOf"] == [{"type": "string"}, {"type": "null"}]
        assert prop["default"] is None


def _calendar_ctx(calendar):
    lifespan = SimpleNamespace(
        unauthorized_message=None, auth_method="oauth", calendar_service=calendar
    )
    return Context(
        request_context=SimpleNamespace(lifespan_context=lifespan), mcp_server=server.mcp
    )


def _calendar_service(method):
    calendar = MagicMock()
    getattr(calendar.events.return_value, method).return_value.execute.return_value = {
        "id": "e1",
        "start": {"dateTime": "2026-06-01T10:00:00Z"},
        "end": {"dateTime": "2026-06-01T11:00:00Z"},
    }
    return calendar


_EVENT = {
    "calendar_id": "primary",
    "summary": "s",
    "start": "2026-06-01T10:00:00Z",
    "end": "2026-06-01T11:00:00Z",
}


class TestCalendarEndToEnd:
    """The issue's own reproductions, through `call_tool`."""

    @pytest.mark.parametrize("description", ['["agenda", "notes"]', "null"])
    async def test_create_event_keeps_the_description(self, description):
        calendar = _calendar_service("insert")
        result = await server.mcp.call_tool(
            "create_event", {**_EVENT, "description": description}, _calendar_ctx(calendar)
        )
        assert not result.is_error
        body = calendar.events.return_value.insert.call_args.kwargs["body"]
        assert body["description"] == description

    async def test_update_event_null_leaves_the_field_alone(self):
        calendar = _calendar_service("patch")
        await server.mcp.call_tool(
            "update_event",
            {"calendar_id": "primary", "event_id": "e1", "description": None, "summary": "null"},
            _calendar_ctx(calendar),
        )
        body = calendar.events.return_value.patch.call_args.kwargs["body"]
        assert body == {"summary": "null"}

    async def test_update_event_empty_description_still_clears_it(self):
        # None and "" stay distinct: "" is a value the patch sends.
        calendar = _calendar_service("patch")
        await server.mcp.call_tool(
            "update_event",
            {"calendar_id": "primary", "event_id": "e1", "description": ""},
            _calendar_ctx(calendar),
        )
        body = calendar.events.return_value.patch.call_args.kwargs["body"]
        assert body == {"description": ""}
