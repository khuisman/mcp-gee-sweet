r"""This project's own AST (docs/ast.py) -> GitHub-flavored Markdown text.

The read-side inverse of markdown-support.md's MD -> HTML -> AST -> Docs pipeline,
run backwards from an AST built by doc_to_ast.py's Docs API walker. See that file's
mapping table for the per-construct correspondence this mirrors.

Known, deliberate gaps (documented rather than silently dropped):
  - A table nested inside another table's cell has no Markdown table syntax to
    express it (the write side has the identical limitation in reverse — see
    markdown-support.md's "What this does NOT do") — rendered as a placeholder
    note in that cell instead of being ast_to_markdown-ed inline.
  - Markdown pipe tables have no merged-cell concept: a colspan>1 cell's text
    goes in the first spanned column, the rest render blank; a rowspan phantom
    renders as a blank cell in every row it covers. This is the closest GFM
    tables can represent a merge, not a lossless round-trip.
  - The first row of every table is always rendered as the header row (GFM
    pipe-table syntax requires exactly one header + separator row; Docs has no
    per-row "is this the header" signal to read back).

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

A paragraph is a fenced code block only when *every* run is code-styled (Courier New),
so a paragraph holding only one inline code span renders as a block (documented in
`docs/known-limitations.md`). Exception (#951): a fence can't hold a link, so a code
paragraph with a linked run renders as linked inline code spans instead. A linked run
that is only line breaks doesn't count, and neither does a linked image. An image
renders through `_render_image`, which keeps its link — except inside an emphasis span
that a run joins, where `_render_span` renders the images bare (`_image_body`) under the
span's own link — and one inside a code paragraph renders outside the fence
(`_render_code_block`).

Empty-runs paragraphs in table cells are kept as spacers, and `_render_cell` converts
`"\n"` to `<br>` *before* stripping. Emphasis markers go inside surrounding whitespace
(CommonMark flanking; the edge trim reads CommonMark's whitespace set, not
`str.isspace()`, so a run edge holding a character no parser reads as whitespace —
`\x85`, `\x1c`-`\x1f`, U+2028/U+2029 — stays inside the markers, #1698). Two adjacent
quoted blocks are one Docs quote (one bar; separate quotes have the emitter's unquoted
separator between them), so `_OpenItems.separator` makes the blank line between two
nodes carry the quote levels both write at the margin (a block in a quoted list's item
writes its item's), or the export reads as two quotes. An empty list item and its first
block are joined by a newline, not a blank line: CommonMark ends an item that starts
with a blank line (`_starts_empty_item`). An empty item that opens a sublist, right
under its parent's text, is written with `_EMPTY_ITEM_TEXT` (an HTML comment) as its
text (`_item_text`): an item with no content can't interrupt a paragraph, so a bare `  -
` read as a setext underline (#1323). An empty task item gets it too, since GFM reads `[
]` as a checkbox only with text after it. An empty item that isn't a task item, whose
first block inside it is a paragraph (an empty one too), heading or title no deeper in
quotes than the item, gets `_EMPTY_ITEM_PARAGRAPH` (`<p></p>`) instead
(`_first_block_reads_as_item_text`, #1658): `- ` over `  p` is `- p` in CommonMark, and
`html_parser` takes an item's first paragraph as its text, so after an empty one the
block stays a block. An item written with either has content, so its first block or
nested item takes a blank line, not the empty-item newline (in a tight item,
`html_parser` trims the line break before a nested list along with the space after `[
]`).

Two blocks in one item that share a quote get a separator carrying it
(`_OpenItems._inner_quote`).

Every exported ordered item renders with its own number (#1370). Any item that would
have to interrupt a paragraph at its own column (its parent's text, or an item written
as a paragraph) goes under an `_EMPTY_ITEM_TEXT` line when it's empty or numbered past
1, since CommonMark lets only an item with text, and numbered only from 1, interrupt a
paragraph, and a blank line would make the parent list loose. An item whose number
doesn't come next in the Markdown list open at its column starts a new list with the
other delimiter (`.`/`)`, `_list_marker`), since two lists with one delimiter merge.
`_OpenItems._ordered` records each open ordered list's delimiter and next number by the
column its items start at, never by AST depth: an item at a skipped depth is written at
its parent's column, in the list there (PR #1661 QA round 1). An ordered task item keeps
its number (`3. [x] a`), and one whose number no marker holds (negative, or 10+ digits)
is written as a paragraph opening with it, inside its parent item (`_as_written`). Right
after a list in that item it follows a comment line, not a blank line, so the list stays
tight; right after its parent's text or another such paragraph it takes a blank line,
since a tight item shows two paragraphs as one line.

`ast_to_markdown._OpenItems` indents such a block to its item's content column (its
indent and `_list_marker`'s width), never a fixed width, and a nested item to the
content column of the open item above it when their quote depths match, else at the
margin, closing the lists above it (`_nesting_column`, #1128), with the item's quote
levels outside the indent whatever depth the block reads with. A task item's `[ ] ` is
its text, not its marker, so its content column is its marker's width (2 for `- `). A
bulleted `HEADING_N` paragraph that isn't a checkbox item is a `BulletItem` with
`heading_level`, rendered `- # Title`; every other item's text goes through
`_escape_leading_block_marker`.

The read side is three modules, doc_to_ast.py, ast_to_markdown.py and
markdown_export.py, and each one's docstring holds the rules for its own part.

History: docs/design/module-history.md#toolsdocsdoc_to_astpy--docsast_to_markdownpy--docsmarkdown_exportpy
"""

from __future__ import annotations

import re
import string
import unicodedata
from dataclasses import replace

from .ast import BulletItem, Cell, DocNode, Heading, Image, NamedBlock, Paragraph, Run, Table
from .emitter import _build_phantom_set

# Characters in plain text that Markdown would otherwise read as syntax. "~" is
# GFM strikethrough. "<" only when it could open an HTML tag or autolink, and
# "&" only when it starts an entity reference, so ordinary prose ("a < b",
# "AT&T") stays readable. Exported text must not be mistaken for the <br> and
# <code> HTML the exporter writes itself (#938).
_LT_OPENS_SYNTAX = r"[A-Za-z/!?]"
_AMP_OPENS_SYNTAX = r"#[0-9]{1,7};|#[xX][0-9a-fA-F]{1,6};|[A-Za-z][A-Za-z0-9]*;"
_MD_ESCAPE = re.compile(
    r"[\\`*_\[\]~]"
    rf"|<(?={_LT_OPENS_SYNTAX})"
    rf"|&(?={_AMP_OPENS_SYNTAX})"
)
# Characters that are syntax only when certain text follows them, and that
# text. Each run is escaped on its own, so when the following text comes from
# the next part, _join_inline has to make the call (#969). "!" is left
# unescaped in plain text and is syntax only right before a "[" (an image).
_BOUNDARY_SYNTAX = {
    "!": re.compile(r"\["),
    "<": re.compile(_LT_OPENS_SYNTAX),
    "&": re.compile(_AMP_OPENS_SYNTAX),
}
_BACKTICK_RUN = re.compile(r"`+")

# A paragraph whose rendered text starts with one of these (unescaped) would be
# misread by any CommonMark parser as a different block type entirely — an ATX
# heading, a bullet item, or an ordered-list item — rather than the plain
# paragraph text it actually is (#591 QA round 1, live-confirmed for
# "1. Not actually a list item" and "# Not a heading either"). Applied to a
# plain Paragraph, to a list item's text (which starts the item's first
# block, so "- # a" is a heading inside the item, #1302), and to every
# comment line that can start a block — a reply's first line can't, after
# "**author**: " on its own line (#984, #1644). Heading/NamedBlock
# text follows its own "#" prefix, where it's never re-parsed as a new block.
# The blockquote marker stays out of this regex and keeps its own check,
# _LEADING_BLOCKQUOTE_MARKER below, because it is the one marker CommonMark
# reads with no whitespace after it (#1627, #1634) — folding it in as
# ^(?:>|(#{1,6}|[*+-])(?=[ \t]|$)) would work too; kept apart, each marker
# keeps the check that reads it.
_LEADING_SIMPLE_MARKER = re.compile(r"^(#{1,6}|[*+-])(?=[ \t]|$)")
_LEADING_ORDERED_MARKER = re.compile(r"^(\d{1,9})([.)])(?=[ \t]|$)")
# A line of only "-" (spaces allowed) is a thematic break, or a setext
# underline under a preceding line, and so is a line of only "=". "*" and "_"
# rules can't occur: _escape has already escaped both (#993).
_LEADING_RULE_LINE = re.compile(r"^(?:=+[ \t]*|-[- \t]*)$")
# CommonMark's blockquote marker is the one simple marker that needs no
# whitespace after it: ">word" opens a quote where "#word" and "-word" stay
# paragraphs. So ">" gets its own check, which never looks past the marker.
_LEADING_BLOCKQUOTE_MARKER = re.compile(r"^>")

