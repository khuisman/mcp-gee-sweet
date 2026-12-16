"""Consistency checks for server.json, the MCP registry manifest at the repo root.

Guards against the manifest's identity fields drifting from pyproject.toml /
README.md silently — not the version number, which is expected to move on
every release and is updated as part of the release process instead.

The environment variables are held to docs/configuration.md's table, which lists
every variable: each one the manifest names must be there, with the same default
and every choice the manifest offers (#607). The descriptions are a hand-written
copy of the table's, shortened for a registry listing, and aren't compared; the
same goes for `.env.template`, which shows only some variables.
"""

import json
import re
import tomllib
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_server_json():
    with open(_REPO_ROOT / "server.json", encoding="utf-8") as f:
        return json.load(f)


def _load_pyproject():
    with open(_REPO_ROOT / "pyproject.toml", "rb") as f:
        return tomllib.load(f)


class TestServerJson:
    def test_is_valid_json_with_required_fields(self):
        manifest = _load_server_json()
        assert manifest["name"] == "io.github.khuisman/mcp-gee-sweet"
        assert manifest["description"]
        assert manifest["version"]

    def test_pypi_package_identifier_matches_pyproject(self):
        manifest = _load_server_json()
        pyproject = _load_pyproject()
        packages = manifest["packages"]
        pypi_packages = [p for p in packages if p["registryType"] == "pypi"]
        assert len(pypi_packages) == 1
        assert pypi_packages[0]["identifier"] == pyproject["project"]["name"]

    def test_pypi_package_version_matches_top_level_version(self):
        manifest = _load_server_json()
        pypi_package = next(p for p in manifest["packages"] if p["registryType"] == "pypi")
        assert pypi_package["version"] == manifest["version"]

    def test_readme_mcp_name_marker_matches_server_name(self):
        manifest = _load_server_json()
        readme = (_REPO_ROOT / "README.md").read_text(encoding="utf-8")
        # The marker is a whole-line HTML comment; prose mentioning `mcp-name:`
        # elsewhere in the README can't match (#607).
        markers = re.findall(r"^<!--\s*mcp-name:\s*(\S+)\s*-->\s*$", readme, re.MULTILINE)
        assert markers, "README.md is missing the mcp-name ownership marker"
        assert markers == [manifest["name"]]

    def test_description_matches_pyproject(self):
        assert _load_server_json()["description"] == _load_pyproject()["project"]["description"]

    def test_repository_url_matches_pyproject(self):
        # pyproject's Repository URL carries a .git suffix; both name the same repo.
        repository = _load_pyproject()["project"]["urls"]["Repository"]
        assert _load_server_json()["repository"]["url"] == repository.removesuffix(".git")


def _configuration_table() -> dict[str, tuple[str, str]]:
    """docs/configuration.md's environment variable table: name -> (description,
    default). A row like `HOST` (or `FASTMCP_HOST`) is keyed by its first name."""
    text = (_REPO_ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    section = text.split("## Environment variables", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        if match := re.match(r"^\| `([A-Z0-9_]+)`[^|]*\| (.*) \| (.*) \|$", line):
            rows[match.group(1)] = (match.group(2), match.group(3))
    return rows


def _manifest_env_vars() -> list[dict]:
    manifest = _load_server_json()
    pypi_package = next(p for p in manifest["packages"] if p["registryType"] == "pypi")
    return pypi_package["environmentVariables"]


class TestEnvironmentVariables:
    def test_the_table_parses(self):
        assert "AUTH_METHOD" in _configuration_table()

    @pytest.mark.parametrize("var", _manifest_env_vars(), ids=lambda v: v["name"])
    def test_documented_in_configuration(self, var):
        assert var["name"] in _configuration_table()

    @pytest.mark.parametrize("var", _manifest_env_vars(), ids=lambda v: v["name"])
    def test_default_matches_configuration(self, var):
        _, default = _configuration_table()[var["name"]]
        if "default" in var:
            assert f"`{var['default']}`" in default
        else:
            # No manifest default where the table names one as a literal value.
            assert not default.startswith("`"), default

    @pytest.mark.parametrize("var", _manifest_env_vars(), ids=lambda v: v["name"])
    def test_choices_are_documented(self, var):
        description, _ = _configuration_table()[var["name"]]
        for choice in var.get("choices", []):
            assert f"`{choice}`" in description
