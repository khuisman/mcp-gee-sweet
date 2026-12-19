#!/usr/bin/env python3
"""
Fail if two QA test cases under docs/qa/tests/ share a TC-ID (issue #1674).

A result, ticket or PR comment that cites a shared ID doesn't say which case it
means. Two open PRs can each take the same next free ID, and neither sees the
other's, so only a check over the merged files catches it.

Usage:
    uv run python scripts/check_tc_ids.py

Runs as a pre-commit hook, and in CI through tests/test_check_tc_ids.py. A
retired case keeps its heading, so its ID still counts as taken. Only `### TC-`
headings define a case; a mention anywhere else is a reference.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = ROOT / "docs" / "qa" / "tests"

# The same ID shape as scripts/qa_compile_results.py: TC-R03 and TC-R03b are two IDs.
CASE_RE = re.compile(r"^### (TC-[A-Z]+\d+[a-z]?)\b")


def find_duplicates(tests_dir: Path) -> dict[str, list[str]]:
    """Map each ID that heads more than one case to its `file:line` locations."""
    found: dict[str, list[str]] = defaultdict(list)
    for path in sorted(tests_dir.rglob("*.md")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if match := CASE_RE.match(line):
                found[match[1]].append(f"{path.relative_to(tests_dir).as_posix()}:{lineno}")
    return {case_id: places for case_id, places in found.items() if len(places) > 1}


def main() -> int:
    duplicates = find_duplicates(TESTS_DIR)
    for case_id, places in duplicates.items():
        print(f"{case_id} heads {len(places)} cases: {', '.join(places)}", file=sys.stderr)
    if duplicates:
        print(
            "Give the newer case the next free ID in its prefix, and update every reference to it.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
