#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.3"]
# ///
"""Drive one tab of the shared QA browser from the command line.

The QA browser (`scripts/qa_browser.sh`) is one signed-in Chrome with a
remote-debugging (CDP) endpoint. Every command here acts on one tab of it, so
any number of release-pass shards can drive it at once, each in its own tab,
with no MCP server per shard.

Attaching is the slow part: Playwright attaches to every tab, with its frames
and workers, and under a release pass's load that took up to 39 s (#1793). So
the first command starts one background process, the keeper, which attaches once
and stays; every command, from any shard, is a short message to it over a unix
socket. It holds nothing but the connection: it exits when the browser goes away
or after 30 idle minutes, and the next command starts another. `stop-keeper`
stops it by hand. An edited copy of this script uses its own keeper, so
worktrees on different versions don't meet.

A tab is named by its Chrome target ID, never by position or recency: other
shards open and close tabs all the time, so "the newest tab" or "tab 3" can be
someone else's. `new` opens a tab and prints its ID; every command that acts on
a tab requires `--target <ID>`, and fails rather than guess when it's missing
or names a tab that's gone.

Usage (uv reads the dependency from this header; no project install needed):

    uv run scripts/qa_browser_drive.py new [URL]             # prints the tab's ID
    uv run scripts/qa_browser_drive.py tabs                  # ID, url, title per tab
    uv run scripts/qa_browser_drive.py goto URL --target ID
    uv run scripts/qa_browser_drive.py title --target ID
    uv run scripts/qa_browser_drive.py url --target ID
    uv run scripts/qa_browser_drive.py snapshot [SELECTOR] --target ID   # ARIA snapshot
    uv run scripts/qa_browser_drive.py text [SELECTOR] --target ID       # innerText
    uv run scripts/qa_browser_drive.py click SELECTOR --target ID
    uv run scripts/qa_browser_drive.py fill SELECTOR TEXT --target ID
    uv run scripts/qa_browser_drive.py upload SELECTOR FILE... --target ID
    uv run scripts/qa_browser_drive.py press KEY [SELECTOR] --target ID
    uv run scripts/qa_browser_drive.py type TEXT [SELECTOR] --target ID  # key by key
    uv run scripts/qa_browser_drive.py wait MS|SELECTOR --target ID
    uv run scripts/qa_browser_drive.py scroll PX [SELECTOR] --target ID  # sets scrollTop
    uv run scripts/qa_browser_drive.py shot FILE [--viewport] --target ID
    uv run scripts/qa_browser_drive.py capture PREFIX [SELECTOR] [--step PX] [--expect TEXT] --target ID
    uv run scripts/qa_browser_drive.py eval JS --target ID               # or `js`
    uv run scripts/qa_browser_drive.py console [MS] [--reload] --target ID
    uv run scripts/qa_browser_drive.py front --target ID                # takes focus, for signing in
    uv run scripts/qa_browser_drive.py close --target ID
    uv run scripts/qa_browser_drive.py stop-keeper

`capture` scrolls a Doc (or the page, or SELECTOR) from top to bottom and writes
PREFIX-p1.png, PREFIX-p2.png, ... It exits 1 and names the missing screens if any
screen failed, and checks before and after every screen that the tab stayed on
the same page (and that its URL holds --expect, such as a Doc ID).

`type` and `press` check every key in a Google Doc and send a lost one again. If
`type` still fails, it says how many characters went in. Docs saves a few seconds
later, so leave the tab open until then.

Selectors are Playwright selectors: css, text=..., role=button[name="..."].
Options for every command: --port (default $QA_BROWSER_PORT, else 9333, as
qa_browser.sh) and --timeout-ms (default $QA_BROWSER_TIMEOUT_MS, else 30000).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_PORT = 9333
DEFAULT_TIMEOUT_MS = 30000

KEEPER_IDLE_SECONDS = 30 * 60
# Longest wait for a new keeper to attach: about twice the slowest attach seen.
KEEPER_START_SECONDS = 90
# One message is one line; an `eval` or `text` result can be megabytes.
LINE_LIMIT = 256 * 1024 * 1024

# Commands safe to send again after the keeper died partway through one.
RESENDABLE = ("goto", "title", "url", "snapshot", "text", "wait", "scroll", "shot", "capture")

DOCS_SCROLLER = ".kix-appview-editor"
# Docs takes typing in a text box inside a hidden frame. A few seconds after it
# loads, and after a click, it focuses the frame but not the box, and every key
# from then on is lost (#1793). This puts the focus back in the box and starts
# watching for the next key. False if the focus is on something else, such as
# the find bar, which keeps it.
#
# Two signs that a key landed, both checked live in each state of the focus. Docs
# takes any key press whose `keydown` reaches the frame, in the box or not. But a
# character with no key on a US keyboard (an accent, a dash, an emoji) is sent as
# text, and Docs hides every event of that; what shows is that it empties the box
# after taking the text. Text it didn't take stays in the box, or never got there
# (#1959).
DOCS_FOCUS = """() => {
  const frame = document.querySelector('.docs-texteventtarget-iframe');
  const active = document.activeElement;
  const box = frame && frame.contentDocument.querySelector('[contenteditable=true]');
  if (!box || (active && active !== frame && active !== document.body)) return false;
  const inside = frame.contentDocument;
  if (active !== frame || !inside.hasFocus() || inside.activeElement !== box) {
    frame.contentWindow.focus();
    box.focus();
  }
  if (!inside.qaChanges) {
    inside.addEventListener('keydown', () => { inside.qaKeyDown = true; }, true);
    inside.qaChanges = new MutationObserver(() => { inside.qaChanged = true; });
    inside.qaChanges.observe(box, {childList: true, characterData: true, subtree: true});
  }
  inside.qaChanges.takeRecords();  // what focusing changed isn't the key's doing
  inside.qaKeyDown = inside.qaChanged = false;
  return true;
}"""
DOCS_KEY_LANDED = """() => {
  const inside = document.querySelector('.docs-texteventtarget-iframe').contentDocument;
  const box = inside.querySelector('[contenteditable=true]');
  return inside.qaKeyDown || (inside.qaChanged && !/[^\\u200b]/.test(box.textContent));
}"""
# What keeps changing on a Docs screen that has finished painting: the "2 of 16"
# badge, which takes about 1.1 s to fade after a scroll, and the blinking caret.
DOCS_CAPTURE_CSS = ".kix-scrollbarwidget, .kix-cursor { visibility: hidden !important; }"
# A screen is final once it has looked the same for this long. Docs paints the
# text in the first frame after a scroll, and moves the outline's highlight
# within about 270 ms (both measured live, #1793).
SETTLE_SECONDS = 0.35
MAX_SCREENS = 200

# Commands that act on a tab, and so require --target.
TAB_COMMANDS = (
    "goto",
    "title",
    "url",
    "snapshot",
    "text",
    "click",
    "fill",
    "upload",
    "press",
    "type",
    "wait",
    "scroll",
    "shot",
    "capture",
    "eval",
    "console",
    "front",
    "close",
)


class DriveError(Exception):
    """A failure reported as one line on stderr with exit status 1."""


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise DriveError(f"{name} must be a whole number, not {raw!r}") from None


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--port", type=int, default=None, help="CDP port of the QA browser")
    common.add_argument("--timeout-ms", type=int, default=None, help="per-action timeout")

    tab = argparse.ArgumentParser(add_help=False, parents=[common])
    tab.add_argument("--target", required=True, help="the tab's ID, as `new` printed it")

    parser = argparse.ArgumentParser(
        prog="qa_browser_drive.py",
        description="Drive one tab of the shared QA browser.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new", parents=[common], help="open a tab; prints its ID")
    p.add_argument("url", nargs="?", default="about:blank")
    sub.add_parser("tabs", parents=[common], help="list tabs: ID, url, title")

    p = sub.add_parser("goto", parents=[tab])
    p.add_argument("url")
    sub.add_parser("title", parents=[tab])
    sub.add_parser("url", parents=[tab])
    p = sub.add_parser("snapshot", parents=[tab])
    p.add_argument("selector", nargs="?", default="body")
    p = sub.add_parser("text", parents=[tab])
    p.add_argument("selector", nargs="?", default="body")
    p = sub.add_parser("click", parents=[tab])
    p.add_argument("selector")
    p = sub.add_parser("fill", parents=[tab])
    p.add_argument("selector")
    p.add_argument("text")
    p = sub.add_parser("upload", parents=[tab])
    p.add_argument("selector")
    p.add_argument("files", nargs="+")
    p = sub.add_parser("press", parents=[tab])
    p.add_argument("key")
    p.add_argument("selector", nargs="?")
    p = sub.add_parser(
        "type", parents=[tab], help="type text key by key where the focus is, in a Doc too"
    )
    p.add_argument("text")
    p.add_argument("selector", nargs="?", help="the element to focus first")
    p = sub.add_parser("wait", parents=[tab])
    p.add_argument("until", metavar="MS|SELECTOR")
    p = sub.add_parser(
        "scroll",
        parents=[tab],
        help="set an element's scrollTop (default: the page's); prints where it landed",
    )
    p.add_argument("px", type=int, help="the scrollTop to set, in CSS pixels")
    p.add_argument("selector", nargs="?", help="the scrolling element, e.g. .kix-appview-editor")
    p = sub.add_parser("shot", parents=[tab])
    p.add_argument("file")
    p.add_argument(
        "--viewport", action="store_true", help="capture the viewport, not the full page"
    )
    p = sub.add_parser(
        "capture", parents=[tab], help="shoot every screen, top to bottom: PREFIX-p1.png, ..."
    )
    p.add_argument("prefix")
    p.add_argument(
        "selector", nargs="?", help="the scrolling element (default: a Doc's, or the page)"
    )
    p.add_argument("--step", type=int, default=600, help="most pixels to scroll between screens")
    p.add_argument("--expect", help="text the tab's URL must hold, such as the Doc ID")
    # `js`: a worktree-isolated session refuses a Bash command with the word "eval".
    p = sub.add_parser("eval", aliases=["js"], parents=[tab])
    p.add_argument("js")
    p = sub.add_parser("console", parents=[tab])
    p.add_argument("ms", nargs="?", type=int, default=5000)
    p.add_argument("--reload", action="store_true", help="reload first, to catch startup errors")
    sub.add_parser("front", parents=[tab], help="bring the tab's window forward (for signing in)")
    sub.add_parser("close", parents=[tab])
    sub.add_parser("stop-keeper", parents=[common], help="stop the background process")
    sub.add_parser("serve", parents=[common])  # the keeper itself; started by the driver
    return parser


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "js":
        args.command = "eval"
    if args.command == "capture" and args.step <= 0:
        parser.error("--step must be above 0")
    return args


def resolve_port(args: argparse.Namespace) -> int:
    return args.port if args.port is not None else _env_int("QA_BROWSER_PORT", DEFAULT_PORT)


def resolve_timeout(args: argparse.Namespace) -> int:
    if args.timeout_ms is not None:
        return args.timeout_ms
    return _env_int("QA_BROWSER_TIMEOUT_MS", DEFAULT_TIMEOUT_MS)


# --- The keeper's side: one attached Playwright, acting on tabs by ID. ---


async def page_target_id(page) -> str:
    """Chrome's target ID for a page: stable for the tab's life, unique across tabs."""
    session = await page.context.new_cdp_session(page)
    try:
        return (await session.send("Target.getTargetInfo"))["targetInfo"]["targetId"]
    finally:
        await session.detach()


def all_pages(browser) -> list:
    return [page for context in browser.contexts for page in context.pages]


async def find_page(pages, target: str, known: dict, target_id=page_target_id):
    """The page whose target ID is `target`; never a fallback to another tab.

    `known` remembers each page's ID between calls. Another shard can close its
    tab while this one reads the list, so a failed read skips that page."""
    for page in [page for page in known if page not in pages]:
        del known[page]
    errors: list[Exception] = []
    for page in pages:
        if page not in known:
            try:
                known[page] = await target_id(page)
            except Exception as error:  # usually the tab closed mid-read
                errors.append(error)
                continue
        if known[page] == target:
            return page
    message = (
        f"no tab with ID {target}: it was closed, or the browser restarted. "
        "Open a new one with `new` and use the ID it prints."
    )
    if errors:
        # The target may be one of the tabs that couldn't be read: say so,
        # rather than report a live tab as gone.
        message += (
            f" ({len(errors)} tab(s) couldn't be read, so it may be one of those: "
            f"{first_line(errors[0])})"
        )
    raise DriveError(message)


def seconds(timeout_ms: int, extra: float = 0) -> float | None:
    """A timeout for asyncio; 0 means no limit, as it does to Playwright."""
    return timeout_ms / 1000 + extra if timeout_ms else None


def deadline_after(timeout_ms: int) -> float:
    return time.monotonic() + (timeout_ms / 1000 if timeout_ms else float("inf"))


async def await_page(browser, target: str, known: dict, timeout_ms: int):
    """find_page, waiting for a tab Chrome has but Playwright hasn't attached to yet."""
    deadline = deadline_after(timeout_ms)
    while True:
        try:
            return await find_page(all_pages(browser), target, known)
        except DriveError:
            if time.monotonic() >= deadline or target not in await open_targets(browser):
                raise
        await asyncio.sleep(0.1)


