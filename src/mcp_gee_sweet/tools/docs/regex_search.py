"""Text search for find_in_doc, with a real time limit on a caller's regex (#1847).

Python's `re` has no timeout, and a match holds the GIL until it ends, so a
pathological pattern such as `(a+)+b` stops the whole server even from a worker
thread. `search_regex` runs the pattern, compile included, in a child process it
can kill.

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


def search_regex(query: str, flags: int, texts: list[str], max_results: int) -> list[Span]:
    """find_spans for a caller's regex, within REGEX_TIMEOUT_SECONDS.

    Blocks, so call it off the event loop. Raises RegexSearchError.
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
        raise RegexSearchError(
            f"The regex search took longer than {REGEX_TIMEOUT_SECONDS:g} seconds and was "
            "stopped. Nested or overlapping repeats, such as (a+)+, can take exponential "
            "time: simplify the pattern. If it's already simple, the server may be busy: "
            "try again."
        ) from e
    except (OSError, ValueError) as e:
        raise RegexSearchError(f"The regex search could not start: {e}") from e

    try:
        reply: dict[str, Any] = json.loads(done.stdout)
    except ValueError as e:
        logger.warning(
            "find_in_doc's regex process failed, exit code %s: %s",
            done.returncode,
            done.stderr.decode(errors="replace")[-2000:].strip(),
        )
        raise RegexSearchError(f"The regex search failed (exit code {done.returncode}).") from e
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
        pattern = re.compile(request["query"], request["flags"])
    except (re.error, OverflowError, RecursionError) as e:
        reply = {"error": f"Invalid regex: {e}"}
    else:
        reply = {"spans": find_spans(pattern, request["texts"], request["max_results"])}
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    _child_main()