# A thematic break (#1096). Every block is separated by a blank line, so "---"
# never sits under a paragraph line, where it would be a setext underline. As the
# document's first line it would open YAML front matter, which the Markdown import
# drops (D3, #1173) when what follows reads as a mapping, so there it's "***".
_RULE = "---"
_FIRST_LINE_RULE = "***"

# The text of an empty item that opens a sublist (#1323). Its line follows the
# parent item's text, and CommonMark lets an item interrupt a paragraph only when
# it has content: "- a\n  - " reads the bare "-" as a setext underline (a heading),
# and "1. a\n   1. " as more of the parent's text. An HTML comment is content that
# shows nothing, and html_parser ignores it, so the item reads back empty. An empty
# task item gets it too, anywhere: GFM reads "[ ]" as a checkbox only with text
# after it, and "- [ ] " came back as a plain item with the text "[ ]". On a line of
# its own it also lets a sublist that starts past 1 follow its parent's text (#1370,
# `_OpenItems._render`).
_EMPTY_ITEM_TEXT = "<!-- -->"

# The text of an empty item whose first block is a paragraph or heading (#1658).
# CommonMark reads "- " over "  p" as it reads "- p", an item with the text "p", and a
# comment there doesn't help, since a browser shows that the same way. An empty
# paragraph does: html_parser takes an item's first paragraph as its text and a block
# after it as a block inside the item. A browser draws nothing for an empty <p>.
_EMPTY_ITEM_PARAGRAPH = "<p></p>"

# The largest number a CommonMark ordered-list marker can hold: it has 1 to 9
# digits, and no sign (#1370).
_MAX_LIST_NUMBER = 999_999_999

_NESTED_TABLE_PLACEHOLDER = (
    "*(nested table omitted — Markdown tables can't contain a table; "
    "use get_doc_structure for full fidelity)*"
)


def ast_to_markdown(nodes: list[DocNode], comments: list[dict] | None = None) -> str:
    """Serialize a list of DocNode into a single Markdown document string."""
    parts: list[str] = []
    prev_node: DocNode | None = None
    open_items = _OpenItems()
    written_nodes = [_as_written(node) for node in nodes]
    for i, node in enumerate(written_nodes):
        next_node = written_nodes[i + 1] if i + 1 < len(written_nodes) else None
        rendered = open_items.render(
            node, prev_node, from_item=node is not nodes[i], next_node=next_node
        )
        if prev_node is None and rendered == _RULE:
            rendered = _FIRST_LINE_RULE
        if prev_node is not None:
            parts.append(open_items.separator)
        parts.append(rendered)
        prev_node = node

    markdown = "".join(parts)
    if not markdown.endswith("\n"):
        markdown += "\n"

    if comments:
        markdown += "\n---\n\n## Comments\n\n"
        markdown += "\n".join(_render_comment(c) for c in comments)

    return markdown


class _OpenItems:
    """Renders each node, writing a block inside a list item (its `list_depth`,
    #1302) under that item instead of at the margin, and picks the separator before it.

    CommonMark keeps a block in an item when it's indented to the item's content
    column, the width of the item's own indent and marker. So every list item
    records that column for its depth, and a block with a `list_depth` is indented
    by the column of the last item at that depth. The block ends the deeper items.
    A node with no `list_depth` ends them all.

    A quoted item's quote markers come before its indent ("> - a"). A block inside
    it is inside that quote too, whatever depth it reads with (an unquoted table
    reads none), so the item's quote levels go outside the block's indent and only
    its own extra levels inside ("> - a" then ">   > b"). Two blocks in one item
    whose own levels overlap share that quote, so the blank line between them
    carries it (#1122).

    After `render`, `separator` is what goes between the node and the one before it:
    a newline between two items at the same quote depth, so a list stays tight (items at
    different depths are different lists, "- b" then "> - qa"); a newline between an
    item written as a bare marker and its first block, since CommonMark ends an item
    that starts with a blank line there (PR #1326 QA round 1; an empty item written with
    stand-in text, `_item_text`, doesn't start blank); otherwise a blank line carrying the quote
    levels both nodes write at the margin, so it doesn't end a quote they share. Two
    adjacent quoted blocks in Docs are one quote: Docs draws their left borders as one
    bar, and emitter.py puts an unquoted separator paragraph between two separate
    quotes (#1098), which reads back as a node of its own with no quote."""

    def __init__(self) -> None:
        # Per open item depth: (content column, blockquote_depth).
        self._items: list[tuple[int, int]] = []
        # The ordered lists Markdown holds open, by the column their items start at,
        # as (delimiter, the number the next item renders as) (#1370). Keyed by
        # column, not AST depth: a skipped depth's item is written at its parent's
        # column, in the list there. One quote holds them all, since an item whose
        # quote differs is written at the margin, ending every list.
        self._ordered: dict[int, tuple[str, int]] = {}
        self._ordered_quote = 0
        # The column of the paragraph the last node left open, whose text a line at
        # that column would continue unless it can interrupt a paragraph. None when
        # the last node left none open, or one a blank line follows.
        self._paragraph_column: int | None = None
        # Whether the last node was an item written as a paragraph inside an item
        # (`_as_written`), and whether this node follows the one before it with a
        # newline instead of a blank line.
        self._wrote_item_paragraph = False
        self._joins_previous = False
        # Quote levels the last node wrote at the margin, before any indent.
        self._margin_quote = 0
        # For a block inside an item: (list_depth, content column, the quote levels it
        # writes inside the item's indent). None for anything else.
        self._inner_quote: tuple[int, int, int] | None = None
        # Whether the last node was an item written with `_EMPTY_ITEM_TEXT` or
        # `_EMPTY_ITEM_PARAGRAPH`.
        self._wrote_empty_item_text = False
        self.separator = "\n\n"

    def render(
        self,
        node: DocNode,
        prev_node: DocNode | None,
        from_item: bool = False,
        next_node: DocNode | None = None,
    ) -> str:
        """`from_item` says `node` is an item `_as_written` wrote as a block."""
        prev_quote = self._margin_quote
        prev_inner = self._inner_quote
        # An empty item written with stand-in text has content, so it doesn't start blank:
        # its first block takes the usual blank line. A newline there made a paragraph
        # right after the comment the item's text with the line breaks around the
        # comment kept, which the import wrote as extra paragraphs (PR #1656 QA round 1).
        # A nested item takes one too: in a tight item, html_parser trims the line break
        # before a nested list together with the space after "[ ]", and "[ ]" alone
        # isn't a checkbox, so an empty task item lost its box (PR #1656 QA round 2).
        prev_has_text = self._wrote_empty_item_text
        prev_item_paragraph = self._wrote_item_paragraph
        rendered = self._render(node, prev_node, from_item, next_node)
        # An item after an item written as a paragraph in an item stays in that
        # item's list, so it takes a newline too, keeping the list tight.
        same_list = (
            isinstance(node, BulletItem)
            and prev_node is not None
            and node.blockquote_depth == prev_node.blockquote_depth
            and (
                prev_item_paragraph
                or (
                    isinstance(prev_node, BulletItem)
                    and not (prev_has_text and _opens_sublist(node, prev_node))
                )
            )
        )
        shared = min(prev_quote, self._margin_quote)
        if (
            same_list
            or self._joins_previous
            or (not prev_has_text and _starts_empty_item(prev_node, node))
        ):
            self.separator = "\n"
        elif (
            prev_inner is not None
            and self._inner_quote is not None
            and prev_inner[:2] == self._inner_quote[:2]
            and min(prev_inner[2], self._inner_quote[2])
        ):
            # Two blocks in one item that share a quote inside its indent: the blank
            # line between them carries that quote too, or it would end it (#1122).
            column = self._inner_quote[1]
            inner = min(prev_inner[2], self._inner_quote[2])
            self.separator = f"\n{_blockquote(' ' * column + '>' * inner, shared)}\n"
        else:
            self.separator = f"\n{'>' * shared}\n" if shared else "\n\n"
        return rendered

    def _nesting_column(self, depth: int, quote: int) -> int:
        """The column an item at `depth` starts at: the content column of the open
        item above it (#1128), when Markdown can hold it inside that item.

        It can't when their quote depths differ: the item's quote markers go at the
        margin, outside any indent, so a quoted child of an unquoted item, or the
        reverse, would sit 4+ columns past its quote's margin, an indented code
        block. A skipped depth has no column of its own either, and a step past the
        item above would put the child 4+ columns past it, lazy text of that item.
        So the item nests in the deepest open item when the quotes match, and
        otherwise starts at the margin. That ends every list above it in Markdown,
        so those depths close (column 0, no quote): a block that names one is
        written at the margin, where it then is."""
        if not self._items or depth == 0:
            return 0
        column, above_quote = self._items[-1]
        if above_quote == quote:
            return column
        self._items[:] = [(0, 0)] * len(self._items)
        return 0

    def _close_lists(self, column: int) -> None:
        """End the ordered lists whose items start at `column` or further right."""
        for key in [key for key in self._ordered if key >= column]:
            del self._ordered[key]

    def _render(
        self,
        node: DocNode,
        prev_node: DocNode | None,
        from_item: bool,
        next_node: DocNode | None,
    ) -> str:
        self._wrote_empty_item_text = False
        self._wrote_item_paragraph = False
        self._joins_previous = False
        paragraph_column = self._paragraph_column
        self._paragraph_column = None
        if isinstance(node, BulletItem):
            opens_sublist = _opens_sublist(node, prev_node)
            quote = node.blockquote_depth
            del self._items[node.depth :]
            indent = self._nesting_column(node.depth, quote)
            # A depth with no item of its own (a skipped level, or a fragment whose
            # parent wasn't exported) sits at the column this item nests under, so a
            # block that names it lands inside the same item, or at the margin.
            self._items.extend([(indent, quote)] * (node.depth - len(self._items)))
            if quote != self._ordered_quote:
                self._ordered.clear()
                self._ordered_quote = quote
            # The lists nested deeper than this item end at it.
            self._close_lists(indent + 1)
            marker, ordered_list = _list_marker(node, self._ordered.get(indent))
            if ordered_list is None:
                self._ordered.pop(indent, None)
            else:
                self._ordered[indent] = ordered_list
            prefix = " " * indent + marker
            self._items.append((len(prefix), quote))
            self._margin_quote = quote
            self._inner_quote = None
            text = _item_text(node, opens_sublist, next_node)
            self._wrote_empty_item_text = text in (_EMPTY_ITEM_TEXT, _EMPTY_ITEM_PARAGRAPH)
            if text and not self._wrote_empty_item_text and not node.heading_level:
                self._paragraph_column = len(prefix)
            lead = ""
            if paragraph_column == indent and (
                not text or (node.ordered and node.number not in (None, 1))
            ):
                # The line before is a paragraph's, at this item's column: its parent's
                # text, or an item written as a paragraph. CommonMark lets an item
                # interrupt a paragraph only when it has text and, numbered, starts at 1,
                # so "- a\n  3. c" read "3. c" as more of the parent's text. An HTML
                # comment line can interrupt one and shows nothing, so the item after it
                # keeps its number and the list stays tight (#1370). A blank line would
                # keep the number too, but make the parent list loose (PR #1234).
                lead = " " * indent + _EMPTY_ITEM_TEXT + "\n"
            return _render_block(node, item_prefix=lead + prefix, item_text=text)
        list_depth = node.list_depth
        if list_depth is None or list_depth >= len(self._items):
            self._items.clear()
            self._ordered.clear()
            self._margin_quote = node.blockquote_depth
            self._inner_quote = None
            if isinstance(node, Table):
                # A quoted table (#1122) gets its quote markers like any block.
                body = _render_table(node)
                return _blockquote(body, node.blockquote_depth) if node.blockquote_depth else body
            return _render_block(node)
        del self._items[list_depth + 1 :]
        column, item_quote = self._items[list_depth]
        # The lists in this item end at a block in it.
        self._close_lists(column)
        # A block inside a quoted list's item is inside that list's quote too. Its
        # own depth can read lower: an unquoted table has no indent in the API, and
        # Docs puts an unindented empty paragraph before a table in an item.
        quote = max(node.blockquote_depth, item_quote)
        outer = item_quote
        self._margin_quote = outer
        self._inner_quote = (list_depth, column, quote - outer)
        if isinstance(node, Table):
            body = _render_table(node)
            if quote > outer:
                body = _blockquote(body, quote - outer)
        else:
            lead = ""
            if from_item:
                self._wrote_item_paragraph = True
                if isinstance(node, Paragraph):
                    self._paragraph_column = column
                # An item written as a paragraph, right after a list in its parent item,
                # follows it with a comment line, which ends the list and can't be read as
                # more of its last item's text, instead of a blank line, which would make
                # the parent's list loose (PR #1661 QA round 1). Right after its parent's
                # text or another such paragraph it takes the blank line: a tight item
                # draws no break between two paragraphs, so they'd show as one line.
                self._joins_previous = (
                    isinstance(prev_node, BulletItem)
                    and prev_node.depth > list_depth
                    and prev_node.blockquote_depth == node.blockquote_depth
                    and quote == outer
                )
                if self._joins_previous:
                    lead = _EMPTY_ITEM_TEXT + "\n"
            body = lead + _render_block(node, blockquote_depth=quote - outer)
        body = _indent_lines(body, column)
        return _blockquote(body, outer) if outer else body


