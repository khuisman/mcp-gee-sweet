"""Tests for scripts/qa_browser_drive.py's tab addressing and arguments.

The browser side was checked live against the QA browser (12 concurrent
drivers, each in its own tab, no crossed reads). These cover what can go wrong
without a browser: a command acting on a tab nobody named.
"""

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "qa_browser_drive.py"
_spec = importlib.util.spec_from_file_location("qa_browser_drive", _SCRIPT)
assert _spec is not None and _spec.loader is not None
drive = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(drive)


class _Page:
    def __init__(self, target_id, closed=False):
        self.target_id = target_id
        self.closed = closed


def _target_id(page):
    if page.closed:
        raise RuntimeError("page: no object with guid")
    return page.target_id


def test_the_driver_imports_without_playwright():
    # Imported at module level, Playwright would make these tests (and --help)
    # need it installed; the script pulls it in through its uv header instead.
    # Loading the module above already proves it; this names the reason.
    assert not hasattr(drive, "sync_playwright")


@pytest.mark.parametrize("command", drive.TAB_COMMANDS)
def test_every_tab_command_requires_a_target(command, capsys):
    positional = {
        "goto": ["about:blank"],
        "click": ["x"],
        "fill": ["x", "y"],
        "upload": ["x", "f"],
        "press": ["Enter"],
        "wait": ["10"],
        "scroll": ["10"],
        "shot": ["f.png"],
        "eval": ["1"],
    }.get(command, [])
    with pytest.raises(SystemExit) as exc:
        drive.build_parser().parse_args([command, *positional])
    assert exc.value.code == 2
    assert "--target" in capsys.readouterr().err
    args = drive.build_parser().parse_args([command, *positional, "--target", "ABC"])
    assert args.target == "ABC"


@pytest.mark.parametrize("command", ["new", "tabs"])
def test_new_and_tabs_need_no_target(command):
    assert drive.build_parser().parse_args([command]).command == command


def test_find_page_matches_by_id_not_position():
    pages = [_Page("A"), _Page("B"), _Page("C")]
    assert drive.find_page(pages, "B", _target_id) is pages[1]


def test_find_page_never_falls_back_to_another_tab():
    pages = [_Page("A"), _Page("B")]
    with pytest.raises(drive.DriveError, match="no tab with ID Z"):
        drive.find_page(pages, "Z", _target_id)


def test_a_tab_closed_mid_lookup_is_skipped():
    # Another shard closed its tab while this one read the list (seen live:
    # "BrowserContext.new_cdp_session: page: no object with guid").
    pages = [_Page("A", closed=True), _Page("B")]
    assert drive.find_page(pages, "B", _target_id) is pages[1]
    assert [page_id for _, page_id in drive.page_ids(pages, _target_id)] == ["B"]


def test_an_unreadable_tab_is_named_when_the_target_isnt_found():
    # A CDP failure on a tab that's still open mustn't read as a plain "no tab":
    # the target may be the tab that failed (Aziz's review on PR #1738).
    pages = [_Page("A", closed=True), _Page("B")]
    with pytest.raises(drive.DriveError) as exc:
        drive.find_page(pages, "A", _target_id)
    message = str(exc.value)
    assert "1 tab(s) couldn't be read" in message
    assert "no object with guid" in message


def test_a_readable_target_ignores_other_tabs_errors():
    pages = [_Page("A", closed=True), _Page("B")]
    assert drive.find_page(pages, "B", _target_id) is pages[1]


def test_port_and_timeout_default_and_honor_env_and_flags(monkeypatch):
    parse = drive.build_parser().parse_args
    monkeypatch.delenv("QA_BROWSER_PORT", raising=False)
    monkeypatch.delenv("QA_BROWSER_TIMEOUT_MS", raising=False)
    args = parse(["tabs"])
    assert drive.resolve_port(args) == 9333
    assert drive.resolve_timeout(args) == 30000
    monkeypatch.setenv("QA_BROWSER_PORT", "9444")
    monkeypatch.setenv("QA_BROWSER_TIMEOUT_MS", "5000")
    assert drive.resolve_port(args) == 9444
    assert drive.resolve_timeout(args) == 5000
    args = parse(["tabs", "--port", "9555", "--timeout-ms", "100"])
    assert drive.resolve_port(args) == 9555
    assert drive.resolve_timeout(args) == 100


def test_a_bad_port_env_is_one_line_error(monkeypatch):
    monkeypatch.setenv("QA_BROWSER_PORT", "nine")
    with pytest.raises(drive.DriveError, match="QA_BROWSER_PORT must be a whole number"):
        drive.resolve_port(drive.build_parser().parse_args(["tabs"]))


def test_the_default_port_matches_qa_browser_sh():
    text = (_SCRIPT.parent / "qa_browser.sh").read_text()
    assert f'PORT="${{QA_BROWSER_PORT:-{drive.DEFAULT_PORT}}}"' in text