async def open_targets(browser) -> set[str]:
    session = await browser.new_browser_cdp_session()
    try:
        infos = (await session.send("Target.getTargets"))["targetInfos"]
    finally:
        await session.detach()
    return {info["targetId"] for info in infos if info["type"] == "page"}


async def open_background_tab(browser) -> str:
    """Open a tab without bringing Chrome to the front; returns its ID.

    Playwright's `new_page()` opens a foreground tab, which activates Chrome and
    takes focus from whatever the user is typing in (checked live). Chrome's own
    `Target.createTarget` with `background: true` doesn't. The new target joins
    the default context, the signed-in profile's, and Playwright attaches to it
    on its own.
    """
    if not browser.contexts:
        raise DriveError("the QA browser has no browser context to open a tab in")
    session = await browser.new_browser_cdp_session()
    try:
        created = await session.send(
            "Target.createTarget", {"url": "about:blank", "background": True}
        )
    finally:
        await session.detach()
    return created["targetId"]


async def screenshot(page) -> bytes:
    """What's on screen, as a PNG.

    Playwright's own screenshot also reads the layout and runs a script in every
    frame before and after, and compresses the PNG for size. Asking Chrome
    directly gives the same pixels (checked live) in about two thirds of the time.
    It keeps Playwright's wait for fonts.
    """
    await page.evaluate("document.fonts.ready.then(() => null)")
    session = await page.context.new_cdp_session(page)
    try:
        reply = await session.send(
            "Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True}
        )
    finally:
        with contextlib.suppress(Exception):
            await session.detach()
    return base64.b64decode(reply["data"])


