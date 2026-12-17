"""A1-notation and grid-range helpers, and the argument checks the Sheets tools share.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

A1 notation helpers (`_parse_a1_notation`, `_column_index_to_letter`, etc.).
`_quote_sheet_name` quotes every tab name, never only one with non-word characters:
Sheets reads a bare range shaped like a cell reference (`Q1`, `S28`, `R1C1`) as that
cell of the first sheet, so a whole-tab read or clear of such a tab hit another tab's
cell (#1792, checked live). Build every range that names a tab through it.
"""

import re
from typing import TYPE_CHECKING, Any, Literal

from ...auth import execute_in_thread
from ..docs.indices import utf16_len

if TYPE_CHECKING:
    from ...cache import SheetStructureCache


def _quote_sheet_name(name: str) -> str:
    """Wrap a sheet name in single quotes, always, doubling any quote inside it.

    Quoting only names with non-word characters left a tab named like a cell
    reference (`Q1`, `S28`, `R1C1`) bare, and Sheets reads a bare range of that
    shape as that cell of the first sheet: a whole-tab read returned another
    tab's cell and a whole-tab clear cleared it (#1792, checked live). Sheets
    accepts a quoted name of any shape, alone or before `!`.
    """
    return "'" + name.replace("'", "''") + "'"


def _column_index_to_letter(index: int) -> str:
    """Convert 0-based column index to A1 notation letter (0='A', 25='Z', 26='AA', etc.)"""
    result = ""
    while index >= 0:
        result = chr(index % 26 + ord("A")) + result
        index = index // 26 - 1
    return result


def _letter_to_column_index(letter: str) -> int:
    """Convert A1 notation letter to 0-based column index ('A'=0, 'Z'=25, 'AA'=26, etc.)"""
    result = 0
    for char in letter.upper():
        result = result * 26 + (ord(char) - ord("A") + 1)
    return result - 1


def _utf16_len(text: str) -> int:
    """UTF-16 code units a string occupies. Sheets API TextFormatRun.startIndex
    counts UTF-16 code units, not Python code points — an astral-plane character
    (most emoji, some CJK/math symbols) is one Python str character but a 2-unit
    surrogate pair, the same accounting the Docs API tools use for their own
    startIndex/endIndex fields — delegates to utf16_len (tools/docs/indices.py)
    rather than duplicating its per-character logic."""
    return utf16_len(text)


# Sheets' grid limits: 10 million cells and 18,278 columns (column ZZZ) per
# spreadsheet. No sheet can have a row past _MAX_ROWS, so a bound beyond either
# limit is rejected locally instead of reaching the API as a raw HttpError.
_MAX_COLUMNS = 18278
_MAX_COLUMN_LETTERS = len(_column_index_to_letter(_MAX_COLUMNS - 1))  # "ZZZ"
_MAX_ROWS = 10_000_000

# One grammar, one capture group per bound per alternative, so the shape check
# and the bound extraction can't drift apart (#955). Python's `re` forbids
# reusing a group name across alternatives, hence the per-alternative names;
# _parse_a1_notation folds them back into four bounds.
_A1_PATTERN = re.compile(
    # Cell, optionally to a cell (A1:B2), a column (A1:B), or a row (A1:5).
    r"(?P<cell_col>[A-Z]+)(?P<cell_row>[0-9]+)"
    r"(?::(?:(?P<cell_end_col>[A-Z]+)(?P<cell_end_row>[0-9]+)?|(?P<cell_end_row_only>[0-9]+)))?"
    # Column, optionally to a column (A:B).
    r"|(?P<col>[A-Z]+)(?::(?P<col_end>[A-Z]+))?"
    # Row, optionally to a row (1:5).
    r"|(?P<row>[0-9]+)(?::(?P<row_end>[0-9]+))?",
    re.ASCII | re.IGNORECASE,
)
_A1_END_GROUPS = ("cell_end_col", "cell_end_row", "cell_end_row_only", "col_end", "row_end")


