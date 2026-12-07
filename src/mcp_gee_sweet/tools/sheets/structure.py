import logging
import textwrap
from contextlib import nullcontext
from itertools import groupby
from typing import Any, Literal, NamedTuple

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ...cache import fetch_sheets
from ...deprecation import deprecated_tool, renamed_params
from ...http_transport import invalidating
from ..params import NullableRef, NullableText
from .helpers import (
    _column_index_to_letter,
    _get_sheet_id,
    _get_sheet_index,
    _parse_a1_notation,
    _parse_a1_notation_or_error,
    _quote_sheet_name,
)

logger = logging.getLogger(__name__)

_VALID_CHART_TYPES = ["COLUMN", "BAR", "LINE", "AREA", "PIE", "SCATTER", "COMBO", "HISTOGRAM"]

_VALID_BORDER_STYLES = [
    "DOTTED",
    "DASHED",
    "SOLID",
    "SOLID_MEDIUM",
    "SOLID_THICK",
    "DOUBLE",
    "NONE",
]

_VALID_SORT_ORDERS = ["ASCENDING", "DESCENDING"]

# Only the BooleanCondition types setDataValidation accepts. BLANK, NOT_BLANK,
# TEXT_STARTS_WITH and TEXT_ENDS_WITH are conditional-formatting/filter-only
# (the discovery doc's enum descriptions say so), and the API rejects each
# with "ConditionType '<type>' is not supported in data validation" (live-
# confirmed, PR #986 QA round 2), so they're rejected locally instead.
_VALID_CONDITION_TYPES = [
    "BOOLEAN",
    "TEXT_CONTAINS",
    "TEXT_NOT_CONTAINS",
    "TEXT_EQ",
    "TEXT_IS_EMAIL",
    "TEXT_IS_URL",
    "DATE_EQ",
    "DATE_BEFORE",
    "DATE_AFTER",
    "DATE_ON_OR_BEFORE",
    "DATE_ON_OR_AFTER",
    "DATE_BETWEEN",
    "DATE_NOT_BETWEEN",
    "DATE_IS_VALID",
    "NUMBER_GREATER",
    "NUMBER_GREATER_THAN_EQ",
    "NUMBER_LESS",
    "NUMBER_LESS_THAN_EQ",
    "NUMBER_EQ",
    "NUMBER_NOT_EQ",
    "NUMBER_BETWEEN",
    "NUMBER_NOT_BETWEEN",
    "ONE_OF_RANGE",
    "ONE_OF_LIST",
    "CUSTOM_FORMULA",
]


class _ConditionSpec(NamedTuple):
    """One entry in _CONDITION_SPECS: the expected `values` shape for a
    condition_type, plus the prose describing it.

    `counts`: valid values-list lengths, or None meaning "at least 1, no
    upper bound" (ONE_OF_LIST's dropdown items). `doc`: text describing what
    `values` means for this condition_type. `group`: an explicit tag naming
    which docstring line this condition_type renders on — deliberately
    independent of (counts, doc) equality. Two condition_types can end up
    with identical counts and doc text while remaining semantically distinct
    (TEXT_IS_EMAIL/TEXT_IS_URL and the since-removed BLANK/NOT_BLANK both
    rendered "no values", but text-format validity and blank-cell checks
    aren't the same concept)
    — grouping on the explicit tag instead of incidental text equality means
    the two can never silently merge onto one line just because their
    rendered text happens to coincide (PR #759 review, live-confirmed
    regression in an earlier version of this fix).

    All three fields are consumed from this one place — `counts` by
    `_condition_value_count_error`, `doc`/`group` (via
    `_condition_type_doc_block`) by add_data_validation's generated
    docstring — so the facts can no longer drift apart the way the old
    separately hand-maintained _CONDITION_VALUE_COUNTS dict and docstring
    prose could (issue #751).
    """

    counts: tuple[int, ...] | None
    doc: str
    group: str


_CONDITION_SPECS: dict[str, _ConditionSpec] = {
    "ONE_OF_LIST": _ConditionSpec(
        None, "dropdown of custom values (values = the list items)", "one_of_list"
    ),
    "ONE_OF_RANGE": _ConditionSpec(
        (1,),
        "dropdown sourced from another range (values = one item, the source range "
        'in A1 notation, e.g. ["Sheet2!A:A"] — a leading "=" is added automatically '
        "if you omit it)",
        "one_of_range",
    ),
    "BOOLEAN": _ConditionSpec(
        (0, 2),
        "checkbox (omit values for a plain TRUE/FALSE checkbox, or give two values "
        "for custom checked/unchecked labels)",
        "boolean",
    ),
    "NUMBER_GREATER": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_GREATER_THAN_EQ": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_LESS": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_LESS_THAN_EQ": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_EQ": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_NOT_EQ": _ConditionSpec((1,), "one numeric value", "number_single"),
    "NUMBER_BETWEEN": _ConditionSpec((2,), "two numeric values", "number_pair"),
    "NUMBER_NOT_BETWEEN": _ConditionSpec((2,), "two numeric values", "number_pair"),
    "DATE_EQ": _ConditionSpec((1,), 'one date value, e.g. "2025-01-01"', "date_single"),
    "DATE_BEFORE": _ConditionSpec((1,), 'one date value, e.g. "2025-01-01"', "date_single"),
    "DATE_AFTER": _ConditionSpec((1,), 'one date value, e.g. "2025-01-01"', "date_single"),
    "DATE_ON_OR_BEFORE": _ConditionSpec((1,), 'one date value, e.g. "2025-01-01"', "date_single"),
    "DATE_ON_OR_AFTER": _ConditionSpec((1,), 'one date value, e.g. "2025-01-01"', "date_single"),
    "DATE_BETWEEN": _ConditionSpec((2,), "two date values", "date_pair"),
    "DATE_NOT_BETWEEN": _ConditionSpec((2,), "two date values", "date_pair"),
    "DATE_IS_VALID": _ConditionSpec((0,), "no values; any parseable date passes", "date_valid"),
    "TEXT_CONTAINS": _ConditionSpec((1,), "one text value", "text_single"),
    "TEXT_NOT_CONTAINS": _ConditionSpec((1,), "one text value", "text_single"),
    "TEXT_EQ": _ConditionSpec((1,), "one text value", "text_single"),
    "TEXT_IS_EMAIL": _ConditionSpec((0,), "no values", "text_format"),
    "TEXT_IS_URL": _ConditionSpec((0,), "no values", "text_format"),
    "CUSTOM_FORMULA": _ConditionSpec((1,), 'one formula string, e.g. "=A1>0"', "custom_formula"),
}


def _condition_type_doc_block(indent: str = " " * 16) -> str:
    """Render add_data_validation's `condition_type` docstring bullet list
    from _CONDITION_SPECS, grouping consecutive condition_types by their
    explicit `group` tag (dict insertion order already puts each group's
    members together) onto one line each — e.g. every one-numeric-value
    NUMBER_* type — the same grouping the original hand-written prose used,
    so the generated text reads the same way but can't drift from what
    _condition_value_count_error actually enforces (issue #751). Asserts
    every member of a group shares an identical spec, since two entries
    tagged with the same group but different counts/doc would be a
    _CONDITION_SPECS authoring bug, not a legitimate grouping.
    """
    lines: list[str] = []
    for _, entries_iter in groupby(_CONDITION_SPECS.items(), key=lambda kv: kv[1].group):
        entries = list(entries_iter)
        specs = {spec for _, spec in entries}
        assert len(specs) == 1, f"inconsistent specs sharing one group tag: {entries!r}"
        types = [condition_type for condition_type, _ in entries]
        lines.append(_render_condition_group(types, entries[0][1], indent))
    return "\n".join(lines)


def _render_condition_group(
    types: list[str], spec: _ConditionSpec, indent: str, width: int = 92
) -> str:
    """Render one group's line(s), soft-wrapping like the rest of this file's
    hand-written docstrings do for a long line (PR #759 review) rather than
    emitting one unwrapped ~115-char line."""
    names = ", ".join(f'"{t}"' for t in types)
    text = f"{names} — {spec.doc}"
    wrapped = textwrap.wrap(
        text,
        width=width,
        initial_indent=indent,
        subsequent_indent=indent,
        break_long_words=False,
        break_on_hyphens=False,
    )
    return "\n".join(wrapped)