def _starts_empty_item(prev_node: DocNode | None, node: DocNode) -> bool:
    """Whether `node` is the first block inside `prev_node`, a list item with no text
    (spaces alone count as none, as in `_item_text`). CommonMark lets an item start with at most one blank line, its marker's own, so
    "-", a blank line, then "  ---" is an empty item ended by a rule at the margin."""
    return (
        isinstance(prev_node, BulletItem)
        and not isinstance(node, BulletItem)
        and not _plain_item_text(prev_node)
        and prev_node.checked is None
        and prev_node.heading_level is None
        and node.list_depth == prev_node.depth
    )


def _indent_lines(body: str, column: int) -> str:
    # Blank lines stay empty: CommonMark keeps them in the item either way.
    pad = " " * column
    return "\n".join(f"{pad}{line}" if line else line for line in body.split("\n"))


def _is_code_block(node: Paragraph) -> bool:
    """A Paragraph whose every run is code-styled (font_family='Courier New')
    is the read-back signal for a fenced ```code block``` (#103) — the Docs
    representation has no other marker distinguishing a full code-block
    paragraph from a Paragraph that merely contains one inline `code` span
    among ordinary text, so "every run in this paragraph is code" is the only
    signal available (see markdown-support.md's write-side mapping table).

    A fenced block's content is literal, so it can't carry a link. A paragraph
    with any linked run renders as inline code spans instead, which can (#951).
    Only a link `_render_run` would actually write counts: a linked run that
    is only whitespace and line breaks renders as bare <br>, so giving up the
    fence for it would lose the block and still export no link (PR #976 QA
    round 1). A linked Image doesn't count either: images render outside the
    fence."""
    runs = [r for r in node.runs if isinstance(r, Run)]
    return (
        bool(runs)
        and all(r.font_family == "Courier New" for r in runs)
        and not any(r.link_url and _split_edge_breaks(r.text)[1] for r in runs)
    )


def _render_code_block(node: Paragraph) -> str:
    """Every Run in `node` is code-styled (see `_is_code_block`), but a non-Run
    child (an Image, #594) can still be interleaved among them — Markdown has
    no way to embed an image inside a fenced code block, so a contiguous run
    of code text becomes one fence and each Image renders on its own line
    outside any fence, preserving both the content and its original order
    rather than silently dropping the image the way naively joining only the
    Run text did."""
    segments: list[str] = []
    buffer = ""
    for item in node.runs:
        if isinstance(item, Run):
            buffer += item.text
        else:
            if buffer:
                segments.append(_fenced_code_block(buffer))
                buffer = ""
            segments.append(_render_image(item))
    if buffer:
        segments.append(_fenced_code_block(buffer))
    return "\n\n".join(segments)


def _opens_sublist(node: DocNode, prev_node: DocNode | None) -> bool:
    """Whether `node` is a list item nested under the item just before it, so its
    line follows that item's text with only a newline between them. An item whose
    quote depth differs from that item's can't nest in it (`_OpenItems._nesting_column`),
    and a blank line comes between them."""
    return (
        isinstance(node, BulletItem)
        and isinstance(prev_node, BulletItem)
        and node.depth > prev_node.depth
        and node.blockquote_depth == prev_node.blockquote_depth
    )


