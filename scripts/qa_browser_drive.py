#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.65.3"]
# ///
"""Drive one tab of the shared QA browser from the command line.

The QA browser (`scripts/qa_browser.sh`) is one signed-in Chrome with a
remote-debugging (CDP) endpoint. Every command here attaches to it, acts on one
tab, and detaches without closing anything, so any number of release-pass
shards can drive it at once, each in its own tab, with no MCP server per shard.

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
    uv run scripts/qa_browser_drive.py wait MS|SELECTOR --target ID
    uv run scripts/qa_browser_drive.py scroll PX [SELECTOR] --target ID  # sets scrollTop
    uv run scripts/qa_browser_drive.py shot FILE [--viewport] --target ID
    uv run scripts/qa_browser_drive.py eval JS --target ID
    uv run scripts/qa_browser_drive.py console [MS] [--reload] --target ID
    uv run scripts/qa_browser_drive.py front --target ID                # takes focus, for signing in
    uv run scripts/qa_browser_drive.py close --target ID

Selectors are Playwright selectors: css, text=..., role=button[name="..."].
Options for every command: --port (default $QA_BROWSER_PORT, else 9333, as
qa_browser.sh) and --timeout-ms (default $QA_BROWSER_TIMEOUT_MS, else 30000).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

DEFAULT_PORT = 9333
DEFAULT_TIMEOUT_MS = 30000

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
    "wait",
    "scroll",
    "shot",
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
    p = sub.add_parser("eval", parents=[tab])
    p.add_argument("js")
    p = sub.add_parser("console", parents=[tab])
    p.add_argument("ms", nargs="?", type=int, default=5000)
    p.add_argument("--reload", action="store_true", help="reload first, to catch startup errors")
    sub.add_parser("front", parents=[tab], help="bring the tab's window forward (for signing in)")
    sub.add_parser("close", parents=[tab])
    return parser


def resolve_port(args: argparse.Namespace) -> int:
    return args.port if args.port is not None else _env_int("QA_BROWSER_PORT", DEFAULT_PORT)


def resolve_timeout(args: argparse.Namespace) -> int:
    if args.timeout_ms is not None:
        return args.timeout_ms
    return _env_int("QA_BROWSER_TIMEOUT_MS", DEFAULT_TIMEOUT_MS)


def page_target_id(page) -> str:
    """Chrome's target ID for a page: stable for the tab's life, unique across tabs."""
    session = page.context.new_cdp_session(page)
    try:
        return session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
    finally:
        session.detach()


def all_pages(browser) -> list:
    return [page for context in browser.contexts for page in context.pages]


def page_ids(pages, target_id=page_target_id, errors=None):
    """(page, ID) for each page whose ID could be read. Another shard can close
    its tab while this one reads the list, so a failed read skips that page; it
    goes in `errors`, if given, for a caller that has to say why it found nothing."""
    for page in pages:
        try:
            yield page, target_id(page)
        except Exception as error:  # usually the tab closed mid-read
            if errors is not None:
                errors.append(error)


def find_page(pages, target: str, target_id=page_target_id):
    """The page whose target ID is `target`; never a fallback to another tab."""
    errors: list[Exception] = []
    for page, page_id in page_ids(pages, target_id, errors):
        if page_id == target:
            return page
    message = (
        f"no tab with ID {target}: it was closed, or the browser restarted. "
        "Open a new one with `new` and use the ID it prints."
    )
    if errors:
        # The target may be one of the tabs that couldn't be read: say so,
        # rather than report a live tab as gone.
        first = str(errors[0]).splitlines()[0] if str(errors[0]) else type(errors[0]).__name__
        message += f" ({len(errors)} tab(s) couldn't be read, so it may be one of those: {first})"
    raise DriveError(message)


def open_background_tab(browser, timeout_ms: int):
    """Open a tab without bringing Chrome to the front.

    Playwright's `new_page()` opens a foreground tab, which activates Chrome and
    takes focus from whatever the user is typing in (checked live). Chrome's own
    `Target.createTarget` with `background: true` doesn't. The new target joins
    the default context, the signed-in profile's, and Playwright attaches to it
    on its own; this waits for that page and returns it.
    """
    if not browser.contexts:
        raise DriveError("the QA browser has no browser context to open a tab in")
    context = browser.contexts[0]
    session = browser.new_browser_cdp_session()
    try:
        created = session.send("Target.createTarget", {"url": "about:blank", "background": True})
    finally:
        session.detach()
    target = created["targetId"]
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        for page, page_id in page_ids(context.pages):
            if page_id == target:
                return page
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DriveError(f"tab {target} opened, but Playwright never attached to it")
        # Any shard's new tab fires this, and a timeout is normal: either way
        # the loop re-checks the list for ours.
        with contextlib.suppress(Exception):
            context.wait_for_event("page", timeout=min(remaining, 1.0) * 1000)


def connect(pw, port: int):
    endpoint = f"http://127.0.0.1:{port}"
    try:
        return pw.chromium.connect_over_cdp(endpoint)
    except Exception as error:  # any attach failure reads the same
        first_line = str(error).split("\n")[0]
        raise DriveError(
            f"can't attach to the QA browser at {endpoint} "
            f"(is it running? scripts/qa_browser.sh status): {first_line}"
        ) from None


def run_tab_command(page, args: argparse.Namespace) -> None:
    command = args.command
    if command == "goto":
        page.goto(args.url)
        print(page.url)
    elif command == "title":
        print(page.title())
    elif command == "url":
        print(page.url)
    elif command == "snapshot":
        print(page.locator(args.selector).first.aria_snapshot())
    elif command == "text":
        print(page.locator(args.selector).first.inner_text())
    elif command == "click":
        page.locator(args.selector).first.click()
    elif command == "fill":
        page.locator(args.selector).first.fill(args.text)
    elif command == "upload":
        page.locator(args.selector).first.set_input_files(args.files)
    elif command == "press":
        if args.selector:
            page.locator(args.selector).first.press(args.key)
        else:
            page.keyboard.press(args.key)
    elif command == "scroll":
        # Setting scrollTop is the one way that scrolled a Docs editor every
        # time; PageDown and scrollBy were unreliable there (PR #1738 rounds).
        set_top = "(el, px) => { el.scrollTop = px; return el.scrollTop; }"
        if args.selector:
            # A Playwright selector, like every other command's (Rio, round 3).
            # Checked first: a locator with no match waits out the timeout.
            locator = page.locator(args.selector)
            if locator.count() == 0:
                raise DriveError(f"no element matches {args.selector}")
            landed = locator.first.evaluate(set_top, args.px)
        else:
            landed = page.evaluate(f"(px) => ({set_top})(document.scrollingElement, px)", args.px)
        print(landed)
    elif command == "wait":
        if re.fullmatch(r"\d+", args.until):
            page.wait_for_timeout(float(args.until))
        else:
            page.locator(args.until).first.wait_for(state="visible")
    elif command == "shot":
        path = Path(args.file)
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=not args.viewport)
        print(path)
    elif command == "eval":
        print(json.dumps(page.evaluate(args.js), indent=2, default=str))
    elif command == "console":

        def on_console(message):
            if message.type in ("error", "warning"):
                print(f"[{message.type}] {message.text}", flush=True)

        def on_pageerror(error):
            print(f"[pageerror] {error.stack or error.message}", flush=True)

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        if args.reload:
            page.reload()
        page.wait_for_timeout(float(args.ms))
    elif command == "front":
        # The one command that takes focus, on purpose: for a person to sign in.
        page.bring_to_front()
    elif command == "close":
        page.close()
    else:  # pragma: no cover — argparse admits only known commands
        raise DriveError(f"unknown command: {command}")


def run(args: argparse.Namespace) -> None:
    # Imported here so the argument handling can be tested without Playwright.
    from playwright.sync_api import sync_playwright

    port = resolve_port(args)
    timeout = resolve_timeout(args)
    # Leaving sync_playwright only disconnects: it never closes the attached
    # browser or any of its tabs.
    with sync_playwright() as pw:
        browser = connect(pw, port)
        if args.command == "tabs":
            for page, page_id in page_ids(all_pages(browser)):
                try:
                    title = page.title()
                except Exception:  # the tab closed mid-read
                    continue
                print(f"{page_id}\t{page.url}\t{title}")
            return
        if args.command == "new":
            page = open_background_tab(browser, timeout)
            page.set_default_timeout(timeout)
            if args.url != "about:blank":
                try:
                    page.goto(args.url)
                except Exception:
                    # The ID was never printed, so no shard could name this
                    # tab to close it: close it here (Rio, PR #1738 round 1).
                    with contextlib.suppress(Exception):
                        page.close()
                    raise
            print(page_target_id(page))
            return
        page = find_page(all_pages(browser), args.target)
        page.set_default_timeout(timeout)
        run_tab_command(page, args)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run(args)
    except KeyboardInterrupt:
        return 130
    except DriveError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    except Exception as error:  # Playwright errors, as one line
        sys.stderr.write(
            f"{type(error).__name__}: {str(error).splitlines()[0] if str(error) else ''}\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