def _a1_column_index(letters: str, range_str: str) -> int:
    """0-based column index for A1 letters, rejecting columns past ZZZ.

    _MAX_COLUMNS is exactly the count of 1- to 3-letter columns, so the
    letter count is the whole bound, and a huge letter run is never converted.
    """
    if len(letters) > _MAX_COLUMN_LETTERS:
        raise ValueError(f"Invalid A1 notation: column is beyond ZZZ: {range_str!r}")
    return _letter_to_column_index(letters)


def _a1_row_number(digits: str, range_str: str) -> int:
    """1-based row number for A1 digits, rejecting 0 and rows past _MAX_ROWS."""
    # Checked on length first: int() refuses a string over 4300 digits with a
    # ValueError that lacks the "Invalid A1 notation" prefix.
    significant = digits.lstrip("0")
    if len(significant) > len(str(_MAX_ROWS)) or (significant and int(significant) > _MAX_ROWS):
        raise ValueError(f"Invalid A1 notation: row is beyond {_MAX_ROWS:,}: {range_str!r}")
    if not significant:
        raise ValueError(f"Invalid A1 notation: row must be 1 or greater: {range_str!r}")
    return int(significant)


def _parse_a1_notation(range_str: str) -> dict[str, int]:
    """
    Parse A1 notation range to row/column indices.

    Accept a cell (A1), column (A), or row (1); cell-to-cell (A1:B2),
    column-to-column (A:B), row-to-row (1:2), and cell-to-column/row
    (B2:D or B2:5) ranges. Letters and digits must be ASCII; letters
    are case-insensitive. Both bounds are required when a colon is present.

    Returns a dict with applicable keys: startRowIndex, endRowIndex,
    startColumnIndex, endColumnIndex. Not all keys present for all formats.
    Open-ended ranges (e.g. "B2:D") omit endRowIndex so the API treats them
    as extending to the last row of the sheet.

    Raises ValueError, always prefixed "Invalid A1 notation", for:
    - an empty string;
    - a malformed shape: a dangling colon ("A1:", ":B5"), mismatched bounds
      ("A:5", "A:B5", "1:B"), a sheet prefix ("Sheet1!A1"), or anything
      else outside the grammar above;
    - a non-ASCII letter or digit ("ß1", "ﬀ1", "\\u212a1" (Kelvin sign),
      "A\\u0661"), even where Unicode case folding would match ASCII;
    - a row number below 1 ("A0");
    - a column past ZZZ or a row past 10,000,000 (Sheets' grid limits);
    - an end bound at or before its start bound ("A5:A2", "A5:A4").
    Each of these would otherwise reach the Sheets API as a raw HttpError
    instead of the local {"error": ...} every call site returns on a
    ValueError from this function (issue #747 QA round 1).

    "A:B5" is deliberately stricter than the Sheets values API, which accepts
    it as "A5:B" (row 5 onward). A caller writing it most likely means rows
    1-5, and a destructive GridRange tool (sort_range, merge_cells) acting on
    rows 5 onward is worse than an error (#987).
    """
    if not range_str:
        raise ValueError("Invalid A1 notation: empty string")

    match = _A1_PATTERN.fullmatch(range_str)
    if not match:
        raise ValueError(f"Invalid A1 notation: {range_str!r}")
    groups = match.groupdict()
    start_col = groups["cell_col"] or groups["col"]
    start_row = groups["cell_row"] or groups["row"]
    end_col = groups["cell_end_col"] or groups["col_end"]
    end_row = groups["cell_end_row"] or groups["cell_end_row_only"] or groups["row_end"]
    # Every alternative's optional tail starts with the colon, so any end
    # bound present means a colon was matched, and vice versa.
    has_colon = any(groups[name] for name in _A1_END_GROUPS)

    result = {}

    if start_col:
        result["startColumnIndex"] = _a1_column_index(start_col, range_str)
    if start_row:
        result["startRowIndex"] = _a1_row_number(start_row, range_str) - 1  # API is 0-based
    if end_col:
        result["endColumnIndex"] = _a1_column_index(end_col, range_str) + 1  # exclusive
    elif start_col and not has_colon:
        # Single cell or bare column — close the range to one column
        result["endColumnIndex"] = result["startColumnIndex"] + 1
    if end_row:
        result["endRowIndex"] = _a1_row_number(end_row, range_str)  # already exclusive
    elif start_row and not has_colon:
        # Single cell or bare row — close the range to one row
        result["endRowIndex"] = result["startRowIndex"] + 1

    if "endRowIndex" in result and result["endRowIndex"] <= result.get("startRowIndex", 0):
        raise ValueError(f"Invalid A1 notation: end row precedes start row: {range_str!r}")
    if "endColumnIndex" in result and result["endColumnIndex"] <= result.get("startColumnIndex", 0):
        raise ValueError(f"Invalid A1 notation: end column precedes start column: {range_str!r}")

    return result