_ADD_DATA_VALIDATION_DOCSTRING = f"""Set a data validation rule on a cell range — dropdown lists, checkboxes, or
        date/number/text constraints.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to validate (e.g. "A2:A100").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            condition_type: One of the Sheets API's condition types:
{_condition_type_doc_block()}
            values: Condition values as plain strings — see condition_type above for
                    how many each type expects. Numbers and dates are passed as
                    strings; the Sheets API parses them per the cell's format.
            input_message: Optional help text shown when a user selects a cell in range.
            strict: If True (default), reject input that fails the rule. If False,
                    show a warning but still allow it.
            show_custom_ui: If True (default), show the built-in dropdown/checkbox UI
                    for condition types that support one (ONE_OF_LIST, ONE_OF_RANGE,
                    BOOLEAN). Ignored by condition types with no UI (e.g. NUMBER_*,
                    TEXT_*).

        Returns:
            Result of the batchUpdate operation.
        """


def _condition_value_count_error(
    condition_type: str, values: list[str] | None
) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if `values` doesn't match the count
    condition_type expects. Assumes condition_type is already a valid,
    upper-cased member of _VALID_CONDITION_TYPES.

    condition_type not being a key in _CONDITION_SPECS (a future desync
    between it and _VALID_CONDITION_TYPES — guarded against by
    TestAddDataValidation::test_condition_specs_covers_every_valid_condition_type)
    skips the local check rather than raising a KeyError; the real Sheets
    API still validates the request either way (PR #750 review).
    """
    if condition_type not in _CONDITION_SPECS:
        return None
    count = len(values) if values else 0
    expected = _CONDITION_SPECS[condition_type].counts
    if expected is None:
        if count < 1:
            return {
                "error": f"condition_type '{condition_type}' requires at least 1 value, got {count}"
            }
        return None
    if count not in expected:
        needed = " or ".join(str(n) for n in expected)
        return {
            "error": f"condition_type '{condition_type}' requires exactly {needed} value(s), got {count}"
        }
    return None


def _border_spec(border: dict) -> dict[str, Any]:
    """Convert a {"style", "color", "width"} dict into a Sheets API Border object.

    Only "style" is validated locally (by the caller, against
    _VALID_BORDER_STYLES) — "color"/"width" are passed through unchecked, so a
    malformed value surfaces only as a raw Sheets API 400.
    """
    spec: dict[str, Any] = {"style": border["style"].upper()}
    if "color" in border:
        spec["color"] = border["color"]
    if "width" in border:
        spec["width"] = border["width"]
    return spec


def _grid_range(range_str: str) -> dict[str, Any]:
    """Build a Sheets API GridRange dict, minus its sheetId, from an A1
    notation range string. Only _resolve_grid_range calls this; it adds the
    sheetId."""
    indices = _parse_a1_notation(range_str)
    grid_range: dict[str, Any] = {
        "startRowIndex": indices.get("startRowIndex", 0),
        "startColumnIndex": indices.get("startColumnIndex", 0),
    }
    if "endRowIndex" in indices:
        grid_range["endRowIndex"] = indices["endRowIndex"]
    if "endColumnIndex" in indices:
        grid_range["endColumnIndex"] = indices["endColumnIndex"]
    return grid_range


async def _resolve_grid_range(
    sheets_service: Any,
    spreadsheet_id: str,
    sheet: str,
    range_str: str,
    cache: Any,
    drive_service: Any,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Parse range_str, resolve `sheet`, and return a complete GridRange.

    The range is parsed first, so a malformed range is rejected before the
    sheet lookup, which is an API call when the structure cache is cold
    (#955). The sheetId is set here, in one place, because a GridRange
    without one silently targets the first tab (sheet 0) instead of failing
    (PR #986 QA round 1).

    Returns (None, grid_range) on success, or (error, None) for invalid A1
    notation (issue #747) or a sheet that isn't found, matching this
    codebase's error-or-None convention (_enum_value_error,
    _resolve_end_index_or_error above).
    """
    try:
        grid_range = _grid_range(range_str)
    except ValueError as e:
        return {"error": str(e)}, None

    sheet_id = await _get_sheet_id(sheets_service, spreadsheet_id, sheet, cache, drive_service)
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}, None
    return None, {"sheetId": sheet_id, **grid_range}


async def _apply_data_validation(
    sheets_service,
    spreadsheet_id: str,
    sheet: str,
    range_str: str,
    cache,
    drive_service,
    rule: dict[str, Any] | None,
) -> dict[str, Any]:
    """Resolve `sheet` to a sheetId and issue a setDataValidation request.

    `rule=None` omits the rule field, which clears any existing rule on the
    range (clear_data_validation); a rule dict sets one (add_data_validation).
    Shared scaffolding extracted per PR #745 review — the two callers were
    duplicating this sheet-resolution + _grid_range + batchUpdate block
    almost verbatim.
    """
    error, grid_range = await _resolve_grid_range(
        sheets_service, spreadsheet_id, sheet, range_str, cache, drive_service
    )
    if error:
        return error

    set_data_validation: dict[str, Any] = {"range": grid_range}
    if rule is not None:
        set_data_validation["rule"] = rule

    return await execute_in_thread(
        sheets_service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"setDataValidation": set_data_validation}]},
        )
        .execute,
        sheets_service,
    )


def _enum_value_error(
    value: str, valid_values: list[str], field_name: str, context: str | None = None
) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if value.upper() isn't in valid_values.

    context, when given, is appended to the message verbatim (e.g.
    "for 'top'" or "for column_index 0") for a caller that validates the
    same field under several different keys — the caller controls the full
    wording, including any quoting, since callers disagree on the shape.
    """
    if value.upper() not in valid_values:
        suffix = f" {context}" if context else ""
        return {
            "error": f"Invalid {field_name} '{value}'{suffix}. Must be one of: {', '.join(valid_values)}"
        }
    return None


def _per_column_ranges(sheet_id: int, indices: dict) -> list[dict]:
    """Split a parsed A1 range into one source-range dict per column.

    The Sheets addChart API requires each entry in a ChartSourceRange.sources
    list to span exactly one row or one column.  Passing a multi-column
    rectangle as a single source produces a 400 error.

    The caller must ensure `indices` has an explicit `endColumnIndex`
    (`_chart_range_error`); there's no safe default for a range
    with an open column end (#954).
    """
    row_start = indices.get("startRowIndex", 0)
    row_end = indices.get("endRowIndex")
    col_start = indices.get("startColumnIndex", 0)
    col_end = indices["endColumnIndex"]

    base = {"sheetId": sheet_id, "startRowIndex": row_start}
    if row_end is not None:
        base["endRowIndex"] = row_end

    return [
        {**base, "startColumnIndex": col, "endColumnIndex": col + 1}
        for col in range(col_start, col_end)
    ]


def _chart_range_error(chart_type: str, data_range: str, indices: dict) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if a chart range can't build the chart it names.

    Each rejected shape used to succeed and silently chart the wrong data:
    - No end column: `_parse_a1_notation` accepts a cell-to-row range
      (`B2:5`) and a row-only range (`1:5`). Expanding to the sheet's full
      width would chart every empty trailing column as a series, and
      assuming one column builds a domain with no real series (#954).
    - Fewer than 2 columns for a domain-based type: the first column is the
      domain, so a single column leaves nothing to chart against it.
      HISTOGRAM has no domain and takes one column.
    - More than 2 columns for PIE: a pie chart has exactly one series, so
      every column past the second would be dropped.

    `chart_type` must already be upper-cased.
    """
    if "endColumnIndex" not in indices:
        return {
            "error": (
                f"data_range '{data_range}' has no end column; add_chart needs explicit "
                "column bounds (e.g. 'A1:C10' or 'A:C')"
            )
        }
    num_cols = indices["endColumnIndex"] - indices.get("startColumnIndex", 0)
    if chart_type == "PIE" and num_cols != 2:
        return {
            "error": (
                f"data_range '{data_range}' spans {num_cols} column(s); a PIE chart needs "
                "exactly 2 (labels, then values)"
            )
        }
    if chart_type != "HISTOGRAM" and num_cols < 2:
        return {
            "error": (
                f"data_range '{data_range}' spans 1 column; a {chart_type} chart needs at "
                "least 2 (the first column is the domain, the rest are series)"
            )
        }
    return None


def _range_order_error(
    start: int, end: int | None, start_label: str, end_label: str
) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if end (inclusive, when given) precedes start."""
    if end is not None and end < start:
        return {"error": f"{end_label} ({end}) must be >= {start_label} ({start})"}
    return None


def _positive_value_error(name: str, value: int) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if value is not a positive integer."""
    if value <= 0:
        return {"error": f"{name} must be positive, got {value}"}
    return None


def _non_negative_value_error(name: str, value: int) -> dict[str, Any] | None:
    """Return an {"error": ...} dict if value is negative."""
    if value < 0:
        return {"error": f"{name} must be non-negative, got {value}"}
    return None


def _resolve_end_index_or_error(
    start: int, end: int | None, start_label: str, end_label: str
) -> tuple[dict[str, Any] | None, int | None]:
    """Validate an inclusive end (if given) against start, then compute the
    exclusive end index the Sheets API expects.

    Returns (error, None) on failure, or (None, end_index) on success.
    """
    error = _range_order_error(start, end, start_label, end_label)
    if error:
        return error, None
    return None, (end if end is not None else start) + 1


async def _update_dimension_properties(
    sheets_service,
    spreadsheet_id: str,
    sheet_id: int,
    dimension: str,
    start_index: int,
    end_index: int,
    properties: dict[str, Any],
    fields: str,
) -> dict[str, Any]:
    return await execute_in_thread(
        sheets_service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "requests": [
                    {
                        "updateDimensionProperties": {
                            "range": {
                                "sheetId": sheet_id,
                                "dimension": dimension,
                                "startIndex": start_index,
                                "endIndex": end_index,
                            },
                            "properties": properties,
                            "fields": fields,
                        }
                    }
                ]
            },
        )
        .execute,
        sheets_service,
    )