def _as_written(node: DocNode) -> DocNode:
    """`node`, or the block it's written as when Markdown can't hold it.

    An ordered item whose number no CommonMark marker holds (a negative one, from
    `<ol reversed>`, or one of 10+ digits; #1370) is a paragraph that opens with
    its number, inside the item it's nested in, or at the margin. Written as an
    item, "-1. c" was the text of the item before it, and "1234567890. x" too."""
    if not (
        isinstance(node, BulletItem)
        and node.ordered
        and node.number is not None
        and not 0 <= node.number <= _MAX_LIST_NUMBER
    ):
        return node
    label = f"{node.number}. {_checkbox(node)}"
    fields = {
        "blockquote_depth": node.blockquote_depth,
        "blockquote_path": node.blockquote_path,
        "list_depth": node.depth - 1 if node.depth else None,
    }
    runs = [Run(text=label), *node.runs]
    if node.heading_level:
        return Heading(level=node.heading_level, runs=runs, **fields)
    return Paragraph(runs=runs, **fields)


def _list_marker(
    node: BulletItem, open_list: tuple[str, int] | None
) -> tuple[str, tuple[str, int] | None]:
    """A list item's marker, before its text, and the ordered list it leaves open as
    (delimiter, the number its next item renders as); None for a bulleted item.
    `open_list` is the ordered list Markdown holds open at the item's column.

    An ordered item writes its number from doc_to_ast, so an item resuming a list
    after an interrupting block starts its Markdown list there (#1208), and an
    unknown one "1.". A Markdown list renders as its first number counting up, so an
    item whose number doesn't come next starts a new list. Two lists in a row with
    one delimiter are one list, so that one switches between "." and ")" (#1370):
    "3. a" over "7. b" rendered 3, 4.

    A sublist's first item writes its own number too: `_OpenItems` puts the line
    that lets it start past 1 under its parent's text.

    A checkbox's "[ ] " isn't part of the marker: CommonMark reads it as the
    item's text (GFM's task list is an extension of that paragraph), so a task
    item's content column is its marker's width, 2 for "- ", and `_render_block`
    writes the box after it. Counting it put a block 4 columns past the column,
    an indented code block, and a child item in the parent's text. An ordered task
    item keeps its number (#1370); "- [x]" lost it and the list's type."""
    if not node.ordered:
        return "- ", None
    number = node.number
    written = 1 if number is None else number
    if open_list is None:
        # The item starts a Markdown list, which renders from its number.
        delimiter, rendered = ".", written
    elif number is None or number == open_list[1]:
        # The item continues the open list, which renders it as the next number.
        delimiter, rendered = open_list[0], open_list[1]
    else:
        delimiter, rendered = (")" if open_list[0] == "." else "."), number
    return f"{written}{delimiter} ", (delimiter, rendered + 1)


def _checkbox(node: BulletItem) -> str:
    if node.checked is None:
        return ""
    return "[x] " if node.checked else "[ ] "


def _render_block(
    node: Heading | Paragraph | BulletItem | NamedBlock,
    blockquote_depth: int | None = None,
    item_prefix: str = "",
    item_text: str = "",
) -> str:
    """`blockquote_depth` overrides the node's own, for a block whose outer quote
    levels its caller writes (see `_OpenItems`). `item_prefix` is a list item's
    indent and marker (`_list_marker`), whose length `_OpenItems` records as the
    column the item's children nest under, after any line `_OpenItems` puts before
    the item. `item_text` is the item's text, from `_item_text`."""
    if isinstance(node, Paragraph) and node.rule:
        body = _RULE
    elif isinstance(node, Paragraph) and _is_code_block(node):
        body = _render_code_block(node)
    elif isinstance(node, Heading):
        body = f"{'#' * node.level} {_render_inline(node.runs)}".rstrip()
    elif isinstance(node, NamedBlock):
        # No Markdown equivalent to Docs' distinct TITLE/SUBTITLE styles — the
        # closest visual match is H1/H2 (see get_doc_as_markdown's docstring).
        level = 1 if node.style_type == "TITLE" else 2
        body = f"{'#' * level} {_render_inline(node.runs)}".rstrip()
    elif isinstance(node, BulletItem):
        body = f"{item_prefix}{_checkbox(node)}{item_text}"
    else:
        body = _escape_leading_block_marker(_render_inline(node.runs))

    depth = node.blockquote_depth if blockquote_depth is None else blockquote_depth
    if depth:
        body = _blockquote(body, depth)
    return body


def _first_block_reads_as_item_text(node: BulletItem, next_node: DocNode | None) -> bool:
    """Whether `next_node` is the first block inside `node`, a list item with no text,
    and would read back as the item's text (#1658): a paragraph, an empty one
    included, or a heading. After an empty paragraph, the blank line it's written as
    would end the item instead. A fenced code block, a rule, a table, or a block in a
    quote of its own isn't an item's text, and neither is anything after a checkbox,
    which is text already."""
    if (
        next_node is None
        or isinstance(next_node, (BulletItem, Table))
        or node.checked is not None
        or next_node.list_depth != node.depth
        or next_node.blockquote_depth > node.blockquote_depth
    ):
        return False
    if not isinstance(next_node, Paragraph):
        return True
    # An image that opens a code paragraph is written before the fence.
    opens_with_fence = _is_code_block(next_node) and isinstance(next_node.runs[0], Run)
    return not (next_node.rule or opens_with_fence)


def _plain_item_text(node: BulletItem) -> str:
    """The text of an item that isn't a heading, empty when it would show nothing."""
    # Text after the marker starts the item's first block, so "# a" or "> a"
    # there would read as a heading or quote inside the item.
    return _escape_leading_block_marker(_render_inline(node.runs))


def _item_text(node: BulletItem, opens_sublist: bool, next_node: DocNode | None) -> str:
    """A list item's text, after its marker and any checkbox. An item with none is
    written as `_EMPTY_ITEM_TEXT` where a bare marker wouldn't read back as an empty
    item: right under its parent's text (`opens_sublist`, #1323), or after a
    checkbox (PR #1656 QA round 1). One whose first block would become its text is
    written as `_EMPTY_ITEM_PARAGRAPH` (#1658). Literal text that looks like either is
    escaped ("\\<"), so it's never mistaken for an empty item."""
    if node.heading_level:
        # An item whose text is a heading (#1302): "- # Title".
        return f"{'#' * node.heading_level} {_render_inline(node.runs)}".rstrip()
    text = _plain_item_text(node)
    if not text and _first_block_reads_as_item_text(node, next_node):
        return _EMPTY_ITEM_PARAGRAPH
    if not text and (opens_sublist or node.checked is not None):
        return _EMPTY_ITEM_TEXT
    return text


def _blockquote(body: str, depth: int) -> str:
    prefix = "> " * depth
    return "\n".join(f"{prefix}{line}" if line else prefix.rstrip() for line in body.split("\n"))


def _escape_leading_block_marker(text: str) -> str:
    """Make one line that starts a block read as paragraph text. Leading
    spaces and tabs are dropped first: CommonMark strips a paragraph's
    leading whitespace anyway, so the rendered text is unchanged, while
    keeping them lets " - a" parse as a list and four spaces or a tab as an
    indented code block (#993)."""
    text = text.lstrip(" \t")
    if _LEADING_RULE_LINE.match(text):
        return "\\" + text
    if _LEADING_BLOCKQUOTE_MARKER.match(text):
        return "\\" + text
    m = _LEADING_SIMPLE_MARKER.match(text)
    if m:
        return "\\" + text
    m = _LEADING_ORDERED_MARKER.match(text)
    if m:
        digits, punct = m.group(1), m.group(2)
        return f"{digits}\\{punct}{text[m.end() :]}"
    return text


def _md_link_dest(url: str) -> str:
    """A bare (non-angle-bracket) CommonMark link destination can't contain
    whitespace or unbalanced parentheses — confirmed live (#591 QA round 1):
    a link to a URL like ".../wiki/Foo_(bar)" broke link-destination parsing
    at the unmatched ")". Wrapping the destination in `<...>` sidesteps the
    bare-destination rules entirely (CommonMark's angle-bracket destination
    form) — the only characters that still need escaping inside are a literal
    "<", ">", or backslash."""
    if not any(c in url for c in "() \t\n"):
        return url
    escaped = url.replace("\\", "\\\\").replace("<", "\\<").replace(">", "\\>")
    return f"<{escaped}>"


def _render_inline(items: list[Run | Image]) -> str:
    parts = _render_inline_parts(_coalesce_plain_runs(_coalesce_code_runs(items)), in_table=False)
    return _join_inline(parts)