def _parse_a1_notation_or_error(
    range_str: str,
) -> tuple[dict[str, Any] | None, dict[str, int] | None]:
    """Same as _parse_a1_notation, but returns (error, None) on invalid input
    instead of raising, matching this codebase's established error-or-None
    convention (_enum_value_error, _resolve_end_index_or_error below)
    instead of requiring every call site to wrap this in its own
    try/except ValueError (issue #747 QA round 1).

    Returns (None, indices) on success, or (error, None) on failure.
    """
    try:
        return None, _parse_a1_notation(range_str)
    except ValueError as e:
        return {"error": str(e)}, None


async def _find_sheet_properties(
    sheets_service: Any,
    spreadsheet_id: str,
    match_key: Literal["title", "sheetId"],
    match_value: Any,
) -> dict[str, Any] | None:
    """Fetch spreadsheet metadata and return the properties dict of the one
    sheet whose match_key equals match_value, or None if no sheet matches.

    Shared by _get_sheet_id (match_key="title") and _get_sheet_index
    (match_key="sheetId") — both used to independently fetch spreadsheet
    metadata and linear-scan for a match, which meant issue #384's "let
    exceptions propagate instead of swallowing to None" fix had to be
    applied twice (#391 caught _get_sheet_index missing it). A transient API
    failure (rate limit, timeout, auth hiccup) propagates as an exception
    here instead of being swallowed into None, so callers don't misreport
    it as "not found" (#384/#391, now enforced in one place — #442).

    match_key is indexed with `properties[match_key]`, not `.get()` — a
    sheet whose properties genuinely lack the field raises KeyError rather
    than being silently treated as "no match," preserving the same
    raise-on-missing-field guarantee #384/#391 established for the original
    bracket-access code this replaced (PR #754 review round 1).
    """
    spreadsheet = await execute_in_thread(
        sheets_service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets.properties(title,sheetId,index)")
        .execute,
        sheets_service,
    )
    for sheet in spreadsheet.get("sheets", []):
        properties = sheet["properties"]
        if properties[match_key] == match_value:
            return properties
    return None


async def _get_sheet_id(
    sheets_service: Any,
    spreadsheet_id: str,
    sheet_name: str,
    cache: "SheetStructureCache | None" = None,
    drive_service: Any = None,
) -> int | None:
    """Return the numeric sheet ID for sheet_name, or None if not found.

    None means the sheet genuinely doesn't exist among the spreadsheet's
    sheets. See _find_sheet_properties for the exception-propagation
    behavior (issue #384) shared with _get_sheet_index.
    """
    if cache is not None:
        from ...cache import fetch_sheets

        sheets = await fetch_sheets(sheets_service, spreadsheet_id, cache, drive_service)
        for s in sheets:
            if s.title == sheet_name:
                return s.sheet_id
        # Sheet not in cache — mark dirty in case structure changed
        cache.mark_dirty(spreadsheet_id)
        return None

    properties = await _find_sheet_properties(
        sheets_service, spreadsheet_id, match_key="title", match_value=sheet_name
    )
    return properties["sheetId"] if properties else None


async def _get_sheet_index(sheets_service: Any, spreadsheet_id: str, sheet_id: int) -> int | None:
    """Return the current 0-based tab position of sheet_id, or None if not found.

    None means the sheet genuinely doesn't exist among the spreadsheet's
    sheets. See _find_sheet_properties for the exception-propagation
    behavior (issue #391, mirroring #384) shared with _get_sheet_id.
    """
    properties = await _find_sheet_properties(
        sheets_service, spreadsheet_id, match_key="sheetId", match_value=sheet_id
    )
    return properties["index"] if properties else None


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
