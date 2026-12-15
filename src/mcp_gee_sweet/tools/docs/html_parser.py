r"""HTML string → Document AST.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

HTML→AST.

- A block with no node of its own (#1391): `_CONTAINER_TAGS` is the HTML spec's
  display:block elements the parser doesn't build a node for (`div`, `section`, `dl`,
  `dd`, `body`, ...), an allowlist, so an inline tag with no block around it opens no
  block of its own. An inline formatting tag there (`_INLINE_CHARACTER_STYLES`, unless
  `_resets_own_style`) records its formatting on its open element instead
  (`_record_bare_formatting`, #1404), kept as a running union of the open elements'
  styles, which every run flushed while it stays open takes, never inside a table
  (`_run_style`); an end tag flushes the buffered text before its pop only when the pop
  changes that union, and a bare-side close lowers no live counter
  (`_OpenElement.bare_side`). A bare `<a href>` pushes a bare link instead
  (`_bare_link_url`), and any other inline tag there stays a no-op. Content directly
  inside one, or a `<blockquote>`, opens an anonymous paragraph (`_ANONYMOUS_BLOCK`,
  `_can_open_anonymous_block`): for text, a `<br>`, or an inline tag, before that tag's
  own handling so `<div><b>x</b></div>` stays bold. Any container boundary ends it, a
  `</blockquote>`, `</ul>` or `</ol>` included (`_end_anonymous_block`, which
  `_resume_interrupted_block` calls first). A container inside a table cell is still an
  unrecognized tag there, whose text the cell already keeps. Inside an open block it
  breaks the block's text onto its own line wherever the block has text beside it
  (#1403: `_tail_kind`, `_OpenElement.container_in_block`, a (mark, segment epoch)
  pair): a break goes in only beside text, never doubling a `<br>` or another
  container's boundary break, never for a container holding the block's only text (PR
  #1400's transparency holds), never for an empty one, and never inside `<pre>`, where
  the text is literal; a nested block inside it already broke the line, so its end tag's
  break lands only when its own content ended the segment. A block tag inside such a
  container, after text, stays local to its stretch (#1551) and so does its end tag
  (`_OpenElement.local_block`), ahead of every end-tag branch that matches by tag, or a
  same-tag outer block closes at it (#1699); an `<li>` in an item's container is never
  local: before its element is pushed it closes the open item through the end-tag path,
  popping the container with it, as a browser's `<li>` does, so the container's own end
  tag later closes nothing. A container closes the `<p>` whose block is open
  (`_block_p_element`, never a local `<p>`, which opened no block), and that `<p>` is
  counted in `_p_splits_open` until its element pops, whichever end tag pops it, never a
  flag (#1699), and a block's end tag resumes a `_block_stack` frame only when its own
  start tag pushed one (`_OpenElement.pushed_frame`).

- Open elements (#1391): every non-void start tag goes on `_open_elements`, and
  `handle_endtag` pops the element its tag names plus everything opened inside it,
  running `_close_element` for each, innermost first, so an unclosed `<b>`, `<p>`, list
  or hidden element ends with its ancestor, as in a browser. An end tag naming nothing
  open is ignored, and one outside the table structure never closes past an open table
  or cell (`_TABLE_SCOPE_TAGS`). `</ol>` and `</ul>` match either list type
  (`_end_key`), since the list handling resolves a mismatch by depth (#382, #450).
  `_tag_depth`, `_container_depth` and `_hidden_depth` count flags on the stack's
  entries: only the start tag that sets a flag raises its count, and only
  `_push_element` or `_pop_elements` lowers one. A `<td>`/`<th>` start tag closes the
  cell open in the same table, and a `<tr>` or table section the open row
  (`_close_implied_table_parts`). Lookups go through `_open_index` and
  `_scope_boundaries`, so each stays O(1). Nothing inside a hidden element
  (`_is_hidden`: `_HIDDEN_TAGS`, the `hidden` attribute, `display:none` resolved as CSS
  does through `_css_value`, an unopened `<dialog>`) does anything but go on the stack
  as `inert`: no text, node, image or #401 boundary. `<head>` isn't hidden, since its
  end tag is optional, and neither are `<video>`, `<audio>`, `<canvas>` or `<object>`,
  whose fallback is all a Doc can show of them. `listing`, `xmp` and `plaintext` are
  parsed as `<pre>` (`_PRE_ALIASES`).

- Top-level content with no block of its own gets a paragraph of the parser's own
  (`_open_top_level_paragraph`): tagless text the implicit one, which keeps its source
  lines; text inside only inline tags (`<b>Note:</b> rest`, #1795) the anonymous one a
  container's text gets, which collapses them and drops the edges' formatting
  whitespace, since it's HTML; and tagged text in the implicit one is collapsed as it's
  buffered (`_collapse_tagged_soft_breaks`). A resumed top-level segment
  (`_BlockFrame.top_level`) reopens as the implicit one whatever its first segment was
  and settles its kind at its own first text (`_settle_top_level_kind`), so the opener
  before a block never decides how the text after it reads; a dropped box alone in it
  adds nothing (`_block_top_level` in the start-tag fallthrough). It opens at text that
  isn't only formatting whitespace (an `&nbsp;` is text), a `<br>`, or an `<img>` with a
  src, which joins the text after it, never at an inline tag's start, so an empty inline
  tag adds nothing; the tag's style reaches the run and the image through its
  element-recorded formatting (#1404), and a `<hr>` there is a rule (PR #1802 QA round
  1). `_tag_depth` counts open elements that took the generic inline path
  (`_OpenElement.counted`; a void tag is never pushed, since stdlib `HTMLParser` never
  closes one written without a slash); only an `<hr>` in an open block reads it now,
  which interrupts the block with an inline tag open only in the implicit or anonymous
  paragraph and only while `_block_side_inline_open()` is false (every open tag's style
  then lives on its element, which the boundary doesn't reset; a #1551 split
  continuation can hold a live-counter tag). `_finalize()` flushes the block still open
  at end of input. A tag reaching the start-tag fallthrough counts as dropped content
  (`_block_had_unsupported_content`, #401's empty-paragraph boundary) in a fresh block
  always (Google Docs' HTML export writes a blank line as a `<p>` holding an empty
  `<span>`), and in a resumed segment only when it draws something of its own
  (`_draws_its_own_box`: the spec's embedded content, `<hr>`, a visible form control):
  there a `<span>`, `<div>` or `<wbr>` drops nothing, and counting one kept a resumed
  segment as an empty paragraph (#1795). A dropped `<hr>` beside text leaves a `"\v"`
  (outside `<pre>`), so the text on either side keeps its own line. `<select>`
  (`_HIDDEN_CONTENT_CONTROLS`) and SVG/MathML's `desc`, `metadata` and `annotation`s are
  hidden, since a browser never draws their text as text.

- `_emit_block_node(preserve_if_empty)`: a block's own first close keeps an empty node
  (`runs=[]`) as a paragraph boundary; a resumed frame's re-close (`_block_resumed`)
  still drops an empty result. A fresh `<p>` (only `<p>`, not `<li>` or headings, and
  not resumed) keeps whitespace-only runs, since `&nbsp;` lines are deliberate spacers.
  A list item's first `<p>` is transparent (#1111): when only formatting whitespace
  precedes it in a fresh, unresumed `<li>` segment, its `data-style` names no title or
  subtitle style (`_NAMED_BLOCK_STYLES`; any other value, `heading_1` included, is
  ignored), and it's the segment's first such `<p>` (`_li_had_transparent_p`), it opens no block and its runs
  are the item's own. The `<li>` rule then applies, not the fresh-`<p>` one, so
  `<ul><li><p>&nbsp;</p></li></ul>` is one empty bullet (#1075). Every other `<p>` in an
  item opens its own block inside the item (#1094): a second one, one after the item's
  own text, a title or subtitle one, or one after the item resumed from a nested list, quote,
  code block or paragraph. A fresh `<li>` always emits its `BulletItem`, with `runs=[]` when it has no text
  (#1075): a Markdown bare `-`, `<li>&nbsp;</li>`, and an `<li>` wrapping only a nested
  list or block are empty bullets, as a browser shows their markers — except an `<li>`
  that is the first item of a `<ul>` whose only content is a named-style block, with no
  `&nbsp;` before it, which is that block, indented under the list with no bullet
  (#1414). A bare `<hr>` appends a rule, an empty `Paragraph` with `rule=True` (#1096).
  `<pre>` builds its node directly and applies the same fresh-vs-resumed rule itself,
  keeping a fresh `<pre>`'s whitespace.

- `<ol start>`, `<ol reversed>` and `<li value>` number a list as a browser does
  (`_html_integer`, `_OrderedList`, assigned in `_finalize` since `reversed` needs the
  item count). An item's `BulletItem.number` is set only in a list a browser wouldn't
  number 1, 2, 3, so a set `number` on the write side means exactly that (#1118).

- Any `</ol>` or `</ul>` pops `_list_ordered` by count, whatever type opened it, and
  must run *before* `_resume_interrupted_block`. List frames match by `list_depth`, not
  tag: the frame is popped once its depth is reached, but the outer block is resumed
  only on an exact tag match.

- `_resume_interrupted_block` flushes whatever block is open, unconditionally, before
  anything else.

- Every leaf-node construction (`Heading`, `Paragraph`, `BulletItem`, `NamedBlock`) must
  pass `**self._blockquote_fields()`, which sets `blockquote_depth` and
  `blockquote_path` from the open-`<blockquote>` id stack
  (`docs/design/blockquote-representation.md`). Without the path, two adjacent quotes
  are indistinguishable (#1098). A top-level `Table` gets both at `</table>` (#1097,
  #1122). `_make_bullet_item` clamps depth to `>= 0` for an orphan `<li>`.

- A block inside a list item (#1094) is that block's own node with
  `list_depth`/`list_path` naming the item, from `_list_item_fields`, which every
  non-item leaf construction (and a top-level `Table`, at `</table>`) must pass. The
  item is the one whose later segment is open, else the innermost `<li>` frame on
  `_block_stack` whose list ids are exactly the ones open now (each `_BlockFrame`
  records the interrupted block's `_block_lists`), so a block loose in a list nested in
  the item isn't the item's. "Open now" is the open block's own `_block_lists`, not the
  live `_list_ids`, since a block left open until its list's `</ul>` is flushed after
  the pop (PR #1301 QA round 1). The walk skips a non-matching `<li>` frame instead of
  stopping at it: an unclosed item in a nested list leaves its frame behind after the
  `</ul>` (PR #1301 QA round 2). Match by ids, never by depth: a stale frame from a
  closed list has the depth of a later list (PR #1301 QA round 3). A resumed `<li>`
  segment (text after a nested list, quote, code block, paragraph or rule) is therefore
  a `Paragraph` inside the item, never a new `BulletItem`. A heading that opens an
  `<li>` (`- # Title`) is the item's own text: `BulletItem.heading_level`, the item
  emitted at the heading's close and its later segment resumed. Its tag stays on
  `_li_heading_tags` until that `</hN>`, so the end tag is consumed even when a nested
  block interrupted the item first; never let it reach the inline end-tag path, which
  would decrement `_tag_depth` for a start tag that never incremented it.

- In a table cell, a whitespace run holding a line break is dropped at a segment's start
  (the cell's start, or just after a nested table). Text resuming after a nested table
  starts on the line that follows that block, so its leading source spacing collapses
  there whether or not it holds a line break — but only when the nested table actually
  built a node into the cell, so an empty `<table></table>` leaves the source spacing
  between the texts on either side as it was (`_cell_after_table`, #1418); a cell's own
  first line keeps its leading spacing, which is #1221's open question. At the end of
  the text so far it's held as runs with their own style and link (`_cell_held_runs`),
  and written only if content follows in the same segment, which ends at a nested
  `<table>` or `</td>` (#1073). Nothing inside a cell's `<pre>` is trimmed
  (`_cell_pre_depth`) but the line break a browser's parser ignores right after its
  start tag (`_pre_fresh`, below). Everything else in a cell parses as it did before;
  collapsing every source line break merged a cell's `<p>`s and `<pre>` lines (PR #1215
  QA round 2), and whether a newline in cell text should collapse is #1221
  (`docs/design/image-conversion.md`).

- `_interrupt_open_block` drops trailing whitespace holding a line break from the
  outgoing segment's unflushed source text: markdown-it writes `<li>a\n<ul>` for every
  nested block, and the `\n` would become an empty paragraph (#1116). A `<br>` goes into
  the run buffer as `_LineBreak`, never bare source text, so that trim leaves it. A
  resumed segment likewise drops the line break at its start (`handle_data`), keeping an
  authored `&nbsp;`. Neither trim runs in `<pre>` (`_in_pre`), where the break and
  indentation are the code's. An `<hr>` in any open block, outside `<pre>` and inline
  tags, interrupts and resumes it: after text, in a resumed segment, in a fresh `<li>`
  (an empty bullet, #1075), and in a fresh block with no text, whose empty first segment
  emits nothing, so `<p><hr></p>` is the rule alone (#1096).

- `html_to_ast` makes every CRLF and lone CR in its input an LF before parsing, as a
  browser's input preprocessing does, so a line break is `"\n"` everywhere below (PR
  #1799 QA round 2). A `&#13;` reference decodes after that, to a CR, which
  `handle_data` makes a space on every path, `<pre>` included, as a browser draws it:
  the Docs API drops a CR, so the words beside it joined and every later request
  position was off by one, which failed the batch (round 3). So no CR reaches a run's
  text. Attribute values don't go through `handle_data`, so a `&#13;` in an `alt` or
  `href` keeps its CR: the emitter collapses an alt's whitespace before writing it as
  fallback text, and a browser strips a CR from a URL as it parses one.

- A line break maps onto the AST once, in `_emit_block_node` (#1230). A `<br>` is `"\v"`
  (`_LineBreak`), which the Docs API keeps inside one paragraph; inside `<pre>`, in the
  body or a cell, it's `"\n"`, the code's own break. `_collapse_soft_breaks` then writes
  each run of ASCII whitespace holding a source `"\n"` (a Markdown soft break, an HTML
  source line break) as one space, or as nothing next to a `"\v"`. Only a `"\n"` inside
  the text: `<pre>` and table-cell text never go through it (#1221). A segment's edges
  go after the collapse and the final-`<br>` drop (#1229): `_without_line_break_edges`
  drops the formatting whitespace at either end of a block's text when it holds a line
  break, read across runs, so pretty-printed `<p>\n  Hello\n</p>` and `<li>a\n</li>` add
  no empty paragraph or bullet; bare text's edges go too (`<p>x</p>\nhello`, a final
  `"\n"`), though not its inner lines, and its leading edge only through its last line
  break (`keep_indent`), so its first line keeps its indentation as the others do; an
  edge with no line break, an `&nbsp;` and a `"\v"` stay, it runs after a fresh `<li>`'s
  task-marker read (`[ ] \n` is still an empty task), and a fresh `<p>` whose text was
  only such whitespace is still a spacer, as one empty paragraph. A `<pre>` or
  `<listing>` (`_SKIPS_FIRST_NEWLINE`), in the body, a cell or a caption, drops one line
  break (`_without_first_line_break`) when it is the very next token after the start tag
  (`_pre_fresh`, cleared by every tag, comment, processing instruction and declaration
  handler and consumed at the top of `handle_data`), as a browser's parser does, and
  keeps every other. `<xmp>` and `<plaintext>` parse as `<pre>` (`_PRE_ALIASES`) but
  keep it, as a browser does. It returns new `Run`s, the space in the run where the
  whitespace starts, and an `Image` counts as content; it stays linear in the text and
  the run count (`_soft_break_spans`, no regex). Bare top-level text (`_block_implicit`,
  carried across an interruption on `_BlockFrame.implicit`) skips the collapse, so
  tagless text keeps its lines as paragraphs. A segment whose last content is a `<br>`
  (`_ends_with_line_break`, never an authored `"\v"` character, which is content, PR
  #772) loses that one final `"\v"` (`_drop_final_line_break`), since a browser draws no
  line for a `<br>` that ends a segment's text (at a block's end or right before a
  nested block) and Docs draws an empty line. A segment that held a `<br>`
  (`_segment_had_line_break`) is never discarded, whatever its tag and whether it's
  fresh or resumed: a browser draws k lines for k `<br>`s alone (Chromium-measured, PR
  #1356 QA round 3). Left with nothing but formatting whitespace after the drop, it's
  one empty node (`<p><br></p>`, `<h2><br></h2>`, `<li>a<ul>…</ul><br></li>`'s empty
  paragraph in the item); left with `"\v"`s, it keeps them. Test emptiness with
  `_has_content`, which counts `"\v"` as content, never with `str.strip()`, which strips
  it (PR #1356 QA rounds 2 and 3). In bare text a `<br>` right before a kept source line
  break ends a paragraph, so `handle_data` drops it the same way. Any new leaf
  construction that carries non-`<pre>` text goes through `_emit_block_node` or calls
  `_collapse_soft_breaks` itself, or its soft breaks reach the Docs API as paragraph
  breaks.

- Inline tags map to `Run` fields: `<s>`/`<strike>`/`<del>` (and GFM `~~x~~`, which
  markdown-it writes as `<s>`) to `strikethrough`, `<sub>`/`<sup>` to `baseline_offset`
  (innermost open one wins; a close pops only its own kind), `<mark>` to a yellow
  `background_color` (#1231). Every such tag is one entry in `_INLINE_CHARACTER_STYLES`,
  which the tag sets are derived from and which a bare top-level `<img>` reads its style
  from (`_bare_character_style`, #1475), so add a tag there
  (`TestOneInlineStyleMapping`). Each new tag shares `<s>`'s open/close/reset sites, so
  on malformed input it behaves exactly as `<s>` does
  (`TestNewInlineTagsMatchStrikeOnMalformedInput`). Making that match a browser is
  #1329; don't special-case one tag ahead of it.

- Known gap: a resumed block's genuine trailing `&nbsp;` is dropped (#444).

- A table is placed on its grid when it's built (`_grid_rows`, #1858), as a browser's
  table model places it: a rowspan stops at the table's last row, a colspan stops at a
  slot an earlier row's rowspan covers, and every row is padded with empty 1x1 cells to
  the widest row's width, so the emitter's phantom-set mapping (which reads the table's
  width as its widest row's colspans) reaches a cell for every Docs cell. A grid over
  `_MAX_GRID_CELLS` raises `TableTooLargeError`, for one table or for all of a
  conversion's tables together, nested ones included (`_GridBudget`, one per
  `_AstParser`, shared by every `_TableBuilder.build`: a per-table limit let many tables
  just under it add up to the same work, PR #1876 QA round 1), counted as cells are
  placed so the refused work stays bounded; `content._conversion_error_text` returns its
  message as the error, without logging it as a bug.

History: docs/design/module-history.md#toolsdocshtml_parserpy
"""

from __future__ import annotations

import copy
import html as html_module
import re
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser

from .ast import (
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

_BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"}
_NAMED_BLOCK_STYLES = {"title": "TITLE", "subtitle": "SUBTITLE"}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# What a browser draws as a block but this parser has no node for (#1391): the HTML
# spec's display:block elements (Rendering, "Flow content" and "Sections and headings",
# plus details, summary and fieldset), less those handled by name (p, pre, headings,
# lists, blockquote, table). Text directly inside one is its own paragraph. An allowlist
# rather than "any unknown tag": an inline tag with no block around it opens no block of
# its own, and its text gets the implicit paragraph bare text gets (#1795).
_CONTAINER_TAGS = {
    "address",
    "article",
    "aside",
    "body",
    "center",
    "dd",
    "details",
    "dialog",
    "dir",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "header",
    "hgroup",
    "html",
    "legend",
    "main",
    "menu",
    "nav",
    "search",
    "section",
    "summary",
}
# Obsolete elements a browser draws exactly as <pre>: parsed as one (PR #1400 QA round 1).
# Newer stdlib HTMLParser versions read <xmp>'s and <plaintext>'s content as raw text,
# which suits code: there it's one text run either way.
_PRE_ALIASES = {"listing": "pre", "xmp": "pre", "plaintext": "pre"}
# The tags after whose start tag a browser's parser ignores one line break (the HTML
# spec's "in body" rules for "pre" and "listing"); <xmp> and <plaintext> keep it.
_SKIPS_FIRST_NEWLINE = frozenset({"pre", "listing"})


def _without_first_line_break(text: str) -> str:
    """`text` without one line break at its start, if it opens with one: the line break
    a browser's parser ignores right after <pre> (#1229). html_to_ast has already made
    every CRLF and CR an LF."""
    return text[1:] if text.startswith("\n") else text


# The block tag of a paragraph opened for text directly inside a container. Never a
# _BLOCK_TAGS entry: only _end_anonymous_block closes it.
_ANONYMOUS_BLOCK = "div"
# Elements a browser doesn't draw: a stylesheet, a script, the page title, or fallback
# for a script, frame or plugin. <head> isn't one: its end tag is optional, so it could
# hide the whole document, and everything in it that has text is listed here anyway. Any
# element with the hidden attribute or display:none, and a <dialog> that isn't open, is
# hidden too (_is_hidden). <video>, <audio>, <canvas> and <object> aren't: a Doc can't
# play or draw one, so its fallback content is what a reader can get, and one left
# unclosed in Markdown would otherwise hide the rest of the document (PR #1400 QA
# round 2).
#
# SVG's <desc> and <metadata> and MathML's <annotation> and <annotation-xml> describe
# the drawing or formula and are never drawn (PR #1802 QA round 1: an inline icon's
# "<svg><desc>icon of a cat</desc>…" wrote its description as a paragraph). An
# unclosed one in HTML input still ends with the <svg> or <math> around it (#1391).
_HIDDEN_TAGS = {
    "annotation",
    "annotation-xml",
    "datalist",
    "desc",
    "iframe",
    "metadata",
    "noembed",
    "noframes",
    "noscript",
    "script",
    "style",
    "template",
    "title",
}
# A form control a browser draws as a widget whose text is no paragraph of its own:
# a <select> shows one option in a closed box, and listing every option's text
# ("AB" for two options, PR #1802 QA round 1) reads as content that isn't there. Its
# content is hidden like a _HIDDEN_TAGS element's, but the control itself is a box a
# Doc can't hold, so dropping it keeps #401's boundary (_draws_its_own_box).
_HIDDEN_CONTENT_CONTROLS = {"select"}
# An end tag outside the table structure never closes past an open table or cell, as in
# a browser: a </div> inside a cell can't close a <div> around the table.
_TABLE_SCOPE_TAGS = {"table", "td", "th"}
_TABLE_STRUCTURE_TAGS = {
    "table",
    "caption",
    "colgroup",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
}
# The task-list markers markdown-it writes as an item's literal leading text
# ("[ ] ", "[x] ", "[X] " — the following space included), exactly the strings
# _make_bullet_item strips. One definition for the stripper and the container
# break's guard, so the two can't disagree on what a marker is (#1551).
_TASK_LIST_MARKERS = ("[x] ", "[X] ", "[ ] ")
# The same markers without the following space: a source line break right after
# one is that space's stand-in — the soft-break collapse develop read the item
# through turned "[ ]\ntask" into "[ ] task" — so the stripper takes the base
# plus the break as the marker, and a <br> is not it: "[ ]<br>x" is the item's
# own text and break, as "[x]" with nothing after it is (#1551 review).
_TASK_LIST_MARKER_BASES = tuple(marker[:-1] for marker in _TASK_LIST_MARKERS)


def _strips_task_list_marker(text: str) -> str | None:
    """The task-list marker `text` begins with, exactly as the item's text loses
    it (#1551): one of _TASK_LIST_MARKERS, or one of _TASK_LIST_MARKER_BASES
    followed by a line break "\n" — the break the collapse would have left as
    the marker's own following space, so the item's text starts after it, as a
    Markdown "- [ ]" with its text on the next line reads. None when there is
    none — a marker with no following space or break, or one behind leading
    whitespace, is the item's own text and stays."""
    for marker in _TASK_LIST_MARKERS:
        if text.startswith(marker):
            return marker
    for base in _TASK_LIST_MARKER_BASES:
        if text.startswith(base) and text[len(base) : len(base) + 1] == "\n":
            return base
    return None


def _task_marker_head(head: str, text: str) -> str:
    """Feed `text` to the task-list-marker state machine a fresh segment runs
    (#1551): "empty" until its first character, a growing prefix while one of
    _TASK_LIST_MARKERS still matches, "marker" once the whole marker is in with
    nothing but formatting whitespace after it, and "other" the moment anything
    else arrives — a non-marker character, leading whitespace before any marker,
    a line break inside the marker's first three characters, or an image; a
    <br> is never part of a marker-only segment. The marker's last character
    may be a line break "\n" in the space's stead, agreeing with
    _strips_task_list_marker's bases rule. O(1) to query, where the old
    guard rescanned the whole segment for every container."""
    if head == "other":
        return head
    if head == "marker":
        return "other" if any(c not in _ASCII_FORMATTING_WHITESPACE for c in text) else head
    acc = "" if head == "empty" else head
    for c in text:
        if len(acc) == len(_TASK_LIST_MARKERS[0]):
            if c not in _ASCII_FORMATTING_WHITESPACE:
                return "other"
        elif not any(m[len(acc)] == c for m in _TASK_LIST_MARKERS) and not (
            len(acc) == 3 and c == "\n"
        ):
            return "other"
        else:
            acc += c
    return "marker" if len(acc) == len(_TASK_LIST_MARKERS[0]) else acc


def _visible_len(text: str) -> int:
    """How much of `text` a reader sees, the running-count way (#1551): its
    length with formatting whitespace stripped from either end and line breaks
    ("\v") removed — a break draws a line, not letters, buffered or flushed
    alike, where a flushed "\v" used to count as text."""
    return len(text.strip(_ASCII_FORMATTING_WHITESPACE).replace("\v", ""))


# A browser's parser implies </caption> at any of these start tags, plus at a second
# <caption>: the same implied close keeps one caption's capture from swallowing the
# table's own content, and keeps a reopened caption from reading as one run with the
# first (#1402, #1550). `col` closes it in a browser without being a structure tag.
_CAPTION_IMPLIED_CLOSERS = _TABLE_STRUCTURE_TAGS - {"table"} | {"col", "caption"}
# Block tags a caption can still hold, in a browser's own caption box, as lines of
# their own: a <p> and an <hr> can't open a block at table scope, so their boundary
# reads as the caption's line break (#1550).
_CAPTION_BREAK_TAGS = {"p", "hr"}


def _end_key(tag: str) -> str:
    """What an end tag matches in the open-element stack. </ol> and </ul> close either
    list type: HTML copied from elsewhere mismatches them in practice, and the list
    handling resolves a mismatch by depth (#382, #450)."""
    return "list" if tag in ("ol", "ul") else tag


def _is_hidden(tag: str, attr_dict: dict) -> bool:
    """True for an element a browser doesn't draw, nothing in which reaches the Doc: a
    _HIDDEN_TAGS element, an unopened <dialog>, or one with the hidden attribute or a
    display:none style. Email HTML keeps preheader text in display:none elements, and a
    tracking pixel is a hidden <img> (PR #1400 QA round 1)."""
    if tag in _HIDDEN_TAGS or "hidden" in attr_dict:
        return True
    if tag == "dialog" and "open" not in attr_dict:
        return True
    return _css_value(attr_dict, "display", _display_value) == "none"


# CSS display keywords, any combination of which _display_value accepts as a valid value.
_DISPLAY_KEYWORDS = {
    "block",
    "contents",
    "flex",
    "flow",
    "flow-root",
    "grid",
    "inline",
    "inline-block",
    "inline-flex",
    "inline-grid",
    "inline-table",
    "list-item",
    "none",
    "ruby",
    "ruby-base",
    "ruby-base-container",
    "ruby-text",
    "ruby-text-container",
    "run-in",
    "table",
    "table-caption",
    "table-cell",
    "table-column",
    "table-column-group",
    "table-footer-group",
    "table-header-group",
    "table-row",
    "table-row-group",
    "-webkit-box",
    "-webkit-inline-box",
    "-moz-box",
    "-moz-inline-box",
    "-ms-flexbox",
    "-ms-inline-flexbox",
    "-ms-grid",
    "-ms-inline-grid",
    "inherit",
    "initial",
    "revert",
    "revert-layer",
    "unset",
}


def _display_value(value: str) -> str | None:
    """A display value as CSS keeps it, or None for one it drops as invalid."""
    words = value.split()
    return value if words and all(w in _DISPLAY_KEYWORDS for w in words) else None


def _css_value(attr_dict: dict, prop: str, parse):
    """The value of `prop` in an element's style attribute, as CSS resolves it, parsed by
    `parse` (None for a value CSS would drop as invalid), or None. An !important
    declaration beats a normal one, and the last valid declaration of the same
    importance wins: CSS drops an invalid one, so `display:none; display:bogus` is none
    (PR #1400 QA round 2)."""
    result, result_important = None, False
    for declaration in (attr_dict.get("style") or "").split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != prop:
            continue
        value = value.strip().lower()
        important = _IMPORTANT.search(value) is not None
        parsed = parse(_IMPORTANT.sub("", value).strip())
        if parsed is not None and (important or not result_important):
            result, result_important = parsed, important
    return result


@dataclass
class _OpenElement:
    """An element in _AstParser's open-element stack."""

    tag: str
    # Pushed inside a hidden element, or hidden itself: its start tag did nothing, so
    # its end tag does nothing either.
    inert: bool = False
    hidden: bool = False
    # Counted in _tag_depth: it took the generic inline-element path.
    counted: bool = False
    # A container that holds its own text, counted in _container_depth.
    container_text: bool = False
    # The formatting this element contributes to runs flushed while it is open, for
    # an inline tag opened with no block around it (#1404): its tag's
    # (Run field, value) pair in _INLINE_CHARACTER_STYLES. None on every other
    # element. See _AstParser._record_bare_formatting.
    formatting: tuple[str, object] | None = None
    # An inline formatting tag opened with no block around it (#1404), whether or
    # not it recorded anything: one whose own style resets its style
    # (`<b style="font-weight:normal">`, _resets_own_style) records nothing, and
    # neither raises a live counter, so its close lowers none (#1714).
    bare_side: bool = False
    # A container that opened inside an open block (#1403): it breaks the block's
    # text around its own. The tuple is (container_mark, segment_epoch) — how much
    # of the segment a reader saw when it opened, and the segment that size was
    # taken in — so its end tag can tell whether any of its own content arrived
    # after it, and whether that still counts (a nested block changed the
    # segment). None while this element is no such container (#1551: the three
    # fields became one, and presence is the flag).
    container_in_block: tuple[int, int] | None = None
    # A <p> a container kept open (#1587 review): with no text of its own before
    # the container, the paragraph doesn't close at it as a browser's parser
    # would — it keeps its element and swallows the container's text, as a
    # segment with no text keeps a heading's or a styled <p>'s own shape — and
    # once one container has kept it open, later ones in the same paragraph
    # can't split it either, or the shape would depend on where the first
    # container sat.
    p_kept_open: bool = False
    # A <p> whose block a container closed (#1551): the element itself, and the
    # inline tags it holds, stay open — their span keeps formatting the text
    # around the container, as a browser reconstructs its formatting elements
    # past the boundary — until the element's own end tag inserts the boundary
    # a browser's stray-</p> empty <p> draws (see _close_element).
    p_split: bool = False
    # A block tag whose start stayed local to a container-in-block's stretch
    # (#1551): it opened no block, so its end tag closes none either — it draws
    # only the stretch's line break (#1699: the same-tag outer block's end tag
    # matched it, closed the outer block early and dropped the text after it).
    local_block: bool = False
    # Whether this block's start tag interrupted an open block and so pushed a
    # frame on _block_stack (#1699): False when it opened with no block open, so
    # its end tag resumes no frame — the one on top belongs to the element that
    # pushed it (a split <p>'s, whose </p> resumes it). None where the start tag
    # never asked (every element but a block's), keeping the by-tag match.
    pushed_frame: bool | None = None


# <mark> highlights its text in yellow, a browser's default <mark> color (#1119).
_MARK_RGB = (1.0, 1.0, 0.0)
# Every inline tag that styles its text: the Run/Image field it sets and the value.
# The one mapping: the tag sets below, which handle_starttag/handle_endtag use, are
# derived from it, and so is the style an inline tag opened with no block around it
# records on its element (#1404), which a bare top-level <img> takes too (#1475,
# through _run_style since PR #1802), so a tag added here styles both. <del> strikes too (#1077). <sub>/<sup> set
# baselineOffset, and the innermost open one wins (#1119). <code> is code-styled
# outside <pre>.
_INLINE_CHARACTER_STYLES: dict[str, tuple[str, object]] = {
    "b": ("bold", True),
    "strong": ("bold", True),
    "i": ("italic", True),
    "em": ("italic", True),
    "u": ("underline", True),
    "s": ("strikethrough", True),
    "strike": ("strikethrough", True),
    "del": ("strikethrough", True),
    "sub": ("baseline_offset", "SUBSCRIPT"),
    "sup": ("baseline_offset", "SUPERSCRIPT"),
    "mark": ("background_color", RGBColor(*_MARK_RGB)),
    "code": ("font_family", "Courier New"),
}


def _inline_tags(field_name: str) -> set[str]:
    return {tag for tag, (name, _) in _INLINE_CHARACTER_STYLES.items() if name == field_name}


_INLINE_BOLD = _inline_tags("bold")
_INLINE_ITALIC = _inline_tags("italic")
_INLINE_UNDERLINE = _inline_tags("underline")
_INLINE_STRIKE = _inline_tags("strikethrough")
_INLINE_BASELINE = {
    tag: str(_INLINE_CHARACTER_STYLES[tag][1]) for tag in _inline_tags("baseline_offset")
}
_INLINE_MARK = _inline_tags("background_color")
_INLINE_CODE = _inline_tags("font_family")
# The inline formatting tags that can open with no block around them and so record
# their contribution on their open element (#1404) instead of the live counters.
# Every tag in the one mapping can: each styles text, so _formatting_of reads it.
_INLINE_FORMATTING_TAGS = set(_INLINE_CHARACTER_STYLES)


# The value each non-baseline field's tags record (_run_style): one per field,
# since every tag of a field sets the same value.
_BARE_FIELD_VALUES = {
    name: value for name, value in _INLINE_CHARACTER_STYLES.values() if name != "baseline_offset"
}


def _formatting_of(tag: str) -> tuple[str, object]:
    """The one formatting contribution `tag`'s open element records (#1404): its
    (Run field, value) pair in _INLINE_CHARACTER_STYLES. Only called for tags in
    _INLINE_FORMATTING_TAGS; reading the one mapping the counter-side tag sets
    derive from means a tag added there styles both sides."""
    return _INLINE_CHARACTER_STYLES[tag]


# The style attribute declaration that resets the style a formatting tag records,
# by the field it sets, and the values that reset it (#1404 review): Google Docs
# wraps its whole clipboard in <b style="font-weight:normal;" id="docs-internal-guid-…">.
_RESETTING_DECLARATIONS = {
    "bold": ("font-weight", frozenset({"normal", "400"})),
    "italic": ("font-style", frozenset({"normal"})),
    "underline": ("text-decoration", frozenset({"none"})),
    "strikethrough": ("text-decoration", frozenset({"none"})),
}


def _resets_own_style(tag: str, attr_dict: dict) -> bool:
    """Whether `tag`'s own style attribute resets the style the tag records, so its
    open element records nothing (#1404 review). Only called for tags in
    _INLINE_FORMATTING_TAGS."""
    reset = _RESETTING_DECLARATIONS.get(_INLINE_CHARACTER_STYLES[tag][0])
    if reset is None:
        return False
    prop, values = reset
    return _css_value(attr_dict, prop, lambda value: value or None) in values


# HTML void elements: never get a matching close tag from Python's stdlib
# HTMLParser unless the source text itself self-closes them ("<img ... />"),
# since HTMLParser has no built-in HTML5 void-element awareness. Excluded from
# _tag_depth tracking below — otherwise one of these written without a
# trailing slash (e.g. "<img src=\"x\">", plain "<hr>") would increment the
# depth counter with nothing to ever decrement it, permanently breaking every
# depth-0 check (the <hr> in an open block below) for the rest of the
# document (#343 follow-up).
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}

# The tags whose element draws something of its own in a browser, so dropping one
# leaves a gap a Doc keeps as an empty paragraph (_block_had_unsupported_content,
# #401): the HTML spec's "embedded content" category, a rule, and the form controls
# a browser draws as a widget (<input>, <button>, <select>, <textarea>, <progress>,
# <meter>; PR #1802 QA round 1). Any other tag draws nothing itself: a <span> or a
# custom element only holds content this parser reads on its own, and <wbr>, <meta>
# or <link> draw nothing at all, so one in a resumed segment
# ("<li>a<ul>…</ul><span></span></li>", the implicit paragraph after a block) added an
# empty paragraph (#1795). Only a resumed segment reads this; a fresh block keeps any
# dropped element as its boundary (the start-tag fallthrough).
_DRAWS_ITS_OWN_BOX = {
    "audio",
    "button",
    "canvas",
    "embed",
    "hr",
    "iframe",
    "img",
    "input",
    "math",
    "meter",
    "object",
    "picture",
    "progress",
    "select",
    "svg",
    "textarea",
    "video",
}


def _draws_its_own_box(tag: str, attr_dict: dict) -> bool:
    """Whether dropping this element loses something a browser draws (_DRAWS_ITS_OWN_BOX):
    an <input type="hidden"> draws nothing, whatever the type's case (a browser
    matches the keyword ignoring ASCII case, without trimming it)."""
    if tag == "input" and (attr_dict.get("type") or "").lower() == "hidden":
        return False
    return tag in _DRAWS_ITS_OWN_BOX


# The literal whitespace characters a markup pretty-printer/renderer can
# actually emit as structural formatting noise: source indentation (a run of
# spaces/tabs) or a newline between two tags, plus the "\r" half of a "\r\n"
# line ending. Used by _is_formatting_whitespace below (#444) to tell that
# apart from a non-ASCII space character like "\xa0" (the result of decoding
# "&nbsp;"/"&#160;" — HTMLParser's default convert_charrefs=True resolves
# these into plain str.isspace()-true characters before handle_data ever
# sees them, so handle_entityref/handle_charref never fire for ordinary body
# text and can't be used as the signal instead): no renderer or
# hand-formatter has a reason to emit a non-breaking space as indentation,
# so its presence means a human actually typed it. Deliberately excludes
# "\v"/"\f" (vertical tab / form feed) despite both being ASCII and
# str.isspace()-true: no pretty-printer emits either as structural
# whitespace either — the same "nothing legitimate produces this" reasoning
# that justifies treating "\xa0" as authored applies to these too (PR #772
# QA round 1, finding 2), so a resumed segment whose only trailing content
# is a genuinely-typed "\v"/"\f" (e.g. pasted from a terminal) must also
# survive rather than being silently dropped as if it were noise.
_ASCII_FORMATTING_WHITESPACE = " \t\n\r"


def _is_formatting_whitespace(text: str) -> bool:
    """True for a non-empty string made up only of the plain ASCII
    whitespace characters a pretty-printer/renderer would emit as
    structural noise — False for text.strip() == "" text that still
    contains something else (e.g. "&nbsp;"'s decoded "\\xa0", or a stray
    "\\v"/"\\f"), which is real, if invisible, authored content instead
    (#444)."""
    return text != "" and all(c in _ASCII_FORMATTING_WHITESPACE for c in text)


def _without_line_break_edge(text: str, *, leading: bool) -> str:
    """`text` without its leading (or trailing) run of ASCII formatting whitespace, when
    that run holds a line break; unchanged otherwise."""
    stripped = (
        text.lstrip(_ASCII_FORMATTING_WHITESPACE)
        if leading
        else text.rstrip(_ASCII_FORMATTING_WHITESPACE)
    )
    edge = text[: len(text) - len(stripped)] if leading else text[len(stripped) :]
    return stripped if "\n" in edge else text


def _without_leading_padding(runs: list[Run | Image]) -> list[Run | Image]:
    """`runs` without the formatting whitespace in front of their first content
    when that whitespace holds a line break, for a segment whose content a hidden
    boundary preceded (#1710): `- <!-- c -->\n  item` renders `<li>\n<!-- c
    -->\nitem`, whose leading breaks became two empty bullets. The whitespace can
    span runs — an inline tag or an image flushes what came before it — and the
    content can be anything that isn't formatting whitespace: text, an image, a
    `<br>`'s "\v" (PR #1726 QA rounds 2 and 3). Unchanged when there is no
    content at all (a spacer paragraph keeps its whitespace), or the whitespace
    holds no line break: an authored space stays, and so does an "&nbsp;", which
    isn't ASCII formatting whitespace (#444)."""
    first = 0
    while (
        first < len(runs)
        and isinstance(run := runs[first], Run)
        and _is_formatting_whitespace(run.text)
    ):
        first += 1
    if first == len(runs):
        return runs
    head = runs[first]
    head_text = head.text if isinstance(head, Run) else ""
    stripped = head_text.lstrip(_ASCII_FORMATTING_WHITESPACE)
    edge = (
        "".join(r.text for r in runs[:first] if isinstance(r, Run))
        + head_text[: len(head_text) - len(stripped)]
    )
    if "\n" not in edge:
        return runs
    rest = runs[first + 1 :]
    if isinstance(head, Run):
        return [replace(head, text=stripped), *rest]
    return [head, *rest]


def _without_trailing_line_break(runs: list[Run | Image]) -> list[Run | Image]:
    """`runs` without whitespace holding a line break at their end, a run left empty
    dropped. For text already flushed into runs by an inline end tag, which
    _AstParser._trim_source_line_break can't reach: `<a href>\\n  link\\n</a>\\n</div>`
    ends in "link\\n" (PR #1400 QA round 1). Returns new Run objects."""
    runs = list(runs)
    while runs and isinstance(runs[-1], Run):
        text = runs[-1].text
        trimmed = _without_line_break_edge(text, leading=False)
        if trimmed == text:
            break
        if trimmed:
            runs[-1] = replace(runs[-1], text=trimmed)
            break
        runs.pop()
    return runs


def _without_line_break_edges(
    runs: list[Run | Image], *, keep_indent: bool = False
) -> list[Run | Image]:
    """`runs` without the formatting whitespace at either end of their text when that
    whitespace holds a line break (#1229): pretty-printed HTML writes `<p>\\n  Hello\\n</p>`,
    a browser shows "Hello", and each "\\n" left in a block's text reaches the Docs API
    as a paragraph break, an empty paragraph (a bulleted one in an `<li>`). A line break
    is "\\n": html_to_ast normalizes CRLF and CR to it first. Each edge is read across
    runs, since an inline tag flushes the text before it into a run of its own
    (`<h2>\\n  <a>link</a>\\n</h2>`), and goes whole, its spaces with its line break.
    With keep_indent (bare text, whose lines are paragraphs) the leading edge goes only
    through its last line break, so the first line keeps its indentation as the others
    do. An edge holding no line break stays: an authored space, and an "&nbsp;" or a
    <br>'s "\\v", which aren't ASCII formatting whitespace (#402, #444). An image is
    content. Runs that are nothing but formatting whitespace holding a line break come
    back empty. Returns new Run objects; the caller's are never changed."""
    return _without_line_break_edge_runs(
        _without_line_break_edge_runs(runs, leading=True, keep_indent=keep_indent),
        leading=False,
        keep_indent=False,
    )


def _last_line_break_end(text: str) -> int:
    """The offset just past the last line break in `text`, or -1 if none."""
    last = text.rfind("\n")
    return last + 1 if last != -1 else -1


def _without_line_break_edge_runs(
    runs: list[Run | Image], *, leading: bool, keep_indent: bool
) -> list[Run | Image]:
    """One side of _without_line_break_edges: the runs at that end that are nothing but
    formatting whitespace, plus the edge of the first run with content, dropped together
    when together they hold a line break; with keep_indent, on the leading side, only
    through the last line break."""
    n = len(runs)
    i = 0
    # Leading side only: the run and offset just past the edge's last line break.
    cut: tuple[int, int] | None = None
    has_break = False
    while i < n:
        index = i if leading else n - 1 - i
        run = runs[index]
        if not (isinstance(run, Run) and _is_formatting_whitespace(run.text)):
            break
        end = _last_line_break_end(run.text)
        if end != -1:
            has_break = True
            cut = (index, end)
        i += 1
    if i == n:
        return [] if has_break else runs
    index = i if leading else n - 1 - i
    boundary = runs[index]
    if isinstance(boundary, Run):
        text = boundary.text
        kept = (
            text.lstrip(_ASCII_FORMATTING_WHITESPACE)
            if leading
            else text.rstrip(_ASCII_FORMATTING_WHITESPACE)
        )
        edge = text[: len(text) - len(kept)] if leading else text[len(kept) :]
        end = _last_line_break_end(edge)
        if end != -1:
            has_break = True
            cut = (index, end)
        boundary = replace(boundary, text=kept)
    if not has_break:
        return runs
    if not leading:
        return [*runs[:index], boundary]
    if keep_indent and cut is not None:
        # Keep the indentation after the last line break, which may sit in the runs
        # that follow it (each a run of formatting whitespace) and in the boundary.
        at, offset = cut
        head = runs[at]
        assert isinstance(head, Run)
        rest = head.text[offset:]
        return [*([replace(head, text=rest)] if rest else []), *runs[at + 1 :]]
    return [boundary, *runs[index + 1 :]]


def _is_resumed_authored_whitespace(resumed: bool, runs: list[Run | Image], raw_text: str) -> bool:
    """True when a resumed block's segment is non-empty and its full,
    unstripped text is whitespace-only per str.strip() but not made up
    solely of _ASCII_FORMATTING_WHITESPACE characters — i.e. it contains
    something like the decoded "\\xa0" from an authored "&nbsp;" that no
    markup pretty-printer/renderer would emit as indentation noise (#444).
    Shared by _emit_block_node and the <pre> close-tag handler's own
    parallel fresh/resumed whitespace check so the two definitions can't
    drift out of sync the way #417 was filed to prevent for block-open
    state (PR #772 QA round 1, finding 3)."""
    return resumed and bool(runs) and not _is_formatting_whitespace(raw_text)


def _strip_formatting_whitespace(runs: list[Run | Image]) -> list[Run | Image]:
    """Remove _ASCII_FORMATTING_WHITESPACE characters from each Run's text
    in a resumed segment being preserved for its genuinely-authored content
    (#444's _is_resumed_authored_whitespace case). Without this, an
    incidental newline sitting next to the authored content — e.g. the
    indentation between a nested list's closing tag and the "&nbsp;" that
    follows it — would still reach the Docs API as literal inserted text:
    the API splits on any "\\n" into a new paragraph regardless of styling
    (#719), producing a spurious extra paragraph for exactly the segment
    this fix was meant to preserve cleanly (PR #772 QA round 1, finding 1).
    Only ever called on a segment already confirmed non-empty and
    whitespace-only-but-authored, so it can never strip a run down to
    nothing without also having something authored left in a sibling run —
    a Run that does strip down to empty is dropped outright, mirroring
    _flush_run's own refusal to create an empty Run. Image entries pass
    through untouched."""
    result: list[Run | Image] = []
    for r in runs:
        if isinstance(r, Image):
            result.append(r)
            continue
        stripped = "".join(c for c in r.text if c not in _ASCII_FORMATTING_WHITESPACE)
        if stripped:
            result.append(replace(r, text=stripped))
    return result


class _LineBreak(str):
    """The break a <br> puts in the run buffer, told apart from source text so trimming
    source whitespace before a block (_interrupt_open_block) never removes it. It's
    "\\v" (#1117, #1091), the line break the Docs API keeps inside one paragraph, like
    Shift+Enter; a "\\n" would start a new paragraph. Inside <pre> it's "\\n", the
    code's own line break, which the emitter turns into "\\v" for the whole block."""


# What an Image stands for in _collapse_soft_breaks' joined text: content, never
# whitespace and never a line break.
_IMAGE_PLACEHOLDER = "￼"