def _render_inline_parts(items: list, in_table: bool, cell: bool = False) -> list[str]:
    """Render coalesced inline items to Markdown parts, keeping an emphasis
    span open across an image that shares it (#1509): a Doc whose paragraph is
    bold \"bold", image, bold "image" renders "**bold ![alt](src) image**" —
    one span — instead of "**bold** ![alt](src) **image**", which a round trip
    through the write pipeline then reads back with a plain image. An image
    whose own style no neighbor shares keeps its markers alone. Anything
    outside such a span renders exactly as it did before.

    A group never forms across a line break at an image's boundary, the same
    edge `_coalesce_plain_runs keeps apart for runs, so a break never lands
    inside markers it didn't before. A group whose markers would flank an
    image edge beside a character that is neither whitespace nor punctuation
    — a letter, a digit, an emoji or symbol included (#1583) — or beside a
    neighboring styled run's own emphasis marker never forms either: the
    markers wouldn't read as emphasis there, so the members fall back to the split rendering, the
    image bare. Code runs never join a group: their
    backticks aren't emphasis markers."""
    parts: list[str] = []
    segment_start = 0
    i = 0
    n = len(items)
    while i < n:
        item = items[i]
        if cell and isinstance(item, Table):
            if _needs_break_before_table(parts[segment_start:], after_table=segment_start > 0):
                parts.append("<br>")
            parts.append(_NESTED_TABLE_PLACEHOLDER)
            segment_start = len(parts)
            i += 1
            continue
        if _is_code_run(item):
            parts.append(_render_run(item, in_table))
            i += 1
            continue
        style = _markdown_style(item)
        group = [item]
        i += 1
        if style[:3] != (False, False, False):
            while i < n:
                nxt = items[i]
                if (
                    (cell and isinstance(nxt, Table))
                    or _is_code_run(nxt)
                    or _markdown_style(nxt) != style
                ):
                    break
                # An edge break between two group members would render inside
                # the markers, where a soft break would split the span; keep
                # the members apart, as _coalesce_plain_runs does for runs.
                prev = group[-1]
                edge_break = (isinstance(prev, Run) and _split_edge_breaks(prev.text)[2]) or (
                    isinstance(nxt, Run) and _split_edge_breaks(nxt.text)[0]
                )
                if edge_break:
                    break
                group.append(nxt)
                i += 1
        if any(isinstance(m, Image) for m in group) and not _markers_flank_image_edge(
            group, parts, items, i, style
        ):
            parts.append(_render_span(group, style, in_table))
        else:
            # No image, nothing a marker could span, or markers that would
            # flank an image edge beside a non-whitespace, non-punctuation
            # character, or a styled neighbor's own marker: one item at a
            # time, the image bare.
            parts.extend(_render_ungrouped(group, in_table))
    return parts


def _needs_break_before_table(parts: list[str], after_table: bool) -> bool:
    """Whether the nested-table note needs a <br> before it (#1669). `parts` is
    what the cell rendered since its start or, `after_table`, since its last note.

    Docs draws a table on a line of its own, and straight after text the note's
    opening "*" either merges with that text's closing emphasis marker or, after a
    letter, isn't left-flanking, so it renders as a literal asterisk. So content
    always gets one, on top of any blank paragraph's own (#594). Blank paragraphs
    alone don't: Docs keeps one before a table that opens a cell and one between
    two tables, so the first isn't a blank line of the author's."""
    rendered = "".join(parts)
    if rendered.replace("<br>", "").strip():
        return True
    return after_table and "<br>" not in rendered


def _is_commonmark_whitespace(ch: str) -> bool:
    """CommonMark's own whitespace set (#1644): space, tab, line feed, form
    feed and carriage return, plus the Unicode Zs category. `str.isspace()`
    counts more — \x85, \x1c-\x1f, \v and the U+2028/U+2029 separators —
    none of which a parser reads as whitespace."""
    return ch in " \t\n\f\r" or unicodedata.category(ch) == "Zs"


def _breaks_flanking(ch: str) -> bool:
    """Whether a character beside an emphasis marker stops CommonMark reading
    the marker as flanking: a letter, a digit, or anything else that is
    neither whitespace nor punctuation. Whitespace and punctuation leave the
    flanking rule satisfied, so a marker beside them still reads as emphasis.

    The two classes are CommonMark's own, not Python's (#1644): Unicode
    whitespace is the Zs category plus space, tab, line feed, form feed and
    carriage return — `str.isspace()` also counts \x1c-\x1f, \x85 and the
    U+2028/U+2029 separators, which no parser reads as whitespace — and
    ASCII punctuation is exactly `string.punctuation`, where an ASCII
    control character is neither whitespace nor punctuation, like a letter
    beside the marker. An emoji or a symbol breaks here too (#1583):
    GitHub's cmark-gfm reads one as neither whitespace nor punctuation, so
    the markers of a span beside it read literal on GitHub. markdown-it-py
    4.3 — CommonMark 0.31.2, the re-import side — counts those categories
    as punctuation and keeps the span, so a grouped form that re-imports
    styled can still lose the style there; that round-trip trade-off is
    documented in known-limitations (#1644)."""
    if not ch:
        return False
    if _is_commonmark_whitespace(ch):
        return False
    if ch.isascii():
        # Every ASCII character that is neither whitespace nor punctuation
        # is neither to CommonMark — an ASCII control character included.
        return ch not in string.punctuation
    return not unicodedata.category(ch).startswith("P")


def _markers_flank_image_edge(
    group: list, parts: list[str], items: list, next_i: int, style: tuple
) -> bool:
    """True when the span's markers would sit beside a character that breaks
    CommonMark's flanking rule, with an image edge between them (#1509
    review): `see**![logo](u)**` keeps its literal asterisks (an
    opening `**` after an alphanumeric is not left-flanking when `!`
    follows), and `**a ![logo](u)**b` loses its bold (a closing `**` before an
    alphanumeric is not right-flanking when `)` precedes). The breaking
    character is anything that is neither whitespace nor punctuation — the
    `_breaks_flanking` character-class test, not isalnum, since an emoji or
    a symbol beside the image edge breaks the span the same way on GitHub's
    cmark-gfm (#1583). A neighboring styled run's own marker is just as bad
    (#1530 review): its `*` merges with an asterisk marker into a single
    `***` run the parser reads as neither span, and its `~~` merges with a
    strike marker into `~~~~` the same way (#1644) — so a previous rendered
    part ending in a live marker of the span's own kind — `*` for bold or
    italic, `~` for strike, where a literal one is escaped, and an escaped
    backslash before the marker leaves it live too (#1583) — and a next run
    carrying the same kind and starting with no whitespace fall back as
    well — `*it***![logo](u) bold**` would lose its bold, `~~a~~` before
    `~~![logo](u)~~` its strike, and `**bold ![logo](u)***it*` its markers.

    The edges read what the neighbours render, not their raw text (#1644):
    an empty part — an empty styled run renders as one — is skipped to the
    part before it, where reading only the last part hid the letter, emoji
    or live marker there and let the literal asterisks through; and the
    next side reads what the next run renders — a linked run renders
    starting "[" and a code run with a backtick, both punctuation — where
    the run's own first character, a letter or an emoji, read as breaking
    and fell the span back for nothing. Their own markers sit inside the
    brackets and between backticks, so they can't merge with the span's
    either.

    Markers sit at a rendered span's edges in shapes this guard never
    sees (#1644): a span holding no image at all never reaches it, and a
    run's edge whitespace renders outside the markers — but `foo**(bar)**`
    puts literal asterisks beside a letter the same way, the opening `**`
    after "o" and before "(" not left-flanking. The guard covers the
    image shapes, where the re-import loses the image's style.

    A span that takes its own link wrap — `style[3]` set with a run in the
    group, so `_render_span` writes `[**…**](url)` — puts its markers inside
    the brackets: neither the character outside nor a styled neighbour's
    own marker can touch them, so both neighbour checks are skipped (#1610
    review). The caller falls back to the split rendering, the image bare,
    as before."""
    if style[3] and any(isinstance(m, Run) for m in group):
        # The span's own link wrap puts its markers inside the brackets —
        # `[…](url)` — so the character outside never touches them, and a
        # styled neighbour's own marker cannot merge with one either.
        return False
    # The marker kind that actually sits at the span's edge (#1667): `*`
    # when the span is bold or italic — _render_plain_run wraps strike
    # inside them — `~` only for a strike-only span. The guard compares
    # kinds, not presence: a struck image span before a bold run, or a
    # bold+struck span after a struck one, writes markers of different
    # kinds beside each other (`~~**` merges nothing), where checking any
    # styled neighbour fell the span back for nothing.
    span_kind = "*" if (style[0] or style[1]) else ("~" if style[2] else "")
    # A leading empty run renders nothing, so the span's marker sits at the
    # edge the run hides: read the first member that renders (#1644).
    edge = group[0]
    if isinstance(edge, Run) and not edge.text:
        for member in group[1:]:
            if isinstance(member, Run) and not member.text:
                continue
            edge = member
            break
    if isinstance(edge, Image) and parts:
        # The last part that rendered something: an empty part — an empty
        # styled run renders as one — hides the character before it, and
        # reading only the last part let `see`, an empty run, then the
        # span export its literal asterisks (#1644).
        prev = next((p for p in reversed(parts) if p), "")
        # A `*` the previous part ends in is a styled neighbor's own marker
        # when it's live — backslash parity decides (_ends_with_unescaped), so
        # an escaped backslash followed by a real marker counts too: an
        # italic run "a\\" renders `*a\\*`, where endswith("\\*") misread
        # the marker as escaped. Beside an opening asterisk marker the two
        # merge into one `***` run, and a live `~` before a strike marker
        # merges into `~~~~` the same way (#1644).
        if _breaks_flanking(prev[-1:]) or (span_kind and _ends_with_unescaped(prev, span_kind)):
            return True
    nxt = items[next_i] if next_i < len(items) else None
    # An empty run renders nothing, so the character after it is what the
    # span's closing marker sits beside: read past empty runs to the next
    # member that renders (#1667), the mirror of the parts skip above —
    # reading the empty run raw checked nothing and let `**…)**b` through.
    while isinstance(nxt, Run) and not nxt.text and next_i + 1 < len(items):
        next_i += 1
        nxt = items[next_i]
    # The trailing empty run's mirror: read the last member that renders
    # (#1644).
    tail = group[-1]
    if isinstance(tail, Run) and not tail.text:
        for member in reversed(group[:-1]):
            if isinstance(member, Run) and not member.text:
                continue
            tail = member
            break
    if isinstance(tail, Image) and isinstance(nxt, Run):
        # What the next part renders, not the run's raw text (#1644): a
        # linked run renders starting "[" and a code run with a backtick —
        # both punctuation, and their own markers sit inside the brackets
        # and between backticks, where the run's own first character, a
        # letter or an emoji, read as breaking and fell the span back for
        # nothing.
        linked_or_code = bool(nxt.link_url) or _is_code_run(nxt)
        head = "[" if nxt.link_url else "`" if _is_code_run(nxt) else nxt.text[:1]
        if _breaks_flanking(head):
            return True
        # A next run carrying the span's own marker kind writes it directly
        # after the span's closing one when it starts with no whitespace,
        # and the two merge into a single delimiter run — `***` for bold or
        # italic (#1530), `~~~~` for strike (#1644) — so it falls back too.
        # The kinds have to match for that (#1667): a struck image span
        # before a bold run writes `~~` beside `**`, and reading any styled
        # neighbour fell the span back for nothing.
        nxt_kind = "*" if (nxt.bold or nxt.italic) else ("~" if nxt.strikethrough else "")
        if (
            not linked_or_code
            and span_kind
            and nxt_kind == span_kind
            and head
            and not head[0].isspace()
        ):
            return True
    return False


