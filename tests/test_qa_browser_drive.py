"""Tests for scripts/qa_browser_drive.py's tab addressing and arguments.

The browser side was checked live against the QA browser (12 tabs, 5 shards at
once, no crossed reads; #1793). These cover what can go wrong without a browser:
a command acting on a tab nobody named, a lost keeper, an incomplete capture.
"""

import argparse
import asyncio
import contextlib
import importlib.util
import io
import itertools
import json
import socket
import threading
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


async def _target_id(page):
    if page.closed:
        raise RuntimeError("page: no object with guid")
    return page.target_id


def test_the_driver_imports_without_playwright():
    # Imported at module level, Playwright would make these tests (and --help)
    # need it installed; the script pulls it in through its uv header instead.
    # Loading the module above already proves it; this names the reason.
    assert not hasattr(drive, "async_playwright")


@pytest.mark.parametrize("command", drive.TAB_COMMANDS)
def test_every_tab_command_requires_a_target(command, capsys):
    positional = {
        "goto": ["about:blank"],
        "click": ["x"],
        "fill": ["x", "y"],
        "upload": ["x", "f"],
        "press": ["Enter"],
        "type": ["text"],
        "capture": ["prefix"],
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


async def test_find_page_matches_by_id_not_position():
    pages = [_Page("A"), _Page("B"), _Page("C")]
    assert await drive.find_page(pages, "B", {}, _target_id) is pages[1]


async def test_find_page_never_falls_back_to_another_tab():
    pages = [_Page("A"), _Page("B")]
    with pytest.raises(drive.DriveError, match="no tab with ID Z"):
        await drive.find_page(pages, "Z", {}, _target_id)


async def test_a_known_tab_is_found_without_asking_chrome_again():
    # Asking every tab on every command was 5 of a command's 22 s (#1793).
    pages, known = [_Page("A"), _Page("B")], {}
    await drive.find_page(pages, "B", known, _target_id)

    async def never(page):
        raise AssertionError("asked again")

    assert await drive.find_page(pages, "B", known, never) is pages[1]


async def test_a_closed_tab_is_forgotten():
    pages, known = [_Page("A"), _Page("B")], {}
    await drive.find_page(pages, "B", known, _target_id)
    with pytest.raises(drive.DriveError, match="no tab with ID B"):
        await drive.find_page(pages[:1], "B", known, _target_id)
    assert list(known) == pages[:1]


async def test_a_tab_closed_mid_lookup_is_skipped():
    # Another shard closed its tab while this one read the list (seen live:
    # "BrowserContext.new_cdp_session: page: no object with guid").
    pages = [_Page("A", closed=True), _Page("B")]
    assert await drive.find_page(pages, "B", {}, _target_id) is pages[1]


async def test_an_unreadable_tab_is_named_when_the_target_isnt_found():
    # A CDP failure on a tab that's still open mustn't read as a plain "no tab":
    # the target may be the tab that failed (Aziz's review on PR #1738).
    pages = [_Page("A", closed=True), _Page("B")]
    with pytest.raises(drive.DriveError) as exc:
        await drive.find_page(pages, "A", {}, _target_id)
    message = str(exc.value)
    assert "1 tab(s) couldn't be read" in message
    assert "no object with guid" in message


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


def test_js_is_eval():
    assert drive.parse(["js", "1", "--target", "A"]).command == "eval"


def test_paths_go_to_the_keeper_absolute(monkeypatch, tmp_path):
    # The keeper runs in whatever directory the first command did.
    monkeypatch.chdir(tmp_path)
    message = lambda *argv: drive.to_message(drive.parse([*argv, "--target", "A"]))  # noqa: E731
    assert message("shot", "x/a.png")["file"] == str(tmp_path / "x/a.png")
    assert message("shot", "x/a.png")["shown"] == "x/a.png"
    assert message("capture", "x/doc")["prefix"] == str(tmp_path / "x/doc")
    assert message("upload", "input", "f")["files"] == [str(tmp_path / "f")]


# --- The connection to the keeper ---


def _keeper(*replies):
    """A connection whose far end reads one command, sends `replies`, and hangs up."""
    near, far = socket.socketpair()

    def speak():
        # OSError: a connection the test never used, dropped at its end.
        with contextlib.suppress(OSError), far, far.makefile("rw") as stream:
            stream.readline()
            stream.writelines(json.dumps(reply) + "\n" for reply in replies)

    threading.Thread(target=speak, daemon=True).start()
    return near


DONE = ({"started": True}, {"out": "hello"}, {"exit": 0})


def _run_against(monkeypatch, argv, *keepers):
    queue = list(keepers)
    monkeypatch.setattr(drive, "dial", lambda port: None)
    monkeypatch.setattr(drive, "start_keeper", lambda port: queue.pop(0))
    code = drive.main([*argv, "--target", "A"])
    return code, len(queue)


def test_a_command_prints_what_the_keeper_sends(monkeypatch, capsys):
    assert _run_against(monkeypatch, ["title"], _keeper(*DONE)) == (0, 0)
    assert capsys.readouterr().out == "hello\n"


def test_a_failed_command_exits_1_and_is_not_resent(monkeypatch, capsys):
    failed = _keeper({"started": True}, {"exit": 1, "error": "no such element"})
    assert _run_against(monkeypatch, ["title"], failed, _keeper(*DONE)) == (1, 1)
    assert capsys.readouterr().err == "no such element\n"


def test_a_safe_command_is_resent_once_when_the_keeper_dies(monkeypatch, capsys):
    dead = lambda: _keeper({"started": True})  # noqa: E731
    assert _run_against(monkeypatch, ["shot", "f.png"], dead(), _keeper(*DONE)) == (0, 0)
    assert _run_against(monkeypatch, ["shot", "f.png"], dead(), dead(), _keeper(*DONE)) == (1, 1)
    assert "dropped during `shot`" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv", [["click", "x"], ["fill", "x", "y"], ["press", "a"], ["type", "a"], ["eval", "1"]]
)
def test_a_command_that_may_have_acted_is_not_resent(monkeypatch, capsys, argv):
    assert _run_against(monkeypatch, argv, _keeper({"started": True}), _keeper(*DONE)) == (1, 1)
    assert "may have taken effect" in capsys.readouterr().err


