"""Checks on docker-compose.yml's environment block (#1369) and on what .dockerignore keeps
out of the image it builds (#1948)."""

from fnmatch import fnmatchcase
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


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        ".env.bak",
        ".env.local",
        ".envrc",
        "..env.sync.123",  # scripts/sync_slot_config.sh's temporary copy
        ".token.json.sync.123",
        "client_secret_123.apps.googleusercontent.com.json",  # as Google names the download
        "credentials.json",
        "credentials-prod.json",
        "credentials.json.bak",
        "service_account.json",
        "service_account-prod.json",
        "service_account.json.bak",
        "token.json",
        "token-work.json",
        "token.json.bak",
    ],
)
def test_credentials_stay_out_of_the_image_at_any_depth(name):
    # Only a pattern starting **/ matches both at the root and below it.
    any_depth = [p.removeprefix("**/") for p in _patterns(".dockerignore") if p.startswith("**/")]
    assert any(fnmatchcase(name, p) for p in any_depth)


def test_everything_git_ignores_stays_out_of_the_image():
    # Covered by the same pattern or a wider one: **/token*.json* covers **/token.json.
    excluded = _patterns(".dockerignore")
    wanted = [_as_dockerignore(p) for p in _patterns(".gitignore")]
    assert [w for w in wanted if not any(w == p or fnmatchcase(w, p) for p in excluded)] == []


def test_dockerignore_re_includes_nothing():
    # A later "!pattern" would put a file back that the checks above see as excluded.
    assert [p for p in _patterns(".dockerignore") if p.startswith("!")] == []
