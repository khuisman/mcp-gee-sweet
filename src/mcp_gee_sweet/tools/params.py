"""Shared annotations for tool parameters.

mcp's FuncMetadata.pre_parse_json runs json.loads on a string argument unless its
field annotation is exactly `str`, and replaces the argument with the result when it
parses to anything but a string or a number. So a `str | None` parameter turned text
that parses as JSON into another type before validation: an array or object (a
drive#commentRegion anchor, "[1, 2]") was rejected, and "null" became None, dropping
the text without an error (PR #1563 round 2, #1569).

Every annotation below keeps the field's annotation exactly `str`: pydantic keeps
the validators in the field's metadata, so the text is never pre-parsed.
`tests/test_text_params.py::TestNoPreParsedTextParameters` fails on any registered
tool field typed `str | None`.
"""

import typing
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BeforeValidator, WrapValidator

# An optional free-text parameter where "" means not given: declare it
# `OptionalText = ""`. An explicit null from a client validates as "" (PR #1563
# round 3).
OptionalText = Annotated[str, BeforeValidator(lambda v: "" if v is None else v)]


class _AcceptsNull:
    """Marks a `str` field that takes null as None, and publishes `str | None`'s
    schema for it: the string's own schema, constraints included, beside a null
    branch."""

    def __get_pydantic_json_schema__(self, core_schema, handler) -> dict[str, Any]:
        return {"anyOf": [handler(core_schema), {"type": "null"}]}


_ACCEPTS_NULL = _AcceptsNull()

# JSON's own whitespace: what json.loads accepts around a value.
_JSON_WHITESPACE = " \t\n\r"


def _null_is_none(value, handler):
    return None if value is None else handler(value)


def _null_or_null_text_is_none(value, handler):
    if value is None or (isinstance(value, str) and value.strip(_JSON_WHITESPACE) == "null"):
        return None
    return handler(value)


def nullable(annotation: Any = str, *, null_text_is_none: bool = False) -> Any:
    """`annotation` (`str`, or `Annotated[str, ...]` with constraints) as a parameter
    that also takes null, as None, while its annotation stays exactly `str`.

    The string's own metadata goes first: a constraint after the null check would run
    on None and raise TypeError, and pydantic leaves a pattern after a wrap validator
    out of the schema. With `null_text_is_none`, the text `null` (JSON whitespace
    around it allowed) is None too, as mcp's pre-parse made it for `str | None`."""
    metadata: tuple = ()
    if typing.get_origin(annotation) is Annotated:
        annotation, *rest = typing.get_args(annotation)
        metadata = tuple(rest)
    if annotation is not str:
        raise TypeError(f"nullable() takes str, not {annotation!r}")
    check = _null_or_null_text_is_none if null_text_is_none else _null_is_none
    return Annotated[(str, *metadata, WrapValidator(check), _ACCEPTS_NULL)]


def accepts_null(metadata) -> bool:
    """Whether a field's metadata is one `nullable()` built."""
    return any(m is _ACCEPTS_NULL for m in metadata)


# In place of `str | None = None`, declare a parameter `<Name> = None` with one of
# these. Both pass a null, or an omitted argument, to the tool as None, and publish
# the schema `str | None` did.
if TYPE_CHECKING:
    NullableText = str | None
    NullableRef = str | None
else:
    # Free text: a title, name, description, body, query or sheet name. Every string
    # arrives as written, the text "null" included, and "" stays a value of its own
    # (update_event's `description=""` clears the description).
    NullableText = nullable()
    # A value that names or selects something: an ID, local path, page token, time,
    # range, MIME type or enum value. The text "null" is None, as it was under
    # `str | None`, so a client that writes "null" for "not given" doesn't send it to
    # Google or write a file named `null`; any other text arrives as written.
    NullableRef = nullable(null_text_is_none=True)
