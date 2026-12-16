"""Finding and running tools ENABLED_TOOLS hides (#1750).

With `ENABLED_TOOLS` set, a tool it leaves out isn't registered at all. Unset, every
tool registers: a lazy-loading client (Claude Code) lists them all, and any other
client is given the default view, which lists only `default` (#1751,
`client_views.py`). When a tool the runners can reach is hidden and `TOOL_SEARCH` is
`auto`, the server registers three more tools: `search_tools`
finds hidden tools by keyword, `run_read_tool` runs a hidden read-only one, and
`run_tool` runs any. Two runners, because a tool carries one set of annotations: a
client that allows only reads can still use the first two, and a client's
confirmation before a write still comes up, in front of `run_tool`.

`server.tool()` records each tool the selection leaves out in `HIDDEN`. A hidden tool is
built into an mcp `Tool` on first use, from the same function and annotations
`tool()` would have registered, so its arguments are validated the same way. The
runner calls the tool's function itself, inside its own `_timed` wrapper, so a hidden
tool's result and errors reach the client as the registered tool's would.

The tool list is still fixed at startup: nothing here changes what `tools/list`
returns. Design: docs/design/tool-search.md.
"""

import functools
import inspect
import math
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.tools.base import Tool
from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field, ValidationError

from . import auth, tool_groups
from .auth import INJECTED, ToolContext
from .tools.params import NullableRef

AUTO = "auto"
OFF = "off"
SETTINGS = (AUTO, OFF)

# How many matches one search returns: each carries its full description and schema.
MAX_RESULTS = 5

# Added to the server's `instructions` line when the three tools are registered.
INSTRUCTIONS = " Tools not listed here can be found with `search_tools`."

READY = "ready"
NEEDS_REAUTHORIZATION = "needs_reauthorization"
NOT_ENABLED = "not_enabled"


def is_error_result(result: Any) -> bool:
    """Whether a tool's raw result is its own report that the call failed (#579): a
    dict with a non-empty top-level `error`, or a list whose one entry is a dict
    holding only that (`list_events`, `list_files`, `find_in_spreadsheet`, ...).

    A per-item `error` inside a result that also carries data isn't one: a list
    entry beside others (a later page's `partial` failure), a dict entry with other
    keys (`get_multiple_spreadsheet_summary`'s per-spreadsheet `"error": None`)."""
    if isinstance(result, dict):
        return bool(result.get("error"))
    if isinstance(result, list) and len(result) == 1 and isinstance(result[0], dict):
        return result[0].keys() == {"error"} and bool(result[0]["error"])
    return False


# Whether the hidden tool a runner ran returned an error result, for the runner's
# `_timed` to log (#579). `run()` converts the raw result to a CallToolResult before
# returning, so `_timed` can't see it there. A one-item list, so the value `run()`
# sets inside the awaited call is the one `_timed` reads after it.
_RAN_ERROR: ContextVar[list[bool] | None] = ContextVar("mcp_gee_sweet_ran_error", default=None)


@contextmanager
def track_ran_error() -> Iterator[list[bool]]:
    """Around one tool call: `[True]` afterwards if a runner in it ran a hidden tool
    whose raw result was an error result."""
    box = [False]
    token = _RAN_ERROR.set(box)
    try:
        yield box
    finally:
        _RAN_ERROR.reset(token)


def parse_setting(value: str | None) -> tuple[str, str | None]:
    """TOOL_SEARCH / --tool-search as (mode, problem). Unset or empty is `auto`, and
    case is ignored. Any other value is `off`, with a problem for the startup warning:
    it's a lock-down setting, and the server's others fail closed too (an invalid
    LOCAL_FILE_ACCESS is `off`, an invalid GMAIL_SEND `confirm`; PR #1754 QA round 1)."""
    text = (value or "").strip()
    if not text:
        return AUTO, None
    if text.lower() in SETTINGS:
        return text.lower(), None
    return OFF, (
        f"TOOL_SEARCH: {text!r} is neither {AUTO} nor {OFF}; using {OFF}, so no "
        "tool-search tools are registered."
    )


