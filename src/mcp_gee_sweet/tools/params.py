"""Shared annotations for tool parameters.

mcp's FuncMetadata.pre_parse_json runs json.loads on a string argument unless its
field annotation is exactly `str`, and replaces the argument with the result when it
parses to anything but a string or a number. So a `str | None` parameter turned text
that parses as JSON into another type before validation: an array or object (a
drive#commentRegion anchor, "[1, 2]") was rejected, and "null" became None, dropping
the text without an error (PR #1563 round 2, #1569).

Both annotations below keep the field's annotation exactly `str`: pydantic keeps the
validator in the field's metadata, so the text is never pre-parsed.
`tests/test_text_params.py::TestNoPreParsedTextParameters` fails on any registered
tool field typed `str | None`.
"""

from typing import TYPE_CHECKING, Annotated

from pydantic import BeforeValidator, WithJsonSchema, WrapValidator

# An optional free-text parameter where "" means not given: declare it
# `OptionalText = ""`. An explicit null from a client validates as "" (PR #1563
# round 3).
OptionalText = Annotated[str, BeforeValidator(lambda v: "" if v is None else v)]

# An optional string parameter where None means not given: declare it
# `NullableText = None`, in place of `str | None = None`. A null from a client stays
# None, without reaching str validation, so the tool body sees exactly what a
# `str | None` parameter did, and "" stays a value of its own (update_event's
# `description=""` clears the description). The schema is spelled out as `str | None`
# would publish it, since a None default under a `str` annotation would otherwise
# publish a schema that refuses null.
if TYPE_CHECKING:
    NullableText = str | None
else:
    NullableText = Annotated[
        str,
        WrapValidator(lambda v, handler: None if v is None else handler(v)),
        WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]}),
    ]
