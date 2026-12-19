"""Tests for scripts/qa_spend.py (#1068). Loaded via importlib like the other script tests."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "qa_spend.py"
_spec = importlib.util.spec_from_file_location("qa_spend", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
qs = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = qs  # @dataclass resolves annotations through sys.modules
_spec.loader.exec_module(qs)

SESSION = "0a1b2c3d-0000-4000-8000-000000000000"


def message(mid, minute, *, fresh=1, written=0, read=0, out=0, tools=(), text="SECRET TEXT"):
    content = [{"type": "text", "text": text}]
    content += [{"type": "tool_use", "id": t, "name": "x", "input": {}} for t in tools]
    return {
        "type": "assistant",
        "timestamp": f"2026-12-05T10:{minute:02}:00.000Z",
        "message": {
            "id": mid,
            "content": content,
            "usage": {
                "input_tokens": fresh,
                "cache_creation_input_tokens": written,
                "cache_read_input_tokens": read,
                "output_tokens": out,
            },
        },
    }


@pytest.fixture
def add_shard(tmp_path):
    def _add(agent, name, records, session=SESSION):
        folder = tmp_path / "-some-project" / session / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        lines = [r if isinstance(r, str) else json.dumps(r) for r in records]
        path = folder / f"agent-{agent}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if name is not None:
            path.with_suffix(".meta.json").write_text(json.dumps({"description": name}))
        return path

    return _add


def run(tmp_path, *args):
    return qs.main([*args, "--projects-dir", str(tmp_path)])


def test_adds_up_every_turn_across_a_compaction_and_a_resume(add_shard):
    path = add_shard(
        "a1",
        "Shard A",
        [
            message("m1", 0, written=100, out=10, tools=["t1", "t2"]),
            message("m2", 5, written=50, read=100, out=20, tools=["t3"]),
            # compacted, then resumed: the context is smaller than before
            message("m3", 45, written=30, read=20, out=5),
        ],
    )
    s = qs.read_transcript(path)
    assert (s.name, s.new, s.output, s.cache_reads) == ("Shard A", 218, 35, 120)
    assert (s.peak, s.tools, s.minutes) == (171, 3, 45)


def test_a_message_logged_once_per_block_counts_once_at_its_last_usage(add_shard):
    path = add_shard(
        "a1",
        "Shard A",
        [message("m1", 0, out=2, tools=["t1"]), message("m1", 0, out=40, tools=["t2"])],
    )
    s = qs.read_transcript(path)
    assert (s.new, s.output, s.tools) == (41, 40, 2)


def test_skips_broken_lines_and_other_records(add_shard):
    path = add_shard(
        "a1",
        None,
        [{"type": "user", "timestamp": "2026-12-05T09:58:00Z"}, "[]", message("m1", 0), '{"cut'],
    )
    s = qs.read_transcript(path)
    assert (s.name, s.new, s.minutes) == ("agent-a1", 1, 2)


def test_table_is_in_start_order_with_a_total_and_no_transcript_text(add_shard, tmp_path, capsys):
    add_shard("a1", "Shard B | late", [message("m1", 30, out=1000)])
    add_shard("a2", "Shard A", [message("m2", 0, out=2000, read=5000)])
    add_shard("a3", "Empty", [{"type": "user"}])
    assert run(tmp_path, SESSION[:8]) == 0
    out = capsys.readouterr().out
    lines = out.strip().split("\n")
    assert len(lines) == 5
    assert lines[2].startswith("| Shard A | 2,001 | 2,000 | 5,000 | 7,001 |")
    assert lines[3].startswith("| Shard B \\| late |")
    assert lines[4] == "| **Total (2)** | 3,002 | 3,000 | 5,000 | 7,001 | 0 | 30 min |"
    assert "SECRET" not in out


def test_a_message_in_two_transcripts_counts_once(add_shard, tmp_path, capsys):
    shared = message("m1", 0, fresh=0, out=1000, tools=["t1"])
    own = message("m2", 5, fresh=0, out=500, tools=["t2"])
    forked = message("m3", 10, fresh=0, out=1000, read=1000, tools=["t3"])
    add_shard("a1", "Shard A", [shared, own])
    add_shard("a2", "Shard A fork", [shared, forked])
    assert run(tmp_path, SESSION) == 0
    lines = capsys.readouterr().out.strip().split("\n")
    assert lines[2].startswith("| Shard A | 1,500 | 1,500 | 0 | 1,000 | 2 |")
    assert lines[3].startswith("| Shard A fork | 1,000 | 1,000 | 1,000 | 2,000 | 1 |")
    assert lines[4].startswith("| **Total (2)** | 2,500 | 2,500 | 1,000 | 2,000 | 3 |")


def test_only_filters_by_name_and_a_repeated_session_counts_once(add_shard, tmp_path, capsys):
    add_shard("a1", "Shard A", [message("m1", 0)])
    add_shard("a2", "Changelog audit", [message("m1", 0)])
    assert run(tmp_path, SESSION, SESSION[:8], "--only", "^Shard") == 0
    out = capsys.readouterr().out
    assert "Changelog" not in out
    assert "**Total (1)**" in out


@pytest.mark.parametrize(
    ("session", "error"),
    [("*", "not a session ID"), ("../x", "not a session ID"), ("ffffffff", "0 sessions")],
)
def test_unknown_session(add_shard, tmp_path, capsys, session, error):
    add_shard("a1", "Shard A", [message("m1", 0)])
    assert run(tmp_path, session) == 1
    assert error in capsys.readouterr().err


def test_ambiguous_session_prefix(add_shard, tmp_path, capsys):
    add_shard("a1", "Shard A", [message("m1", 0)])
    add_shard("a1", "Shard A", [message("m1", 0)], session="0a1b2c3d-ffff")
    assert run(tmp_path, "0a1b2c3d") == 1
    assert "2 sessions" in capsys.readouterr().err