@dataclass
class HiddenTool:
    """A tool the selection left out, as `server.tool()` saw it."""

    func: Any
    annotations: ToolAnnotations | None
    groups: frozenset[str]
    deprecated: bool = False
    old_names: tuple[str, ...] = ()
    local_only: bool = False

    @property
    def name(self) -> str:
        return self.func.__name__

    @property
    def service(self) -> str | None:
        return tool_groups.service_group(self.func.__module__)

    @property
    def read_only(self) -> bool:
        """Whether `run_read_tool` runs it: marked read-only, and not a tool that only
        works on local files. `download_file` and `download_folder` are read-only to
        Google but write files on the server's machine, and `default` leaves the
        local-file tools out on purpose, so they go through `run_tool`'s prompt (PR
        #1754 QA round 1)."""
        return bool(self.annotations and self.annotations.read_only_hint) and not self.local_only

    @functools.cached_property
    def tool(self) -> Tool:
        """The mcp Tool registering this function would have built, with unknown
        arguments refused as `server._enforce_strict_tool_args` does (#239)."""
        built = Tool.from_function(self.func, annotations=self.annotations)
        arg_model = built.fn_metadata.arg_model
        arg_model.model_config["extra"] = "forbid"
        arg_model.model_rebuild(force=True)
        return built

    @functools.cached_property
    def _search_text(self) -> tuple[frozenset[str], str, str]:
        name_words = frozenset(self.name.split("_"))
        for old in self.old_names:
            name_words |= frozenset(old.split("_"))
        names = " ".join((self.name, *self.old_names))
        return name_words, names, (self.func.__doc__ or "").lower()

    def word_score(self, word: str) -> int:
        """How well one query word (lowercased) matches this tool: a whole word of its
        name (or an old name's) counts most, then part of a name or a group, then its
        description. Zero is no match."""
        name_words, names, description = self._search_text
        forms = {word, word[:-1]} if len(word) > 3 and word.endswith("s") else {word}
        total = 0
        if forms & name_words:
            total += 3
        elif any(form in names for form in forms):
            total += 2
        if forms & self.groups:
            total += 2
        if any(re.search(rf"\b{re.escape(form)}", description) for form in forms):
            total += 1
        return total


@dataclass
class HiddenTools:
    """What `server.tool()` recorded: the hidden tools, the registered ones' names,
    and the local-only tools LOCAL_FILE_ACCESS=off excluded, which are neither."""

    tools: dict[str, HiddenTool] = field(default_factory=dict)
    registered: set[str] = field(default_factory=set)
    excluded_local_only: set[str] = field(default_factory=set)

    def add(self, hidden: HiddenTool) -> None:
        self.tools[hidden.name] = hidden

    def searchable(self) -> list[HiddenTool]:
        """Hidden tools search can return: a deprecated one never, since its
        replacement is what a caller should find."""
        return [t for t in self.tools.values() if not t.deprecated]

    def runnable(self) -> bool:
        """Whether anything is hidden for the runners to run."""
        return bool(self.tools)


HIDDEN = HiddenTools()


def availability(hidden: HiddenTool) -> tuple[str, str | None]:
    """Whether `hidden` can run on this server now, and if not, what to do. Read on
    every call: a tool call can re-authorize mid-session (#873).

    Gmail's scope is the one the selection decides (#790): it's requested only when a
    Gmail tool is registered, so a hidden Gmail tool on a server with none can't
    work. When it was requested but the token lacks it, the Gmail tools return the
    re-authorization instructions themselves, and this reports the same text."""
    if hidden.service == "gmail":
        if not auth.gmail_enabled():
            return NOT_ENABLED, (
                "This server has no Gmail tool enabled, so it never asked Google for "
                "mailbox access. Add `gmail` (or this tool's name) to ENABLED_TOOLS "
                "(or --include-tools) and restart the server."
            )
        if unauthorized := auth.get_gmail_unauthorized_message():
            return NEEDS_REAUTHORIZATION, unauthorized
    return READY, None


def _runner_for(hidden: HiddenTool) -> str:
    return "run_read_tool" if hidden.read_only else "run_tool"


def _describe(hidden: HiddenTool) -> dict[str, Any]:
    tool = hidden.tool
    state, detail = availability(hidden)
    entry: dict[str, Any] = {
        "name": hidden.name,
        "description": inspect.cleandoc(tool.description),
        "groups": sorted(hidden.groups),
        "annotations": (
            tool.annotations.model_dump(exclude_none=True, by_alias=True)
            if tool.annotations
            else {}
        ),
        "input_schema": tool.parameters,
        "availability": state,
        "run_with": _runner_for(hidden),
    }
    if detail:
        entry["availability_detail"] = detail
    return entry