def _render_ungrouped(group: list, in_table: bool) -> list[str]:
    parts: list[str] = []
    for member in group:
        if isinstance(member, Image):
            image = _render_image(member)
            parts.append(_table_safe(image) if in_table else image)
        else:
            parts.append(_render_run(member, in_table))
    return parts


def _commonmark_ws_edge(text: str, *, leading: bool) -> str:
    """The run of CommonMark whitespace at `text`'s leading (or trailing)
    edge — the set `_is_commonmark_whitespace` reads, not `str.isspace()`
    (#1667): a run made only of \x85, \x1c-\x1f, \v or a U+2028/U+2029
    separator is not whitespace to any parser, so the span's edge split
    moved it outside the markers and left the marker beside a character
    that breaks flanking, where a parser drops the span."""
    if leading:
        i = 0
        while i < len(text) and _is_commonmark_whitespace(text[i]):
            i += 1
        return text[:i]
    i = len(text)
    while i > 0 and _is_commonmark_whitespace(text[i - 1]):
        i -= 1
    return text[i:]


def _render_span(group: list[Run | Image], style: tuple, in_table: bool) -> str:
    """One emphasis span around `group`, its markers kept open across the
    images inside it (#1509) — the shape doc_to_ast reads from a Doc whose
    image sits inside a styled span, and the only Markdown form that round
    trips through the write pipeline back to the same styled span.

    Whitespace at the span's outer edges stays outside the markers —
    CommonMark's own whitespace set (#1667), where `str.isspace()` also
    moved a run made only of \x85, \x1c-\x1f, \v or a U+2028/U+2029
    separator, which no parser reads as whitespace, and the marker beside
    it dropped the span — with its
    line breaks rendered as <br> outside the markers and the span's link, the
    way _render_plain_run keeps a run's edges from breaking CommonMark's
    flanking rule and _render_run keeps a break out of the <a>;
    whitespace beside an image is inside the span, never at a marker edge.
    A break inside a run renders as <br> inside the markers, as _render_run
    does.

    The span's own link wraps the whole body when a run joins it, and the
    images then render bare: their link is the span's (their style matched),
    so wrapping again would nest a link in a link. An images-only span keeps
    _render_image's own link wrap instead."""
    bold, italic, strike, link_url = style
    has_run = any(isinstance(m, Run) for m in group)
    inner: list[str] = []
    lead = trail = ""
    last = len(group) - 1
    for pos, member in enumerate(group):
        if isinstance(member, Image):
            inner.append(_image_body(member) if has_run else _render_image(member))
            continue
        core = member.text
        if pos == 0:
            lead = _commonmark_ws_edge(core, leading=True)
            core = core[len(lead) :]
        if pos == last:
            trail = _commonmark_ws_edge(core, leading=False)
            core = core[: len(core) - len(trail)]
        inner.append(_escape(core))
    # The span's outer edges follow _render_run's _split_edge_breaks rule:
    # the breaks themselves render outside the link too, so a span starting
    # or ending with a line break (a table cell's second paragraph, an edge
    # soft break) keeps its <br> out of the <a> (#1509 review). Whitespace on
    # the inner side of a break stays with the span, inside the link but
    # outside the markers.
    lead_breaks = lead[: lead.rfind("\n") + 1] if "\n" in lead else ""
    lead = lead[len(lead_breaks) :]
    trail_cut = trail.find("\n")
    trail_breaks = trail[trail_cut:] if trail_cut != -1 else ""
    trail = trail[:trail_cut] if trail_cut != -1 else trail
    body = _join_inline(inner).replace("\n", "<br>")
    if strike:
        body = f"~~{body}~~"
    if italic:
        body = f"*{body}*"
    if bold:
        body = f"**{body}**"
    body = f"{_render_breaks(lead, in_table)}{body}{_render_breaks(trail, in_table)}"
    if link_url and has_run:
        # The destination isn't table-safed here: the whole span is, once,
        # at return, and a pre-escaped "\\|" would come out "\\\\|" — an
        # escaped backslash and a live pipe that splits the row (#1583).
        dest = _md_link_dest(link_url)
        body = f"[{body}]({dest})"
    body = f"{_render_breaks(lead_breaks, in_table)}{body}{_render_breaks(trail_breaks, in_table)}"
    return _table_safe(body) if in_table else body


def _join_inline(parts: list[str]) -> str:
    """Join rendered inline parts, escaping a character that the next part
    turns into syntax. Each part is rendered on its own, so a part ending in
    "!" followed by a link exported as "wow![x](url)", an image (#969). "<"
    and "&" have the same problem: `_escape` checks what follows them, and at
    the end of a run nothing does, so "a <" then "b> text" exported a raw
    <b> tag and "AT&" then "amp;T" an entity (PR #981 QA round 1). The check
    runs against the text joined so far and everything after it, so an empty
    part, or an entity split across several runs, can't hide the boundary."""
    out = ""
    for i, part in enumerate(parts):
        if (
            part
            and _ends_with_unescaped(out, _BOUNDARY_SYNTAX)
            and _BOUNDARY_SYNTAX[out[-1]].match(_text_ahead(parts, i))
        ):
            out = out[:-1] + "\\" + out[-1]
        out += part
    return out


# Longer than the longest match any _BOUNDARY_SYNTAX pattern needs (a named
# entity is the longest; HTML's longest name is 31 characters plus ";").
_LOOKAHEAD_CHARS = 64


