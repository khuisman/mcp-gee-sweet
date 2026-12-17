"""Sheets data validation tools: add, get and clear a data validation rule on a range."""

import textwrap
from itertools import groupby
from typing import Any, NamedTuple

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ..params import NullableText
from .helpers import (
    _column_index_to_letter,
    _enum_value_error,
    _get_sheet_id,
    _quote_sheet_name,
    _resolve_grid_range,
)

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


def register(tool):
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