def test_a_command_that_never_started_is_always_resent(monkeypatch):
    assert _run_against(monkeypatch, ["click", "x"], _keeper(), _keeper(*DONE)) == (0, 0)


async def test_a_departed_client_cancels_its_command(tmp_path):
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def perform(args, emit):
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            cancelled.set()

    async def ready():
        return True

    near, far = socket.socketpair()
    with near:
        reader, writer = await asyncio.open_connection(sock=far)
        job = asyncio.ensure_future(drive.answer(reader, writer, perform, ready))
        near.sendall(b'{"command": "click", "timeout_ms": 30000}\n')
        await asyncio.wait_for(started.wait(), 5)
    await asyncio.wait_for(cancelled.wait(), 5)
    await asyncio.wait_for(job, 5)


async def test_a_command_isnt_started_on_a_dead_connection():
    # Unanswered, the client sends it to a new keeper, whatever the command.
    async def ready():
        return False

    async def perform(args, emit):
        raise AssertionError("ran")

    near, far = socket.socketpair()
    with near:
        reader, writer = await asyncio.open_connection(sock=far)
        near.sendall(b'{"command": "click", "timeout_ms": 30000}\n')
        await asyncio.wait_for(drive.answer(reader, writer, perform, ready), 5)
        assert await asyncio.to_thread(near.recv, 100) == b""


def test_a_closing_keeper_is_a_command_that_never_started():
    near, far = socket.socketpair()
    far.close()
    assert drive.ask(near, {"command": "click"}) == (False, None)


def test_a_failure_to_print_isnt_a_dropped_connection(monkeypatch, capsys):
    def cant(*args, **kwargs):
        raise UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")

    monkeypatch.setattr(drive, "print", cant, raising=False)
    assert _run_against(monkeypatch, ["text"], _keeper(*DONE), _keeper(*DONE)) == (1, 1)
    assert capsys.readouterr().err.startswith("UnicodeEncodeError")