# Words that say nothing about which tool is meant. A query of nothing else is
# searched as written.
_STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "some",
        "that",
        "the",
        "their",
        "them",
        "this",
        "to",
        "up",
        "using",
        "via",
        "what",
        "when",
        "where",
        "which",
        "with",
        "without",
        "you",
        "your",
    ]
)


# Words that ask to read something. They say what kind of tool is wanted, not which
# one, so they lift the read-only tools instead of matching names: as a keyword, `get`
# matched `export_revision`'s description and put it ahead of `list_revisions` for
# "get the revisions of a doc" (PR #1754 QA round 1).
_READ_VERBS = frozenset(
    ["check", "fetch", "find", "get", "list", "look", "read", "search", "see", "show", "view"]
)
# What a read verb adds to a read-only tool that matched another word: less than any
# match on a word that names a tool, enough to settle a near tie.
_READ_BONUS = 1.0


def _query_words(words: list[str]) -> tuple[list[str], bool]:
    """`words` without stop words, one-letter words and read verbs, unless that leaves
    none, and whether the query asked to read."""
    kept = [w for w in words if len(w) > 1 and w not in _STOP_WORDS]
    wants_read = any(w in _READ_VERBS for w in kept)
    keywords = [w for w in kept if w not in _READ_VERBS]
    if keywords:
        return keywords, wants_read
    return (kept or words), False


def _scores(words: list[str], candidates: list[HiddenTool], wants_read: bool = False):
    """Each candidate with its score. A word matches with a weight by how rare it is
    among the candidates, so a word most tools share (`doc`, `file`) can't outweigh
    the word that names the tool (`revisions`; PR #1754 QA round 1)."""
    per_word = {w: [t.word_score(w) for t in candidates] for w in dict.fromkeys(words)}
    total = len(candidates)
    # BM25's inverse document frequency: positive even when every candidate matches,
    # so a word shared by all of a small group still counts.
    weight = {}
    for w, scores in per_word.items():
        matched = sum(1 for s in scores if s)
        weight[w] = math.log(1 + (total - matched + 0.5) / (matched + 0.5))
    for i, tool in enumerate(candidates):
        score = sum(scores[i] * weight[w] for w, scores in per_word.items())
        if score and wants_read and tool.read_only:
            score += _READ_BONUS
        yield tool, score


def search(query: str, group: str | None = None, hidden: HiddenTools | None = None) -> dict:
    """The body of `search_tools`, apart from its registration."""
    hidden = HIDDEN if hidden is None else hidden
    words = re.findall(r"[a-z0-9]+", (query or "").lower())
    if not words:
        return {"error": "query needs at least one word, e.g. 'revisions' or 'calendar acl'."}
    if group is not None and group not in tool_groups.GROUP_NAMES:
        groups = ", ".join(sorted(tool_groups.GROUP_NAMES - {tool_groups.ALL}))
        return {"error": f"No tool group named {group!r}. Groups: {groups}."}
    candidates = [
        t for t in hidden.searchable() if group in (None, tool_groups.ALL) or group in t.groups
    ]
    keywords, wants_read = _query_words(words)
    # Ties go to the tool that changes nothing, the safer one to suggest first.
    scored = sorted(
        ((round(score, 9), t) for t, score in _scores(keywords, candidates, wants_read)),
        key=lambda s: (-s[0], not s[1].read_only, s[1].name),
    )
    matches = [t for score, t in scored if score > 0][:MAX_RESULTS]
    result: dict[str, Any] = {"tools": [_describe(t) for t in matches]}
    if not matches:
        result["note"] = (
            f"No hidden tool matches {query!r}. Tools this server lists are called "
            "directly and aren't searched; try other words or no group."
        )
    return result