def _soft_break_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each stretch of _ASCII_FORMATTING_WHITESPACE holding a "\\n" in
    `text` (#1093), in order. Each "\\n" is widened over the whitespace on both sides;
    the next search starts where a stretch ends, and a stretch's left edge never moves
    past the content ending the one before, so every character is read a bounded number
    of times (a regex here backtracked quadratically on a long run of spaces, PR #1356
    QA round 1)."""
    spans = []
    pos = text.find("\n")
    while pos != -1:
        start = pos
        while start > 0 and text[start - 1] in _ASCII_FORMATTING_WHITESPACE:
            start -= 1
        end = pos + 1
        while end < len(text) and text[end] in _ASCII_FORMATTING_WHITESPACE:
            end += 1
        spans.append((start, end))
        pos = text.find("\n", end)
    return spans


def _break_adjacent_whitespace_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each stretch of _ASCII_FORMATTING_WHITESPACE that touches a
    "\\v" without holding a "\\n" (#1551): a browser collapses the spaces beside a
    line break, and the soft-break pass above already handles the "\\n"-holding
    stretches, so those are left to it. One pass, bounded reads per character."""
    spans = []
    pos = 0
    n = len(text)
    while pos < n:
        if text[pos] in _ASCII_FORMATTING_WHITESPACE:
            start = pos
            while pos < n and text[pos] in _ASCII_FORMATTING_WHITESPACE:
                pos += 1
            beside_break = (start > 0 and text[start - 1] == "\v") or (
                pos < n and text[pos] == "\v"
            )
            if beside_break and "\n" not in text[start:pos]:
                spans.append((start, pos))
        else:
            pos += 1
    return spans


def _collapse_soft_breaks(
    runs: list[Run | Image], *, beside_break: bool = True
) -> list[Run | Image]:
    """`runs` with each source line break inside the text written as a browser shows it
    (#1093): the whitespace around it becomes one space, or nothing next to a <br>'s
    "\\v", which already breaks the line. Only ASCII formatting whitespace collapses, so
    an authored "&nbsp;" stays. The stretch's space goes in the run where it starts.

    A stretch at either end of the text is left as it is: _emit_block_node drops the
    edges after this runs (_without_line_break_edges, #1229), and the trimming rules for
    a segment's edges (#402, #444, #1116) decide what reaches here. So is <pre> text, whose line breaks are
    the code's, and a table cell's, which is #1221's. Returns new Run objects; the
    caller's are never changed.

    The "\v"-adjacent pass is the block path's (#1551); a caption asks for it back
    off (beside_break=False): a caption's <pre> writes its code line breaks "\v" too
    (see handle_data — the caption path collapses "\n"s, so the code's own breaks
    can't ride through as them), and the pass can't tell those from a <br>'s, so it
    stripped each code line's leading indentation (#1587 review). A caption's own
    <br> keeps the spaces beside it instead, as it always had."""
    texts = [r.text if isinstance(r, Run) else _IMAGE_PLACEHOLDER for r in runs]
    joined = "".join(texts)
    if "\n" not in joined and "\v" not in joined:
        return runs
    edits: list[tuple[int, int, str]] = []
    for start, end in _soft_break_spans(joined):
        if start == 0 or end == len(joined):
            continue
        at_line_break = joined[start - 1] == "\v" or joined[end] == "\v"
        edits.append((start, end, "" if at_line_break else " "))
    if beside_break:
        for start, end in _break_adjacent_whitespace_spans(joined):
            # A "\v"-adjacent stretch never holds a "\n" (that pass excludes
            # them), so it can never overlap a "\n" span above — no overlap
            # check scans `edits` per stretch, which made K breaks cost O(K²)
            # (#1551 review).
            if start == 0 or end == len(joined):
                continue
            edits.append((start, end, ""))
    if not edits:
        return runs
    edits.sort()
    result: list[Run | Image] = []
    run_start = 0
    # The edits are sorted and don't overlap, so their ends are sorted too: `first` only
    # moves forward, and each run reads only the edits overlapping it (PR #1356 QA round 1).
    first = 0
    for run, text in zip(runs, texts, strict=True):
        run_end = run_start + len(text)
        if isinstance(run, Image):
            result.append(run)
            run_start = run_end
            continue
        while first < len(edits) and edits[first][1] <= run_start:
            first += 1
        pieces = []
        pos = run_start
        i = first
        while i < len(edits) and edits[i][0] < run_end:
            start, end, replacement = edits[i]
            pieces.append(joined[pos : max(start, run_start)])
            if start >= run_start:
                pieces.append(replacement)
            pos = min(end, run_end)
            i += 1
        pieces.append(joined[pos:run_end])
        new_text = "".join(pieces)
        if new_text:
            result.append(replace(run, text=new_text))
        run_start = run_end
    return result


def _strip_leading_run_break(text: str) -> str:
    """`text` without the line break that follows a task-list marker (#1551
    review): a source line break with its indentation — the soft-break collapse
    reads the break as the marker's own following space, so the item's text
    starts after it, exactly as develop's post-collapse strip left it — or a
    <br>'s "\v", which draws no line of the item's own. A whitespace stretch
    holding no break keeps: it is the item's own spacing, not one."""
    i = 0
    while i < len(text) and text[i] in _ASCII_FORMATTING_WHITESPACE:
        i += 1
    if i and ("\n" in text[:i] or text[i : i + 1] == "\v"):
        text = text[i:]
    if text.startswith("\v"):
        text = text[1:]
    return text


def _has_text_after(runs: list[Run | Image], offset: int) -> bool:
    """Whether anything a reader sees as text follows `offset` in `runs[0]`'s text,
    there or in a later run: an image, or a character that is neither formatting
    whitespace nor a line break "\\v" (#1699)."""
    for i, run in enumerate(runs):
        if isinstance(run, Image):
            return True
        text = run.text[offset:] if i == 0 else run.text
        if any(c != "\v" and c not in _ASCII_FORMATTING_WHITESPACE for c in text):
            return True
    return False


def _take_task_list_marker(runs: list[Run | Image]) -> tuple[list[Run | Image], bool | None]:
    """Strip a fresh <li>'s leading task-list marker, as markdown-it writes it
    (#1551): one of _TASK_LIST_MARKERS — or one of _TASK_LIST_MARKER_BASES
    whose following space is a line break, as a Markdown "- [ ]" with its text
    on the next line arrives — plus the break that follows it, which draws no
    line: a <br>, or the source line break that reads as the marker's own
    space. Called before the soft-break collapse, whose "\v"-adjacent whitespace
    pass would otherwise eat the marker's trailing space beside that <br>.
    An image can never be the first child here in practice (markdown always wraps
    a bare "![]()" in its own <p>, never mixes it as literal leading text before a
    checkbox marker) but the isinstance guard keeps this robust regardless."""
    checked = None
    if runs and isinstance(runs[0], Run):
        marker = _strips_task_list_marker(runs[0].text)
        if marker in _TASK_LIST_MARKER_BASES and not _has_text_after(runs, len(marker)):
            # A base marker's line break reads as its following space only when
            # the item's text follows it (#1699): "[x]\n" with nothing after is
            # the literal text "[x]", as develop read it before #1587, not an
            # empty checked item.
            marker = None
        if marker is not None:
            checked = not marker.startswith("[ ]")
            runs[0].text = runs[0].text[len(marker) :]
            if not runs[0].text:
                runs.pop(0)
            if runs and isinstance(runs[0], Run):
                head = runs[0].text
                stripped = _strip_leading_run_break(head)
                if stripped != head:
                    runs[0].text = stripped
                    if not runs[0].text:
                        runs.pop(0)
    return runs, checked


def _has_content(runs: list[Run | Image]) -> bool:
    """True when `runs` hold something a reader sees: an image, text that isn't
    whitespace, or a line break "\\v", which draws a line though str.strip() strips it
    (PR #1356 QA rounds 2 and 3). The one emptiness test every branch of
    _emit_block_node uses. Whitespace-only text, an "&nbsp;" included, isn't content
    here: #402's and #444's rules decide whether such a segment is kept."""
    return any(isinstance(r, Image) or r.text.strip() or "\v" in r.text for r in runs)


def _drop_final_line_break(runs: list[Run | Image]) -> tuple[list[Run | Image], bool]:
    """`runs` without a "\\v" that ends them, ignoring formatting whitespace after it,
    and whether one was dropped. A browser draws no line for a <br> that ends a
    segment's text (at a block's end or right before a nested block), but Docs draws an
    empty line for a paragraph's final "\\v" (PR #1356 QA round 1). A segment left with
    nothing is still a line: _emit_block_node keeps it (round 3). Only one goes: `a<br><br>` keeps one empty line,
    as a browser shows. The whitespace after it stays here; _emit_block_node's edge
    trim drops it when it holds a line break (#1229). Returns new Run
    objects; the caller's are never changed."""
    for i in range(len(runs) - 1, -1, -1):
        run = runs[i]
        if isinstance(run, Image):
            return runs, False
        content = run.text.rstrip(_ASCII_FORMATTING_WHITESPACE)
        if not content:
            continue
        if not content.endswith("\v"):
            return runs, False
        new_text = content[:-1] + run.text[len(content) :]
        kept = [replace(run, text=new_text)] if new_text else []
        return [*runs[:i], *kept, *runs[i + 1 :]], True
    return runs, False


@dataclass
class _BlockFrame:
    outer_tag: str  # the interrupted block's own tag (li, p, h1-6)
    interrupted_by: str  # the tag whose matching close should restore this frame
    named_style: str | None  # the interrupted block's _block_named_style, if any
    # For a list interruption (interrupted_by in {"ol", "ul"}) only: the
    # depth of self._list_ordered *before* the interrupting list's own push
    # — the depth this frame should resume at once the interrupting list
    # (and anything nested inside it) has closed. ol/ul are the one category
    # HTML lets mismatch in practice (an <ol> closed by a stray </ul> or vice
    # versa, both closing the same visual construct), so _resume_interrupted_
    # block matches list interruptions by returning to this depth rather
    # than requiring the closing tag to equal interrupted_by exactly (#450).
    # None for every other interrupted_by category (table/pre/block-tag),
    # each of which has exactly one possible closing tag and so can't be
    # mismatched the same way.
    list_depth: int | None
    # The interrupted block's _block_lists: for an <li>, the lists enclosing that item,
    # which a block nested in the item reads through _list_item_fields (#1094).
    lists: tuple[tuple[bool, ...], tuple[int, ...]] = ((), ())
    # The interrupted block's _block_implicit, so a resumed implicit paragraph keeps
    # its source line breaks too.
    implicit: bool = False
    # The interrupted block's _block_anonymous, so a resumed anonymous paragraph
    # still counts as "no block of its own" for a later inline tag (#1404 review).
    anonymous: bool = False
    # The interrupted block was the parser's own top-level paragraph
    # (_open_top_level_paragraph), so its resumed segment picks its kind from its own
    # first text, as a fresh one does (PR #1802 QA round 2).
    top_level: bool = False


def _px_to_pt(value: str) -> float | None:
    """Parse a width attribute value to points. Skips percentages."""
    v = value.strip().lower().rstrip("px")
    try:
        return float(v) * 72 / 96
    except ValueError:
        return None


_CELL_ALIGNMENTS = {
    "left": "START",
    "start": "START",
    "center": "CENTER",
    "right": "END",
    "end": "END",
    "justify": "JUSTIFIED",
    # Vendor values that HTML copied from Chrome, Safari or Firefox (or an email) carries.
    "-webkit-left": "START",
    "-webkit-center": "CENTER",
    "-webkit-right": "END",
    "-moz-left": "START",
    "-moz-center": "CENTER",
    "-moz-right": "END",
}

_IMPORTANT = re.compile(r"!\s*important\s*$")

# How a browser reads an integer attribute (the HTML spec's rules for parsing integers):
# ASCII whitespace, an optional sign, then digits, ignoring what follows them.
_HTML_INTEGER = re.compile(r"[ \t\n\f\r]*([+-]?)([0-9]+)")
# Past int32 a browser ignores the attribute.
_HTML_INTEGER_MAX = 2**31 - 1


def _html_integer(value: str | None) -> int | None:
    """An <ol start> or <li value> as a browser reads it, or None when absent or invalid
    (#1118). Leading zeros don't count toward the size, and the length check keeps
    int() from raising on a number past Python's digit limit."""
    match = _HTML_INTEGER.match(value or "")
    if match is None:
        return None
    digits = match.group(2).lstrip("0") or "0"
    if len(digits) > len(str(_HTML_INTEGER_MAX)):
        return None
    number = int(match.group(1) + digits)
    return number if abs(number) <= _HTML_INTEGER_MAX else None


# Browsers clamp colspan at 1000 and rowspan at 65534 (the HTML td/th parsing
# rules). A Docs table never carries a span anywhere near either bound, and the
# emitter's phantom-set fill costs rowspan x colspan per cell (#1846), so the
# parse clamps both at the colspan bound.
_MAX_CELL_SPAN = 1000


def _cell_span(value: str | None) -> int:
    """A colspan/rowspan as a browser reads it: the attribute's integer clamped
    to 1.._MAX_CELL_SPAN, and 1 when absent or unparseable (#1846, #1853)."""
    number = _html_integer(value) or 1
    return min(max(1, number), _MAX_CELL_SPAN)


# The most grid slots (rows x columns, counting every slot a colspan or rowspan
# covers) one conversion's tables may take together, nested tables included
# (#1858). The emitter inserts that many Docs cells and walks every slot to map
# them, so a grid past this, which a few kilobytes of spans can build, is
# refused before the Doc is touched. Counted across the document, not per
# table, or many tables just under it add up to the same work (PR #1876 QA
# round 1).
_MAX_GRID_CELLS = 50_000


class TableTooLargeError(ValueError):
    """Tables whose grids are over _MAX_GRID_CELLS (#1858), one table or all of
    a document's together: the caller's content, not a bug, so the conversion's
    caller reports it without a traceback."""


@dataclass
class _GridBudget:
    """The grid slots one conversion's tables have taken so far (#1858), shared
    by every table the parser builds, nested ones included."""

    used: int = 0


def _check_grid(table_slots: int, used: int, rows: int, columns: int | None) -> None:
    """Refuse a table whose `table_slots` (so far) are over _MAX_GRID_CELLS alone,
    or together with the `used` slots of the tables built before it."""
    if table_slots > _MAX_GRID_CELLS:
        shape = f"{rows} rows by {columns} columns" if columns else f"{rows} rows"
        raise TableTooLargeError(
            f"A table of {shape}, counting the cells its colspan and rowspan "
            f"attributes cover, is over the limit of {_MAX_GRID_CELLS:,} cells "
            "for one table."
        )
    if used + table_slots > _MAX_GRID_CELLS:
        raise TableTooLargeError(
            "The tables in this content, counting the cells their colspan and "
            f"rowspan attributes cover, are over the limit of {_MAX_GRID_CELLS:,} "
            "cells for one document together."
        )


def _grid_rows(rows: list[Row], budget: _GridBudget | None = None) -> list[Row]:
    """The table's rows placed on a grid as a browser places them (the HTML table
    model), each row padded to the table's width (#1858), so the emitter's
    phantom-set walk maps every Docs cell to an AST cell:

    - a rowspan stops at the table's last row, so mergeTableCells never names a
      row the table doesn't have;
    - a colspan stops at a slot an earlier row's rowspan already covers, where a
      browser would overlap the two cells and Docs can't;
    - a row with fewer slots than the widest (a short row, or a row a rowspan
      pushed wider) gets empty 1x1 cells after its own, where a browser draws
      none, since a Docs row has a cell in every column.

    Refuses (TableTooLargeError) a grid over _MAX_GRID_CELLS, alone or with the
    slots `budget` says earlier tables took, counting as it places, so the work
    done before the refusal stays within that bound too; adds the table's slots,
    padding included, to `budget`. Cells whose spans change, and rows that change,
    are new objects; the rest are the builder's own."""
    used = budget.used if budget is not None else 0
    n = len(rows)
    # Slots in later rows that an earlier row's rowspan covers, per row.
    covered: list[set[int]] = [set() for _ in range(n)]
    placed: list[tuple[list[Cell], bool]] = []
    slots = 0
    width = 0
    for r, row in enumerate(rows):
        row_covered = covered[r]
        col = 0
        cells: list[Cell] = []
        changed = False
        for cell in row.cells:
            while col in row_covered:
                col += 1
            colspan = 1
            while colspan < cell.colspan and col + colspan not in row_covered:
                colspan += 1
                _check_grid(slots + colspan, used, n, None)
            rowspan = min(cell.rowspan, n - r)
            slots += rowspan * colspan
            width = max(width, col + colspan)
            _check_grid(max(slots, n * width), used, n, width)
            for dr in range(1, rowspan):
                covered[r + dr].update(range(col, col + colspan))
            if (colspan, rowspan) != (cell.colspan, cell.rowspan):
                cell = replace(cell, colspan=colspan, rowspan=rowspan)
                changed = True
            cells.append(cell)
            col += colspan
        placed.append((cells, changed))
    out: list[Row] = []
    for r, (row, (cells, changed)) in enumerate(zip(rows, placed, strict=True)):
        taken = len(covered[r]) + sum(cell.colspan for cell in cells)
        if taken == width and not changed:
            out.append(row)
            continue
        padding = [Cell(children=[]) for _ in range(width - taken)]
        out.append(replace(row, cells=cells + padding))
    if budget is not None:
        budget.used = used + n * width
    return out


@dataclass
class _OrderedList:
    """What numbers an <ol>'s items (#1118): its attributes, and each item built so
    far with its <li value>."""

    start: int | None
    reversed: bool
    items: list[tuple[BulletItem, int | None]] = field(default_factory=list)

    def assign_numbers(self) -> None:
        """Give each item the number a browser shows, unless that's 1, 2, 3."""
        step = -1 if self.reversed else 1
        number = self.start
        if number is None:
            number = len(self.items) if self.reversed else 1
        numbers = []
        for _, value in self.items:
            number = number if value is None else value
            numbers.append(number)
            number += step
        if numbers == list(range(1, len(numbers) + 1)):
            return
        for (item, _), item_number in zip(self.items, numbers, strict=True):
            item.number = item_number


_TABLE_SECTIONS = ("thead", "tbody", "tfoot")


def _text_align(attr_dict: dict) -> str | None:
    """An element's own style text-align as a Docs paragraph alignment, or None, resolved
    as CSS does (_css_value): `text-align:right; text-align:bogus` is right, since we
    can only map a valid value."""
    return _css_value(attr_dict, "text-align", _CELL_ALIGNMENTS.get)


def _cell_alignment(attr_dict: dict, *, align_attribute: bool = True) -> str | None:
    """The horizontal alignment an element gives its cells, as a Docs paragraph
    alignment (#1095), or None. Used for a <td>/<th> and for what a cell inherits
    from its <tr>, <thead>/<tbody>/<tfoot> or <table> (_TableBuilder.inherited_alignment).

    Read from its style's text-align (what markdown-it writes for a GFM :--/:-:/--:
    column), else from the legacy align attribute, since CSS overrides a presentational
    attribute. A value we can't map sets nothing and falls through. align_attribute is
    False for <table>, whose align positions the table rather than its text."""
    alignment = _text_align(attr_dict)
    if alignment is None and align_attribute:
        alignment = _CELL_ALIGNMENTS.get((attr_dict.get("align") or "").strip().lower())
    return alignment


def _image_src(attr_dict: dict) -> str:
    """An <img>'s src with surrounding whitespace stripped, as a browser strips a
    URL attribute, or "" when it has none. Stripped here, once, so every consumer
    (ast.image_source_kind, the resolver, the fallback text) sees the same value:
    `src=" https://..."` was classified as a local path (PR #1310 QA round 2)."""
    return (attr_dict.get("src") or "").strip()


def _make_image(attr_dict: dict, src: str, link_url: str | None, character_style: dict) -> Image:
    """Build an Image node from an <img> tag's attributes. width/height are
    only ever present on raw HTML <img> tags (content_format="html") — plain
    markdown "![alt](src)" has no syntax for them, so they're None there.
    link_url is the enclosing <a href>, if any (markdown "[![alt](src)](url)",
    #977), and character_style the enclosing inline tags' style
    (_AstParser._character_style, #1475)."""
    return Image(
        src=src,
        alt=attr_dict.get("alt") or None,
        width=_px_to_pt(attr_dict.get("width") or ""),
        height=_px_to_pt(attr_dict.get("height") or ""),
        link_url=link_url,
        **character_style,
    )


class _AstParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._nodes: list[DocNode] = []
        # The grid slots this conversion's tables have taken (#1858).
        self._grid_budget = _GridBudget()

        # --- block context ---
        self._block_tag: str | None = None  # current block tag (h1-h6, p, li, pre)
        # True once the current self._block_tag was restored by
        # _resume_interrupted_block rather than freshly opened. A resumed
        # block's own flush is only meant to capture optional *trailing*
        # content after the nested construct that interrupted it — the
        # block's real content, if any, was already emitted at interrupt
        # time. See self._block_had_unsupported_content for how an empty
        # flush's preserve-or-drop decision (#401) is actually made.
        self._block_resumed = False
        self._block_implicit = False  # see _open_block
        self._block_anonymous = False  # see _open_block
        self._block_top_level = False  # see _open_top_level_paragraph
        self._block_kind_pending = False  # see _resume_interrupted_block
        # True while the last content of the current segment is a <br>: only then does
        # _emit_block_node drop a final "\v", so an authored "\v" character stays
        # (PR #772). Per-segment, reset by _open_block.
        self._ends_with_line_break = False
        # True once the current segment has held a <br>: a segment that did is never
        # discarded, since a browser draws a line for it (PR #1356 QA round 3).
        # Per-segment, reset by _open_block.
        self._segment_had_line_break = False
        # True while the segment about to be flushed ends at a boundary the parser
        # drew inside it, so the source whitespace after that boundary is padding,
        # not the block's content: a transparent `</p>` in a list item (#1111), or a
        # hidden element's end — an HTML comment, `<script>`/`<style>` block, or an
        # element with hidden/display:none — where a browser shows nothing for the
        # element or the line break markdown-it writes after it (#1619). Makes
        # _flush_pending_runs trim that padding, one shot. Per-segment state, so
        # _open_block resets it along with the rest.
        self._trailing_padding = False
        # The run the arming flush put in _pending_runs at that boundary, if it
        # flushed one (#1703): the only run the armed edge trims may reach, and
        # only while it is still the segment's last kept run. A run flushed by
        # something else — an inline end tag, like `<code>a </code>` right
        # before the comment — keeps its authored whitespace edge. Per-segment
        # state, reset by _open_block, cleared with the arm it belongs to.
        self._padding_edge_run = None
        # True when an arm saw buffered text it did not flush (#1703): the
        # boundary then fell inside the segment's own run, and the whitespace
        # that run gained after it is the boundary's padding — the run grows
        # pre-boundary text and post-boundary padding into one. An arm that saw
        # an empty buffer (the text was flushed by an inline end tag) never
        # sets it: that run's trailing edge predates the boundary and stays.
        self._padding_edge_shared = False
        # True once visible content followed the armed boundary (#1710): the
        # block no longer ends at the boundary, so the trim keeps every
        # authored edge and takes only the source line break that ends the
        # segment. Per-segment state, reset by _open_block, cleared with the arm.
        self._padding_after_content = False
        # True when a hidden boundary came before any of the segment's content —
        # nothing but formatting whitespace preceded it (#1710) — so the source
        # whitespace in front of the segment's first content is padding around
        # that boundary: _flush_pending_runs drops a leading edge of it that holds
        # a line break. Per-segment state, reset by _open_block.
        self._padding_leads_segment = False
        # True once the current list-item segment's first transparent `<p>` (#1111)
        # has opened: only that first paragraph stays transparent, so a second
        # `<p>` interrupts the item even when the first one's runs are still all
        # whitespace (#1703). Per-segment state, reset by _open_block.
        self._li_had_transparent_p = False
        # True once some construct inside the current block's current segment
        # (since it was last freshly opened or resumed) was silently dropped
        # instead of contributing a run — an unsupported void element like
        # <img>, an <hr> inside <pre>, or any other unrecognized tag with no text of
        # its own (see the generic inline-element fallthrough below). Reset
        # every time a new segment begins (fresh open or resume) so it always
        # reflects only the segment about to be flushed. This is the signal
        # _emit_block_node's preserve_if_empty is keyed on: an empty flush is
        # worth preserving (#401) exactly when something was actually dropped
        # to produce it, not merely because the segment never had any content
        # to begin with. A fresh <li> doesn't consult it: an item is a bullet
        # even with no content (#1075).
        self._block_had_unsupported_content = False
        self._list_ordered: list[bool] = []  # stack: True=ol, False=ul
        # Whether an <li> has opened in each open list, pushed and popped with
        # _list_ordered: a list's first item is the one no earlier <li> opened in
        # it (#1414).
        self._list_seen_item: list[bool] = []
        # Each <ol> by list id, numbered once every item is known (#1118).
        self._ordered_lists: dict[int, _OrderedList] = {}
        # The open <li>'s value attribute.
        self._li_value: int | None = None
        # Ids of the open lists, pushed and popped with _list_ordered: each <ol>/<ul>
        # gets a fresh one, so two adjacent lists stay distinguishable (#1241).
        self._list_ids: list[int] = []
        self._list_count = 0
        # The open lists as the current block segment began (_open_block): an <li>
        # left unclosed until </ul> is flushed after the pop, so _make_bullet_item
        # reads this instead of the live stack (#1241).
        self._block_lists: tuple[tuple[bool, ...], tuple[int, ...]] = ((), ())
        # The level of a heading that is a list item's own content ("<li><h1>"), which
        # makes the item a bulleted heading (#1094). Per-segment, like the fields
        # _open_block resets.
        self._li_heading_level: int | None = None
        # True while the segment about to be flushed is a fresh <li> that is the
        # first item of an open <ul> — no earlier <li> opened in that list, and the
        # list is unordered (#1414). Only such an item can be the styled block it
        # wraps (see _interrupt_open_block); every other <li> keeps the empty
        # bullet #1075 gives it. Per-segment, reset by _open_block.
        self._block_li_first_ul_item = False
        # The tags of the open item headings, which outlive their segment: a nested
        # block can interrupt the item before the heading's </hN>, which must still be
        # consumed here rather than reach the inline end-tag path and decrement
        # _tag_depth, which its start tag never incremented (PR #1301 QA round 1).
        self._li_heading_tags: list[str] = []
        self._in_pre = False  # inside <pre>; text is literal, runs get font_family
        # True from a <pre> or <listing> start tag until the next token, in the body, a
        # table cell or a caption: a browser's parser ignores one line break that is
        # that token (PR #1586 review, #1229), so `<pre>\ncode` has no empty first
        # line, while `<pre><code>\ncode` keeps it, as does `<xmp>`, which the rule
        # doesn't cover. Every token handler clears it; handle_data consumes it.
        self._pre_fresh = False

        # Ids of the open <blockquote> tags, outermost first (#476, #1098); its
        # length is the nesting depth. Read directly (via _blockquote_fields) at
        # the moment each leaf node is built, the same way _make_bullet_item
        # reads len(self._list_ordered) fresh rather than threading depth
        # through as a parameter — correct as long as this is only mutated in
        # handle_starttag/handle_endtag's own "blockquote" branches, which
        # bracket exactly the content that's actually inside the tag via the
        # existing _interrupt_open_block/_resume_interrupted_block machinery
        # (the same mechanism table/pre/ol/ul already use). Each <blockquote>
        # gets a fresh id, so two adjacent quotes stay distinguishable.
        self._blockquote_ids: list[int] = []
        self._blockquote_count = 0

        # Depth of open non-block tags (span, b, a, unrecognized tags, ...)
        # that reach the generic inline-element fallthrough below. Lets
        # handle_data tell genuinely bare top-level text (depth 0, e.g. plain
        # "hello world" with no wrapping tag at all — #343) apart from text
        # that's merely wrapped in an inline tag with no block ancestor (e.g.
        # "<span>no blocks</span>", depth 1) — the latter is intentionally
        # dropped (see test_inline_only_html_skips_batchupdate). Counts the open
        # elements with `counted` set, so it falls when an ancestor's end tag
        # closes one left open.
        self._tag_depth = 0

        # The open elements, outermost first (#1391), so an end tag closes the element
        # it names and everything opened inside it, as a browser's does, and an end tag
        # naming nothing open is ignored. _tag_depth, _container_depth and
        # _hidden_depth count flags on these entries. _open_index holds each end-tag
        # key's positions in the stack, and _scope_boundaries the positions of open
        # tables and cells, which an end tag outside the table structure can't close
        # past; both keep a lookup O(1), and every element is pushed and popped once.
        # An inline formatting tag opened with no block around it carries its
        # formatting on its own element (#1404), so the stack ends that style
        # exactly where the element ends.
        self._open_elements: list[_OpenElement] = []
        self._open_index: dict[str, list[int]] = {}
        self._scope_boundaries: list[int] = []
        # Open containers that hold their own text (_OpenElement.container_text).
        self._container_depth = 0
        # Open elements carrying element-recorded formatting (#1404): the count of
        # _open_elements entries with formatting set, so the run flush and the
        # end-tag pre-flush skip the bare side when none is open (the common case).
        self._bare_formatting_open = 0
        # The running union of that formatting, kept as each element is recorded
        # and popped (#1714) instead of a walk of the stack at every flush: the
        # open elements recording each field, by Run field name, and the
        # baselines recorded by open <sub>/<sup> elements, innermost last (the
        # innermost wins, as on the counter side). Elements pop innermost first,
        # so a popped baseline is always the last one here.
        self._bare_field_counts: dict[str, int] = dict.fromkeys(
            {name for name, _ in _INLINE_CHARACTER_STYLES.values()} - {"baseline_offset"}, 0
        )
        self._bare_baselines: list[str] = []
        # Segments a container-in-block element was opened in, so an end tag in a
        # later segment (a nested block inside it reopened the outer block) knows
        # the container's own content ended with that block (#1403).
        self._segment_epoch = 0
        # The open segment's visible size, kept as a running count (#1551): the
        # pending runs' text and images (_pending_visible) plus the buffered
        # pieces' (_buffer_visible), each added as it arrives and folded at each
        # flush, so _segment_visible_size() reads in O(1) where the old scan of
        # the whole segment made N containers in one block O(N²).
        self._pending_visible = 0
        self._buffer_visible = 0
        # The open segment's task-list-marker state (see _task_marker_head, #1551):
        # "empty" at the segment's start, "marker" while it holds nothing but a
        # marker and formatting whitespace, "other" once anything else arrived.
        self._segment_head = "empty"
        # How many <p>s a container closed are still waiting for their own end
        # tag (#1551): the text around the container is that paragraph's
        # continuation — it opens a block of its own (see handle_data) that the
        # pending </p> ends, as a browser's stray-</p> empty <p> draws the
        # boundary — and the inline tags the <p> holds stay live across it. A
        # count, not a flag (#1699): a split <p> inside another's container
        # closing first left the outer one's continuation without its state, and
        # its text was dropped. Each split element is counted once, when it
        # splits, and uncounted when it pops, whichever end tag pops it.
        self._p_splits_open = 0
        # Open hidden elements (_is_hidden): nothing inside one reaches the Doc.
        self._hidden_depth = 0

        # --- inline formatting stacks ---
        # The block-side state (#1404): what a formatting tag opened inside an open
        # block or table cell bumps, reset at every block boundary by
        # _close_dangling_inline_formatting — the leak guard for a tag left unclosed
        # at a boundary, where a browser would auto-close it. A tag opened with no
        # block around it records on its open element instead (see
        # _record_bare_formatting) and is untouched by that reset.
        self._bold_depth = 0
        self._italic_depth = 0
        self._underline_depth = 0
        self._strike_depth = 0
        self._mark_depth = 0
        # One entry per open <sub>/<sup>, innermost last (#1119).
        self._baseline_stack: list[str] = []
        self._code_depth = 0  # inline <code> nesting; ignored inside <pre>
        self._link_url: list[str] = []  # stack of href values
        # href values of <a> tags opened with no block or table cell around them.
        # Read wherever content such an <a> wraps keeps its link (#1404): the bare
        # top-level <img> branch (#977, "<a href><img></a>"), the in-block <img>
        # fallback, and every run _flush_run commits while the anchor is open — a
        # container's paragraph, a <p> of its own, a list item. Kept apart from
        # _link_url, the block-side stack that _close_dangling_inline_formatting
        # clears at block boundaries; bare links stop at table cells, which read
        # _link_url alone (see _run_style).
        self._bare_link_url: list[str] = []
        # One entry per open <a>: which of the two stacks above its start tag
        # pushed an href onto ("block" or "bare"), or None if it pushed nothing
        # (no href, e.g. <a name>). </a> pops only what its own start tag pushed,
        # so an href-less anchor nested in a linked one can't pop the outer
        # link (#994).
        self._anchor_pushes: list[str | None] = []

        # --- current run buffer ---
        self._run_buf: list[str] = []
        self._pending_runs: list[Run | Image] = []

        # --- table context ---
        self._table_depth = 0
        self._table_stack: list[_TableBuilder] = []
        # Line-break whitespace at the end of a table cell's text so far (#1073 QA):
        # see handle_data. Held as runs with the style and link it was typed under,
        # written once more content follows in the same segment of the cell, and
        # dropped if the segment ends first.
        self._cell_held_runs: list[Run] = []
        # Open <pre> tags inside a table cell, whose whitespace is never trimmed
        # and whose runs are code-styled (#1417), like a body <pre>'s.
        self._cell_pre_depth = 0
        # #1418: the cell's next text sits right after a nested table's </table>, so
        # its leading source spacing collapses at the start of the line that follows,
        # as a browser draws it (see handle_data). Cleared at a cell's start and end.
        self._cell_after_table = False

        # --- named block style (data-style on <p>) ---
        self._block_named_style: str | None = None

        # --- block-interruption stack ---
        # One entry per open block (of any kind — li, p, h1-6, pre) that a
        # nested construct (ul/ol, the outermost table, pre, another
        # _BLOCK_TAGS tag) interrupted mid-buffer. See _interrupt_open_block /
        # _resume_interrupted_block. Each entry records which tag would
        # legitimately end the interruption, so a close tag only ever pops
        # the frame it actually owns — malformed/mismatched HTML degrades
        # locally instead of a later, unrelated close tag popping (and
        # corrupting) a frame that isn't its own.
        self._block_stack: list[_BlockFrame] = []

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _record_bare_formatting(self, formatting: tuple[str, object]) -> None:
        """Record `formatting` on the inline element just opened (#1404): the element
        carries it for as long as it stays open, so the block boundaries a document
        opens inside the tag — each of which flushes runs and resets the live
        per-segment counters — can no longer end the style at the first one. The
        open-element stack ends it instead: the tag's own close pops the element,
        an outer element's close pops everything inside it (#1391), and
        _run_style keeps it out of table cells."""
        self._open_elements[-1].formatting = formatting
        self._bare_formatting_open += 1
        field_name, value = formatting
        if field_name == "baseline_offset":
            self._bare_baselines.append(str(value))
        else:
            self._bare_field_counts[field_name] += 1

    def _forget_bare_formatting(self, formatting: tuple[str, object]) -> None:
        """Take a popped element's recorded formatting out of the running union."""
        self._bare_formatting_open -= 1
        field_name, _ = formatting
        if field_name == "baseline_offset":
            self._bare_baselines.pop()
        else:
            self._bare_field_counts[field_name] -= 1

    def _popping_changes_bare_style(self, target: int) -> bool:
        """Whether popping every open element from `target` up changes the
        element-recorded style a run would take (#1714): a field whose every
        recording element pops, or a change of the innermost baseline. A nested
        `<b><b>` keeps bold when the inner one pops, so the text on either side
        of its close stays one run."""
        popped: dict[str, int] = {}
        for element in self._open_elements[target:]:
            if element.formatting is not None:
                field_name = element.formatting[0]
                popped[field_name] = popped.get(field_name, 0) + 1
        baselines = popped.pop("baseline_offset", 0)
        if any(self._bare_field_counts[name] == count for name, count in popped.items()):
            return True
        if baselines:
            left = self._bare_baselines[:-baselines]
            return (left[-1] if left else None) != self._bare_baselines[-1]
        return False

    def _flush_run(self):
        """Commit buffered text as a Run (if non-empty) to pending_runs."""
        text = "".join(self._run_buf)
        if not text:
            return
        self._run_buf = []
        run = Run(
            text=text,
            # An <a> opened with no block or cell around it pushed its href as a
            # bare link (#977); a run flushed while it is still open — the
            # paragraph of a block container it wraps, a <p> of its own, a list
            # item — keeps that link, the way the bare top-level <img> branch and
            # the in-block <img> fallback already do (#1404). Never inside a
            # table: like the element-recorded styles, a bare link stops at table
            # cells (see _run_style).
            link_url=(
                self._link_url[-1]
                if self._link_url
                else self._bare_link_url[-1]
                if self._bare_link_url and self._table_depth == 0
                else None
            ),
            **self._run_style(),
        )
        self._pending_runs.append(run)
        # The run an arm left in the buffer (#1703) is now a run of its own: the
        # armed trim reaches it by identity from here on, so the shared flag
        # can't outlive it and reach a later run (#1710).
        if self._padding_edge_shared:
            self._padding_edge_run = run
            self._padding_edge_shared = False
        # The running count moves with the text (#1551): the pieces' per-strip
        # contributions become the one whole-run strip the size formula reads
        # for pending runs, which can differ at the pieces' inner edges.
        self._pending_visible += _visible_len(text)
        self._buffer_visible = 0

    def _character_style(self) -> dict:
        """The character style of the inline tags open right now, as the Run/Image
        fields they share: a run of text takes it, and so does an image in the same
        span (#1475), which the emitter then sets explicitly rather than letting the
        image or its fallback text take whatever the character before it has."""
        return {
            "bold": True if self._bold_depth > 0 else None,
            "italic": True if self._italic_depth > 0 else None,
            "underline": True if self._underline_depth > 0 else None,
            "strikethrough": True if self._strike_depth > 0 else None,
            "background_color": RGBColor(*_MARK_RGB) if self._mark_depth > 0 else None,
            "baseline_offset": self._baseline_stack[-1] if self._baseline_stack else None,
            "font_family": (
                "Courier New"
                if (self._in_pre or self._cell_pre_depth > 0 or self._code_depth > 0)
                else None
            ),
        }

    def _run_style(self) -> dict:
        """_character_style with the formatting an inline tag opened with no block
        around it recorded on its open element unioned in (#1404): a run in a block
        the tag wraps keeps the tag's style across the block boundaries inside it,
        which the live counters — whose values _character_style reads — reset at
        every boundary. The counters keep precedence where both apply (the
        innermost open baseline wins in either system)."""
        style = self._character_style()
        # None of the element-recorded style reaches inside a table: an element
        # opened outside a cell sits below the cell on the stack, and a browser's
        # active formatting stops at the table's structure the same way
        # (`<table><tr><b><td>x</td></b></tr></table>` leaves the cell plain), so
        # a table's runs read only what its own cells opened, on the counters.
        if not self._bare_formatting_open or self._table_depth:
            return style
        for field_name, count in self._bare_field_counts.items():
            if count and style[field_name] is None:
                # A copy, so no two runs share the one RGBColor in the mapping.
                style[field_name] = copy.copy(_BARE_FIELD_VALUES[field_name])
        if self._bare_baselines and style["baseline_offset"] is None:
            style["baseline_offset"] = self._bare_baselines[-1]
        return style

    def _flush_pending_runs(self) -> list[Run | Image]:
        self._flush_run()
        runs, self._pending_runs = self._pending_runs, []
        if self._trailing_padding:
            # The segment ends at a boundary the parser drew inside it (#1111's
            # transparent `</p>`, #1619's hidden element), so the source padding
            # that followed that boundary is not the block's content. Tight items
            # never see it, so trim it here rather than handing `['a', '\n']` to
            # the emitter. _is_formatting_whitespace, not str.strip(): an authored
            # "&nbsp;" is a deliberate spacer and stays (#402's fresh-`<p>` rule,
            # which this item's text may still have arrived through).
            #
            # A fresh `<p>` holding nothing but that padding keeps it (#1625
            # review): `<p> <!-- spacer --> </p>` is a blank spacer paragraph,
            # as `<p> </p>` is — the #402 fresh-`<p>` rule again,
            # unconditional on preserve_if_empty. The pop would empty it, so
            # the whole trim stands aside while the runs strip to nothing and
            # the block is a freshly-closed `<p>`, and the paragraph survives.
            if not (
                self._block_tag == "p"
                and not self._block_resumed
                and runs
                and all(isinstance(r, Run) and _is_formatting_whitespace(r.text) for r in runs)
            ):
                # Content after the boundary (#1710, _note_content): the block no
                # longer ends there, so the trim keeps every authored edge —
                # `<p>a<!-- c -->b </p>` keeps `ab `, a code or link run after
                # the comment its trailing space — and takes only the source
                # line break that ends the segment, which markdown-it writes
                # before `</li>`: `- <!-- c -->x` would otherwise keep `x\n`,
                # and an item's "\n" is a paragraph break, an empty bullet.
                after_content = self._padding_after_content
                while (
                    runs
                    and isinstance(runs[-1], Run)
                    and (
                        not _without_line_break_edge(runs[-1].text, leading=False)
                        if after_content
                        else _is_formatting_whitespace(runs[-1].text)
                    )
                ):
                    runs.pop()
                # The padding can also be the trailing edge of a run with
                # content (#1625 review): `item ` before the comment flushed on
                # its own — it ends in whitespace — and neither the pop
                # (whole-run) nor the line-break trim (an edge holding a
                # break) reached its trailing space. That strip reaches only
                # the edge run (#1703): the run the arming flush isolated at
                # the boundary, or the run the arm left in the buffer once it
                # was flushed (_flush_run), and only while it is still the
                # segment's last kept run. A styled run an inline end tag
                # flushed before the boundary — `<code>a </code>`, a linked
                # run — keeps its authored trailing space. Content after the
                # boundary cleared the edge run (#1710), so only the line-break
                # trim below reaches the last run then.
                #
                # A task-list marker keeps the space its check reads (#1625
                # review, #1703): `"[ ]\n"` and `"[ ] \n"` both trim to `"[ ] "`,
                # not to `"[ ]"`, which read as a plain bullet. Only where the
                # check runs, a fresh item's first run (#1710): a `[ ]` in a
                # paragraph or heading is text, and loses its padding.
                last = runs[-1] if runs else None
                if isinstance(last, Run):
                    if last is self._padding_edge_run:
                        trimmed = last.text.rstrip(_ASCII_FORMATTING_WHITESPACE)
                    else:
                        # A last run the arm never saw — flushed by an inline
                        # end tag before the boundary, or written after it —
                        # loses only a trailing line-break edge (#1625 review):
                        # `<li><b>c\n</b><!-- … -->\n<ul>` would otherwise keep
                        # `c\n`, and an item's "\n" is a paragraph break, an
                        # extra empty bullet.
                        trimmed = _without_line_break_edge(last.text, leading=False)
                    if trimmed != last.text:
                        if (
                            trimmed.rstrip(_ASCII_FORMATTING_WHITESPACE) in _TASK_LIST_MARKER_BASES
                            and len(runs) == 1
                            and self._block_tag == "li"
                            and not self._block_resumed
                        ):
                            trimmed = trimmed.rstrip(_ASCII_FORMATTING_WHITESPACE) + " "
                        runs[-1] = replace(last, text=trimmed)
            # One shot: it describes the padding right after that boundary, not
            # every flush for the rest of the document.
            self._trailing_padding = False
            self._padding_edge_run = None
            self._padding_edge_shared = False
            self._padding_after_content = False
        if self._padding_leads_segment:
            runs = _without_leading_padding(runs)
            self._padding_leads_segment = False
        return runs

    def _open_block(
        self,
        tag: str,
        *,
        resumed: bool,
        named_style: str | None,
        implicit: bool = False,
        anonymous: bool = False,
    ):
        """Reset every piece of per-segment block-open state together, in the
        one place all four sites that begin buffering a block's content route
        through: a fresh `_BLOCK_TAGS`/`pre` start tag, `_resume_interrupted_
        block`, and the implicit top-level paragraph opened for bare text
        (#343). Each of these fields used to be hand-duplicated at every
        call site — the actual root cause behind #417: `_block_had_
        unsupported_content` was forgotten at the implicit-paragraph site in
        round 1, then `_block_resumed` was forgotten at the very same site in
        round 2, because nothing forced the two sites' lists to stay in sync.
        Routing every site through this one setter makes omitting a field
        here structurally impossible instead of relying on each call site's
        own manual list matching the others going forward.
        """
        self._block_tag = tag
        self._block_resumed = resumed
        # Every segment opener is a new segment: a container-in-block element's mark
        # counts only the content of the segment its boundary lands in (#1403).
        self._segment_epoch += 1
        # True for the paragraph opened for bare top-level text (#343). Its source line
        # breaks stay paragraph breaks: text sent with no tags at all is plain lines,
        # not HTML to reflow, and a caller's line structure would vanish silently
        # (PR #1356 QA round 1).
        self._block_implicit = implicit
        # True for the paragraph the parser itself opens directly inside a container
        # or <blockquote> for content with no block of its own (_ANONYMOUS_BLOCK,
        # #1391) — as opposed to a real <div> start tag, which also routes through
        # here under the same "div" name. Like _block_implicit, it marks the block
        # as the parser's own construct, so an inline tag opened in it is bare-side
        # (#1404 review).
        self._block_anonymous = anonymous
        # Set by _open_top_level_paragraph and _resume_interrupted_block after this.
        self._block_top_level = False
        self._block_kind_pending = False
        self._ends_with_line_break = False
        self._segment_had_line_break = False
        self._block_had_unsupported_content = False
        self._block_named_style = named_style
        self._trailing_padding = False
        self._padding_edge_run = None
        self._padding_edge_shared = False
        self._padding_after_content = False
        self._padding_leads_segment = False
        self._li_had_transparent_p = False
        self._li_heading_level = None
        self._block_lists = (tuple(self._list_ordered), tuple(self._list_ids))
        # #1414: a fresh <li> that is the first item of an open <ul>. Computed from
        # the live stacks, since no list can have opened inside this item yet; a
        # resumed segment is never the item's first content, so it's False there.
        # handle_starttag marks the list as having seen its item right after this,
        # so the next <li> of the same list finds False here.
        self._block_li_first_ul_item = (
            tag == "li"
            and not resumed
            and bool(self._list_ordered)
            and not self._list_ordered[-1]
            and not self._list_seen_item[-1]
        )
        self._run_buf = []
        self._pending_runs = []
        # The running count and the marker state are per-segment with the buffers
        # (#1551); _open_block empties both, so they start from zero.
        self._pending_visible = 0
        self._buffer_visible = 0
        self._segment_head = "empty"

    def _push_element(self, element: _OpenElement) -> None:
        position = len(self._open_elements)
        self._open_elements.append(element)
        self._open_index.setdefault(_end_key(element.tag), []).append(position)
        if element.tag in _TABLE_SCOPE_TAGS:
            self._scope_boundaries.append(position)
        if element.hidden:
            self._hidden_depth += 1

    def _close_target(self, tag: str) -> int | None:
        """The stack position of the innermost open element an end tag for `tag`
        closes, or None when nothing that tag could close is open."""
        positions = self._open_index.get(_end_key(tag))
        if not positions:
            return None
        target = positions[-1]
        if (
            tag not in _TABLE_STRUCTURE_TAGS
            and self._scope_boundaries
            and self._scope_boundaries[-1] > target
        ):
            return None
        return target

    def _pop_elements(self, tag: str) -> list[_OpenElement] | None:
        """Pop the innermost open element an end tag for `tag` closes, and every element
        opened inside it, innermost first; None, popping nothing, when nothing that tag
        could close is open."""
        target = self._close_target(tag)
        if target is None:
            return None
        popped = []
        while len(self._open_elements) > target:
            element = self._open_elements.pop()
            self._open_index[_end_key(element.tag)].pop()
            if self._scope_boundaries and self._scope_boundaries[-1] == len(self._open_elements):
                self._scope_boundaries.pop()
            if element.hidden:
                self._hidden_depth -= 1
            if element.counted:
                self._tag_depth -= 1
            if element.container_text:
                self._container_depth -= 1
            if element.formatting is not None:
                self._forget_bare_formatting(element.formatting)
            popped.append(element)
        return popped

    def _close_implied_table_parts(self, tag: str) -> None:
        """Close the cell (for a <td>/<th>) or row (for a <tr> or table section) open in
        the innermost open table, if any, through the ordinary end-tag path."""
        table = next(
            (
                position
                for position in reversed(self._scope_boundaries)
                if self._open_elements[position].tag == "table"
            ),
            None,
        )
        if table is None:
            return
        for part in ("td", "th") if tag in ("td", "th") else ("tr",):
            positions = self._open_index.get(part)
            if positions and positions[-1] > table:
                self.handle_endtag(part)
                return

    def _in_block_container(self) -> bool:
        """Whether a block container that opened inside an open block (#1403) is
        still open *in that block's own segment* (#1551 review): a block tag
        inside it stays local to the container's stretch, where it would
        otherwise interrupt the outer block and split the item. A construct that
        interrupts the outer block — a nested list, table, quote or code block
        inside the container — ends the stretch: _interrupt_open_block cleared
        _block_tag, so the container's blocks open normally again and its nested
        <li> keeps its items, exactly as on develop. Also False with no block
        open at all: the container's element outlives the outer block's close,
        but its stretch died with it.

        The stretch is the container's own segment, not just any segment the
        container element survived into (#1587 review): the innermost
        container's stored epoch has to equal the current one. A block opened
        inside a construct that interrupted the outer block — a nested list's
        own <li>, a quote's <p> — sits in a later segment, so the container's
        keep-local rule no longer reaches it and the block keeps its own level
        and shape, as on develop."""
        if self._block_tag is None:
            return False
        for element in reversed(self._open_elements):
            if element.container_in_block is not None:
                _, epoch = element.container_in_block
                return epoch == self._segment_epoch
        return False

    def _in_text_content(self) -> bool:
        """Whether buffered text is being captured right now: an open block's, a
        table cell's, or a caption's — the one gate the start- and end-tag inline
        paths share, so the two can't drift (#1550 cleanup)."""
        return bool(
            self._block_tag
            or self._capturing_caption()
            or (self._table_depth >= 1 and self._table_stack and self._table_stack[-1].in_cell)
        )

    def _capturing_caption(self) -> bool:
        """True while the innermost open table's own <caption> is capturing text
        (#1402). The state lives on the table builder, as in_cell does, so it
        follows table nesting: a table nested inside a caption leaves the outer
        caption's capture armed but inert while the nested table is innermost,
        and the nested table's own <tr> never implies the outer </caption>.
        A browser's parser also leaves a caption open across a nested table;
        what such a caption's nested table renders as is deferred with #1402."""
        return (
            self._table_depth >= 1 and bool(self._table_stack) and self._table_stack[-1].in_caption
        )

    def _can_open_anonymous_block(self) -> bool:
        """True where content with no block of its own gets a paragraph (#1391): directly
        inside a container or a <blockquote>. Unlike the implicit paragraph for bare
        top-level text (#343), its source line breaks are soft breaks: this is HTML, not
        plain lines, and it opens for an inline tag too, not just for text.

        The continuation of a container-split <p> (#1551) counts too
        (#1587 review): while _p_splits_open holds — no block or table open —
        an inline tag, an <img> or text after the container opens the
        continuation block right there, where the text-only window lost the
        tag's own style and the link before the text arrived."""
        return (
            self._block_tag is None
            and self._table_depth == 0
            and not self._hidden_depth
            and (self._p_splits_open > 0 or bool(self._container_depth or self._blockquote_ids))
        )

    def _can_open_top_level_paragraph(self) -> bool:
        """True where content with no block of its own, and no container, quote or
        split <p> around it either (_can_open_anonymous_block), opens a paragraph
        of the parser's own: at the top level, outside any table (#343, #1795)."""
        return self._block_tag is None and self._table_depth == 0 and not self._hidden_depth

    def _open_top_level_paragraph(self) -> None:
        """Open the paragraph for top-level content with no block of its own (#1795).

        Inside an inline tag ("<b>Note:</b> the rest", "<span><br>x</span>") the
        content is HTML: it's the anonymous paragraph a container's own content gets
        (#1391), whose source line breaks are soft breaks and whose edges' formatting
        whitespace goes, as a browser draws it, and as create_doc's docstring says
        ("In HTML, a line break inside a tag's text is a space"). Only text with no
        tag around it at all gets the implicit paragraph (#343), which keeps its source
        lines as paragraphs, since text sent with no tags is plain lines (PR #1356 QA
        round 1; PR #1802 QA round 1). Either way an inline tag open here stays
        bare-side, its style on its element (#1404)."""
        if self._tag_depth:
            self._open_block(_ANONYMOUS_BLOCK, resumed=False, named_style=None, anonymous=True)
        else:
            self._open_block("p", resumed=False, named_style=None, implicit=True)
        self._block_top_level = True

    def _settle_top_level_kind(self) -> None:
        """At a resumed top-level segment's first text, give it the kind a fresh one
        opened there would have (_open_top_level_paragraph): anonymous inside an inline
        tag, else implicit. The segment's tag stays as it was; only the kind, which
        decides whether source line breaks collapse, follows the text (PR #1802 QA
        round 2)."""
        self._block_kind_pending = False
        self._block_anonymous = bool(self._tag_depth)
        self._block_implicit = not self._tag_depth

    def _collapse_tagged_soft_breaks(self, data: str) -> str:
        """`data`, text inside an inline tag in the implicit paragraph, with each source
        line break written as a browser draws it, as _collapse_soft_breaks writes a
        block's at its close: the formatting whitespace around it becomes one space, or
        nothing where it opens a line (the segment's start, or right after a <br>). The
        implicit paragraph skips that collapse, since tagless text keeps its lines, so
        the tagged text is collapsed here, as it's buffered. Linear (_soft_break_spans)."""
        spans = _soft_break_spans(data)
        if not spans:
            return data
        opens_line = self._tail_kind() != "text"
        pieces = []
        last = 0
        for start, end in spans:
            pieces.append(data[last:start])
            pieces.append("" if start == 0 and opens_line else " ")
            last = end
        pieces.append(data[last:])
        return "".join(pieces)

    def _tail_kind(self) -> str:
        """What ends the open segment's content (#1403): "text" for characters a
        reader sees or an image, "break" for a line break (a <br> or a container
        boundary already drawn), "none" when only formatting whitespace precedes.
        Decides which side of a container-in-block boundary still draws a line."""
        for piece in reversed(self._run_buf):
            if isinstance(piece, _LineBreak):
                return "break"
            if not _is_formatting_whitespace(piece):
                return "text"
        for run in reversed(self._pending_runs):
            if isinstance(run, Image):
                return "text"
            text = run.text.rstrip(_ASCII_FORMATTING_WHITESPACE)
            if not text:
                continue
            return "break" if text.endswith("\v") else "text"
        return "none"

    def _segment_visible_size(self) -> int:
        """How much of the open segment a reader sees (#1403): run text and buffered
        pieces minus the formatting whitespace a pretty-printer emits, one per image,
        line breaks aside. Kept as a running count, added as each piece is buffered
        and folded at each flush (#1551), so a container's start and close read it
        in O(1) where the old scan of the whole segment made N containers in one
        block O(N²). A "\v" counts zero buffered or flushed alike — it draws a
        line, not letters — where a flushed one used to count as text (latent in
        #1403). Compared against a container-in-block element's `container_mark`
        to tell whether the container's own content arrived — whitespace alone
        doesn't count, since a browser draws a container holding only whitespace
        as if it were empty (#1470 review)."""
        return self._pending_visible + self._buffer_visible

    def _segment_is_only_a_task_list_marker(self) -> bool:
        """Whether the open segment holds nothing but a task-list marker exactly
        as _make_bullet_item strips it (#1470 review, #1551): one of
        _TASK_LIST_MARKERS at the very front — no leading whitespace, which the
        stripper keeps as the item's own text — followed by nothing but
        formatting whitespace. Only a fresh <li>'s segment: a resumed one, or
        any other block's, never strips the marker, so there it is text and the
        break beside it belongs. O(1) — the state was built as the text
        arrived (see _task_marker_head), where the old check rescanned the
        whole segment for every container."""
        return (
            self._block_tag == "li" and not self._block_resumed and self._segment_head == "marker"
        )

    def _end_anonymous_block(self, *, implicit_too: bool = False):
        """Emit the paragraph a container's own text opened, if one is open: a container
        boundary ends it, as a block's end tag ends that block (#1391). With
        implicit_too, the paragraph opened for bare top-level text (#343) ends too: a
        container's start tag is a block boundary for it as well."""
        tag = self._block_tag
        if tag is None or (tag != _ANONYMOUS_BLOCK and not (implicit_too and self._block_implicit)):
            return
        self._end_open_block_text()

    def _end_open_block_text(self):
        """Flush and emit the open block's own text, and close it: the segment's
        runs go out as the block's own node — the anonymous paragraph a
        container's text opened (#1391), or a <p> a container just closed, as
        a browser's parser closes it at any block-level start tag (#1551) —
        and the block's state clears, so what follows starts a new segment."""
        tag = self._block_tag
        self._trim_source_line_break()
        runs = _without_trailing_line_break(self._flush_pending_runs())
        # Both callers reach this only while a block is open.
        self._emit_block_node(tag, runs)  # pyright: ignore[reportArgumentType]
        self._block_tag = None
        self._block_named_style = None
        if not self._p_splits_open:
            # While a container-split <p> is still open (#1551), the inline
            # tags it holds stay live across the boundary for the text after
            # it — the pending </p> closes them (see _close_element); any other
            # block boundary closes them as it always did.
            self._close_dangling_inline_formatting()

    def _close_paragraph_at_container(self, p_element: _OpenElement | None):
        """The <p> a container just interrupted (#1551): its text so far goes out
        as the paragraph's own node, as a browser's parser closes it at any
        block-level start tag — but the element itself, and the inline tags it
        holds, stay open. Their span keeps formatting the container's text and
        what follows it, as a browser reconstructs its formatting elements past
        the boundary, where closing the dangling inline state here lost the
        bold on the container's text and dropped the text after it entirely
        (#1551 review). The element takes p_split, and its own end tag still
        inserts the boundary a browser's stray-</p> empty <p> draws: the
        continuation block the window grows (see handle_data) ends, the kept
        inline state closes, and an interrupted block resumes — see
        _close_element. `p_element` is the <p> whose block this is
        (_block_p_element), the one that takes p_split."""
        tag = self._block_tag
        self._trim_source_line_break()
        runs = _without_trailing_line_break(self._flush_pending_runs())
        # The one caller reaches this only while a <p>'s block is open.
        self._emit_block_node(tag, runs)  # pyright: ignore[reportArgumentType]
        self._block_tag = None
        self._block_named_style = None
        if p_element is not None and not p_element.p_split:
            p_element.p_split = True
            self._p_splits_open += 1

    def _block_p_element(self) -> _OpenElement | None:
        """The open <p> element whose block is open (#1699): the innermost <p>
        whose start tag opened a block, skipping a local one (_OpenElement.
        local_block), which opened none. The innermost <p> alone could be a
        local one inside a container of a kept-open outer <p>: it took the
        split, which its end tag never uncounted, and the outer <p>'s own
        </p> missed the split path."""
        for element in reversed(self._open_elements):
            if element.tag == "p" and not element.local_block:
                return element
        return None

    def _trim_source_line_break(self):
        """Drop whitespace holding a line break from the end of the text not yet flushed,
        since at a block's edge it's source formatting, not content: markdown-it writes
        "<li>a\\n<ul>" for every nested list (#1116), and the "\\n" would reach the Docs
        API as an empty paragraph. Only raw text is trimmed, so a <br>'s own break stays."""
        last_br = max(
            (i for i, piece in enumerate(self._run_buf) if isinstance(piece, _LineBreak)),
            default=-1,
        )
        kept, text = self._run_buf[: last_br + 1], "".join(self._run_buf[last_br + 1 :])
        tail = _without_line_break_edge(text, leading=False)
        self._run_buf = [*kept, tail] if tail else kept

    def _make_bullet_item(
        self, runs: list[Run | Image], *, checked: bool | None = None
    ) -> BulletItem:
        # The lists open when this segment began, not now: see _block_lists.
        list_ordered, list_path = self._block_lists
        ordered = list_ordered[-1] if list_ordered else False
        # max(..., 0): an orphan <li> outside any <ul>/<ol> (reachable — "li" is an
        # ordinary _BLOCK_TAGS entry, not gated on an enclosing list) would otherwise
        # compute depth -1 here. Clamped at the source rather than left for every
        # downstream consumer (emitter.py's tab/min_depth math, ast_to_markdown.py's
        # indent math) to independently remember to clamp — #434 QA round 2 found the
        # un-clamped value already needed patching at 3 separate emitter.py call
        # sites, which is exactly the kind of duplication-invites-a-missed-site
        # pattern #417 was filed to close for block-open state.
        depth = max(len(list_ordered) - 1, 0)
        # The task-list marker, if any, was already stripped upstream in
        # _emit_block_node, before the soft-break collapse (#1551); the
        # checkbox state arrives as `checked`.
        item = BulletItem(
            runs=runs,
            depth=depth,
            ordered=ordered,
            checked=checked,
            list_path=list_path,
            heading_level=self._li_heading_level,
            **self._blockquote_fields(),
        )
        ordered_list = self._ordered_lists.get(list_path[-1]) if list_path else None
        if ordered_list is not None:
            ordered_list.items.append((item, self._li_value))
        return item

    def _push_list(self, ordered: bool) -> None:
        self._list_count += 1
        self._list_ordered.append(ordered)
        self._list_ids.append(self._list_count)
        self._list_seen_item.append(False)

    def _blockquote_fields(self) -> dict:
        """blockquote_depth and blockquote_path for a node built now. Every leaf-node
        construction passes these, so a node can't record its depth without the quote
        it's in (#1098)."""
        return {
            "blockquote_depth": len(self._blockquote_ids),
            "blockquote_path": tuple(self._blockquote_ids),
        }

    def _rule_paragraph(self) -> Paragraph:
        """A thematic break built now (#1096), in whatever quote and list item is open."""
        return Paragraph(
            runs=[], rule=True, **self._blockquote_fields(), **self._list_item_fields()
        )

    def _list_item_fields(self) -> dict:
        """list_depth and list_path for a non-item block built now (#1094): the list
        item it sits in, if any. That's the item whose later segment is open (text
        after a nested block, which belongs to the item), else the innermost item a
        nested block interrupted whose lists are the ones open now. An item counts only
        while no list has opened inside it since, so a block in a nested list's own
        items, or loose in that list, isn't taken for content of the outer item. Every
        non-item leaf construction passes these, like _blockquote_fields.

        "Open now" is the ids of the lists open when the block's own segment began
        (_block_lists), not the live stack: a block left open until its list's </ul>
        is flushed after the pop, the same case _make_bullet_item reads _block_lists
        for (#1241). A node built with no block open uses the live stack.

        The walk skips any <li> frame whose lists aren't exactly the open ones rather
        than stopping at it: an item left unclosed inside a nested list
        (`<li>x<p>y</ul>`) leaves its frame on _block_stack after the </ul>, and text
        after that list still belongs to the outer item (PR #1301 QA round 2). Frames
        match by list ids, not depth, so a stale frame from a list that has closed
        never matches a later list at the same depth (PR #1301 QA round 3)."""
        open_ids = self._block_lists[1] if self._block_tag is not None else tuple(self._list_ids)
        if self._block_tag == "li" and self._block_resumed:
            lists = self._block_lists
        else:
            frame = next(
                (
                    f
                    for f in reversed(self._block_stack)
                    if f.outer_tag == "li" and f.lists[1] == open_ids
                ),
                None,
            )
            if frame is None:
                return {}
            lists = frame.lists
        ordered, path = lists
        if not ordered or path != open_ids:
            return {}
        return {"list_depth": len(ordered) - 1, "list_path": path}

    def _block_side_inline_open(self) -> bool:
        """Whether any block-side inline state is open: what
        _close_dangling_inline_formatting resets at a block boundary. With none
        open, every open inline tag keeps its style on its element (#1404), so a
        boundary drawn now loses no style (#1795)."""
        return bool(
            self._bold_depth
            or self._italic_depth
            or self._underline_depth
            or self._strike_depth
            or self._mark_depth
            or self._baseline_stack
            or self._code_depth
            or self._link_url
        )

    def _close_dangling_inline_formatting(self):
        """A block boundary is starting while inline formatting tags may still
        be open (e.g. an unclosed <b> before a nested list/table/pre/etc). Real
        HTML doesn't allow block content inside a true inline element — a
        browser would auto-close it here — so treat the boundary as an implicit
        close for all inline state. Otherwise formatting silently leaks into
        every node for the rest of the document, since the tag that would have
        decremented these depths never arrives.

        Only the block-side counters and the block-side link stack end here
        (#1404). The formatting a tag opened with no block around it records on
        its open element deliberately survives this reset: that tag wraps the
        boundary rather than sitting inside it, and the element ends it — at its
        own close, or an outer element's close — instead of the boundary ending
        it. That is what keeps a tag wrapping several blocks working.
        """
        self._bold_depth = 0
        self._italic_depth = 0
        self._underline_depth = 0
        self._strike_depth = 0
        self._mark_depth = 0
        self._baseline_stack = []
        self._code_depth = 0
        self._link_url = []
        # The cleared hrefs' anchors no longer own an entry to pop.
        self._anchor_pushes = [
            None if pushed == "block" else pushed for pushed in self._anchor_pushes
        ]

    def _close_baseline(self, offset: str):
        """Pop the innermost open <sub>/<sup> of this kind (#1119).

        A close with no open tag of its kind pops nothing, as `<s>`'s depth never
        goes below 0, so `<sup>a</sub>b` keeps "b" superscript.
        """
        for i in range(len(self._baseline_stack) - 1, -1, -1):
            if self._baseline_stack[i] == offset:
                del self._baseline_stack[i]
                return

    def _emit_block_node(
        self, tag: str, runs: list[Run | Image], *, preserve_if_empty: bool = False
    ):
        """Turn a closed block's buffered runs into the node type its own tag
        implies (Heading / BulletItem / NamedBlock / Paragraph) — shared by
        the normal close-tag path and by _interrupt_open_block, so both stay
        in sync with exactly one dispatch rule.

        preserve_if_empty=True (both callers pass
        self._block_had_unsupported_content) additionally keeps a node whose
        runs came back completely empty because something inside this
        segment was silently dropped (e.g. its only child was an unsupported
        void element like <img>, or an <hr> inside <pre>), emitting it as an empty
        node (runs=[]) so its paragraph boundary survives (#401), instead of
        vanishing outright. An empty result that *isn't* due to dropped
        content — e.g. a resumed segment's formatting newline — leaves this
        False and emits nothing, since there's no boundary to lose.

        A fresh `<li>` takes none of the rules below: it always emits its
        BulletItem, first and on its own, with runs=[] when it has no text
        (#1075), since an item shows a marker however little it holds
        (`<li></li>`, a Markdown bare `-`; `<li>&nbsp;</li>`; an `<li>` whose
        content starts with a nested list or block). preserve_if_empty and the
        whitespace rules apply only to every other block, and to a resumed
        `<li>` segment, which is a Paragraph inside the item (#1094).

        Whitespace-only text (runs non-empty but strips to nothing, e.g. a
        lone space or `&nbsp;`) is a separate case from the runs=[] one
        above (#402): markdown authors commonly write a standalone `&nbsp;`
        line as a deliberate blank-line spacer, since a literal blank line
        collapses in markdown — but that's specifically a `<p>` convention
        (blank lines only collapse *between paragraphs*; it doesn't apply to
        list items or headings the same way). A *freshly*-closed `<p>`
        (self._block_resumed False — opened and closed with nothing in
        between, e.g. `<p>&nbsp;</p>`) always keeps that whitespace text,
        unconditional on preserve_if_empty, since there's real (if
        invisible) content here to lose, not just a boundary. A heading
        keeps the pre-#402 behavior of always dropping whitespace-only text —
        PR #441's own QA round live-caught a first version of this fix that
        wasn't scoped to `<p>` at all, producing a stray heading with only
        invisible content for `<h1>&nbsp;</h1>` between two real siblings,
        which isn't the blank-line-spacer convention this fix is for. (It
        dropped `<li>&nbsp;</li>` the same way until #1075 made every fresh
        `<li>` a bullet; the item keeps its marker but not the `&nbsp;`.) A *resumed* `<p>`'s whitespace-only trailing flush is a
        different animal too, and must NOT get the fresh-`<p>` treatment
        either: it's markup-formatting noise (e.g. the indentation newline
        between a nested list's `</ul>` and the outer `<li>`'s own `</li>`),
        not authored content — confirmed live via
        test_nested_list_via_markdown_preserves_parent_text, where treating
        it as #402 content injected a spurious extra list item for that
        stray "\n". Both the non-`<p>` and resumed-`<p>` cases fall back to
        the same preserve_if_empty gate the runs=[] case already uses (a
        real drop elsewhere in the same segment still earns a boundary
        node; an ordinary formatting artifact doesn't) — *unless* the
        resumed segment's whitespace-only text contains a character
        `_is_formatting_whitespace` doesn't recognize as ordinary ASCII
        formatting whitespace (#444) — e.g. the "\xa0" a decoded "&nbsp;"
        becomes (HTMLParser's default convert_charrefs=True resolves
        "&nbsp;"/"&#160;" into that plain character before handle_data ever
        sees it, so handle_entityref/handle_charref never fire for this and
        can't be used as the signal instead). A markup-formatting artifact
        (like the stray "\n" above) is always plain ASCII whitespace
        produced by a parser/pretty-printer — a non-breaking space or other
        non-ASCII space character has no reason to appear there, so a
        resumed segment that's whitespace-only *because of* one (e.g. an
        explicit "&nbsp;" placed right after a nested list/table/pre, still
        inside the same tag) can only be something a human actually typed —
        real, if invisible, content to lose, the same rationale the
        fresh-`<p>` case above already rests on. This deliberately does NOT
        extend to a *fresh* heading whose only content is such a character
        (e.g. `<h1>&nbsp;</h1>` between two real siblings): that's the PR #441
        regression above, and the signal doesn't rescue it, since the problem
        there isn't ambiguity about who produced the character — it's that
        headings have no blank-line-spacer convention to begin with. Emitter.py's
        ast_to_requests() no longer special-cases this text at all — it
        emits whatever text a kept node carries, whitespace or not.

        An Image (#333) counts as real content the same way non-whitespace
        text does: a node whose runs are e.g. just [Image(...)], with no
        Run at all, must never hit the empty-drop path below just because
        joining its (nonexistent) Run text yields "".
        """
        # Something dropped in a container's own text is no paragraph to keep: the
        # container's boundary is there without it (<div><span></span></div>).
        if tag == _ANONYMOUS_BLOCK:
            preserve_if_empty = False
        # A fresh <li>'s task-list marker is read before all of that (#1551):
        # its trailing space is exactly what the "\v"-adjacent whitespace pass
        # of the collapse below removes beside the <br> that follows it, so
        # reading it after would miss the marker — and the <br> right after it
        # goes with it, drawing no line of its own.
        li_checked: bool | None = None
        if tag == "li" and not self._block_resumed:
            runs, li_checked = _take_task_list_marker(runs)
        # Line breaks (#1230). A <pre> interrupted by a nested block lands here too; its
        # text is literal. Bare top-level text keeps its source line breaks (_open_block).
        # Whether the segment held any text at all, before its edges go: a fresh <p>
        # holding only whitespace is a spacer (#402), `<p>\n</p>` as much as `<p> </p>`.
        had_runs = bool(runs)
        if tag != "pre":
            if not self._block_implicit:
                runs = _collapse_soft_breaks(runs)
            if self._ends_with_line_break:
                runs, _ = _drop_final_line_break(runs)
            # A source line break at the block's start or end, with the indentation
            # around it, is layout a browser doesn't show (#1229). After the final
            # <br>'s drop, so `a<br>\n</p>` loses both, and after the task-list
            # marker's read, whose "[ ] \n" is an empty task item. Bare text too: its
            # line breaks inside are paragraphs (_open_block), but one at its edge is
            # the break after a tag (`<p>x</p>\nhello`) or a final line's end.
            runs = _without_line_break_edges(runs, keep_indent=self._block_implicit)
        raw_text = "".join(r.text for r in runs if isinstance(r, Run))
        has_image = any(isinstance(r, Image) for r in runs)
        if tag != "pre" and self._segment_had_line_break and not has_image:
            if all(c in _ASCII_FORMATTING_WHITESPACE for c in raw_text):
                # A segment that held only a <br> (its final "\v" dropped above) is one
                # empty line in a browser, whatever its tag and whether it's fresh or
                # resumed: `<p><br></p>`, `<li>a<ul>…</ul><br></li>`, `<h2><br></h2>`.
                # Its whitespace goes with it (PR #1356 QA rounds 2 and 3).
                runs = []
                preserve_if_empty = True
            elif all(c in _ASCII_FORMATTING_WHITESPACE or c == "\v" for c in raw_text):
                # Only line breaks left (`<br><br>`): the formatting whitespace around
                # them is source layout, not text.
                runs = _strip_formatting_whitespace(runs)
        if tag == "li" and not self._block_resumed:
            # A list item is a bullet whatever it holds (#1075): `<li></li>` (a
            # Markdown bare `-`), an item holding only whitespace or `&nbsp;`, and an
            # item whose content starts with a nested list or block, all of which
            # show a marker in a browser. Its whitespace is padding, not text.
            if not _has_content(runs):
                runs = []
            self._nodes.append(self._make_bullet_item(runs, checked=li_checked))
            return
        if not _has_content(runs):
            is_fresh_paragraph_whitespace = tag == "p" and had_runs and not self._block_resumed
            # A container's "&nbsp;" draws a line and its source indentation doesn't,
            # the same test a resumed segment needs (<div>&nbsp;</div>, #1391).
            is_resumed_authored_whitespace = _is_resumed_authored_whitespace(
                self._block_resumed or tag == _ANONYMOUS_BLOCK, runs, raw_text
            )
            if is_resumed_authored_whitespace:
                runs = _strip_formatting_whitespace(runs)
            if (
                not is_fresh_paragraph_whitespace
                and not is_resumed_authored_whitespace
                and not preserve_if_empty
            ):
                return
        if tag in _HEADING_TAGS:
            level = int(tag[1])
            self._nodes.append(
                Heading(
                    level=level,
                    runs=runs,
                    **self._blockquote_fields(),
                    **self._list_item_fields(),
                )
            )
        elif tag == "p" and self._block_named_style:
            self._nodes.append(
                NamedBlock(
                    style_type=self._block_named_style,
                    runs=runs,
                    **self._blockquote_fields(),
                    **self._list_item_fields(),
                )
            )
        else:
            # A resumed <li> segment lands here too: text after a block nested in the
            # item is more of that item's content, not a new item (#1094).
            self._nodes.append(
                Paragraph(runs=runs, **self._blockquote_fields(), **self._list_item_fields())
            )

    def _interrupt_open_block(self, new_construct_tag, interrupting_named_style=None):
        """A block-ish construct (new_construct_tag: 'ul', 'ol', 'table',
        'pre', or a _BLOCK_TAGS tag) is opening. If a block is currently
        open — of *any* kind, not just <li> — its buffered text must be
        flushed and emitted using its own real node type *now*, before
        descending into the nested construct. Waiting until the outer
        block's own close tag would both let the nested construct's start
        tag clobber the shared buffer (#335, and — one level up — headings/
        paragraphs interrupted the same way) and emit the outer block after
        its children, since a streaming parser closes children before their
        parent.

        interrupting_named_style is the data-style a `<p>` carries when it's
        the construct opening, None for every other construct (#1414).

        Pushes a frame recording exactly which tag closing would legitimately
        end this interruption, so _resume_interrupted_block can restore it —
        recovering trailing text after the nested construct instead of
        dropping it. No-ops (pushes nothing) if nothing was open. Returns
        whether it pushed a frame (#1699).
        """
        if self._block_tag is None:
            return False
        outer_tag = self._block_tag
        outer_named_style = self._block_named_style
        if self._run_buf and not self._in_pre:
            self._trim_source_line_break()
        runs = self._flush_pending_runs()
        if not (
            # #1414: a fresh, text-less <li> that is the FIRST item of a <ul>,
            # with no `&nbsp;` before the styled block, is that block, indented
            # under the list with no bullet — as before #1075 and as TC-DOC242's
            # check reads it — not an empty bullet sitting above the block. A
            # browser draws the marker beside the block's first line, not on a
            # line of its own, so the item reads as one line; the block keeps
            # the item's indent either way. Scoped to exactly the issue's row:
            # an <ol>'s items keep the bullet, since a skipped item would no
            # longer count for start/value numbering (`<ol start="3">`'s next
            # item would show 3, not 4), and so does every item but the first
            # — skipping one in the middle makes the block read as content of
            # the item before it, the same AST as `<li>a<p …>s</p></li>` — and
            # an `&nbsp;` before the block, a deliberate empty-bullet marker
            # elsewhere (#1075). #1075's own rows (a nested list, quote, code
            # block or rule as the item's only content) keep their empty
            # bullet too, an item that dropped unsupported content keeps it
            # so its boundary node isn't lost, and an item with text of its
            # own still emits as a normal bullet.
            outer_tag == "li"
            and self._block_li_first_ul_item
            and not self._block_resumed
            and new_construct_tag == "p"
            and interrupting_named_style is not None
            and not self._block_had_unsupported_content
            and not _has_content(runs)
            and not any("\xa0" in r.text for r in runs if isinstance(r, Run))
        ):
            self._emit_block_node(
                outer_tag, runs, preserve_if_empty=self._block_had_unsupported_content
            )
        self._block_stack.append(
            _BlockFrame(
                outer_tag=outer_tag,
                interrupted_by=new_construct_tag,
                named_style=outer_named_style,
                list_depth=(len(self._list_ordered) if new_construct_tag in ("ol", "ul") else None),
                lists=self._block_lists,
                implicit=self._block_implicit,
                anonymous=self._block_anonymous,
                top_level=self._block_top_level,
            )
        )
        self._block_tag = None
        self._block_named_style = None
        self._close_dangling_inline_formatting()
        return True

    def _resume_interrupted_block(self, closing_tag: str, *, owns_frame: bool = True):
        """The matching close for a construct that may have interrupted an
        open block (see _interrupt_open_block) has been reached.

        For every interrupted_by category except lists, only restores a
        block if the top of the stack was genuinely interrupted *by this
        exact tag* — an unrelated or mismatched close tag leaves the stack
        untouched rather than popping a frame it doesn't own, so malformed
        HTML degrades locally instead of a stray close corrupting unrelated
        later content with the wrong reopened block.

        Lists are the one category HTML lets mismatch in practice (<ol>
        closed by </ul> or vice versa — both close the same visual
        construct). For those, match by returning to the list-nesting depth
        recorded at interrupt time (frame.list_depth) instead of requiring
        the closing tag to equal interrupted_by exactly (#450): depth is the
        real signal that the interrupting list has closed, tag identity
        isn't. The frame is always popped once that depth is reached, even
        on a mismatch, so it can never be left stuck for some later,
        unrelated list to pop by tag-name coincidence — but the outer block
        is only actually *resumed* (self._block_tag restored) on an exact
        tag match; a mismatched close proves the interrupting list ended but
        never proves the outer block's own close tag was seen, so restoring
        it would be guessing. Requires self._list_ordered to already reflect
        this closing tag's own pop (see handle_endtag's list-context
        section) — the depth check needs the post-pop count.

        Before checking for a frame to resume at all, flushes whatever block
        is currently open (self._block_tag), if any — unconditional on
        whether a frame exists on self._block_stack, not just when one is
        about to be resumed. Normally nothing is open at this point — every
        other path that closes a block routes through _interrupt_open_block
        or a block-tag's own close handler, both of which already flush
        before touching self._block_tag. But two cases reach here with
        self._block_tag still set and no frame to explain it:

        1. Bare top-level text directly inside a still-open <ol>/<ul> (not
           wrapped in its own <li>) opens an *implicit* paragraph via
           handle_data's bare-text path (#343) without ever going through
           _interrupt_open_block, so it has no frame of its own on
           self._block_stack. Resuming an outer frame while that implicit
           paragraph was still open used to silently overwrite
           self._block_tag and clear self._run_buf out from under it, losing
           its text entirely — caught live against
           `<h1>Start<ol><li>B<ul><li>C</li></ol>D</ol>E`, where 'D' vanished
           and 'E' was mistyped as a new heading instead of resuming the
           paragraph implicitly opened by 'D' (PR #478 review round).
        2. A wrapper construct (<ol>/<ul>/<table>/<pre>/<blockquote>) that
           opened with *nothing* outer to interrupt (so _interrupt_open_block
           pushed no frame at all — self._block_stack has nothing to say
           about this construct) whose own inner content is left open when
           this closing tag arrives — either malformed HTML missing its own
           close tag (`<blockquote><p>text</blockquote>after`) or the same
           implicit-paragraph case as (1) but with no outer frame at all
           (`<ul>text</ul>after`). The original #478 fix only reached its
           flush from inside the "a frame exists and will be resumed" branch
           below, so this frameless case fell through the earlier
           `if not self._block_stack: return` guard without ever flushing —
           self._block_tag stayed open and silently absorbed whatever text
           came after this closing tag (#476 QA round 1, confirmed to also
           reproduce for plain `<ul>text</ul>after` with no blockquote
           involved — a pre-existing gap this generalizes the fix for,
           not something new to blockquote).

        After this unconditional flush, self._block_tag is cleared — correct
        for case 2, where there is nothing to resume into; case 1's frame
        (when one exists) still overwrites self._block_tag below via
        frame.outer_tag once resuming is confirmed.

        owns_frame=False (#1699): the closing element's start tag pushed no
        frame (it opened with no block open), so after the flush nothing is
        resumed: the frame on top, if any, is another element's. A <p> opened
        in a split <p>'s continuation consumed the frame that split <p> pushed
        when it interrupted a list item, and the item's text after the split
        <p>'s own </p> fell out of the item.
        """
        # A container's or quote's own paragraph ends with its line-break trim and
        # inline state reset, whichever end tag closes it (PR #1400 QA round 1).
        self._end_anonymous_block()
        if self._block_tag is not None:
            runs = self._flush_pending_runs()
            self._emit_block_node(
                self._block_tag, runs, preserve_if_empty=self._block_had_unsupported_content
            )
            self._block_tag = None
            self._block_named_style = None

        if not owns_frame or not self._block_stack:
            return
        frame = self._block_stack[-1]
        if closing_tag in ("ol", "ul") and frame.interrupted_by in ("ol", "ul"):
            if len(self._list_ordered) != frame.list_depth:
                return
            resumes = closing_tag == frame.interrupted_by
        else:
            if frame.interrupted_by != closing_tag:
                return
            resumes = True
        self._block_stack.pop()
        if not resumes:
            return
        if frame.top_level:
            # The parser's own top-level paragraph: its kind went with the content its
            # first segment opened at, so the resumed segment reopens the same way
            # whatever that was, and its kind is decided again at its own first text
            # (_settle_top_level_kind). Tagless text after a block keeps its lines, and
            # a dropped box there alone adds nothing (the start-tag fallthrough),
            # whatever opened the paragraph before it (PR #1802 QA rounds 2 and 3).
            self._open_block("p", resumed=True, named_style=None, implicit=True)
            self._block_top_level = True
            self._block_kind_pending = True
            return
        self._open_block(
            frame.outer_tag,
            resumed=True,
            named_style=frame.named_style,
            implicit=frame.implicit,
            anonymous=frame.anonymous,
        )

    # ------------------------------------------------------------------
    # HTMLParser callbacks
    # ------------------------------------------------------------------

    def handle_starttag(self, tag, attrs):
        # Only <pre> and <listing> skip the line break after them; <xmp> and
        # <plaintext> parse as <pre> but keep it.
        skips_first_newline = tag in _SKIPS_FIRST_NEWLINE
        tag = _PRE_ALIASES.get(tag, tag)
        attr_dict = dict(attrs)
        # Any tag is the next token after a <pre> (the <pre> branches below set it).
        self._pre_fresh = False

        # --- open-element stack (#1391) ---
        # A hidden element, and everything inside one, is tracked and nothing else: no
        # node, no image, no empty block or table, and no #401 boundary.
        hidden = _is_hidden(tag, attr_dict)
        if not self._hidden_depth and not hidden and tag in _HIDDEN_CONTENT_CONTROLS:
            # A <select>: its options are hidden, but the box it draws is dropped
            # content, the boundary the start-tag fallthrough below keeps for one,
            # under the same rule: none in a resumed top-level segment (PR #1802 QA
            # round 4).
            if (
                self._block_tag
                and self._table_depth == 0
                and not (self._block_resumed and self._block_top_level)
            ):
                self._block_had_unsupported_content = True
            hidden = True
        if self._hidden_depth or hidden:
            if tag not in _VOID_TAGS:
                self._push_element(_OpenElement(tag, inert=True, hidden=hidden))
            return
        # A cell or row start tag closes the cell or row open in the same table first,
        # as a browser's implied end tags do: <td>a<td>b is two cells, and
        # <tr><td>a<tr><td>b two rows (PR #1400 QA round 2).
        if tag in ("td", "th", "tr", "thead", "tbody", "tfoot"):
            self._close_implied_table_parts(tag)
        # A browser's parser closes a <caption> before any table structure inside
        # it; the same implied close keeps the caption's capture from swallowing
        # the table's own content (#1402). Closing it through the end-tag path,
        # as _close_implied_table_parts does for the cell and the row, also
        # closes the inline tags opened inside the caption (an unclosed <b>,
        # <code> or <a href>): their depths are lowered and their anchors popped
        # while the caption gate is still open, so a style opened in the caption
        # can't leak into the table's cells or past the table. Before this
        # tag's own element is pushed, so the pop stops at the caption — a
        # <table> inside a caption still doesn't close it (deferred with #1402).
        # The capture state sits on the table builder, as in_cell does, so this
        # fires only for the innermost table's own caption: a <tr> of a table
        # nested inside a caption must not close the outer caption, which popped
        # the nested table's element along with it and made the nested row the
        # outer table's own, losing the outer table's next row (PR #1459 review).
        if self._capturing_caption() and tag in _CAPTION_IMPLIED_CLOSERS:
            self.handle_endtag("caption")
        # An <li> inside a container that is itself inside an open item closes
        # that item, as a browser's <li> start tag does through a <div> or any
        # other container — and the container with it, since it's open inside
        # the item, so the container's own end tag later closes nothing (#1699).
        # Through the end-tag path, before this tag's own element is pushed,
        # so the item's </li> pops the right <li>. Develop before #1587 opened
        # the next item but left the container open: the text after its
        # </div> fell out of the new item.
        if tag == "li" and self._block_tag == "li" and self._in_block_container():
            self.handle_endtag("li")
        if tag not in _VOID_TAGS:
            self._push_element(_OpenElement(tag))

        # --- table structure ---
        if tag == "table":
            if self._table_depth == 0:
                self._interrupt_open_block("table")
            elif self._table_stack and self._table_stack[-1].in_cell:
                # A nested table is opening inside an already-open cell. The run
                # buffer is shared across nesting levels, so any text typed before
                # this point must be flushed now and attached to the outer cell —
                # otherwise it bleeds into the nested table's own first cell (#108).
                # The cell's <pre> count is saved on its table's builder and reset
                # here, and restored at the nested </table>: an open <pre> is the
                # outer cell's, never the nested table's caption's or cells'
                # (#1550).
                self._table_stack[-1].saved_cell_pre_depth = self._cell_pre_depth
                self._cell_pre_depth = 0
                self._table_stack[-1].append_runs(self._flush_pending_runs())
                self._cell_held_runs = []
            elif self._capturing_caption():
                # A nested table is opening inside the caption's own table's
                # caption, which stays open across it (deferred with #1402).
                # The run buffer is shared across nesting levels, as above: the
                # caption's runs so far move to the table builder now, or they
                # would bleed into the nested table's own first cell at its </td>
                # flush. Text after the nested table keeps capturing into the same
                # caption, as its own captured stretch, so the text on either side
                # of the dropped table reads separated, never joined (PR #1459
                # review, #1550).
                self._table_stack[-1].saved_cell_pre_depth = self._cell_pre_depth
                self._cell_pre_depth = 0
                runs = self._take_caption_runs()
                if runs:
                    self._table_stack[-1].caption_paragraphs.append(runs)
            self._table_depth += 1
            self._table_stack.append(
                _TableBuilder(alignment=_cell_alignment(attr_dict, align_attribute=False))
            )
            return

        if self._table_depth >= 1:
            tb = self._table_stack[-1]
            if tag == "col":
                w = _px_to_pt(attr_dict.get("width") or "")
                if w is not None:
                    tb.col_widths_from_col.append(w)
                else:
                    tb.col_widths_from_col.append(None)
                return
            if tag == "caption" and not tb.in_cell:
                # #1402: a caption at table scope starts capturing text (see
                # _close_element) instead of dropping it like other
                # table-scope text. The tag still falls through to the generic
                # unrecognized-tag path below, exactly as before, so its element
                # stays counted; only the capture flag is new. It sits on the
                # table builder, as in_cell does, so it follows table nesting
                # (a nested table's <tr> can't imply this table's </caption>).
                # A second <caption> never reaches here capturing: it's in
                # _CAPTION_IMPLIED_CLOSERS, so the first closed at its start tag
                # (#1550). A fresh capture starts a fresh break state too.
                tb.in_caption = True
                tb.caption_had_break = False
            if tag == "tr":
                tb.start_row(alignment=_cell_alignment(attr_dict))
                return
            if tag in _TABLE_SECTIONS:
                # Recorded for its cells only; the tag still takes the generic
                # unrecognized-tag path below, as it did before #1095.
                tb.section_alignment = _cell_alignment(attr_dict)
            if tag in ("td", "th"):
                # _cell_span reads the attribute the browser way (#1853): absent
                # or unparseable means span 1, "0" and negatives clamp to 1, and
                # everything past _MAX_CELL_SPAN clamps there, before the
                # emitter's phantom-set fill can multiply it (#1846).
                colspan = _cell_span(attr_dict.get("colspan"))
                rowspan = _cell_span(attr_dict.get("rowspan"))
                is_header = tag == "th"
                width_str = attr_dict.get("width", "")
                width_pt = _px_to_pt(width_str) if width_str else None
                tb.start_cell(
                    colspan=colspan,
                    rowspan=rowspan,
                    is_header=is_header,
                    width_pt=width_pt,
                    alignment=_cell_alignment(attr_dict) or tb.inherited_alignment(),
                )
                self._cell_held_runs = []
                self._cell_pre_depth = 0
                self._cell_after_table = False
                # If it's a header cell, pre-activate bold
                if is_header:
                    self._bold_depth += 1
                return

        # --- list context ---
        if tag == "ol":
            self._interrupt_open_block("ol")
            self._push_list(True)
            self._ordered_lists[self._list_count] = _OrderedList(
                _html_integer(attr_dict.get("start")), "reversed" in attr_dict
            )
            return
        if tag == "ul":
            self._interrupt_open_block("ul")
            self._push_list(False)
            return

        # --- blockquote (#476) ---
        # Interrupts any open block the same way ol/ul/table/pre already do,
        # flushing the outer block's own buffered text (at the pre-increment
        # depth — that text is not inside this blockquote) before entering.
        # Depth increments after the interrupt so nested content — including a
        # further nested <blockquote> — reads the correct depth via
        # _emit_block_node's _blockquote_fields lookup.
        if tag == "blockquote":
            self._interrupt_open_block("blockquote")
            self._blockquote_count += 1
            self._blockquote_ids.append(self._blockquote_count)
            return

        # --- pre / code block ---
        if tag == "pre" and self._table_depth == 0:
            self._interrupt_open_block("pre")
            self._open_block("pre", resumed=False, named_style=None)
            self._in_pre = True
            self._pre_fresh = skips_first_newline
            return

        # --- block elements ---
        if tag in _BLOCK_TAGS and self._table_depth == 0:
            # A block tag inside a container that is itself inside an open block
            # stays local to the container's stretch (#1551): the container never
            # became a node of its own, so the block can't become one either —
            # its boundaries read as the line breaks a browser's box draws, the
            # same way a <p> inside a caption does (#1550), and the outer block's
            # segment keeps its text instead of the item splitting. Only while
            # the segment has text: with nothing of the block's own before it
            # (#1587 review), a heading or a styled <p> that is the item's only
            # content, wrapped in a container, is that item's own content as it
            # was without the container — a bulleted heading keeps its level
            # and a `data-style` paragraph its NamedBlock identity — where the
            # local return ran before those branches and read the item plain.
            # The element is marked so its end tag stays local too (#1699). An
            # <li> in an item's container never gets here: it closed the item
            # and the container first (see the implied close above).
            if self._in_block_container() and self._tail_kind() != "none":
                self._open_elements[-1].local_block = True
                if self._tail_kind() == "text":
                    self._flush_run()
                    self._run_buf.append(_LineBreak("\v"))
                    self._ends_with_line_break = True
                    self._segment_head = "other"
                return
            named_style = None
            if tag == "p":
                style = (attr_dict.get("data-style") or "").lower()
                named_style = _NAMED_BLOCK_STYLES.get(style)
            # A `<p>` opening as a list item's own wrapper *is* that item's
            # content, not a sibling block (#1111). Interrupting would flush the
            # still-empty `<li>` — no runs, so no bullet emitted at all — and
            # then emit the text as a plain Paragraph, which is how every
            # *loose* Markdown list lost its bullets: python-markdown wraps each
            # loose item's text in `<p>`, so any blank line between items hits
            # this. Only the item's first paragraph stays transparent; a second
            # one interrupts, and becomes a block inside the item (#1094). So does
            # any `<p>` once the `<li>` has resumed after a nested list, quote,
            # code block or paragraph: joining the resumed item would emit it as
            # a new bullet, or a new number in an ordered list. A
            # `data-style` paragraph owns a NamedBlock identity, so it keeps
            # interrupting too.
            li_padding = "".join(self._run_buf)
            if (
                tag == "p"
                and named_style is None
                and self._block_tag == "li"
                and not self._block_resumed
                and not self._li_had_transparent_p
                and not self._pending_runs
                and (li_padding == "" or _is_formatting_whitespace(li_padding))
            ):
                # Drops the `<li>`-to-`<p>` padding that would otherwise be
                # buffered as the item's own leading text.
                self._run_buf = []
                # Only the item's first paragraph stays transparent (#1094);
                # a second one interrupts and becomes a block inside the item.
                # The first paragraph's own runs used to prove that by sitting
                # in _pending_runs — the arming flush guaranteed it (#1111) —
                # but #1625's arm can leave an all-whitespace first paragraph
                # in the run buffer instead (#1703), so the segment counts its
                # transparent paragraphs itself.
                self._li_had_transparent_p = True
                return
            # A heading that opens a list item ("- # Title") is the item's own text,
            # in that heading's style (#1094): the item becomes a bulleted heading
            # rather than an empty item followed by an unlisted Heading. Same
            # conditions as the transparent `<p>` above; a heading after the item's
            # text stays a block inside the item.
            if (
                tag in _HEADING_TAGS
                and self._block_tag == "li"
                and not self._block_resumed
                and not self._li_had_transparent_p
                and not self._pending_runs
                and self._li_heading_level is None
                and (li_padding == "" or _is_formatting_whitespace(li_padding))
            ):
                self._run_buf = []
                self._li_heading_level = int(tag[1])
                self._li_heading_tags.append(tag)
                return
            self._open_elements[-1].pushed_frame = self._interrupt_open_block(
                tag, interrupting_named_style=named_style
            )
            self._open_block(tag, resumed=False, named_style=named_style)
            if tag == "li":
                self._li_value = _html_integer(attr_dict.get("value"))
                if self._list_seen_item:
                    self._list_seen_item[-1] = True
            return

        # --- block container with no node of its own (#1391) ---
        # One inside an open block breaks that block's text onto its own line
        # (#1403) — with one exception: a browser's parser closes a <p> at any
        # block-level start tag, so a container inside a <p> ends the paragraph
        # outright, as a construct would, instead of breaking its text (#1551).
        if tag in _CONTAINER_TAGS and self._table_depth == 0:
            self._end_anonymous_block(implicit_too=True)
            if self._block_tag == "p":
                # The open block's own <p> (#1699): the container is pushed
                # already, so the search starts below it, and skips a local
                # <p> inside an earlier container, which opened no block.
                p_element = self._block_p_element()
                if p_element is not None and (p_element.p_kept_open or self._tail_kind() == "none"):
                    # A <p> with no text of its own yet doesn't close at the
                    # container, as a segment with no text keeps a heading's
                    # or a styled <p>'s own shape (#1587 review): the element
                    # stays open and the container's text lands in it, so a
                    # `data-style` paragraph keeps its NamedBlock identity, as
                    # on develop. Once one container kept it open, later ones
                    # in the same paragraph can't split it either, or the shape
                    # would depend on where the first container sat.
                    p_element.p_kept_open = True
                else:
                    self._close_paragraph_at_container(p_element)
            if self._block_tag is None:
                self._open_elements[-1].container_text = True
                self._container_depth += 1
                return
            # --- block container inside an open block (#1403) ---
            # A browser starts it on a line of its own, so it breaks the block's
            # text beside its own wherever the block has text there: the break
            # before it goes in only when text precedes it — a <br> or another
            # container's boundary just before already drew the line, and when it
            # holds the block's only text, PR #1400's transparency keeps the
            # block whole. The break after it is its end tag's, below; one here
            # would survive when nothing follows, where a browser draws no extra
            # line. Inside <pre> the text is literal, so a container stays the
            # unrecognized tag it always was there. The generic path below still
            # flushes, so the break joins the text before it, as a <br> does.
            element = self._open_elements[-1]
            visible = self._segment_visible_size()
            if (
                not self._in_pre
                and self._tail_kind() == "text"
                and not self._segment_is_only_a_task_list_marker()
            ):
                self._run_buf.append(_LineBreak("\v"))
                self._ends_with_line_break = True
                self._segment_head = "other"
            element.container_in_block = (visible, self._segment_epoch)

        # --- thematic break (<hr>) with no open block ---
        # Unlike <img>, which markdown always wraps in a <p> (so an unsupported
        # image already reaches _emit_block_node's runs=[] handling above),
        # the Markdown parser emits "---"/"___" thematic breaks as a bare <hr />
        # sibling with no wrapping tag at all — it never opens a block, so it
        # would otherwise vanish with zero trace, collapsing the paragraph
        # boundary between the surrounding content (#401). It's a rule paragraph,
        # which the emitter draws as a horizontal line (#1096). Scoped to <hr>
        # specifically rather than every void tag: it's the only one that's a
        # genuine block-level CommonMark construct in its own right. An <hr>
        # wrapped only in inline tags with no block open ("<span><hr></span>")
        # is a rule too, as a browser draws it: content inside a top-level
        # inline tag is kept, as handle_data keeps its text (#1795).
        if tag == "hr" and self._block_tag is None and self._table_depth == 0:
            self._nodes.append(self._rule_paragraph())
            return
        # An <hr> in an open block is a block of its own, as a browser shows it: end
        # the outer block's segment, emit the rule, then resume the outer block. That
        # covers a rule after text (markdown-it's "<li>item\n<hr />\n</li>" for a rule
        # in a list item, #1116; without this the rule vanished and the newlines around
        # it became empty paragraphs), in a resumed segment after a nested list, quote
        # or paragraph in the item ("- a\n  - b\n  ---"), and in a fresh <li> with no
        # text ("<li><hr>", Markdown "-" then "  ---"): the item is an empty bullet
        # either way (#1075), so the rule is a block inside it, like a <pre> or
        # <blockquote> there. A fresh block with no text before the rule ("<p><hr>")
        # emits nothing for its empty first segment, so it's the rule alone (#1096);
        # before rules were drawn, it was a dropped construct keeping a boundary (#401).
        # With an inline tag open, only in the parser's own paragraphs (the implicit
        # one bare text opens, a container's anonymous one) and only while no inline
        # tag has its style on the live counters: then every open inline tag keeps its
        # style on its element (#1404), which the interruption doesn't reset, so
        # "<b>x</b><p>p</p><span><hr></span>" draws its rule as "<span><hr></span>"
        # alone does (#1795). A tag opened inside a real block (a <p> a container
        # split, #1551, whose continuation is anonymous) is on the counters, which
        # the boundary would reset, losing its style after the rule.
        if (
            tag == "hr"
            and self._block_tag is not None
            and self._table_depth == 0
            and (
                self._tag_depth == 0
                or (
                    (self._block_implicit or self._block_anonymous)
                    and not self._block_side_inline_open()
                )
            )
            and not self._in_pre
        ):
            self._interrupt_open_block("hr")
            self._nodes.append(self._rule_paragraph())
            self._resume_interrupted_block("hr")
            return

        # --- bare top-level <img> with no open block (#333) ---
        # Same rationale as <hr> just above: markdown's own "![]()" syntax
        # always renders wrapped in a <p>, so this only matters for raw HTML
        # (content_format="html") supplying a top-level <img> with no
        # wrapping block at all. Unlike <hr> and bare text, an <img> wrapped
        # only in inline tags still gets its implicit paragraph: a raw-HTML
        # "<a href><img></a>" (a linked badge, say) is real content, and
        # dropping it loses the image along with its link (PR #992 QA round 1).
        # Directly in a container it opens the container's own paragraph instead, so
        # text after it joins it, as text before it would (PR #1400 QA round 1).
        if tag == "img" and _image_src(attr_dict) and self._can_open_anonymous_block():
            self._open_block(_ANONYMOUS_BLOCK, resumed=False, named_style=None, anonymous=True)
        # At the top level it opens the paragraph top-level text opens, the image going
        # in through the block's own image path below with the style and bare link of
        # the inline tags around it, so text after it joins its line, as a browser
        # draws `<b><img> caption</b>` (PR #1802 QA round 1). No src: nothing to embed,
        # and the generic unrecognized-tag handling below is a no-op at depth 0.
        if tag == "img" and _image_src(attr_dict) and self._can_open_top_level_paragraph():
            self._open_top_level_paragraph()

        # --- a block tag inside a caption (#1550) ---
        # A <p> or an <hr> can't open a block at table scope, so inside a caption it
        # stays unrecognized — but a browser draws each on a line of its own inside
        # the caption box, so the caption's text on either side reads separated,
        # never joined. Nothing when no caption text precedes it: a leading <p>
        # just starts the caption's text, with no empty line before.
        if self._capturing_caption() and tag in _CAPTION_BREAK_TAGS and self._tail_kind() == "text":
            self._flush_run()
            self._run_buf.append(_LineBreak("\v"))
            self._ends_with_line_break = True

        # --- inline elements / unrecognized tags ---
        if tag not in _VOID_TAGS:
            self._tag_depth += 1
            self._open_elements[-1].counted = True
        if (tag not in _VOID_TAGS or tag == "br") and self._can_open_anonymous_block():
            # Opened before the tag's own handling below, so <div><b>x</b></div> is bold.
            self._open_block(_ANONYMOUS_BLOCK, resumed=False, named_style=None, anonymous=True)
        elif tag == "br" and self._can_open_top_level_paragraph():
            # A <br> draws a line at the top level as it does anywhere: "<span><br><br>x"
            # is two empty lines, then x (PR #1802 QA round 1).
            self._open_top_level_paragraph()
        in_cell = (
            self._table_depth >= 1 and bool(self._table_stack) and self._table_stack[-1].in_cell
        )
        in_caption = self._capturing_caption()
        # A formatting tag or <a> opened with no block of its own around it records
        # its formatting on its open element (#1404) instead of the live depth
        # counters: those are per-segment state that every block boundary resets
        # (_close_dangling_inline_formatting), which ended the style at the first
        # block inside the tag — <b><div>l1</div><div>l2</div></b> styled only l1.
        # On the element, the style ends where the element does: at its own close,
        # at an outer element's close (#1391), and — like a browser's active
        # formatting markers — never inside table cells, which _run_style keeps
        # the element-recorded style out of entirely. "No
        # block of its own" is the top level and a table's non-cell structure,
        # plus the parser's own paragraphs: the implicit one bare top-level text
        # opens (#343), and the anonymous one the parser opens directly inside a
        # container or <blockquote> for an inline tag or the container's own text
        # (_ANONYMOUS_BLOCK, #1391) — the source HTML wrote no block around the
        # tag in either case (#1404 review). A real block, a cell, or a caption
        # around the tag keeps the counters: the caption is inside the table
        # (#1402), where the recorded style and bare links don't apply, and the
        # counters' boundary reset stays the leak guard for a tag left unclosed
        # inside a block, where a browser would auto-close it
        # (test_unclosed_bold_does_not_leak_past_nested_list).
        bare_side = (
            not in_cell
            and not in_caption
            and (self._block_tag is None or self._block_implicit or self._block_anonymous)
        )
        if self._in_text_content():
            self._release_cell_whitespace()
            self._flush_run()
            if bare_side and tag in _INLINE_FORMATTING_TAGS:
                self._open_elements[-1].bare_side = True
                if not _resets_own_style(tag, attr_dict):
                    self._record_bare_formatting(_formatting_of(tag))
            elif tag in _INLINE_BOLD:
                self._bold_depth += 1
            elif tag in _INLINE_ITALIC:
                self._italic_depth += 1
            elif tag in _INLINE_UNDERLINE:
                self._underline_depth += 1
            elif tag in _INLINE_STRIKE:
                self._strike_depth += 1
            elif tag in _INLINE_BASELINE:
                self._baseline_stack.append(_INLINE_BASELINE[tag])
            elif tag in _INLINE_MARK:
                self._mark_depth += 1
            elif tag == "a":
                href = attr_dict.get("href", "")
                if href:
                    (self._bare_link_url if bare_side else self._link_url).append(href)
                self._anchor_pushes.append(("bare" if bare_side else "block") if href else None)
            elif tag in _INLINE_CODE and not self._in_pre:
                self._code_depth += 1
            elif tag == "pre":
                # Only reachable in a table cell or a caption: a body <pre> is
                # handled above. Inside a caption, the text captured while this
                # is open keeps its line breaks as the code's (see handle_data),
                # not as soft breaks a browser shows as one space.
                self._cell_pre_depth += 1
                # The newline a browser's parser ignores right after its start
                # tag goes, in a cell as in a caption (handle_data, #1229). A
                # caption's <pre> also drops the final one before its </pre> —
                # the same edge the body <pre> trims at its close (PR #1586
                # review): fenced code arrives as "<pre><code>x\n</code></pre>",
                # whose trailing "\n" read as an empty line.
                self._pre_fresh = skips_first_newline
            elif tag == "br":
                in_pre = self._in_pre or self._cell_pre_depth > 0
                # Inside a <pre> in a caption the break is still "\v": the
                # caption path collapses "\n"s as soft breaks, so the code's own
                # break can't ride through as one (PR #1586 review).
                self._run_buf.append(
                    _LineBreak("\n" if in_pre and not self._capturing_caption() else "\v")
                )
                self._ends_with_line_break = True
                self._segment_had_line_break = True
                # A break can never be part of a task-list-marker-only segment
                # (#1551), whichever break it is.
                self._segment_head = "other"
                if self._capturing_caption():
                    # This caption's own <br>: a captured stretch that held one
                    # is one empty line in a browser even when its final break
                    # was dropped (#1550). On the table builder, as the capture
                    # is, so a <br> in an earlier paragraph or cell — none of
                    # them this caption's — can't leak in (PR #1586 review).
                    self._table_stack[-1].caption_had_break = True
            elif tag == "img" and not self._in_pre:
                # In an open block (#333) or a table cell (#1073), where it joins the
                # cell's children in source order; never inside <pre>, where an
                # embedded image makes no sense.
                src = _image_src(attr_dict)
                if src:
                    link_url = self._link_url[-1] if self._link_url else None
                    if link_url is None and self._block_tag is not None and self._table_depth == 0:
                        # An <a> around the block, which opened with no block around
                        # it, pushed its href as a bare link (#977), which a bare
                        # top-level <img> reads; an image in any block it wraps keeps
                        # it the same way — the container's own paragraph (PR #1400 QA
                        # round 2), a <p> of its own (#1404 review), a list item.
                        # Never inside a table: bare links stop at table cells, like
                        # the element-recorded styles (see _run_style).
                        link_url = self._bare_link_url[-1] if self._bare_link_url else None
                    self._pending_runs.append(
                        _make_image(attr_dict, src, link_url, self._run_style())
                    )
                    self._ends_with_line_break = False
                    self._pending_visible += 1
                    self._segment_head = "other"
                    self._note_content()
                elif self._block_tag:
                    self._block_had_unsupported_content = True
            elif self._block_tag:
                # Anything else reaching this fallthrough (an <hr> inside <pre> or an
                # inline tag, an <img> inside <pre>, a <canvas>, or any other tag this
                # parser doesn't specially recognize) is silently dropped rather than
                # contributing a run — see self._block_had_unsupported_content. In a
                # fresh block that keeps the block as a boundary even when it's empty,
                # as #401 has it: a Google Docs HTML export writes a blank line as
                # `<p style="height:11pt"><span …></span></p>` (PR #1802 QA round 1).
                # A resumed segment keeps that boundary only for a tag that draws
                # something of its own (_draws_its_own_box): a <span> or <wbr> there,
                # after a list in an item or after a block in the implicit paragraph,
                # added an empty paragraph where a browser draws nothing (#1795). The
                # parser's own top-level paragraph keeps none at all when resumed: a
                # dropped box there adds nothing, as it does where no paragraph was open
                # (`<p>p</p><svg></svg>`, a leading <svg>), whatever opened the paragraph
                # before the block (PR #1802 QA round 3).
                if not self._block_resumed or (
                    _draws_its_own_box(tag, attr_dict) and not self._block_top_level
                ):
                    self._block_had_unsupported_content = True
                if (
                    tag == "hr"
                    and not self._in_pre
                    and self._tail_kind() == "text"
                    and not self._segment_is_only_a_task_list_marker()
                ):
                    # An <hr> in an inline tag in a real block can't interrupt the
                    # block (see the <hr> branches above), but a browser draws it on
                    # a line of its own, so the text on either side of it stays
                    # apart: a line break where the rule was, beside text only, as a
                    # container inside a block draws one (#1403). A rule that ends
                    # the block leaves none, since a final <br> draws no line.
                    self._run_buf.append(_LineBreak("\v"))
                    self._ends_with_line_break = True
                    self._segment_head = "other"
        elif tag == "a":
            href = attr_dict.get("href", "") if self._table_depth == 0 else ""
            if href:
                self._bare_link_url.append(href)
            self._anchor_pushes.append("bare" if href else None)
        elif tag in _INLINE_FORMATTING_TAGS:
            # The true-bare counterpart of the branch above: nothing records on the
            # live counters here, since the block boundaries inside the tag would
            # reset them (#1404). The element does the scoping instead: a stray
            # close names nothing open and is ignored, and an unclosed tag ends
            # with the outer element that contains it (#1391), so nothing leaks
            # past the element's own scope. Text inside it with no block of its own
            # opens the implicit paragraph (handle_data, #1795), which reads it.
            self._open_elements[-1].bare_side = True
            if not _resets_own_style(tag, attr_dict):
                self._record_bare_formatting(_formatting_of(tag))

    def handle_comment(self, data):
        """An HTML comment arrives whole (script/style go through the element stack;
        a comment never opens one). Nothing in it reaches the Doc, but inside an open
        block it draws the boundary #1619's trim needs: the whitespace after it is
        padding after a hidden element, not the block's content."""
        # A comment is the next token after a <pre>: the line break after it stays.
        self._pre_fresh = False
        if (
            not self._hidden_depth
            and self._block_tag is not None
            and not self._in_pre
            and self._table_depth == 0
            and not self._capturing_caption()
        ):
            self._arm_trailing_padding()

    # Nothing in a processing instruction or a declaration reaches the Doc, but each
    # is a token: one right after a <pre> keeps the line break after it (#1229).
    def handle_pi(self, data):
        self._pre_fresh = False

    def handle_decl(self, decl):
        self._pre_fresh = False

    def unknown_decl(self, data):
        self._pre_fresh = False

    def _arm_trailing_padding(self) -> None:
        """A boundary just ended inside the open block — a transparent `</p>` in a
        list item (#1111), or a hidden element: an HTML comment, `<script>`/`<style>`
        block, or an element with hidden/display:none (#1619). Arm the one-shot trim
        _flush_pending_runs does at the block's next flush. A browser shows nothing
        for the hidden element or for the line break markdown-it writes after it
        (`<li>c<!-- … -->\n</li>`), where the item held `['c\n']` and an item's "\n" is
        a paragraph break — an extra empty bullet in the Doc. Not in <pre> (its
        content is code), a table cell (#1221) or a caption, whose text is captured
        raw.

        The text so far is flushed first, but only when the buffer ends at a
        formatting-whitespace edge — the padding the boundary isolates (#1625
        review): the flush puts that edge in a run of its own, where the
        line-break trim in _flush_pending_runs reaches it. A boundary
        mid-text has no padding to isolate, and flushing there split runs
        that belong together: `- [x]<!-- done --> Ship it` flushed `[x]`
        away from `" Ship it"`, and the task-marker check on the item's
        first run missed the checkbox. Without the flush the item's text
        stays one run, and the padding that follows the boundary still
        lands in runs of its own once the boundary's flush ends the
        pre-boundary text — the only kind of run the armed trim drops.

        The flush also waits when everything buffered in the segment so far
        is formatting whitespace (#1625 review): a loose item that opens
        with the comment — `- <!-- x -->` renders `<li>\n<!-- x -->\n<p>…` —
        has nothing but the item's own `"\n"` padding there, and flushing
        it moved that padding into _pending_runs, where the transparent-<p>
        and item-heading checks (both `not self._pending_runs`) no longer
        saw a fresh item and let the <p> interrupt it — the item lost its
        bullet. Unflushed, the padding stays in the run buffer, where the
        li-to-<p> transparent path drops it as the padding it is.

        A boundary that arrives while the trim is still armed — only formatting
        whitespace since the last one, as in `item <!-- a --> <!-- b -->` — keeps
        that arm's edge run (#1710): the whitespace between the two is padding
        to both, and flushing it made it the edge run in place of `item `, whose
        trailing space then stayed."""
        if (
            not self._in_pre
            and not self._block_implicit
            and all(
                isinstance(r, Run) and _is_formatting_whitespace(r.text) for r in self._pending_runs
            )
            and (not self._run_buf or _is_formatting_whitespace("".join(self._run_buf)))
        ):
            self._padding_leads_segment = True
        if self._trailing_padding and not self._padding_after_content:
            return
        self._padding_after_content = False
        buffered = "".join(
            r.text if isinstance(r, Run) else _IMAGE_PLACEHOLDER for r in self._pending_runs
        ) + "".join(self._run_buf)
        if (
            self._run_buf
            and self._run_buf[-1].endswith(tuple(_ASCII_FORMATTING_WHITESPACE))
            and not _is_formatting_whitespace(buffered)
        ):
            self._flush_run()
            # The run this flush ended at the boundary is the only one whose
            # trailing edge can be the boundary's padding (#1703): an edge the
            # authored text owned — a code run's, a link's — never goes.
            if self._pending_runs:
                self._padding_edge_run = self._pending_runs[-1]
        elif self._run_buf and not _is_formatting_whitespace("".join(self._run_buf)):
            # No flush — the pre-boundary text does not end at a whitespace
            # edge — so the run still in the buffer grows past the boundary,
            # and the whitespace it gains after it is padding (#1703). A buffer
            # holding only formatting whitespace has no pre-boundary text to
            # share a run with (#1710): it is padding itself, which the pop
            # drops whole, or which a transparent `<p>` drops from the buffer.
            self._padding_edge_shared = True
        self._trailing_padding = True

    def handle_endtag(self, tag):
        tag = _PRE_ALIASES.get(tag, tag)
        self._pre_fresh = False  # the next token after a <pre>, as a start tag is
        # Text still buffered when a close tag arrives was typed inside the elements
        # that close is about to pop, so it must keep the formatting they record
        # (#1404): flush it while they are all still on the stack, before
        # _pop_elements removes them — the flushes the close paths run below happen
        # after the pop. Only the element-recorded side needs this; the live counters
        # a guarded inline tag bumps don't change at pop time, so with no bare
        # formatting element open the buffer keeps flushing exactly where it does
        # today. Only an end tag whose pop changes the recorded style flushes
        # (#1714): a hidden element's close or an end tag naming nothing open would
        # otherwise move the buffered text out of _run_buf, where the later steps
        # that trim it (an interrupting block's line-break trim) look (#1404
        # review), and an inner <b> of a nested <b><b> would split one bold run.
        if self._run_buf and self._bare_formatting_open:
            target = self._close_target(tag)
            if target is not None and self._popping_changes_bare_style(target):
                self._flush_run()
        # An end tag closes the element it names and everything still open inside it,
        # innermost first, as a browser's does (#1391): an unclosed <b>, hidden <video>,
        # <p> or list ends with its container or cell. One naming nothing open is
        # ignored. The element it names closes under the end tag's own name, so a
        # </ul> closing an <ol> still reaches the list handling as </ul>.
        popped = self._pop_elements(tag)
        if popped is None:
            return
        # A hidden element closing inside an open block draws the same boundary a
        # comment does in handle_comment (#1619): <script>, <style>, hidden or
        # display:none elements, and the elements still open inside them, which
        # close with the tag that names the hidden one.
        if (
            any(element.hidden for element in popped)
            and not self._hidden_depth
            and self._block_tag is not None
            and not self._in_pre
            and self._table_depth == 0
            and not self._capturing_caption()
        ):
            self._arm_trailing_padding()
        for element in popped[:-1]:
            if not element.inert:
                self._close_element(element.tag, element)
        if not popped[-1].inert:
            self._close_element(tag, popped[-1])

    def _close_element(self, tag: str, element: _OpenElement):
        """Everything an element's end tag does once the stack has popped it."""
        # --- block container with no node of its own (#1391) ---
        if element.container_text:
            self._end_anonymous_block()
            return
        # --- block container inside an open block, closing (#1403) ---
        # The break after the container's text goes in only when something of the
        # container arrived in the segment its end tag closes in: a nested block
        # inside it already broke the line (the segment changed; a fresh segment
        # holds only what followed that block), and an empty container draws no
        # line of its own. Where the tail already ends in a line break, the
        # boundary is that break, as a <br> at a block's edge is. Nothing follows
        # the container yet, so _ends_with_line_break hands this break to
        # _drop_final_line_break when no text ever does follow. The generic path
        # below still flushes, keeping the container's text its own run.
        if (
            element.container_in_block is not None
            and self._block_tag is not None
            and self._table_depth == 0
            and not self._in_pre
        ):
            mark, epoch = element.container_in_block
            mark = mark if epoch == self._segment_epoch else 0
            if self._segment_visible_size() > mark and self._tail_kind() != "break":
                self._run_buf.append(_LineBreak("\v"))
                self._ends_with_line_break = True
                self._segment_head = "other"
        # --- <caption> (#1402) ---
        # Only a caption that was capturing (table scope, no cell open) lands
        # here; a <caption> typed inside a cell never set its table's flag and
        # closes as the unrecognized tag it always was.
        if tag == "caption" and self._capturing_caption():
            self._finish_caption()
            return
        # --- table structure ---
        if tag == "table":
            # A cell left open has no </td> to drop what it held.
            self._cell_held_runs = []
            appended_to_cell = False
            caption_break_pending = False
            if self._table_stack:
                tb = self._table_stack.pop()
                # The <pre> count of the cell (or caption) this table opened in,
                # saved at its start tag, goes back to it (#1550). Consumed
                # here: a table that opened at table scope saved nothing, and
                # restoring an earlier table's save again would bring back a
                # <pre> that closed with the table it belonged to (PR #1586
                # review).
                self._cell_pre_depth = (
                    self._table_stack[-1].saved_cell_pre_depth if self._table_stack else 0
                )
                if self._table_stack:
                    self._table_stack[-1].saved_cell_pre_depth = 0
                node = tb.build(self._grid_budget)
                caption = tb.caption_paragraphs
                # The caption is the table's own text, so it reads above it, as a
                # browser draws it (#1402) — one paragraph per captured stretch,
                # so a reopened caption reads as its own line, never joined with
                # the first (#1550). Inside a cell it reads ahead of the nested
                # table the same way, one stretch per line.
                fields = (
                    {
                        **self._blockquote_fields(),
                        **self._list_item_fields(),
                    }
                    if self._table_depth == 1
                    else None
                )
                if caption:
                    if fields is not None:
                        for chunk in caption:
                            self._nodes.append(Paragraph(runs=chunk, **fields))
                    elif self._table_stack and self._table_stack[-1].in_cell:
                        target = self._table_stack[-1]
                        for chunk in caption:
                            target.append_caption_runs(chunk)
                        if node is None:
                            # The table built no node, so nothing structural
                            # follows its caption in the cell: a pending break
                            # after the last stretch keeps any cell text after it
                            # off the caption's line, drawn only when such text
                            # or table arrives — never as a trailing blank line
                            # at the cell's end (#1550, PR #1586 review). A
                            # table with rows is a block of its own and needs
                            # none.
                            target.append_caption_runs([], break_after=True)
                            caption_break_pending = True
                if node is not None:
                    if fields is not None:
                        for name, value in fields.items():
                            setattr(node, name, value)
                        self._nodes.append(node)
                    elif self._table_stack:
                        self._table_stack[-1].append_nested_table(node)
                        appended_to_cell = True
            self._table_depth -= 1
            # #1418: back inside an open cell, the text that follows starts on the
            # line after the block that just closed, so its leading spacing
            # collapses (see handle_data) — but only when a table node was really
            # appended to that cell, or a no-rows table left a caption's break
            # pending there (#1586 review): that pending break keeps the text
            # off the caption's line, and the spacing between </table> and the
            # text is the start of the new line it draws. An empty
            # <table></table> builds no node and leaves no caption, so the text
            # on either side keeps the spacing the source put there, as on
            # develop ("Before After", not "BeforeAfter"). Outside a cell there
            # is nothing to trim.
            self._cell_after_table = (
                (appended_to_cell or caption_break_pending)
                and bool(self._table_stack)
                and self._table_stack[-1].in_cell
            )
            if self._table_depth == 0:
                self._resume_interrupted_block("table")
            return

        if self._table_depth >= 1 and self._table_stack:
            tb = self._table_stack[-1]
            if tag == "tr":
                tb.end_row()
                return
            if tag in _TABLE_SECTIONS:
                tb.section_alignment = None  # then the generic path, as at the start tag
            if tag in ("td", "th"):
                is_header = tag == "th"
                runs = self._flush_pending_runs()
                self._cell_held_runs = []
                self._cell_pre_depth = 0
                self._cell_after_table = False
                if is_header:
                    self._bold_depth -= 1
                tb.end_cell(runs)
                return

        # --- list context ---
        # _list_ordered pops unconditionally (#382) — not gated on the popped
        # entry's own type matching this closing tag, the way an earlier
        # version of this code did. That gate meant a mismatched close (e.g.
        # an <ol> closed by a stray </ul>) silently skipped the pop instead
        # of performing it, permanently leaving _list_ordered one level too
        # deep for the rest of the document — every subsequent
        # BulletItem.depth (len(self._list_ordered) - 1) came out off by one,
        # confirmed live to bleed into completely unrelated, later, correctly
        # well-formed lists. A closing </ol> or </ul> always means "one fewer
        # list is open" regardless of which of the two opened it, so this
        # pops by count, matching every open tag's own unconditional push
        # above.
        #
        # The pop happens *before* _resume_interrupted_block runs (#450):
        # resuming a list-interrupted block frame is itself matched by depth
        # now (see _resume_interrupted_block), which needs the already-popped
        # count to tell whether the interrupting list construct — however its
        # own open/close tags were paired — has actually closed.
        if tag in ("ol", "ul"):
            if self._list_ordered:
                self._list_ordered.pop()
                self._list_ids.pop()
                self._list_seen_item.pop()
            self._resume_interrupted_block(tag)
            return

        # --- blockquote (#476) ---
        # Resume before decrementing depth: if a block was left open right up
        # to this close tag (e.g. malformed HTML missing its own inner close
        # tag), _resume_interrupted_block's own pre-resume flush must still
        # see this content as inside the blockquote (depth not yet
        # decremented) — mirroring how _emit_block_node reads
        # the open blockquotes fresh at flush time everywhere else.
        if tag == "blockquote":
            self._resume_interrupted_block("blockquote")
            if self._blockquote_ids:
                self._blockquote_ids.pop()
            return

        # --- pre / code block ---
        if tag == "pre" and self._table_depth == 0 and self._block_tag == "pre":
            # Images are never appended to _pending_runs while self._in_pre is
            # True (see the img handling in handle_starttag) — this filter is
            # a type-narrowing no-op, not a behavior change. list[Run | Image]
            # is kept (rather than list[Run]) because handle_endtag reuses
            # `runs` as one function-scoped variable across several branches
            # (table cells, generic block tags) that do need list[Run |
            # Image] — Python's list invariance means a genuinely list[Run]
            # local here still couldn't be passed to Paragraph(runs=...)'s
            # list[Run | Image] parameter below without the same cast, so the
            # isinstance filter in the join just below stays for the same
            # reason.
            runs: list[Run | Image] = [r for r in self._flush_pending_runs() if isinstance(r, Run)]
            # Strip trailing newline that markdown adds inside <pre> content
            last = runs[-1] if runs else None
            if isinstance(last, Run) and last.text.endswith("\n"):
                last.text = last.text.rstrip("\n")
                if not last.text:
                    runs.pop()
            # A *resumed* <pre> (interrupted by a nested table/etc, then
            # reopened via _resume_interrupted_block) whose trailing flush is
            # whitespace-only is markup-formatting noise, not authored <pre>
            # content — the same fresh-vs-resumed distinction _emit_block_node
            # already draws for <p>/<li>/headings (#401/#402), #443. A
            # *fresh* <pre> keeps its whitespace unconditionally, since every
            # character inside <pre> is normally significant. But a resumed
            # segment that dropped genuinely unsupported content (e.g. a
            # <hr> inside <pre>) must still get a boundary node even when its
            # remaining flush is whitespace-only or empty — the same
            # preserve_if_empty guarantee _emit_block_node gives every other
            # block type — otherwise the dropped content leaves no trace at
            # all in the resulting doc (QA round 1, PR #515). And, mirroring
            # _emit_block_node's own #444 fix: a resumed <pre> whose trailing
            # flush is whitespace-only but contains a character
            # _is_formatting_whitespace doesn't recognize as ordinary ASCII
            # formatting whitespace (e.g. the "\xa0" a decoded "&nbsp;"
            # becomes) is still genuinely-authored content, not the
            # markup-formatting noise this whole check exists to filter out
            # of the resumed case — an indentation artifact between a
            # nested table's close tag and this <pre>'s own close tag is
            # always plain ASCII whitespace. As in _emit_block_node, the
            # preserved runs are then stripped of that formatting whitespace
            # (PR #772 QA round 1, finding 1) — but only when this segment
            # is whitespace-only to begin with (`not text.strip()`): a
            # resumed <pre> can also carry genuine multi-line content of its
            # own (is_resumed_authored_whitespace is True there too, since
            # real text isn't all-formatting-whitespace either), and that
            # content's own newlines are real, significant <pre> text, not
            # noise to strip — they're handled separately at write time via
            # the Courier-New "\n"→"\v" substitution (#719), same as any
            # other code paragraph.
            text = "".join(r.text for r in runs if isinstance(r, Run))
            is_fresh_pre_whitespace = not self._block_resumed and bool(runs)
            is_resumed_authored_whitespace = _is_resumed_authored_whitespace(
                self._block_resumed, runs, text
            )
            if not text.strip() and is_resumed_authored_whitespace:
                runs = _strip_formatting_whitespace(runs)
            if (
                text.strip()
                or is_fresh_pre_whitespace
                or is_resumed_authored_whitespace
                or self._block_had_unsupported_content
            ):
                self._nodes.append(
                    Paragraph(runs=runs, **self._blockquote_fields(), **self._list_item_fields())
                )
            self._block_tag = None
            self._in_pre = False
            self._resume_interrupted_block("pre")
            return

        # --- a block tag whose start stayed local to a container's stretch ---
        # Its start tag opened no block (see handle_starttag), so its end tag
        # closes none: it draws only the line the container's box shows after
        # its text (#1551). Ahead of every branch below that matches by tag
        # alone (#1699): an outer block of the same tag read this end tag as its
        # own, closed early, and the text after it was dropped or lost the
        # outer block's style — `<p><div>a<p>b</p>c</div></p>` lost "c".
        if element.local_block:
            if (
                self._block_tag is not None
                and self._table_depth == 0
                and not self._in_pre
                and self._tail_kind() == "text"
            ):
                self._flush_run()
                self._run_buf.append(_LineBreak("\v"))
                self._ends_with_line_break = True
                self._segment_head = "other"
            return

        # --- heading that is a list item's own text (#1094) ---
        # The item ends with its heading: anything after it in the <li> is a block
        # inside the item, so the item is emitted here and its later segment resumed.
        # If a nested block interrupted the item first, the item was emitted then, and
        # this end tag only closes the heading. A heading opened as a block of its own
        # (self._block_tag == tag) closes through the block-element branch below.
        if (
            tag in _HEADING_TAGS
            and self._table_depth == 0
            and self._li_heading_tags
            and self._li_heading_tags[-1] == tag
            and self._block_tag != tag
        ):
            self._li_heading_tags.pop()
            if self._block_tag == "li" and self._li_heading_level == int(tag[1]):
                runs = self._flush_pending_runs()
                self._emit_block_node(
                    "li", runs, preserve_if_empty=self._block_had_unsupported_content
                )
                self._open_block("li", resumed=True, named_style=None)
            return

        # --- the </p> of a <p> a container split (#1551) ---
        # The container already closed its block (see
        # _close_paragraph_at_container); this end tag is the boundary a
        # browser's stray-</p> empty <p> draws. The continuation block the
        # window grew ends here — "z" and "after" sit on separate lines, as a
        # browser draws them — the inline state the split kept alive closes
        # with the element, so nothing leaks past it, and an interrupted block
        # (a <p> that opened inside a list item, #1094) resumes, as its own
        # </p> always resumed it — where the frame left on _block_stack made a
        # later </p> resume it instead, and text after it parse as the item's.
        if tag == "p" and element.p_split:
            self._p_splits_open -= 1
            if self._block_tag == _ANONYMOUS_BLOCK:
                self._end_open_block_text()
            self._close_dangling_inline_formatting()
            self._resume_interrupted_block("p", owns_frame=element.pushed_frame is not False)
            return

        # --- transparent paragraph inside a list item (#1111) ---
        # Its start tag opened no block of its own, so there is nothing here to
        # emit: the item's `</li>` builds the BulletItem from the runs collected
        # in the meantime. Flushing at this boundary keeps the paragraph's text,
        # and arming the trim makes the `</p>`-to-next-tag padding that
        # handle_data buffers next land outside the item's runs. A <p> inside a
        # container-in-block is not the item's transparent wrapper — its break
        # is the local one below (#1551).
        if (
            tag == "p"
            and self._block_tag == "li"
            and self._table_depth == 0
            and not self._in_block_container()
        ):
            self._arm_trailing_padding()
            return

        # --- block elements ---
        if tag in _BLOCK_TAGS and self._table_depth == 0 and self._block_tag == tag:
            runs = self._flush_pending_runs()
            self._emit_block_node(tag, runs, preserve_if_empty=self._block_had_unsupported_content)
            self._block_named_style = None
            self._block_tag = None
            self._resume_interrupted_block(tag, owns_frame=element.pushed_frame is not False)
            return

        # --- a block tag closing inside an in-block container (#1551) ---
        # The same line its start tag draws (see handle_starttag): a </p> after
        # text ends that paragraph's line, as the container's box shows it.
        # The same guards the start-tag side has: never inside a table cell
        # (#1551 review — a block boundary inside one is not the container's
        # box, and "x\vy" in the cell lost develop's "xy"), never in <pre>.
        if (
            self._in_block_container()
            and tag in _BLOCK_TAGS
            and self._table_depth == 0
            and not self._in_pre
            and self._tail_kind() == "text"
        ):
            self._flush_run()
            self._run_buf.append(_LineBreak("\v"))
            self._ends_with_line_break = True
            self._segment_head = "other"
        # --- a block tag closing inside a caption (#1550) ---
        # The same line its start tag draws (see handle_starttag): a </p> after
        # the caption's text ends that paragraph's line, as a browser's caption
        # box shows it.
        if self._capturing_caption() and tag in _CAPTION_BREAK_TAGS and self._tail_kind() == "text":
            self._flush_run()
            self._run_buf.append(_LineBreak("\v"))
            self._ends_with_line_break = True

        # --- inline elements / unrecognized tags ---
        # _pop_elements already took a counted element out of _tag_depth.
        # The split <p>'s own inline end tags count here too (#1587 review):
        # while _p_splits_open holds — no block or table open — an inline
        # tag the <p> holds closes in its continuation, where the text-only
        # gate left its depth raised: `<p><b>a<div>b</div></b>c</p>` kept "c"
        # bold, where the count lowers and "c" reads plain as on develop.
        if self._in_text_content() or (self._p_splits_open and self._table_depth == 0):
            # A bare-side tag (#1404) raised no counter, so it lowers none: what
            # it recorded left the running union when _pop_elements took it off
            # the stack, and one whose own style reset it recorded nothing; a
            # clamped decrement would lower a count a block-side tag of the same
            # kind still holds (#1714). Nor does it flush: handle_endtag flushed
            # before the pop when the pop changed the style, and otherwise the
            # text on both sides of the close reads alike and stays one run.
            if not element.bare_side:
                self._flush_run()
                self._close_inline_counter(tag)
        elif tag == "a":
            self._close_anchor()

    def _close_inline_counter(self, tag: str) -> None:
        """Lower the live counter, or pop the stack entry, that `tag`'s block-side
        start tag raised (see handle_starttag)."""
        if tag in _INLINE_BOLD:
            self._bold_depth = max(0, self._bold_depth - 1)
        elif tag in _INLINE_ITALIC:
            self._italic_depth = max(0, self._italic_depth - 1)
        elif tag in _INLINE_UNDERLINE:
            self._underline_depth = max(0, self._underline_depth - 1)
        elif tag in _INLINE_STRIKE:
            self._strike_depth = max(0, self._strike_depth - 1)
        elif tag in _INLINE_BASELINE:
            self._close_baseline(_INLINE_BASELINE[tag])
        elif tag in _INLINE_MARK:
            self._mark_depth = max(0, self._mark_depth - 1)
        elif tag == "a":
            self._close_anchor()
        elif tag in _INLINE_CODE and not self._in_pre:
            self._code_depth = max(0, self._code_depth - 1)
        elif tag == "pre":
            was_caption_pre = self._cell_pre_depth > 0 and self._capturing_caption()
            self._cell_pre_depth = max(0, self._cell_pre_depth - 1)
            if was_caption_pre:
                self._strip_caption_pre_final_break()

    def _release_cell_whitespace(self):
        """Write held cell whitespace (see handle_data) ahead of the content about to
        be added, as the runs it was held as."""
        if self._cell_held_runs:
            self._flush_run()
            self._pending_runs.extend(self._cell_held_runs)
            # Back in the segment, back in the running count (#1551).
            self._pending_visible += sum(_visible_len(r.text) for r in self._cell_held_runs)
            self._cell_held_runs = []

    def _hold_cell_whitespace(self, text: str):
        """Hold `text` as a run with the current style and link (see handle_data)."""
        self._flush_run()
        self._run_buf.append(text)
        self._note_text(text)
        self._flush_run()
        held = self._pending_runs.pop()
        assert isinstance(held, Run)  # _flush_run just made it from non-empty text
        self._cell_held_runs.append(held)
        # The run left the segment for the hold list; its visible length goes
        # with it in the running count (#1551).
        self._pending_visible -= _visible_len(held.text)

    def _strip_caption_pre_final_break(self):
        """Drop the final line break of a <pre> that just closed inside the
        caption being captured — the same newline the body </pre> strips
        ("markdown adds it inside <pre> content"), which the caption path had
        already written "\v", so the caption's own edge trim, which strips
        ASCII formatting whitespace, never reached it: a fenced code block
        `<pre><code>x\n</code></pre>` read as `x` plus an empty line (PR #1586
        review). Runs here, not the raw buffer, because a </code> before
        </pre> already flushed them."""
        while self._pending_runs and isinstance(self._pending_runs[-1], Run):
            text = self._pending_runs[-1].text
            stripped = text.rstrip("\v")
            if stripped == text:
                break
            if stripped:
                self._pending_runs[-1].text = stripped
                break
            self._pending_runs.pop()

    def _close_anchor(self):
        """Pop whatever href the matching <a> start tag pushed, and nothing
        else (#994)."""
        if not self._anchor_pushes:
            return
        pushed = self._anchor_pushes.pop()
        if pushed == "block" and self._link_url:
            self._link_url.pop()
        elif pushed == "bare" and self._bare_link_url:
            self._bare_link_url.pop()

    def _finish_caption(self):
        """Stop capturing <caption> text and keep it on the innermost table
        builder (#1402). Called by </caption>, by the first table-structure tag
        (or a second <caption>) inside the caption (a browser's parser closes it
        there), and by the unwind that closes an unclosed caption with its table.
        The captured stretch is its own paragraph-to-be: a caption reopened
        later reads as its own line, never joined with this one (#1550)."""
        tb = self._table_stack[-1]
        tb.in_caption = False
        # Read before _take_caption_runs resets it: a stretch that held a <br>
        # is one empty line in a browser, whatever its tag, so it stays as an
        # empty paragraph even when its final break was dropped (#1550). On the
        # builder, so a <br> outside this caption's own capture — an earlier
        # paragraph, a cell of a table nested inside it — can't leak in (PR
        # #1586 review).
        had_break = tb.caption_had_break
        runs = self._take_caption_runs()
        if runs or had_break:
            tb.caption_paragraphs.append(runs)

    def _take_caption_runs(self) -> list[Run | Image]:
        """Take the caption's buffered runs and process them as caption text
        (#1402): leading/trailing formatting whitespace collapsed, soft breaks
        one space, a <br> at the end no line. Also called when a table nests
        inside the caption, which moves its runs so far to the table builder as
        their own captured stretch (PR #1459 review, #1550).

        A caption's <pre> keeps its own line breaks (#1550): the text captured
        inside one is written "\v" as it arrives (see handle_data), the code's
        own hard breaks, so the soft-break collapsing below leaves them alone —
        while the text outside the <pre> keeps collapsing as a browser shows it
        (PR #1586 review).

        The caption path resets _ends_with_line_break and _segment_had_line_break
        as _open_block does for a block, and this caption's captured <br> flag
        with them: the flags are per-segment, and the segment after the caption —
        a row's cells, or the document after the table — starts clean, as does
        the caption's next stretch, after a nested table or a second <caption>
        (#1550)."""
        self._flush_run()
        runs, self._pending_runs = self._pending_runs, []
        # The taken text left the segment: both lists are empty by construction
        # here (the flush consumed the buffer into the swap), so the running
        # count and the marker state restart with them (#1551).
        self._pending_visible = 0
        self._buffer_visible = 0
        self._segment_head = "empty"
        # A browser collapses a caption's leading/trailing formatting
        # whitespace; keep it out of what the caption becomes. Authored
        # "&nbsp;" is not ASCII whitespace and stays (#444).
        while runs and isinstance(runs[0], Run) and _is_formatting_whitespace(runs[0].text):
            runs.pop(0)
        while runs and isinstance(runs[-1], Run) and _is_formatting_whitespace(runs[-1].text):
            runs.pop()
        if runs and isinstance(runs[0], Run):
            runs[0].text = runs[0].text.lstrip(_ASCII_FORMATTING_WHITESPACE)
        if runs and isinstance(runs[-1], Run):
            runs[-1].text = runs[-1].text.rstrip(_ASCII_FORMATTING_WHITESPACE)
        # A caption's text is HTML, not plain lines: its source line breaks are
        # soft breaks a browser shows as one space (or nothing next to a <br>),
        # and a <br> that ends it draws no line — the same rules every block's
        # text gets in _emit_block_node (#1230). The line breaks of a <pre>
        # inside the caption are already "\v" (see handle_data), so the
        # collapsing leaves them hard, as the code's own — and its "\v"-adjacent
        # pass stays off here too, or those code breaks read as a <br>'s and
        # each code line lost its leading indentation (#1587 review). Built
        # straight from the raw runs, a caption that wrapped across source
        # lines reached the Doc as two paragraphs, and a trailing <br> left an
        # empty line under it.
        runs = _collapse_soft_breaks(runs, beside_break=False)
        if self._ends_with_line_break:
            runs, _ = _drop_final_line_break(runs)
        self._ends_with_line_break = False
        self._segment_had_line_break = False
        if self._table_stack:
            self._table_stack[-1].caption_had_break = False
        return runs

    def _note_text(self, text: str):
        """Raw text joined the run buffer: add its visible length to the running
        count and feed the task-list-marker state machine (#1551). Every path
        that appends to _run_buf goes through here, so the count and the state
        can't drift from the buffered pieces they summarize."""
        visible = _visible_len(text)
        self._buffer_visible += visible
        self._segment_head = _task_marker_head(self._segment_head, text)
        if visible:
            self._note_content()

    def _note_content(self) -> None:
        """Visible content joined the open segment: text with more than formatting
        whitespace, or an image. Content after an armed boundary means the block
        no longer ends at it, so its authored edges are its own (#1710):
        `<p>a<!-- c -->b </p>` keeps `ab `, and `<p>x<!-- c --><code>a </code></p>`
        the code's `a `. The trim then takes only the segment's final source line
        break (_flush_pending_runs). A later boundary arms it in full again."""
        if self._trailing_padding:
            self._padding_after_content = True
            self._padding_edge_run = None
            self._padding_edge_shared = False

    def handle_data(self, data):
        if self._hidden_depth:
            return
        # html_to_ast made every source CR an LF, so a CR here came from a "&#13;"
        # reference. A browser draws it as a space, in <pre> too (CSS Text treats a CR
        # like a space), and the Docs API drops it: left in, the words beside it
        # joined, and every request position after it counted a character the Doc
        # doesn't hold, which failed the batch (PR #1799 QA round 3).
        data = data.replace("\r", " ")
        if self._pre_fresh:
            # The one line break a browser's parser ignores right after <pre> or
            # <listing>, in the body, a cell or a caption; any other is the code's.
            self._pre_fresh = False
            data = _without_first_line_break(data)
            if not data:
                return
        if self._capturing_caption():
            # #1402: caption text is captured raw (inline styles still apply —
            # the inline-tag gate below reads the same depths), and trimmed of
            # formatting whitespace when the caption closes (_close_element).
            # Non-whitespace data ends a <br> run here as it does in the
            # block-text path below, so _finish_caption drops only a <br> that
            # ends the caption.
            if not all(c in _ASCII_FORMATTING_WHITESPACE for c in data):
                self._ends_with_line_break = False
            if self._cell_pre_depth > 0:
                # Inside a <pre> of this caption: the code's own line breaks are
                # hard breaks, written "\v" now so the soft-break collapsing at
                # the caption's close leaves them — only the text inside the
                # <pre> keeps them, and the text outside keeps collapsing as a
                # browser shows it (PR #1586 review).
                data = data.replace("\n", "\v")
            self._note_text(data)
            self._run_buf.append(data)
            return
        # An "&nbsp;" draws a line in a container, as source indentation doesn't.
        if data and not _is_formatting_whitespace(data) and self._can_open_anonymous_block():
            self._open_block(_ANONYMOUS_BLOCK, resumed=False, named_style=None, anonymous=True)
        # Table-cell text and open-block text are independent triggers that happen
        # to be buffered the same way today; kept as separate branches so either
        # can diverge without first untangling a merged condition (#638).
        if self._table_depth >= 1 and self._table_stack and self._table_stack[-1].in_cell:
            if self._cell_pre_depth:
                self._release_cell_whitespace()
                self._note_text(data)
                self._run_buf.append(data)
                return
            # Whitespace holding a line break at a segment's edge (the cell's start or
            # end, or either side of a nested table, as in "<td>\n  Intro\n  <table>")
            # became empty paragraphs in the cell (#1073 QA). At the segment's start it
            # is dropped. At the end of the text so far it is held, and written as-is,
            # with its own style and link, only if more content follows; so everything
            # else in a cell parses as before (#1221 is the general question).
            if not (self._run_buf or self._pending_runs):
                if self._cell_after_table:
                    # #1418: the text resuming after a nested table starts a new line
                    # in a browser (a table is a block), so the source spacing
                    # between </table> and that text collapses at the line's start —
                    # whether or not it holds a line break, where the #1073 trim above
                    # took only the kind that did. An authored "&nbsp;" isn't ASCII
                    # whitespace and stays (#444). The flag holds until the cell ends,
                    # so a tag between the table and its text doesn't restore the
                    # spacing either; only this line's start is affected, since real
                    # text lands in the buffer and ends the segment start.
                    data = data.lstrip(_ASCII_FORMATTING_WHITESPACE)
                else:
                    data = _without_line_break_edge(data, leading=True)
            text = _without_line_break_edge(data, leading=False)
            if text:
                self._release_cell_whitespace()
                self._note_text(text)
                self._run_buf.append(text)
            if len(text) < len(data):
                self._hold_cell_whitespace(data[len(text) :])
        elif self._block_tag:
            # Never in <pre>, where the line break and indentation are the code's.
            if (
                (self._block_resumed or self._block_tag == _ANONYMOUS_BLOCK)
                and not self._in_pre
                and not (self._run_buf or self._pending_runs)
            ):
                # A resumed segment starts right after the block that interrupted it,
                # and markdown-it writes a line break there ("<hr />\nmore"), as a
                # container's source does before its text ("<div>\n  text"). Source
                # formatting, like the break before the block (_interrupt_open_block);
                # an authored "&nbsp;" is not ASCII whitespace and stays (#444).
                data = _without_line_break_edge(data, leading=True)
                if not data:
                    return
            if self._block_kind_pending and not _is_formatting_whitespace(data):
                self._settle_top_level_kind()
            if self._block_implicit and self._tag_depth and not self._in_pre:
                # Text inside an inline tag in the implicit paragraph ("x <b>a\nb</b>")
                # is HTML, not the plain lines tagless text is (PR #1802 QA round 1).
                data = self._collapse_tagged_soft_breaks(data)
                if not data:
                    return
            if self._block_implicit and self._ends_with_line_break:
                head, newline, _ = data.partition("\n")
                if newline and all(c in _ASCII_FORMATTING_WHITESPACE for c in head):
                    # Bare text keeps its source line breaks as paragraph breaks, so a
                    # <br> right before one ends a paragraph, where it draws no line
                    # (_drop_final_line_break; PR #1356 QA round 2).
                    self._flush_run()
                    self._pending_runs, _ = _drop_final_line_break(self._pending_runs)
                    self._ends_with_line_break = False
            if not all(c in _ASCII_FORMATTING_WHITESPACE for c in data):
                self._ends_with_line_break = False
            self._note_text(data)
            self._run_buf.append(data)
        elif self._table_depth == 0 and data and not _is_formatting_whitespace(data):
            # Text with no block of its own (#343): bare top-level text, or text
            # inside only inline tags ("<b>Note:</b> rest", #1795), which a
            # browser draws as a line of its own. Open a paragraph so it isn't
            # silently dropped (_open_top_level_paragraph). Opened here, at the
            # text, never at an inline tag's start: an inline tag with no text
            # ("<span></span>") draws nothing, and the tag's style still reaches
            # the run, since a formatting tag or <a> opened with no block around
            # it records its style on its open element (#1404), which _run_style
            # reads. Source whitespace alone opens nothing, but an "&nbsp;" is
            # text, as a container's own text tests it (PR #1802 QA round 1).
            if self._p_splits_open:
                # The text after a container that closed a <p> is that
                # paragraph's continuation (#1551 review), not bare text: it
                # opens a real anonymous block — whose source line breaks
                # collapse, as the <p>'s own text's do, where the implicit
                # paragraph kept them — and it opens with an inline tag of the
                # <p> still open too, whose span the split kept alive, where
                # bare text dropped it. The pending </p> ends it, as a
                # browser's stray-</p> empty <p> draws the boundary.
                data = _without_line_break_edge(data, leading=True)
                if not data:
                    return
                self._open_block(_ANONYMOUS_BLOCK, resumed=False, named_style=None)
            else:
                self._open_top_level_paragraph()
                if self._block_anonymous:
                    # The line break that pretty-printed HTML puts right after the
                    # tag ("<b>\n  Note:") is source layout, as at a container's.
                    data = _without_line_break_edge(data, leading=True)
                    if not data:
                        return
            self._note_text(data)
            self._run_buf.append(data)

    def handle_entityref(self, name):
        text = html_module.unescape(f"&{name};")
        self.handle_data(text)

    def handle_charref(self, name):
        text = html_module.unescape(f"&#{name};")
        self.handle_data(text)

    def _finalize(self):
        """Flush a block left open at end-of-input — the implicit paragraph
        opened for bare top-level text (no closing tag ever arrives for it),
        or malformed HTML missing a final close tag — so trailing content
        isn't silently dropped."""
        self._end_anonymous_block()
        # An unclosed <table> closes as its </table> would: its open cell, row
        # and caption unwind through the ordinary end-tag paths, so the table
        # builds its node and its caption still reads above it instead of the
        # whole table — caption included — vanishing at end of input (#1550).
        while self._table_depth >= 1:
            before = self._table_depth
            self.handle_endtag("table")
            if self._table_depth == before:
                # Defensive only: no table element is left to close, so the
                # counts can't be trusted; don't loop on it.
                self._table_depth = 0
                self._table_stack.clear()
                break
        if self._block_tag is not None:
            runs = self._flush_pending_runs()
            self._emit_block_node(
                self._block_tag, runs, preserve_if_empty=self._block_had_unsupported_content
            )
            self._block_tag = None
            self._block_named_style = None
        for ordered_list in self._ordered_lists.values():
            ordered_list.assign_numbers()


class _TableBuilder:
    """Accumulates rows/cells while parsing a <table>."""

    def __init__(self, alignment: str | None = None):
        self.rows: list[Row] = []
        # What a cell with no alignment of its own inherits (#1095), nearest first:
        # its <tr>, its <thead>/<tbody>/<tfoot>, then the <table>'s style.
        self.table_alignment = alignment
        self.section_alignment: str | None = None
        self.row_alignment: str | None = None
        self.col_widths_from_col: list[float | None] = []
        self._current_row_cells: list[Cell] = []
        self._current_cell: dict | None = None  # metadata for current open cell
        self._cell_col_widths: list[float | None] = []  # widths from <td width>
        self.in_cell = False
        # #1402: this table's own <caption> is capturing its text (see
        # _close_element), as a browser draws it between <table> and its
        # content. On the builder, as in_cell is, so it follows table nesting:
        # a table nested inside the caption has its own builder, and its <tr>
        # never implies this caption's close (PR #1459 review).
        self.in_caption = False
        # True once this table's own caption's current captured stretch held a
        # <br> (#1550): a stretch that held one is one empty line in a browser
        # even when its final break was dropped. On the builder, as the capture
        # is, so a <br> outside the caption's own capture — an earlier
        # paragraph, a cell of a table nested inside it — can't leak in (PR
        # #1586 review). Reset when a capture starts and when a stretch is
        # taken, so each stretch answers for only its own <br>.
        self.caption_had_break = False
        # The <pre> count of the cell (or caption) this table opened in, saved
        # at its start tag and restored at its </table>, so an open <pre> never
        # leaks into a nested table's caption or cells, and the enclosing cell's
        # own count comes back when the nested table closes (#1550).
        self.saved_cell_pre_depth = 0
        # A line break a no-rows nested table's caption left pending at the end
        # of the cell's content (#1550): drawn only when something follows it
        # in the cell — the cell's later text, another caption or a nested
        # table — never as a trailing blank line (PR #1586 review).
        self._pending_cell_break = False
        # ordered content of the open cell
        self._current_children: list[Run | Image | Table] = []
        # The <caption>'s captured stretches (#1402, #1550), kept instead of
        # dropped with all other table-scope text; emitted with the table's node
        # at </table>, one paragraph each, so a reopened caption or a stretch
        # after a nested table reads as its own line, never joined.
        self.caption_paragraphs: list[list[Run | Image]] = []

    def start_row(self, alignment: str | None = None):
        self._current_row_cells = []
        self.row_alignment = alignment

    def end_row(self):
        if self._current_row_cells:
            self.rows.append(Row(cells=self._current_row_cells))
        self._current_row_cells = []
        self.row_alignment = None

    def inherited_alignment(self) -> str | None:
        return self.row_alignment or self.section_alignment or self.table_alignment

    def start_cell(
        self,
        colspan: int,
        rowspan: int,
        is_header: bool,
        width_pt: float | None,
        alignment: str | None = None,
    ):
        self._current_cell = {
            "colspan": colspan,
            "rowspan": rowspan,
            "is_header": is_header,
            "width_pt": width_pt,
            "alignment": alignment,
        }
        self.in_cell = True
        self._current_children = []

    def append_runs(self, runs: list[Run | Image]):
        """Add flushed text runs to this still-open cell's ordered content."""
        # Only runs a reader sees draw a pending caption break (#1586 review):
        # whitespace-only runs — a lone space after </table> — kept the break
        # armed for the content that follows instead of drawing a line that
        # held nothing but that space.
        if _has_content(runs):
            self._flush_pending_cell_break()
        self._current_children.extend(runs)

    def _cell_break(self):
        """One line break at the end of the cell's ordered content, unless the
        line is already broken: a child run ending in "\v" (a <br>) or a nested
        table's block already drew it, and another would read as an empty line
        (#1550)."""
        if not self._current_children:
            return
        last = self._current_children[-1]
        if isinstance(last, Table) or (isinstance(last, Run) and last.text.endswith("\v")):
            return
        self._current_children.append(Run(text="\v"))

    def _flush_pending_cell_break(self):
        """Draw the break a no-rows nested caption left pending (see
        append_caption_runs), if one is."""
        if self._pending_cell_break:
            self._pending_cell_break = False
            self._cell_break()

    def append_caption_runs(self, chunk: list[Run | Image], *, break_after: bool = False):
        """Add a captured caption stretch to this still-open cell's ordered content
        (#1402, #1550). A browser draws the caption above the nested table, so when
        the cell already holds text the caption starts on the line after it — not
        joined onto it, which read the cell as one run-together line, and not after
        a break the cell's last child already drew. break_after leaves the caption's
        own line pending instead of drawing it: for a nested table that built no
        node, nothing structural follows its caption in the cell, so the break that
        keeps later cell text off the caption's line is drawn only when such text
        arrives — never as a trailing blank line at the cell's end (PR #1586
        review)."""
        if chunk:
            self._flush_pending_cell_break()
            self._cell_break()
            self._current_children.extend(chunk)
        if break_after:
            self._pending_cell_break = True

    def append_nested_table(self, table: Table):
        """Add a completed nested <table> to this still-open cell's ordered content."""
        self._flush_pending_cell_break()
        self._current_children.append(table)

    def end_cell(self, runs: list[Run | Image]):
        if self._current_cell is None:
            return
        # The same visible-content gate as append_runs (#1586 review): a
        # no-rows caption's pending break is never drawn by whitespace alone,
        # so a trailing space can't turn it into a blank line at the cell's end.
        if _has_content(runs):
            self._flush_pending_cell_break()
        meta = self._current_cell
        # Record td width for col_widths (first row only)
        if meta["width_pt"] is not None and len(self.rows) == 0:
            self._cell_col_widths.append(meta["width_pt"])
        cell = Cell(
            children=self._current_children + runs,
            colspan=meta["colspan"],
            rowspan=meta["rowspan"],
            is_header=meta["is_header"],
            alignment=meta["alignment"],
        )
        self._current_row_cells.append(cell)
        self._current_cell = None
        self.in_cell = False
        self._current_children = []
        # The cell ended: a break still pending at its end never draws (#1550,
        # PR #1586 review).
        self._pending_cell_break = False

    def build(self, budget: _GridBudget | None = None) -> Table | None:
        if not self.rows:
            return None
        # Prefer <col width> widths; fall back to first-row <td width>
        widths = self.col_widths_from_col or self._cell_col_widths
        return Table(rows=_grid_rows(self.rows, budget), col_widths=widths)


def html_to_ast(html: str) -> list[DocNode]:
    """Parse an HTML string into a list of DocNode objects."""
    parser = _AstParser()
    # A browser normalizes every CRLF and lone CR in its input to LF before it
    # tokenizes (the HTML spec's input-stream preprocessing), so the parser reads one
    # line break, "\n", everywhere: block edges, soft breaks, bare text's lines, a
    # <pre>'s code (PR #1799 QA rounds 1 and 2). A "&#13;" reference decodes to CR
    # after this, as in a browser, where it's drawn as a space, not a line break;
    # handle_data makes it one (round 3).
    parser.feed(html.replace("\r\n", "\n").replace("\r", "\n"))
    parser._finalize()
    return parser._nodes
