import logging
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any, Literal

from googleapiclient.errors import HttpError
from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from ...cache import SheetInfo, check_source, fetch_sheets
from ...deprecation import deprecated_tool
from ...http_transport import invalidating
from ...local_files import check_write
from ..concurrency import gather_with_fallback, report_progress_safe
from ..params import NullableRef, NullableText
from ..response_limits import enforce_response_size_cap, write_capped_result_to_disk
from .helpers import (
    _column_index_to_letter,
    _get_sheet_id,
    _parse_a1_notation_or_error,
    _quote_sheet_name,
    _utf16_len,
)

logger = logging.getLogger(__name__)


async def _execute_or_error(
    func, service, invalidate: Callable[[], None] | None = None
) -> tuple[dict[str, Any] | None, Any]:
    """Runs execute_in_thread(func, service) and returns (error, result): a clean
    {"error": ...} dict on HttpError instead of letting it propagate uncaught, or
    (None, result) on success — matching this codebase's established error-or-None
    convention (_parse_a1_notation_or_error, _resolve_grid_range) instead of
    duplicating try/except HttpError at every call site in this file that hands a
    raw caller-supplied range/request straight to the Sheets API with no local
    validation (issue #757).

    A write passes `invalidate`, its cache invalidation, which runs through
    `invalidating`: on success, on a failure that may have landed (a 5xx, a timeout),
    on a cancellation, and again when an abandoned request lands, but not on a 4xx,
    which ran nothing (#1265). The HttpError is caught outside that block, so
    `invalidating` sees it before it becomes an error dict."""
    try:
        with invalidating(invalidate) if invalidate is not None else nullcontext():
            return None, await execute_in_thread(func, service)
    except HttpError as e:
        return {"error": str(e)}, None


# Cell count turned out not to predict response size at all: a live test found a
# 26,000-cell *blank* range (a fresh sheet's default 1000x26 padding) returns almost
# nothing — Sheets omits rowData entirely for cells with no explicit formatting. A
# range with real formatting applied (bold, background, number format) costs roughly
# 700-780 bytes/cell instead, consistent with issue #235's own numbers (150 cells ->
# ~107KB, ~713 bytes/cell). Explicit per-cell CellFormat data is what's expensive, not
# the range's raw dimensions, and we can't know how formatted a range is without
# fetching it — so this checks the *actual* serialized response after the fetch, not
# an estimate beforehand. See docs/decisions/decision-grid-data-size-cap.md and
# docs/decisions/decision-response-size-cap-generalization.md for the full live-tested
# numbers behind the shared MAX_TOOL_RESPONSE_CHARS cap (response_limits.py).