def _text_ahead(parts: list[str], start: int) -> str:
    # Enough of parts[start:] for a _BOUNDARY_SYNTAX match, without joining
    # the whole rest of the paragraph at every boundary.
    ahead = ""
    for part in parts[start:]:
        ahead += part
        if len(ahead) >= _LOOKAHEAD_CHARS:
            break
    return ahead


def _ends_with_unescaped(text: str, chars) -> bool:
    # An odd number of backslashes right before the character escapes it; an
    # even number is escaped backslashes, leaving the character itself live.
    if not text or text[-1] not in chars:
        return False
    backslashes = len(text[:-1]) - len(text[:-1].rstrip("\\"))
    return backslashes % 2 == 0


def _image_body(image: Image) -> str:
    """An image's own Markdown, with no link or span around it."""
    return f"![{_escape(image.alt or '')}]({_md_link_dest(image.src)})"


def _render_image(image: Image) -> str:
    """Markdown for one image, wrapped in a link when the image is linked.
    The paths that render an image bare go through here — a code paragraph,
    a table cell, and a span that fell back to its split rendering — so a
    linked image keeps its link in all of them (#951). A span that keeps its
    group renders the image through _image_body instead, wrapped in the
    span's own markers and link (#1530)."""
    body = _image_body(image)
    if image.link_url:
        body = f"[{body}]({_md_link_dest(image.link_url)})"
    return body


def _is_code_run(item: Run | Image | Table) -> bool:
    return isinstance(item, Run) and item.font_family == "Courier New"


def _coalesce_code_runs(items: list) -> list:
    """Merge adjacent code runs that share a link. Docs splits a run at any
    style change (bold, color), but rendered side by side two code spans
    would read as one: `` `a``b` `` parses as the single span "a``b", since
    the first span's closing delimiter and the second's opening one form one
    backtick run. A code span can't carry those styles anyway, so the merge
    loses nothing. Runs with different links stay apart; the link brackets
    already separate them."""
    merged: list = []
    for item in items:
        prev = merged[-1] if merged else None
        if (
            _is_code_run(item)
            and prev is not None
            and _is_code_run(prev)
            and prev.link_url == item.link_url
        ):
            merged[-1] = Run(
                text=prev.text + item.text, font_family="Courier New", link_url=prev.link_url
            )
        else:
            merged.append(item)
    return merged


def _markdown_style(item: Run | Image) -> tuple:
    # The styles _render_plain_run writes. Everything else on a Run (color,
    # size, underline, highlight, ...) has no Markdown syntax. An Image carries
    # the same fields (#1475), so the same test tells whether it sits in the
    # same span as a run (#1509).
    return (bool(item.bold), bool(item.italic), bool(item.strikethrough), item.link_url)


def _coalesce_plain_runs(items: list) -> list:
    """Merge adjacent non-code runs whose Markdown styles match (#1462).

    Docs splits a run at any style change, including ones Markdown can't
    write (a color). Rendered apart, two such runs put their markers side by
    side: struck runs wrote "~~a~~~~b~~", which GFM's single-tilde
    strikethrough reads as literal tildes, and bold struck ones
    "**~~a~~****~~b~~**". Merged first, they render as one span ("~~ab~~"),
    and the text is escaped as a whole, so an entity or tag split across runs
    is still seen. Like _coalesce_code_runs, the merge loses nothing Markdown
    could have kept. Runs are collected in a list and joined once, so a long
    paragraph of alternating colors stays linear.

    Two runs that meet at a line break stay apart: a run's edge breaks render
    outside its link and markers (_split_edge_breaks), and merged they'd be
    inside, a cell's paragraph break included (PR #1088 QA round 1). Apart,
    a <br> separates the markers, so they never touch."""
    merged: list = []
    pending: list[Run] = []

    def flush() -> None:
        if len(pending) == 1:
            merged.append(pending[0])
        elif pending:
            merged.append(replace(pending[0], text="".join(r.text for r in pending)))
        pending.clear()

    for item in items:
        if not isinstance(item, Run) or _is_code_run(item):
            flush()
            merged.append(item)
        elif pending and (
            _markdown_style(pending[0]) != _markdown_style(item)
            or _split_edge_breaks(pending[-1].text)[2]
            or _split_edge_breaks(item.text)[0]
        ):
            flush()
            pending.append(item)
        else:
            pending.append(item)
    flush()
    return merged


def _render_run(run: Run, in_table: bool = False) -> str:
    """Markdown for one run. `in_table` makes the result safe inside a
    pipe-table cell (see `_table_safe`).

    A line break inside a run (a Docs soft break, #1057) renders as <br>, as
    in a code run or a table cell. A raw newline would be a Markdown soft
    break, which joins the lines, and could start a new block mid-paragraph;
    a trailing backslash would end an ATX heading or a list item's line.
    The run's edges, up to its outermost line break, render outside its link,
    emphasis, and code span (see `_split_edge_breaks`)."""
    if run.text == "":
        return ""
    lead, inner, trail = _split_edge_breaks(run.text)
    if not inner:
        return _render_breaks(run.text, in_table)
    if run.font_family == "Courier New":
        body = _render_code_run(replace(run, text=inner), in_table)
    else:
        body = _render_breaks(_render_plain_run(replace(run, text=inner)), in_table)
    return f"{_render_breaks(lead, in_table)}{body}{_render_breaks(trail, in_table)}"


def _split_edge_breaks(text: str) -> tuple[str, str, str]:
    """Split `text` into (lead, inner, trail), where lead runs through the
    last line break in the leading whitespace and trail starts at the first
    line break in the trailing whitespace. Those edges render outside the
    run's link, so a cell's paragraph break (a leading "\n" from doc_to_ast)
    or an edge soft break never becomes a <br> inside the <a>, even with a
    space beside it (PR #1088 QA round 1). Whitespace on the inner side of a
    break stays with the run, as before. A run that is only whitespace with a
    break in it is all lead, with an empty inner.

    The edges read CommonMark's whitespace set, not `str.isspace()` (#1698):
    \x85, \x1c-\x1f and the U+2028/U+2029 separators are content to every
    parser, so they stay in the inner text instead of riding an edge.
    `doc_to_ast` maps \v to "\n" (markdown-it's own `isWhiteSpace` counts
    0x0B, so no run reaches here holding one)."""
    if (
        "\n" in text
        and _commonmark_ws_edge(text, leading=True) == text
        and (_commonmark_ws_edge(text, leading=False) == text)
    ):
        return text, "", ""
    leading_ws = _commonmark_ws_edge(text, leading=True)
    lead = leading_ws[: leading_ws.rfind("\n") + 1]
    rest = text[len(lead) :]
    trailing_ws = _commonmark_ws_edge(rest, leading=False)
    cut = trailing_ws.find("\n")
    trail = trailing_ws[cut:] if cut != -1 else ""
    return lead, rest[: len(rest) - len(trail)], trail


def _render_breaks(text: str, in_table: bool) -> str:
    # Rendered non-code Markdown with each "\n" as a <br>.
    return _table_safe(text) if in_table else text.replace("\n", "<br>")


def _render_code_run(run: Run, in_table: bool) -> str:
    # `run` has no line break at either edge; _render_run renders those.
    body = _render_code_run_text(run.text, in_table)
    if run.link_url:
        dest = _md_link_dest(run.link_url)
        body = f"[{body}]({_table_safe(dest) if in_table else dest})"
    return body


def _render_plain_run(run: Run) -> str:
    # CommonMark emphasis delimiters can't have whitespace on the inner side
    # (e.g. "**Bold **" doesn't close — the space right before "**" means it
    # renders as literal asterisks, not bold). Keep leading/trailing
    # whitespace outside the style markers so a run ending mid-sentence with
    # a trailing space still renders as intended. The edges read CommonMark's
    # whitespace set, not `str.isspace()` (#1698): a bold run "(a)\x85" before
    # a plain "b" used to strip \x85 to the edge and write "**(a)**\x85b",
    # whose closing marker no longer flanked — markdown-it read no strong.
    # \x85, \x1c-\x1f and U+2028/U+2029 separators are content to every
    # parser, so they stay inside the markers and keep the flanking; ordinary
    # space, tab and newline edges move out exactly as before. `doc_to_ast`
    # maps \v to "\n" (markdown-it counts 0x0B as whitespace, so no run
    # reaches here holding one).
    leading_ws = _commonmark_ws_edge(run.text, leading=True)
    trailing_ws = _commonmark_ws_edge(run.text, leading=False)
    core = run.text[len(leading_ws) : len(run.text) - len(trailing_ws)]
    if core.strip() == "":
        return run.text

    body = _escape(core)
    if run.strikethrough:
        body = f"~~{body}~~"
    if run.italic:
        body = f"*{body}*"
    if run.bold:
        body = f"**{body}**"
    body = f"{leading_ws}{body}{trailing_ws}"
    if run.link_url:
        body = f"[{body}]({_md_link_dest(run.link_url)})"
    return body


