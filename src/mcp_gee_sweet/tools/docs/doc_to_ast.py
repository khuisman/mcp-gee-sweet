r"""Docs API `documents().get()` response -> this project's own AST (docs/ast.py).

The read-side inverse of emitter.py's AST -> Docs API requests: walks the live
document structure into the same node types the write pipeline (html_parser.py
-> emitter.py) already produces, so markdown_export.py's AST -> Markdown pass
can reuse exactly the mapping markdown-support.md documents for the write
direction, just run backwards.

It walks one tab: markdown_export.py reads every tab (includeTabsContent) and hands
this module the one tab it picked, projected onto the document's top level by
tabs.select_tab (#1203), so the walk sees the same shape a one-tab read returns.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Links come from `_link_url`, shared by text runs and images, which rebuilds a heading or
bookmark link (reported by ID, with no `url`) as a same-document URL.

`_text_run_to_run` turns every `"\v"` (soft break) into `"\n"`, and a plain run's `"\n"`
renders as `<br>` with edge breaks outside its link (#1057);
`get_doc_structure`/`find_in_doc` still decode only Courier New runs
(`decode_code_run_text`). A nested table renders a placeholder note, except the
emitter's quote-bar wrapper (#1122), recognized by its whole signature
(`_quote_bar_wrapped`), which reads as the quoted table it holds, placed by the indent
its cell's first paragraph records; the newline `insertTable` put before it is dropped
before the table is placed (`_ListItemContext.discard`), or it would end the quote,
except an unquoted one after a quoted table, which keeps two quotes apart
(`_ends_a_quoted_table`).

An ordered item renders its ordinal from `BulletItem.number`, which `document_to_ast`
counts per `listId` and nesting level over body paragraphs, never per contiguous run,
since a table or paragraph between two items doesn't restart a Docs list (#1208).
`startNumber` 0 means 1 only for lettered and Roman levels.

A block inside a list item (#1302, the inverse of #1094) is found by indent in
`doc_to_ast._ListItemContext`: a non-bullet paragraph after an item with `indentStart ==
indentFirstLine` at that item's level's text indent (or a shallower level's), plus 36pt
per quote level, gets that level as `list_depth`, with its quote depth counted from the
text indent, not the margin. It tracks the `listId` open at each depth, since a sublist
of the other type has its own (#1072). A table (no indent in the API) and a quote whose
indent also reads as a deeper margin quote wait: they're inside an item only when the
list goes on after them (an item of a list open at that depth, a sublist nested under
the last item, or a plainly in-item block), else outside as read.

A native checklist item (#1280) is one whose list level has `glyphType`
`GLYPH_TYPE_UNSPECIFIED` and a `glyphFormat` (`is_checklist_level`; a list from Drive's
HTML import has the same type and no format): a bullet task item, never a numbered
one. The Docs API reports an open and a checked box alike, so the state is the `checked`
key markdown_export puts on the paragraph's `bullet`, and an item without one reads as
open. The emitter's stand-in for a checked item is found by `_stand_in_marker`, like a
numbered one. So one source list can be up to three kinds of Docs list (plain,
checklist, stand-in), and `one_task_list` says whether two items' kinds can be one.

The read side is three modules, doc_to_ast.py, ast_to_markdown.py and
markdown_export.py, and each one's docstring holds the rules for its own part.

History: docs/design/module-history.md#toolsdocsdoc_to_astpy--docsast_to_markdownpy--docsmarkdown_exportpy
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Literal

from .ast import (
    CHECKED_MARKER,
    CHECKED_PREFIX,
    UNCHECKED_PREFIX,
    BulletItem,
    Cell,
    DocNode,
    Heading,
    Image,
    NamedBlock,
    Paragraph,
    RGBColor,
    Row,
    Run,
    Table,
)
from .emitter import (
    _BLOCKQUOTE_INDENT_PT_PER_LEVEL,
    _LIST_INDENT_FIRST_LINE_PT,
    _LIST_INDENT_START_PT,
    _MAX_LIST_NESTING_LEVEL,
    _border_width,
    is_rule_style,
    list_level_indents,
    literal_list_marker,
)
from .links import is_script_link

_HEADING_LEVELS = {f"HEADING_{i}": i for i in range(1, 7)}


def document_to_ast(document: dict) -> list[DocNode]:
    """Walk a `documents().get()` response body into a list of DocNode."""
    nodes: list[DocNode] = []
    list_counter = _ListCounter()
    items = _ListItemContext(document)
    for elem in document.get("body", {}).get("content", []):
        if "paragraph" in elem:
            para = elem["paragraph"]
            pieces = _split_at_horizontal_rules(para)
            if len(pieces) > 1:
                nodes.extend(_paragraph_with_rules(para, pieces, document, list_counter, items))
                continue
            node = _paragraph_to_node(para, document, list_counter)
            if isinstance(node, BulletItem):
                items.item(para.get("bullet") or _literal_item_bullet(node))
            else:
                items.block(node, para)
            nodes.append(node)
        elif "table" in elem:
            wrapped = _quote_bar_wrapped(elem["table"])
            if wrapped is None:
                table = _table_elem_to_ast(elem["table"], document)
                items.table(table)
            else:
                # A quoted table in its quote-bar wrapper (#1122): placed by the quote
                # indent the wrapper records, like a quoted paragraph.
                inner, indent = wrapped
                if nodes and _is_empty_paragraph(nodes[-1]) and not _ends_a_quoted_table(nodes):
                    # The newline insertTable puts before every table. Kept, it read
                    # as a blank line that ended the quote before its table. Dropped
                    # before the table is placed, which can settle its list depth.
                    items.discard(nodes.pop())
                table = _table_elem_to_ast(inner, document)
                table.blockquote_depth = max(1, round(indent / _BLOCKQUOTE_INDENT_PT_PER_LEVEL))
                pstyle = {
                    "indentStart": {"magnitude": indent},
                    "indentFirstLine": {"magnitude": indent},
                    "borderLeft": {"width": {"magnitude": 1}},
                }
                items.block(table, {"paragraphStyle": pstyle})
            nodes.append(table)
        # sectionBreak, tableOfContents: no Markdown equivalent, silently skipped
        # — same "unsupported construct" convention html_parser.py uses on write.
    items.close()
    return nodes


# How far apart two indents (pt) can be and still match: Docs reports whole points
# for what emitter.py writes, so this only absorbs float noise.
_INDENT_TOLERANCE_PT = 0.5


class _ListItemContext:
    """Finds the blocks that sit inside a list item (#1302), the inverse of #1094's
    write side, and sets their `list_depth`.

    emitter.py writes such a block unbulleted, after its item, with both indents at
    the item's text indent (its list level's indentStart) plus 36pt per quote level,
    and Docs keeps the list's numbering going past it. So a non-bullet paragraph that
    follows an item, with indentFirstLine equal to indentStart and indentStart at the
    text indent of that item's level or a shallower one, is a block inside the item
    at that level. Its quote depth counts from that text indent, not the margin. The
    deepest matching level wins, and the block closes the levels deeper than it, as
    on the write side.

    Some blocks can't be placed by indent alone, so they wait until the list either
    goes on or ends. A table has no indent the API reports. A quote in an item can
    sit exactly where a deeper quote at the margin would (a quote in a level-0 item
    is at 72pt, like a margin `> >`). An empty, unindented paragraph waits too, since
    Docs puts one before a table inserted in an item. A waiting block is inside the
    item when the list goes on: an item of a list open at its depth or a sublist
    nested under the last item (of either type, which #1072 gives its own listId),
    or a block that is plainly inside an item, comes before anything that ends the
    list. Otherwise it's outside: a table at the margin, a quote at its margin depth.
    A task list's items don't share a listId (#1280): a plain item, an open one and a
    checked one's stand-in are each in a list of their own kind, and a change of kind
    goes on with the list (`one_task_list`). Only a quote counts as inside then: a table
    between two lists is far more often outside both than in an item. That's for the
    top level: a nested item, in whatever list, goes on with its parent item's.
    So such a block in a list's last item, with nothing in the item after it, reads
    as outside the list.

    Anything else, a paragraph or heading at the margin or an item of a list that
    isn't open, ends the list."""

    def __init__(self, document: dict) -> None:
        self._document = document
        # The listId of the item open at each depth; None for a depth no item opened
        # (a list that starts deeper than level 0).
        self._lists: list[str | None] = []
        self._depth = 0
        # Each waiting block, with its (list_depth, blockquote_depth) when inside an
        # item, or None when it takes the depth of the item that ends the wait.
        self._pending: list[tuple[Table | Paragraph | Heading | NamedBlock, tuple | None]] = []

    def item(self, bullet: dict) -> None:
        list_id = bullet.get("listId")
        depth = bullet.get("nestingLevel", 0)
        continues = bool(self._lists) and (
            depth >= len(self._lists)
            or (self._lists[depth] == list_id and list_id != _CHECKED_LIST_ID)
        )
        # A nested item of another list, its parent's item still open: the parent's list
        # goes on, whatever Docs list this one is in (PR #1945 QA round 2).
        in_open_item = any(open_id is not None for open_id in self._lists[:depth])
        if continues or in_open_item:
            self._settle_pending(min(self._depth, depth))
        elif self._lists and one_task_list(
            self._kind(self._lists[depth], depth), self._kind(list_id, depth)
        ):
            self._pending = [(node, match) for node, match in self._pending if match]
            self._settle_pending(depth)
        else:
            self.close()
        del self._lists[depth:]
        self._lists.extend([None] * (depth - len(self._lists)))
        self._lists.append(list_id)
        self._depth = depth

    def _kind(self, list_id: str | None, depth: int) -> ListKind | None:
        if list_id == _CHECKED_LIST_ID:
            return "checked"
        return list_kind({"listId": list_id, "nestingLevel": depth}, self._document)

    def block(self, node: Heading | Paragraph | NamedBlock | Table, para: dict) -> None:
        if not self._lists:
            return
        pstyle = para.get("paragraphStyle", {})
        match = self._in_item(pstyle)
        if match is not None and _is_margin_quote(pstyle):
            self._pending.append((node, match))
            self._depth = match[0]
        elif match is not None:
            self._settle_pending(match[0])
            node.list_depth, node.blockquote_depth = match
            self._depth = match[0]
        elif (
            isinstance(node, Paragraph)
            and not node.runs
            and not node.rule
            and not _has_indent(para)
        ):
            self._pending.append((node, None))
        else:
            self.close()

    def table(self, table: Table) -> None:
        if self._lists:
            self._pending.append((table, None))

    def discard(self, node: DocNode) -> None:
        """Forget a node the caller dropped, so a later settle doesn't place it."""
        self._pending = [(n, match) for n, match in self._pending if n is not node]

    def close(self) -> None:
        """End the open list: whatever was waiting stays outside it, as read."""
        self._lists.clear()
        self._pending.clear()

    def _settle_pending(self, depth: int) -> None:
        """The list goes on at `depth`: every waiting block is inside an item."""
        for node, match in self._pending:
            if match is None:
                node.list_depth = depth
            else:
                node.list_depth, node.blockquote_depth = match
        self._pending.clear()

    def _in_item(self, pstyle: dict) -> tuple[int, int] | None:
        """(list_depth, blockquote_depth) of a block inside an item of the open list,
        or None when the paragraph's indents don't put it in one."""
        start = pstyle.get("indentStart", {}).get("magnitude")
        first_line = pstyle.get("indentFirstLine", {}).get("magnitude")
        if start is None or first_line is None or abs(start - first_line) > _INDENT_TOLERANCE_PT:
            return None
        quoted = bool(pstyle.get("borderLeft"))
        for depth in range(min(self._depth, len(self._lists) - 1), -1, -1):
            bullet = {"listId": self._lists[depth], "nestingLevel": depth}
            text_indent = _list_level_indent_start(bullet, _nesting_level(bullet, self._document))
            quote_depth = _whole_quote_steps(start - text_indent)
            if quote_depth is None:
                continue
            if (quote_depth > 0) if quoted else (quote_depth == 0):
                return depth, quote_depth
        return None


def _whole_quote_steps(indent: float) -> int | None:
    """How many quote steps `indent` (pt) is, or None when it isn't a whole number."""
    steps = indent / _BLOCKQUOTE_INDENT_PT_PER_LEVEL
    whole = round(steps)
    if abs(steps - whole) * _BLOCKQUOTE_INDENT_PT_PER_LEVEL > _INDENT_TOLERANCE_PT:
        return None
    return whole


def _is_margin_quote(pstyle: dict) -> bool:
    """Whether the paragraph also reads as a quote at the margin: bordered, with
    both indents at a whole number of quote steps."""
    start = pstyle.get("indentStart", {}).get("magnitude", 0)
    return bool(pstyle.get("borderLeft")) and bool(_whole_quote_steps(start))


def _has_indent(para: dict) -> bool:
    pstyle = para.get("paragraphStyle", {})
    return any(
        pstyle.get(field, {}).get("magnitude", 0) > 0
        for field in ("indentStart", "indentFirstLine")
    )


# Glyph types whose startNumber 0 Docs treats as 1 (the NestingLevel.startNumber
# reference). A decimal level starting at 0 numbers 0, 1, 2.
_ZERO_START_AS_ONE_GLYPHS = frozenset({"ALPHA", "UPPER_ALPHA", "ROMAN", "UPPER_ROMAN"})


class _ListCounter:
    """Each list item's ordinal in its Docs list, in document order (#1208).

    Docs numbers a list by listId, so a table, quote, code block or paragraph
    between two items doesn't restart it, and ast_to_markdown's old "1." on
    every item read the continuation as a new list. Counts are per listId and
    nesting level, and an item clears the counts of every level deeper than
    its own, since Docs restarts a sublist under each new parent item.

    Only body paragraphs are counted. A table-cell paragraph can share a body
    list's listId (one createParagraphBullets over cell and body paragraphs),
    but Docs' txt and HTML exports both number the body items after the table
    from the list's start, not past the cell items (measured live, PR #1234 QA
    round 1)."""

    def __init__(self) -> None:
        self._counts: dict[str, list[int]] = {}

    def number(self, bullet: dict, level_props: dict | None, ordered: bool) -> int | None:
        """Count this item and return its number, or None if it's unordered."""
        counts = self._counts.setdefault(bullet.get("listId", ""), [])
        depth = bullet.get("nestingLevel", 0)
        del counts[depth + 1 :]
        counts.extend([0] * (depth + 1 - len(counts)))
        counts[depth] += 1
        if not ordered:
            return None
        props = level_props or {}
        start = props.get("startNumber", 1)
        if start == 0 and props.get("glyphType") in _ZERO_START_AS_ONE_GLYPHS:
            start = 1
        return start + counts[depth] - 1


def _paragraph_to_node(
    para: dict,
    document: dict,
    list_counter: _ListCounter | None,
    *,
    read_literal: bool = True,
) -> Heading | Paragraph | BulletItem | NamedBlock:
    """`list_counter` numbers a list item: pass one counter for a whole walk of
    the body in document order, or None to leave `BulletItem.number` unset.
    `read_literal` False keeps an unbulleted paragraph from reading as a stand-in
    for a list item (#1118), for a caller holding only a piece of a paragraph."""
    pstyle = para.get("paragraphStyle", {})
    named_style = pstyle.get("namedStyleType", "NORMAL_TEXT")
    runs = _paragraph_runs(para, document)
    bullet = para.get("bullet")
    level_props = _nesting_level(bullet, document) if bullet else None
    blockquote_depth = _infer_blockquote_depth(
        pstyle, _list_level_indent_start(bullet, level_props) if bullet else 0
    )
    literal = _stand_in_marker(para) if read_literal else None

    if bullet or literal:
        if literal:
            runs = _without_opening_text(runs, literal.length)
        if literal and literal.number is None:
            checked = True
        else:
            checked, runs = _read_task_prefix(runs)
            if checked is None and bullet and is_checklist_level(level_props):
                checked = bool(bullet.get("checked"))
        ordered = literal.number is not None if literal else _is_ordered_level(level_props)
        if literal:
            depth, number = literal.depth, literal.number
            blockquote_depth = literal.quote_depth
        else:
            # With no literal marker, the paragraph is here because it has a bullet.
            depth = bullet.get("nestingLevel", 0)  # pyright: ignore[reportOptionalMemberAccess]
            number = (
                list_counter.number(bullet, level_props, ordered)  # pyright: ignore[reportArgumentType]
                if list_counter
                else None
            )
        return BulletItem(
            runs=runs,
            depth=depth,
            ordered=ordered,
            checked=checked,
            blockquote_depth=blockquote_depth,
            number=number,
            # A bulleted HEADING_N paragraph is an item whose text is a heading
            # ("- # Title"), as html_parser.py writes it (#1094, #1302). Not a task
            # item: GFM reads "- [ ] ## Title" as task text, not a heading, so it
            # would neither render nor take an anchor slug as one.
            heading_level=_HEADING_LEVELS.get(named_style) if checked is None else None,
        )

    if named_style in _HEADING_LEVELS:
        return Heading(
            level=_HEADING_LEVELS[named_style], runs=runs, blockquote_depth=blockquote_depth
        )
    if named_style in ("TITLE", "SUBTITLE"):
        return NamedBlock(style_type=named_style, runs=runs, blockquote_depth=blockquote_depth)
    return Paragraph(
        runs=runs, blockquote_depth=blockquote_depth, rule=_is_rule_paragraph(para, runs)
    )


# The text emitter._literal_item opens a stand-in with. Bounded, since int32 needs no
# more, so reading one stays cheap on any text.
_LITERAL_MARKER = re.compile(rf"(?:(-?[0-9]{{1,10}}|[a-z]{{1,15}})\.|{CHECKED_MARKER})\t")
# listId of a stand-in's level in _ListItemContext: no doc's lists map has it, so a
# block inside it is placed by the indents emitter.py writes.
_LITERAL_LIST_ID = "literal-list-item"
_CHECKED_LIST_ID = "literal-checked-item"  # the same, for a checked item's (#1280)


@dataclass
class _LiteralMarker:
    """The opening of emitter.py's stand-in for a list item: a numbered one (#1118), or
    a checked task item (#1280), whose `number` is None."""

    depth: int
    number: int | None
    quote_depth: int
    length: int  # of the marker and its tab, in characters


def _literal_marker(pstyle: dict, text: str) -> _LiteralMarker | None:
    """What a paragraph's text and style say if it's a stand-in, else None: unbulleted
    (the caller's check), its text at a list level's indentStart, its first line at
    least the list's gap left of that, starting with a number that level writes, or
    CHECKED_MARKER, and a tab. A marker too wide for the indentStart moves it instead, with the first line
    at the margin (emitter._deferred_indent_request).

    The marker has to be one its level writes, or a hanging paragraph that merely
    opens with `iv.<tab>` at another level isn't an item. A quoted stand-in's indent is
    its list level and quote depth added together, and nothing in the Doc separates
    them: neither the marker (a roman numeral is letters too) nor the open list (the
    stand-in can have a quote its list doesn't). So a quoted one reads only at level 0,
    with a digit marker, and a nested one stays a paragraph (known-limitations.md).
    Never try to recover its level: each attempt moved the failure (PR #1368). A quoted
    nested checked item is never written as a stand-in, for the same reason."""
    match = _LITERAL_MARKER.match(text)
    start = pstyle.get("indentStart", {}).get("magnitude")
    # Docs leaves a zero indent out of the response.
    first_line = pstyle.get("indentFirstLine", {}).get("magnitude", 0)
    if match is None or start is None:
        return None
    gap = _LIST_INDENT_START_PT - _LIST_INDENT_FIRST_LINE_PT
    if start - first_line < gap - _INDENT_TOLERANCE_PT:
        return None
    steps = _whole_quote_steps(start - _LIST_INDENT_START_PT)
    if steps is None:
        steps = _whole_quote_steps(first_line)
    if steps is None or steps < 0:
        return None
    # Docs keeps the key, at width 0, when a border is removed.
    if _border_width(pstyle, "borderLeft") > 0:
        if steps < 1:
            return None
        depth = 0
    else:
        depth = steps
    if depth > _MAX_LIST_NESTING_LEVEL:
        return None
    if match.group(1) is None:
        return _LiteralMarker(depth, None, steps - depth, match.end())
    number = _literal_number(match.group(1), depth)
    if number is None:
        return None
    return _LiteralMarker(depth, number, steps - depth, match.end())


def _stand_in_marker(para: dict) -> _LiteralMarker | None:
    """The marker of a paragraph that is a list item's stand-in (#1118, #1280), else
    None. The one place it's looked for, so the reader, create_paragraph_bullets and the
    theme code agree on which paragraphs are items (PR #1945 QA round 3).

    It's read from the text the paragraph opens with, across runs: a "☑" styled apart
    from its text is a run of its own. An image or chip before that text doesn't matter,
    and one after it ends it, so a marker's characters always touch in the Doc. A number
    counts only when nothing is styled apart or put before it: such a paragraph is as
    likely to be numbered by hand. A bulleted paragraph is never a stand-in, whatever it
    says."""
    if para.get("bullet"):
        return None
    texts: list[str] = []
    after_image = False
    for element in para.get("elements", []):
        if text := element.get("textRun", {}).get("content", ""):
            texts.append(text)
        elif texts and "textRun" not in element:
            break
        elif "inlineObjectElement" in element:
            after_image = True
    marker = _literal_marker(para.get("paragraphStyle", {}), "".join(texts))
    if marker is None or marker.number is None:
        return marker
    return None if after_image or marker.length > len(texts[0]) else marker


def checked_stand_in(para: dict) -> tuple[int, int] | None:
    """(list level, quote depth) of a paragraph that is a checked task item's stand-in
    (#1280), else None."""
    marker = _stand_in_marker(para)
    if marker is None or marker.number is not None:
        return None
    return marker.depth, marker.quote_depth


def literal_marker_length(para: dict) -> int:
    """How much of a paragraph's text is a stand-in's marker, for matching the rest
    (the anchor pass), or 0."""
    marker = _stand_in_marker(para)
    return marker.length if marker else 0


def _without_opening_text(runs: list[Run | Image], length: int) -> list[Run | Image]:
    """`runs` without the first `length` characters of their text, images kept. A run
    left with no text goes."""
    kept: list[Run | Image] = []
    for run in runs:
        if isinstance(run, Run) and length:
            taken = min(length, len(run.text))
            length -= taken
            if taken == len(run.text):
                continue
            run = replace(run, text=run.text[taken:])
        kept.append(run)
    return kept


_ROMAN_VALUES = {literal_list_marker(number, 2)[:-1]: number for number in range(1, 4000)}


def _literal_number(marker: str, depth: int) -> int | None:
    """The number `marker` writes at list level `depth`, or None if that level
    doesn't write it. The inverse of emitter.literal_list_marker."""
    if marker.lstrip("-").isdigit():
        number = int(marker)
    elif depth % 3 == 1:
        number = 0
        for letter in marker:
            number = number * 26 + ord(letter) - ord("a") + 1
    elif depth % 3 == 2:
        number = _ROMAN_VALUES.get(marker)
    else:
        number = None
    if number is None or literal_list_marker(number, depth) != f"{marker}.":
        return None
    return number


def _literal_item_bullet(item: BulletItem) -> dict:
    """A `bullet` for a stand-in, for _ListItemContext (#1118)."""
    list_id = _LITERAL_LIST_ID if item.ordered else _CHECKED_LIST_ID
    return {"listId": list_id, "nestingLevel": item.depth}


def _read_task_prefix(runs: list[Run | Image]) -> tuple[bool | None, list[Run | Image]]:
    """A list item's checkbox state, and its runs without the glyph, which can be styled
    apart from the rest or follow an image. None, and the runs as they are, when it
    isn't a task item."""
    text = ""
    for run in runs:
        if isinstance(run, Run):
            text += run.text
        elif text:
            break
    for prefix, checked in ((CHECKED_PREFIX, True), (UNCHECKED_PREFIX, False)):
        if text.startswith(prefix):
            return checked, _without_opening_text(runs, len(prefix))
    return None, runs


def _is_rule_paragraph(para: dict, runs: list[Run | Image]) -> bool:
    """Whether a paragraph with no text is emitter.py's rule stand-in (#1096): an
    empty paragraph with the rule's borders. A native horizontal line is split out
    before this (_split_at_horizontal_rules)."""
    return not runs and is_rule_style(para.get("paragraphStyle", {}))


def _split_at_horizontal_rules(para: dict) -> list[list[dict] | None]:
    """The paragraph's elements split at each native horizontalRule (#1096), with
    None standing for each rule; a single piece when it has none."""
    pieces: list[list[dict] | None] = []
    current: list[dict] = []
    for pe in para.get("elements", []):
        if "horizontalRule" in pe:
            pieces.extend([current, None])
            current = []
        else:
            current.append(pe)
    pieces.append(current)
    return pieces


def _paragraph_with_rules(
    para: dict,
    pieces: list[list[dict] | None],
    document: dict,
    list_counter: _ListCounter,
    items: _ListItemContext,
) -> list[DocNode]:
    """A paragraph holding native horizontal lines (#1096), as a rule node for each
    line and a node for the text between them, in order. Drive's import puts a line in
    the same paragraph as text before or after it, a list item's included (checked
    live: `[hr, "text after"]`, `["item one", hr]`).

    The text keeps the paragraph's own type: a heading's is a heading, and a list
    item's first text is the item, with a rule or text after it a block inside the
    item (#1302). A list item with only a line is an empty item with the rule in it."""
    bullet = para.get("bullet")
    texts = [
        i
        for i, piece in enumerate(pieces)
        if piece is not None and _paragraph_runs({**para, "elements": piece}, document)
    ]
    item: BulletItem | None = None
    item_at = -1
    if bullet:
        item_at = texts[0] if texts else 0
        node = _paragraph_to_node(
            {**para, "elements": pieces[item_at] or []}, document, list_counter
        )
        assert isinstance(node, BulletItem)
        item = node
    out: list[DocNode] = []
    for i, piece in enumerate(pieces):
        if item is not None and i == item_at:
            items.item(para["bullet"])
            out.append(item)
            continue
        node: Heading | Paragraph | BulletItem | NamedBlock
        if piece is None:
            node = Paragraph(runs=[], rule=True)
        elif i not in texts:
            continue
        elif item is not None:
            node = Paragraph(runs=_paragraph_runs({**para, "elements": piece}, document))
        else:
            node = _paragraph_to_node(
                {**para, "elements": piece}, document, list_counter, read_literal=False
            )
        assert not isinstance(node, BulletItem)
        if item is not None and i > item_at:
            # Inside the item: its depth and quote, not read from the paragraph's
            # indents, which are the item's own.
            node.list_depth = item.depth
            node.blockquote_depth = item.blockquote_depth
        else:
            if isinstance(node, Paragraph) and node.rule:
                node.blockquote_depth = _infer_blockquote_depth(para.get("paragraphStyle", {}))
            items.block(node, para)
        out.append(node)
    return out


def _nesting_level(bullet: dict, document: dict) -> dict | None:
    """The doc's `lists` entry for this list item's own nesting level, or None if
    the doc doesn't define it."""
    levels = (
        document.get("lists", {})
        .get(bullet.get("listId"), {})
        .get("listProperties", {})
        .get("nestingLevels", [])
    )
    level = bullet.get("nestingLevel", 0)
    return levels[level] if level < len(levels) else None


def _is_ordered_level(level_props: dict | None) -> bool:
    """Mirrors style.py's create_paragraph_bullets `infer_preset` — a list's
    nesting-level glyph info is the only signal for ordered vs. unordered,
    since `bullet` itself carries no preset field of its own."""
    return (
        level_props is not None
        and "glyphType" in level_props
        and not is_checklist_level(level_props)
    )


def is_checklist_level(level_props: dict | None) -> bool:
    """Whether a list level draws checkboxes (#1280). The API has no glyph type for
    one and reports GLYPH_TYPE_UNSPECIFIED, for BULLET_CHECKBOX's list and for one from
    Drive's Markdown import alike. Every list from Drive's HTML import, plain or
    numbered, has that type too, but no glyphFormat, which a checklist's level has
    (checked live, PR #1945 QA round 1)."""
    props = level_props or {}
    return props.get("glyphType") == "GLYPH_TYPE_UNSPECIFIED" and "glyphFormat" in props


ListKind = Literal["plain", "open", "checked"]


def list_kind(bullet: dict, document: dict) -> ListKind | None:
    """Which kind of unordered Docs list a listed paragraph is in: plain bullets or a
    native checklist ("open", whatever its boxes show). None for a numbered one, or one
    the doc doesn't define. A checked item's stand-in, which has no bullet, is
    "checked"."""
    props = _nesting_level(bullet, document)
    if is_checklist_level(props):
        return "open"
    return None if props is None or _is_ordered_level(props) else "plain"


def one_task_list(before: ListKind | None, after: ListKind | None) -> bool:
    """Whether two items at the same level, of these kinds, can be neighbours in one
    source list although they share no listId (#1280). Two plain or two native lists
    with different ids really are two lists."""
    if before is None or after is None:
        return False
    return before != after or before == "checked"


def checklist_bullets(document: dict) -> list[dict]:
    """The `bullet` of each native checklist item in a document's body (or one tab's
    documentTab), in order. Not a table cell's: cells hold no list items here, and
    Drive's Markdown export writes none in them either (checked live)."""
    return [
        bullet
        for elem in document.get("body", {}).get("content", [])
        if (bullet := elem.get("paragraph", {}).get("bullet"))
        and is_checklist_level(_nesting_level(bullet, document))
    ]


def _list_level_indent_start(bullet: dict, level_props: dict | None) -> float:
    """indentStart, in points, that a list item's own list level gives it, before any
    blockquote indent emitter.py adds on top (#1056). Read from the doc's `lists`
    map (`level_props`, from `_nesting_level`), falling back to the presets
    emitter.py writes."""
    if level_props is not None and "indentStart" in level_props:
        return level_props["indentStart"].get("magnitude", 0)
    return list_level_indents(bullet.get("nestingLevel", 0))[1]


def _infer_blockquote_depth(pstyle: dict, base_indent: float = 0) -> int:
    """Best-effort inverse of emitter.py's _blockquote_style_request: a
    paragraph carrying both our own borderLeft styling and a nonzero
    indentStart is treated as a blockquote at the depth that indent implies.
    indentStart alone (no borderLeft) is not enough — plenty of ordinary
    paragraphs use indentation for reasons unrelated to a quote.

    base_indent is the indentStart the paragraph would have without the quote:
    a list item's own level indent, 0 otherwise. A bordered list item at or
    below it (written before #1056, when the bullets call overwrote the quote
    indent) still reads as depth 1."""
    if not pstyle.get("borderLeft"):
        return 0
    indent = pstyle.get("indentStart", {}).get("magnitude", 0)
    if indent <= 0:
        return 0
    return max(1, round((indent - base_indent) / _BLOCKQUOTE_INDENT_PT_PER_LEVEL))


def _paragraph_runs(para: dict, document: dict) -> list[Run | Image]:
    items: list[Run | Image] = []
    for pe in para.get("elements", []):
        if "textRun" in pe:
            tr = pe["textRun"]
            content = tr.get("content", "")
            if content == "":
                continue
            ts = tr.get("textStyle", {})
            items.append(_text_run_to_run(content, ts, _link_url(ts, document)))
        elif "inlineObjectElement" in pe:
            ioe = pe["inlineObjectElement"]
            # A linked image carries the link on its element's own textStyle,
            # the same as a text run (#951, confirmed live) — and the character
            # style of the span it sits in, the same fields the write side sets
            # on the image itself (#1475), so an image inside `**bold**` reads
            # back bold instead of exporting as three spans (#1509).
            ts = ioe.get("textStyle", {})
            link_url = _link_url(ts, document)
            image = _resolve_inline_image(ioe.get("inlineObjectId"), document, link_url, ts)
            if image is not None:
                items.append(image)
        # footnoteReference, pageBreak, columnBreak, autoText, richLink, person,
        # equation: no Markdown equivalent, silently skipped. A horizontalRule
        # never gets here: document_to_ast splits it out as a rule node first
        # (_split_at_horizontal_rules, #1096).

    # Every paragraph's content ends with a trailing "\n" (Docs API convention)
    # — strip exactly one from the end of the last Run, dropping it entirely if
    # that empties it (mirrors html_parser.py's own <pre>-close trailing-\n strip).
    if items and isinstance(items[-1], Run) and items[-1].text.endswith("\n"):
        items[-1].text = items[-1].text[:-1]
        if items[-1].text == "":
            items.pop()
    return items


def _link_url(ts: dict, document: dict) -> str | None:
    """The URL for a textStyle's link, or None when there is no link.

    Docs reports a link to a heading or bookmark in this document by ID, with
    no `url` (confirmed live for a heading: `{"headingId": "h.x"}`, #951). It's
    rebuilt as the same-document URL the Docs UI uses, the form
    get_doc_structure's docstring documents for heading links. The newer
    `heading`/`bookmark` objects carry a `tabId`, and a read with
    includeTabsContent reports them (checked live for a heading in a second tab,
    #1203); the deprecated flat fields don't carry one, and come only from a read
    without it, which is the first tab's, so they fall back to `t.0`.

    A stored javascript:, vbscript: or data: target (links.is_script_link) reads as
    no link, so its text renders plain, as Google's HTML export shows it (#1237):
    written out as a Markdown link, any renderer would make it live again."""
    link = ts.get("link")
    if not link:
        return None
    if link.get("url"):
        return None if is_script_link(link["url"]) else link["url"]
    doc_id = document.get("documentId")
    if not doc_id:
        return None
    for kind in ("heading", "bookmark"):
        target = link.get(kind) or {}
        target_id = target.get("id") or link.get(f"{kind}Id")
        if target_id:
            tab = target.get("tabId") or link.get("tabId") or "t.0"
            return f"https://docs.google.com/document/d/{doc_id}/edit?tab={tab}#{kind}={target_id}"
    return None


def _text_run_to_run(text: str, ts: dict, link_url: str | None = None) -> Run:
    fg = ts.get("foregroundColor", {}).get("color", {}).get("rgbColor")
    # A soft break ("\v") is a line break inside the paragraph, whatever
    # wrote it: emitter.py's code-block line breaks (#719) or
    # insert_softbreak_paragraph in prose (#1057). The AST spells a line break
    # inside a run "\n", the same as html_parser.py's <br>.
    text = text.replace("\v", "\n")
    return Run(
        text=text,
        link_url=link_url,
        font_size=ts.get("fontSize", {}).get("magnitude"),
        foreground_color=_rgb_color(fg),
        **_character_style(ts),
    )


def _rgb_color(rgb: dict | None) -> RGBColor | None:
    if not rgb:
        return None
    return RGBColor(red=rgb.get("red", 0.0), green=rgb.get("green", 0.0), blue=rgb.get("blue", 0.0))


def _character_style(ts: dict) -> dict:
    """The character-style fields a Run and an Image read the same way from
    a Docs textStyle (#1583) — the fields the write side styles on an image
    and its fallback text (emitter's _character_text_style) are the ones a
    run carries too. fontSize and foregroundColor stay out: the write side
    never sets them on an image, so they stay the paragraph's (#1099), and
    only _text_run_to_run reads them, for the run."""
    baseline = ts.get("baselineOffset")
    return {
        "bold": ts.get("bold"),
        "italic": ts.get("italic"),
        "underline": ts.get("underline"),
        "strikethrough": ts.get("strikethrough"),
        "baseline_offset": baseline if baseline not in (None, "NONE") else None,
        "small_caps": ts.get("smallCaps"),
        "font_family": ts.get("weightedFontFamily", {}).get("fontFamily"),
        "background_color": _rgb_color(
            ts.get("backgroundColor", {}).get("color", {}).get("rgbColor")
        ),
    }


def _resolve_inline_image(
    object_id: str | None,
    document: dict,
    link_url: str | None = None,
    text_style: dict | None = None,
) -> Image | None:
    if not object_id:
        return None
    obj = document.get("inlineObjects", {}).get(object_id)
    if not obj:
        return None
    embedded = obj.get("inlineObjectProperties", {}).get("embeddedObject", {})
    uri = embedded.get("imageProperties", {}).get("contentUri")
    if not uri:
        return None
    size = embedded.get("size", {})
    # The image's own character style (#1509): the same fields the write side
    # styles on the image and its fallback text (emitter._character_text_style),
    # read the way _text_run_to_run reads a run's. fontSize and
    # foregroundColor stay out — the write side never sets them on an image, so
    # they stay the paragraph's (#1099).
    ts = text_style or {}
    return Image(
        src=uri,
        alt=embedded.get("title") or embedded.get("description") or None,
        width=size.get("width", {}).get("magnitude"),
        height=size.get("height", {}).get("magnitude"),
        link_url=link_url,
        **_character_style(ts),
    )


# The paragraph alignments a cell can read back as (#1337). Any other value
# (ALIGNMENT_UNSPECIFIED) reads as unset. START counts only in a table where it
# isn't Docs' default (`_start_is_default`, #1503).
_READ_CELL_ALIGNMENTS = frozenset({"START", "CENTER", "END", "JUSTIFIED"})


def _start_is_default(table: dict) -> bool:
    """Whether START in this table's cells is Docs' default rather than an
    alignment someone set (#1503). `insertTable`, and Drive's `.md` import,
    store START on every paragraph of every cell they create, so a GFM `:--`
    column and an unaligned one are the same there, and reading START as a
    vote exported every unaligned column as `:--`. A table where some cell
    paragraph carries no `alignment` field (a Drive `.docx` import, which
    leaves an unaligned cell's field out) shows its unaligned cells that way,
    so a START in it is a real left alignment. Only the cells' own paragraphs
    count; a nested table decides for itself when it is read."""
    for row in table.get("tableRows", []):
        for cell in row.get("tableCells", []):
            for elem in cell.get("content", []):
                if "paragraph" in elem and "alignment" not in elem["paragraph"].get(
                    "paragraphStyle", {}
                ):
                    return False
    return True


def _cell_alignment(content: list[dict], start_is_default: bool) -> str | None:
    """A table cell's horizontal alignment (#1337) — the read-side mirror of
    the write side, which styles every paragraph of an aligned cell at once:
    START, CENTER, END or JUSTIFIED when every paragraph in the cell carries
    one and the same such alignment, else None. A cell whose paragraphs
    disagree, that leaves the alignment unset, or whose START is the table's
    default (`start_is_default`, #1503) exports as None so its column renders
    an unaligned `---` delimiter instead of a false one."""
    alignments = {
        elem["paragraph"].get("paragraphStyle", {}).get("alignment")
        for elem in content
        if "paragraph" in elem
    }
    if len(alignments) == 1:
        (alignment,) = alignments
        if alignment in _READ_CELL_ALIGNMENTS and not (alignment == "START" and start_is_default):
            return alignment
    return None


def _ends_a_quoted_table(nodes: list[DocNode]) -> bool:
    """Whether the empty paragraph ending `nodes` is the unquoted gap after a quoted
    table: between two quoted tables in separate quotes, it's what keeps them apart (a
    gap between two in one quote carries their bar instead)."""
    gap = nodes[-1]
    return (
        len(nodes) >= 2
        and isinstance(nodes[-2], Table)
        and nodes[-2].blockquote_depth > 0
        and gap.blockquote_depth == 0
    )


def _is_empty_paragraph(node: DocNode) -> bool:
    """An empty paragraph that isn't a rule. Right before a quote-bar wrapper it's the
    newline insertTable put there, whatever quote it reads in: between two wrappers in
    one quote it carries that quote's bar (PR #1359 QA round 1)."""
    return isinstance(node, Paragraph) and not node.runs and not node.rule


def _quote_bar_wrapped(table: dict) -> tuple[dict, float] | None:
    """The table inside emitter.py's quote-bar wrapper (#1122) and the quote indent the
    wrapper records, or None when `table` isn't one. A wrapper is a 1x1 table whose cell
    has a left border and no other, and holds one table among empty paragraphs, the
    first of them indented to the quote (`_build_quote_bar_requests`). A user's own 1x1
    table around another one has every border, so it reads as a nested table, as before.
    """
    rows = table.get("tableRows", [])
    if len(rows) != 1:
        return None
    cells = rows[0].get("tableCells", [])
    if len(cells) != 1:
        return None
    style = cells[0].get("tableCellStyle", {})

    def width(side: str) -> float:
        return style.get(side, {}).get("width", {}).get("magnitude", 0)

    if width("borderLeft") <= 0 or any(
        width(side) > 0 for side in ("borderTop", "borderRight", "borderBottom")
    ):
        return None
    content = cells[0].get("content", [])
    nested = [elem["table"] for elem in content if "table" in elem]
    paragraphs = [elem["paragraph"] for elem in content if "paragraph" in elem]
    if len(nested) != 1 or len(nested) + len(paragraphs) != len(content):
        return None
    if "paragraph" not in content[0]:
        # The recorded indent is on the paragraph before the table.
        return None
    if any(
        "".join(el.get("textRun", {}).get("content", "") for el in p.get("elements", [])) != "\n"
        for p in paragraphs
    ):
        return None
    indent = paragraphs[0].get("paragraphStyle", {}).get("indentStart", {}).get("magnitude", 0)
    if indent <= 0:
        return None
    return nested[0], indent


def _table_elem_to_ast(table: dict, document: dict) -> Table:
    """A merged cell (colspan/rowspan > 1) does NOT remove the physical
    tableCells[] entries it covers — Google's Docs API leaves an empty,
    ordinary-looking (columnSpan=1, rowSpan=1) phantom cell at every absorbed
    position, both for a colspan's own row and for every later row a rowspan
    reaches into (confirmed live: a colspan=2 cell's row has 2 physical
    entries, not 1; a rowspan=2 cell's second row has a leading empty phantom
    entry before the row's real content). There's no field marking a cell as
    "this is a phantom" — the only way to tell is to track, while walking
    cells left-to-right/top-to-bottom, which (row, col) positions an earlier
    real cell's own colspan/rowspan already claims, exactly mirroring
    emitter.py's write-side phantom-set logic (`_build_phantom_set`) but
    computed forward from the live doc instead of backward from a known AST.
    Originally missed entirely (#591 QA round 1) — treating every physical
    cell as real corrupted colspan tables with extra blank columns and
    silently dropped a rowspan'd row's own trailing real cells.
    """
    doc_rows = table.get("tableRows", [])
    start_is_default = _start_is_default(table)
    covered: set[tuple[int, int]] = set()
    rows: list[Row] = []
    for r, doc_row in enumerate(doc_rows):
        physical_cells = sorted(doc_row.get("tableCells", []), key=lambda c: c.get("startIndex", 0))
        cells: list[Cell] = []
        col = 0
        for doc_cell in physical_cells:
            if (r, col) in covered:
                # Phantom entry (this row's own colspan carry-over, or a
                # rowspan reaching down from an earlier row) — consumed, not
                # added to the AST.
                col += 1
                continue
            style = doc_cell.get("tableCellStyle", {})
            colspan = style.get("columnSpan", 1)
            rowspan = style.get("rowSpan", 1)
            cells.append(
                Cell(
                    children=_cell_content_to_children(doc_cell.get("content", []), document),
                    colspan=colspan,
                    rowspan=rowspan,
                    alignment=_cell_alignment(doc_cell.get("content", []), start_is_default),
                )
            )
            for dr in range(rowspan):
                for dc in range(colspan):
                    if dr == 0 and dc == 0:
                        continue
                    covered.add((r + dr, col + dc))
            col += 1
        rows.append(Row(cells=cells))

    col_widths = [
        cp.get("width", {}).get("magnitude")
        for cp in table.get("tableStyle", {}).get("tableColumnProperties", [])
    ]
    return Table(rows=rows, col_widths=col_widths)


def _cell_content_to_children(content: list[dict], document: dict) -> list[Run | Image | Table]:
    """Flatten a table cell's content into the flat Run|Image|Table children
    list our AST expects (Cell.children has no per-paragraph structure — see
    ast.py). Multiple paragraphs within one cell are joined with a "\\n",
    matching the only way html_parser.py's write side ever gets a line break
    inside a cell (an explicit <br>).

    A paragraph with no runs at all (a deliberate blank-line spacer — the
    same shape `test_paragraph_that_is_only_a_newline_becomes_empty_runs`
    covers at the top level) used to be `continue`d past entirely, silently
    merging it into whichever paragraphs sit on either side (#594) — unlike
    html_parser.py's write-side handling of whitespace-only paragraphs. Fixed
    by treating an empty-runs paragraph the same as any other for the
    seen_content/joiner bookkeeping below: it contributes no text of its own,
    but still counts as content once seen, so the next real paragraph gets
    its own separate "\\n" joiner on top of the blank paragraph's — two
    newlines between two lines of real text, preserving the spacer instead of
    collapsing it away."""
    children: list[Run | Image | Table] = []
    seen_content = False
    for elem in content:
        if "paragraph" in elem:
            runs = _paragraph_runs(elem["paragraph"], document)
            if seen_content:
                if runs and isinstance(runs[0], Run):
                    runs[0].text = "\n" + runs[0].text
                else:
                    children.append(Run(text="\n"))
            children.extend(runs)
            seen_content = True
        elif "table" in elem:
            children.append(_table_elem_to_ast(elem["table"], document))
            seen_content = True
    return children
