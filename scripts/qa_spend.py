"""Print what each shard of a release QA pass used, from Claude Code's transcripts.

For the run file's "Resource usage" section and the table in
docs/qa/runs/README.md "Release-QA spend" (#1068).

The `subagent_tokens` in a shard's completion message is not its spend. It's the
size of the shard's context at that stop: it falls when the context is compacted,
and it leaves out every earlier turn's re-read of the context. `tool_uses` and
`duration_ms` beside it restart each time the shard is resumed with SendMessage.
So this script reads the shard's own transcript and adds up every API message's
usage, across resumes and compactions. A message that two transcripts share (a forked agent's
starts with its parent's) counts once, for the shard that started first:

  New tokens   input + cache writes + output: what the shard added
  Output       the output part of New tokens
  Cache reads  the context re-read on every turn; billed at a lower rate, and
               much the largest number
  Peak context the largest context of any one turn
  Wall time    first to last message, pauses between resumes included

It prints numbers and shard names only, never transcript text. The transcripts
are Claude Code's own files, in a format it can change, and it deletes old ones:
record a pass's table before signing off.

Usage:
    uv run python scripts/qa_spend.py SESSION_ID [SESSION_ID ...]
        [--only REGEX] [--projects-dir ~/.claude/projects]

SESSION_ID is the ID, or its first characters, of the session that started the
shards. --only keeps the shards whose name matches, for a session that also ran
other agents. Agents that a shard started itself are listed like any other.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass
class Spend:
    name: str
    new: int = 0
    output: int = 0
    cache_reads: int = 0
    peak: int = 0
    tools: int = 0
    first: datetime | None = None
    last: datetime | None = None

    def add(self, other: "Spend") -> None:
        self.new += other.new
        self.output += other.output
        self.cache_reads += other.cache_reads
        self.tools += other.tools
        self.peak = max(self.peak, other.peak)
        firsts = [t for t in (self.first, other.first) if t]
        lasts = [t for t in (self.last, other.last) if t]
        self.first, self.last = min(firsts, default=None), max(lasts, default=None)

    @property
    def minutes(self) -> int:
        if not self.first or not self.last:
            return 0
        return round((self.last - self.first).total_seconds() / 60)


def shard_name(transcript: Path) -> str:
    """The description the shard was started with, from the file beside its transcript."""
    try:
        meta = json.loads(transcript.with_suffix(".meta.json").read_text(encoding="utf-8"))
        return str(meta["description"])
    except (OSError, ValueError, KeyError, TypeError):
        return transcript.stem


def read_transcript(path: Path, seen: set[str] | None = None) -> Spend | None:
    """One shard's totals, or None if its transcript has no API message.

    Messages and tool calls whose ID is in `seen` are left out of the sums, and this
    shard's are added to it. The peak still covers them: they're in its context.
    """
    seen = set() if seen is None else seen
    spend = Spend(shard_name(path))
    # A message is logged once per content block, each time with its usage so far,
    # so the last record of an ID is the one to count.
    usage: dict[str, dict] = {}
    tools: set[str] = set()
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:
                continue  # a line cut short when the disk filled or the session died
            if not isinstance(record, dict):
                continue
            if stamp := record.get("timestamp"):
                when = datetime.fromisoformat(stamp)
                spend.first = min(spend.first or when, when)
                spend.last = max(spend.last or when, when)
            message = record.get("message")
            if record.get("type") != "assistant" or not isinstance(message, dict):
                continue
            if message.get("usage"):
                usage[message["id"]] = message["usage"]
            for block in message.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tools.add(block["id"])
    if not usage:
        return None
    for mid, u in usage.items():
        fresh, written, read = (u.get(k) or 0 for k in INPUT_KEYS)
        out = u.get("output_tokens") or 0
        spend.peak = max(spend.peak, fresh + written + read + out)
        if mid not in seen:
            spend.new += fresh + written + out
            spend.output += out
            spend.cache_reads += read
    spend.tools = len(tools - seen)
    seen |= usage.keys() | tools
    return spend


def find_session(projects: Path, session: str) -> Path:
    """The one session folder whose name starts with this ID."""
    if not re.fullmatch(r"[0-9a-f][0-9a-f-]{5,}", session):
        raise ValueError(f"not a session ID: {session!r}")
    found = [p for p in projects.glob(f"*/{session}*") if (p / "subagents").is_dir()]
    if len(found) != 1:
        raise ValueError(f"{len(found)} sessions with shard transcripts match {session!r}")
    return found[0]


def table(shards: list[Spend]) -> str:
    cols = "Shard | New tokens | Output | Cache reads | Peak context | Tool calls | Wall time"
    rows = [f"| {cols} |", "|---" * 7 + "|"]
    total = Spend(f"**Total ({len(shards)})**")
    for s in shards:
        total.add(s)
    for s in [*shards, total]:
        name = s.name.replace("|", "\\|")
        rows.append(
            f"| {name} | {s.new:,} | {s.output:,} | {s.cache_reads:,} | {s.peak:,} "
            f"| {s.tools:,} | {s.minutes} min |"
        )
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("sessions", nargs="+", metavar="SESSION_ID")
    ap.add_argument("--only", type=re.compile, metavar="REGEX", help="keep matching shard names")
    ap.add_argument("--projects-dir", type=Path, default=Path.home() / ".claude" / "projects")
    args = ap.parse_args(argv)

    found: list[tuple[Spend, Path]] = []
    try:
        folders = dict.fromkeys(find_session(args.projects_dir, s) for s in args.sessions)
    except ValueError as e:
        print(f"!! {e}", file=sys.stderr)
        return 1
    for folder in folders:
        for path in folder.rglob("agent-*.jsonl"):
            spend = read_transcript(path)
            if spend and (args.only is None or args.only.search(spend.name)):
                found.append((spend, path))
    if not found:
        print("!! no shard matches", file=sys.stderr)
        return 1
    found.sort(key=lambda f: (f[0].first is None, f[0].first and f[0].first.timestamp(), f[0].name))
    # Read again in start order, so a shared message goes to the shard that started first.
    seen: set[str] = set()
    print(table([s for _, path in found if (s := read_transcript(path, seen))]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