def test_tabs_prints_the_real_title(monkeypatch, capsys):
    listing = [{"type": "page", "id": "A", "url": "u", "title": "Rio&#39;s Q&amp;A"}]
    monkeypatch.setattr(
        drive.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(listing).encode())
    )
    drive.list_tabs(1)
    assert capsys.readouterr().out == "A\tu\tRio's Q&A\n"


@pytest.mark.parametrize(
    "command", [["title"], ["wait", "50"], ["console", "50"], ["capture", "p"]]
)
def test_a_zero_timeout_means_no_limit(command):
    args = drive.parse([*command, "--target", "A", "--timeout-ms", "0"])
    assert drive.time_limit(args) is None
    assert drive.seconds(0, extra=5) is None
    assert drive.deadline_after(0) == float("inf")


# --- type ---


class _Keyboard:
    """A page that takes keys, losing the ones numbered in `lost`. It stands in for
    DOCS_FOCUS and DOCS_KEY_LANDED, so it can't show that they read a real Doc right:
    after changing either, type accents, emoji and a tab into a live Doc."""

    def __init__(self, lost=(), url="https://docs.google.com/document/d/DOC/edit"):
        self.url, self.lost, self.sent, self.typed = url, lost, 0, ""
        self.keyboard = self

    async def type(self, key):
        self.landed = self.sent not in self.lost
        self.sent += 1
        if self.landed:
            self.typed += key

    async def evaluate(self, js):
        return True if js == drive.DOCS_FOCUS else self.landed


async def test_a_key_the_doc_lost_is_sent_again():
    page = _Keyboard(lost=(0, 2, 3))
    await drive.type_text(page, "hello", 1000)
    assert page.typed == "hello"


async def test_type_says_how_much_went_in():
    page = _Keyboard(lost=range(3, 100))
    with pytest.raises(
        drive.DriveError, match=r"only the first 3 of 5 characters.*losing the focus"
    ):
        await drive.type_text(page, "hello", 1000)


async def test_type_limits_each_key_not_the_whole_text():
    page = _Keyboard(url="http://localhost/")
    plain = page.type

    async def slow(key):
        await asyncio.sleep(0.02)
        await plain(key)

    page.type = slow
    await drive.type_text(page, "x" * 20, 200)
    assert page.typed == "x" * 20


# --- capture ---


class _Scroller:
    """A page whose scrolling element shows `window` px and goes on for `height` more."""

    def __init__(self, height, window=700, visible=None):
        self.url, self.height, self.top = "https://docs.google.com/document/d/DOC/edit", height, 0
        self.window, self.visible = window, window if visible is None else visible
        self.first = self

    def locator(self, selector):
        return self

    async def wait_for(self, state):
        pass

    async def evaluate_handle(self, js, arg=None):
        return self

    async def evaluate(self, js, px=None):
        if js == drive.IN_VIEW:
            return [self.visible, self.window]
        if js == drive.SCROLL_TO:
            self.top = min(px, self.height)
            return [self.top, self.height]
        return self.top if js == "el => el.scrollTop" else self.height


async def _capture(page, prefix, shoot=None, expect=None):
    async def picture(page, timeout_ms):
        return f"at {page.top}".encode()

    lines = []
    args = argparse.Namespace(
        prefix=str(prefix), shown="doc", selector=None, step=600, expect=expect, timeout_ms=1000
    )
    await drive.capture(page, args, lines.append, shoot or picture)
    return lines


async def test_capture_shoots_every_screen_to_the_end(tmp_path):
    lines = await _capture(_Scroller(1300), tmp_path / "doc", expect="DOC")
    shots = {file.name: file.read_text() for file in tmp_path.iterdir()}
    assert shots == {
        "doc-p1.png": "at 0",
        "doc-p2.png": "at 600",
        "doc-p3.png": "at 1200",
        "doc-p4.png": "at 1300",
    }
    assert [line.split("\t")[:2] for line in lines][-1] == ["doc-p4.png", "1300/1300"]


