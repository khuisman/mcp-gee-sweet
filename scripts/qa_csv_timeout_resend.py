#!/usr/bin/env python3
"""
Make import_csv_to_sheet's chunk writes land *and* time out, live (#1616, TC-D336).

A stall at Google can't be ordered up, but a write that lands and times out can: the
script lowers the socket timeout of each `values.update` below a normal chunk's time
(about 4 s for a 200,000-cell chunk), so Google applies the write while the client
has already given up on it. It runs this checkout's own `import_csv_to_sheet` against
the real Drive and Sheets APIs.

Modes:
- `resend`: only a range's first write gets the low timeout; its resend gets the
  default. Just before each resend it reads the range back and prints
  `before resend of A<n>: <count> rows already present`, which shows the first
  write landed. The import must succeed and the sheet must equal the CSV.
- `stall`: every write keeps the low timeout, so the resends time out too. The
  import must return `failed_ranges` with the stop wording and keep the spreadsheet.

The script prints each PUT with its attempt number and timeout, every progress
update, the tool's result, the sheet's grid, and whether the sheet's column A equals
the CSV (`ROWS read N expected N equal True|False`). It doesn't delete the
spreadsheet; the case's cleanup does.

Usage:
    uv run python scripts/qa_csv_timeout_resend.py MODE CSV_PATH [--low SECONDS]
        [--folder-id F]

The CSV must have one column. Uses the OAuth token from `TOKEN_PATH`, like the
server under test, and `DRIVE_FOLDER_ID` when `--folder-id` isn't given.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import threading
import urllib.parse
from collections import Counter
from unittest.mock import AsyncMock, MagicMock

from googleapiclient.discovery import build

from mcp_gee_sweet import http_transport
from mcp_gee_sweet.auth import _oauth_creds
from mcp_gee_sweet.tools.drive import files

_DEFAULT_TIMEOUT = http_transport._HTTP_TIMEOUT_SECONDS


def _patch_transport(mode: str, low: float, creds) -> None:
    """Set each values.update's socket timeout by its attempt number."""
    attempts: Counter[str] = Counter()
    lock = threading.Lock()
    original = http_transport._StaleConnectionHttp._conn_request

    def _conn_request(self, conn, request_uri, method, *args, **kwargs):
        timeout = _DEFAULT_TIMEOUT
        if method == "PUT" and "/values/" in request_uri:
            with lock:
                attempts[request_uri] += 1
                attempt = attempts[request_uri]
            timeout = low if (mode == "stall" or attempt == 1) else _DEFAULT_TIMEOUT
            a1 = urllib.parse.unquote(request_uri.split("/values/")[1].split("?")[0])
            if attempt == 2 and mode == "resend":
                start = int(a1.split("!A")[1])
                spreadsheet_id = request_uri.split("/spreadsheets/")[1].split("/")[0]
                # Its own client: a googleapiclient service isn't thread-safe.
                probe = build("sheets", "v4", credentials=creds, cache_discovery=False)
                present = (
                    probe.spreadsheets()
                    .values()
                    .get(
                        spreadsheetId=spreadsheet_id,
                        range=f"{a1.split('!')[0]}!A{start}:A{start + 199_999}",
                    )
                    .execute()
                    .get("values", [])
                )
                print(f"before resend of A{start}: {len(present)} rows already present")
            print(f"PUT #{attempt} {a1} timeout={timeout}")
        conn.timeout = timeout
        if getattr(conn, "sock", None) is not None:
            conn.sock.settimeout(timeout)
        return original(self, conn, request_uri, method, *args, **kwargs)

    http_transport._StaleConnectionHttp._conn_request = _conn_request


def _import_tool():
    captured = {}

    def tool(**_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    files.register(tool)
    return captured["import_csv_to_sheet"]


async def main(args: argparse.Namespace) -> None:
    creds = _oauth_creds()
    _patch_transport(args.mode, args.low, creds)
    ctx = MagicMock()

    async def _progress(completed, total, message):
        print(f"progress {completed}/{total}: {message}")

    ctx.report_progress = AsyncMock(side_effect=_progress)
    lc = ctx.request_context.lifespan_context
    lc.drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
    lc.sheets_service = build("sheets", "v4", credentials=creds, cache_discovery=False)
    lc.folder_id = args.folder_id or os.environ.get("DRIVE_FOLDER_ID")

    result = await _import_tool()(
        local_path=args.csv_path, title=f"QA TC-D336 {args.mode}", ctx=ctx
    )
    print("RESULT", json.dumps(result, indent=1))
    spreadsheet_id = result.get("spreadsheetId")
    if not spreadsheet_id:
        return
    with open(args.csv_path, newline="") as f:
        expected = list(csv.reader(f))
    sheets = lc.sheets_service
    meta = (
        sheets.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets(properties(gridProperties))")
        .execute()
    )
    print("GRID", meta["sheets"][0]["properties"]["gridProperties"])
    got = (
        sheets.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range="Sheet1!A:A")
        .execute()
        .get("values", [])
    )
    print("ROWS read", len(got), "expected", len(expected), "equal", got == expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("mode", choices=("resend", "stall"))
    parser.add_argument("csv_path")
    parser.add_argument("--low", type=float, default=3.0, help="first-attempt timeout (s)")
    parser.add_argument("--folder-id")
    asyncio.run(main(parser.parse_args()))
