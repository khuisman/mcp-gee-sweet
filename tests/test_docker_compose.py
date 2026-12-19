"""Checks on docker-compose.yml's environment block (#1369) and on what .dockerignore keeps
out of the image it builds (#1948)."""

from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parent.parent
_COMPOSE = _ROOT / "docker-compose.yml"


def _patterns(name: str) -> list[str]:
    lines = (line.strip() for line in (_ROOT / name).read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def _as_dockerignore(pattern: str) -> str:
    """The .dockerignore spelling of a .gitignore pattern: git matches a pattern with no
    slash before its end at any depth, Docker only at the root."""
    pattern = pattern.rstrip("/")
    return pattern.lstrip("/") if "/" in pattern else f"**/{pattern}"


@pytest.mark.parametrize("name", ["DRIVE_FOLDER_ID", "ENABLED_TOOLS"])
def test_passed_through_by_name_only(name):
    # By name alone, Compose sets it only when the shell or the .env next to the file
    # does. Any "NAME=..." form also sets it, to "", when they don't, and load_dotenv
    # then won't read the value in src/mcp_gee_sweet/.env.
    service = yaml.safe_load(_COMPOSE.read_text())["services"]["mcp-gee-sweet"]
    entries = [e for e in service["environment"] if e.split("=")[0] == name]
    assert entries == [name]


@pytest.mark.parametrize("name", [".env", "service_account.json", "credentials.json", "token.json"])
def test_credentials_stay_out_of_the_image_at_any_depth(name):
    assert f"**/{name}" in _patterns(".dockerignore")


def test_everything_git_ignores_stays_out_of_the_image():
    wanted = {_as_dockerignore(p) for p in _patterns(".gitignore")}
    assert wanted - set(_patterns(".dockerignore")) == set()


def test_dockerignore_re_includes_nothing():
    # A later "!pattern" would put a file back that the checks above see as excluded.
    assert [p for p in _patterns(".dockerignore") if p.startswith("!")] == []