async def test_capture_never_scrolls_past_what_the_window_shows(tmp_path):
    # A 513 px window with the default 600 px step left 87 px in no file (#1959).
    tops = []

    async def note(page, timeout_ms):
        tops.append(page.top)
        return b"x"

    await _capture(_Scroller(1300, window=513), tmp_path / "doc", note)
    assert tops[-1] == 1300
    assert all(later - earlier < 513 for earlier, later in itertools.pairwise(tops))


async def test_capture_fails_when_the_window_cuts_the_scroller_off(tmp_path):
    with pytest.raises(drive.DriveError, match=r"INCOMPLETE.*only 400 of.* 700 px fit"):
        await _capture(_Scroller(1300, visible=400), tmp_path / "doc")


async def test_capture_gives_up_on_a_page_that_doesnt_answer(tmp_path):
    page = _Scroller(1300)

    async def stuck(js, px=None):
        await asyncio.sleep(60)

    page.evaluate = stuck
    with pytest.raises(drive.DriveError, match=r"INCOMPLETE.*didn't answer in 1000 ms"):
        await asyncio.wait_for(_capture(page, tmp_path / "doc"), 10)


async def test_capture_names_the_missing_screens(tmp_path):
    # Two partial captures once looked verified in a release pass (#1793).
    async def second_fails(page, timeout_ms):
        if page.top:
            raise TimeoutError("took too long")
        return b"one"

    with pytest.raises(drive.DriveError, match=r"INCOMPLETE.*doc-p2\.png and every screen after"):
        await _capture(_Scroller(1300), tmp_path / "doc", second_fails)


async def test_capture_fails_when_the_tab_moves_to_another_page(tmp_path):
    async def moves(page, timeout_ms):
        page.url = "https://docs.google.com/document/d/OTHER/edit"
        return b"x"

    with pytest.raises(drive.DriveError, match="the tab moved"):
        await _capture(_Scroller(1300), tmp_path / "doc", moves)
    assert not list(tmp_path.iterdir())


async def test_capture_ignores_docs_rewriting_the_fragment(tmp_path):
    async def outline(page, timeout_ms):
        page.url = f"https://docs.google.com/document/d/DOC/edit?tab=t.0#heading=h.{page.top}"
        return b"x"

    assert len(await _capture(_Scroller(1300), tmp_path / "doc", outline)) == 4


async def test_capture_fails_on_the_wrong_doc(tmp_path):
    with pytest.raises(drive.DriveError, match="doesn't hold WANTED"):
        await _capture(_Scroller(0), tmp_path / "doc", expect="WANTED")


async def test_capture_fails_if_the_page_scrolls_during_the_shot(tmp_path):
    async def drifts(page, timeout_ms):
        page.top += 50
        return b"x"

    with pytest.raises(drive.DriveError, match="scrolled from 0 to 50 during the shot"):
        await _capture(_Scroller(1300), tmp_path / "doc", drifts)


async def test_capture_removes_only_its_own_earlier_screens(tmp_path):
    for name in ("doc-p1.png", "doc-p9.png", "doc-two-p9.png", "doc-p9.txt"):
        (tmp_path / name).write_text("old")
    await _capture(_Scroller(0), tmp_path / "doc")
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "doc-p1.png",
        "doc-p9.txt",
        "doc-two-p9.png",
    ]
    assert (tmp_path / "doc-p1.png").read_text() == "at 0"


async def test_a_screen_is_shot_until_it_stops_changing():
    pictures = iter([b"blank", b"half"])

    async def shoot(page):
        await asyncio.sleep(0.02)
        return next(pictures, b"done")

    assert await drive.settled_screenshot(None, 5000, shoot) == b"done"


async def test_a_screen_that_never_settles_is_an_error():
    count = iter(range(10**9))

    async def shoot(page):
        await asyncio.sleep(0.01)
        return str(next(count)).encode()

    with pytest.raises(drive.DriveError, match="never stopped changing"):
        await drive.settled_screenshot(None, 200, shoot)