async def _auto_resize_dimension(
    sheets_service,
    spreadsheet_id: str,
    sheet_id: int,
    dimension: str,
    start_index: int,
    end_index: int,
) -> dict[str, Any]:
    return await execute_in_thread(
        sheets_service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "requests": [
                    {
                        "autoResizeDimensions": {
                            "dimensions": {
                                "sheetId": sheet_id,
                                "dimension": dimension,
                                "startIndex": start_index,
                                "endIndex": end_index,
                            }
                        }
                    }
                ]
            },
        )
        .execute,
        sheets_service,
    )


def _validate_resize_params(
    start_index: int,
    end_index_inclusive: int | None,
    pixel_size: int | None,
    auto_resize: bool,
    start_label: str,
    end_label: str,
) -> tuple[dict[str, Any] | None, int | None]:
    """Pure parameter validation for resize_rows_or_columns and
    resize_rows/resize_columns — no I/O, so it
    can be unit-tested without a mock service.

    Returns (error, None) on failure, or (None, end_index) on success.
    """
    if pixel_size is None and not auto_resize:
        return {"error": "Specify pixel_size or set auto_resize=True"}, None
    if pixel_size is not None and auto_resize:
        return {"error": "Specify only one of pixel_size or auto_resize"}, None

    error = _non_negative_value_error(start_label, start_index)
    if error:
        return error, None

    error, end_index = _resolve_end_index_or_error(
        start_index, end_index_inclusive, start_label, end_label
    )
    if error:
        return error, None

    if pixel_size is not None:
        error = _positive_value_error("pixel_size", pixel_size)
        if error:
            return error, None

    return None, end_index


# The `dimension` values the row/column helpers take, mapped to the Sheets API's
# Dimension enum.
_DIMENSIONS = {"rows": "ROWS", "columns": "COLUMNS"}


def _dimension_error(dimension: str) -> dict[str, Any] | None:
    """An {"error": ...} dict unless `dimension` is `rows` or `columns`. The tool
    schema already restricts it; this covers direct calls."""
    if dimension not in _DIMENSIONS:
        return {"error": f"dimension must be 'rows' or 'columns', got {dimension!r}"}
    return None


async def _resize_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start_index: int,
    end_index_inclusive: int | None,
    pixel_size: int | None,
    auto_resize: bool,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """Shared implementation behind resize_rows_or_columns and resize_rows/resize_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error, end_index = _validate_resize_params(
        start_index, end_index_inclusive, pixel_size, auto_resize, start_label, end_label
    )
    if error:
        return error
    assert end_index is not None  # guaranteed whenever error is None

    if auto_resize:
        return await _auto_resize_dimension(
            sheets_service, spreadsheet_id, sheet_id, _DIMENSIONS[dimension], start_index, end_index
        )

    return await _update_dimension_properties(
        sheets_service,
        spreadsheet_id,
        sheet_id,
        _DIMENSIONS[dimension],
        start_index,
        end_index,
        {"pixelSize": pixel_size},
        "pixelSize",
    )


# Every tool removed in favor of a *_rows_or_columns tool (#1525) goes in the
# next feature release, per docs/design.md "Renaming or Removing a Tool".
_ROWS_OR_COLUMNS_REMOVED_IN = "the next feature release"


async def _add_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    count: int,
    start: int | None,
    start_label: str,
) -> dict[str, Any]:
    """Shared implementation behind add_rows_or_columns and add_rows/add_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    if start is not None:
        error = _non_negative_value_error(start_label, start)
        if error:
            return error

    error = _positive_value_error("count", count)
    if error:
        return error

    start_index = start if start is not None else 0
    with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "insertDimension": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "dimension": _DIMENSIONS[dimension],
                                    "startIndex": start_index,
                                    "endIndex": start_index + count,
                                },
                                "inheritFromBefore": start is not None and start > 0,
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )


