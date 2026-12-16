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
from pydantic import Field, TypeAdapter, ValidationError, WrapValidator

from mcp_gee_sweet import server
from mcp_gee_sweet.tools import params

# Text a `str | None` field rejected: mcp parsed it to an array or object.
_STRUCTURED = ["[1, 2]", '["agenda", "notes"]', '{"a": 1}', "{}"]
# Text mcp parsed to None for a `str | None` field.
_NULL_TEXT = ["null", " null ", "\tnull\n"]


def _registered_fields():
    for name, tool in sorted(server.mcp._tool_manager._tools.items()):
        for field, info in tool.fn_metadata.arg_model.model_fields.items():
            yield name, field, info, tool


def _is_optional_str(annotation) -> bool:
    """`str | None` in either spelling, with `Annotated` metadata on the union or on
    any member."""
    if typing.get_origin(annotation) is Annotated:
        annotation = typing.get_args(annotation)[0]
    if typing.get_origin(annotation) not in (typing.Union, types.UnionType):
        return False
    members = {
        typing.get_args(m)[0] if typing.get_origin(m) is Annotated else m
        for m in typing.get_args(annotation)
    }
    return members == {str, type(None)}


def _null_check(info):
    """The null check `params.nullable()` gave the field, else None."""
    if not params.accepts_null(info.metadata):
        return None
    (check,) = [m.func for m in info.metadata if isinstance(m, WrapValidator)]
    return check


def _nullable_fields(check):
    return [
        pytest.param(tool, field, info, id=f"{name}.{field}")
        for name, field, info, tool in _registered_fields()
        if _null_check(info) is check
    ]


_TEXT_FIELDS = _nullable_fields(params._null_is_none)
_REF_FIELDS = _nullable_fields(params._null_or_null_text_is_none)


def _own_string(info) -> TypeAdapter:
    """The field's string with its own constraints, without the null check."""
    own = [
        m
        for m in info.metadata
        if not isinstance(m, WrapValidator) and not params.accepts_null([m])
    ]
    return TypeAdapter(Annotated[(str, *own)] if own else str)


def _parse(tool, field, info, value):
    """Through mcp's own pre-parse, then the field's own validation."""
    pre_parsed = tool.fn_metadata.pre_parse_json({field: value})[field]
    return TypeAdapter(Annotated[(info.annotation, *info.metadata)]).validate_python(pre_parsed)


class TestNoPreParsedTextParameters:
    def test_no_registered_field_is_optional_str(self):
        # A new `x: str | None = None` fails here: declare it `NullableText = None`
        # (free text) or `NullableRef = None` (an ID, path, token, time or enum), or
        # `OptionalText = ""` ("" means not given), from tools/params.py. Checked on
        # the registered field, since renamed_params republishes a signature.
        offenders = [
            f"{name}.{field}"
            for name, field, info, _ in _registered_fields()
            if _is_optional_str(info.annotation)
        ]
        assert offenders == []

    @pytest.mark.parametrize(
        "annotation",
        [
            str | None,
            typing.Optional[str],  # noqa: UP045
            Annotated[str | None, "meta"],
            Annotated[str, Field(description="d")] | None,
            None | Annotated[str, Field(max_length=3)],
        ],
    )
    def test_the_guard_recognizes_every_spelling(self, annotation):
        assert _is_optional_str(annotation)

    @pytest.mark.parametrize(
        "annotation", [str, params.NullableText, str | list[str] | None, int | None]
    )
    def test_the_guard_passes_the_rest(self, annotation):
        assert not _is_optional_str(annotation)

    def test_both_kinds_are_registered(self):
        # A sample from each service, so the parametrized checks below can't pass by
        # finding no fields at all.
        assert {
            "create_event.description",
            "update_event.summary",
            "create_doc.content",
            "send_message.body_html",
            "list_messages.query",
            "add_chart.title",
            "search_files.query",
        } <= {p.id for p in _TEXT_FIELDS}
        assert {
            "get_sheet_data.local_path",
            "create_doc.folder_id",
            "list_events.time_min",
            "list_messages.page_token",
            "empty_trash.drive_id",
            "format_cells.number_format_type",
        } <= {p.id for p in _REF_FIELDS}

    def test_every_nullable_field_is_one_of_the_two(self):
        known = (params._null_is_none, params._null_or_null_text_is_none)
        others = [
            f"{name}.{field}"
            for name, field, info, _ in _registered_fields()
            if params.accepts_null(info.metadata) and _null_check(info) not in known
        ]
        assert others == []