def _escape(text: str) -> str:
    return _MD_ESCAPE.sub(lambda m: "\\" + m.group(), text)


def _longest_backtick_run(text: str) -> int:
    return max((len(match.group()) for match in _BACKTICK_RUN.finditer(text)), default=0)


def _fenced_code_block(text: str) -> str:
    # A fence must be longer than any backtick run in the content, or a
    # literal ``` line inside the block would close it early.
    fence = "`" * max(3, _longest_backtick_run(text) + 1)
    return f"{fence}\n{text}\n{fence}"


def _code_span(text: str) -> str:
    """One CommonMark code span for `text` (which has no newline).

    A code span's content is literal: backslash escapes don't work inside
    it, so the only tools are the delimiter length and padding. The
    delimiter is one backtick longer than the longest run in the content, so
    no literal run can close the span. Padding is exactly one space a side
    because CommonMark strips exactly one space from each end when both ends
    have one (and the content isn't all spaces). That stripping is what
    separates an edge backtick from the delimiter, and it would also eat a
    real leading and trailing space, so both cases get padded."""
    fence = "`" * (_longest_backtick_run(text) + 1)
    pad = text.startswith("`") or text.endswith("`")
    pad = pad or (text.startswith(" ") and text.endswith(" ") and text.strip(" ") != "")
    if pad:
        text = f" {text} "
    return f"{fence}{text}{fence}"


def _render_code_run_text(text: str, in_table: bool) -> str:
    """Inline code for `text`, which may span lines.

    A code span can't hold a line break: CommonMark turns one into a space,
    and in a paragraph a raw newline can start a new block (a "# " heading,
    a "- " item) before the span is parsed. So each line becomes its own
    span, joined by <br> the same way a table cell joins its lines.

    In a table cell, a "|" splits the cell before inline parsing, and the
    GFM `\\|` escape inside a code span shows its backslash in renderers
    that don't implement that rule. A line holding a "|" is written as raw
    HTML <code> instead, which no table parser splits on. Text inside raw
    HTML is still parsed as Markdown, so every ASCII punctuation character
    becomes a numeric entity: an entity is never Markdown syntax, and a
    backslash can't escape the "&" that starts one."""
    spans: list[str] = []
    for line in text.split("\n"):
        if not line:
            spans.append("")
        elif in_table and "|" in line:
            escaped = "".join(f"&#{ord(c)};" if c in string.punctuation else c for c in line)
            spans.append(f"<code>{escaped}</code>")
        else:
            spans.append(_code_span(line))
    return "<br>".join(spans)


# A GFM delimiter row can only carry what Markdown can express (#1337): a
# JUSTIFIED cell has no GFM form and stays `---`. START reaches it only from a
# table where it isn't Docs' default, such as a Drive `.docx` import
# (`doc_to_ast._start_is_default`, #1503).
_GFM_COLUMN_DELIMITERS = {"START": ":--", "CENTER": ":-:", "END": "--:"}


def _render_table(table: Table) -> str:
    if not table.rows:
        return ""
    ncols = max((sum(c.colspan for c in row.cells) for row in table.rows), default=0)
    if ncols == 0:
        return ""

    phantom = _build_phantom_set(table)
    grid: list[list[str]] = [["" for _ in range(ncols)] for _ in range(len(table.rows))]
    # A column only carries an alignment when every cell in it that has text
    # agrees on one (#1337): Docs aligns per cell and Markdown per column, so
    # a mixed or unaligned column stays `---`. Cells without text never vote.
    votes: list[set[str]] = [set() for _ in range(ncols)]
    unaligned_text: list[bool] = [False] * ncols
    for r, row in enumerate(table.rows):
        col = 0
        for cell in row.cells:
            while (r, col) in phantom:
                col += 1
            if col < ncols:
                text = _render_cell(cell)
                grid[r][col] = text
                if text:
                    span = min(cell.colspan, ncols - col)
                    for c in range(col, col + span):
                        if cell.alignment:
                            votes[c].add(cell.alignment)
                        else:
                            unaligned_text[c] = True
            col += cell.colspan

    delimiters = [
        # JUSTIFIED has no GFM form, so .get falls back to --- (#1337).
        _GFM_COLUMN_DELIMITERS.get(next(iter(votes[c])), "---")
        if len(votes[c]) == 1 and not unaligned_text[c]
        else "---"
        for c in range(ncols)
    ]

    lines = ["| " + " | ".join(grid[0]) + " |", "| " + " | ".join(delimiters) + " |"]
    for row_cells in grid[1:]:
        lines.append("| " + " | ".join(row_cells) + " |")
    return "\n".join(lines)


def _render_cell(cell: Cell) -> str:
    parts = _render_inline_parts(
        _coalesce_plain_runs(_coalesce_code_runs(cell.children)), in_table=True, cell=True
    )
    # Every part is already table-safe, with its newlines turned into <br>,
    # so strip() here only removes incidental whitespace, never an edge
    # spacer paragraph (#594 QA round 2; see _table_safe).
    return _join_inline(parts).strip()


def _table_safe(text: str) -> str:
    """Make rendered non-code Markdown safe inside a pipe-table cell.

    Pipe-table cells are single-line: a literal newline (from a multi-
    paragraph cell, see doc_to_ast.py's _cell_content_to_children) would
    break the table's row structure, so it becomes a <br> instead. "|" is
    escaped for the same structural reason.

    This runs per part, before _render_cell's strip(), not on the joined
    cell text after it (#594 QA round 2): a spacer paragraph at the very
    start or end of a cell shows up as a leading/trailing "\\n", and
    stripping first silently ate exactly that newline. "<br>" is not
    whitespace, so converting first keeps the spacer.

    Code runs never go through this: _render_code_run_text writes its own
    <br> and table-safe <code>, and escaping its output again would put a
    literal backslash inside the code (#938). Only a code link's
    destination is passed through here."""
    return text.replace("\n", "<br>").replace("|", "\\|")


def _render_comment(comment: dict) -> str:
    """Comment authors, anchors, and text are all plain text (Drive's
    `content`, not `htmlContent`), so none of it may render as Markdown
    structure (#984). See _comment_text for how each line is kept literal.

    The quote is a blockquote ended by a blank line, since the comment text
    after it would otherwise be a lazy continuation of the quote. Without a
    quote, the author line ends in a hard break so the text starts on its own
    line. A reply's continuation lines are indented to the list item's
    content column, so they stay in the item instead of ending the list."""
    author = _comment_inline((comment.get("author") or {}).get("display_name") or "Unknown")
    content = _comment_text(comment.get("content") or "")
    lines = [f"**{author}**"]
    if comment.get("quoted_text"):
        lines.append(_blockquote(_comment_text(comment["quoted_text"]), 1) + "\n")
    elif content.split("\n", 1)[0]:
        lines[0] += "\\"
    lines.append(content)
    for reply in comment.get("replies", []):
        r_author = _comment_inline((reply.get("author") or {}).get("display_name") or "Unknown")
        first, *rest = _comment_text(reply.get("content") or "", starts_block=False).split("\n")
        lines.append(
            "\n".join(
                [f"  - **{r_author}**: {first}"] + [f"    {line}" if line else "" for line in rest]
            )
        )
    return "\n".join(lines) + "\n"


def _comment_inline(text: str) -> str:
    # "|" too: consecutive comment lines like "a | b" and "-|-" form a table.
    return _escape(text).replace("|", "\\|")


def _comment_text(text: str, starts_block: bool = True) -> str:
    """Multi-line plain text as Markdown that renders as the same lines. Each
    line is escaped inline, and block markers are escaped on every line that
    can start a block: all of them, except a first line that follows other
    text on its own line (a reply's, after "**author**: "). Every line
    followed by a non-empty one ends in a hard break ("\\"); a soft break
    would join them into one line. An empty line stays a paragraph break."""
    lines = [_comment_inline(line) for line in text.split("\n")]
    for i in range(len(lines)):
        if i or starts_block:
            lines[i] = _escape_leading_block_marker(lines[i])
    for i in range(len(lines) - 1):
        if lines[i] and lines[i + 1]:
            lines[i] += "\\"
    return "\n".join(lines)
