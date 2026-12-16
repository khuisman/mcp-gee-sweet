#!/usr/bin/env python3
"""Compile changelog fragments into a dated CHANGELOG.md section (#1497).

Each PR adds its entry as a fragment file under changelog.d/ named
`<PR number>.<type>.md`, where <type> is one of the keys in FRAGMENT_TYPES
below and the file's content is the entry's text without its leading "- " —
the issue reference at the end included, exactly as the entry will read. At
a release this script dates the [Unreleased] section, folds the fragments
in under their headings — closing the dated section with the `---` separator
that stands between every two releases — and reopens an empty [Unreleased]
above it. It replaces CHANGELOG.md in one step (a temporary file, then
os.replace) and only then deletes the fragment files it read, so a run that
fails before the replace changes nothing and keeps every fragment (#1816). A
version the changelog already carries is refused, so a rerun can't date a
release twice; a run whose deletes fail after the replace names the fragments
left to delete by hand. Two PRs then never write the same file, so their
entries can't conflict (#1497). A fragment still named `0.<type>.md` — the
draft name a first commit can carry — is refused, so a forgotten rename
fails its PR's own CI instead of folding in as its heading's first bullet,
out of PR order (#1875).

Usage: python3 scripts/compile_changelog.py <X.Y.Z> <YYYY-MM-DD>
       [--changelog PATH] [--fragments DIR]
"""

import argparse
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

# The fragment filename's <type> and the CHANGELOG.md heading it feeds.
FRAGMENT_TYPES = {
    "breaking": "Breaking change",
    "feature": "New features",
    "tool": "New tools",
    "change": "Changed",
    "deprecate": "Deprecated",
    "removed": "Removed",
    "fix": "Bug fixes",
    "security": "Security",
    "docs": "Documentation",
    "qa": "QA",
    "infra": "Infrastructure",
}

# Where a heading sits relative to the others, so a heading a fragment needs
# but the section lacks is opened in the order the file is written in.
SECTION_ORDER = [
    "Breaking change",
    "Upcoming change",
    "Security",
    "New features",
    "New tools",
    "Changed",
    "Deprecated",
    "Removed",
    "Bug fixes",
    "Documentation",
    "QA",
    "Infrastructure",
]

