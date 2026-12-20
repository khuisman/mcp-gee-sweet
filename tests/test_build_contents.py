"""Checks on which files pyproject.toml lets into a wheel or sdist (#1954)."""

import subprocess
import tomllib
from pathlib import Path

import pytest
from pathspec import GitIgnoreSpec

_ROOT = Path(__file__).resolve().parent.parent
_BUILD = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"][
    "build"
]
_PACKED = GitIgnoreSpec.from_lines(_BUILD["include"])


def test_every_tracked_package_file_is_packed():
    files = subprocess.run(
        ["git", "ls-files", "src"], cwd=_ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert "src/mcp_gee_sweet/server.py" in files
    assert [f for f in files if not _PACKED.match_file(f)] == []


@pytest.mark.parametrize(
    "path",
    [
        "src/mcp_gee_sweet/.env",
        "src/mcp_gee_sweet/.env.local",
        "src/mcp_gee_sweet/.env.template.bak",
        "src/mcp_gee_sweet/Token.json",
        "src/mcp_gee_sweet/token.json",
        "src/mcp_gee_sweet/my-project-1a2b3c4d5e6f.json",
        "src/mcp_gee_sweet/tools/notes.txt",
        ".claude/settings.local.json",
        ".env",
        "token.json.bak",
        "scratch.py",
    ],
)
def test_nothing_else_is_packed(path):
    assert not _PACKED.match_file(path)


def test_no_other_setting_adds_files():
    # packages, only-include, force-include, artifacts, or a target's own include would each
    # pack files without asking the list above.
    assert _BUILD.keys() == {"include", "targets"}
    assert _BUILD["targets"] == {"wheel": {"sources": ["src"]}}
