"""Checks on docker-compose.yml's environment block (#1369) and on what .dockerignore keeps
out of the image it builds (#1948), and on what .gitignore keeps out of a commit (#1954)."""

import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parent.parent
_COMPOSE = _ROOT / "docker-compose.yml"


_SECRET_NAMES = [
    ".env",
    ".env.bak",
    ".env.local",
    ".envrc",
    "prod.env",
    "..env.swp",  # Vim's swap file
    ".token.json.swp",
    ".mcp.json",
    ".mcp.json.bak",
    "..env.sync.123",  # scripts/sync_slot_config.sh's temporary copy
    ".token.json.sync.123",
    "client_secret_123.apps.googleusercontent.com.json",  # as Google names the download
    "credentials.json",
    "credentials-prod.json",
    "credentials.json.bak",
    "prod-credentials.json",
    "client-secret.json",
    "service_account.json",
    "service_account-prod.json",
    "service_account.json.bak",
    "service-account.json",
    "prod-service-account.json",
    "token.json",
    "token-work.json",
    "token.json.bak",
    "work_token.json",
    "my-project-1a2b3c4d5e6f.json",  # a service account key, as Google names the download
    "my-project-1a2b3c4d5e6f.json.bak",
    "my-project-1a2b3c4d5e6f (1).json",  # a browser's second download
    "my-project-1a2b3c4d5e6f copy.json",  # a Finder duplicate
]
_SECRET_NAMES += [name.upper() for name in _SECRET_NAMES]


def _patterns(name: str) -> list[str]:
    lines = (line.strip() for line in (_ROOT / name).read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def _as_dockerignore(pattern: str) -> str:
    """The .dockerignore spelling of a .gitignore pattern: git matches a pattern with no
    slash before its end at any depth, Docker only at the root."""
    pattern = pattern.rstrip("/")
    return pattern.lstrip("/") if "/" in pattern else f"**/{pattern}"


def _covered(wanted: str, excluded: list[str]) -> bool:
    if wanted in excluded:
        return True
    is_name = "/" not in wanted.removeprefix("**/")
    return is_name and any(fnmatchcase(wanted, p) for p in excluded)


@pytest.mark.parametrize("name", ["DRIVE_FOLDER_ID", "ENABLED_TOOLS"])
def test_passed_through_by_name_only(name):
    # By name alone, Compose sets it only when the shell or the .env next to the file
    # does. Any "NAME=..." form also sets it, to "", when they don't, and load_dotenv
    # then won't read the value in src/mcp_gee_sweet/.env.
    service = yaml.safe_load(_COMPOSE.read_text())["services"]["mcp-gee-sweet"]
    entries = [e for e in service["environment"] if e.split("=")[0] == name]
    assert entries == [name]


@pytest.mark.parametrize("name", _SECRET_NAMES)
def test_credentials_stay_out_of_the_image_at_any_depth(name):
    # Only a pattern starting **/ matches both at the root and below it.
    any_depth = [p.removeprefix("**/") for p in _patterns(".dockerignore") if p.startswith("**/")]
    assert any(fnmatchcase(name, p) for p in any_depth)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=_ROOT, capture_output=True, text=True).stdout


def _unignored(*paths: str) -> list[str]:
    """The paths .gitignore doesn't ignore where matching is case-sensitive, as on Linux."""
    # -v names the file whose pattern matched, so a developer's own global excludes don't count.
    # It also prints a "!pattern" that re-includes the path.
    out = _git("-c", "core.ignorecase=false", "check-ignore", "-v", "--no-index", *paths)
    ignored = set()
    for line in out.splitlines():
        rule, path = line.split("\t")
        source, _, pattern = rule.split(":", 2)
        if source == ".gitignore" and not pattern.startswith("!"):
            ignored.add(path)
    return [p for p in paths if p not in ignored]


@pytest.mark.parametrize("name", _SECRET_NAMES)
def test_git_ignores_credentials_at_any_depth(name):
    folders = ["", "src/mcp_gee_sweet/", "src/mcp_gee_sweet/tools/"]
    assert _unignored(*(folder + name for folder in folders)) == []


def test_git_ignores_secrets_with_no_telltale_name():
    assert (
        _unignored(
            "src/mcp_gee_sweet/key.json",
            "src/mcp_gee_sweet/tools/key.json.bak",
            ".claude/settings.local.json",
        )
        == []
    )


def test_git_ignores_no_tracked_source_file():
    # The build leaves an ignored file out of the wheel. .env.template, for one, matches *.env*.
    assert "src/mcp_gee_sweet/.env.template" in _git("ls-files", "src").splitlines()
    assert _git("ls-files", "--cached", "--ignored", "--exclude-from=.gitignore", "src") == ""


def test_everything_git_ignores_stays_out_of_the_image():
    # Listed as is or, for a bare name, covered by a wider pattern: **/*.json* would
    # cover **/token.json. Not for a path: fnmatch's * also matches a slash, and Docker's doesn't.
    # A "!pattern" un-ignores a file for git. The image may still leave that file out.
    excluded = _patterns(".dockerignore")
    ignored = [p for p in _patterns(".gitignore") if not p.startswith("!")]
    assert [w for w in map(_as_dockerignore, ignored) if not _covered(w, excluded)] == []


@pytest.mark.parametrize("path", ["secrets/credentials/prod.json", "qa/tokens/a.json"])
def test_a_wider_name_pattern_does_not_cover_a_path(path):
    assert not _covered(path, _patterns(".dockerignore"))


def test_dockerignore_re_includes_nothing():
    # A later "!pattern" would put a file back that the checks above see as excluded.
    assert [p for p in _patterns(".dockerignore") if p.startswith("!")] == []