_FRAGMENT_NAME = re.compile(r"^(\d+)\.([a-z]+)\.md$")
_HEADING = re.compile(r"^## ")
_SUBHEADING = re.compile(r"^### (.*)$")
_VERSION = re.compile(r"^\d+\.\d+(\.\d+)?$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RECOGNIZED_META = {"README.md"}
# The section headings the fold places headings and fragments relative to,
# lowercased for the matching: a heading the section carries in another case
# is where a fragment folds, not a heading a second copy of it opens (#1741).
_KNOWN_HEADINGS = frozenset(heading.lower() for heading in SECTION_ORDER)


class CompileError(Exception):
    """A problem with the changelog or the fragments; nothing is written."""


def parse_fragments(fragments_dir: Path) -> dict[str, list[str]]:
    """Each fragment as {heading: [entry text, ...]}, PR number order.

    The entry text carries no leading "- "; the compile adds it, indenting
    the fragment's continuation lines by the two spaces CHANGELOG.md's own
    wrapped entries use.
    """
    return read_fragments(fragments_dir)[0]


def read_fragments(fragments_dir: Path) -> tuple[dict[str, list[str]], list[Path]]:
    """parse_fragments' entries, and the fragment files they were read from,
    so the compile deletes exactly those: a fragment added after this read
    isn't compiled, so it's never deleted either (#1816)."""
    if not fragments_dir.is_dir():
        raise CompileError(f"{fragments_dir}: no fragments directory")
    grouped: dict[str, list[tuple[int, str]]] = {}
    read: list[Path] = []
    for path in sorted(fragments_dir.iterdir()):
        if path.name in _RECOGNIZED_META or path.name.startswith("."):
            continue
        if not path.is_file():
            continue
        match = _FRAGMENT_NAME.match(path.name)
        if match is None:
            raise CompileError(
                f"{path.name}: a fragment is named <PR number>.<type>.md, e.g. "
                f"1728.fix.md (types: {', '.join(sorted(FRAGMENT_TYPES))})"
            )
        pr_number, fragment_type = int(match.group(1)), match.group(2)
        if pr_number == 0:
            # `0.<type>.md` is the draft name a first commit can carry
            # (#1870); a forgotten rename must fail its PR's own CI here,
            # not fold in as its heading's first bullet, out of PR order
            raise CompileError(
                f"{path.name}: 0 is the draft name, not a PR number — "
                "rename the fragment to the PR number before the merge"
            )
        heading = FRAGMENT_TYPES.get(fragment_type)
        if heading is None:
            raise CompileError(
                f"{path.name}: unknown fragment type '{fragment_type}' "
                f"(types: {', '.join(sorted(FRAGMENT_TYPES))})"
            )
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            raise CompileError(f"{path.name}: the fragment is empty")
        if text.startswith("- "):
            raise CompileError(
                f"{path.name}: the fragment holds the entry's text without the "
                "leading '- ' — the compile adds the bullet itself"
            )
        grouped.setdefault(heading, []).append((pr_number, text))
        read.append(path)
    entries_by_heading = {
        heading: [text for _pr, text in sorted(entries)] for heading, entries in grouped.items()
    }
    return entries_by_heading, read


def _heading_spans(body: list[str]) -> dict[str, tuple[int, int]]:
    """Each ### heading as {heading: (line of the heading, the line its span
    runs to — the next heading, or the end of the body)}."""
    starts: dict[str, int] = {}
    order: list[str] = []
    for index, line in enumerate(body):
        match = _SUBHEADING.match(line)
        if match:
            heading = match.group(1).strip()
            if heading not in starts:
                starts[heading] = index
                order.append(heading)
    spans: dict[str, tuple[int, int]] = {}
    for heading in order:
        start = starts[heading]
        end = len(body)
        for _heading, at in starts.items():
            if at > start:
                end = min(end, at)
        spans[heading] = (start, end)
    return spans


def _render_bullets(entries: list[str]) -> list[str]:
    bullets: list[str] = []
    for text in entries:
        lines = text.split("\n")
        bullets.append("- " + lines[0])
        bullets.extend(("  " + line).rstrip() for line in lines[1:])
    return bullets


def _fold_entries(body: list[str], entries_by_heading: dict[str, list[str]]) -> list[str]:
    """The section's body with the fragment entries folded in under their
    headings, missing headings opened in SECTION_ORDER order. A heading the
    section keeps going past ends on the blank line before the next one, so
    the insert point steps back over that blank to join the entries above
    it."""
    if not entries_by_heading:
        return list(body)
    seen: set[str] = set()
    for line in body:
        match = _SUBHEADING.match(line)
        if match:
            heading_text = match.group(1).strip()
            if heading_text.lower() in seen:
                raise CompileError(
                    f"'### {heading_text}' appears twice under [Unreleased]; the fold "
                    "can't tell which one its fragments belong to"
                )
            seen.add(heading_text.lower())
    result = list(body)
    # Where a heading sits, by lowercase name, so a heading the section
    # carries in another case keeps its place here too: `SECTION_ORDER.index`
    # on the file's own spelling of it raised a raw ValueError (#1741).
    positions = {name.lower(): index for index, name in enumerate(SECTION_ORDER)}
    for heading in sorted(entries_by_heading, key=SECTION_ORDER.index):
        bullets = _render_bullets(entries_by_heading[heading])
        spans = _heading_spans(result)
        existing = next((name for name in spans if name.lower() == heading.lower()), None)
        if existing is not None:
            start, end = spans[existing]
            insert_at = end
            while insert_at > start + 1 and not result[insert_at - 1].strip():
                # a heading the section keeps going past ends on the blank
                # line before the next one, and the bullets belong with the
                # entries above that blank, not after it
                insert_at -= 1
            block = list(bullets)
            if insert_at < end:
                # the blank line the span ended on stays below the folded
                # bullets as the heading's separator, so an empty heading
                # takes the blank line that follows it first
                if insert_at == start + 1:
                    block.insert(0, "")
            else:
                block.append("")
                if end == start + 1:
                    # a heading with no entries of its own yet keeps the blank
                    # line every heading in the file is followed by
                    block.insert(0, "")
            result[insert_at:insert_at] = block
            continue
        for other in spans:
            if other.lower() not in _KNOWN_HEADINGS:
                raise CompileError(
                    f"### {other} is not a changelog section heading this script knows, "
                    f"so it can't place the new ### {heading} around it "
                    f"(known: {', '.join(SECTION_ORDER)})"
                )
        later = [
            start
            for other, (start, _end) in spans.items()
            if positions[other.lower()] > positions[heading.lower()]
        ]
        insert_at = min(later) if later else len(result)
        block = [f"### {heading}", "", *bullets]
        if insert_at > 0 and result[insert_at - 1].strip():
            block.insert(0, "")
        if insert_at < len(result) and result[insert_at].strip():
            block.append("")
        result[insert_at:insert_at] = block
    while result and not result[-1].strip():
        result.pop()
    return result


def compile_changelog(
    text: str, version: str, date: str, entries_by_heading: dict[str, list[str]]
) -> str:
    """Date the [Unreleased] section, fold the entries in, reopen an empty
    [Unreleased] above it, and close the dated section with the `---`
    separator that stands between every two releases. Refuses a version the
    changelog already dates — a second run for the same cut would date the
    release twice (#1741) — whatever follows its heading's closing bracket:
    an em dash, an ASCII hyphen, no space, a compare link, or nothing
    (#1816). Returns the new CHANGELOG.md text."""
    lines = text.split("\n")
    # the version ends at the bracket, so [0.9.70] and [0.9.7.1] aren't it
    dated_heading = re.compile(rf"^## \[{re.escape(version)}\]")
    if any(dated_heading.match(line) for line in lines):
        raise CompileError(
            f"CHANGELOG.md already has a '## [{version}]' section; a version is dated once"
        )
    unreleased = [i for i, line in enumerate(lines) if line == "## [Unreleased]"]
    if not unreleased:
        raise CompileError("CHANGELOG.md has no '## [Unreleased]' section to date")
    start = unreleased[0]
    end = start + 1
    while end < len(lines) and not _HEADING.match(lines[end]):
        end += 1
    body = lines[start + 1 : end]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    while body and body[-1].rstrip() == "---":
        # a separator added by hand at the section's end: the compile closes
        # the section with its own, and the folded entries belong above it,
        # not below it (#1816). Only an unindented one: an indented `---` is
        # a continuation line of the last entry.
        body.pop()
        while body and not body[-1].strip():
            body.pop()
    dated = _fold_entries(body, entries_by_heading)
    section = ["## [Unreleased]", "", f"## [{version}] — {date}"]
    if dated:
        section += ["", *dated]
    if end < len(lines):
        # the separator between every two releases — the compile emits it,
        # so the dated section is closed the way the ones below it are
        section += ["", "---", ""]
    return "\n".join(lines[:start] + section + lines[end:])


def _replace_file(path: Path, text: str) -> None:
    """Write text to path in one step: a temporary file beside it, then
    os.replace, so a failed write leaves the file as it was (#1816). A
    symlinked path is followed first, so the replace lands on the file it
    names, as a write through the link did, instead of turning the link into
    a file of its own. The temporary file takes the file's permission bits
    and is removed on any failure."""
    path = path.resolve()
    descriptor, temp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        shutil.copymode(path, temp)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile changelog.d/ fragments into CHANGELOG.md")
    parser.add_argument("version", help="the version being cut, e.g. 0.9.7")
    parser.add_argument("date", help="the expected tag date, YYYY-MM-DD")
    parser.add_argument(
        "--changelog", type=Path, default=None, help="CHANGELOG.md path (default: repo root)"
    )
    parser.add_argument(
        "--fragments",
        type=Path,
        default=None,
        help="fragments dir (default: repo root changelog.d)",
    )
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    changelog = args.changelog or root / "CHANGELOG.md"
    fragments_dir = args.fragments or root / "changelog.d"
    if not _VERSION.match(args.version):
        print(f"compile_changelog: '{args.version}' isn't a version like 0.9.7", file=sys.stderr)
        return 1
    if not _DATE.match(args.date):
        print(f"compile_changelog: '{args.date}' isn't a date like 2026-12-03", file=sys.stderr)
        return 1
    try:
        # the deletes below take exactly the files read here — a file, never
        # a directory named like one (#1741), and never one added since
        entries, compiled_paths = read_fragments(fragments_dir)
        text = changelog.read_text(encoding="utf-8")
        new_text = compile_changelog(text, args.version, args.date, entries)
        # the changelog is replaced whole before any fragment goes, so a
        # failure up to here changes nothing and keeps every fragment (#1816)
        _replace_file(changelog, new_text)
    except (CompileError, OSError) as error:
        print(f"compile_changelog: {error}", file=sys.stderr)
        return 1
    # CHANGELOG.md is dated now, and a rerun refuses the version, so a
    # fragment that can't be deleted is named for deleting by hand rather
    # than compiled twice — on every exit from the loop, an interrupt
    # included, every fragment not yet deleted is named (#1816)
    left: list[str] = []
    pending = list(compiled_paths)
    try:
        while pending:
            path = pending[0]
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as error:
                left.append(f"{path} ({error.strerror or error})")
            pending.pop(0)
    finally:
        left += [str(path) for path in pending]
        if left:
            print(
                f"compile_changelog: CHANGELOG.md is dated as [{args.version}], but these "
                "compiled fragments weren't deleted; delete them by hand, don't rerun:\n  "
                + "\n  ".join(left),
                file=sys.stderr,
            )
    if left:
        return 1
    compiled = sum(len(group) for group in entries.values())
    sections = ", ".join(f"{len(group)} {heading}" for heading, group in entries.items()) or "none"
    print(f"compiled {compiled} fragment(s): {sections}")
    print(f"CHANGELOG.md: [Unreleased] dated as [{args.version} — {args.date}] and reopened empty")
    return 0


if __name__ == "__main__":
    sys.exit(main())
