"""Insert a release pass's per-TC results into docs/qa/tests/*.md.

Aziz's compile step (aziz.md step 10; docs/qa/run.md "Compiling results"). It
reads shard reports, one-line specs, or both, and writes every
`**Result (date) STATUS ...**` entry instead of hand-editing each test case.
It only adds lines. Everything is checked first: if any input has a problem, it
prints every problem and writes nothing.

Shard report (`.md`), one section per case:

    ## <TC-ID>: <case title>
    **Result (2026-12-05) ✅ PASS — <tag>, shard A on `kai-sa`** — <what was observed>

  - Only a `**Result` entry under a TC heading is compiled, up to the next
    heading. A shard's own notes under any other heading are left out, and those
    headings are printed.
  - The entry's first line must contain the --tag text, which marks it as this
    pass's. Its date can differ from --date (a case run the next day).
  - An ID that has more than one case (in two test files, or twice in one) is
    matched by its title (the start of it is enough), or name the file:
    `## <TC-ID> (<file.md>): ...`.
  - One entry can cover several cases: `## TC-S27 / TC-S28: ...`.
  - A case in several reports keeps every real result, and a SKIP or pending
    entry only if no report has a real one.

Spec (any other extension), one entry per line; blank lines and `#` ignored:

    @<file.md> [default <STATUS> <note>]   # start a file section
    <TC-IDs> <STATUS> <note>               # one or more IDs, comma-separated

  IDs may be ranges with a shared prefix: `TC-D217..TC-D232` or `TC-D217..D232`.
  STATUS is PASS, FAIL, SKIP, PARTIAL or pending. A file-level default applies to
  every TC in that file that no spec line and no report covers; set one only when
  a shard reported running the whole file.

A case no input reports is printed, so nothing is recorded as run when it wasn't.
It also gets a `pending` entry in a file that a spec names, and, with --full, in
every file that a report touches.

Run it once, with every input, on test files that don't have this pass's entries
yet. An identical re-run adds nothing. If an input changed since, restore the
test files first: a case that holds an entry of this pass that the inputs don't
have, word for word, is an error. Only a pending entry of a case that's still
unreported may stay.

Usage:
    uv run python scripts/qa_compile_results.py INPUT [INPUT ...] \
        --date YYYY-MM-DD --tag "<codename> release pass" \
        [--full] [--tests-dir docs/qa/tests] [--dry-run]
"""

import argparse
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

STATUS_LABEL = {
    "PASS": "✅ PASS",
    "FAIL": "❌ FAIL",
    "SKIP": "⏭️ SKIP",
    "PARTIAL": "⚠️ PARTIAL",
    "pending": "⏳ pending",
}
NOT_RUN = {"SKIP", "pending"}
TC_ID = r"TC-[A-Z]+\d+[a-z]?"
CASE_RE = re.compile(rf"^### ({TC_ID})\b(.*)$")
ID_RE = re.compile(r"^(TC-[A-Z]+)(\d+)([a-z]?)$")
REPORT_HEAD_RE = re.compile(rf"^##+ ({TC_ID}(?:\s*[/,]\s*{TC_ID})*)(.*)$")
FILE_HINT_RE = re.compile(r"^\s*\(([\w-]+\.md)\)")
ANY_HEAD_RE = re.compile(r"^#{1,6} ")
# More cases than REPORT_HEAD_RE read, named before the title's colon: an ID in full or
# short ("D08") anywhere there, or a bare number joined on ("/ 08", "..09", "-09"). A
# number after a dash may be the title's ("\u2014 3 rows"), unless the list goes on.
MORE_IDS_RE = re.compile(rf"{TC_ID}|\b[A-Z]+\d+[a-z]?\b")
MORE_NUMBERS_RE = re.compile(
    r"\s*(?:(?:[/,;&+]|\.\.|(?:and|or|to|through)\b)\s*[a-z]*\d|-\d"
    r"|[\u2013\u2014-]\s*[a-z]*\d+[a-z]?\s*(?:[(/,;&+]|(?:and|or)\b|$))",
    re.I,
)
# A fence can open on a list item ("- ```"). Backticks after the opening ones make it
# inline code instead.
FENCE_RE = re.compile(r"^\s*((?:(?:[-*+]|\d+[.)])\s+)*)(`{3,}(?=[^`]*$)|~{3,})")
RESULT_RE = re.compile(
    r"^\*\*Result \((\d{4}-\d{2}-\d{2})\) \W*(PASS|FAIL|PARTIAL|SKIP|pending)\b", re.I
)
# What PR #1806's review found copied into the test files: a user's home path, and
# Drive IDs (25+ characters mixing upper case, lower case and digits). A Shared
# Drive's ID is shorter: 19 characters, starting 0A.
HOME_RE = re.compile(r"/(?:Users|home)/\w+")
LONG_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{25,}")
SHARED_DRIVE_RE = re.compile(r"(?<![\w-])0A[\w-]{17}(?![\w-])")
CALENDAR_RE = re.compile(r"[\w.+-]+@(?:group|resource|import)\.calendar\.google\.com")


