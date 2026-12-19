"""Checks on docker-compose.yml's environment block (#1369)."""

from pathlib import Path

import pytest
import yaml

_COMPOSE = Path(__file__).resolve().parent.parent / "docker-compose.yml"


@pytest.mark.parametrize("name", ["DRIVE_FOLDER_ID", "ENABLED_TOOLS"])
def test_passed_through_by_name_only(name):
    # By name alone, Compose sets it only when the shell or the .env next to the file
    # does. Any "NAME=..." form also sets it, to "", when they don't, and load_dotenv
    # then won't read the value in src/mcp_gee_sweet/.env.
    service = yaml.safe_load(_COMPOSE.read_text())["services"]["mcp-gee-sweet"]
    entries = [e for e in service["environment"] if e.split("=")[0] == name]
    assert entries == [name]
