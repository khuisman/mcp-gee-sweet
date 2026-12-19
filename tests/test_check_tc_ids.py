"""Tests for scripts/check_tc_ids.py.

The script lives outside the mcp_gee_sweet package, so it's loaded here via
importlib rather than a normal import (same pattern as
test_check_supports_all_drives.py).
"""

import importlib.util
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check_tc_ids.py"
_spec = importlib.util.spec_from_file_location("check_tc_ids", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
check_tc_ids = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_tc_ids)


def _write(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(text, encoding="utf-8")


def test_flags_an_id_in_two_files(tmp_path):
    _write(tmp_path, "a.md", "### TC-D1: one\n")
    _write(tmp_path, "b.md", "# B\n\n### TC-D1: (retired)\n")
    assert check_tc_ids.find_duplicates(tmp_path) == {"TC-D1": ["a.md:1", "b.md:3"]}


def test_flags_an_id_twice_in_one_file(tmp_path):
    _write(tmp_path, "a.md", "### TC-W10: one\n\n### TC-W10: two\n")
    assert check_tc_ids.find_duplicates(tmp_path) == {"TC-W10": ["a.md:1", "a.md:3"]}


def test_ignores_references_and_different_ids(tmp_path):
    _write(
        tmp_path,
        "a.md",
        "### TC-R03: one, see TC-R04\n### TC-R03b: two\n### TC-R031: three\n"
        "TC-R03 again\n#### TC-R03: a subheading\n",
    )
    _write(tmp_path, "b.md", "### TC-R04: four\n")
    assert check_tc_ids.find_duplicates(tmp_path) == {}


def test_main_reports_duplicates_and_fails(tmp_path, monkeypatch, capsys):
    _write(tmp_path, "a.md", "### TC-D1: one\n### TC-D1: two\n")
    monkeypatch.setattr(check_tc_ids, "TESTS_DIR", tmp_path)
    assert check_tc_ids.main() == 1
    assert "TC-D1 heads 2 cases: a.md:1, a.md:2" in capsys.readouterr().err


def test_every_case_in_the_repo_has_its_own_id():
    """What CI runs: the pre-commit hook alone can't see another open PR's IDs."""
    assert check_tc_ids.TESTS_DIR.is_dir()
    assert check_tc_ids.find_duplicates(check_tc_ids.TESTS_DIR) == {}
