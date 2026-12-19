#!/usr/bin/env python3
"""Print Kai's startup state report (`.claude/team-roles/kai.md` step 3, #1195).

Usage:
    uv run python scripts/kai_status.py [--no-fetch]

Gathers what kai.md step 3 used to have Kai rebuild by hand, one section per
query, and prints it. It only reads: no labels, comments, or branch changes.
The one exception is a `git fetch origin develop` (skipped with `--no-fetch`),
which moves only the remote-tracking ref, so the Dependabot section compares
against the real `origin/develop` rather than a stale copy.

The judgment calls stay in kai.md: community intake labeling, lane collisions,
which ticket to queue next, and every merge. This script just lays out the
state those rules act on. A section that fails for any reason prints
`ERROR:` and the report carries on, so one missing permission (e.g.
advisories) or missing tool doesn't hide the rest — and the exit code still
reports the failure.

`gh` infers the repo from the git remote (and `gh api` fills `{owner}/{repo}`
from it), so the repo slug isn't hardcoded. The maintainer logins, lane map,
and project name below are this repo's own.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

ROOT = Path(__file__).resolve().parent.parent

# Maintainer accounts. kai.md decides "outside contributor" by login, not by
# GitHub's authorAssociation, which reports kh-kev as NONE. Keep this in sync
# with kai.md's "Community intake" list.
MAINTAINERS = frozenset({"khuisman", "kh-kev"})

# Dev slot → its lane label. QA slots follow their Dev's lane.
LANE_OF_DEV = {"ash": "lane-a", "jay": "lane-b"}

PROJECT_NAME = "mcp-gee-sweet"

CI_YML = ".github/workflows/ci.yml"


class CommandError(RuntimeError):
    pass


class SectionFailed(Exception):
    """A section's failure that must not drop the lines it already drew
    (#1863): `main()` prints the partial lines instead of a bare `ERROR:` and
    still fails the report, so the Dependabot section can keep its MALWARE:
    lines while returning exit code 1 again (#1843)."""

    def __init__(self, lines: list[str], error: BaseException) -> None:
        super().__init__(f"{type(error).__name__}: {error}")
        self.lines = lines


def run(cmd: list[str], cwd: Path = ROOT) -> str:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except OSError as e:  # e.g. `gh` not on PATH
        raise CommandError(f"`{cmd[0]}` could not run: {e}") from e
    if proc.returncode != 0:
        raise CommandError(
            f"`{' '.join(cmd)}` failed: {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout


def gh_json(args: list[str]) -> list:
    out = run(["gh", *args])
    return json.loads(out) if out.strip() else []


# --- Pure classification (unit-tested) -------------------------------------


def is_outside_contributor(author: dict) -> bool:
    return not author.get("is_bot") and author.get("login") not in MAINTAINERS


def branch_owner(head_ref: str) -> str | None:
    """The slot name in `<type>/<name>/...`, or None for any other shape."""
    parts = head_ref.split("/")
    return parts[1] if len(parts) >= 3 else None


def is_ticket_branch(head_ref: str, dev: str) -> bool:
    """`<type>/<dev>/issue-<n>`, the shape dev.md names for a ticket branch."""
    return re.fullmatch(rf"[^/]+/{re.escape(dev)}/issue-\d+", head_ref) is not None


def parse_worktrees(porcelain: str, main: Path) -> dict[str, str]:
    """`git worktree list --porcelain` → {slot name or path: branch}.

    A worktree under `<main>/.claude/worktrees/` is keyed by its slot name; any
    other one by its full path, so a directory that happens to be named `ash`
    elsewhere can't stand in for that slot. The main checkout is left out:
    the checkout section covers it.
    """
    slots = main / ".claude" / "worktrees"
    out: dict[str, str] = {}
    path: Path | None = None
    for ln in porcelain.splitlines():
        if ln.startswith("worktree "):
            path = Path(ln.removeprefix("worktree "))
            continue
        if path is None or path == main:
            continue
        if ln.startswith("branch "):
            branch = ln.removeprefix("branch refs/heads/")
        elif ln == "detached":
            branch = "(detached)"
        else:
            continue
        out[path.name if path.parent == slots else str(path)] = branch
    return out


def _version(text: str | None) -> Version | None:
    if not text:
        return None
    try:
        return Version(text)
    except InvalidVersion:
        return None


_BUMP_RE = re.compile(r"\bbump (?P<pkg>\S+) from (?P<old>\S+) to (?P<new>\S+)", re.IGNORECASE)


def dependabot_pr_target(title: str) -> tuple[str, str] | None:
    """(package, target version) from a Dependabot title, or None.

    Only the single-package `bump X from A to B` form; a grouped bump names no
    one package, so it never counts as a package's fix PR.
    """
    m = _BUMP_RE.search(title)
    return (canonicalize_name(m["pkg"]), m["new"]) if m else None


def locked_versions(lock_text: str) -> dict[str, list[str]]:
    """Package name → every version uv.lock pins it at (markers can split one)."""
    out: dict[str, list[str]] = {}
    for pkg in tomllib.loads(lock_text).get("package", []):
        # The project's own editable entry has no version; nothing to compare.
        if "version" in pkg:
            out.setdefault(canonicalize_name(pkg["name"]), []).append(pkg["version"])
    return out


def fix_status(
    highest_fix: str | None,
    locked: list[str],
    pr_targets: list[tuple[int, str]],
) -> str:
    """kai.md step 3's fix status: exactly one of fixed on develop, an open
    Dependabot PR, or no fix.

    Fixed on develop means every locked version is at or above the highest
    fix, which is how an alert can stay open after its fix merged (Dependabot
    closes it only on a later scan). A PR counts only if it bumps to at least
    the highest fix.
    """
    fix = _version(highest_fix)
    if fix is None:
        return "no fix (no patched version published)"
    locked_v = [v for v in map(_version, locked) if v is not None]
    if locked_v and min(locked_v) >= fix:
        return f"fixed on develop ({', '.join(locked)} >= {highest_fix})"
    for number, target in pr_targets:
        tv = _version(target)
        if tv is not None and tv >= fix:
            return f"open Dependabot PR #{number} (-> {target})"
    return f"no fix (locked {', '.join(locked) or 'not in uv.lock'}, needs >= {highest_fix})"


def package_status(
    fixes: list[str | None],
    locked: list[str],
    pr_targets: list[tuple[int, str]],
) -> str:
    """Fix status for one package's alerts, given each alert's patched version.

    An alert with no patched version can't be fixed, but it doesn't hide a
    PR or a develop fix that closes the package's other alerts: the status is
    computed over the patched ones and the rest are counted alongside it.
    """
    patched = [v for f in fixes if (v := _version(f)) is not None]
    if not patched:
        return fix_status(None, locked, pr_targets)
    status = fix_status(str(max(patched)), locked, pr_targets)
    unpatched = len(fixes) - len(patched)
    if unpatched:
        status += (
            f"; covers {len(patched)} of {len(fixes)} alerts, {unpatched} with no patched version"
        )
    return status


def user_reach(invert_tree: str) -> str:
    """Classify `uv tree --invert --package X` output.

    A path ending at the project with no `(group: ...)` is a runtime path, so
    the package ships; `(extra: ...)` ships to anyone installing that extra.
    Only paths that all end in a dependency group are dev-only. Don't use the
    alert's own `scope` field instead: it reported pre-commit's virtualenv as
    runtime (2026-10-23).
    """
    roots = [
        ln for ln in invert_tree.splitlines() if re.search(rf"\b{re.escape(PROJECT_NAME)}\b", ln)
    ]
    if not roots:
        return "not reached from this project"
    if any("(group:" not in ln and "(extra:" not in ln for ln in roots):
        return "ships to users"
    if any("(extra:" in ln for ln in roots):
        extras = sorted(set(re.findall(r"\(extra: ([^)]+)\)", "\n".join(roots))))
        return f"ships with extra(s): {', '.join(extras)}"
    groups = sorted(set(re.findall(r"\(group: ([^)]+)\)", "\n".join(roots))))
    return f"dev-only (group: {', '.join(groups)})"


# `${{ matrix.python-version }}`, with any inner spacing (#1904), in either of
# GitHub's spellings (`matrix['python-version']`) and in any case, since its
# contexts are case-insensitive (#1934).
_PYTHON_VERSION_TEMPLATE = re.compile(
    r"\$\{\{\s*matrix(?:\.python-version|\[\s*'python-version'\s*\])\s*\}\}", re.IGNORECASE
)


# A PR's ci.yml is untrusted, and YAML aliases and a template repeated in a name
# let a small file expand to gigabytes, so each step from the text to the
# printed line has its own bound (#1934): the text, every matrix list, the
# number of names, each name or version before it's expanded, and the names
# printed. `_parse_lint_and_test_names` refuses merge keys too. Past any bound
# but the last, the copy counts as one that can't be parsed. GitHub itself
# allows at most 256 jobs per matrix; this repo's ci.yml is about 2 KB.
CI_YML_MAX_CHARS = 64 * 1024
CI_NAMES_MAX = 256
CI_NAME_MAX_CHARS = 200
CI_NAMES_SHOWN = 10


def _bounded(value, limit: int):
    """`value` (a string or a list), or ValueError when it's longer than `limit`."""
    if len(value) > limit:
        raise ValueError(f"ci.yml holds a {type(value).__name__} longer than {limit}")
    return value


def _matrix_python_versions(matrix: dict) -> list[str]:
    """The python-version values a matrix defines: the top-level list,
    minus a single-key `exclude` that drops one, plus `include` entries
    that add one (#1904). In that order, as GitHub does it: an `include`
    survives an `exclude` of the same version (#1934).

    YAML loads an unquoted `3.10` as the float 3.1, and the name has to
    match what GitHub renders, so numbers pass through `str()` — best
    available — while anything else (bools, nulls, nested structures) is
    skipped rather than crashing the section. Raises ValueError on a list or
    a version past its bound.
    """

    def scalar(value) -> str | None:
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return None
        return _bounded(str(value), CI_NAME_MAX_CHARS)

    def entries(key: str) -> list:
        value = matrix.get(key)
        return _bounded(value, CI_NAMES_MAX) if isinstance(value, list) else []

    versions = [s for v in entries("python-version") if (s := scalar(v)) is not None]
    # A single-key exclude drops that version outright; one naming more keys
    # pins a combination, not the version, so it stays.
    dropped = {
        scalar(entry["python-version"])
        for entry in entries("exclude")
        if isinstance(entry, dict) and set(entry) == {"python-version"}
    }
    versions = [v for v in versions if v not in dropped]
    for entry in entries("include"):
        if isinstance(entry, dict) and (s := scalar(entry.get("python-version"))) is not None:
            versions.append(s)
    return versions


def expected_lint_and_test_names(
    ci_path: Path | None = None, *, text: str | None = None
) -> list[str]:
    """Every `Lint and test` check name ci.yml defines: the matrix job's
    `name:` expanded once per python-version, plus each other job's that
    starts the same way — the same set merge-pr.md step 2 counts, each name
    checked (#1879, #1880). A name whose template can't be expanded is kept
    as written, `${{` included (#1934). `text` is a ci.yml's content, read instead of
    `ci_path` (a PR head's copy, #1903). An unreadable workflow yields []:
    the caller falls back to the old any-prefix verdict rather than
    guessing."""
    try:
        if text is None:
            text = (ci_path or ROOT / CI_YML).read_text(encoding="utf-8")
        return _parse_lint_and_test_names(text)
    except Exception:
        # Any failure, PyYAML missing included: a ci.yml that can't be read
        # or parsed must not blank the whole Open PRs section (#1903).
        return []


def _parse_lint_and_test_names(text: str) -> list[str]:
    """The names in a ci.yml's content. Raises on one it can't parse, so a
    caller with another copy to try can tell that from "defines none"."""
    _bounded(text, CI_YML_MAX_CHARS)
    # Lazy: PyYAML rides in with mkdocs's dev sync, which the script's own
    # `uv run` docstring already assumes, and the import stays off the
    # module-import path (#1871's shown_path precedent).
    import yaml

    class Loader(yaml.SafeLoader):
        """SafeLoader without `<<` merge keys, which GitHub doesn't accept in a
        workflow: nested, each line doubles the work, so 500 bytes can hang
        the parse. With no flattening step, a `<<` key is an unknown tag and
        raises."""

        def flatten_mapping(self, node):
            pass

    return _lint_and_test_names(yaml.load(text, Loader=Loader))


def _lint_and_test_names(workflow: object) -> list[str]:
    # A PR's copy is untrusted input (#1903): skip any node that isn't the
    # shape expected (a `fromJSON` matrix, an empty `jobs:`, a bare-string
    # job) rather than raise and blank the whole Open PRs section.
    jobs = workflow.get("jobs") if isinstance(workflow, dict) else None
    names: list[str] = []
    for job in jobs.values() if isinstance(jobs, dict) else []:
        if not isinstance(job, dict):
            continue
        name = job.get("name")
        if not isinstance(name, str) or not name.startswith("Lint and test"):
            continue
        _bounded(name, CI_NAME_MAX_CHARS)
        strategy = job.get("strategy")
        matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
        versions = _matrix_python_versions(matrix) if isinstance(matrix, dict) else []
        if len(names) + max(len(versions), 1) > CI_NAMES_MAX:
            raise ValueError(f"ci.yml defines more than {CI_NAMES_MAX} Lint and test jobs")
        # A function replacement, so a backslash in a PR's version string is
        # text, not a group reference (#1903). A name that still holds a
        # template stays in the list: `summarize_checks` reports it as
        # unchecked rather than dropping it silently (#1934).
        names.extend(
            [_PYTHON_VERSION_TEMPLATE.sub(lambda _, v=v: v, name) for v in versions] or [name]
        )
    return list(dict.fromkeys(names))


def ci_yml_at(ref: str) -> str | None:
    """ci.yml's content at `ref` (a PR's merge ref, a commit SHA or
    `origin/develop`), or None when it can't be read there. A local
    `git show` first; a fork PR's head usually isn't in the local object
    store, and a merge ref never is, so then the contents API, which serves
    both (#1903)."""
    try:
        return run(["git", "show", f"{ref}:{CI_YML}"])
    except CommandError:
        pass
    if ref.startswith("origin/"):
        return None
    try:
        return run(
            [
                "gh",
                "api",
                "-H",
                "Accept: application/vnd.github.raw",
                f"repos/{{owner}}/{{repo}}/contents/{CI_YML}?ref={ref}",
            ]
        )
    except CommandError:
        return None


def expected_names_for_pr(
    number: int | None,
    sha: str | None,
    cache: dict[str, list[str]],
    read: Callable[[str], str | None] = ci_yml_at,
) -> list[str]:
    """The `Lint and test` names a PR's CI run should report (#1903). A
    `pull_request` run takes its workflow from the merge commit
    (`refs/pull/<n>/merge`, the head merged into develop), so that copy is
    read first: a PR that adds or drops a matrix version, and a develop
    that did since the PR branched, both count. A PR with conflicts has no
    merge ref, so then the head's copy, then `origin/develop`'s; a copy that
    can't be read or parsed is passed over the same way. Never the
    working tree's, which may be stale or on another branch. Cached per PR
    number and head SHA, so each copy is read once per report."""

    def names_at(ref: str) -> list[str] | None:
        # One backstop over the read and the parse: a PR's ci.yml is
        # untrusted, and any failure on it means "try the next copy".
        try:
            text = read(ref)
            return None if text is None else _parse_lint_and_test_names(text)
        except Exception:
            return None

    key = f"{number}:{sha}"
    if key not in cache:
        refs = [f"refs/pull/{number}/merge"] if number is not None else []
        refs += [sha] if sha else []
        names = next((n for ref in refs if (n := names_at(ref)) is not None), None)
        if names is None:
            if "origin/develop" not in cache:
                cache["origin/develop"] = names_at("origin/develop") or []
            names = cache["origin/develop"]
        cache[key] = names
    return cache[key]


def summarize_checks(rollup: list[dict], expected: list[str] | None = None) -> str:
    """One-line CI summary that also flags a missing `Lint and test` entry,
    which merge-pr.md step 2 treats as not-run, not as passing. The expected
    names come from ci.yml and each is checked by name (#1880): with six
    `Lint and test` jobs, one GitHub left out of the rollup once read as all
    green. A name still holding a `${{` template can't be matched, so it's
    listed as unchecked (#1934)."""
    if expected is None:
        expected = expected_lint_and_test_names()
    counts: dict[str, int] = {}
    present: set[str] = set()
    for check in rollup or []:
        name = check.get("name") or check.get("context") or ""
        if name.startswith("Lint and test"):
            present.add(name)
        # A CheckRun has a conclusion once it completes; a StatusContext has a state.
        state = (check.get("conclusion") or check.get("state") or "PENDING").upper()
        counts[state] = counts.get(state, 0) + 1
    parts = [f"{n} {s.lower()}" for s, n in sorted(counts.items())]
    summary = ", ".join(parts) or "no checks"
    checkable = [n for n in expected if "${{" not in n]
    if not checkable and not present:
        # No name to check against: keep the old prefix verdict.
        summary += "; Lint and test ABSENT"
    absent = [n for n in checkable if n not in present]
    unchecked = [n for n in expected if "${{" in n]
    return summary + _name_list("Lint and test ABSENT", absent) + _name_list("unchecked", unchecked)


def _name_list(label: str, names: list[str]) -> str:
    """`; <label>: <name>` per name, for job names from a PR's ci.yml: each is
    made safe for one line, and only the first few are listed, so the file
    can't forge a line of the report or flood it."""
    text = "".join(f"; {label}: {clean_text(n)}" for n in names[:CI_NAMES_SHOWN])
    hidden = len(names) - CI_NAMES_SHOWN
    return f"{text}; {label}: {hidden} more" if hidden > 0 else text


def solo_only_conflict(rfd: list[dict]) -> bool:
    """True when a `solo-only` ticket is ready alongside any other ready ticket.

    A solo-only ticket alone in the queue is the correct state (kai.md
    "Ticket triage and labeling"), so it isn't flagged.
    """
    return len(rfd) > 1 and any("solo-only" in _labels(i) for i in rfd)


def age_days(iso: str, now: datetime) -> int:
    return (now - datetime.fromisoformat(iso.replace("Z", "+00:00"))).days


def _labels(item: dict) -> list[str]:
    return [lb["name"] for lb in item.get("labels", [])]


# kai.md "Stalled community PRs": a community PR is stalled once it has carried
# `awaiting-contributor` this many days with no push and no reply since.
STALL_DAYS = 14


def _event_time(event: dict) -> str | None:
    """When a timeline event, review, or review comment happened. A review has
    `submitted_at` and a commit only its git committer date; everything else
    has `created_at`. GitHub writes every one as UTC ending in `Z`, so they
    compare as strings."""
    return (
        event.get("created_at")
        or event.get("submitted_at")
        or (event.get("committer") or {}).get("date")
    )


def _login(item: dict) -> str | None:
    return (item.get("actor") or item.get("user") or {}).get("login")


def waiting_days(activity: dict, author: str, now: datetime) -> int | None:
    """Days a PR has waited on its contributor, or None if it isn't waiting.

    `activity` is what `fetch_pr_activity` returns. The wait starts at the
    latest `awaiting-contributor` label event and ends at:
    - a push to the branch after it, by anyone. The head commit's push time is
      when GitHub created its first check suite (CI runs on every push to a
      PR), not its git committer date, which the committer sets: a commit made
      before the label and pushed after it still counts. With no check suite,
      the timeline's committer dates are all there is. A force-push event
      counts too, since it can move the head back to an older commit.
    - a comment or review by the PR's author, including a reply inside a
      review thread, which the issue timeline leaves out.
    """
    timeline = activity["timeline"]
    start = None
    for e in timeline:
        if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == (
            "awaiting-contributor"
        ):
            t = _event_time(e)
            if t and (start is None or t > start):
                start = t
    if start is None:
        return None

    pushed = [activity.get("head_pushed_at")]
    if pushed[0] is None:
        pushed = [_event_time(e) for e in timeline if e.get("event") == "committed"]
    pushed += [_event_time(e) for e in timeline if e.get("event") == "head_ref_force_pushed"]
    if any(t and t > start for t in pushed):
        return None

    replies = [e for e in timeline if e.get("event") in ("commented", "reviewed")]
    replies += activity["reviews"] + activity["review_comments"]
    if any(_login(r) == author and (_event_time(r) or "") > start for r in replies):
        return None
    return age_days(start, now)


# --- Session status files (#1557) -------------------------------------------

# Each session writes `.workspace/status.json` in its own checkout
# (`team-member.md` §4 "Status file"): the main checkout's is Kai's, and each
# `.claude/worktrees/<name>/` holds that slot's. Every field is required.
STATUS_FILE = Path(".workspace") / "status.json"
STATUS_FIELDS = ("name", "updated", "state", "pr", "issue", "round", "doing", "waiting_on")
STATUS_STATES = frozenset({"working", "waiting-user", "waiting-agent", "idle"})

# The persistent team slots under `.claude/worktrees/`. The source is
# WORKTREE_ROLES in scripts/setup_team.sh, which creates them; keep the two
# lists the same (tests/test_kai_status.py fails when they differ).
TEAM_SLOTS = ("ash", "sky", "jay", "kit", "rio", "aziz", "amy", "joy", "bob")

# A session writes its status at every turn end, so a `working` entry this old
# means the session most likely died or stopped mid-turn without writing it
# again. Two hours is longer than any single turn the team runs (a full live QA
# pass included), so a turn still in progress doesn't flag.
STALE_WORKING = timedelta(hours=2)

# A status file is written by a session, but anything with access to the
# checkout can put one there: it's read as data and never trusted further.
# Larger files aren't parsed, and printed text is cut to this many characters.
STATUS_MAX_BYTES = 16 * 1024
STATUS_TEXT_LIMIT = 160

_UPDATED_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z")
# `qa.md` steps 7-8: a verdict comment's first line.
_QA_VERDICT_RE = re.compile(r"## QA round (\d+) \(([^)]*)\) @ ([0-9a-fA-F]+): (.+)")


def clean_text(value: object, limit: int = STATUS_TEXT_LIMIT) -> str:
    """Untrusted text made safe to print on one line: every control or other
    non-printable character (an ANSI escape included) becomes `?`, whitespace
    runs collapse to one space, and the result is cut to `limit` characters."""
    text = " ".join(str(value).split())
    text = "".join(c if c.isprintable() else "?" for c in text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _is_number(value: object) -> bool:
    # bool is an int subclass; `true` is not a PR number.
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def parse_status(raw: str) -> tuple[dict | None, str | None]:
    """(status, None) for a well-formed status file, else (None, problem).

    The problem text describes the file's shape only and never echoes its
    content, except cleaned field names.
    """
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as e:  # RecursionError: nesting deeper than json can parse
        return None, f"not valid JSON ({type(e).__name__})"
    if not isinstance(data, dict):
        return None, f"not a JSON object ({type(data).__name__})"
    missing = [f for f in STATUS_FIELDS if f not in data]
    if missing:
        return None, f"missing field(s): {', '.join(missing)}"
    problems = []
    for field in ("name", "doing"):
        if not isinstance(data[field], str) or not data[field].strip():
            problems.append(f"{field} is not a non-empty string")
    if not isinstance(data["updated"], str) or not _UPDATED_RE.fullmatch(data["updated"]):
        problems.append("updated is not YYYY-MM-DDTHH:MMZ")
    else:
        try:
            _parse_time(data["updated"])
        except ValueError:
            problems.append("updated is not a real UTC time")
    # A list or object isn't hashable, so test the type before the set lookup.
    if not isinstance(data["state"], str) or data["state"] not in STATUS_STATES:
        problems.append(f"state is not one of {', '.join(sorted(STATUS_STATES))}")
    for field in ("pr", "issue", "round"):
        if data[field] is not None and not _is_number(data[field]):
            problems.append(f"{field} is not a positive integer or null")
    if data["waiting_on"] is not None and not isinstance(data["waiting_on"], str):
        problems.append("waiting_on is not a string or null")
    if problems:
        return None, "; ".join(problems)
    return data, None


def read_status(path: Path) -> tuple[dict | None, str | None]:
    """`parse_status` for a file on disk. A missing file is (None, None): the
    session published no status, which never means idle.

    Only a regular file is read. Opening a FIFO blocks until something writes
    to it, which would hang the whole report, so the type is checked with
    `lstat` (a symlink is refused too, never followed) before opening. The
    open itself is non-blocking and refuses a symlink, and the opened file is
    checked again, so a swap between the check and the open can't block it.
    """
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None, None
    except OSError as e:
        return None, f"unreadable ({type(e).__name__})"
    if not stat.S_ISREG(mode):
        return None, "not a regular file"
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None, None
    except OSError as e:
        return None, f"unreadable ({type(e).__name__})"
    try:
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None, "not a regular file"
            raw = f.read(STATUS_MAX_BYTES + 1)
    except OSError as e:
        return None, f"unreadable ({type(e).__name__})"
    if len(raw) > STATUS_MAX_BYTES:
        return None, f"larger than {STATUS_MAX_BYTES} bytes"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not UTF-8"
    return parse_status(text)


def status_slots(root: Path) -> list[tuple[str, Path]]:
    """(slot label, status file path) for the main checkout (Kai's) and each
    persistent team slot, main checkout first. Throwaway worktrees under
    `.claude/worktrees/` (an `agent-*` one, say) hold no team session."""
    worktrees = root / ".claude" / "worktrees"
    return [("main checkout", root / STATUS_FILE)] + [
        (name, worktrees / name / STATUS_FILE) for name in TEAM_SLOTS
    ]


def format_age(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes}m"
    if minutes < 48 * 60:
        return f"{minutes // 60}h{minutes % 60:02d}m"
    return f"{minutes // (24 * 60)}d"


def newest_qa_verdict(pr_view: dict) -> tuple[datetime, str] | None:
    """(posted at, first line) of the newest `## QA round ...` verdict on a PR,
    from its comments or its reviews, or None if it has none. `pr_view` comes
    from this repo's PR with that number."""
    found: list[tuple[datetime, str]] = []
    for item in [*(pr_view.get("comments") or []), *(pr_view.get("reviews") or [])]:
        lines = (item.get("body") or "").strip().splitlines()
        at = item.get("createdAt") or item.get("submittedAt")
        if not lines or not at or not _QA_VERDICT_RE.fullmatch(lines[0].strip()):
            continue
        try:
            found.append((_parse_time(at), lines[0].strip()))
        except ValueError:
            continue
    return max(found, key=lambda v: v[0]) if found else None


def session_flags(
    status: dict, now: datetime, open_numbers: set[int], pr_view: dict | None
) -> list[str]:
    """FLAG text for one well-formed status. `pr_view` is `fetch_pr_view`'s
    result for its claimed PR, or None if it claims none."""
    flags = []
    if status["state"] == "idle":
        held = [
            f"{label} #{status[field]}"
            for field, label in (("pr", "PR"), ("issue", "issue"))
            if status[field] is not None
        ]
        if held:
            flags.append(
                f"idle but still names {' and '.join(held)}; letting go sets pr and issue "
                "to null, so this claims nothing"
            )
    updated = _parse_time(status["updated"])
    if updated - now > timedelta(minutes=5):
        flags.append("updated is in the future")
    elif status["state"] == "working" and now - updated > STALE_WORKING:
        flags.append(
            f"still working after {format_age(now - updated)} with no update "
            f"(threshold {format_age(STALE_WORKING)}); the session may have stopped"
        )
    pr = status["pr"]
    if pr is None or pr_view is None or status["state"] == "idle":
        return flags
    state = (pr_view.get("state") or "").upper()
    if pr not in open_numbers and state in ("MERGED", "CLOSED"):
        flags.append(f"claims PR #{pr}, which is {state.lower()}")
    if status["state"] == "waiting-agent" and (verdict := newest_qa_verdict(pr_view)):
        # `updated` has minute precision, and a QA session writes it in the
        # same minute it posts its verdict: only a verdict from a later minute
        # is newer than the status.
        posted, line = verdict
        if posted.replace(second=0, microsecond=0) > updated:
            flags.append(
                f"waiting-agent on PR #{pr}, but a QA verdict was posted after this status "
                f"({posted:%Y-%m-%dT%H:%MZ}): {clean_text(line)}"
            )
    return flags


# Open team PRs that no session holds by design, so they never need a claim:
# Kai's running roadmap PR (`docs/kai/roadmap-<date>`, once `doc/`) and a
# role's `doc/<name>/retro-<date>` PR, which claims no ticket.
_UNHELD_BRANCH_RE = re.compile(r"docs?/kai/roadmap-.*|docs?/[^/]+/retro-.*")


def needs_claim(pr: dict) -> bool:
    """Whether an open PR should be claimed by some session's status file.

    Only a team PR (a maintainer's, not a bot's, not `community`) does, and
    not one held by nobody by design: a `parked` PR (kai.md "Parked PRs" frees
    its lane and clears its Dev), a draft, the running roadmap PR, or a retro
    PR.
    """
    author = pr["author"]
    if author.get("is_bot") or author.get("login") not in MAINTAINERS:
        return False
    labels = _labels(pr)
    if "community" in labels or "parked" in labels or pr.get("isDraft"):
        return False
    return not _UNHELD_BRANCH_RE.fullmatch(pr["headRefName"])


def describe_status(status: dict, now: datetime) -> str:
    holds = [
        f"{label} #{status[field]}"
        for field, label in (("pr", "PR"), ("issue", "issue"))
        if status[field] is not None
    ]
    if status["round"] is not None:
        holds.append(f"round {status['round']}")
    age = format_age(max(now - _parse_time(status["updated"]), timedelta(0)))
    text = (
        f"{clean_text(status['name'], 40)}: {status['state']}; "
        f"{', '.join(holds) or 'holds nothing'}; updated {age} ago; "
        f"doing: {clean_text(status['doing'])}"
    )
    if status["waiting_on"]:
        text += f"; waiting on: {clean_text(status['waiting_on'])}"
    return text


# --- Sections ---------------------------------------------------------------


def main_checkout() -> Path:
    """The main checkout, even when this script runs from a worktree's copy."""
    common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()
    return Path(common).parent


def section_checkout() -> list[str]:
    main = main_checkout()
    branch = run(["git", "branch", "--show-current"], cwd=main).strip() or "(detached)"
    dirty = run(["git", "status", "--short"], cwd=main).splitlines()
    behind = run(["git", "rev-list", "--count", "HEAD..origin/develop"], cwd=main).strip()
    lines = [
        f"branch: {branch}",
        f"working tree: {'clean' if not dirty else f'{len(dirty)} changed path(s)'}",
    ]
    lines.append(f"behind origin/develop: {behind} commit(s)")
    if branch != "develop" or dirty:
        lines.append("FLAG: kai.md step 2 expects develop and clean")
    return lines


def section_worktrees() -> tuple[list[str], dict[str, str]]:
    main = main_checkout()
    slots = main / ".claude" / "worktrees"
    branches = parse_worktrees(run(["git", "worktree", "list", "--porcelain"]), main)
    lines = []
    for name, branch in sorted(branches.items()):
        state = "idle" if branch == f"team/{name}" else "busy"
        dirty = ""
        wt = slots / name
        if wt.is_dir():
            n = len(run(["git", "status", "--short"], cwd=wt).splitlines())
            dirty = f", {n} uncommitted" if n else ""
        lines.append(f"{name:<12} {branch}  [{state}{dirty}]")
    return lines, branches


def lane_state(dev: str, slot_branch: str | None, dev_prs: list[dict]) -> str:
    """Whether a Dev lane is free or busy (kai.md step 4, #1250).

    Only a ticket branch's PR holds the lane: a `doc/<dev>/retro-<date>` PR
    claims no issue, and dev.md's pickup doesn't wait on it. A `parked` PR
    doesn't hold it either: neither the PR nor the slot still sitting on its
    branch (dev.md treats that slot as idle). An unknown slot branch counts as
    busy, so a missing worktree never reads as free.
    """
    tickets = [p for p in dev_prs if is_ticket_branch(p["headRefName"], dev)]
    if any("parked" not in _labels(p) for p in tickets):
        return "busy"
    parked_branches = {p["headRefName"] for p in tickets}
    if slot_branch == f"team/{dev}" or slot_branch in parked_branches:
        return "free"
    return "busy"


def section_lanes(branches: dict[str, str], prs: list[dict], rfd: list[dict]) -> list[str]:
    lines = []
    for dev, lane in LANE_OF_DEV.items():
        queued = [f"#{i['number']}" for i in rfd if lane in _labels(i)]
        mine = [p for p in prs if branch_owner(p["headRefName"]) == dev]
        tickets = [p for p in mine if is_ticket_branch(p["headRefName"], dev)]
        active = [f"#{p['number']}" for p in tickets if "parked" not in _labels(p)]
        parked = [f"#{p['number']}" for p in tickets if "parked" in _labels(p)]
        lines.append(
            f"{lane} ({dev}): {lane_state(dev, branches.get(dev), mine)}; "
            f"slot on {branches.get(dev, '?')}; queued {', '.join(queued) or 'nothing'}; "
            f"open PR {', '.join(active) or 'none'}; parked {', '.join(parked) or 'none'}"
        )
    return lines


def section_prs(
    prs: list[dict],
    expected_for: Callable[[int | None, str | None], list[str]] | None = None,
) -> list[str]:
    cache: dict[str, list[str]] = {}

    def from_pr(number: int | None, sha: str | None) -> list[str]:
        return expected_names_for_pr(number, sha, cache)

    lookup = expected_for or from_pr
    lines = []
    for p in prs:
        expected = lookup(p.get("number"), p.get("headRefOid"))
        draft = " DRAFT" if p.get("isDraft") else ""
        lines.append(
            f"#{p['number']} [{p['author']['login']}] {p['headRefName']}{draft}\n"
            f"      {p['title']}\n"
            f"      labels: {', '.join(_labels(p)) or '-'} | CI: {summarize_checks(p.get('statusCheckRollup') or [], expected)}"
        )
    return lines or ["none"]


def section_rfd(rfd: list[dict]) -> list[str]:
    lines = []
    for i in rfd:
        labels = _labels(i)
        lanes = [lb for lb in labels if lb in LANE_OF_DEV.values()]
        where = lanes[0] if lanes else "on deck"
        lines.append(f"#{i['number']} ({where}) {i['title']}  [{', '.join(labels)}]")
        if lanes and "good first issue" in labels:
            lines.append(
                f"      FLAG: carries both good first issue and {lanes[0]} (kai.md: fix on sight)"
            )
    if solo_only_conflict(rfd):
        lines.append("FLAG: a solo-only ticket is ready-for-development alongside other tickets")
    return lines or ["none"]


def _gh_api_items(path: str) -> list[dict]:
    """Every item of a paginated `gh api` list endpoint."""
    out = run(["gh", "api", "--paginate", path, "--jq", ".[]"])
    return [json.loads(ln) for ln in out.splitlines() if ln.strip()]


def fetch_pr_activity(number: int, head_sha: str) -> dict:
    """What `waiting_days` reads for one PR: its issue timeline, its reviews
    and review-thread comments (a thread reply is in neither the timeline nor
    the reviews list), and when its head commit was pushed (the earliest check
    suite GitHub created for it, None if there is none)."""
    repo = "repos/{owner}/{repo}"
    suites = run(
        [
            "gh",
            "api",
            f"{repo}/commits/{head_sha}/check-suites",
            "--jq",
            "[.check_suites[].created_at] | min",
        ]
    ).strip()
    return {
        "timeline": _gh_api_items(f"{repo}/issues/{number}/timeline?per_page=100"),
        "reviews": _gh_api_items(f"{repo}/pulls/{number}/reviews?per_page=100"),
        "review_comments": _gh_api_items(f"{repo}/pulls/{number}/comments?per_page=100"),
        "head_pushed_at": None if suites in ("", "null") else suites,
    }


def section_community(
    prs: list[dict],
    issues: list[dict],
    now: datetime,
    fetch: Callable[[int, str], dict] = fetch_pr_activity,
) -> list[str]:
    lines = []
    for kind, items in (("PR", prs), ("issue", issues)):
        for item in items:
            if not is_outside_contributor(item["author"]):
                continue
            labels = _labels(item)
            if "community" not in labels:
                lines.append(
                    f"needs intake: {kind} #{item['number']} [{item['author']['login']}] {item['title']}"
                )
            elif kind == "PR" and "needs-ticket" in labels:
                lines.append(
                    f"re-check issue refs: PR #{item['number']} still carries needs-ticket"
                )
            elif kind == "issue" and "verify-content" in labels:
                lines.append(f"waiting for reproduction: issue #{item['number']} {item['title']}")
            if kind == "PR" and "awaiting-contributor" in labels:
                try:
                    activity = fetch(item["number"], item["headRefOid"])
                except Exception as e:  # one PR's failed fetch never hides the section
                    lines.append(
                        f"stall check failed: PR #{item['number']}: {type(e).__name__}: {e}"
                    )
                    continue
                days = waiting_days(activity, item["author"]["login"], now)
                if days is not None and days >= STALL_DAYS:
                    edits = (
                        "maintainer edits allowed"
                        if item.get("maintainerCanModify")
                        else "no maintainer edits"
                    )
                    lines.append(
                        f"stalled: PR #{item['number']} [{item['author']['login']}] "
                        f"{days}d awaiting-contributor, {edits}  {item['title']}"
                    )
    return lines or ["nothing to do"]


def fetch_pr_view(number: int) -> dict:
    """A claimed PR's state and the comments and reviews its QA verdicts are in."""
    out = run(["gh", "pr", "view", str(number), "--json", "state,comments,reviews"])
    return json.loads(out)


def section_sessions(
    prs: list[dict],
    now: datetime,
    root: Path | None = None,
    fetch: Callable[[int], dict] = fetch_pr_view,
) -> list[str]:
    """One line per session status file (#1557), each followed by its FLAGs,
    then a FLAG for every open team PR no status claims."""
    root = root or main_checkout()
    open_numbers = {p["number"] for p in prs}
    views: dict[int, dict | Exception] = {}
    claimed: set[int] = set()
    lines = []
    for slot, path in status_slots(root):
        status, problem = read_status(path)
        if problem:
            lines.append(f"{slot:<14} FLAG: malformed status file: {problem}")
            continue
        if status is None:
            lines.append(f"{slot:<14} no status published")
            continue
        lines.append(f"{slot:<14} {describe_status(status, now)}")
        # An idle status naming a PR contradicts the letting-go rule
        # (`session_flags` flags it), so it claims nothing.
        pr = status["pr"] if status["state"] != "idle" else None
        view = None
        if pr is not None:
            claimed.add(pr)
            if pr not in views:
                try:
                    views[pr] = fetch(pr)
                except Exception as e:  # one PR's failed fetch never hides the section
                    views[pr] = e
            if isinstance(views[pr], Exception):
                err = views[pr]
                lines.append(f"      PR check failed: #{pr}: {type(err).__name__}: {err}")
            else:
                view = views[pr]
        for flag in session_flags(status, now, open_numbers, view):
            lines.append(f"      FLAG: {flag}")
    for p in prs:
        if needs_claim(p) and p["number"] not in claimed:
            lines.append(
                f"FLAG: open PR #{p['number']} ({p['headRefName']}) is claimed by no status file"
            )
    return lines


def section_advisories(now: datetime) -> list[str]:
    advisories = gh_json(["api", "repos/{owner}/{repo}/security-advisories?state=triage"])
    # ID, age, and summary only: nothing else about a report goes anywhere
    # (security-advisory.md rule 1).
    rows = sorted(advisories, key=lambda a: a["created_at"])
    return [f"{a['ghsa_id']}  {age_days(a['created_at'], now)}d  {a['summary']}" for a in rows] or [
        "none in triage"
    ]


def _alert_fix(alert: dict) -> str | None:
    return (alert["security_vulnerability"].get("first_patched_version") or {}).get("identifier")


def _severity_text(alerts: list[dict]) -> str:
    counts: dict[str, int] = {}
    for a in alerts:
        sev = a["security_advisory"]["severity"]
        counts[sev] = counts.get(sev, 0) + 1
    return ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))


def _dependabot_alerts(classification: str) -> list[dict]:
    # The unfiltered query was never confirmed to include malware alerts, so ask
    # for each classification by name instead of relying on the default (#1835).
    pages = gh_json(
        [
            "api",
            "--paginate",
            "--slurp",
            "repos/{owner}/{repo}/dependabot/alerts"
            f"?classification={classification}&state=open&per_page=100",
        ]
    )
    return [a for page in pages for a in page]


def _malware_line(a: dict) -> str:
    pkg = a["dependency"]["package"]
    line = (
        f"MALWARE: {pkg['ecosystem']} {pkg['name']} "
        f"{a['security_vulnerability']['vulnerable_version_range']} "
        f"{a['security_advisory']['ghsa_id']} alert #{a['number']}"
    )
    if (fix := _alert_fix(a)) is not None:
        # #1843: a malware advisory can name a first patched version. It's
        # printed for the user's decision, not as the chosen fix.
        line += f", fix {fix}"
    return line


def section_dependabot(fetch_prs: Callable[[], list[dict]]) -> list[str]:
    # A malware alert's response is the user's call (remove the package, pin away
    # from the affected versions, or upgrade), so each one prints on its own line
    # ahead of the vulnerability rows and never counts toward "no open alerts" — and
    # never goes through package_status's fix-version logic (#1835).
    malware = _dependabot_alerts("malware")
    lines = [_malware_line(a) for a in malware]

    # Everything after the malware query is best-effort: main()'s per-section
    # ERROR contract would drop the MALWARE: lines on any later failure, so
    # this section reports its own error after them instead (#1843) — and the
    # failure still fails the report: SectionFailed carries the lines and
    # main() exits 1 (#1863). The PR list is fetched here, inside the same
    # best-effort window and after the malware query, so its failure costs
    # the vulnerability rows, not the MALWARE: lines (#1863).
    try:
        return _dependabot_vulnerability_lines(
            _dependabot_alerts("general"), fetch_prs(), lines, malware
        )
    except Exception as e:
        lines.append(f"ERROR: {type(e).__name__}: {e}")
        raise SectionFailed(lines, e) from e


def _malware_key(ecosystem: str, name: str) -> tuple[str, str]:
    """A malware alert's identity inside the marker lookup (#1863, #1917).

    pip folds `foo_bar`, `foo-bar` and `foo.bar` into one package
    (canonicalize_name), so pip keys keep the PEP 503 rule. Other
    ecosystems don't: npm treats `foo_bar` and `foo-bar` as two different
    packages, so their keys compare lowercased names only.
    """
    if ecosystem == "pip":
        return (ecosystem, canonicalize_name(name))
    return (ecosystem, name.lower())


def _dependabot_vulnerability_lines(
    alerts: list[dict], prs: list[dict], lines: list[str], malware: list[dict]
) -> list[str]:
    """The general-classification rows, appended after the malware lines."""
    if not alerts and not lines:
        return ["no open alerts"]

    # #1843: a package with an open malware alert still gets its version-bump
    # row below; the marker keeps that row from reading as the fix for it.
    # The match carries the ecosystem, so an npm malware alert can't mark a
    # same-named pip package (#1863), and inside npm only the PEP 503 folds
    # of pip apply — `foo_bar` and `foo-bar` stay distinct (#1917).
    malware_keys = {
        _malware_key(
            a["dependency"]["package"]["ecosystem"],
            a["dependency"]["package"]["name"],
        )
        for a in malware
    }

    pip = [a for a in alerts if a["dependency"]["package"]["ecosystem"] == "pip"]
    other = [a for a in alerts if a["dependency"]["package"]["ecosystem"] != "pip"]

    if pip:
        # Fix status and reach both read origin/develop's lockfile, not the
        # working tree's, so the two halves of a row describe the same lock.
        lock_text = run(["git", "show", "origin/develop:uv.lock"])
        locked = locked_versions(lock_text)
        pr_targets: dict[str, list[tuple[int, str]]] = {}
        for p in prs:
            if p["author"].get("is_bot") and (t := dependabot_pr_target(p["title"])):
                pr_targets.setdefault(t[0], []).append((p["number"], t[1]))

        by_pkg: dict[str, list[dict]] = {}
        for a in pip:
            by_pkg.setdefault(canonicalize_name(a["dependency"]["package"]["name"]), []).append(a)

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "pyproject.toml").write_text(
                run(["git", "show", "origin/develop:pyproject.toml"])
            )
            (project / "uv.lock").write_text(lock_text)
            for pkg, pkg_alerts in sorted(by_pkg.items()):
                try:
                    tree = run(
                        ["uv", "tree", "--frozen", "--project", tmp, "--invert", "--package", pkg]
                    )
                    reach = user_reach(tree)
                except CommandError as e:
                    reach = f"unknown ({e})"
                status = package_status(
                    [_alert_fix(a) for a in pkg_alerts],
                    locked.get(pkg, []),
                    pr_targets.get(pkg, []),
                )
                lines.append(f"{pkg}: {len(pkg_alerts)} alert(s) ({_severity_text(pkg_alerts)})")
                lines.append(f"      status: {status}")
                if _malware_key("pip", pkg) in malware_keys:
                    lines.append(
                        "      malware: this package also has an open malware alert — "
                        "a version bump alone is not the fix"
                    )
                lines.append(f"      reach: {reach}")
                lines.append(
                    f"      alerts: {', '.join('#' + str(a['number']) for a in pkg_alerts)}"
                )

    # No lockfile or uv tree for other ecosystems (e.g. github-actions); just
    # what the alert itself says.
    for a in other:
        pkg = a["dependency"]["package"]
        lines.append(
            f"{pkg['ecosystem']} {pkg['name']}: alert #{a['number']} "
            f"({a['security_advisory']['severity']}), fix {_alert_fix(a) or 'none'}"
        )
        # #1863: a non-pip package (a GitHub Action, say) with both alert
        # types used to print a plain fix version; it gets the same marker
        # its pip row would.
        if _malware_key(pkg["ecosystem"], pkg["name"]) in malware_keys:
            lines.append(
                "      malware: this package also has an open malware alert — "
                "a version bump alone is not the fix"
            )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-fetch", action="store_true", help="skip `git fetch origin develop`")
    args = parser.parse_args(argv)

    if not args.no_fetch:
        try:
            run(["git", "fetch", "--quiet", "origin", "develop"])
        except CommandError as e:
            print(f"warning: {e}; comparing against the existing origin/develop", file=sys.stderr)

    now = datetime.now(UTC)
    pr_fields = (
        "number,title,headRefName,headRefOid,author,labels,isDraft,statusCheckRollup,"
        "maintainerCanModify"
    )
    issue_fields = "number,title,author,labels"
    cache: dict[str, list[dict]] = {}

    def fetch(key: str, args: list[str]) -> list[dict]:
        if key not in cache:
            cache[key] = gh_json(args)
        return cache[key]

    def prs() -> list[dict]:
        return fetch(
            "prs", ["pr", "list", "--state", "open", "--limit", "200", "--json", pr_fields]
        )

    def issues() -> list[dict]:
        return fetch(
            "issues", ["issue", "list", "--state", "open", "--limit", "500", "--json", issue_fields]
        )

    def rfd() -> list[dict]:
        return [i for i in issues() if "ready-for-development" in _labels(i)]

    branches: dict[str, str] = {}

    def worktrees() -> list[str]:
        lines, found = section_worktrees()
        branches.update(found)
        return lines

    sections = [
        ("Main checkout", section_checkout),
        ("Worktrees", worktrees),
        ("Lanes", lambda: section_lanes(branches, prs(), rfd())),
        ("Open PRs", lambda: section_prs(prs())),
        ("Sessions", lambda: section_sessions(prs(), now)),
        ("Ready for development", lambda: section_rfd(rfd())),
        ("Community intake", lambda: section_community(prs(), issues(), now)),
        ("Private vulnerability reports (triage)", lambda: section_advisories(now)),
        ("Dependabot alerts", lambda: section_dependabot(prs)),
    ]
    failed = False
    for title, build in sections:
        print(f"== {title} ==")
        try:
            body = build()
        except SectionFailed as e:
            # a section that kept its own partial lines (#1863): they print,
            # and the report still fails
            failed = True
            body = e.lines
        except Exception as e:  # the contract: one section's failure never ends the report
            failed = True
            body = [f"ERROR: {type(e).__name__}: {e}"]
        for line in body:
            print(f"  {line}")
        print()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