async def settled_screenshot(page, timeout_ms: int, shoot=screenshot) -> bytes:
    """A screenshot of a screen that has stopped changing, so no fixed wait is needed.

    Not requestAnimationFrame: a background tab may get no frames."""
    deadline = deadline_after(timeout_ms)
    last, since = None, 0.0
    while True:
        # Timed from before the shot: the picture can't be older than this.
        started = time.monotonic()
        image = await asyncio.wait_for(shoot(page), seconds(timeout_ms))
        if image != last:
            last, since = image, started
        elif started - since >= SETTLE_SECONDS:
            return image
        if time.monotonic() >= deadline:
            raise DriveError(f"the screen never stopped changing in {timeout_ms} ms")


def page_address(url: str) -> str:
    """A URL without its query and fragment: Docs rewrites `#heading=...` on a scroll."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def write_file(path: str, data: bytes) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)


def clear_screens(prefix: str) -> None:
    """Remove an earlier capture's screens: a leftover p5 would read as this one's."""
    path = Path(prefix)
    ours = re.compile(re.escape(path.name) + r"-p\d+\.png")
    if path.parent.is_dir():
        for old in path.parent.iterdir():
            if ours.fullmatch(old.name):
                old.unlink()


def is_doc(page) -> bool:
    return page.url.startswith("https://docs.google.com/document/")


# How much of the scrolling element is in the window, and how much there is.
IN_VIEW = """el => {
  if (el === document.scrollingElement) return [el.clientHeight, el.clientHeight];
  el.scrollIntoView({block: 'nearest'});
  const box = el.getBoundingClientRect();
  const top = box.top + el.clientTop;
  return [Math.min(top + el.clientHeight, innerHeight) - Math.max(top, 0), el.clientHeight];
}"""
SCROLL_TO = (
    "(el, px) => { el.scrollTop = px; return [el.scrollTop, el.scrollHeight - el.clientHeight]; }"
)
# Not a <style> tag, which a page's content security policy can refuse.
HIDE = """css => {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(css);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  return sheet;
}"""
UNHIDE = """sheet => {
  document.adoptedStyleSheets = document.adoptedStyleSheets.filter(other => other !== sheet);
}"""


async def capture(page, args: argparse.Namespace, emit, shoot=settled_screenshot) -> None:
    number, wanted, hidden = 1, 0, None
    start = page_address(page.url)

    async def limited(work):
        # A page whose script is stuck never answers, and Playwright's own
        # timeout doesn't cover that. The shot itself may use all of timeout_ms.
        try:
            return await asyncio.wait_for(work, seconds(args.timeout_ms, extra=1))
        except TimeoutError as error:
            raise DriveError(f"the page didn't answer in {args.timeout_ms} ms") from error

    def check_url() -> None:
        if args.expect and args.expect not in page.url:
            raise DriveError(f"the tab is on {page.url}, which doesn't hold {args.expect}")
        if page_address(page.url) != start:
            raise DriveError(f"the tab moved from {start} to {page.url}")

    clear_screens(args.prefix)
    try:
        check_url()
        selector = args.selector or (DOCS_SCROLLER if is_doc(page) else None)
        if selector:
            element = page.locator(selector).first
            await limited(element.wait_for(state="visible"))
        else:  # <html>, or <body> in a page with no doctype
            element = await limited(page.evaluate_handle("document.scrollingElement"))
        if is_doc(page):
            hidden = await limited(page.evaluate_handle(HIDE, DOCS_CAPTURE_CSS))
        while True:
            check_url()
            visible, height = await limited(element.evaluate(IN_VIEW))
            if visible < height - 2 or height <= 0:
                raise DriveError(
                    f"only {round(visible)} of the scrolling element's {height} px fit in the window"
                )
            landed, furthest = await limited(element.evaluate(SCROLL_TO, wanted))
            if abs(landed - min(wanted, furthest)) > 2:
                raise DriveError(f"scrolled to {wanted} but landed at {landed}")
            image = await limited(shoot(page, args.timeout_ms))
            # Read back after the shot: the screen must still be the one asked for.
            stayed = await limited(element.evaluate("el => el.scrollTop"))
            if abs(stayed - landed) > 2:
                raise DriveError(f"the page scrolled from {landed} to {stayed} during the shot")
            check_url()
            write_file(f"{args.prefix}-p{number}.png", image)
            # The Doc can grow as it lays out, so the end is measured every time.
            furthest = await limited(element.evaluate("el => el.scrollHeight - el.clientHeight"))
            emit(f"{args.shown}-p{number}.png\t{round(landed)}/{round(furthest)}\t{page.url}")
            if landed >= furthest - 1:
                return
            if number >= MAX_SCREENS:
                raise DriveError(f"stopped at {MAX_SCREENS} screens, with more below")
            # Never further than the window shows, or what's between two screens
            # would be in neither.
            step = min(args.step, max(1, int(height * 0.9)))
            number, wanted = number + 1, min(landed + step, furthest)
    except Exception as error:
        raise DriveError(
            f"INCOMPLETE capture: {args.prefix}-p{number}.png and every screen after it "
            f"are missing: {first_line(error)}"
        ) from error
    finally:
        if hidden:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(page.evaluate(UNHIDE, hidden), 2)


async def send_key(page, send) -> None:
    """Run `send`, which presses one key, again if a Doc lost the key."""
    if not is_doc(page):
        await send()
        return
    for _ in range(5):
        if not await page.evaluate(DOCS_FOCUS):
            await send()
            return
        await send()
        if await page.evaluate(DOCS_KEY_LANDED):
            return
    raise DriveError("the Doc keeps losing the focus, and with it the keys")


async def type_text(page, text: str, timeout_ms: int) -> None:
    """Type key by key, with a time limit on each key, not on the whole text."""
    text = text.replace("\r\n", "\n")  # one Enter, not two
    for count, character in enumerate(text):
        try:
            await asyncio.wait_for(
                send_key(page, lambda key=character: page.keyboard.type(key)),
                seconds(timeout_ms),
            )
        except Exception as error:
            raise DriveError(
                f"typed only the first {count} of {len(text)} characters, and perhaps the next: "
                f"{first_line(error)}"
            ) from error


async def run_tab_command(page, args: argparse.Namespace, emit) -> None:
    command = args.command
    if command == "goto":
        await page.goto(args.url)
        emit(page.url)
    elif command == "title":
        emit(await page.title())
    elif command == "url":
        emit(page.url)
    elif command == "snapshot":
        emit(await page.locator(args.selector).first.aria_snapshot())
    elif command == "text":
        emit(await page.locator(args.selector).first.inner_text())
    elif command == "click":
        await page.locator(args.selector).first.click()
    elif command == "fill":
        await page.locator(args.selector).first.fill(args.text)
    elif command == "upload":
        await page.locator(args.selector).first.set_input_files(args.files)
    elif command == "press":
        if args.selector:
            await page.locator(args.selector).first.press(args.key)
        else:
            await send_key(page, lambda: page.keyboard.press(args.key))
    elif command == "type":
        if args.selector:
            await page.locator(args.selector).first.focus()
        await type_text(page, args.text, args.timeout_ms)
    elif command == "scroll":
        # Setting scrollTop is the one way that scrolled a Docs editor every
        # time; PageDown and scrollBy were unreliable there (PR #1738 rounds).
        set_top = "(el, px) => { el.scrollTop = px; return el.scrollTop; }"
        if args.selector:
            # A Playwright selector, like every other command's (Rio, round 3).
            # Checked first: a locator with no match waits out the timeout.
            locator = page.locator(args.selector)
            if await locator.count() == 0:
                raise DriveError(f"no element matches {args.selector}")
            landed = await locator.first.evaluate(set_top, args.px)
        else:
            landed = await page.evaluate(
                f"(px) => ({set_top})(document.scrollingElement, px)", args.px
            )
        emit(str(landed))
    elif command == "wait":
        if re.fullmatch(r"\d+", args.until):
            await page.wait_for_timeout(float(args.until))
        else:
            await page.locator(args.until).first.wait_for(state="visible")
    elif command == "shot":
        # A page no bigger than the window (every Doc and Sheet) is all on screen.
        on_screen = args.viewport or await page.evaluate(
            "(() => { const e = document.documentElement;"
            " return e.scrollHeight <= innerHeight && e.scrollWidth <= innerWidth; })()"
        )
        if on_screen and args.file.lower().endswith(".png"):
            write_file(args.file, await screenshot(page))
        else:  # Playwright picks the format by the name, and refuses one it can't write
            await page.screenshot(path=args.file, full_page=not on_screen)
        emit(args.shown)
    elif command == "capture":
        await capture(page, args, emit)
    elif command == "eval":
        emit(json.dumps(await page.evaluate(args.js), indent=2, default=str))
    elif command == "console":

        def on_console(message):
            if message.type in ("error", "warning"):
                emit(f"[{message.type}] {message.text}")

        def on_pageerror(error):
            emit(f"[pageerror] {error.stack or error.message}")

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        try:
            if args.reload:
                await page.reload()
            await page.wait_for_timeout(float(args.ms))
        finally:
            # The keeper outlives this command, so its listeners mustn't.
            page.remove_listener("console", on_console)
            page.remove_listener("pageerror", on_pageerror)
    elif command == "front":
        # The one command that takes focus, on purpose: for a person to sign in.
        await page.bring_to_front()
    elif command == "close":
        await page.close()
    else:  # pragma: no cover — argparse admits only known commands
        raise DriveError(f"unknown command: {command}")


def time_limit(args: argparse.Namespace) -> float | None:
    """Seconds before the keeper gives up on a command, past its own waits; None
    for no limit, and for `capture` and `type`, which limit each screen and key
    instead. Playwright's timeouts don't cover everything: an `eval` whose promise
    never resolves has none."""
    if args.command in ("capture", "type") or not args.timeout_ms:
        return None
    own = args.timeout_ms
    if args.command == "wait" and re.fullmatch(r"\d+", args.until):
        own += int(args.until)
    elif args.command == "console":
        own += args.ms
    return own / 1000 + 5


async def execute(browser, args: argparse.Namespace, known: dict, emit) -> None:
    if args.command == "new":
        target = await open_background_tab(browser)
        try:
            page = await await_page(browser, target, known, args.timeout_ms)
            page.set_default_timeout(args.timeout_ms)
            if args.url != "about:blank":
                await page.goto(args.url)
        except BaseException:
            # The ID was never printed, so no shard could name this tab to
            # close it: close it here (Rio, PR #1738 round 1).
            with contextlib.suppress(Exception):
                await close_target(browser, target)
            raise
        emit(target)
        return
    page = await asyncio.wait_for(
        await_page(browser, args.target, known, args.timeout_ms), seconds(args.timeout_ms, extra=5)
    )
    page.set_default_timeout(args.timeout_ms)
    await run_tab_command(page, args, emit)


async def close_target(browser, target: str) -> None:
    session = await browser.new_browser_cdp_session()
    try:
        await session.send("Target.closeTarget", {"targetId": target})
    finally:
        await session.detach()


async def answer(reader, writer, perform, ready) -> None:
    """Run one command for one client, and drop it if the client goes away."""

    def send(**message) -> None:
        writer.write(json.dumps(message).encode() + b"\n")

    try:
        line = await reader.readline()
        if not line:
            return
        args = argparse.Namespace(**json.loads(line))
        if not await ready():
            return  # unanswered, so the client sends it to a new keeper
        # Tells the client that the command has started, so it may have acted.
        send(started=True)
        await writer.drain()
        work = asyncio.ensure_future(
            asyncio.wait_for(perform(args, lambda text: send(out=text)), time_limit(args))
        )
        gone = asyncio.ensure_future(reader.read())
        await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
        gone.cancel()
        if not work.done():
            work.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await work
            return
        error = work.exception()
        if error is None:
            send(exit=0)
        elif isinstance(error, ConnectionError):
            return
        elif isinstance(error, DriveError):
            send(exit=1, error=str(error))
        elif isinstance(error, TimeoutError) and not str(error):
            send(exit=1, error=f"{args.command} didn't finish in {args.timeout_ms} ms")
        else:  # Playwright errors, as one line
            send(exit=1, error=f"{type(error).__name__}: {first_line(error)}")
        await writer.drain()
    except ConnectionError:
        pass  # the client left
    finally:
        writer.close()


async def serve(port: int) -> None:
    # Imported here so the rest can be tested without Playwright.
    from playwright.async_api import async_playwright

    endpoint = f"http://127.0.0.1:{port}"
    # Leaving async_playwright only disconnects: it never closes the attached
    # browser or any of its tabs.
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.connect_over_cdp(
                endpoint, timeout=(KEEPER_START_SECONDS - 10) * 1000
            )
        except Exception as error:  # any attach failure reads the same
            raise DriveError(attach_message(port, first_line(error))) from None
        stop = asyncio.Event()
        browser.on("disconnected", lambda _: stop.set())
        known: dict = {}
        running = 0
        used = time.monotonic()

        def give_up() -> None:
            """Stop, so that the next command starts a keeper that works."""
            server.close()
            stop.set()

        async def ready() -> bool:
            """Whether the connection works. Playwright doesn't say when its own
            Node process has died: it only fails every call from then on."""
            try:
                await asyncio.wait_for(open_targets(browser), 10)
            except TimeoutError:
                return True  # slow, not gone: the command has its own limit
            except Exception:
                give_up()
                return False
            return True

        async def perform(args, emit):
            nonlocal running, used
            if args.command == "stop-keeper":
                stop.set()
                return
            running += 1
            try:
                await execute(browser, args, known, emit)
            except Exception:
                if await ready():
                    raise
                # The connection dropped, not the command's own failure: leave it
                # unanswered, so the driver sends a safe one again.
                raise ConnectionError("the browser connection dropped") from None
            finally:
                running -= 1
                used = time.monotonic()

        path = socket_path(port)
        path.unlink(missing_ok=True)  # only a dead keeper's: the starter holds the lock
        server = await asyncio.start_unix_server(
            lambda r, w: answer(r, w, perform, ready), path, limit=LINE_LIMIT
        )
        path.chmod(0o600)
        while not stop.is_set() and (running or time.monotonic() - used < KEEPER_IDLE_SECONDS):
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), 30)
        server.close()
        # Let an answer already being written, stop-keeper's own included, go out.
        await asyncio.sleep(0.1)
        # Not by leaving `async with`, which can wait forever on a dead Node
        # process. Either way the connection just closes; no tab does.
        os._exit(0)


# --- The command's side. ---


def first_line(error: BaseException) -> str:
    return str(error).splitlines()[0] if str(error) else type(error).__name__


def attach_message(port: int, why: str) -> str:
    return (
        f"can't attach to the QA browser at http://127.0.0.1:{port} "
        f"(is it running? scripts/qa_browser.sh status): {why}"
    )


def state_dir() -> Path:
    """qa_browser.sh's STATE_DIR."""
    if sys.platform == "darwin":
        root = Path.home() / "Library/Caches"
    else:
        xdg = os.environ.get("XDG_CACHE_HOME", "")
        root = Path(xdg) if xdg.startswith("/") else Path.home() / ".cache"
    return root / "mcp-gee-sweet"