class CompileError(Exception):
    """One line per problem found in the inputs."""


@dataclass
class Case:
    """One `### TC-` section of a test file."""

    file: str
    tc: str
    title: str
    start: int
    end: int
    blocks: list[str] = field(default_factory=list)


@dataclass
class Entry:
    """One result for one case, as a shard reported it."""

    source: str
    tc: str
    title: str
    file_hint: str | None
    status: str
    date: str
    block: str


def fenced_lines(lines: list[str]) -> tuple[set[int], int | None]:
    """Indexes of the lines inside (or opening or closing) a code fence, and the
    line an unclosed fence opened on. A `#` line in a fence isn't a heading."""
    inside: set[int] = set()
    fence, opened = "", None
    for i, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if fence:
            inside.add(i)
            if m and m.group(2).startswith(fence) and not line.strip().strip(fence[0]):
                fence, opened = "", None
        elif m:
            fence, opened = m.group(2), i
            inside.add(i)
    return inside, opened


def split_lines(text: str) -> list[str]:
    # Split on "\n" only. str.splitlines() also breaks on \v, \f and other
    # separators, and some recorded results quote a literal \v (U+000B).
    return text[:-1].split("\n") if text.endswith("\n") else text.split("\n")


def read_text(path: Path) -> str:
    # newline="" keeps a literal \r; the default would turn it into "\n".
    with path.open(encoding="utf-8", newline="") as f:
        return f.read()


def read_input(path: Path) -> str:
    """A report or spec, with Windows line endings made "\n" so none reach a test file."""
    return read_text(path).replace("\r\n", "\n")


def expand_ids(token: str) -> list[str]:
    ids = []
    for part in token.split(","):
        part = part.strip()
        if ".." not in part:
            ids.append(part)
            continue
        start, end = part.split("..")
        m = ID_RE.match(start)
        n = re.fullmatch(r"(?:(?:TC-)?([A-Z]+))?(\d+)", end)
        if not m or not n or (n.group(1) and f"TC-{n.group(1)}" != m.group(1)):
            raise ValueError(f"bad range {part!r}")
        prefix, digits = m.group(1), m.group(2)
        if int(n.group(2)) < int(digits):
            raise ValueError(f"range {part!r} runs backwards")
        # Keep the start's zero-padding: TC-D07..D09 means D07, D08, D09.
        ids.extend(f"{prefix}{i:0{len(digits)}d}" for i in range(int(digits), int(n.group(2)) + 1))
    return ids


