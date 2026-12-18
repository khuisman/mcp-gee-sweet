"""Text search for find_in_doc, with a real time limit on a caller's regex (#1847),
or on the same search a long literal query runs (#1867).

Python's `re` has no timeout, and a match holds the GIL until it ends, so a
pathological pattern such as `(a+)+b` stops the whole server even from a worker
thread. `search_regex` runs the pattern, compile included, in a child process it
can kill. A literal query scans the same way a regex does — query length times
text length on repetitive text — so `find_in_doc` sends the long ones here too,
with `literal=True` reading the query as text to match rather than a pattern.

The child runs this file by path, so it imports only the standard library, and
isolated (`-I`), or this folder's `ast.py` would shadow the standard one.
"""

import faulthandler
import json
import logging
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Covers starting the child too; a search that isn't pathological takes milliseconds.
REGEX_TIMEOUT_SECONDS = 5.0

# (index into the texts, start, end), in code points.
Span = tuple[int, int, int]


class RegexSearchError(Exception):
    """A regex search that gave no result; the message is for the caller."""


def find_spans(pattern: re.Pattern[str], texts: Iterable[str], max_results: int) -> list[Span]:
    """Return up to max_results non-empty matches, in order, reading texts only as far as needed."""
    spans: list[Span] = []
    for i, text in enumerate(texts):
        if len(spans) >= max_results:
            break
        for m in pattern.finditer(text):
            if len(spans) >= max_results:
                break
            if m.start() != m.end():
                spans.append((i, m.start(), m.end()))
    return spans


def search_regex(
    query: str, flags: int, texts: list[str], max_results: int, literal: bool = False
) -> list[Span]:
    """find_spans for a caller's pattern, within REGEX_TIMEOUT_SECONDS.

    `literal` reads the query as text to match, not a pattern (#1867). Blocks, so
    call it off the event loop. Raises RegexSearchError.
    """
    # Not ASCII-escaped: the child would read two escaped surrogate halves side by side
    # (an emoji split across text runs) as one character, and every later offset would
    # come back one short.
    request = json.dumps(
        {
            "query": query,
            "flags": flags,
            "texts": texts,
            "max_results": max_results,
            "literal": literal,
        },
        ensure_ascii=False,
    )
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-S", str(Path(__file__).resolve())],
            input=request.encode("utf-8", "surrogatepass"),
            capture_output=True,
            timeout=REGEX_TIMEOUT_SECONDS,
            # Windows: no console window for a server started by a GUI client.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        if literal:
            raise RegexSearchError(
                f"The text search took longer than {REGEX_TIMEOUT_SECONDS:g} seconds and was "
                "stopped. A long query over a large document can take a long time: try a "
                "shorter one. If it's already short, the server may be busy: try again."
            ) from e
        raise RegexSearchError(
            f"The regex search took longer than {REGEX_TIMEOUT_SECONDS:g} seconds and was "
            "stopped. Nested or overlapping repeats, such as (a+)+, can take exponential "
            "time: simplify the pattern. If it's already simple, the server may be busy: "
            "try again."
        ) from e
    except (OSError, ValueError) as e:
        kind = "text" if literal else "regex"
        raise RegexSearchError(f"The {kind} search could not start: {e}") from e

    try:
        reply: dict[str, Any] = json.loads(done.stdout)
    except ValueError as e:
        logger.warning(
            "find_in_doc's %s process failed, exit code %s: %s",
            "text search" if literal else "regex",
            done.returncode,
            done.stderr.decode(errors="replace")[-2000:].strip(),
        )
        kind = "text" if literal else "regex"
        raise RegexSearchError(f"The {kind} search failed (exit code {done.returncode}).") from e
    if "error" in reply:
        raise RegexSearchError(reply["error"])
    return [(i, start, end) for i, start, end in reply["spans"]]


def _child_main() -> None:
    # A backstop for a server killed mid-search, which can't kill this process:
    # the watchdog thread exits it without needing the GIL.
    faulthandler.dump_traceback_later(REGEX_TIMEOUT_SECONDS * 2, exit=True)
    request = json.loads(sys.stdin.buffer.read().decode("utf-8", "surrogatepass"))
    reply: dict[str, Any]
    try:
        pattern = re.compile(
            re.escape(request["query"]) if request.get("literal") else request["query"],
            request["flags"],
        )
    except (re.error, OverflowError, RecursionError) as e:
        reply = {"error": f"Invalid regex: {e}"}
    else:
        reply = {"spans": find_spans(pattern, request["texts"], request["max_results"])}
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    _child_main()