async def _delete_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start: int,
    end_inclusive: int | None,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """Shared implementation behind delete_rows_or_columns and delete_rows/delete_columns."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error = _non_negative_value_error(start_label, start)
    if error:
        return error

    error, end_index = _resolve_end_index_or_error(start, end_inclusive, start_label, end_label)
    if error:
        return error

    with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "deleteDimension": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "dimension": _DIMENSIONS[dimension],
                                    "startIndex": start,
                                    "endIndex": end_index,
                                }
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )


async def _hide_dimension(
    lc,
    spreadsheet_id: str,
    sheet: str,
    dimension: str,
    start: int,
    end_inclusive: int | None,
    hidden: bool,
    start_label: str,
    end_label: str,
) -> dict[str, Any]:
    """Shared implementation behind hide_rows_or_columns and the four hide/unhide tools."""
    error = _dimension_error(dimension)
    if error:
        return error
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}

    error = _non_negative_value_error(start_label, start)
    if error:
        return error

    error, end_index = _resolve_end_index_or_error(start, end_inclusive, start_label, end_label)
    if error:
        return error
    assert end_index is not None  # guaranteed whenever error is None

    return await _update_dimension_properties(
        sheets_service,
        spreadsheet_id,
        sheet_id,
        _DIMENSIONS[dimension],
        start,
        end_index,
        {"hiddenByUser": hidden},
        "hiddenByUser",
    )


# copy_sheet absorbs duplicate_sheet (#1526); duplicate_sheet and copy_sheet's old
# parameter names go in the next feature release, per docs/design.md "Renaming or
# Removing a Tool".
_COPY_SHEET_REMOVED_IN = "the next feature release"


def _new_sheet_result(properties: dict[str, Any], spreadsheet_id: str) -> dict[str, Any]:
    """The one result shape of copy_sheet, in place or across spreadsheets."""
    return {
        "sheetId": properties["sheetId"],
        "title": properties.get("title"),
        "index": properties.get("index"),
        "spreadsheetId": spreadsheet_id,
    }


async def _duplicate_sheet(
    lc,
    spreadsheet_id: str,
    sheet: str,
    new_name: str | None,
    insert_index: int | None,
) -> dict[str, Any]:
    """Copy `sheet` within its own spreadsheet with one `duplicateSheet`, placed at
    `insert_index`, else right after the source tab. Shared by copy_sheet with no
    destination and the deprecated duplicate_sheet, so both send the same request."""
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}
    if insert_index is not None:
        error = _non_negative_value_error("insert_index", insert_index)
        if error:
            return error

    duplicate_request: dict[str, Any] = {"sourceSheetId": sheet_id}
    if insert_index is not None:
        duplicate_request["insertSheetIndex"] = insert_index
    else:
        # The API's own default is index 0 wherever the source is; the Sheets UI
        # puts the copy right after it.
        source_index = await _get_sheet_index(sheets_service, spreadsheet_id, sheet_id)
        if source_index is not None:
            duplicate_request["insertSheetIndex"] = source_index + 1
    if new_name is not None:
        duplicate_request["newSheetName"] = new_name

    with invalidating(lambda: lc.cache.mark_dirty(spreadsheet_id)):
        result = await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"duplicateSheet": duplicate_request}]},
            )
            .execute,
            sheets_service,
        )

    return _new_sheet_result(result["replies"][0]["duplicateSheet"]["properties"], spreadsheet_id)


def _tab_name_key(title: str) -> str:
    """A tab name as Sheets compares it for uniqueness: case-insensitively, with
    surrounding spaces significant ("sales q" collides with "Sales Q", "Sales Q "
    doesn't; checked live, PR #1544 QA round 1)."""
    return title.lower()


async def _copy_sheet_to(
    lc,
    spreadsheet_id: str,
    sheet: str,
    destination_spreadsheet_id: str,
    new_name: str | None,
    insert_index: int | None,
) -> dict[str, Any]:
    """Copy `sheet` into another spreadsheet with `copyTo`, which always appends the
    copy as "Copy of <sheet>", then rename and move it there with one
    `updateSheetProperties` when `new_name` or `insert_index` asks for something
    else.

    The copy lands before that update can fail, so everything the update could be
    refused for is checked first: a negative `insert_index`, and a `new_name` the
    destination already has. An `insert_index` at or past the end leaves the copy
    last, where `copyTo` put it, as `duplicateSheet` does for one past its end. If
    the update still fails (a tab added meanwhile), the copy is deleted before the
    error is raised, so a failed call leaves no orphan tab (PR #1544 QA round 1)."""
    sheets_service = lc.sheets_service

    sheet_id = await _get_sheet_id(
        sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
    )
    if sheet_id is None:
        return {"error": f"Sheet '{sheet}' not found"}
    if insert_index is not None:
        error = _non_negative_value_error("insert_index", insert_index)
        if error:
            return error
    if new_name is not None:
        taken = {
            _tab_name_key(s.title)
            for s in await fetch_sheets(
                sheets_service, destination_spreadsheet_id, lc.cache, lc.drive_service
            )
        }
        if _tab_name_key(new_name) in taken:
            return {
                "error": f"The destination spreadsheet already has a sheet named "
                f"'{new_name}' (names are compared ignoring case)"
            }

    # Both writes land in the destination. The block also covers a copy that
    # lands before a rejected rename or move (#1265).
    with invalidating(lambda: lc.cache.mark_dirty(destination_spreadsheet_id)):
        copied = await execute_in_thread(
            sheets_service.spreadsheets()
            .sheets()
            .copyTo(
                spreadsheetId=spreadsheet_id,
                sheetId=sheet_id,
                body={"destinationSpreadsheetId": destination_spreadsheet_id},
            )
            .execute,
            sheets_service,
        )

        properties = dict(copied)
        changes: dict[str, Any] = {}
        # Compared with the response, not skipped when a key is missing from it:
        # a copy whose response omits its title still gets the name asked for.
        if new_name is not None and copied.get("title") != new_name:
            changes["title"] = new_name
        # The copy is the last tab, so a later index is where it already is.
        last_index = copied.get("index")
        if insert_index is not None and (last_index is None or insert_index < last_index):
            changes["index"] = insert_index
        if changes:
            try:
                await execute_in_thread(
                    sheets_service.spreadsheets()
                    .batchUpdate(
                        spreadsheetId=destination_spreadsheet_id,
                        body={
                            "requests": [
                                {
                                    "updateSheetProperties": {
                                        "properties": {"sheetId": copied["sheetId"], **changes},
                                        "fields": ",".join(changes),
                                    }
                                }
                            ]
                        },
                    )
                    .execute,
                    sheets_service,
                )
            except Exception:
                await _delete_orphan_copy(
                    sheets_service, destination_spreadsheet_id, copied["sheetId"]
                )
                raise
            properties.update(changes)

    return _new_sheet_result(properties, destination_spreadsheet_id)


async def _delete_orphan_copy(sheets_service, spreadsheet_id: str, sheet_id: int) -> None:
    """Delete a copy whose rename or move failed. Best effort: the caller raises the
    update's own error either way, so a failed delete is only logged."""
    try:
        await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"deleteSheet": {"sheetId": sheet_id}}]},
            )
            .execute,
            sheets_service,
        )
    except Exception:
        logger.warning(
            "copy_sheet: couldn't delete copied sheet %s from %s after its rename or move "
            "failed; it is left in place",
            sheet_id,
            spreadsheet_id,
            exc_info=True,
        )