def parse_spec(path: Path) -> dict[str, dict]:
    files: dict[str, dict] = {}
    current = None
    for lineno, raw in enumerate(read_input(path).split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            parts = line[1:].split(maxsplit=3)
            current = files.setdefault(parts[0], {"default": None, "entries": {}})
            if len(parts) >= 3 and parts[1] == "default":
                if parts[2] not in STATUS_LABEL:
                    raise CompileError(f"{path}:{lineno}: unknown status {parts[2]!r}")
                current["default"] = (parts[2], parts[3] if len(parts) > 3 else "")
            continue
        if current is None:
            raise CompileError(f"{path}:{lineno}: entry before any @file line")
        ids_token, _, rest = line.partition(" ")
        status, _, note = rest.strip().partition(" ")
        if status not in STATUS_LABEL:
            raise CompileError(f"{path}:{lineno}: unknown status {status!r}")
        try:
            ids = expand_ids(ids_token)
        except ValueError as e:
            raise CompileError(f"{path}:{lineno}: {e}") from None
        for tc in ids:
            current["entries"][tc] = (status, note.strip())
    return files


def leaks(block: str) -> list[str]:
    """Strings a tracked file must not hold: home paths, Drive IDs and calendar IDs."""
    found = [s for r in (HOME_RE, SHARED_DRIVE_RE, CALENDAR_RE) for s in r.findall(block)]
    for token in LONG_TOKEN_RE.findall(block):
        if all(re.search(p, token) for p in (r"[A-Z]", r"[a-z]", r"\d")):
            found.append(token)
    return found


def trim(lines: list[str]) -> str:
    """One entry's text, without the blank lines and rules that follow it."""
    end = len(lines)
    while end and lines[end - 1].strip() in ("", "---"):
        end -= 1
    return "\n".join(lines[:end]).rstrip()


def entry_blocks(section: list[str], tag: str) -> list[str]:
    """The entries of this pass that a case in a test file already has."""
    fenced, _ = fenced_lines(section)
    starts = [i for i, ln in enumerate(section) if i not in fenced and ln.startswith("**Result")]
    ends = [*starts, len(section)][1:]
    return [trim(section[a:b]) for a, b in zip(starts, ends, strict=True) if tag in section[a]]


def parse_report(path: Path, source: str, tag: str) -> tuple[list[Entry], list[str], list[str]]:
    """(entries, headings whose text was left out, problems) of one shard report."""
    entries: list[Entry] = []
    left_out: list[str] = []
    problems: list[str] = []
    lines = split_lines(read_input(path))
    fenced, unclosed = fenced_lines(lines)
    if unclosed is not None:
        problems.append(f"{source}:{unclosed + 1}: code fence never closed")
    problems.extend(
        f"{source}:{i + 1}: inside a code fence, so it would be missed: {lines[i]}"
        for i in sorted(fenced)
        if REPORT_HEAD_RE.match(lines[i]) or lines[i].startswith("**Result")
    )
    heads = [i for i, ln in enumerate(lines) if i not in fenced and ANY_HEAD_RE.match(ln)]
    for n, i in enumerate(heads):
        stop = heads[n + 1] if n + 1 < len(heads) else len(lines)
        where = f"{source}:{i + 1}"
        results = [
            j for j in range(i + 1, stop) if j not in fenced and lines[j].startswith("**Result")
        ]
        m = REPORT_HEAD_RE.match(lines[i])
        if not m or not results:
            if results:
                problems.append(f"{where}: a result under a heading with no TC-ID: {lines[i]}")
            elif any(ln.strip() for ln in lines[i + 1 : stop]):
                left_out.append(lines[i])
            continue
        ids, rest = re.findall(TC_ID, m.group(1)), m.group(2)
        hint = FILE_HINT_RE.match(rest)
        title = rest[hint.end() :] if hint else rest
        # Past the colon is the title, which may mention another case.
        before_colon = title.partition(":")[0]
        if MORE_IDS_RE.search(before_colon) or MORE_NUMBERS_RE.match(before_colon):
            problems.append(
                f"{where}: write every ID in full, with ' / ' between them, "
                f"and a colon before the title: {lines[i]}"
            )
            continue
        if any(ln.strip() for ln in lines[i + 1 : results[0]]):
            left_out.append(f"{lines[i]} (the text above its result)")
        for k, start in enumerate(results):
            end = results[k + 1] if k + 1 < len(results) else stop
            block = trim(lines[start:end])
            first = lines[start]
            r = RESULT_RE.match(first)
            if not r:
                problems.append(f"{source}:{start + 1}: can't read the date and status: {first}")
                continue
            if tag not in first:
                problems.append(f"{source}:{start + 1}: no {tag!r} on the result's first line")
            problems.extend(
                f"{source}:{start + 1}: replace this with a placeholder: {s}" for s in leaks(block)
            )
            status = r.group(2).upper() if r.group(2).lower() != "pending" else "pending"
            entries.extend(
                Entry(
                    source,
                    tc,
                    title.strip(" :—-"),
                    hint and hint.group(1),
                    status,
                    r.group(1),
                    block,
                )
                for tc in ids
            )
    return entries, left_out, problems


def find_cases(file: str, lines: list[str]) -> list[Case]:
    """Every case in a test file, with the line index where its section ends.

    A list, not a dict: some files reuse an ID for two headings, and each needs
    its own entry.
    """
    fenced, _ = fenced_lines(lines)
    cases = []
    for i, line in enumerate(lines):
        m = CASE_RE.match(line) if i not in fenced else None
        if not m:
            continue
        end = i + 1
        while end < len(lines) and (end in fenced or not re.match(r"#{1,3} ", lines[end])):
            end += 1
        # A rule before the next heading separates groups. One inside the case doesn't
        # end it: text after it is the case's too.
        while end > i + 1 and lines[end - 1].strip() in ("", "---"):
            end -= 1
        cases.append(Case(file, m.group(1), m.group(2).strip(" :—-"), i, end))
    return cases


def title_key(title: str) -> str:
    """A title without what shards drop when they copy one: the markers after a
    warning sign, issue numbers in parentheses, punctuation and case."""
    title = re.sub(r"\((?:issues? )?#\d+(?:, #\d+)*\)", "", title.partition("\u26a0")[0])
    return " ".join(re.findall(r"\w+", title.casefold()))


def titled(title: str, found: list[Case]) -> list[Case]:
    """The cases whose title is this one, or else whose title starts with it."""
    key = title_key(title)
    exact = [c for c in found if title_key(c.title) == key]
    if exact or len(key.split()) < 4:
        return exact
    return [c for c in found if title_key(c.title).startswith(key + " ")]


def place(entry: Entry, cases: dict[str, list[Case]]) -> Case | str:
    """The one case an entry belongs to, or why there isn't one."""
    found = cases.get(entry.tc, [])
    if entry.file_hint:
        found = [c for c in found if c.file == entry.file_hint]
    if not found:
        return f"{entry.source}: {entry.tc} isn't in {entry.file_hint or 'any test file'}"
    if len(found) > 1:
        matches = titled(entry.title, found)
        if len(matches) != 1:
            names = "; ".join(f"{c.file} {c.title!r}" for c in found)
            return (
                f"{entry.source}: {entry.tc} {entry.title!r} could be any of: {names}. "
                "Copy the case's title, or name its file"
            )
        found = matches
    return found[0]


@dataclass
class Plan:
    """What a run would write, worked out before any file is touched."""

    texts: dict[str, list[str]]
    cases: dict[str, list[Case]]
    added: dict[str, Counter]
    unreported: dict[str, list[str]]
    left_out: dict[str, list[str]]
    several: list[str]


def spec_block(date: str, tag: str, status: str, note: str) -> str:
    head = f"**Result ({date}) {STATUS_LABEL[status]} — {tag}**"
    return f"{head}\n{note}" if note else head


def make_plan(inputs: list[Path], tests_dir: Path, date: str, tag: str, full: bool) -> Plan:
    texts = {p.name: split_lines(read_text(p)) for p in sorted(tests_dir.glob("*.md"))}
    cases = {name: find_cases(name, lines) for name, lines in texts.items()}
    by_id: dict[str, list[Case]] = defaultdict(list)
    for case in (c for cs in cases.values() for c in cs):
        by_id[case.tc].append(case)

    problems: list[str] = []
    left_out: dict[str, list[str]] = {}
    reported: dict[int, list[Entry]] = defaultdict(list)
    case_by_id = {id(c): c for cs in cases.values() for c in cs}
    touched: set[str] = set()
    need_pending: set[str] = set()
    defaults: list[tuple[str, Case, tuple[str, str]]] = []

    def add_spec_entry(source: str, case: Case, status: str, note: str) -> None:
        block = spec_block(date, tag, status, note)
        problems.extend(
            f"{source}: {case.tc}: replace this with a placeholder: {s}" for s in leaks(block)
        )
        reported[id(case)].append(
            Entry(source, case.tc, case.title, case.file, status, date, block)
        )

    names = Counter(path.name for path in inputs)
    for path in inputs:
        # Two shards can use one file name in different folders.
        source = path.name if names[path.name] == 1 else str(path)
        if path.suffix == ".md":
            entries, left_out[source], bad = parse_report(path, source, tag)
            problems.extend(bad)
            if not entries and not bad:
                problems.append(f"{source}: no results found")
            for entry in entries:
                case = place(entry, by_id)
                if isinstance(case, str):
                    problems.append(case)
                    continue
                reported[id(case)].append(entry)
                touched.add(case.file)
            continue
        try:
            spec = parse_spec(path)
        except CompileError as e:
            problems.append(str(e))
            continue
        for name, section in spec.items():
            if name not in cases:
                problems.append(f"{source}: no test file {name}")
                continue
            touched.add(name)
            need_pending.add(name)
            unknown = sorted(set(section["entries"]) - {c.tc for c in cases[name]})
            if unknown:
                problems.append(f"{source}: not in {name}: {', '.join(unknown)}")
            for case in cases[name]:
                if hit := section["entries"].get(case.tc):
                    add_spec_entry(source, case, *hit)
                elif section["default"]:
                    defaults.append((source, case, section["default"]))
    # Only once every input is read: what a shard said about a case beats a default.
    covered = set(reported)
    for source, case, default in defaults:
        if id(case) not in covered:
            add_spec_entry(source, case, *default)
    if full:
        need_pending |= touched

    several = []
    for key, entries in reported.items():
        case = case_by_id[key]
        ran = [e for e in entries if e.status not in NOT_RUN]
        kept = ran or entries[-1:]
        case.blocks = list(dict.fromkeys(e.block for e in kept))
        if len(case.blocks) > 1:
            sources = ", ".join(f"{e.source} {e.status}" for e in kept)
            several.append(f"{case.file} {case.tc}: {sources}")

    added: dict[str, Counter] = {}
    unreported: dict[str, list[str]] = {}
    for name in cases:
        if name in touched:
            added[name] = Counter()
        for case in cases[name]:
            mine = entry_blocks(texts[name][case.start : case.end], tag)
            if not case.blocks:
                # Every file is checked, touched or not: a corrected report can move a
                # result to the other case with that ID, in another file.
                if any(not is_pending(b) for b in mine):
                    problems.append(
                        f"{name}: {case.tc} has a {tag!r} entry that no input has. "
                        "Restore the test files, then compile from every input at once"
                    )
                    continue
                if name not in touched:
                    continue
                unreported.setdefault(name, []).append(case.tc)
                if name in need_pending:
                    note = "not reported by any shard"
                    case.blocks = [spec_block(date, tag, "pending", note)]
            if case.blocks and any(b not in case.blocks for b in mine):
                problems.append(
                    f"{name}: {case.tc} already has a different {tag!r} entry. "
                    "Restore the test files, then compile from every input at once"
                )
            new = [b for b in case.blocks if b not in mine]
            case.blocks = new
            if name in touched:
                added[name].update(status_of(b) for b in new)
    if problems:
        raise CompileError("\n".join(problems))
    return Plan(texts, cases, added, unreported, left_out, several)


def is_pending(block: str) -> bool:
    m = RESULT_RE.match(block)
    return m is not None and m.group(2).lower() == "pending"


def status_of(block: str) -> str:
    m = RESULT_RE.match(block)
    assert m is not None, block
    return m.group(2).upper() if m.group(2).lower() != "pending" else "pending"


def write_plan(plan: Plan, tests_dir: Path) -> None:
    for name, cases in plan.cases.items():
        lines = plan.texts[name]
        changed = False
        for case in reversed(cases):
            if not case.blocks:
                continue
            lines[case.end : case.end] = [ln for b in case.blocks for ln in ("", *b.split("\n"))]
            changed = True
        if changed:
            with (tests_dir / name).open("w", encoding="utf-8", newline="") as f:
                f.write("\n".join(lines) + "\n")


def summary_table(added: dict[str, Counter]) -> str:
    """Entries added per file, in the results file's table format."""
    cols = ["PASS", "FAIL", "PARTIAL", "SKIP", "pending"]
    rows = [f"| File | {' | '.join(cols)} |", "|---" * (len(cols) + 1) + "|"]
    total: Counter = Counter()
    for name, counts in added.items():
        total.update(counts)
        rows.append(f"| {name.removesuffix('.md')} | {' | '.join(str(counts[c]) for c in cols)} |")
    rows.append(f"| **Total** | {' | '.join(f'**{total[c]}**' for c in cols)} |")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("inputs", type=Path, nargs="+", metavar="INPUT")
    ap.add_argument("--date", required=True, help="date of spec and pending entries")
    ap.add_argument("--tag", required=True, help='e.g. "velociraptor release pass"')
    ap.add_argument(
        "--full",
        action="store_true",
        help="every file a report touches was run in full: mark its unreported cases pending",
    )
    ap.add_argument("--tests-dir", type=Path, default=Path("docs/qa/tests"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        ap.error("--date must be YYYY-MM-DD")
    if not args.tag.strip():
        ap.error("--tag must not be empty")
    if not args.tests_dir.is_dir():
        ap.error(f"no such folder: {args.tests_dir}")
    for path in args.inputs:
        if not path.is_file():
            ap.error(f"no such file: {path}")

    try:
        plan = make_plan(args.inputs, args.tests_dir, args.date, args.tag, args.full)
    except CompileError as e:
        problems = str(e).split("\n")
        for p in problems:
            print(f"!! {p}", file=sys.stderr)
        print(f"{len(problems)} problem(s); nothing written", file=sys.stderr)
        return 1
    if not args.dry_run:
        write_plan(plan, args.tests_dir)

    print(f"Entries {'that would be ' if args.dry_run else ''}added:\n")
    print(summary_table(plan.added))
    for name, tcs in plan.unreported.items():
        print(f"\nNot reported, {name}: {', '.join(tcs)}")
    if plan.several:
        print("\nMore than one result kept:")
        for line in plan.several:
            print(f"  {line}")
    for name, heads in plan.left_out.items():
        if heads:
            print(f"\nLeft out of {name} (not a case result):")
            for head in heads:
                print(f"  {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