class _NullableFieldChecks:
    def test_annotation_is_exactly_str(self, tool, field, info):
        assert info.annotation is str

    @pytest.mark.parametrize("text", _STRUCTURED)
    def test_json_looking_text_arrives_as_written(self, tool, field, info, text):
        assert _parse(tool, field, info, text) == text

    def test_null_is_none(self, tool, field, info):
        assert _parse(tool, field, info, None) is None

    def test_empty_string_is_what_its_own_constraints_say(self, tool, field, info):
        # A value, unless the field's own constraints refuse it, as a tab ID's do
        # (#1203): then it's refused, never read as null.
        try:
            _own_string(info).validate_python("")
        except ValidationError:
            with pytest.raises(ValidationError):
                _parse(tool, field, info, "")
            return
        assert _parse(tool, field, info, "") == ""

    def test_omitted_is_none(self, tool, field, info):
        assert info.default is None

    def test_schema_still_allows_null(self, tool, field, info):
        prop = tool.parameters["properties"][field]
        # The string's own schema, constraints included, beside a null branch.
        assert prop["anyOf"] == [_own_string(info).json_schema(), {"type": "null"}]
        assert prop["default"] is None


@pytest.mark.parametrize(("tool", "field", "info"), _TEXT_FIELDS)
class TestNullableTextFields(_NullableFieldChecks):
    """Free text: the text `null` is text too."""

    @pytest.mark.parametrize("text", _NULL_TEXT)
    def test_null_text_arrives_as_written(self, tool, field, info, text):
        assert _parse(tool, field, info, text) == text


@pytest.mark.parametrize(("tool", "field", "info"), _REF_FIELDS)
class TestNullableRefFields(_NullableFieldChecks):
    """An ID, path, token, time or enum: the text `null` is None, as mcp's pre-parse
    made it for `str | None`, so it never reaches Google or names a local file."""

    @pytest.mark.parametrize("text", _NULL_TEXT)
    def test_null_text_is_none(self, tool, field, info, text):
        assert _parse(tool, field, info, text) is None

    @pytest.mark.parametrize("text", ["nullx", "Null", "'null'", "folder-null"])
    def test_other_text_arrives_as_written(self, tool, field, info, text):
        assert _parse(tool, field, info, text) == text


_CONSTRAINED = params.nullable(Annotated[str, Field(max_length=3, pattern="^a")])


class TestNullable:
    """`params.nullable()` with constraints, as `renamed_params` and a tool may use it."""

    def test_schema_matches_str_or_none(self):
        expected = TypeAdapter(Annotated[str | None, Field(max_length=3, pattern="^a")])
        assert TypeAdapter(_CONSTRAINED).json_schema() == expected.json_schema()

    @pytest.mark.parametrize("value", ["abcd", "b"])
    def test_constraints_still_refuse(self, value):
        with pytest.raises(ValidationError):
            TypeAdapter(_CONSTRAINED).validate_python(value)

    @pytest.mark.parametrize(("value", "expected"), [(None, None), ("ab", "ab")])
    def test_null_skips_the_constraints(self, value, expected):
        assert TypeAdapter(_CONSTRAINED).validate_python(value) == expected

    def test_refuses_anything_but_str(self):
        with pytest.raises(TypeError):
            params.nullable(int)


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

    async def test_update_event_null_text_start_is_not_given(self):
        # `start` is a NullableRef: the text `null` reads as not given, as before.
        calendar = _calendar_service("patch")
        await server.mcp.call_tool(
            "update_event",
            {"calendar_id": "primary", "event_id": "e1", "start": "null", "summary": "x"},
            _calendar_ctx(calendar),
        )
        body = calendar.events.return_value.patch.call_args.kwargs["body"]
        assert body == {"summary": "x"}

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