def register(tool):
    @tool(annotations=ToolAnnotations(title="List Sheets", read_only_hint=True), default=True)
    async def list_sheets(spreadsheet_id: str, ctx: ToolContext = INJECTED) -> list[str]:
        """
        List all sheets in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)

        Returns:
            List of sheet names. Results are cached; call
            refresh_cache(spreadsheet_id=spreadsheet_id) to invalidate, or
            refresh_cache() to clear all caches (refresh_cache if it isn't listed,
            through run_read_tool where available).
        """
        lc = ctx.request_context.lifespan_context
        sheets = await fetch_sheets(lc.sheets_service, spreadsheet_id, lc.cache, lc.drive_service)
        return [s.title for s in sheets]

    @tool(annotations=ToolAnnotations(title="Copy Sheet", destructive_hint=True))
    @renamed_params(
        removed_in=_COPY_SHEET_REMOVED_IN,
        src_spreadsheet="spreadsheet_id",
        src_sheet="sheet",
        dst_spreadsheet="destination_spreadsheet_id",
        dst_sheet="new_name",
    )
    async def copy_sheet(
        spreadsheet_id: str,
        sheet: str,
        destination_spreadsheet_id: NullableRef = None,
        new_name: NullableText = None,
        insert_index: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Copy a sheet tab, within its own spreadsheet or into another one.

        With no destination_spreadsheet_id, or with spreadsheet_id itself as the
        destination, the copy is made in the same spreadsheet (Sheets' "Duplicate").
        With another one, the sheet is copied into that spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet holding the sheet to copy
            sheet: The name of the sheet to copy
            destination_spreadsheet_id: Optional ID of the spreadsheet to copy into.
                Omit it to copy within spreadsheet_id.
            new_name: Optional title for the copy. Defaults to Google's
                auto-generated name (e.g. "Copy of Sheet1") if omitted.
            insert_index: Optional 0-based tab position for the copy. Defaults to
                immediately after the source sheet within the same spreadsheet, and
                to the last position in another spreadsheet. A position past the last
                tab puts the copy last; the result's index says where it landed.

        Returns:
            {sheetId, title, index, spreadsheetId} for the new sheet, where
            spreadsheetId is the spreadsheet it was created in. Returns
            {"error": ...} without copying anything if the sheet isn't found,
            insert_index is negative, or another spreadsheet already has a sheet
            named new_name (ignoring case). If renaming or moving a copy in another
            spreadsheet fails anyway, the copy is deleted before the error is raised.
        """
        lc = ctx.request_context.lifespan_context
        # The source's own ID as the destination is a copy in place too, so it lands
        # right after the source rather than at the end (PR #1544 QA round 1).
        if destination_spreadsheet_id in (None, spreadsheet_id):
            return await _duplicate_sheet(lc, spreadsheet_id, sheet, new_name, insert_index)
        return await _copy_sheet_to(
            lc, spreadsheet_id, sheet, destination_spreadsheet_id, new_name, insert_index
        )

    @tool(annotations=ToolAnnotations(title="Duplicate Sheet", destructive_hint=True))
    @deprecated_tool(
        use="`copy_sheet` with no `destination_spreadsheet_id`",
        removed_in=_COPY_SHEET_REMOVED_IN,
    )
    async def duplicate_sheet(
        spreadsheet_id: str,
        sheet: str,
        new_name: NullableText = None,
        insert_index: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Duplicate a sheet tab within the same spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet to duplicate
            new_name: Optional title for the new sheet. Defaults to Google's
                auto-generated name (e.g. "Copy of Sheet1") if omitted.
            insert_index: Optional 0-based tab position for the new sheet.
                Defaults to immediately after the source sheet if omitted.

        Returns:
            Information about the newly created sheet. Returns {"error": ...}
            without copying anything if the sheet isn't found or insert_index is
            negative.
        """
        return await _duplicate_sheet(
            ctx.request_context.lifespan_context, spreadsheet_id, sheet, new_name, insert_index
        )

    @tool(annotations=ToolAnnotations(title="Rename Sheet", destructive_hint=True))
    async def rename_sheet(
        spreadsheet: str, sheet: str, new_name: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Rename a sheet in a Google Spreadsheet.

        Args:
            spreadsheet: Spreadsheet ID
            sheet: Current sheet name
            new_name: New sheet name

        Returns:
            Result of the operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        with invalidating(lambda: lc.cache.mark_dirty(spreadsheet)):
            result = await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet,
                    body={
                        "requests": [
                            {
                                "updateSheetProperties": {
                                    "properties": {"sheetId": sheet_id, "title": new_name},
                                    "fields": "title",
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

        return result

    @tool(annotations=ToolAnnotations(title="Create Sheet", destructive_hint=True))
    async def create_sheet(
        spreadsheet_id: str, title: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Create a new sheet tab in an existing Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            title: The title for the new sheet

        Returns:
            Information about the newly created sheet
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        with invalidating(lambda: lc.cache.mark_dirty(spreadsheet_id)):
            result = await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={"requests": [{"addSheet": {"properties": {"title": title}}}]},
                )
                .execute,
                sheets_service,
            )

        new_sheet_props = result["replies"][0]["addSheet"]["properties"]
        return {
            "sheetId": new_sheet_props["sheetId"],
            "title": new_sheet_props["title"],
            "index": new_sheet_props.get("index"),
            "spreadsheetId": spreadsheet_id,
        }

    @tool(annotations=ToolAnnotations(title="Add Rows or Columns", destructive_hint=True))
    async def add_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        count: int,
        start: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add (insert) rows or columns to a sheet in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to add rows, "columns" to add columns
            count: Number of rows or columns to add
            start: 0-based index of the row or column to insert at (column 0 =
                column A). Existing rows or columns from there on shift down or
                right. If omitted, adds at the beginning.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start is negative or count isn't positive.
        """
        return await _add_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            count,
            start,
            "start",
        )

    @tool(annotations=ToolAnnotations(title="Add Rows", destructive_hint=True))
    @deprecated_tool(
        use="`add_rows_or_columns` with `dimension='rows'` (`start_row` becomes `start`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def add_rows(
        spreadsheet_id: str,
        sheet: str,
        count: int,
        start_row: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add rows to a sheet in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            count: Number of rows to add
            start_row: 0-based row index to start adding. If not provided, adds at the beginning.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start_row is negative or count isn't positive.
        """
        return await _add_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "rows",
            count,
            start_row,
            "start_row",
        )

    @tool(annotations=ToolAnnotations(title="Add Columns", destructive_hint=True))
    @deprecated_tool(
        use="`add_rows_or_columns` with `dimension='columns'` (`start_column` becomes `start`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def add_columns(
        spreadsheet_id: str,
        sheet: str,
        count: int,
        start_column: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add columns to a sheet in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            count: Number of columns to add
            start_column: 0-based column index to start adding. If not provided, adds at the beginning.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start_column is negative or count isn't positive.
        """
        return await _add_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "columns",
            count,
            start_column,
            "start_column",
        )

    @tool(annotations=ToolAnnotations(title="Delete Sheet", destructive_hint=True))
    async def delete_sheet(
        spreadsheet_id: str, sheet: str, ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Delete a sheet tab from a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet to delete

        Returns:
            Result of the operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        with invalidating(lambda: lc.cache.mark_dirty(spreadsheet_id)):
            result = await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={"requests": [{"deleteSheet": {"sheetId": sheet_id}}]},
                )
                .execute,
                sheets_service,
            )

        return result

    @tool(annotations=ToolAnnotations(title="Delete Rows or Columns", destructive_hint=True))
    async def delete_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete rows or columns from a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to delete rows, "columns" to delete columns
            start: 0-based index of the first row or column to delete (column 0 = column A)
            end: 0-based index of the last row or column to delete (inclusive).
                If omitted, deletes only start.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start is negative or end precedes start.
        """
        return await _delete_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            "start",
            "end",
        )

    @tool(annotations=ToolAnnotations(title="Delete Rows", destructive_hint=True))
    @deprecated_tool(
        use="`delete_rows_or_columns` with `dimension='rows'` (`start_row` becomes `start`, `end_row` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def delete_rows(
        spreadsheet_id: str,
        sheet: str,
        start_row: int,
        end_row: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete rows from a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_row: 0-based index of the first row to delete
            end_row: 0-based index of the last row to delete (inclusive).
                     If omitted, deletes only start_row.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start_row is negative or end_row precedes start_row.
        """
        return await _delete_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "rows",
            start_row,
            end_row,
            "start_row",
            "end_row",
        )

    @tool(annotations=ToolAnnotations(title="Delete Columns", destructive_hint=True))
    @deprecated_tool(
        use="`delete_rows_or_columns` with `dimension='columns'` (`start_column` becomes `start`, `end_column` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def delete_columns(
        spreadsheet_id: str,
        sheet: str,
        start_column: int,
        end_column: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Delete columns from a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_column: 0-based index of the first column to delete (0 = column A)
            end_column: 0-based index of the last column to delete (inclusive).
                        If omitted, deletes only start_column.

        Returns:
            Result of the operation. Returns {"error": ...} without changing
            the sheet if start_column is negative or end_column precedes start_column.
        """
        return await _delete_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "columns",
            start_column,
            end_column,
            "start_column",
            "end_column",
        )

    @tool(
        annotations=ToolAnnotations(title="Hide or Unhide Rows or Columns", destructive_hint=True)
    )
    async def hide_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        hidden: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Hide rows or columns in a sheet from view, or unhide (show) them again.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" for rows, "columns" for columns
            start: 0-based index of the first row or column (column 0 = column A)
            end: 0-based index of the last row or column (inclusive).
                If omitted, only start.
            hidden: True (the default) hides them; False unhides previously
                hidden rows or columns.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start is negative or end precedes start.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            hidden,
            "start",
            "end",
        )

    @tool(annotations=ToolAnnotations(title="Hide Rows", destructive_hint=True))
    @deprecated_tool(
        use="`hide_rows_or_columns` with `dimension='rows'` (`start_row` becomes `start`, `end_row` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def hide_rows(
        spreadsheet_id: str,
        sheet: str,
        start_row: int,
        end_row: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Hide rows in a sheet from view.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_row: 0-based index of the first row to hide
            end_row: 0-based index of the last row to hide (inclusive).
                     If omitted, hides only start_row.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_row is negative or end_row precedes start_row.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "rows",
            start_row,
            end_row,
            True,
            "start_row",
            "end_row",
        )

    @tool(annotations=ToolAnnotations(title="Unhide Rows", destructive_hint=True))
    @deprecated_tool(
        use="`hide_rows_or_columns` with `dimension='rows', hidden=False` (`start_row` becomes `start`, `end_row` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def unhide_rows(
        spreadsheet_id: str,
        sheet: str,
        start_row: int,
        end_row: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Unhide previously hidden rows in a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_row: 0-based index of the first row to unhide
            end_row: 0-based index of the last row to unhide (inclusive).
                     If omitted, unhides only start_row.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_row is negative or end_row precedes start_row.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "rows",
            start_row,
            end_row,
            False,
            "start_row",
            "end_row",
        )

    @tool(annotations=ToolAnnotations(title="Hide Columns", destructive_hint=True))
    @deprecated_tool(
        use="`hide_rows_or_columns` with `dimension='columns'` (`start_column` becomes `start`, `end_column` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def hide_columns(
        spreadsheet_id: str,
        sheet: str,
        start_column: int,
        end_column: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Hide columns in a sheet from view.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_column: 0-based index of the first column to hide (0 = column A)
            end_column: 0-based index of the last column to hide (inclusive).
                        If omitted, hides only start_column.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_column is negative or end_column precedes start_column.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "columns",
            start_column,
            end_column,
            True,
            "start_column",
            "end_column",
        )

    @tool(annotations=ToolAnnotations(title="Unhide Columns", destructive_hint=True))
    @deprecated_tool(
        use="`hide_rows_or_columns` with `dimension='columns', hidden=False` (`start_column` becomes `start`, `end_column` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def unhide_columns(
        spreadsheet_id: str,
        sheet: str,
        start_column: int,
        end_column: int | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Unhide previously hidden columns in a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_column: 0-based index of the first column to unhide (0 = column A)
            end_column: 0-based index of the last column to unhide (inclusive).
                        If omitted, unhides only start_column.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_column is negative or end_column precedes start_column.
        """
        return await _hide_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "columns",
            start_column,
            end_column,
            False,
            "start_column",
            "end_column",
        )

    @tool(annotations=ToolAnnotations(title="Resize Rows or Columns", destructive_hint=True))
    async def resize_rows_or_columns(
        spreadsheet_id: str,
        sheet: str,
        dimension: Literal["rows", "columns"],
        start: int,
        end: int | None = None,
        pixel_size: int | None = None,
        auto_resize: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Set an explicit pixel height for rows or width for columns, or auto-fit
        them to their content.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            dimension: "rows" to resize rows (height), "columns" to resize
                columns (width)
            start: 0-based index of the first row or column to resize (column 0 = column A)
            end: 0-based index of the last row or column to resize (inclusive).
                If omitted, resizes only start.
            pixel_size: Explicit row height or column width in pixels. Mutually
                exclusive with auto_resize.
            auto_resize: If True, auto-fit to content instead of setting an
                explicit pixel_size.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start is negative, end precedes start,
            pixel_size isn't positive, or neither or both of pixel_size and
            auto_resize are given.
        """
        return await _resize_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            dimension,
            start,
            end,
            pixel_size,
            auto_resize,
            "start",
            "end",
        )

    @tool(annotations=ToolAnnotations(title="Resize Rows", destructive_hint=True))
    @deprecated_tool(
        use="`resize_rows_or_columns` with `dimension='rows'` (`start_row` becomes `start`, `end_row` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def resize_rows(
        spreadsheet_id: str,
        sheet: str,
        start_row: int,
        end_row: int | None = None,
        pixel_size: int | None = None,
        auto_resize: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Set an explicit pixel height for rows, or auto-fit them to content.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_row: 0-based index of the first row to resize
            end_row: 0-based index of the last row to resize (inclusive).
                     If omitted, resizes only start_row.
            pixel_size: Explicit row height in pixels. Mutually exclusive with auto_resize.
            auto_resize: If True, auto-fit row height to content instead of setting
                         an explicit pixel_size.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_row is negative, end_row precedes
            start_row, pixel_size isn't positive, or neither or both of
            pixel_size and auto_resize are given.
        """
        return await _resize_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "rows",
            start_row,
            end_row,
            pixel_size,
            auto_resize,
            "start_row",
            "end_row",
        )

    @tool(annotations=ToolAnnotations(title="Resize Columns", destructive_hint=True))
    @deprecated_tool(
        use="`resize_rows_or_columns` with `dimension='columns'` (`start_column` becomes `start`, `end_column` becomes `end`)",
        removed_in=_ROWS_OR_COLUMNS_REMOVED_IN,
    )
    async def resize_columns(
        spreadsheet_id: str,
        sheet: str,
        start_column: int,
        end_column: int | None = None,
        pixel_size: int | None = None,
        auto_resize: bool = False,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Set an explicit pixel width for columns, or auto-fit them to content.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            start_column: 0-based index of the first column to resize (0 = column A)
            end_column: 0-based index of the last column to resize (inclusive).
                        If omitted, resizes only start_column.
            pixel_size: Explicit column width in pixels. Mutually exclusive with auto_resize.
            auto_resize: If True, auto-fit column width to content instead of setting
                         an explicit pixel_size.

        Returns:
            Result of the batchUpdate operation. Returns {"error": ...} without
            changing the sheet if start_column is negative, end_column precedes
            start_column, pixel_size isn't positive, or neither or both of
            pixel_size and auto_resize are given.
        """
        return await _resize_dimension(
            ctx.request_context.lifespan_context,
            spreadsheet_id,
            sheet,
            "columns",
            start_column,
            end_column,
            pixel_size,
            auto_resize,
            "start_column",
            "end_column",
        )

    @tool(annotations=ToolAnnotations(title="Format Cells", destructive_hint=True))
    async def format_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        bold: bool | None = None,
        italic: bool | None = None,
        strikethrough: bool | None = None,
        font_size: int | None = None,
        font_color: dict | None = None,
        background_color: dict | None = None,
        horizontal_alignment: NullableRef = None,
        vertical_alignment: NullableRef = None,
        number_format_type: NullableRef = None,
        number_format_pattern: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply formatting to a cell range (background color, font, alignment, number format).

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to format (e.g. "A1:D5").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            bold: Set bold text
            italic: Set italic text
            strikethrough: Set strikethrough
            font_size: Font size in points
            font_color: RGB color dict, e.g. {"red": 1.0, "green": 0.0, "blue": 0.0}
            background_color: RGB color dict for cell background
            horizontal_alignment: "LEFT", "CENTER", or "RIGHT"
            vertical_alignment: "TOP", "MIDDLE", or "BOTTOM"
            number_format_type: "TEXT", "NUMBER", "PERCENT", "CURRENCY", "DATE",
                                "TIME", "DATE_TIME", "SCIENTIFIC"
            number_format_pattern: Custom number format pattern, e.g. "#,##0.00"

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        cell_format: dict[str, Any] = {}
        fields: list[str] = []

        text_format: dict[str, Any] = {}
        if bold is not None:
            text_format["bold"] = bold
        if italic is not None:
            text_format["italic"] = italic
        if strikethrough is not None:
            text_format["strikethrough"] = strikethrough
        if font_size is not None:
            text_format["fontSize"] = font_size
        if font_color is not None:
            text_format["foregroundColor"] = font_color
        if text_format:
            cell_format["textFormat"] = text_format
            # Name each text property, never the whole textFormat: that mask
            # replaces it, clearing every property the call doesn't set (#1766).
            # Sheets keeps foregroundColor and foregroundColorStyle in sync, so
            # naming foregroundColor alone also replaces a theme color (checked live).
            fields.extend(f"userEnteredFormat.textFormat.{key}" for key in text_format)

        if background_color is not None:
            cell_format["backgroundColor"] = background_color
            fields.append("userEnteredFormat.backgroundColor")

        if horizontal_alignment is not None:
            cell_format["horizontalAlignment"] = horizontal_alignment.upper()
            fields.append("userEnteredFormat.horizontalAlignment")

        if vertical_alignment is not None:
            cell_format["verticalAlignment"] = vertical_alignment.upper()
            fields.append("userEnteredFormat.verticalAlignment")

        if number_format_type is not None or number_format_pattern is not None:
            number_format: dict[str, Any] = {}
            if number_format_type is not None:
                number_format["type"] = number_format_type.upper()
            if number_format_pattern is not None:
                number_format["pattern"] = number_format_pattern
            cell_format["numberFormat"] = number_format
            fields.append("userEnteredFormat.numberFormat")

        if not fields:
            return {"error": "No formatting parameters provided"}

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # A number format changes the FORMATTED_VALUE strings sheet_data_cache holds
        # (get_multiple_spreadsheet_summary reads them); other formatting doesn't.
        invalidation = (
            invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id))
            if "numberFormat" in cell_format
            else nullcontext()
        )
        with invalidation:
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "repeatCell": {
                                    "range": grid_range,
                                    "cell": {"userEnteredFormat": cell_format},
                                    "fields": ",".join(fields),
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

    @tool(annotations=ToolAnnotations(title="Update Borders", destructive_hint=True))
    async def update_borders(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        top: dict | None = None,
        bottom: dict | None = None,
        left: dict | None = None,
        right: dict | None = None,
        inner_horizontal: dict | None = None,
        inner_vertical: dict | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply or clear borders on the edges of a cell range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to border (e.g. "A1:D5").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            top: Border spec for the top edge of the range, e.g.
                 {"style": "SOLID", "color": {"red": 0.0, "green": 0.0, "blue": 0.0}}.
                 "style" is required and must be one of "DOTTED", "DASHED", "SOLID",
                 "SOLID_MEDIUM", "SOLID_THICK", "DOUBLE", or "NONE" (clears the border).
                 "color" is an optional RGB dict. "width" is optional and deprecated
                 by the Sheets API in favor of "style", but still accepted.
            bottom: Border spec for the bottom edge, same shape as top.
            left: Border spec for the left edge, same shape as top.
            right: Border spec for the right edge, same shape as top.
            inner_horizontal: Border spec for the horizontal lines between rows
                               inside the range, same shape as top.
            inner_vertical: Border spec for the vertical lines between columns
                             inside the range, same shape as top.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        edges = {
            "top": top,
            "bottom": bottom,
            "left": left,
            "right": right,
            "innerHorizontal": inner_horizontal,
            "innerVertical": inner_vertical,
        }
        provided = {key: value for key, value in edges.items() if value is not None}
        if not provided:
            return {"error": "No border parameters provided"}

        update_borders_request: dict[str, Any] = {}
        for key, border in provided.items():
            if "style" not in border:
                return {"error": f"Border spec for '{key}' is missing required 'style' key"}
            if not isinstance(border["style"], str):
                return {"error": f"Border spec for '{key}' has a non-string 'style' value"}
            error = _enum_value_error(
                border["style"], _VALID_BORDER_STYLES, "border style", f"for '{key}'"
            )
            if error:
                return error
            update_borders_request[key] = _border_spec(border)

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error
        update_borders_request["range"] = grid_range

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"updateBorders": update_borders_request}]},
            )
            .execute,
            sheets_service,
        )

    async def add_data_validation(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        condition_type: str,
        values: list[str] | None = None,
        input_message: NullableText = None,
        strict: bool = True,
        show_custom_ui: bool = True,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error = _enum_value_error(condition_type, _VALID_CONDITION_TYPES, "condition_type")
        if error:
            return error
        normalized_type = condition_type.upper()

        error = _condition_value_count_error(normalized_type, values)
        if error:
            return error

        condition: dict[str, Any] = {"type": normalized_type}
        if values:
            # ONE_OF_RANGE's userEnteredValue must be a formula-style range reference
            # (a leading "=") or the real Sheets API rejects it with a 400 — confirmed
            # live in PR #361 review (TC-S99). Auto-prepend rather than erroring, since
            # a bare "Sheet2!A:A" (no "=") is the more natural way to write a range.
            if normalized_type == "ONE_OF_RANGE":
                condition["values"] = [
                    {"userEnteredValue": v if v.startswith("=") else f"={v}"} for v in values
                ]
            else:
                condition["values"] = [{"userEnteredValue": str(v)} for v in values]

        rule: dict[str, Any] = {
            "condition": condition,
            "strict": strict,
            "showCustomUi": show_custom_ui,
        }
        if input_message is not None:
            rule["inputMessage"] = input_message

        return await _apply_data_validation(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service, rule
        )

    # Docstring is generated from _CONDITION_SPECS (issue #751), so it can't be a
    # plain literal — assigned here, before `tool()` wraps the function, since
    # functools.wraps (inside _timed, which tool() applies) copies __doc__ at
    # wrap time; mutating it after wrapping wouldn't reach the wrapper mcp.tool()
    # actually registers.
    add_data_validation.__doc__ = _ADD_DATA_VALIDATION_DOCSTRING
    add_data_validation = tool(
        annotations=ToolAnnotations(title="Add Data Validation", destructive_hint=True)
    )(add_data_validation)

    @tool(annotations=ToolAnnotations(title="Get Data Validation", read_only_hint=True))
    async def get_data_validation(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        Read existing data validation rules for a cell range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to inspect (e.g. "A1:A100")

        Returns:
            List of {cell, rule} for every cell in the range that has a validation
            rule; cells without one are omitted. 'rule' matches the Sheets API's
            DataValidationRule shape: {condition: {type, values}, inputMessage,
            strict, showCustomUi}. Returns {"error": ...} if the sheet isn't found.
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        # Every other sheet-taking tool in this file checks existence first — this
        # one didn't, and a bad sheet name raised a raw HttpError straight through
        # to the client instead of the clean {"error": ...} its sibling
        # add_data_validation already returns (PR #361 review, TC-S100).
        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        quoted = _quote_sheet_name(sheet)
        full_range = f"{quoted}!{range}"

        result = await execute_in_thread(
            sheets_service.spreadsheets()
            .get(
                spreadsheetId=spreadsheet_id,
                ranges=[full_range],
                fields="sheets.data(startRow,startColumn,rowData.values.dataValidation)",
            )
            .execute,
            sheets_service,
        )

        sheets_data = result.get("sheets", [])
        if not sheets_data:
            return []
        grid_data_list = sheets_data[0].get("data", [])
        if not grid_data_list:
            return []
        grid_data = grid_data_list[0]

        start_row = grid_data.get("startRow", 0)
        start_col = grid_data.get("startColumn", 0)

        matches: list[dict[str, Any]] = []
        for row_offset, row in enumerate(grid_data.get("rowData", [])):
            for col_offset, cell in enumerate(row.get("values", [])):
                rule = cell.get("dataValidation")
                if rule is None:
                    continue
                row_index = start_row + row_offset
                col_index = start_col + col_offset
                cell_ref = f"{_column_index_to_letter(col_index)}{row_index + 1}"
                matches.append({"cell": cell_ref, "rule": rule})

        return matches

    @tool(annotations=ToolAnnotations(title="Clear Data Validation", destructive_hint=True))
    async def clear_data_validation(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Clear any data validation rule from a cell range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to clear (e.g. "A2:A100").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.

        Returns:
            Result of the batchUpdate operation.
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        return await _apply_data_validation(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service, None
        )

    @tool(annotations=ToolAnnotations(title="Merge Cells", destructive_hint=True))
    async def merge_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        merge_type: str = "MERGE_ALL",
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Merge a range of cells into one cell.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to merge (e.g. "A1:C3").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            merge_type: "MERGE_ALL" (default), "MERGE_COLUMNS" (merge each column
                        independently), or "MERGE_ROWS" (merge each row independently)

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # A merge clears the value of every merged cell but the top-left one.
        with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "mergeCells": {
                                    "range": grid_range,
                                    "mergeType": merge_type.upper(),
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

    @tool(annotations=ToolAnnotations(title="Unmerge Cells", destructive_hint=True))
    async def unmerge_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Unmerge all merged cells in a range.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to unmerge (e.g. "A1:C3").
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"unmergeCells": {"range": grid_range}}]},
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Freeze Rows/Columns"))
    async def freeze(
        spreadsheet_id: str,
        sheet: str,
        rows: int = 0,
        columns: int = 0,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Freeze rows and/or columns in a sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            rows: Number of rows to freeze (0 to unfreeze all rows)
            columns: Number of columns to freeze (0 to unfreeze all columns)

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "updateSheetProperties": {
                                "properties": {
                                    "sheetId": sheet_id,
                                    "gridProperties": {
                                        "frozenRowCount": rows,
                                        "frozenColumnCount": columns,
                                    },
                                },
                                "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Update Sheet Properties"))
    async def update_sheet_properties(
        spreadsheet_id: str,
        sheet: str,
        tab_color: dict | None = None,
        show_gridlines: bool | None = None,
        right_to_left: bool | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Update sheet-level display properties: tab color, gridline visibility,
        right-to-left layout.

        Note: the Sheets API does not expose row/column header visibility as a
        settable sheet property, so it isn't included here. Frozen row/column
        counts are handled separately by the freeze tool.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            tab_color: RGB color dict for the sheet tab, e.g.
                       {"red": 1.0, "green": 0.0, "blue": 0.0}. Pass {} to
                       clear the tab color back to the default.
            show_gridlines: Whether gridlines are shown in the UI. False hides them.
            right_to_left: Whether the sheet uses right-to-left layout.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found"}

        properties: dict[str, Any] = {"sheetId": sheet_id}
        fields: list[str] = []

        if tab_color is not None:
            if tab_color == {}:
                # tabColor has no explicit-presence tracking on the wire, so an
                # empty dict is indistinguishable from black (0,0,0). The newer
                # tabColorStyle field does support clearing back to the default.
                properties["tabColorStyle"] = {}
                fields.append("tabColorStyle")
            else:
                properties["tabColor"] = tab_color
                fields.append("tabColor")

        if show_gridlines is not None:
            properties["gridProperties"] = {"hideGridlines": not show_gridlines}
            fields.append("gridProperties.hideGridlines")

        if right_to_left is not None:
            properties["rightToLeft"] = right_to_left
            fields.append("rightToLeft")

        if not fields:
            return {"error": "No properties provided to update"}

        return await execute_in_thread(
            sheets_service.spreadsheets()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "updateSheetProperties": {
                                "properties": properties,
                                "fields": ",".join(fields),
                            }
                        }
                    ]
                },
            )
            .execute,
            sheets_service,
        )

    @tool(annotations=ToolAnnotations(title="Sort Range"))
    async def sort_range(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        sort_order: list[dict] | None = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Sort a range by one or more columns.

        Args:
            spreadsheet_id: The ID of the spreadsheet
            sheet: The name of the sheet
            range: A1 notation range to sort (e.g. "A2:D100").
                Every row in the range is sorted, a header row included: there
                is no header option, so start the range below any header.
                Refuses "A:B5", which Sheets would read as A5:B (row 5 onward);
                write "A1:B5" for rows 1-5.
            sort_order: List of sort specs, each with:
                        - "column_index": 0-based column index within the range
                        - "order": "ASCENDING" (default) or "DESCENDING"
                        If omitted, sorts by the first column ascending.

        Returns:
            Result of the batchUpdate operation
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        if sort_order is None:
            sort_order = [{"column_index": 0, "order": "ASCENDING"}]

        # Validated before _resolve_grid_range so a bad spec costs no sheet
        # lookup; dimensionIndex needs the range's start column, so the specs
        # themselves are built after it.
        validated_orders: list[tuple[int, str]] = []
        for i, s in enumerate(sort_order):
            if "column_index" not in s:
                return {"error": f"Sort spec at index {i} is missing required 'column_index' key"}
            if not isinstance(s["column_index"], int) or isinstance(s["column_index"], bool):
                return {"error": f"Sort spec at index {i} has a non-integer 'column_index' value"}

            order = s.get("order", "ASCENDING")
            if not isinstance(order, str):
                return {
                    "error": f"Sort spec for column_index {s['column_index']} "
                    "has a non-string 'order' value"
                }
            error = _enum_value_error(
                order, _VALID_SORT_ORDERS, "sort order", f"for column_index {s['column_index']}"
            )
            if error:
                return error

            validated_orders.append((s["column_index"], order.upper()))

        error, grid_range = await _resolve_grid_range(
            sheets_service, spreadsheet_id, sheet, range, lc.cache, lc.drive_service
        )
        if error:
            return error

        # No error means the range resolved.
        col_start = grid_range["startColumnIndex"]  # pyright: ignore[reportOptionalSubscript]
        sort_specs = [
            {"dimensionIndex": col_start + column_index, "sortOrder": order}
            for column_index, order in validated_orders
        ]

        with invalidating(lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id)):
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "sortRange": {
                                    "range": grid_range,
                                    "sortSpecs": sort_specs,
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

    @tool(annotations=ToolAnnotations(title="Add Chart", destructive_hint=True))
    async def add_chart(
        spreadsheet_id: str,
        sheet: str,
        chart_type: str,
        data_range: str,
        title: NullableText = None,
        x_axis_label: NullableText = None,
        y_axis_label: NullableText = None,
        position_x: int = 0,
        position_y: int = 0,
        width: int = 600,
        height: int = 400,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Add a chart to a Google Spreadsheet.

        Creates a chart from the specified data range with customizable type, title, and positioning.
        The chart is added as a floating element on the sheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet containing the data
            chart_type: Type of chart to create. Supported types:
                       - COLUMN: Vertical bar chart
                       - BAR: Horizontal bar chart
                       - LINE: Line chart
                       - AREA: Area chart
                       - PIE: Pie chart
                       - SCATTER: Scatter plot
                       - COMBO: Combination chart: the last series is drawn
                         as a line and every other series as columns
                       - HISTOGRAM: Histogram
            data_range: A1 notation range for chart data (e.g., 'A1:C10').
                       The first row is typically treated as headers.
                       The first column is the domain (x-axis labels) and each
                       remaining column is a series. Must name an end column:
                       a cell-to-row ('B2:5') or row-only ('1:5') range returns
                       an error. PIE needs exactly 2 columns, HISTOGRAM at
                       least 1 (no domain; every column is a series), and
                       every other type at least 2. Refuses "A:B5", which Sheets
                       would read as A5:B (row 5 onward); write "A1:B5" for
                       rows 1-5.
            title: Optional title for the chart
            x_axis_label: Optional label for the X axis (bottom axis).
                For BAR the bottom axis holds the values, so this titles the
                value axis, not the categories. Ignored for PIE and HISTOGRAM.
            y_axis_label: Optional label for the Y axis (left axis).
                For BAR the left axis holds the categories (the first column),
                so this titles them. Ignored for PIE and HISTOGRAM.
            position_x: Horizontal position offset in pixels from the top-left corner (default: 0)
            position_y: Vertical position offset in pixels from the top-left corner (default: 0)
            width: Width of the chart in pixels (default: 600)
            height: Height of the chart in pixels (default: 400)

        Returns:
            Result of the chart creation operation

        Examples:
            Create a column chart showing sales data:
            add_chart(
                spreadsheet_id="abc123",
                sheet="Sales",
                chart_type="COLUMN",
                data_range="A1:B13",
                title="Monthly Sales",
                x_axis_label="Month",
                y_axis_label="Revenue ($)"
            )

            Create a pie chart for market share:
            add_chart(
                spreadsheet_id="abc123",
                sheet="Market",
                chart_type="PIE",
                data_range="A1:B5",
                title="Market Share by Product"
            )
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        error = _enum_value_error(chart_type, _VALID_CHART_TYPES, "chart type")
        if error:
            return error
        chart_type = chart_type.upper()

        error, range_indices = _parse_a1_notation_or_error(data_range)
        if error:
            return error
        # No error means the range parsed.
        error = _chart_range_error(chart_type, data_range, range_indices)  # pyright: ignore[reportArgumentType]
        if error:
            return error

        sheet_id = await _get_sheet_id(
            sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
        )
        if sheet_id is None:
            return {"error": f"Sheet '{sheet}' not found in spreadsheet"}

        col_ranges = _per_column_ranges(sheet_id, range_indices)  # pyright: ignore[reportArgumentType]
        domain_col = col_ranges[0]
        series_cols = col_ranges[1:]

        if chart_type == "PIE":
            chart_spec: dict[str, Any] = {
                "pieChart": {
                    "legendPosition": "RIGHT_LEGEND",
                    "domain": {"sourceRange": {"sources": [domain_col]}},
                    "series": {"sourceRange": {"sources": [series_cols[0]]}},
                }
            }
            if title:
                chart_spec["title"] = title

        elif chart_type == "HISTOGRAM":
            chart_spec = {
                "histogramChart": {
                    "legendPosition": "RIGHT_LEGEND",
                    "series": [{"data": {"sourceRange": {"sources": [col]}}} for col in col_ranges],
                }
            }
            if title:
                chart_spec["title"] = title

        else:
            # BAR charts use a horizontal value axis; all other basic types use LEFT_AXIS.
            series_axis = "BOTTOM_AXIS" if chart_type == "BAR" else "LEFT_AXIS"

            def _series_entry(col, idx, total):
                entry = {
                    "series": {"sourceRange": {"sources": [col]}},
                    "targetAxis": series_axis,
                }
                # COMBO requires an explicit per-series type; default to COLUMN + LINE overlay.
                if chart_type == "COMBO":
                    entry["type"] = "LINE" if idx == total - 1 else "COLUMN"
                return entry

            chart_spec = {
                "basicChart": {
                    "chartType": chart_type,
                    "legendPosition": "RIGHT_LEGEND",
                    "axis": [],
                    "domains": [{"domain": {"sourceRange": {"sources": [domain_col]}}}],
                    "series": [
                        _series_entry(col, i, len(series_cols)) for i, col in enumerate(series_cols)
                    ],
                    "headerCount": 1,
                }
            }
            if title:
                chart_spec["title"] = title

            chart_spec["basicChart"]["axis"].append(
                {"position": "BOTTOM_AXIS", "title": x_axis_label}
                if x_axis_label
                else {"position": "BOTTOM_AXIS"}
            )
            chart_spec["basicChart"]["axis"].append(
                {"position": "LEFT_AXIS", "title": y_axis_label}
                if y_axis_label
                else {"position": "LEFT_AXIS"}
            )

        try:
            result = await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "addChart": {
                                    "chart": {
                                        "spec": chart_spec,
                                        "position": {
                                            "overlayPosition": {
                                                "anchorCell": {
                                                    "sheetId": sheet_id,
                                                    "rowIndex": 0,
                                                    "columnIndex": 0,
                                                },
                                                "offsetXPixels": position_x,
                                                "offsetYPixels": position_y,
                                                "widthPixels": width,
                                                "heightPixels": height,
                                            }
                                        },
                                    }
                                }
                            }
                        ]
                    },
                )
                .execute,
                sheets_service,
            )

            return {
                "success": True,
                "message": f"Chart '{title or chart_type}' added successfully",
                "chartId": result.get("replies", [{}])[0]
                .get("addChart", {})
                .get("chart", {})
                .get("chartId"),
                "result": result,
            }
        except Exception as e:
            return {"error": f"Failed to add chart: {e!s}"}