def _build_rich_text_cell(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a Sheets API CellData dict from a list of {"text", "hyperlink"} runs.

    startIndex is UTF-16 code units per the Sheets API spec (confirmed via the
    API reference), not Python string length — see _utf16_len.
    """
    text_parts = []
    text_format_runs = []
    offset = 0
    has_hyperlink = False
    for run in runs:
        text = run.get("text", "")
        text_parts.append(text)
        run_format: dict[str, Any] = {}
        hyperlink = run.get("hyperlink")
        if hyperlink:
            run_format["link"] = {"uri": hyperlink}
            has_hyperlink = True
        entry: dict[str, Any] = {"format": run_format}
        if offset > 0:
            entry["startIndex"] = offset
        text_format_runs.append(entry)
        offset += _utf16_len(text)

    cell: dict[str, Any] = {
        "userEnteredValue": {"stringValue": "".join(text_parts)},
        "textFormatRuns": text_format_runs,
    }
    if has_hyperlink:
        cell["userEnteredFormat"] = {"hyperlinkDisplayType": "LINKED"}
    return cell


# get_sheet_data's value_render, as the Sheets API's valueRenderOption (#1526).
_VALUE_RENDER_OPTIONS = {
    "formatted": "FORMATTED_VALUE",
    "unformatted": "UNFORMATTED_VALUE",
    "formula": "FORMULA",
}

# get_sheet_formulas, folded into get_sheet_data(value_render="formula") (#1526), goes
# in the next feature release, per docs/design.md "Renaming or Removing a Tool".
_GET_SHEET_FORMULAS_REMOVED_IN = "the next feature release"


def register(tool):
    @tool(annotations=ToolAnnotations(title="Get Sheet Data", read_only_hint=True), default=True)
    async def get_sheet_data(
        spreadsheet_id: str,
        sheet: str,
        range: NullableRef = None,
        include_grid_data: bool = False,
        local_path: NullableRef = None,
        value_render: Literal["formatted", "unformatted", "formula"] = "formatted",
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Get data from a specific sheet in a Google Spreadsheet: its values, as
        displayed or unformatted, or its formulas.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            range: Optional cell range in A1 notation (e.g., 'A1:C10'). If not provided, gets all data.
                With include_grid_data=True and no range, the used range is auto-detected (see below)
                rather than fetching the sheet's full padded grid.
            include_grid_data: If True, includes cell formatting and other metadata in the response.
                Note: Setting this to True will significantly increase the response size and token usage
                when parsing the response, as it includes detailed cell formatting information —
                densely formatted cells serialize to hundreds of bytes each.
                If range is omitted, the actual used range is auto-detected first (one extra lightweight
                values-only request) and formatting is fetched only for that — sheets default to a padded
                1000x26 grid regardless of actual content, and fetching per-cell formatting for the full
                padded grid instead of just your data can produce a response large enough to break the
                client connection.
                Default is False (returns values only, more efficient).
                Raises ValueError if the actual response size exceeds a safety cap (set by the
                server's MAX_TOOL_RESPONSE_CHARS —
                raise it to match a higher MAX_MCP_OUTPUT_TOKENS in your MCP client) and
                local_path is not set — narrow the range, retry, or pass local_path to
                bypass the cap entirely.
            local_path: Optional local filesystem path (file or directory) to write the result
                to instead of returning it inline. Bypasses the include_grid_data response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced. In a directory the file is
                named '<sheet>_data.json', or '<sheet>_<value_render>_data.json' for
                'unformatted' or 'formula'.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's — over SSE that's only useful if the
                path is on a volume the caller can also reach; for stdio it's the same machine.
            value_render: How each cell's value is returned when include_grid_data is False:
                'formatted' (default) as displayed in the sheet, e.g. "$1,234.50" or "3/14/2026";
                'unformatted' as the underlying value, e.g. 1234.5, with dates and times
                as serial numbers; 'formula' as the cell's formula (e.g. "=SUM(A1:A3)"),
                or its underlying (unformatted) value for a cell without one, e.g. 1234.5
                rather than "$1,234.50", with dates and times as serial numbers.
                Ignored with include_grid_data=True,
                whose grid already carries each cell's formula (userEnteredValue),
                underlying value (effectiveValue) and displayed text (formattedValue).

        Returns:
            Grid data structure with either full metadata or just values from Google Sheets API,
            depending on include_grid_data parameter. Without include_grid_data,
            valueRanges[0].range is the range Sheets read, as Sheets writes it: a
            plain tab name bare (Sales!A1:Z1000), one that needs quotes quoted
            ('Q1'!A1:Z1000, 'My Data'!A1:B2). If local_path is set, returns
            {local_path, spreadsheet_id, sheet, range, bytes_written} instead, plus
            value_render when include_grid_data is False; range there is that same
            range, or with include_grid_data the range requested, its tab name
            always quoted.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        sheets_service = ctx.request_context.lifespan_context.sheets_service

        quoted = _quote_sheet_name(sheet)

        # `range`/`quoted` below are raw caller-supplied strings (A1/R1C1/named-range —
        # unlike the tools that call _parse_a1_notation_or_error, pre-validating here
        # would incorrectly reject a named range, which this parameter also legitimately
        # accepts) handed straight to the API with no local validation, so every call
        # below goes through _execute_or_error rather than execute_in_thread directly —
        # a malformed value (or a nonexistent `sheet`) otherwise reaches the caller as a
        # raw HttpError instead of the {"error": ...} shape every other validation
        # failure in these tools returns (issue #757).
        if include_grid_data and not range:
            # Auto-detect the used range so we don't fetch formatting for the sheet's full
            # padded grid (often 1000x26 by default, regardless of actual content) — issue #235.
            error, values_result = await _execute_or_error(
                sheets_service.spreadsheets()
                .values()
                .get(spreadsheetId=spreadsheet_id, range=quoted)
                .execute,
                sheets_service,
            )
            if error:
                return error
            values = values_result.get("values", [])
            if values:
                last_col_index = max(len(row) for row in values) - 1
                range = f"A1:{_column_index_to_letter(max(last_col_index, 0))}{len(values)}"
            else:
                range = "A1"

        full_range = f"{quoted}!{range}" if range else quoted

        if include_grid_data:
            error, result = await _execute_or_error(
                sheets_service.spreadsheets()
                .get(spreadsheetId=spreadsheet_id, ranges=[full_range], includeGridData=True)
                .execute,
                sheets_service,
            )
            if error:
                return error
            # Cell count doesn't predict response size — a blank padded range costs almost
            # nothing, a densely formatted one can blow past a client's size limit even at a
            # modest cell count (issue #235). Check the real serialized size, not an estimate.
            if not local_path:
                enforce_response_size_cap(
                    result,
                    tool_name="get_sheet_data(include_grid_data=True)",
                    hint="Densely formatted cells serialize to ~700+ bytes each, so even a "
                    "modest range can produce a response large enough to break the client "
                    "connection. Narrow the range. ",
                )
        else:
            # The API's own default is FORMATTED_VALUE, so the default call sends the
            # same request it always has.
            render_kwargs = (
                {}
                if value_render == "formatted"
                else {"valueRenderOption": _VALUE_RENDER_OPTIONS[value_render]}
            )
            error, values_result = await _execute_or_error(
                sheets_service.spreadsheets()
                .values()
                .get(spreadsheetId=spreadsheet_id, range=full_range, **render_kwargs)
                .execute,
                sheets_service,
            )
            if error:
                return error
            # Echo the range Sheets says it read, not the one sent: every tab name
            # goes out quoted (#1792), and Sheets writes a plain one bare
            # (`Sales!A1:B2`), as update_cells and clear_values report it.
            full_range = values_result.get("range", full_range)
            result = {
                "spreadsheetId": spreadsheet_id,
                "valueRanges": [{"range": full_range, "values": values_result.get("values", [])}],
            }

        if local_path:
            # A rendering other than the default gets its own file name and says so in
            # the manifest, so a formula dump doesn't replace a values dump of the same
            # sheet (PR #1544 QA round 1). The grid ignores value_render.
            rendered = None if include_grid_data else value_render
            suffix = "" if rendered in (None, "formatted") else f"_{rendered}"
            manifest_extra: dict[str, Any] = {
                "spreadsheet_id": spreadsheet_id,
                "sheet": sheet,
                "range": full_range,
            }
            if rendered is not None:
                manifest_extra["value_render"] = rendered
            return await write_capped_result_to_disk(
                result,
                local_path,
                default_filename=f"{sheet}{suffix}_data.json",
                manifest_extra=manifest_extra,
            )

        return result

    # Out of `default`: get_sheet_data(value_render="formula") replaces it there (#1526).
    @tool(annotations=ToolAnnotations(title="Get Sheet Formulas", read_only_hint=True))
    @deprecated_tool(
        use=(
            "`get_sheet_data` with `value_render='formula'` (it returns "
            "`{spreadsheetId, valueRanges: [{range, values}]}`, so the formulas this "
            "tool returned are in its `valueRanges[0].values`)"
        ),
        removed_in=_GET_SHEET_FORMULAS_REMOVED_IN,
    )
    async def get_sheet_formulas(
        spreadsheet_id: str, sheet: str, range: NullableRef = None, ctx: ToolContext = INJECTED
    ) -> list[list[Any]] | dict[str, Any]:
        """
        Get formulas from a specific sheet in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            range: Optional cell range in A1 notation (e.g., 'A1:C10'). If not provided, gets all formulas from the sheet.

        Returns:
            A 2D array of the sheet formulas, or {"error": ...} if the range is
            rejected by the Sheets API.
        """
        sheets_service = ctx.request_context.lifespan_context.sheets_service

        quoted = _quote_sheet_name(sheet)
        full_range = f"{quoted}!{range}" if range else quoted

        error, result = await _execute_or_error(
            sheets_service.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=full_range, valueRenderOption="FORMULA")
            .execute,
            sheets_service,
        )
        if error:
            return error

        return result.get("values", [])

    @tool(annotations=ToolAnnotations(title="Get Multiple Sheet Data", read_only_hint=True))
    async def get_multiple_sheet_data(
        queries: list[dict[str, str]], local_path: NullableRef = None, ctx: ToolContext = INJECTED
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        Get data from multiple specific ranges in Google Spreadsheets.

        Queries fetch concurrently rather than one at a time. If the caller supplied
        a progressToken, a `notifications/progress` update is sent as each query
        finishes.

        Args:
            queries: A list of dictionaries, each specifying a query.
                     Each dictionary must have 'spreadsheet_id' and 'sheet' keys.
                     'range' is optional; omitting it returns the entire sheet.
                     Example: [{'spreadsheet_id': 'abc', 'sheet': 'Sheet1', 'range': 'A1:B5'},
                               {'spreadsheet_id': 'xyz', 'sheet': 'Data'}]
            local_path: Optional local filesystem path (file or directory) to write the
                result to instead of returning it inline. Bypasses the response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's.

        Returns:
            A list of dictionaries, each containing the original query parameters
            and the fetched 'data' or an 'error'. Raises ValueError if the response
            exceeds a safety cap (set by the server's MAX_TOOL_RESPONSE_CHARS) and local_path is not
            set — split into fewer queries per call,
            or pass local_path. If local_path is set, returns
            {local_path, query_count, bytes_written} instead.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        sheets_service = ctx.request_context.lifespan_context.sheets_service

        total = len(queries)
        completed = [0]

        async def _fetch_one(query: dict[str, str]) -> dict[str, Any]:
            # The whole body (including the query.get() calls) runs inside this
            # try/except — a malformed entry (e.g. not a dict) raises from those very
            # first attribute accesses, before reaching the validation-failure branch
            # below (QA review, PR #758, finding #1).
            spreadsheet_id = None
            sheet = None
            had_error = False
            try:
                spreadsheet_id = query.get("spreadsheet_id")
                sheet = query.get("sheet")
                range_str = query.get("range")

                if not all([spreadsheet_id, sheet]):
                    had_error = True
                    item_result = {
                        **query,
                        "error": "Missing required keys (spreadsheet_id, sheet)",
                    }
                else:
                    quoted = _quote_sheet_name(str(sheet))
                    full_range = f"{quoted}!{range_str}" if range_str else quoted
                    api_result = await execute_in_thread(
                        sheets_service.spreadsheets()
                        .values()
                        .get(spreadsheetId=spreadsheet_id, range=full_range)
                        .execute,
                        sheets_service,
                    )
                    item_result = {**query, "data": api_result.get("values", [])}
            except Exception as e:
                had_error = True
                # `query` may not even be a dict (e.g. a malformed entry raised from
                # the .get() calls above) — spreading it into the result would itself
                # raise, so echo it as `entry` instead of trying to preserve its
                # original key shape (QA review, PR #758, finding #1).
                item_result = (
                    {**query, "error": str(e)}
                    if isinstance(query, dict)
                    else {"entry": query, "error": str(e)}
                )

            # Reported here, inside the per-item coroutine, so updates stream in as
            # each concurrent fetch finishes rather than arriving in one burst after
            # asyncio.gather resolves — see #316/#319's original rationale, extended
            # to this tool by #355. `had_error` (not `"error" in item_result`) drives
            # the outcome label — a genuinely successful query whose own input dict
            # happened to carry a stray "error" key (e.g. a resubmitted prior-failure
            # entry) must not be misreported (QA review, PR #758, finding #4).
            completed[0] += 1
            outcome = "error" if had_error else "ok"
            await report_progress_safe(
                ctx,
                completed[0],
                total,
                f"{spreadsheet_id}/{sheet}: {outcome}",
                f"{spreadsheet_id}/{sheet}",
            )
            return item_result

        def _fetch_fallback(q: dict[str, str], exc: BaseException) -> dict[str, Any]:
            return (
                {**q, "error": str(exc)} if isinstance(q, dict) else {"entry": q, "error": str(exc)}
            )

        results = await gather_with_fallback(queries, _fetch_one, _fetch_fallback)

        if local_path:
            return await write_capped_result_to_disk(
                results,
                local_path,
                default_filename="multiple_sheet_data.json",
                manifest_extra={"query_count": len(queries)},
            )

        enforce_response_size_cap(results, tool_name="get_multiple_sheet_data")
        return results

    @tool(
        annotations=ToolAnnotations(title="Get Multiple Spreadsheet Summary", read_only_hint=True)
    )
    async def get_multiple_spreadsheet_summary(
        spreadsheet_ids: list[str],
        rows_to_fetch: int = 5,
        local_path: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        Get a summary of multiple Google Spreadsheets, including sheet names,
        headers, and the first few rows of data for each sheet.

        Spreadsheets summarize concurrently rather than one at a time. If the caller
        supplied a progressToken, a `notifications/progress` update is sent as each
        summary finishes.

        Args:
            spreadsheet_ids: A list of spreadsheet IDs to summarize.
            rows_to_fetch: The number of rows (including header) to fetch for the summary (default: 5).
            local_path: Optional local filesystem path (file or directory) to write the
                result to instead of returning it inline. Bypasses the response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's.

        Returns:
            A list of dictionaries, each representing a spreadsheet summary.
            Includes spreadsheet title, sheet summaries (title, headers, first rows), or an error.
            Results are cached; call refresh_cache(spreadsheet_id=<id>) to invalidate,
            or refresh_cache() to clear all caches. Raises ValueError if the response
            exceeds a safety cap (set by the server's MAX_TOOL_RESPONSE_CHARS) and local_path is not
            set — summarize fewer spreadsheets per
            call, lower rows_to_fetch, or pass local_path. If local_path is set, returns
            {local_path, spreadsheet_count, bytes_written} instead.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service
        drive_service = lc.drive_service
        data_cache = lc.sheet_data_cache
        structure_cache = lc.cache

        total = len(spreadsheet_ids)
        completed = [0]

        async def _summarize_one(spreadsheet_id: str) -> dict[str, Any]:
            summary_data = {
                "spreadsheet_id": spreadsheet_id,
                "title": None,
                "sheets": [],
                "error": None,
            }
            try:
                # One check for the whole spreadsheet, structure and every sheet's
                # data: the head revision is a file-level property, identical for
                # every tab at a given instant. A per-sheet refetch (QA finding,
                # #183) bought a race-window benefit (catching an edit
                # mid-request) too marginal to justify N redundant Drive API calls
                # per spreadsheet as sheet count grows.
                source = await check_source(drive_service, spreadsheet_id)
                cached_sheets = cached_title = None
                if source.servable:
                    cached_sheets = structure_cache.get_sheets(
                        spreadsheet_id, current_version=source.version
                    )
                    cached_title = structure_cache.get_title(
                        spreadsheet_id, current_version=source.version
                    )

                if cached_sheets is not None and cached_title is not None:
                    sheet_infos = cached_sheets
                    summary_data["title"] = cached_title
                else:
                    # Snapshotted before the API await so store() can detect a
                    # concurrent mark_dirty() (e.g. refresh_cache()) landing mid-fetch
                    # and skip overwriting it — see snapshot_epoch()'s docstring.
                    structure_epoch = structure_cache.snapshot_epoch()
                    spreadsheet = await execute_in_thread(
                        sheets_service.spreadsheets()
                        .get(
                            spreadsheetId=spreadsheet_id,
                            fields="properties.title,sheets(properties(title,sheetId))",
                        )
                        .execute,
                        sheets_service,
                    )
                    title = spreadsheet.get("properties", {}).get("title", "Unknown Title")
                    summary_data["title"] = title
                    sheet_infos = [
                        SheetInfo(
                            title=s["properties"]["title"],
                            sheet_id=s["properties"]["sheetId"],
                        )
                        for s in spreadsheet.get("sheets", [])
                        if s.get("properties", {}).get("title")
                    ]
                    if source.storable:
                        structure_cache.store(
                            spreadsheet_id,
                            sheet_infos,
                            title=title,
                            source_version=source.version,
                            epoch=structure_epoch,
                        )

                # Kept sequential within a spreadsheet — modest sheet counts don't
                # justify nested gather complexity, and it keeps sheet_summaries
                # trivially ordered to match sheet_infos.
                sheet_summaries = []
                for sheet_info in sheet_infos:
                    sheet_summary = {
                        "title": sheet_info.title,
                        "sheet_id": sheet_info.sheet_id,
                        "headers": [],
                        "first_rows": [],
                        "error": None,
                    }

                    cached = (
                        data_cache.get(
                            spreadsheet_id,
                            sheet_info.sheet_id,
                            rows_to_fetch,
                            current_version=source.version,
                        )
                        if source.servable
                        else None
                    )
                    if cached is not None:
                        sheet_summary["headers"] = cached["headers"]
                        sheet_summary["first_rows"] = cached["first_rows"]
                        sheet_summaries.append(sheet_summary)
                        continue

                    try:
                        max_row = max(1, rows_to_fetch)
                        range_to_get = f"{_quote_sheet_name(sheet_info.title)}!A1:{max_row}"
                        data_epoch = data_cache.snapshot_epoch()
                        result = await execute_in_thread(
                            sheets_service.spreadsheets()
                            .values()
                            .get(spreadsheetId=spreadsheet_id, range=range_to_get)
                            .execute,
                            sheets_service,
                        )
                        values = result.get("values", [])
                        headers = values[0] if values else []
                        first_rows = values[1:max_row] if len(values) > 1 else []
                        sheet_summary["headers"] = headers
                        sheet_summary["first_rows"] = first_rows
                        if source.storable:
                            data_cache.store(
                                spreadsheet_id,
                                sheet_info.sheet_id,
                                headers,
                                first_rows,
                                rows_to_fetch,
                                source_version=source.version,
                                epoch=data_epoch,
                            )
                    except Exception as sheet_e:
                        sheet_summary["error"] = (
                            f"Error fetching data for sheet {sheet_info.title}: {sheet_e}"
                        )

                    sheet_summaries.append(sheet_summary)

                summary_data["sheets"] = sheet_summaries

            except Exception as e:
                summary_data["error"] = f"Error fetching spreadsheet {spreadsheet_id}: {e}"

            # Reported here, inside the per-item coroutine, so updates stream in as
            # each concurrent summary finishes rather than arriving in one burst
            # after asyncio.gather resolves — see #316/#319's original rationale,
            # extended to this tool by #355. Checks every per-sheet error too, not
            # just the whole-spreadsheet fetch error — a spreadsheet whose title/
            # sheet-list fetch succeeds but where one sheet's data fetch fails must
            # still report outcome="error" (QA review, PR #758, finding #2).
            completed[0] += 1
            had_sheet_error = any(s["error"] for s in summary_data["sheets"])
            outcome = "error" if (summary_data["error"] or had_sheet_error) else "ok"
            await report_progress_safe(
                ctx, completed[0], total, f"{spreadsheet_id}: {outcome}", spreadsheet_id
            )

            return summary_data

        def _summary_fallback(sid: str, exc: BaseException) -> dict[str, Any]:
            return {
                "spreadsheet_id": sid,
                "title": None,
                "sheets": [],
                "error": f"Error fetching spreadsheet {sid}: {exc}",
            }

        summaries = await gather_with_fallback(spreadsheet_ids, _summarize_one, _summary_fallback)

        if local_path:
            return await write_capped_result_to_disk(
                summaries,
                local_path,
                default_filename="multiple_spreadsheet_summary.json",
                manifest_extra={"spreadsheet_count": len(spreadsheet_ids)},
            )

        enforce_response_size_cap(summaries, tool_name="get_multiple_spreadsheet_summary")
        return summaries

    @tool(annotations=ToolAnnotations(title="Find Cells", read_only_hint=True), default=True)
    async def find_in_spreadsheet(
        spreadsheet_id: str,
        query: str,
        sheet: NullableText = None,
        case_sensitive: bool = False,
        max_results: int = 50,
        local_path: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        """
        Find cells containing a specific value in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            query: The text to search for in cell values
            sheet: Optional sheet name to search in. If not provided, searches all sheets.
            case_sensitive: Whether the search should be case-sensitive (default False)
            max_results: Maximum number of results to return (default 50)
            local_path: Optional local filesystem path (file or directory) to write the
                result to instead of returning it inline. Bypasses the response-size cap.
                A path ending in '/' is a directory, created if missing. A file in place
                of a parent directory, or at a path ending in '/', raises ValueError; an
                existing file at a plain file path is replaced.
                Same caveat as download_file/download_folder: this path is resolved on the
                *server's* filesystem, not the caller's.

        Returns:
            List of found cells with their location (sheet, cell in A1 notation) and value.
            max_results bounds match count, not response size — matched cell values can
            still be large. Raises ValueError if the response exceeds a safety cap
            (set by the server's MAX_TOOL_RESPONSE_CHARS) and local_path is not set — lower
            max_results, or pass local_path. If local_path
            is set, returns {local_path, spreadsheet_id, query, match_count, bytes_written}
            instead.
        """
        if local_path:
            # Before any fetch, so a refused destination costs no API call (#796).
            check_write(local_path)
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service
        results = []

        try:
            all_sheets = await fetch_sheets(
                sheets_service, spreadsheet_id, lc.cache, lc.drive_service
            )
            sheets_to_search = [s.title for s in all_sheets if sheet is None or s.title == sheet]

            if not sheets_to_search:
                results = [{"error": f"Sheet '{sheet}' not found"}]
            else:
                search_query = query if case_sensitive else query.lower()

                for sheet_name in sheets_to_search:
                    if len(results) >= max_results:
                        break

                    response = await execute_in_thread(
                        sheets_service.spreadsheets()
                        .values()
                        .get(spreadsheetId=spreadsheet_id, range=_quote_sheet_name(sheet_name))
                        .execute,
                        sheets_service,
                    )

                    for row_idx, row in enumerate(response.get("values", [])):
                        if len(results) >= max_results:
                            break
                        for col_idx, cell_value in enumerate(row):
                            if len(results) >= max_results:
                                break
                            cell_str = str(cell_value)
                            compare_value = cell_str if case_sensitive else cell_str.lower()
                            if search_query in compare_value:
                                results.append(
                                    {
                                        "sheet": sheet_name,
                                        "cell": f"{_column_index_to_letter(col_idx)}{row_idx + 1}",
                                        "value": cell_value,
                                    }
                                )

        except Exception as e:
            results = [{"error": f"Search failed: {e!s}"}]

        if local_path:
            return await write_capped_result_to_disk(
                results,
                local_path,
                default_filename="find_in_spreadsheet_results.json",
                manifest_extra={
                    "spreadsheet_id": spreadsheet_id,
                    "query": query,
                    "match_count": len(results),
                },
            )

        enforce_response_size_cap(results, tool_name="find_in_spreadsheet")
        return results

    @tool(annotations=ToolAnnotations(title="Clear Values", destructive_hint=True))
    async def clear_values(
        spreadsheet_id: str,
        sheet: str,
        range: NullableRef = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Clear cell content in a range without touching formatting.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            range: A1 notation range to clear (e.g., 'A1:D10').
                   If omitted, clears the entire sheet.

        Returns:
            Result of the clear operation
        """
        lc = ctx.request_context.lifespan_context
        quoted = _quote_sheet_name(sheet)
        full_range = f"{quoted}!{range}" if range else quoted

        error, result = await _execute_or_error(
            lc.sheets_service.spreadsheets()
            .values()
            .clear(spreadsheetId=spreadsheet_id, range=full_range, body={})
            .execute,
            lc.sheets_service,
            invalidate=lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id),
        )
        if error:
            return error
        return result

    @tool(annotations=ToolAnnotations(title="Update Cells", destructive_hint=True), default=True)
    async def update_cells(
        spreadsheet_id: str,
        sheet: str,
        range: str,
        data: list[list[Any]],
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Update cells in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            range: Cell range in A1 notation (e.g., 'A1:C10')
            data: 2D array of values to update. Each cell is normally a plain
                scalar (str/int/float/bool), parsed the same way as typing it
                into the Sheets UI (USER_ENTERED — formulas, dates, etc. are
                recognized). For a partial (rich-text) hyperlink or mixed-format
                run within a single cell, pass a list of run dicts instead, e.g.
                [{"text": "See "}, {"text": "docs", "hyperlink": "https://..."}]
                — each run's "text" is concatenated into the cell's literal
                string value (not USER_ENTERED-parsed) and an optional
                "hyperlink" links just that run.

        Returns:
            Result of the update operation. If `data` contains only plain cells
            or only rich-text cells, this is that single API call's raw response.
            If it mixes both kinds, this is
            {"values_update": <plain-cell response>, "rich_text_update": <rich-text response>}
            since the two are separate API calls and neither result should be
            silently dropped.
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        rich_text_cells: list[tuple[int, int, list[dict[str, Any]]]] = []
        plain_cells: list[tuple[int, int, Any]] = []
        for row_idx, row in enumerate(data):
            for col_idx, cell in enumerate(row):
                if isinstance(cell, list):
                    if not cell:
                        return {"error": "Rich-text cell runs list cannot be empty"}
                    for run in cell:
                        if not isinstance(run, dict) or not isinstance(run.get("text"), str):
                            return {
                                "error": "Rich-text cell runs must be dicts with a string "
                                "'text' key, e.g. {'text': ..., 'hyperlink': ...}"
                            }
                    rich_text_cells.append((row_idx, col_idx, cell))
                else:
                    plain_cells.append((row_idx, col_idx, cell))

        if not rich_text_cells and not plain_cells:
            return {"error": "data cannot be empty"}

        result: dict[str, Any] = {}

        def invalidate_data() -> None:
            lc.sheet_data_cache.mark_dirty(spreadsheet_id)

        # Parsed once up front and reused by both branches below, rather than
        # separately by each — the mixed-cells branch and the rich-text branch
        # both key off the same `range` string, and rich_text_cells being
        # truthy is exactly the condition under which either branch needs it
        # (the plain-only fast path below never parses range locally at all,
        # relying on the Sheets API's own range validation instead, caught by
        # _execute_or_error around that branch's own call — issue #757). Note
        # _parse_a1_notation_or_error only checks A1 *syntax* — it can't validate
        # against the sheet's real grid bounds, so the two batchUpdate calls below
        # (mixed-cells and rich-text) can still hit an out-of-bounds HttpError from
        # the API itself and also go through _execute_or_error, same as every other
        # raw Sheets API call in this file.
        indices: dict[str, int] | None = None
        if rich_text_cells:
            error, indices = _parse_a1_notation_or_error(range)
            if error:
                return error

        if plain_cells and not rich_text_cells:
            # Plain-only: write the whole rectangle in one call, same as before
            # rich-text cells existed.
            error, values_update = await _execute_or_error(
                sheets_service.spreadsheets()
                .values()
                .update(
                    spreadsheetId=spreadsheet_id,
                    range=f"{_quote_sheet_name(sheet)}!{range}",
                    valueInputOption="USER_ENTERED",
                    body={"values": data},
                )
                .execute,
                sheets_service,
                invalidate=invalidate_data,
            )
            if error:
                return error
            result["values_update"] = values_update
        elif plain_cells:
            # Mixed call: write only the actual plain-cell positions, addressed
            # individually, rather than the whole rectangle. Writing the whole
            # rectangle would require blanking the rich-text cell positions to ""
            # first and relying on the rich-text batchUpdate below to overwrite
            # them back — if that second call then failed, the blank was never
            # restored and the rich-text cells' prior content was lost for good.
            # Per-cell targeting means the two calls never touch each other's
            # cells, so either one failing can't corrupt the other's data.
            #
            # A failure here is stored under "values_update" (as an {"error": ...}
            # dict) rather than returned immediately, and the rich-text branch below
            # still runs — the two calls are independent per the same rationale, so
            # one failing shouldn't silently drop the chance for the other to still
            # succeed, and neither result should be silently dropped either way
            # (this tool's own documented return-shape contract).
            # rich_text_cells is set here, so indices was parsed above (or returned).
            start_row = indices.get("startRowIndex", 0)  # pyright: ignore[reportOptionalMemberAccess]
            start_col = indices.get("startColumnIndex", 0)  # pyright: ignore[reportOptionalMemberAccess]
            plain_data = [
                {
                    "range": f"{_quote_sheet_name(sheet)}!"
                    f"{_column_index_to_letter(start_col + col_idx)}{start_row + row_idx + 1}",
                    "values": [[cell]],
                }
                for row_idx, col_idx, cell in plain_cells
            ]
            error, values_update = await _execute_or_error(
                sheets_service.spreadsheets()
                .values()
                .batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={"valueInputOption": "USER_ENTERED", "data": plain_data},
                )
                .execute,
                sheets_service,
                invalidate=invalidate_data,
            )
            result["values_update"] = error or values_update

        if rich_text_cells:
            sheet_id = await _get_sheet_id(
                sheets_service, spreadsheet_id, sheet, lc.cache, lc.drive_service
            )
            if sheet_id is None:
                return {"error": f"Sheet '{sheet}' not found"}

            # rich_text_cells is set here, so indices was parsed above (or returned).
            start_row = indices.get("startRowIndex", 0)  # pyright: ignore[reportOptionalMemberAccess]
            start_col = indices.get("startColumnIndex", 0)  # pyright: ignore[reportOptionalMemberAccess]

            requests = [
                {
                    "updateCells": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": start_row + row_idx,
                            "endRowIndex": start_row + row_idx + 1,
                            "startColumnIndex": start_col + col_idx,
                            "endColumnIndex": start_col + col_idx + 1,
                        },
                        "rows": [{"values": [_build_rich_text_cell(runs)]}],
                        "fields": "userEnteredValue,userEnteredFormat.hyperlinkDisplayType,"
                        "textFormatRuns",
                    }
                }
                for row_idx, col_idx, runs in rich_text_cells
            ]

            error, rich_text_update = await _execute_or_error(
                sheets_service.spreadsheets()
                .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests})
                .execute,
                sheets_service,
                invalidate=invalidate_data,
            )
            result["rich_text_update"] = error or rich_text_update

        if len(result) == 1:
            return next(iter(result.values()))
        return result

    @tool(annotations=ToolAnnotations(title="Batch Update Cells", destructive_hint=True))
    async def batch_update_cells(
        spreadsheet_id: str,
        sheet: str,
        ranges: dict[str, list[list[Any]]],
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Batch update multiple ranges in a Google Spreadsheet.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            sheet: The name of the sheet
            ranges: Dictionary mapping range strings to 2D arrays of values
                   e.g., {'A1:B2': [[1, 2], [3, 4]], 'D1:E2': [['a', 'b'], ['c', 'd']]}
                   An empty row ([]) is not skipped: it is written as blank cells,
                   as wide as the widest row in its array, clearing those cells.
                   To leave a row as it is, split the write into two ranges.
                   An array whose rows are all empty has no width, so it writes
                   nothing and clears nothing; to clear a range, use clear_values.

        Returns:
            Result of the batch update operation, or {"error": ...} if `ranges`
            holds no cells to write (an empty dict, or only empty value arrays)
        """
        # Sheets answers a batchUpdate with no cells as a success that wrote
        # nothing (checked live), so an empty call would read as a write (#32).
        if not any(row for values in ranges.values() for row in values):
            return {"error": "ranges holds no cells to write"}

        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        # Normalize empty-array rows to rows of empty strings so the Sheets API
        # counts them as written cells. [] rows are treated as no-ops by the API
        # and are silently excluded from updatedRange, which causes callers to
        # think the last data row was dropped and re-write it as a duplicate.
        def _normalize(values: list[list]) -> list[list]:
            width = max((len(r) for r in values if r), default=0)
            return [r if r else [""] * width for r in values]

        data = [
            {"range": f"{_quote_sheet_name(sheet)}!{range_str}", "values": _normalize(values)}
            for range_str, values in ranges.items()
        ]

        # `ranges`' keys are raw caller-supplied range strings handed straight to the
        # API with no local validation — see the module-level _execute_or_error
        # docstring (issue #757).
        error, result = await _execute_or_error(
            sheets_service.spreadsheets()
            .values()
            .batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"valueInputOption": "USER_ENTERED", "data": data},
            )
            .execute,
            sheets_service,
            invalidate=lambda: lc.sheet_data_cache.mark_dirty(spreadsheet_id),
        )
        if error:
            return error

        logger.debug(
            "batch_update_cells raw response: input_ranges=%s row_counts=%s response=%s",
            list(ranges.keys()),
            [len(v) for v in ranges.values()],
            result,
        )

        return result

    @tool(annotations=ToolAnnotations(title="Batch Update", destructive_hint=True), default=True)
    async def batch_update(
        spreadsheet_id: str, requests: list[dict[str, Any]], ctx: ToolContext = INJECTED
    ) -> dict[str, Any]:
        """
        Execute a batch update on a Google Spreadsheet using the full batchUpdate endpoint.
        This provides access to all batchUpdate operations including adding sheets, updating properties,
        inserting/deleting dimensions, formatting, and more.

        Args:
            spreadsheet_id: The ID of the spreadsheet (found in the URL)
            requests: A list of request objects. Each request object can contain any valid batchUpdate operation.
                     Common operations include:
                     - addSheet: Add a new sheet
                     - updateSheetProperties: Update sheet properties (title, grid properties, etc.)
                     - insertDimension: Insert rows or columns
                     - deleteDimension: Delete rows or columns
                     - updateCells: Update cell values and formatting
                     - updateBorders: Update cell borders
                     - addConditionalFormatRule: Add conditional formatting
                     - deleteConditionalFormatRule: Remove conditional formatting
                     - updateDimensionProperties: Update row/column properties
                     - and many more...

                     Example requests:
                     [
                         {
                             "addSheet": {
                                 "properties": {
                                     "title": "New Sheet"
                                 }
                             }
                         },
                         {
                             "updateSheetProperties": {
                                 "properties": {
                                     "sheetId": 0,
                                     "title": "Renamed Sheet"
                                 },
                                 "fields": "title"
                             }
                         },
                         {
                             "insertDimension": {
                                 "range": {
                                     "sheetId": 0,
                                     "dimension": "ROWS",
                                     "startIndex": 1,
                                     "endIndex": 3
                                 }
                             }
                         }
                     ]

        Returns:
            Result of the batch update operation, including replies for each request
        """
        lc = ctx.request_context.lifespan_context
        sheets_service = lc.sheets_service

        if not requests:
            return {"error": "requests list cannot be empty"}
        if not all(isinstance(req, dict) for req in requests):
            return {"error": "Each request must be a dictionary"}

        def _invalidate() -> None:
            lc.cache.mark_dirty(spreadsheet_id)
            lc.sheet_data_cache.mark_dirty(spreadsheet_id)

        with invalidating(_invalidate):
            return await execute_in_thread(
                sheets_service.spreadsheets()
                .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests})
                .execute,
                sheets_service,
            )