def _hidden_tool(name: str, hidden: HiddenTools) -> HiddenTool:
    """The hidden tool `name`, or a ToolError saying why it can't be run."""
    if (found := hidden.tools.get(name)) is not None:
        return found
    if name in hidden.registered:
        raise ToolError(f"{name} is already one of this server's tools: call it directly.")
    if (renamed := tool_groups.RENAMED_TOOLS.get(name)) is not None:
        raise ToolError(f"{name} was renamed {renamed.new}; run {renamed.new} instead.")
    if name in hidden.excluded_local_only:
        raise ToolError(
            f"{name} only works on files on the server's machine, and this server "
            "doesn't allow that (LOCAL_FILE_ACCESS=off)."
        )
    raise ToolError(f"No tool named {name!r}. Use search_tools to find one.")


async def run(
    name: str,
    arguments: dict[str, Any] | None,
    ctx: Any,
    *,
    read_only: bool,
    hidden: HiddenTools | None = None,
) -> Any:
    """The body of both runners: check, validate, then call the hidden tool's own
    function. Its exceptions propagate unchanged, so the runner's `_timed` wrapper
    reports them exactly as the tool's own wrapper would, and an error result is
    recorded for that wrapper's log line (`track_ran_error`)."""
    target = _hidden_tool(name, HIDDEN if hidden is None else hidden)
    if read_only and not target.read_only:
        why = (
            "writes files on the server's machine"
            if target.local_only and target.annotations and target.annotations.read_only_hint
            else "can change data (it isn't marked read-only)"
        )
        raise ToolError(f"{name} {why}, so run_read_tool won't run it. Use run_tool.")
    state, detail = availability(target)
    if state == NOT_ENABLED:
        raise ToolError(f"{name} can't run on this server. {detail}")
    tool = target.tool
    try:
        validated = tool.fn_metadata.validate_arguments(arguments or {})
    except ValidationError as e:
        raise ToolError(f"Invalid arguments for {name}: {e}") from e
    direct = {tool.context_kwarg: ctx} if tool.context_kwarg else {}
    result = await tool.fn_metadata.call_fn(tool.fn, tool.is_async, validated, direct)
    if (ran_error := _RAN_ERROR.get()) is not None:
        ran_error[0] = is_error_result(result)
    # The registered tool's own conversion: the same content and structured content,
    # validated against its own output schema. A 2026-07-28 confirmation round's
    # InputRequiredResult passes through (#1235).
    return tool.fn_metadata.convert_result(result)


# The three tools. Their descriptions are kept short: they're in every session's
# tool list (tests/test_tool_search.py pins the combined size).


async def search_tools(
    query: Annotated[str, Field(description="Keywords, e.g. 'doc revisions'.")],
    group: Annotated[
        NullableRef,
        Field(description="Only tools in this group: sheets, drive, docs, calendar, gmail, ..."),
    ] = None,
    ctx: ToolContext = INJECTED,
) -> dict[str, Any]:
    """Find tools this server has but doesn't list, by keyword.

    Returns up to 5 matches, each with its description, input_schema, annotations,
    availability (ready, needs_reauthorization or not_enabled, with what to do) and
    run_with: the runner to call it through."""
    return search(query, group)


async def run_read_tool(
    name: Annotated[str, Field(description="A tool name from search_tools.")],
    arguments: Annotated[
        dict[str, Any] | None, Field(description="The tool's arguments, per its input_schema.")
    ] = None,
    ctx: ToolContext = INJECTED,
) -> CallToolResult:
    """Run a read-only tool found with search_tools. Refuses a tool that can change
    data or writes local files: use run_tool for that."""
    return await run(name, arguments, ctx, read_only=True)


async def run_tool(
    name: Annotated[str, Field(description="A tool name from search_tools.")],
    arguments: Annotated[
        dict[str, Any] | None, Field(description="The tool's arguments, per its input_schema.")
    ] = None,
    ctx: ToolContext = INJECTED,
) -> CallToolResult:
    """Run any tool found with search_tools, including one that changes data."""
    return await run(name, arguments, ctx, read_only=False)


SEARCH_TOOLS = (
    (search_tools, ToolAnnotations(title="Search Tools", read_only_hint=True)),
    (run_read_tool, ToolAnnotations(title="Run Read-Only Tool", read_only_hint=True)),
    (
        run_tool,
        ToolAnnotations(title="Run Tool", read_only_hint=False, destructive_hint=True),
    ),
)
SEARCH_TOOL_NAMES = tuple(func.__name__ for func, _ in SEARCH_TOOLS)