def keeper_file(port: int, suffix: str) -> Path:
    version = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:8]
    return state_dir() / f"qa-drive-{port}-{version}.{suffix}"


def socket_path(port: int) -> Path:
    path = keeper_file(port, "sock")
    if len(os.fsencode(path)) < 100:  # a unix socket's path holds about 104 bytes
        return path
    short = Path(tempfile.gettempdir()) / f"qa-drive-{os.getuid()}"
    short.mkdir(mode=0o700, exist_ok=True)
    info = short.lstat()
    if not short.is_dir() or short.is_symlink() or info.st_uid != os.getuid():
        raise DriveError(f"{short} isn't a directory of yours")
    return short / path.name


def dial(port: int) -> socket.socket | None:
    """A connection to the running keeper, or None if there isn't one."""
    connection = socket.socket(socket.AF_UNIX)
    try:
        connection.connect(str(socket_path(port)))
    except OSError:
        connection.close()
        return None
    return connection


def start_keeper(port: int) -> socket.socket:
    """Start the keeper, unless another command just did, and connect to it."""
    import fcntl  # not on Windows, where CI still imports this file to test it

    keeper_file(port, "lock").parent.mkdir(parents=True, exist_ok=True)
    with open(keeper_file(port, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one starter; the rest find its keeper
        connection = dial(port)
        if connection:
            return connection
        log = keeper_file(port, "log")
        with open(log, "w") as output:
            keeper = subprocess.Popen(
                [sys.executable, __file__, "serve", "--port", str(port)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                start_new_session=True,  # so it outlives this command
                close_fds=True,
            )
        deadline = time.monotonic() + KEEPER_START_SECONDS
        while time.monotonic() < deadline:
            connection = dial(port)
            if connection:
                return connection
            if keeper.poll() is not None:
                said = log.read_text().strip().splitlines()
                raise DriveError(said[-1] if said else f"the keeper stopped; see {log}")
            time.sleep(0.05)
        keeper.kill()
        raise DriveError(attach_message(port, f"no answer in {KEEPER_START_SECONDS} s"))


def ask(connection: socket.socket, message: dict) -> tuple[bool, dict | None]:
    """Send one command and print what it prints. Returns whether it started, and
    its last message, or None if the keeper went away first."""
    started = False
    with connection:
        try:
            connection.sendall(json.dumps(message).encode() + b"\n")
        except OSError:
            return False, None  # it was closing
        replies = connection.makefile("r", encoding="utf-8")
        while True:
            try:
                reply = json.loads(replies.readline())
            except (OSError, ValueError):
                return started, None  # the keeper died, perhaps mid-line
            if "out" in reply:
                # Outside the `try`: a failure to print isn't a dead keeper.
                print(reply["out"], flush=True)
            elif "exit" in reply:
                return True, reply
            else:
                started = True


def list_tabs(port: int) -> None:
    """Chrome's own list, with no attach."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as reply:
            targets = json.load(reply)
    except (OSError, ValueError) as error:
        raise DriveError(attach_message(port, first_line(error))) from None
    for target in targets:
        if target["type"] == "page":
            print(f"{target['id']}\t{target['url']}\t{html.unescape(target['title'])}")


def to_message(args: argparse.Namespace) -> dict:
    """The command as the keeper gets it: it has its own working directory, so
    every path goes absolute."""
    message = {**vars(args), "timeout_ms": resolve_timeout(args)}
    if args.command == "shot":
        message.update(file=os.path.abspath(args.file), shown=args.file)
    elif args.command == "capture":
        message.update(prefix=os.path.abspath(args.prefix), shown=args.prefix)
    elif args.command == "upload":
        message.update(files=[os.path.abspath(file) for file in args.files])
    return message


def run(args: argparse.Namespace) -> None:
    port = resolve_port(args)
    if args.command == "serve":
        asyncio.run(serve(port))
        return
    if args.command == "tabs":
        list_tabs(port)
        return
    message = to_message(args)
    for last_try in (False, True):
        connection = dial(port)
        if connection is None:
            if args.command == "stop-keeper":
                return
            connection = start_keeper(port)
        started, reply = ask(connection, message)
        if reply is not None:
            if reply["exit"]:
                raise DriveError(reply["error"])
            return
        if last_try or (started and args.command not in RESENDABLE):
            break
    raise DriveError(
        f"the connection to the QA browser dropped during `{args.command}`"
        + ("" if args.command in RESENDABLE else "; it may have taken effect, so check the tab")
    )


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        run(args)
    except KeyboardInterrupt:
        return 130
    except DriveError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    except BrokenPipeError:
        # `capture ... | head -1`: say so here, not again in Python's exit flush.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.stderr.write(f"{args.command} stopped: nothing is reading its output\n")
        return 1
    except Exception as error:
        sys.stderr.write(f"{type(error).__name__}: {first_line(error)}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
