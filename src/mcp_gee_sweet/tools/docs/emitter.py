r"""Document AST → Docs API batchUpdate requests.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

AST→Docs API requests, plus the multi-phase table fill (nested tables, cell styling).

- Bullet depth is encoded as leading `"\t"` on each paragraph's text, and
  `createParagraphBullets` computes levels only within one call. So each top-level list
  gets exactly one call over its whole range, nested lists of either type included; one
  call per paragraph creates separate lists and breaks numbering. `_bullet_lists`
  (#1072) returns each top-level list with the lists nested in it that aren't merged
  into it: every list of the other type, and a same-type list that follows another
  sublist under the same item (which restarts). A top-level list's range spans every
  item nested in it, a trailing nested list's too, or that list's tabs go unconsumed.
  Each of those is then taken back out, parent before child (`_top_list_requests`:
  delete its bullets, zero its indent, re-insert its tabs, anchor-wrap it with its own
  preset), so the outer list keeps counting past it. A `createParagraphBullets` range
  containing an already-listed paragraph joins the unlisted ones to that paragraph's
  list (confirmed live), so the outer call can't come last. A range whose preceding
  paragraph is in a same-preset list joins that list too (confirmed live, #1241), so a
  nested list's anchor wrap puts a barrier paragraph before its anchor (`barrier=True`).
  Each `BulletItem` carries `list_path`, the ids of its enclosing `<ul>`/`<ol>` lists
  (`html_parser._push_list`), captured when its block segment opens (`_block_lists`),
  since an unclosed `<li>` is flushed after `</ul>` pops. An open list that doesn't
  enclose an item is closed first (`_encloses`), and a shallower item rejoins the
  block's first list only from a list enclosing it (`_rejoins_root`), so two adjacent
  same-type lists stay two Docs lists at any depth; an item without ids groups by depth
  and type alone. A nested list re-inserts and re-consumes its own tabs, so each item's
  tabs are consumed once, net.

- No request writes a list's start number (`docs/design/list-start-numbers.md`, #1118),
  so `_resolve_list_starts` runs first in `ast_to_requests`, on a list of its own, never
  mutating the caller's nodes. A top-level list that counts up from where the last
  top-level list stopped, in the same quote, joins it, unless another list or a block
  that would read back as inside the item (`_reads_as_inside_item`: a table, an empty
  paragraph, a quote two deep) comes between. `_bullet_lists` extends that list
  (`continuing` maps each list id to the one it joins) and records the blocks between in
  its `continuations` (`between_lists`), which come back out at the end of
  `_top_list_requests` and take their indent back after the bullet pass
  (`_deferred_indent_request`). Any paragraph in the range loses its own leading tabs to
  `createParagraphBullets`, so `_top_list_requests` allows for them
  (`block_tabs_before`) and puts them back with the block's bullet (`_leading_tabs`); a
  block inside an item goes through the same path. Any other such list becomes literal
  text (`_literal_item`): a `Paragraph` or `Heading` with `literal_item_level`, its runs
  opening with the marker (`literal_list_marker`, the level's own glyph) and a tab, at
  the list level's hanging indent, starting further left when the marker wouldn't clear
  the tab stop (`_literal_item_gap`), so its text stays where the blocks and sublists
  under it sit. Inside a list it's a block in its parent item, so that list keeps
  counting. `doc_to_ast._literal_marker` reads it back as a `BulletItem` only from the
  whole signature (no bullet, the hanging indent, the marker that level writes). A
  quoted one reads only at level 0 with a digit marker: an indent adds list level to
  quote depth and nothing in the Doc separates them, so never try to recover a nested
  one's level (it stays a paragraph, PR #1368). The anchor pass uses the same check
  (`literal_marker_length`, bullet included). `_bullet_lists` also rejoins a top-level
  ordered item to its own source list past a block that ended it (`_joins_last_list`),
  and a quote separator carries the shallower item of the two nodes around it
  (`_separator_list_fields`).

- A list's preset is its items' (`_item_preset`), so an open bullet task item is in a
  native checklist (`BULLET_CHECKBOX`, #1280), apart from the plain items beside it. A
  checked one can't be: no Docs API field sets or reports a box's checked state. After
  `_resolve_list_starts`, `_checked_stand_ins` makes it a `_literal_item` whose marker is
  `CHECKED_MARKER`, so it splits a top-level checklist in two, which shows nowhere, and
  inside another list it's a block in its parent item. A quoted nested one stays a disc
  item with the glyph in its text, and a numbered task item keeps its number and glyph.

- A run with no depth-0 item is wrapped with a throwaway 0-tab anchor paragraph (insert,
  create over range +1, delete), so every item's `nestingLevel` equals its depth,
  unclamped. A fragment whose parents were dropped rendering deeper than expected is
  intended (#714). Each `bullet_run_requests` entry is therefore a list of requests.

- A block inside a list item (`list_depth`, #1094) doesn't end its list in
  `_bullet_lists`: it closes the lists deeper than its item and is recorded in its
  top-level list's `continuations`, so the next item continues the list. One inside the
  list's range is bulleted along with it and taken back out with
  `deleteParagraphBullets` at the end of `_top_list_requests`, after every nested list,
  since a nested list's re-bulleting would catch it again; it has no depth-tabs, so a
  nested list's tab re-insert skips it. Docs numbers by `listId`, so the items after it
  keep counting (confirmed live). Its indent (the item's text indent, plus 36pt per
  quote level), quote border and spacing are set after the bullet pass, like a quoted
  `BulletItem`'s; a table's goes on its placeholder. `_block_indents` is the one place
  list and quote indents combine, for a quoted item, a block inside an item and a quoted
  table; build any new indent through it. A quote separator between two quotes in one
  item carries the item's `list_depth`. A `BulletItem` with `heading_level` gets that
  `HEADING_N` style in phase 1; `createParagraphBullets` keeps it.

- Tab consumption shifts later positions, so the bullet pass runs after all other
  per-node requests and before the `insertTable` pass, latest-position-first. Each
  `_PendingTable` position is decremented by the cumulative tab count of the runs before
  it (`utf16_len`, not `len`).

- `insertTable` gives the table its indent, which no API field can reset afterward, and
  every empty cell its text style, from the paragraph at the insertion point. So each
  table gets a placeholder paragraph in the phase-1 text, reset to plain after the
  bullet pass by `_table_placeholder_requests` (a table between two same-preset list
  items sits inside their one bullet range; a quoted table's wrapper is placed by its
  quote, below). The table is inserted there, and the placeholder, pushed past the
  table, is deleted by the `deleteContentRange` right after the `insertTable`
  (`_inserted_table_length`). Never insert a table at the start of the next block's
  text: it takes that block's indent and first-character style (#1097).
  `_positional_insert_tail_start` keeps that delete in the positional tail by its place
  after an `insertTable`. A table nested in a cell has no placeholder: it lands right
  after the cell's text, so its `insertTable` is followed in the same batch by
  `_nested_table_style_reset`, one `updateTextStyle` (`fields: "*"`) over the table and
  the next paragraph's mark, since its cells and the text after it otherwise took that
  text's style (#1321). Every cell's text is likewise cleared of all character styles
  before its runs set their own (`_text_fill_requests`).

- A quoted table (#1122) goes in the one cell of a 1x1 wrapper table whose left cell
  border is the quote bar, since a table can't take a paragraph border
  (`_wrap_quoted_tables`, `Table.quote_bar`;
  `docs/design/blockquote-representation.md`). The wrapper takes the table's quote and
  list placement and the table inside takes none, and the caller's node is never
  mutated. Its placeholder sits `_QUOTE_BAR_OFFSET_PT` left of the quote's indent and
  its cell's left padding is the same, so the bar lines up with the quote's and the
  table with the quote's text (confirmed live). Every post-fill step that styles a table
  (widths, cell styles) unwraps it to the table inside, and so does `apply_theme`'s
  `table` style (`style._quoted_table_element`, by `doc_to_ast._quote_bar_wrapped`'s
  signature); `_build_quote_bar_requests` draws the bar and collapses the cell's empty
  paragraphs, the first recording the quote's indent, the one place a table's depth
  survives in the doc. A quoted table counts as quoted for separators and quote-edge
  spacing (`_in_quote`), but not for `_quoted`, which also gates paragraph borders. A
  table can't take spacing, so the node across the edge takes the gap: the quote past a
  separator after a table, and an unquoted neighbour (an unquoted `BulletItem` included,
  after the bullet pass) beside a quote that starts or ends with a table. Two tables in
  a row never get a separator: the full-height paragraph between them
  (`_build_blank_para_before_table_collapses`, given the AST tables) keeps them apart,
  and takes their quote's indent and bar only when both are wrappers in one quote
  (`_shared_quote_indents`).

- `_strip_bullet_leading_tabs` removes the literal tabs opening each line of a bullet's
  own text, not only its first (createParagraphBullets reads and consumes them as depth,
  uncounted by `tabs_through`; PR #1399 QA round 1) and returns new `Run`/`Image`
  objects; it must never mutate caller-owned AST nodes. Dropping an authored leading tab
  is a deliberate, documented loss.

- Blockquote nodes get a gray `borderLeft` and `indentStart` = `indentFirstLine` = 36pt times
  depth (`indentFirstLine` is absolute, not relative to `indentStart`).
  `createParagraphBullets` overwrites both indents, so a quoted `BulletItem`'s request
  runs after the whole bullet pass and before the table/image inserts, at the list
  level's own indents (`list_level_indents`, level capped at 8 as Docs caps
  `nestingLevel`) plus the quote's. Every position used after the bullet pass maps
  through `_after_bullet_pass`. `doc_to_ast.py` subtracts the level's indent when
  inferring depth.

- A rule (`Paragraph.rule`, #1096) is an empty 6pt paragraph with a gray `borderBottom`,
  since the API can't insert a `horizontalRule`. It also sets `borderBetween`: Docs
  joins adjacent paragraphs with the same borders and draws `borderBottom` only under
  the last, so two rules in a row drew one line (confirmed live). A quoted rule gets no
  `spaceBelow` and a 4pt line instead: a paragraph's spacing isn't covered by the quote
  bar when its neighbours' borders differ, so any gap split one quote into two on screen
  (PR #1326 QA round 1). `_rule_requests` must come before a quote's edge spacing for
  the same range, and a rule inside a list item is drawn after the bullet pass
  (`deferred`), like its indent. The read side recognizes the stand-in by its whole
  signature (`is_rule_style`: bottom and matching between-border, no top or right),
  never a bottom border alone, which an empty line in a bordered box also has;
  `_build_blank_para_before_table_collapses` uses the same test to skip a rule before a
  table. `doc_to_ast` splits a paragraph at each native `horizontalRule`
  (`_split_at_horizontal_rules`; Drive's import puts one in the same paragraph as text,
  a list item's included), keeping the text's own type and putting a line after a list
  item's text inside that item. `ast_to_markdown` writes a rule `---`, or `***` as the
  first line, where `---` opens front matter.

- A list marker stays plain (#1383, `docs/design/markdown-support.md`).
  `createParagraphBullets` gives a marker every style its paragraph's whole text shares,
  so a `BulletItem`'s run styles run after the whole bullet pass
  (`_item_run_style_requests`), never in phase 1. A later `updateTextStyle` covering all
  of a paragraph's text restyles the marker too, so a run is styled one paragraph of the
  item at a time (an item's text with a `"\n"` is several bulleted paragraphs,
  `_item_paragraph_spans`), and a piece that is a paragraph's whole text is styled with
  `_MARKER_GUARD` after it, inserted and deleted around the request. Those positions go
  through `_after_bullet_pass`, which counts only depth-tabs, so no other tab may open
  any line of an item's text (next bullet).

- A code-styled paragraph's internal `"\n"` breaks become `"\v"` (`_is_code_paragraph`)
  so a fenced block stays one Docs paragraph; `doc_to_ast.py` reverses it.

- Table-cell images (#1073) go in during `fill_tables`, not phase 1, from the URIs in
  `CellImages`. `fill_tables` requires one, and every cell-fill `batchUpdate` goes
  through `CellImages.execute`. `_run_group_fill_requests` writes a cell's text and
  styles as if no image were there, then each image (through
  `CellImages.insert_requests`) at the offset of the text before it, latest first.
  `execute` replaces an unfetchable image with its fallback text and resends through
  `batch_retry.send_dropping_failed_images`, the loop the body's retry also uses, and
  splits a batch only at a failed image, never elsewhere: an earlier cell's text moves
  every later position. Its request bookkeeping holds the request dicts and is cleared
  after each batch, so an `id()` key can't outlive its request.
  `_text_offset_since_last_table` counts what each image took (`CellImages.doc_length`):
  one index embedded, its fallback text's UTF-16 length when a never-resolved or dropped
  image was written as text (#1099). `CellImages.embedded` grows as each batch lands,
  and `_apply_doc_content` gives every resolved cell image missing from it an `error`
  after the fill and on any `Exception` out of the edit, phase 1 included, but not on a
  cancellation, whose last batch can still land (`docs/design/image-conversion.md`).

- A cell's horizontal alignment (`Cell.alignment`, #1095: a GFM `:--`/`:-:`/`--:`
  column) is read by `html_parser._cell_alignment`: the cell's last mappable
  `text-align` (an invalid declaration is skipped, as CSS drops it), else its `align`,
  else what it inherits from its `<tr>`, `<thead>`/`<tbody>`/`<tfoot>`, then `<table
  style>` (`_TableBuilder.inherited_alignment`; a `<table align>` positions the table,
  so it's not read). The emitter applies it as `fill_tables`' last step, an
  `updateParagraphStyle` over each run of the cell's own paragraphs, built from the
  post-fill fetch the width and cell-style steps share and sent in the cell-style batch.
  Never set it at fill time: a nested table inserted into an aligned paragraph would
  hand that alignment to its cells. Never use one range across a nested table either,
  which would restyle that table's cells; `_build_cell_alignment_requests` recurses into
  nested tables instead, pairing them with the cell's insertable `Table` children in
  order, and skips a cell whose live nested-table count differs (the fill skipped one),
  since raising there would report a finished edit as failed. The fill and the post-fill
  steps map doc cells to AST cells through one generator, `_doc_and_ast_cells`. Each
  table's phantom set and per-row cell mapping are one `_TableGrid` (`_table_grid`),
  built once per table for the length of a `fill_tables` call (`_table_grid_scope`, a
  contextvar keyed by the table's id that holds the table, #1858); never rebuild it per
  lookup, which cost the whole grid each time.

- A paragraph break is `PARAGRAPH_GAP_PT` of `spaceBelow` on the first paragraph (#1382,
  `_paragraph_gap_between`): two plain paragraphs at the same quote depth and list
  place, or an unquoted item's text, a literal item's included, and a paragraph inside
  it. A quoted item's text gets none: the indent differs, so the bar doesn't cover the
  gap. Where an unquoted list meets a plain paragraph outside it (`_list_gap_between`,
  #1389), the gap goes below a paragraph before the first item of a list it isn't inside
  (`_starts_list_outside`: a sublist nested in its item or another list at any depth,
  never the next item of a list it sits in, told apart by the item's own list ids, a
  `BulletItem`'s `list_path` or a stand-in's `literal_item_path`, and by depth only for
  an item with none), and below the list's last item or a plain paragraph inside it
  before a paragraph shallower than it (`_deeper_than`); a `BulletItem`'s gap is sent
  after the bullet pass like the rest of its styling. A table can't take spacing, so an
  unquoted plain paragraph or list item beside an unquoted table takes the gap on the
  table's side (#1427): `spaceAbove` after the table (`_gap_after_table`), `spaceBelow`
  before it (`_gap_before_table`). A gap below a list item shows under Docs' default
  `spacingMode: COLLAPSE_LISTS` (checked live). A value on a paragraph beats
  NORMAL_TEXT, so a doc's own spacing has to win explicitly: `_replace_doc_content`
  drops the gaps for a doc with NORMAL_TEXT spacing
  (`style._own_paragraph_spacing_fields`, `without_paragraph_gaps`), and `apply_theme`
  clears them when a theme sets NORMAL_TEXT spacing, finding them by value, so keep
  `PARAGRAPH_GAP_PT` different from every other spacing the emitter writes. A gap beside
  a table goes only when the doc or theme sets that same field, since nothing else
  spaces a paragraph from a table: `without_paragraph_gaps` tells it apart by identity
  (`ast_to_requests(table_gaps=)`, kept on `ConvertedContent.table_gaps`), and
  `_clear_paragraph_gap_requests` by place (spaceAbove right after a table, spaceBelow
  before a table's empty paragraph), never by value alone (PR #1434 QA round 1).
  `_read_body_styles` takes NORMAL_TEXT from body text, not a quote, rule, code block
  (Courier New with 8pt on both sides, never the font alone), empty line, or paragraph
  carrying the collapse signature (`emitter._has_collapse_signature`: text added after a
  doc's final table inherits it, #1440) (`_is_block_paragraph`), except in a doc with no
  body text, and never reads 8pt or 10pt as its spacing (`_body_style_entry`;
  `docs/design/markdown-support.md`). A collapsed paragraph of any other named style is
  skipped too, read only when no other paragraph of its style exists, and one of any
  style gives no line spacing, spacing or 1pt font. `apply_theme(overwrite=True)` leaves
  the spacing of a collapsed paragraph whose only content is its closing newline alone,
  and its 1pt font (`_is_kept_collapse`, `_at_one_point`), so a separator stays
  collapsed and the line after a final table can't bring back #1100's blank last page;
  anything put in one (text, whitespace included, or an inline image) gets the theme's
  spacing, since at 1% it overlaps what's around it (PR #1647 QA round 2). The first
  paragraph of a style decides, even an unstyled one, and a text field counts only when
  every run shares it, so inline bold or a code span isn't read as the doc's style.

- Docs joins the left borders of adjacent paragraphs with the same border and indents
  into one bar, whatever their spacing. So `_with_quote_separators` puts an unbordered
  empty paragraph, collapsed by `_collapse_paragraph_requests`, between two adjacent
  quoted nodes whose `blockquote_path`s aren't one a prefix of the other (#1098).
  `_block_spacing` gives a code block 8pt above and below, and a quote 8pt where it
  meets content outside it. A separator is spaced on one side only (below the quote
  before it), and a `Heading` or TITLE/SUBTITLE `NamedBlock` gets no quote-edge space,
  since an explicit value replaces its named style's own. `_spacing_requests` puts
  `spaceAbove` on a node's first Docs paragraph and `spaceBelow` on its last, since a
  node with a `"\n"` in its text spans several. A quoted `BulletItem`'s spacing is
  emitted after the bullet pass, like its quote styling.
  `_build_blank_para_before_table_collapses` resets every empty paragraph before a table
  to plain, a backstop since the table placeholder (above). It deletes the bullet first,
  because `deleteParagraphBullets` adds indent, then clears indents and border. It
  leaves the paragraph between two tables at full height, so they don't touch. In the
  same batch, `_build_trailing_para_after_table_collapse` takes the height off the empty
  paragraph Docs keeps after a doc's final table (spacing 0, `lineSpacing` 1), which
  otherwise spills onto a blank last page when the table reaches the bottom margin
  (#1100). Never give it the 1pt font: line spacing alone keeps the page (a 1pt font
  alone doesn't, checked live), and text typed there later keeps the doc's size. It
  relies on every `fill_tables` caller writing a new or cleared doc, where that
  paragraph is the emitter's own.

History: docs/design/module-history.md#toolsdocsemitterpy
"""

from __future__ import annotations

import logging
import math
from bisect import bisect_left
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from itertools import accumulate, pairwise
from pathlib import PurePath
from urllib.parse import unquote, urlsplit

from ...auth import execute_in_thread
from .ast import (
    CHECKED_MARKER,
    CHECKED_PREFIX,
    IMAGE_SOURCE_LOCAL,
    IMAGE_SOURCE_URL,
    UNCHECKED_PREFIX,
    BulletItem,
    Cell,
    DocNode,
    Heading,
    Image,
    NamedBlock,
    Paragraph,
    Row,
    Run,
    Table,
    image_source_kind,
)
from .batch_retry import send_dropping_failed_images
from .indices import isolated_bullet_run_wrap_requests, utf16_len
from .links import link_refusal, storable_link_url

logger = logging.getLogger(__name__)


class ImageFallbacks:
    """The fallback text one doc edit writes in place of images (#1099), shared by
    the body's retry (content._apply_doc_content) and the table fill (CellImages),
    so both build, track and report it the same way.

    requests() builds an image's fallback requests, computing its text once, and
    records them. Their ids are in request_ids, for the body retry's tail scan
    (_positional_insert_tail_start). applied(batch), called with each batch that
    lands, moves an image into shown once the batch carrying its text has landed,
    since a later batch failing for another reason can leave it out. It keeps every
    request dict it built (`_requests`) until the edit is over, so no id() in
    request_ids or `_first` can be reused by a later request. The images themselves
    stay alive in the caller's ConvertedContent.images.

    list_item_images holds id() of each image in a list item's own text
    (list_item_image_ids), whose fallback text is styled behind a marker guard."""

    def __init__(self, list_item_images: set[int] | None = None) -> None:
        self._texts: dict[int, str] = {}  # id(image) -> its text, once one is built
        self._first: dict[int, int] = {}  # id(insertText) -> id(image)
        self._requests: list[dict] = []
        self._list_item_images = list_item_images or set()
        self.request_ids: set[int] = set()
        self.shown: set[int] = set()

    def requests(self, image: Image, position: int) -> list[dict]:
        key = id(image)
        if key not in self._texts:
            self._texts[key] = image_fallback_text(image)
        requests = image_fallback_requests(
            image, position, self._texts[key], in_list_item=key in self._list_item_images
        )
        self._requests.extend(requests)
        self._first[id(requests[0])] = key
        self.request_ids.update(id(r) for r in requests)
        return requests

    def written_length(self, image: Image) -> int:
        """The UTF-16 length of the fallback text built for `image`, 0 if none."""
        text = self._texts.get(id(image))
        return utf16_len(text) if text is not None else 0

    def applied(self, batch: list[dict]) -> None:
        for request in batch:
            key = self._first.get(id(request))
            if key is not None:
                self.shown.add(key)

    def shown_texts(self) -> dict[int, str]:
        """id(image) -> its fallback text, for each image whose text has landed."""
        return {key: self._texts[key] for key in self.shown}


class CellImages:
    """The images a table fill embeds in cells (#1073), and how it sends its batches.

    uris: id(image) -> its resolved URI, for each cell image to embed. An image with no
    entry, one that never resolved, is written as its fallback text instead
    (image_fallback_requests, #1099), like an unresolved body image. So is one whose
    insert Google couldn't fetch: its entry is removed and its insert replaced in the
    batch by its fallback text. doc_length() says how many indices an image took, so a
    nested table after it in the same cell lands past it.

    run_batch sends one batchUpdate. failed_request_index reads the index of the
    insertInlineImage an error names (None for any other error), and on_dropped is told
    about each image dropped that way. embedded collects id(image) for every image whose
    insert went out in a batch that succeeded, updated as each batch lands, so the
    caller can tell what the fill placed, even after a raise. The fallback text goes
    through `fallbacks`, the edit's one ImageFallbacks, whose shown set says which
    fallback texts landed.
    """

    def __init__(
        self,
        uris: dict[int, str],
        run_batch: Callable[[list[dict]], Awaitable[None]],
        failed_request_index: Callable[[Exception], int | None],
        on_dropped: Callable[[Image, Exception], None],
        fallbacks: ImageFallbacks | None = None,
    ):
        self.uris = uris
        self.embedded: set[int] = set()
        self.fallbacks = fallbacks if fallbacks is not None else ImageFallbacks()
        self._run_batch = run_batch
        self._failed_request_index = failed_request_index
        self._on_dropped = on_dropped
        # id(insert) -> (insert, image, its style requests) for the batch being built and
        # sent. It holds the request dicts themselves and is cleared once that batch
        # settles, so no id() here can belong to a later batch's request.
        self._pending: dict[int, tuple[dict, Image, list[dict]]] = {}

    def insert_requests(self, image: Image, position: int) -> list[dict]:
        """The requests that place `image` at `position`: its insertInlineImage and its
        style request when it resolved, recorded for the retry, else its fallback text
        (which carries its own style request). A cell holds no list item, so neither
        needs a marker guard."""
        uri = self.uris.get(id(image))
        if uri is None:
            return self.fallbacks.requests(image, position)
        insert, *styles = _image_insert_requests(image, uri, position)
        self._pending[id(insert)] = (insert, image, styles)
        return [insert, *styles]

    def doc_length(self, image: Image) -> int:
        """The indices `image` takes in its cell: 1 for an embedded image, its fallback
        text's length when it's written as text, 0 when neither was written."""
        if id(image) in self.uris:
            return 1
        return self.fallbacks.written_length(image)

    async def execute(self, requests: list[dict]) -> None:
        """Send one cell-fill batch, dropping each image Google can't fetch
        (batch_retry.send_dropping_failed_images).

        Dropping an image never moves another request: within a cell the images go
        after its text, latest first, and cells run latest first, so every request
        after an image sits at or before it. A split cuts the batch at the failed
        image: a batchUpdate applies its requests in order, so sending L[:i] and then
        L[i:] does what sending L would. Splitting anywhere else isn't safe, since an
        earlier cell's text moves every later position; the body's split (all text,
        then the images) would misplace every image after the first cell.
        """
        try:
            await send_dropping_failed_images(
                requests,
                self._run_batch,
                self._drop,
                lambda _remaining, index: index,
                self._applied,
            )
        finally:
            self._pending.clear()

    def _applied(self, batch: list[dict]) -> None:
        sent = {id(r) for r in batch}
        self.embedded.update(
            id(image) for insert, image, _ in self._pending.values() if id(insert) in sent
        )
        self.fallbacks.applied(batch)

    def _drop(self, requests: list[dict], error: Exception) -> int | None:
        """Replace the image insert `error` names in `requests`, and its style request,
        with the image's fallback text and the text's own style request (#1099), and
        return the index it was at. None if `error` doesn't name one of this batch's
        image inserts.

        The text goes where the insert was, at the same position: like the insert, it
        moves no request after it in the batch, since those all sit at or before it."""
        index = self._failed_request_index(error)
        if index is None or index >= len(requests):
            return None
        # _pending holds its requests alive, so an id() match is the request itself.
        entry = self._pending.get(id(requests[index]))
        if entry is None:
            return None
        insert, image, styles = entry
        position = insert["insertInlineImage"]["location"]["index"]
        del self._pending[id(insert)]
        self.uris.pop(id(image), None)
        index = drop_image_style_requests(requests, index, styles)
        requests[index : index + 1] = self.fallbacks.requests(image, position)
        self._on_dropped(image, error)
        return index


@dataclass
class _PendingTable:
    """One Table node awaiting its insertTable request, plus the two bookkeeping
    values needed to place it — kept together in one list (#434 finding 5/7)
    instead of three separately-appended parallel lists (tables/table_positions/
    table_tab_offsets) indexed by a shared position, which a future edit could
    append to only one or two of without anything enforcing equal length."""

    node: Table
    position: int  # its placeholder paragraph's doc index, before tab-consumption adjustment
    tab_offset: int  # cumulative synthetic bullet-tabs consumed ahead of it by insertTable time
    order: int  # index in the top-level node list; breaks same-position ties (see below)
    rows: int  # the insertTable grid, computed once: the placeholder delete depends on it
    columns: int


def _inserted_table_length(rows: int, columns: int) -> int:
    """Indices an insertTable request adds: the newline it puts in front of the table,
    plus the table element, which spans 2 + rows * (1 + 2 * columns) (a start index,
    one per row, two per cell for the cell and its empty paragraph, and an end index).
    Confirmed live for 2x2 (13) and 2x3 (17) (#1097)."""
    return 1 + 2 + rows * (1 + 2 * columns)


@dataclass
class _SegmentMeta:
    """One non-Table node's own bookkeeping for the two loops below — a typed
    replacement for what used to be an untyped positional 5-tuple (#434 finding
    6, following the same rationale _PendingTable above already applies to the
    table bookkeeping).

    `runs` is deliberately NOT always `node.runs` — for a BulletItem whose own
    leading text had a literal tab stripped (see the main loop below, #434
    finding 1), the per-run style/position offset math further down must walk
    the *stripped* runs, not the node's original ones, or a run's own
    `utf16_len(item.text)` still counts a tab character that was never actually
    inserted — a style-range/image-position regression PR #768's QA round 2
    caught in finding 1's own first version."""

    node: DocNode
    doc_start: int
    doc_end: int
    skip_len: int
    own_tabs: int  # this node's own synthetic depth-tabs (0 unless a BulletItem)
    tabs_through: int  # synthetic depth-tabs up to and including this node's own
    runs: list[Run | Image]
    order: int  # index in the top-level node list, as _PendingTable.order


def _after_bullet_pass(position: int, tabs_before: int) -> int:
    """Map a doc index in the freshly inserted text to where it sits once the whole
    bullet pass has run. Every createParagraphBullets call removes its paragraphs'
    synthetic depth-tabs, so the index moves back by `tabs_before`: the number of
    those tabs that sat ahead of it. The one place this mapping lives, for every
    request ordered after the bullet pass (table/image inserts, quoted-bullet
    styling)."""
    return position - tabs_before


@dataclass(eq=False)
class _BulletList:
    """One Docs list: the BulletItems one createParagraphBullets call bullets, as
    segment_meta indices. A top-level list's `first`..`last` also spans every item
    nested inside it, of either type (#1072), so its one call consumes every item's
    phase-1 tabs, a trailing nested list's included (PR #1295 QA round 1).

    A list at the top of its contiguous block of items holds, in `nested`, every list
    nested anywhere inside it that isn't merged into it, in document order, so a list
    always comes before the lists nested in it. Such a nested list is usually of the
    other type, but not always: a same-type list that follows another sublist under
    the same item (ordered, bullet, ordered) is one too, so it restarts.

    `source_path` is the BulletItem.list_path of the item that started it.

    A top-level list's `continuations` are the blocks inside its items (#1094) and
    the blocks between it and a list that continues it (#1118), in document order:
    they don't end the list, and the ones inside its range are taken back out of it
    after its bullet requests."""

    preset: str
    first: int
    last: int
    min_depth: int
    source_path: tuple[int, ...]
    top: _BulletList | None  # the top-level list this one is nested in
    nested: list[_BulletList]  # top-level lists only
    continuations: list[int] = field(default_factory=list)  # top-level lists only


@dataclass
class _OpenList:
    """A list level that's still open while _bullet_lists walks the items: its depth,
    its list, the id of the source list its items come from (the last entry of their
    BulletItem.list_path; None when unknown), and whether its current item already
    has a list nested in it."""

    depth: int
    bullet_list: _BulletList
    list_id: int | None
    had_child: bool = False


def _list_content_depth(node: DocNode) -> int | None:
    """The depth of the list item a non-item block sits in (its list_depth, #1094), or
    None for a list item or a block outside every item."""
    return None if isinstance(node, BulletItem) else node.list_depth


def _encloses(open_list: _OpenList, node: DocNode) -> bool:
    """Whether `node` sits in `open_list`'s source list or in a list nested in it
    (#1241). True when either side's ids are unknown, which leaves depth and type to
    decide, as before."""
    return open_list.list_id is None or not node.list_path or open_list.list_id in node.list_path


def _rejoins_root(root: _BulletList, node: BulletItem) -> bool:
    """Whether `node`, shallower than every open list, joins the block's first list:
    a run whose parents were dropped (#714) followed by more of an enclosing list. With
    ids known, only a list enclosing the root's first item qualifies, so a separate
    list after a deeper one starts its own (#1241)."""
    if root.preset != _item_preset(node):
        return False
    if not root.source_path or not node.list_path:
        return True
    path = node.list_path
    return len(path) < len(root.source_path) and root.source_path[: len(path)] == path


def _joins_last_list(
    node: BulletItem,
    continuing: dict[int, int],
    by_source: dict[int, _BulletList],
    tops: list[_BulletList],
) -> bool:
    """Whether an item with no open list joins the last top-level list instead of
    starting one: its own source list's, or the one `continuing` names. Only ever the
    last one, since any range past it would overlap the lists in between."""
    if not node.ordered or len(node.list_path) != 1:
        return False
    source = node.list_path[-1]
    target = by_source.get(continuing.get(source, source))
    return target is not None and target is tops[-1]


def _bullet_lists(
    segment_meta: list[_SegmentMeta], continuing: dict[int, int] | None = None
) -> list[_BulletList]:
    """Group the BulletItems in `segment_meta` into Docs lists and return the
    top-level ones, in document order, each holding the lists nested in it.

    A list of the other type nested in a list stays its own Docs list, at every level
    (#1072). An item continues the open list at its depth when it comes from the same
    source list. An open list that doesn't enclose the item (`_encloses`) is closed
    first, so a different list at that depth starts a new list, and so does a
    shallower item with no open list left. A nested list joins its parent's list when
    it has the same type and is the first list nested in that parent item, which
    keeps numbered-in-numbered one Docs list as before; a later one under the same
    item is a list of its own, so it restarts. A run of contiguous items whose
    parents were dropped (#714), shallower than the block's first list, joins that
    list when it comes from a list enclosing it (`_rejoins_root`).

    Two adjacent same-type lists (`1.` then `1)` markers, or `-` then `*`) stay two
    Docs lists, at any depth, since each item carries its source lists' ids (#1241).
    The later one is a new top-level list, or a nested list that restarts. Items with
    no ids (an AST not built by html_parser) group by depth and type alone, as before.

    A block inside an item (`_list_content_depth`, #1094) closes the lists nested deeper
    than that item and doesn't end the block, so the item's list continues past it; the
    block is recorded in its top-level list's `continuations`. Any other non-BulletItem
    segment ends the block, and so does a block inside an item with no open list left
    to belong to. A Table isn't in segment_meta, so a table between two items keeps
    them in one list, as before.

    A source list in `continuing` (#1118, _resolve_list_starts) joins the list it
    maps to instead of starting one, and a top-level ordered item past a block that
    ended its own source list's Docs list (`<ol><li>a</li><p>x</p><li>b</li></ol>`)
    joins that list again, so it keeps counting as in a browser. The blocks between
    join that list's `continuations`."""
    tops: list[_BulletList] = []
    continuing = continuing or {}
    by_source: dict[int, _BulletList] = {}
    stack: list[_OpenList] = []
    root: _BulletList | None = None
    for i, seg in enumerate(segment_meta):
        node = seg.node
        if not isinstance(node, BulletItem):
            content_depth = _list_content_depth(node)
            if content_depth is not None:
                while stack and (stack[-1].depth > content_depth or not _encloses(stack[-1], node)):
                    stack.pop()
                if stack:
                    top = stack[-1].bullet_list.top or stack[-1].bullet_list
                    top.continuations.append(i)
                    continue
            stack, root = [], None
            continue
        depth, preset = node.depth, _item_preset(node)
        while stack and (stack[-1].depth > depth or not _encloses(stack[-1], node)):
            stack.pop()
        if stack and stack[-1].depth == depth:
            if stack[-1].bullet_list.preset == preset:
                bullet_list = stack[-1].bullet_list
                bullet_list.last = i
                (bullet_list.top or bullet_list).last = i
                stack[-1].had_child = False
                continue
            stack.pop()
        if stack:
            enclosing = stack[-1]
            if enclosing.bullet_list.preset == preset and not enclosing.had_child:
                bullet_list = enclosing.bullet_list
            else:
                top = enclosing.bullet_list.top or enclosing.bullet_list
                bullet_list = _BulletList(preset, i, i, depth, node.list_path, top=top, nested=[])
                top.nested.append(bullet_list)
            enclosing.had_child = True
        elif root is not None and _rejoins_root(root, node):
            bullet_list = root
        elif _joins_last_list(node, continuing, by_source, tops):
            bullet_list = root = tops[-1]
            seen = max((bullet_list.last, *bullet_list.continuations[-1:]))
            bullet_list.continuations.extend(range(seen + 1, i))
        else:
            bullet_list = root = _BulletList(
                preset, i, i, depth, node.list_path, top=None, nested=[]
            )
            tops.append(bullet_list)
        bullet_list.last = i
        (bullet_list.top or bullet_list).last = i
        bullet_list.min_depth = min(bullet_list.min_depth, depth)
        list_id = node.list_path[-1] if node.list_path else None
        if list_id is not None:
            by_source[list_id] = bullet_list
        stack.append(_OpenList(depth, bullet_list, list_id))
    return tops


_ORDERED_PRESET = "NUMBERED_DECIMAL_ALPHA_ROMAN"


_CHECKLIST_PRESET = "BULLET_CHECKBOX"


def _item_preset(item: BulletItem) -> str:
    """The preset of the Docs list `item` goes in. An open bullet task item is a native
    checkbox (#1280). A numbered task item keeps its number and its glyph, since a
    checklist has no numbers. A checked bullet item is a stand-in by now
    (_checked_stand_ins), except the quoted nested one that stays a disc item."""
    if item.ordered:
        return _ORDERED_PRESET
    return _CHECKLIST_PRESET if item.checked is False else "BULLET_DISC_CIRCLE_SQUARE"


_ROMAN_NUMERALS = (
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
    (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
)  # fmt: skip
_MAX_ROMAN = 3999


def _alpha_marker(number: int) -> str:
    """a, b, ... z, aa, ab: how Docs letters a list level past z."""
    letters = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters


def _roman_marker(number: int) -> str:
    numeral = ""
    for value, letters in _ROMAN_NUMERALS:
        count, number = divmod(number, value)
        numeral += letters * count
    return numeral


def literal_list_marker(number: int, depth: int) -> str:
    """`number` as _ORDERED_PRESET draws it at nesting level `depth`: decimal, lower
    alpha and lower roman in turn, like Docs itself. A number that glyph can't write
    (zero or negative, or a roman numeral past 3999) stays decimal."""
    kind = min(depth, _MAX_LIST_NESTING_LEVEL) % 3
    if kind == 1 and number > 0:
        return _alpha_marker(number) + "."
    if kind == 2 and 0 < number <= _MAX_ROMAN:
        return _roman_marker(number) + "."
    return f"{number}."


# Each character's width in Arial, in ems, near enough to tell whether a marker clears
# the tab stop. A doc's own font can differ, so this errs a little wide.
_MARKER_CHAR_EM = {".": 0.28, "-": 0.34, "m": 0.84, "i": 0.24, "l": 0.24, CHECKED_MARKER: 1.0}
_DIGIT_EM = 0.56
_LETTER_EM = 0.56
_BODY_SIZE_PT = 11
_HEADING_SIZE_PT = {1: 20, 2: 16, 3: 14, 4: 12, 5: 11, 6: 11}
# Between a marker and the tab stop after it, at least.
_MARKER_CLEARANCE_PT = 2.5
# Past a marker too wide for the list level's gap, so the two don't touch.
_WIDE_MARKER_CLEARANCE_PT = 6


def _literal_item_gap(marker: str, heading_level: int | None) -> int:
    """How far left of its text a stand-in's first line starts. The tab after the
    marker stops at indentStart only while the marker hasn't reached it: past that it
    runs to the next default stop, 36pt on, and the text leaves its wrapped lines
    behind. So a marker too wide for the list level's gap gets a wider one."""
    size = _BODY_SIZE_PT if heading_level is None else _HEADING_SIZE_PT[heading_level]
    width = size * sum(
        _MARKER_CHAR_EM.get(c, _DIGIT_EM if c.isdigit() else _LETTER_EM) for c in marker
    )
    list_gap = _LIST_INDENT_START_PT - _LIST_INDENT_FIRST_LINE_PT
    if width + _MARKER_CLEARANCE_PT <= list_gap:
        return list_gap
    return math.ceil(width + _WIDE_MARKER_CLEARANCE_PT)


def task_prefix(item: BulletItem) -> str:
    """The glyph a task item's text opens with, or "" when its own marker shows its
    state or it isn't one. Only a numbered item, and the checked one _item_preset leaves
    a disc, need it."""
    if item.checked is None or _item_preset(item) == _CHECKLIST_PRESET:
        return ""
    return CHECKED_PREFIX if item.checked else UNCHECKED_PREFIX


def _checked_stand_ins(nodes: list[DocNode]) -> list[DocNode]:
    """`nodes` with each checked bullet task item replaced by a stand-in whose marker is
    a "☑" (#1280). No Docs API field sets or reports a checkbox's checked state (checked
    live), so a native one would show a finished item as open.

    A quoted nested item stays a disc item with the glyph in its text: a quoted
    stand-in's indent doesn't say how much of it is list level
    (doc_to_ast._literal_marker), so its level and its quote depth couldn't be read
    back."""
    return [
        _literal_item(node, CHECKED_MARKER)
        if isinstance(node, BulletItem)
        and node.checked
        and not node.ordered
        and not (node.depth and node.blockquote_depth)
        else node
        for node in nodes
    ]


def _literal_item(item: BulletItem, marker: str) -> Paragraph | Heading:
    """The node standing in for `item` when no Docs list can show its marker (a number,
    #1118, or a checked box, #1280): `marker` as text, a tab, and its own text, at its
    list level's hanging indent. Inside a list, it's a block in its parent item, so that
    list keeps counting past it. The caller's item is left alone."""
    depth = item.depth
    text = marker + "\t"
    if marker != CHECKED_MARKER:
        text += task_prefix(item)
    fields = {
        "blockquote_depth": item.blockquote_depth,
        "blockquote_path": item.blockquote_path,
        "list_depth": depth - 1 if depth else None,
        "list_path": item.list_path[:-1],
        "literal_item_level": depth,
        "literal_item_gap": _literal_item_gap(marker, item.heading_level),
        "literal_item_path": item.list_path,
    }
    runs = [Run(text), *item.runs]
    if item.heading_level is not None:
        return Heading(level=item.heading_level, runs=runs, **fields)
    return Paragraph(runs=runs, **fields)


@dataclass
class _LastList:
    """The last top-level list _resolve_list_starts walked past. `open` is whether a
    list after it can still continue it, and `interrupted` whether a block has come
    after its last top-level item."""

    list_id: int
    ordered: bool
    open: bool
    blockquote_path: tuple[int, ...]
    next_number: int
    interrupted: bool = False


def _reads_as_inside_item(node: DocNode) -> bool:
    """Whether a block between two lists would read back as inside the first one's
    last item if they shared a listId (doc_to_ast._ListItemContext). A table and an
    empty paragraph have no indent to say otherwise, and a quote two levels deep sits
    where a quote in the item would."""
    if _list_content_depth(node) is not None:
        return False
    if isinstance(node, Table):
        return True
    if isinstance(node, Paragraph) and not node.runs and not node.rule:
        return True
    return node.blockquote_depth >= 2


def _counts_up(numbers: list[int | None]) -> bool:
    return all(a is not None and b is not None and b == a + 1 for a, b in pairwise(numbers))


def _resolve_list_starts(nodes: list[DocNode]) -> tuple[list[DocNode], dict[int, int]]:
    """Decide how each list a browser wouldn't number 1, 2, 3 keeps its numbers (#1118).

    No Docs API request sets a list's start number: `startNumber` is read-only, and
    deleting a list's first items renumbers the rest (both confirmed live). Docs does
    number a list by listId, past anything between its items. So a top-level list
    that counts up from where the last top-level list stopped, in the same quote,
    joins that list. Any other list between them prevents that, and so does a block
    that would then read back as inside the first list's last item
    (_reads_as_inside_item).

    Any other such list's items become literal text (_literal_item), since a real
    list would show the wrong numbers. So they're stand-ins, not list items: Docs
    won't renumber them. Returns the nodes, with the stand-ins in the items' places
    (the caller's list and nodes are left alone), and each continuing list's id
    mapped to the id of the list it joins."""
    numbers: dict[int, list[int | None]] = {}
    for node in nodes:
        if isinstance(node, BulletItem) and node.list_path:
            numbers.setdefault(node.list_path[-1], []).append(node.number)
    if not any(n is not None for list_numbers in numbers.values() for n in list_numbers):
        return nodes, {}
    resolved: list[DocNode] = []
    continuing: dict[int, int] = {}
    last: _LastList | None = None
    for node in nodes:
        if not isinstance(node, BulletItem) or not node.list_path:
            if last is not None:
                # An orphan <li> is a list of its own, in no source list.
                if isinstance(node, BulletItem) or _reads_as_inside_item(node):
                    last.open = False
                last.interrupted = last.interrupted or _list_content_depth(node) is None
            resolved.append(node)
            continue
        top_level = len(node.list_path) == 1
        list_id = node.list_path[-1]
        # An item nested under an interrupted list starts a Docs list of its own.
        if (
            last is not None
            and not top_level
            and (node.list_path[0] != last.list_id or last.interrupted)
        ):
            last.open = False
        if top_level and (last is None or last.list_id != list_id):
            start = node.number
            if (
                start is not None
                and last is not None
                and last.open
                and last.ordered
                and last.blockquote_path == node.blockquote_path
                and last.next_number == start
                and _counts_up(numbers[list_id])
            ):
                continuing[list_id] = last.list_id
            last = _LastList(
                list_id,
                node.ordered,
                start is None or list_id in continuing,
                node.blockquote_path,
                1 if start is None else start,
            )
        if top_level:
            # A top-level item set `last` just above when it was None.
            last.next_number += 1  # pyright: ignore[reportOptionalMemberAccess]
            last.interrupted = False
        literal = node.number is not None and list_id not in continuing
        if literal:
            marker = literal_list_marker(node.number, node.depth)  # pyright: ignore[reportArgumentType]
            resolved.append(_literal_item(node, marker))
        else:
            resolved.append(node)
    return resolved, continuing


def _top_list_requests(top: _BulletList, segment_meta: list[_SegmentMeta]) -> list[dict]:
    """The bullet requests for one top-level list and every list nested in it (#1072).

    One createParagraphBullets call over `top`'s whole range puts every item in it,
    nested lists included, into one list at its tab-encoded level. A Docs list has a
    single preset and numbers each level by listId, so the items of `top` (and of a
    same-type list merged into it) keep counting past a nested list, even though that
    list sits inside the range. Then each list in `top.nested`, parent before child,
    is taken back out (confirmed live, #1072), whatever its type: its bullets are deleted,
    its indent zeroed (deleteParagraphBullets leaves the level's indent, which the next
    createParagraphBullets would read as extra depth, #1069), its items' depth-tabs
    inserted again (the first call consumed them), and the range bulleted with its
    own preset through the anchor wrap, since its items all sit at depth > 0. The
    paragraph just before a nested list is always listed by then, and Docs would join
    the range to that paragraph's list when the presets match (a restarted same-type
    sublist, #1241), so the wrap puts a barrier paragraph between them. A
    nested list's range contains the lists nested in it, which the later ones take
    back out in turn. The listId left behind on a paragraph is the list it belongs to.

    Every nested list's tabs are inserted and consumed again, so the whole sequence
    removes each item's tabs once, as a single call would: _after_bullet_pass holds.
    Positions after the first call are in `top`'s own coordinates, with its tabs gone;
    nothing before `top` has shifted yet (the lists are applied latest-first)."""
    start = segment_meta[top.first].doc_start
    end = segment_meta[top.last].doc_end
    preset = top.preset
    if top.min_depth == 0:
        requests: list[dict] = [
            {
                "createParagraphBullets": {
                    "range": {"startIndex": start, "endIndex": end},
                    "bulletPreset": preset,
                }
            }
        ]
    else:
        # Isolated list: every item sits at depth > 0 with no depth-0 sibling in this
        # same call to anchor nesting level 0. createParagraphBullets assigns each
        # paragraph nestingLevel = (its leading-tab count) - (the minimum leading-tab
        # count across the whole range), so a list with no 0-tab paragraph collapses
        # entirely to nestingLevel 0 — rendering the depth-0 glyph (● disc) even though
        # the per-level indent is bumped so the item still *looks* nested (confirmed
        # live, #439). isolated_bullet_run_wrap_requests (indices.py, shared with
        # style.py per #727) prepends a throwaway 0-tab anchor paragraph, bullets the
        # extended range (anchor -> level 0, real items -> their true level and its
        # correct glyph), then deletes the anchor. The insert (+1) and delete (-1)
        # cancel, so every position outside [start, end] — later lists, table/image
        # inserts — is left exactly where an ordinary single call would leave it.
        #
        # Because the anchor always contributes 0 tabs, the minimum across the
        # extended range is always 0 regardless of min_depth — so every item lands at
        # nestingLevel == its own depth exactly (min_depth == 1 -> level 1,
        # min_depth == 2 -> level 2, etc.), never clamped to level 1. This is a
        # deliberate decision (#714, following the #439 fix in PR #711): the converter
        # renders the source's true nesting depth faithfully rather than clamping a
        # deeply-nested fragment (whose ancestors were dropped for having no text of
        # their own) to look one level deep.
        requests = isolated_bullet_run_wrap_requests(start, end, preset)

    tabs_ahead = segment_meta[top.first].tabs_through - segment_meta[top.first].own_tabs
    # A block in the range loses its own leading tabs to that call too, a paragraph
    # the API reads like any other, and they aren't depth-tabs: they go back with the
    # block's bullet, below, so positions past `top` never see them gone.
    in_range = [index for index in top.continuations if index <= top.last]
    block_tabs = {index: _leading_tabs(segment_meta[index]) for index in in_range}
    tabs_in_blocks = list(
        accumulate(sum(count for _, count in block_tabs[index]) for index in in_range)
    )

    def block_tabs_before(index: int) -> int:
        position = bisect_left(in_range, index)
        return tabs_in_blocks[position - 1] if position else 0

    def after_top(index: int) -> tuple[int, int]:
        """Segment `index`'s (start, end) once `top`'s first call consumed its tabs."""
        seg = segment_meta[index]
        before = block_tabs_before(index)
        own_start = seg.tabs_through - seg.own_tabs - tabs_ahead + before
        own_block_tabs = sum(count for _, count in block_tabs.get(index, ()))
        return (
            seg.doc_start - own_start,
            seg.doc_end - (seg.tabs_through - tabs_ahead + before + own_block_tabs),
        )

    for bullet_list in top.nested:
        list_start = after_top(bullet_list.first)[0]
        list_end = after_top(bullet_list.last)[1]
        rng = {"startIndex": list_start, "endIndex": list_end}
        requests.append({"deleteParagraphBullets": {"range": rng}})
        requests.append(
            {
                "updateParagraphStyle": {
                    "range": rng,
                    "paragraphStyle": {
                        "indentStart": {"magnitude": 0, "unit": "PT"},
                        "indentFirstLine": {"magnitude": 0, "unit": "PT"},
                    },
                    "fields": "indentStart,indentFirstLine",
                }
            }
        )
        tabs = 0
        for index in range(bullet_list.last, bullet_list.first - 1, -1):
            # Every item here sits deeper than the list it's nested in, so it has tabs.
            # A block inside an item has none (#1094); it's taken out below.
            own_tabs = segment_meta[index].own_tabs
            if not own_tabs:
                continue
            requests.append(
                {
                    "insertText": {
                        "location": {"index": after_top(index)[0]},
                        "text": "\t" * own_tabs,
                    }
                }
            )
            tabs += own_tabs
        requests.extend(
            isolated_bullet_run_wrap_requests(
                list_start, list_end + tabs, bullet_list.preset, barrier=True
            )
        )
    # A block inside an item that sits in the range was bulleted with it; it comes out
    # last, once no later call can bullet it again (#1094). Docs numbers a list's items
    # by listId, so the items after it keep counting (confirmed live). Its indent is set
    # after the whole bullet pass (ast_to_requests).
    # Latest first, so putting a block's tabs back leaves the earlier ranges valid.
    for index in reversed(in_range):
        start, end = after_top(index)
        requests.append(
            {"deleteParagraphBullets": {"range": {"startIndex": start, "endIndex": end}}}
        )
        for offset, count in reversed(block_tabs[index]):
            requests.append(
                {"insertText": {"location": {"index": start + offset}, "text": "\t" * count}}
            )
    return requests


def _leading_tabs(seg: _SegmentMeta) -> list[tuple[int, int]]:
    """The leading tabs of each paragraph in a non-item block, as (offset of the
    paragraph in the block with these tabs already gone, how many), in order.
    createParagraphBullets removes them from any paragraph in its range. A code
    block is one paragraph, since its line breaks are written as "\v"."""
    text = "".join(run.text for run in seg.runs if isinstance(run, Run))
    lines = [text] if _is_code_paragraph(seg.node) else text.split("\n")
    tabs: list[tuple[int, int]] = []
    offset = 0
    for line in lines:
        rest = line.lstrip("\t")
        if len(rest) != len(line):
            tabs.append((offset, len(line) - len(rest)))
        offset += utf16_len(rest) + 1
    return tabs


def _strip_bullet_leading_tabs(runs: list[Run | Image]) -> list[Run | Image]:
    """Return `runs` with the literal tab character(s) that open each line of its
    text removed: the start of its text and the start after each "\n", since each
    line is a paragraph createParagraphBullets reads (PR #1399 QA round 1). It never
    mutates the caller's Run/Image objects —
    the AST is caller-owned and this function must stay side-effect-free on it
    (contrast html_parser.py's `_make_bullet_item`, which mutates in place, but
    only ever on a list it just built from its own fresh buffer, never on an
    already-finalized AST a caller still holds a reference to).

    A run that becomes empty after stripping is dropped entirely — mirrors
    `_make_bullet_item`'s own `runs.pop(0)` after its checkbox-marker strip —
    so a leading tab spanning more than one run (e.g. a tab-only run followed
    by a run whose own text also starts with a tab) is still fully consumed.
    A line's tabs end at its first other character. An Image contributes no
    text, and at createParagraphBullets time it isn't in the doc yet, so it's
    passed through unchanged without ending the line's tabs.
    """
    result: list[Run | Image] = []
    at_line_start = True
    for item in runs:
        if not isinstance(item, Run):
            result.append(item)
            continue
        kept: list[str] = []
        for char in item.text:
            if char == "\t" and at_line_start:
                continue
            kept.append(char)
            at_line_start = char == "\n"
        new_text = "".join(kept)
        if new_text == item.text:
            result.append(item)
        elif new_text:
            result.append(replace(item, text=new_text))
        # else fully consumed: dropped
    return result


def _is_code_paragraph(node: DocNode) -> bool:
    """A Paragraph whose every Run is code-styled (font_family='Courier New') is
    the AST shape html_parser.py builds for a <pre><code> block (#103) — mirrors
    ast_to_markdown.py's identical _is_code_block predicate, kept as a separate
    copy rather than a shared import to avoid a write/read circular import
    between this module and ast_to_markdown.py (which already imports from here)."""
    if not isinstance(node, Paragraph):
        return False
    runs = [r for r in node.runs if isinstance(r, Run)]
    return bool(runs) and all(r.font_family == "Courier New" for r in runs)


def extract_images(nodes: list[DocNode]) -> list[Image]:
    """Collect every Image node in `nodes`, in document order.

    Used by docs/content.py's conversion to give each image a placeholder URI for
    ast_to_requests, which stays a synchronous, I/O-free function like the rest
    of this module (#333). The caller resolves each image's src to a fetchable
    URI (a Drive upload, a share-permission grant, or both) only after the
    requests are built, so a failed conversion never reaches the doc (#1240).

    Walks body-level nodes' own `runs` and every table cell's children, recursing
    into nested tables (#1073).
    """
    images: list[Image] = []
    for node in nodes:
        items = iter_cell_leaves(node) if isinstance(node, Table) else node.runs
        images.extend(item for item in items if isinstance(item, Image))
    return images


def heading_image_ids(nodes: list[DocNode]) -> set[int]:
    """id() of every Image in a paragraph the heading-anchor pass reads as a heading:
    any named style but NORMAL_TEXT (a Heading, a BulletItem with heading_level, a
    TITLE/SUBTITLE NamedBlock), matching _walk_headings_and_anchor_runs.

    Such an image gets no fallback text when it isn't embedded (#1232 QA round 1):
    the text would join the heading's own and change its slug, so a "#slug" link
    written against the heading (GitHub leaves image alt text out of a slug) would
    be stripped. It's dropped and reported, as before #1099."""
    ids: set[int] = set()
    for node in nodes:
        if (
            isinstance(node, Heading)
            or (isinstance(node, BulletItem) and node.heading_level is not None)
            or (isinstance(node, NamedBlock) and node.style_type != "NORMAL_TEXT")
        ):
            ids.update(id(item) for item in node.runs if isinstance(item, Image))
    return ids


def list_item_image_ids(nodes: list[DocNode]) -> set[int]:
    """id() of every Image in a BulletItem's own text, whose style requests
    ast_to_requests builds with a marker guard (_image_style_requests). Its fallback
    text, built later by ImageFallbacks, needs the same guard."""
    return {
        id(item)
        for node in nodes
        if isinstance(node, BulletItem)
        for item in node.runs
        if isinstance(item, Image)
    }


def unstorable_links(nodes: list[DocNode]) -> list[tuple[str, str]]:
    """(target, reason) for every distinct link target in `nodes` that
    links.storable_link_url refuses, in document order: the links ast_to_requests
    and fill_tables will write as plain text (#1180), with links.link_refusal's
    reason. Walks the same leaves as extract_images, so a linked image and a table
    cell's runs count too. Each target is the stripped value, so " ./guide.md" and
    "./guide.md" are one target. An empty or whitespace-only target names nothing
    to report and is skipped."""
    dropped: dict[str, str] = {}
    for node in nodes:
        items = iter_cell_leaves(node) if isinstance(node, Table) else node.runs
        for item in items:
            target = (item.link_url or "").strip()
            if target and target not in dropped:
                # A non-empty target means link_url is set.
                reason = link_refusal(item.link_url)  # pyright: ignore[reportArgumentType]
                if reason is not None:
                    dropped[target] = reason
    return list(dropped.items())


def iter_cell_leaves(table: Table) -> Iterator[Run | Image]:
    """Every Run and Image in `table`'s cells, nested tables included, in document order."""
    for row in table.rows:
        for cell in row.cells:
            for child in cell.children:
                if isinstance(child, Table):
                    yield from iter_cell_leaves(child)
                else:
                    yield child


def ast_to_requests(
    nodes: list[DocNode],
    start_index: int = 1,
    image_uris: dict[int, str] | None = None,
    *,
    image_styles: dict[int, list[dict]] | None = None,
    table_gaps: dict[int, str] | None = None,
) -> tuple[list[dict], list[Table]]:
    """Convert AST nodes to phase-1 batchUpdate requests and a list of Table nodes.

    Requests are built in three ordering-sensitive stages, applied in this order:

      1. Styling requests (paragraph/heading/NamedBlock styles, blockquote styling,
         inline run styles) — these assume no position has shifted yet, since every
         index they reference was computed against the freshly-built full_text before
         any other request has run.
      2. createParagraphBullets calls for BulletItem nesting (#336) — one call per
         top-level list, followed by the requests that take each nested list not
         merged into it back out (#1072), applied in descending document order
         (see the grouping loop below). Each call consumes/removes its own
         leading tab characters, shifting every later position backward, so this
         stage must run after stage 1 (which assumes nothing has shifted) but before
         stage 3 (whose own positions are pre-adjusted for exactly this shift).
      3. A combined descending-position pass for insertTable + insertInlineImage
         requests (#333) — both shift later positions the same way stage 2 does, so
         they're interleaved by true final position rather than processed as two
         separate blocks.

    Tables are NOT filled here. The caller must execute a second pass using fill_tables()
    after running the phase-1 batchUpdate, so that live cell indices are available.

    image_uris: maps id(image) (for each Image returned by extract_images(nodes), called
    on this same `nodes` value beforehand) to the URI its insertInlineImage request gets.
    An Image with no entry here is silently omitted from the requests — same fallback as
    any other unsupported construct. docs/content.py passes a placeholder for every image
    and, once the images resolve, swaps in each real URI and replaces an unresolved
    image's request with its fallback text (#1240, #1099).

    image_styles: if given, filled with id(insertInlineImage request) -> the requests
    that style and link that image (_image_style_requests: its updateTextStyle, with a
    list item's marker guard around it when it has one), which every image has, so a
    caller that drops a failed image request can drop them too, by identity rather
    than by matching request shapes.

    table_gaps: if given, filled with id(request) -> "spaceAbove" or "spaceBelow" for
    each paragraph gap set beside a table (#1427), so without_paragraph_gaps can keep
    it for a doc whose own spacing doesn't set that field.

    Returns (requests, tables) where tables is the list of Table AST nodes in document
    order.
    """
    if image_uris is None:
        image_uris = {}
    nodes, continuing = _resolve_list_starts(nodes)
    # After it, so a list of checked items still ends the numbered list before it.
    nodes = _checked_stand_ins(nodes)
    nodes, separators = _with_quote_separators(_wrap_quoted_tables(nodes))
    text_parts: list[str] = []
    utf16_offset = 0
    segment_meta: list[_SegmentMeta] = []
    # Nested-bullet leading tabs (see below) are consumed/removed by their own
    # createParagraphBullets call, shifting everything after them backward — including
    # any table (or image — #333) positioned later in the doc. pending_tables tracks,
    # for each table, how many such tabs will have been consumed ahead of it by the
    # time insertTable actually runs; segment_meta's own tabs_through field does the
    # same for images (see below).
    pending_tables: list[_PendingTable] = []
    cumulative_tabs = 0

    for order, node in enumerate(nodes):
        if isinstance(node, Table):
            num_rows = len(node.rows)
            num_cols = max((sum(c.colspan for c in row.cells) for row in node.rows), default=0)
            if num_rows == 0 or num_cols == 0:
                # No insertTable request is emitted below for a degenerate table, so it must
                # not be added to pending_tables either — fill_tables() zips the returned
                # tables list positionally against the tables actually present in the live
                # doc, and a table with no insertTable request never shows up there.
                continue
            pending_tables.append(
                _PendingTable(
                    node, start_index + utf16_offset, cumulative_tabs, order, num_rows, num_cols
                )
            )
            # A placeholder paragraph to insert the table at, deleted right after it
            # (#1097). insertTable gives the table and its empty cells the style at the
            # insertion point: inserted at the next block, a list or quote indented the
            # table (an indent the API can't reset afterward) and that block's first
            # character's text style (bold, Courier New, a heading's color) went into
            # every cell. The placeholder is reset to plain after the bullet pass (below),
            # so the table starts plain.
            text_parts.append("\n")
            utf16_offset += 1
        else:
            doc_start = start_index + utf16_offset
            # Leading tab characters encode a bullet's nesting depth for
            # createParagraphBullets, which infers (and removes) nesting level from
            # leading tabs in each paragraph — the only mechanism the Docs API exposes
            # for setting it (#336). Consumed later by the nested-bullet pass below.
            # node.depth is never negative — html_parser.py's _make_bullet_item clamps
            # an orphan <li>'s (outside any <ul>/<ol>) depth to 0 at the source, so it
            # takes the same direct min_depth==0 path a normal depth-0 item does below
            # rather than needlessly falling into the isolated-run wrap path (#434
            # finding 3). Clamping there once, instead of at every consumer here,
            # closes finding 4 (the clamp used to be repeated 3x in this file alone).
            tabs = "\t" * node.depth if isinstance(node, BulletItem) else ""
            # A task item's glyph, when its marker doesn't show its state (#1280).
            prefix = task_prefix(node) if isinstance(node, BulletItem) else ""
            # Images (#333) contribute zero characters here — they're not part of the
            # text at all, just a positional marker resolved into its own
            # insertInlineImage request below, exactly like a Table.
            offset_runs = node.runs
            run_text = "".join(r.text for r in node.runs if isinstance(r, Run))
            if isinstance(node, BulletItem) and (run_text.startswith("\t") or "\n\t" in run_text):
                # Every line of an item's text is a paragraph in its list's
                # createParagraphBullets range, so a tab opening a later line (the
                # indentation of pretty-printed HTML, #1229's "\n\t\t" shape) is
                # read and consumed the same way and is stripped too (PR #1399 QA
                # round 1): left in, it went uncounted by tabs_through, and every
                # style or insert mapped past the bullet pass landed short.
                #
                # A literal leading tab in the item's own source text (e.g.
                # hand-formatted HTML/markdown) is indistinguishable, once
                # concatenated with `tabs` above, from our own synthesized
                # depth-tabs — createParagraphBullets reads *all* leading tab
                # characters in the paragraph to infer nesting level, not just the
                # ones this function intended as depth markers. Left un-stripped,
                # it would nest the item one level deeper than intended AND get
                # consumed/removed by that same call without being counted in
                # cumulative_tabs, desyncing every later table/image position
                # (#434 finding 1). Stripped instead of preserved, since the
                # alternative silently corrupts nesting depth for the whole item.
                # Applies unconditionally, at every depth including 0 — even with
                # no synthetic tabs of our own to merge with, a lone literal
                # leading tab is still misread by createParagraphBullets as a
                # depth-1 signal relative to the rest of the run's own call. This
                # IS a real content-loss tradeoff at depth 0 specifically: a
                # genuinely-authored leading tab character (as opposed to one a
                # hand-formatted source merely used for indentation) is silently
                # dropped rather than preserved and escaped some other way — no
                # visual placeholder is substituted for it. Accepted as the
                # simpler behavior (#434 finding 5, QA round 2) since the Docs API
                # gives this function no way to insert a literal leading tab
                # character into a bulleted paragraph without it being reread as
                # a nesting-depth signal on the very next createParagraphBullets
                # call regardless of what emitted it.
                #
                # offset_runs (used below by the per-run style/position offset
                # math, segment_meta.runs) must reflect this exact same strip —
                # node.runs itself is left untouched (this function must not
                # mutate the caller's AST), so a style range or image position
                # computed from node.runs's own unstripped run.text would still
                # count the removed tab character(s), overrunning by however many
                # were stripped — PR #768's QA round 2 caught this in finding 1's
                # own first version.
                offset_runs = _strip_bullet_leading_tabs(node.runs)
                run_text = "".join(r.text for r in offset_runs if isinstance(r, Run))
            text = prefix + run_text
            # A multi-line fenced code block is one Paragraph node whose Run text
            # carries embedded "\n" line breaks (html_parser.py's <pre> handling) —
            # but the Docs API treats every "\n" in inserted text as a new paragraph
            # boundary, so inserting it literally here silently fragments one code
            # block into N separate NORMAL_TEXT paragraphs (issue #719), contradicting
            # markdown-support.md's own documented mapping of a fenced block to a
            # single "monospace paragraph". Using "\v" (the same soft-line-break
            # convention insert_softbreak_paragraph already uses) for the *embedded*
            # breaks keeps the whole block as one Docs paragraph while still
            # rendering each line on its own visual line; the node's own trailing
            # "\n" appended below is untouched, since that one is a real paragraph
            # boundary to whatever node comes next. doc_to_ast.py's _text_run_to_run
            # reverses this on read, so get_doc_as_markdown round-trips it correctly.
            if _is_code_paragraph(node) and "\n" in text:
                text = text.replace("\n", "\v")
            # Every node reaching this loop is one html_parser.py already decided
            # is worth a line in the doc — a node with runs=[] (an unsupported
            # construct like a bare <hr>, #401) as much as a node whose runs are
            # non-empty but whitespace-only (e.g. a standalone `&nbsp;` used as a
            # deliberate blank-line spacer, #402). Emit its text as-is rather than
            # re-deciding "is this content" here; the empty-string case (runs=[])
            # still contributes just the trailing "\n" below.
            appended_text = tabs + text + "\n"
            text_parts.append(appended_text)
            utf16_offset += utf16_len(appended_text)
            doc_end = start_index + utf16_offset
            if tabs:
                cumulative_tabs += utf16_len(tabs)
            # Captured *after* this node's own tabs are added: any image inside this
            # node's own runs sits past those tabs (skip_len already accounts for
            # them), so its own createParagraphBullets removal — part of the same
            # descending pass images and tables share below — shifts it too, not
            # just tabs from strictly earlier nodes.
            segment_meta.append(
                _SegmentMeta(
                    node=node,
                    doc_start=doc_start,
                    doc_end=doc_end,
                    skip_len=utf16_len(tabs) + utf16_len(prefix),
                    own_tabs=utf16_len(tabs),
                    tabs_through=cumulative_tabs,
                    runs=offset_runs,
                    order=order,
                )
            )

    requests: list[dict] = []
    full_text = "".join(text_parts)
    # createParagraphBullets calls are deferred: they must run after every other request
    # below (which all assume no positions have shifted yet) but before the combined
    # table/image insertion pass further down — see the loop after segment_meta for why
    # they're applied in descending document order. Each entry's value is a list because
    # an isolated depth>0 list (no depth-0 anchor item) expands to three requests — a
    # throwaway anchor insert, the bullets call, and the anchor delete — and a nested
    # list taken back out adds its own (#1072); see _top_list_requests.
    bullet_run_requests: list[tuple[int, list[dict]]] = []
    # Combined descending-position insertion pass (tables + images, #333): both shift
    # every later, not-yet-processed position, so they must be interleaved by their true
    # final position rather than processed as two separate blocks — see ast_to_requests's
    # docstring. Each entry is (sort_key, requests): an insert request, followed for a
    # linked image by the updateTextStyle that links it (#977). sort_key is
    # (final_position, node order, item order) — see the sort at the end.
    positional_inserts: list[tuple[tuple[int, int, int], list[dict]]] = []

    if full_text:
        requests.append({"insertText": {"location": {"index": start_index}, "text": full_text}})

        spacing = _block_spacing(nodes, separators)
        top_lists = _bullet_lists(segment_meta, continuing)
        # Every BulletItem's inline styles, sent after the bullet pass (#1383).
        item_run_styles: list[dict] = []
        # The blocks between a list and the list that continues it (#1118): outside
        # every item, but bulleted and taken back out like a block inside one.
        between_lists = {
            id(segment_meta[index].node)
            for top in top_lists
            for index in top.continuations
            if _list_content_depth(segment_meta[index].node) is None
        }
        for seg in segment_meta:
            node = seg.node
            doc_start, doc_end = seg.doc_start, seg.doc_end
            rng = {"startIndex": doc_start, "endIndex": doc_end}
            # A block inside a list item gets its indent, quote styling, rule line and
            # spacing after the bullet pass (#1094), since that pass may bullet it before
            # taking it back out, and createParagraphBullets overwrites both indents.
            deferred = (
                isinstance(node, BulletItem)
                or _list_content_depth(node) is not None
                or _literal_item_level(node) is not None
                or id(node) in between_lists
            )

            if isinstance(node, Heading):
                requests.append(
                    {
                        "updateParagraphStyle": {
                            "range": rng,
                            "paragraphStyle": {"namedStyleType": f"HEADING_{node.level}"},
                            "fields": "namedStyleType",
                        }
                    }
                )
                requests.append({"deleteParagraphBullets": {"range": rng}})
            elif isinstance(node, Paragraph):
                requests.append({"deleteParagraphBullets": {"range": rng}})
                if node.rule and not deferred:
                    requests.extend(_rule_requests(rng, quoted=node.blockquote_depth > 0))
            elif isinstance(node, NamedBlock):
                requests.append(
                    {
                        "updateParagraphStyle": {
                            "range": rng,
                            "paragraphStyle": {"namedStyleType": node.style_type},
                            "fields": "namedStyleType",
                        }
                    }
                )
                requests.append({"deleteParagraphBullets": {"range": rng}})
            elif isinstance(node, BulletItem) and node.heading_level is not None:
                # A heading that is the item's own text (#1094): createParagraphBullets
                # keeps a paragraph's named style (confirmed live).
                requests.append(
                    {
                        "updateParagraphStyle": {
                            "range": rng,
                            "paragraphStyle": {"namedStyleType": f"HEADING_{node.heading_level}"},
                            "fields": "namedStyleType",
                        }
                    }
                )
            # BulletItem's own createParagraphBullets request is handled by the grouping
            # pass below, not here.

            # Blockquote styling (#476): a left border + scaled indent, applied uniformly
            # regardless of node type (Heading/Paragraph/NamedBlock/BulletItem can all be
            # blockquote content) since Google Docs has no native blockquote paragraph
            # style to set instead — see docs/design/blockquote-representation.md.
            # A BulletItem's waits until after the bullet pass below:
            # createParagraphBullets overwrites both paragraph indents with the list
            # preset's own, so a quote indent set here was lost (#1056).
            if node.blockquote_depth > 0 and not deferred:
                requests.append(_blockquote_style_request(rng, node.blockquote_depth))

            # Block spacing and quote separators (#1098). A BulletItem's spacing waits for
            # the bullet pass, like its quote styling above.
            if id(node) in separators:
                requests.extend(_collapse_paragraph_requests(rng))
            elif seg.order in spacing and not deferred:
                requests.extend(_spacing_requests(rng, spacing[seg.order], table_gaps))

            # Inline run styles for non-table content (bold, italic, links, font_family, etc.)
            # skip_len skips past any leading nesting tabs and checkbox glyph so run
            # offsets stay accurate. Image entries (#333) contribute 0 to offset (they're
            # not part of the text) and are queued into positional_inserts instead of a
            # style request. Walks seg.runs, NOT node.runs — for a BulletItem with a
            # stripped literal leading tab (#434 finding 1), those differ, and using
            # node.runs's own unstripped text here would overrun every offset by however
            # many tab characters were stripped but never actually inserted (the
            # regression PR #768's QA round 2 caught in finding 1's own first version).
            #
            # A BulletItem's run styles wait for the bullet pass (#1383), or its marker
            # would take any style its whole text shares.
            offset = seg.skip_len
            item_paragraphs = _item_paragraph_spans(seg) if isinstance(node, BulletItem) else []
            for item_order, item in enumerate(seg.runs, start=1):
                if isinstance(item, Image):
                    uri = image_uris.get(id(item))
                    if uri is not None:
                        image_position = _after_bullet_pass(doc_start + offset, seg.tabs_through)
                        image_requests = _image_insert_requests(
                            item, uri, image_position, in_list_item=isinstance(node, BulletItem)
                        )
                        if image_styles is not None:
                            image_styles[id(image_requests[0])] = image_requests[1:]
                        positional_inserts.append(
                            ((image_position, seg.order, item_order), image_requests)
                        )
                    continue
                run_len = utf16_len(item.text)
                if run_len > 0 and isinstance(node, BulletItem):
                    item_run_styles.extend(
                        _item_run_style_requests(item, seg, offset, run_len, item_paragraphs)
                    )
                elif run_len > 0:
                    style_reqs = _run_style_requests(
                        item, doc_start + offset, doc_start + offset + run_len
                    )
                    requests.extend(style_reqs)
                offset += run_len

        # One createParagraphBullets call per top-level list, rather than one call per
        # paragraph. createParagraphBullets infers nesting level from each paragraph's
        # own leading tab count, but only reliably does so *relative to the other
        # paragraphs covered by the same call* — issuing one call per paragraph let call
        # order/adjacency to an already-bulleted neighbor override the tab-encoded depth,
        # producing visibly inconsistent nesting live even though each call's own
        # leading-tab count and range boundaries were individually correct (confirmed
        # live, PR #432 QA round 1: same-depth siblings landed at different indentation
        # levels, and ordered lists lost continuous numbering). One atomic call spanning
        # the whole list is the pattern Google's own Docs API samples use for building
        # nested lists. Each list nested in it that isn't merged into it is taken back
        # out afterward, so the outer list keeps counting past it (#1072,
        # _top_list_requests).
        for top in top_lists:
            bullet_run_requests.append(
                (segment_meta[top.first].doc_start, _top_list_requests(top, segment_meta))
            )

        # Applied latest-in-document-first: each call's own range is still valid at the
        # point it runs (nothing before it in the doc has shifted yet), and processing
        # this way means an earlier, not-yet-processed run's range is never invalidated
        # by a later run's own tab consumption (or, for an isolated run, its net-zero
        # anchor insert/delete pair).
        for _, grouped in sorted(bullet_run_requests, key=lambda item: item[0], reverse=True):
            requests.extend(grouped)

        requests.extend(item_run_styles)

        # Blockquote styling for quoted list items (#1056) runs after the whole bullet
        # pass: createParagraphBullets overwrites both paragraph indents. Every tab has
        # been consumed by then, so ranges map through _after_bullet_pass like the
        # table/image inserts below; paragraph styling shifts nothing for them.
        # A block inside a list item (#1094) is styled here too, indented to its item's
        # text.
        for seg in segment_meta:
            node = seg.node
            rng = {
                "startIndex": _after_bullet_pass(seg.doc_start, seg.tabs_through - seg.own_tabs),
                "endIndex": _after_bullet_pass(seg.doc_end, seg.tabs_through),
            }
            if isinstance(node, BulletItem):
                # An unquoted item still takes the quote-edge gap beside a quoted table.
                if node.blockquote_depth > 0:
                    requests.append(
                        _blockquote_style_request(rng, node.blockquote_depth, list_level=node.depth)
                    )
            else:
                indent_request = _deferred_indent_request(
                    node, rng, between_lists=id(node) in between_lists
                )
                if indent_request is None:
                    continue
                requests.append(indent_request)
                if isinstance(node, Paragraph) and node.rule:
                    requests.extend(_rule_requests(rng, quoted=node.blockquote_depth > 0))
            if seg.order in spacing and id(node) not in separators:
                requests.extend(_spacing_requests(rng, spacing[seg.order], table_gaps))

        # Each table's placeholder, reset to plain after the bullet pass, since a table
        # between two same-preset list items sits inside their one createParagraphBullets
        # range (the run skips Table nodes, so both items stay one list). Mapped through
        # _after_bullet_pass like the inserts below.
        for pending in pending_tables:
            position = _after_bullet_pass(pending.position, pending.tab_offset)
            requests.extend(
                _table_placeholder_requests(
                    position,
                    pending.node.blockquote_depth,
                    pending.node.list_depth,
                    quote_bar=pending.node.quote_bar,
                )
            )

    # Queue each table's insertTable request into the same positional_inserts pass
    # images use above. Position is adjusted for any nested-bullet leading tabs already
    # consumed ahead of it (those requests precede this combined pass in the array, so by
    # the time it runs, that many characters have already been removed from in front of
    # this table).
    #
    # The table goes in at its placeholder, which insertTable pushes to just after the
    # table; the deleteContentRange right after removes it. Everything later in the doc
    # was inserted earlier in this descending pass, so the delete shifts nothing still
    # to come. content.py's _positional_insert_tail_start counts the delete as part of
    # this pass by its position right after an insertTable.
    for pending in pending_tables:
        num_rows, num_cols = pending.rows, pending.columns
        position = _after_bullet_pass(pending.position, pending.tab_offset)
        placeholder_after = position + _inserted_table_length(num_rows, num_cols)
        positional_inserts.append(
            (
                (position, pending.order, 0),
                [
                    {
                        "insertTable": {
                            "rows": num_rows,
                            "columns": num_cols,
                            "location": {"index": position},
                        }
                    },
                    {
                        "deleteContentRange": {
                            "range": {
                                "startIndex": placeholder_after,
                                "endIndex": placeholder_after + 1,
                            }
                        }
                    },
                ],
            )
        )

    # Applied latest-document-position-first (tables and images interleaved by their true
    # final position, not as two separate blocks): each insertion's own target position is
    # still valid at the point it runs, since nothing before it in the doc has shifted yet,
    # and processing this way means an earlier, not-yet-processed insertion's position is
    # never invalidated by a later one's own content (#333 generalizes this from the
    # table-only version of the same pattern).
    #
    # Inserts that share a position (adjacent images with no text between them, or a
    # table and the image right after it) are each inserted *in front of* whatever is
    # already at that position, so the later one in the document must go first. The
    # node/item order in the key does that; sorting by position alone kept source order
    # within a tie and wrote adjacent images reversed (PR #992 QA round 1).
    for _, insert_requests in sorted(positional_inserts, key=lambda item: item[0], reverse=True):
        requests.extend(insert_requests)

    return requests, [pending.node for pending in pending_tables]


# Left-border quote bar + per-level indent (#476). Confirmed live (scratch doc round
# trip) that paragraphStyle.borderLeft is genuinely writable via updateParagraphStyle
# and persists — not one of the Docs API's read-only-despite-schema-silence fields (see
# CLAUDE.md's "Verify a ticket's API premise live" note; #404's tabStops was the
# cautionary case this now double-checks against).
_BLOCKQUOTE_INDENT_PT_PER_LEVEL = 36
# The quote bar's gray, shared by a rule's line so a quoted rule matches its bar.
_BORDER_GRAY = {"color": {"rgbColor": {"red": 0.6, "green": 0.6, "blue": 0.6}}}
_BLOCKQUOTE_BORDER = {
    "color": _BORDER_GRAY,
    "width": {"magnitude": 3, "unit": "PT"},
    "padding": {"magnitude": 8, "unit": "PT"},
    "dashStyle": "SOLID",
}

# A quoted table's quote bar (#1122). A table takes no paragraph border, so a quoted
# table goes in the one cell of a 1x1 wrapper table whose left cell border is the bar
# and whose other borders are 0 wide (the API rejects a transparent cell border). Docs
# draws a paragraph's bar its padding plus its width left of the indent, and a table's
# border centered on the table's edge, so the wrapper sits that far, less half the
# bar, left of the quote's indent: its bar then lines up with the bar of the quote's
# paragraphs. A nested table starts at its cell's left padding, not past the border,
# so the same padding puts the quoted table back at the quote's indent (both
# confirmed live).
_QUOTE_BAR_WIDTH_PT = _BLOCKQUOTE_BORDER["width"]["magnitude"]
_QUOTE_BAR_OFFSET_PT = _BLOCKQUOTE_BORDER["padding"]["magnitude"] + _QUOTE_BAR_WIDTH_PT / 2


# Paragraph indents createParagraphBullets gives a list item at nesting level n, for
# both presets ast_to_requests uses (confirmed live, #1056): first line (glyph) at
# 18 + 36n pt, wrapped text at 36 + 36n pt. Docs caps nestingLevel at 8: an item
# with more leading tabs lands at level 8 (confirmed live, PR #1089 QA round 1).
_LIST_INDENT_PT_PER_LEVEL = 36
_LIST_INDENT_START_PT = 36
_LIST_INDENT_FIRST_LINE_PT = 18
_MAX_LIST_NESTING_LEVEL = 8


def list_level_indents(level: int) -> tuple[int, int]:
    """(indentFirstLine, indentStart), in points, of a list item at nesting level
    `level` in the presets ast_to_requests uses, with `level` capped as Docs caps it."""
    level_indent = _LIST_INDENT_PT_PER_LEVEL * min(level, _MAX_LIST_NESTING_LEVEL)
    return _LIST_INDENT_FIRST_LINE_PT + level_indent, _LIST_INDENT_START_PT + level_indent


def _block_indents(
    blockquote_depth: int, *, item_level: int | None = None, content_level: int | None = None
) -> tuple[int, int]:
    """(indentFirstLine, indentStart), in points, of a block: the one place the list and
    quote indents combine, for quoted list items, blocks inside list items and quoted
    tables alike. A list item at `item_level` keeps its glyph's hanging indent; a block
    inside an item at `content_level` (#1094) sits at that item's text indent, both
    lines alike; anything else starts at the margin. Each quote level adds its step on
    top, whichever of the list and the quote encloses the other."""
    if item_level is not None:
        first_line, start = list_level_indents(item_level)
    elif content_level is not None:
        first_line = start = list_level_indents(content_level)[1]
    else:
        first_line = start = 0
    quote_indent = _BLOCKQUOTE_INDENT_PT_PER_LEVEL * blockquote_depth
    return first_line + quote_indent, start + quote_indent


def _indent_style_request(rng: dict, indents: tuple[int, int], *, border: bool) -> dict:
    """updateParagraphStyle request setting both indents (indentFirstLine is absolute,
    not relative to indentStart: leaving it unset put a single-line quote's only line at
    the margin, #1056), plus the quote's left border when `border`."""
    first_line, start = indents
    paragraph_style: dict = {
        "indentStart": {"magnitude": start, "unit": "PT"},
        "indentFirstLine": {"magnitude": first_line, "unit": "PT"},
    }
    if border:
        paragraph_style["borderLeft"] = _BLOCKQUOTE_BORDER
    return {
        "updateParagraphStyle": {
            "range": rng,
            "paragraphStyle": paragraph_style,
            "fields": ",".join(paragraph_style),
        }
    }


def _blockquote_style_request(rng: dict, depth: int, list_level: int | None = None) -> dict:
    """updateParagraphStyle request giving a blockquote paragraph a left border and an
    indent scaled by nesting depth — Google Docs has no native blockquote paragraph
    style, so this is the closest visual equivalent the API's ParagraphStyle exposes.

    A list item (`list_level` given) keeps its glyph's hanging indent, shifted by the
    quote indent; the request must run after the item's createParagraphBullets."""
    return _indent_style_request(rng, _block_indents(depth, item_level=list_level), border=True)


def _list_content_style_request(rng: dict, list_depth: int, blockquote_depth: int) -> dict:
    """updateParagraphStyle request indenting a block inside a list item (#1094) to its
    item's text, with a quote's left border when it's quoted. Must run after the bullet
    pass: the block may have been bulleted and taken back out, which leaves the list
    level's indents."""
    indents = _block_indents(blockquote_depth, content_level=list_depth)
    return _indent_style_request(rng, indents, border=blockquote_depth > 0)


def _literal_item_level(node: DocNode) -> int | None:
    """The list level a node stands in an item of (#1118), or None for any other."""
    return node.literal_item_level if isinstance(node, (Paragraph, Heading)) else None


def _literal_item_indents(node: Paragraph | Heading, level: int) -> tuple[int, int]:
    """(indentFirstLine, indentStart) of a stand-in. Its text stays at the list level's
    text indent, where the blocks and sublists under it line up, and a wide marker
    starts further left to make room. Only a marker wider than that whole indent
    moves the text itself."""
    quote_indent = _block_indents(node.blockquote_depth)[0]
    text_indent = list_level_indents(level)[1]
    gap = node.literal_item_gap
    return max(text_indent - gap, 0) + quote_indent, max(text_indent, gap) + quote_indent


def _deferred_indent_request(node: DocNode, rng: dict, *, between_lists: bool) -> dict | None:
    """The indent request a non-item block takes after the bullet pass, or None when
    it set its style before that pass. A stand-in for a list item (#1118) takes the
    item's hanging indent, a block inside an item its item's text, and a block
    between a list and the list that continues it goes back to where it was: the
    quote's indent, or whatever its named style gives it (fields named, values
    absent: the bullet pass left the list level's indents)."""
    quote_depth = node.blockquote_depth
    level = _literal_item_level(node)
    if level is not None:
        # Only a Paragraph or Heading stand-in has a literal item level.
        indents = _literal_item_indents(node, level)  # pyright: ignore[reportArgumentType]
        return _indent_style_request(rng, indents, border=quote_depth > 0)
    content_depth = _list_content_depth(node)
    if content_depth is not None:
        return _list_content_style_request(rng, content_depth, quote_depth)
    if not between_lists:
        return None
    if quote_depth > 0:
        return _blockquote_style_request(rng, quote_depth)
    return {
        "updateParagraphStyle": {
            "range": rng,
            "paragraphStyle": {},
            "fields": "indentStart,indentFirstLine",
        }
    }


# Space above and below a code block, and around a quote where it meets other content
# (#1098). Docs' NORMAL_TEXT has none, so without it a quote or code block touched the
# paragraphs around it and two code blocks in a row read as one.
_BLOCK_SPACING_PT = 8

# Space below a paragraph that the next paragraph follows (#1382): what Docs' own "Add
# space after paragraph" adds, so a blank line in the source reads as a break. It's
# explicit paragraph styling, which beats the doc's NORMAL_TEXT, so a doc with spacing of
# its own doesn't take it: see without_paragraph_gaps and apply_theme, which finds it by
# this value (a gap beside a table also by place, #1427). Keep it different from every
# other spacing the emitter writes.
PARAGRAPH_GAP_PT = 10


def _quoted(node: DocNode) -> bool:
    return not isinstance(node, Table) and node.blockquote_depth > 0


def _wrap_quoted_tables(nodes: list[DocNode]) -> list[DocNode]:
    """Return `nodes` with each quoted table replaced by its quote-bar wrapper (#1122,
    see _QUOTE_BAR_OFFSET_PT). The wrapper takes the table's quote and list placement;
    the table inside it has none of its own. A table with no row or column gets no
    insertTable, so it isn't wrapped either. Caller-owned nodes are never mutated."""
    return [
        _quote_bar_wrapper(node)
        if isinstance(node, Table)
        and node.blockquote_depth > 0
        and not node.quote_bar
        and _is_insertable_table(node)
        else node
        for node in nodes
    ]


def _quote_bar_wrapper(table: Table) -> Table:
    inner = replace(table, blockquote_depth=0, blockquote_path=(), list_depth=None, list_path=())
    return Table(
        rows=[Row(cells=[Cell(children=[inner])])],
        blockquote_depth=table.blockquote_depth,
        blockquote_path=table.blockquote_path,
        list_depth=table.list_depth,
        list_path=table.list_path,
        quote_bar=True,
    )


def _in_quote(node: DocNode) -> bool:
    """Whether `node` is inside a quote, for spacing: a quoted table too, whose wrapper
    draws the quote's bar beside it."""
    return node.blockquote_depth > 0 and (not isinstance(node, Table) or node.quote_bar)


def _has_named_spacing(node: DocNode) -> bool:
    """Whether the emitter gives `node` a named style with spacing of its own."""
    if isinstance(node, Heading):
        return True
    if isinstance(node, BulletItem):
        return node.heading_level is not None
    return isinstance(node, NamedBlock) and node.style_type != "NORMAL_TEXT"


def _has_visible_content(node: Paragraph | NamedBlock | BulletItem) -> bool:
    return any(isinstance(run, Image) or run.text.strip() for run in node.runs)


def _is_plain_paragraph(node: DocNode) -> bool:
    """Whether `node` is body text with something on its line: not code, a rule, a
    stand-in for a list item, or a whitespace-only spacer, which is a gap already."""
    if isinstance(node, NamedBlock):
        plain = node.style_type == "NORMAL_TEXT"
    elif isinstance(node, Paragraph):
        plain = not (node.rule or node.literal_item_level is not None)
        plain = plain and not _is_code_paragraph(node)
    else:
        return False
    return plain and _has_visible_content(node)


def _is_text_of_item_holding(first: DocNode, second: DocNode) -> bool:
    """Whether `first` is a list item's own text, or the stand-in for it (#1118), and
    `second` sits inside that item."""
    place = _list_place(second)
    if place is None:
        return False
    if isinstance(first, BulletItem):
        return (
            first.heading_level is None
            and _has_visible_content(first)
            and _list_place(first) == place
        )
    # A stand-in's list_path stops at its parent list: it's a block in the parent item.
    depth, path = place
    return (
        isinstance(first, Paragraph)
        and first.literal_item_level == depth
        and first.list_path == path[:-1]
    )


def _paragraph_gap_between(first: DocNode, second: DocNode) -> bool:
    """Whether a paragraph break between two adjacent nodes needs PARAGRAPH_GAP_PT
    (#1382): `second` is a plain paragraph in the same quote and at the same quote depth
    as `first`, which is a plain paragraph in the same list item, or that item's text.
    Or a list meets a paragraph outside it (#1389, _list_gap_between).

    Docs covers the gap with the quote bar only between paragraphs with the same border
    and indent. So a quoted paragraph gets no gap beside a nested quote's, or beside its
    item's text, whose indent differs: the bar broke there (PR #1388 QA round 1)."""
    if _list_gap_between(first, second):
        return True
    if (
        not _is_plain_paragraph(second)
        or first.blockquote_depth != second.blockquote_depth
        or first.blockquote_path != second.blockquote_path
    ):
        return False
    if _is_plain_paragraph(first):
        return _list_place(first) == _list_place(second)
    return first.blockquote_depth == 0 and _is_text_of_item_holding(first, second)


def _gap_after_table(prev: DocNode, node: DocNode) -> bool:
    """Whether `node` takes PARAGRAPH_GAP_PT above it because `prev` is a table
    (#1427): a table can't take spacing, and without it the paragraph or list item sat
    on the table's bottom border. Drive's import leaves an empty line there."""
    return _is_unquoted_table(prev) and _takes_table_gap(node)


def _gap_before_table(node: DocNode, following: DocNode) -> bool:
    """Whether `node` takes PARAGRAPH_GAP_PT below it because `following` is a table
    (#1427), the mirror of _gap_after_table."""
    return _is_unquoted_table(following) and _takes_table_gap(node)


def _is_unquoted_table(node: DocNode) -> bool:
    """An unquoted table that gets inserted: one with no row or column doesn't, so
    nothing sits on it. Beside a quoted table's wrapper the quote-edge spacing applies
    instead (_block_spacing), and inside one quote a gap would break the bar between
    the wrapper and the paragraph."""
    return isinstance(node, Table) and node.blockquote_depth == 0 and _is_insertable_table(node)


def _takes_table_gap(node: DocNode) -> bool:
    """An unquoted plain paragraph or list item (_is_list_item), the blocks Drive's
    import puts an empty line between and a table (PR #1434 QA round 1: a list item
    sat on the table too). A heading, rule, spacer or code block keeps its own
    spacing."""
    return node.blockquote_depth == 0 and (_is_plain_paragraph(node) or _is_list_item(node))


def _list_gap_between(first: DocNode, second: DocNode) -> bool:
    """Whether `first` and `second` are where a list meets a paragraph outside it
    (#1389): a plain paragraph followed by the first item of a list it isn't inside
    (_starts_list_outside), or a list's last item, or a plain paragraph inside
    that item, followed by a plain paragraph shallower than it. Drive's import leaves an
    empty line on both sides of a list, an intro line's included.

    Unquoted only: a quoted list item's indent differs from the paragraph beside it, so
    the quote bar wouldn't cover the gap (PR #1388 QA round 1). A list item that is a
    heading keeps its named style's spacing, and a table, code block or rule at the edge
    of a list keeps its own look. Under COLLAPSE_LISTS, Docs' default spacingMode, the
    gap still shows between a list item and a paragraph that isn't one (checked live)."""
    if first.blockquote_depth or second.blockquote_depth:
        return False
    if _is_plain_paragraph(first) and _is_list_item(second):
        return _starts_list_outside(second, _list_place(first))
    if not _is_plain_paragraph(second):
        return False
    if _is_list_item(first):
        return _deeper_than(_item_place(first), _list_place(second))
    return _is_plain_paragraph(first) and _deeper_than(_list_place(first), _list_place(second))


def _is_list_item(node: DocNode) -> bool:
    """A list item's own line, not a heading: a BulletItem or the stand-in for one
    (#1118)."""
    if isinstance(node, BulletItem):
        return node.heading_level is None
    return isinstance(node, Paragraph) and node.literal_item_level is not None


def _item_place(node: DocNode) -> tuple[int, tuple[int, ...]]:
    """The depth and enclosing list ids of a list item (_is_list_item), its own list's
    id last. A stand-in's list_path stops at its parent list, so its item's own path is
    literal_item_path."""
    if isinstance(node, BulletItem):
        return node.depth, node.list_path
    assert isinstance(node, Paragraph) and node.literal_item_level is not None
    return node.literal_item_level, node.literal_item_path


def _starts_list_outside(item: DocNode, place: tuple[int, tuple[int, ...]] | None) -> bool:
    """Whether list item `item` (_is_list_item) belongs to a list that a paragraph at
    `place` isn't inside: a sublist nested in the paragraph's item, or another list,
    at any depth (PR #1406 QA round 1). Not the next item of a list the paragraph sits
    in, which keeps the list's spacing. An item's path (_item_place) ends with its own
    list's id, a stand-in's included (PR #1406 QA round 2), so its list is one the
    paragraph sits in exactly when that path is a prefix of the paragraph's. An item
    with no ids falls back to depth (_deeper_than)."""
    if place is None:
        return True
    item_place = _item_place(item)
    if item_place[1] and place[1]:
        return place[1][: len(item_place[1])] != item_place[1]
    return _deeper_than(item_place, place)


def _deeper_than(
    inner: tuple[int, tuple[int, ...]] | None, outer: tuple[int, tuple[int, ...]] | None
) -> bool:
    """Whether the list place `inner` is nested in `outer` (None: outside every list),
    deeper than it. The ids decide when both sides have them, so a separate list at the
    same depth isn't read as nested."""
    if inner is None:
        return False
    if outer is None:
        return True
    (inner_depth, inner_path), (outer_depth, outer_path) = inner, outer
    if inner_depth <= outer_depth:
        return False
    return not inner_path or not outer_path or inner_path[: len(outer_path)] == outer_path


def _list_place(node: DocNode) -> tuple[int, tuple[int, ...]] | None:
    """The depth and list_path of the item `node` is, or sits in. None outside lists."""
    if isinstance(node, BulletItem):
        return (node.depth, node.list_path) if node.list_path else None
    depth = _list_content_depth(node)
    return None if depth is None else (depth, node.list_path)


def _separator_list_fields(first: DocNode, second: DocNode) -> dict:
    """list_depth and list_path of a quote separator between two nodes: the shallower
    of their items, when one sits in the other's list. Empty when they're in no list
    or different ones, which a separator doesn't have to keep together."""
    first_place, second_place = _list_place(first), _list_place(second)
    if first_place is None or second_place is None:
        return {}
    (depth, path), (_, deeper_path) = sorted(
        [first_place, second_place], key=lambda place: place[0]
    )
    if deeper_path[: len(path)] != path:
        return {}
    return {"list_depth": depth, "list_path": path}


def _with_quote_separators(nodes: list[DocNode]) -> tuple[list[DocNode], set[int]]:
    """Return `nodes` with an empty separator Paragraph between each two adjacent quoted
    nodes that belong to separate quotes, plus the separators' ids.

    Docs joins the left borders of adjacent paragraphs with the same border and indents
    into one bar, whatever their spacing, so two quotes in a row rendered as one (#1098).
    Only an unbordered (or differently indented) paragraph between them breaks the join,
    confirmed live; a slightly different border color or width doesn't. Two nodes are in
    one quote when one's blockquote_path is a prefix of the other's (see ast.py). The
    separator is unquoted even between two quotes nested in one outer quote: given the
    outer quote's border, its near-zero height left a stray dash of that bar (confirmed
    live), and the outer bar is already broken around the deeper-indented nested ones.
    _collapse_paragraph_requests shrinks it.

    A separator between two quotes inside one list belongs to its shallower item
    (#1094, #1118), so it doesn't end that list.

    A quoted table counts (#1122): its wrapper's bar met the next quote's just the same.
    Two tables in a row get none: the paragraph Docs keeps between them stays at full
    height, unbordered, and takes the bar only when they share a quote
    (_build_blank_para_before_table_collapses). A separator there pushed it out of that
    check, and both were collapsed, so the tables touched (PR #1359 round 2 probe).
    """
    result: list[DocNode] = []
    separators: set[int] = set()
    prev: DocNode | None = None
    for node in nodes:
        between_tables = isinstance(prev, Table) and isinstance(node, Table)
        if prev is not None and _in_quote(prev) and _in_quote(node) and not between_tables:
            a, b = prev.blockquote_path, node.blockquote_path
            if a[: len(b)] != b and b[: len(a)] != a:
                separator = Paragraph(runs=[], **_separator_list_fields(prev, node))
                result.append(separator)
                separators.add(id(separator))
        result.append(node)
        prev = node
    return result, separators


@dataclass(frozen=True)
class _Spacing:
    """A node's spaceAbove and spaceBelow (0: none), and which of the two fields is a
    gap beside a table (#1427), which a Doc's own spacing replaces only when it sets
    that same field (without_paragraph_gaps). `tight_fields` are set to 0 explicitly
    (_tight_between)."""

    above: int = 0
    below: int = 0
    table_gap_fields: frozenset[str] = frozenset()
    tight_fields: frozenset[str] = frozenset()


def _block_spacing(nodes: list[DocNode], separators: set[int]) -> dict[int, _Spacing]:
    """Map a node's index in `nodes` to the spacing it needs (#1098):
    a code block gets both, and a quoted node gets space on each side where its quote
    meets content outside it (an unquoted node, an unquoted table, or the edge). Nodes
    inside one quote get none between them, a quoted table included (#1122), so the
    quote stays one block, unless they're two paragraphs of that quote. A table itself
    gets no spacing.

    A paragraph break gets PARAGRAPH_GAP_PT below the first paragraph (#1382), so two
    paragraphs don't read as one with a line break (_paragraph_gap_between). A plain
    paragraph or list item beside a table takes it on the table's side, above or below
    (#1427, _gap_after_table, _gap_before_table).

    A separator gets space on one side only, below the quote before it: spaced on both,
    two quotes sat twice as far apart as a quote and a paragraph (PR #1199 QA round 1).
    A Heading or a TITLE/SUBTITLE NamedBlock gets no quote-edge space: an explicit
    value would replace its named style's own spacing (HEADING_1's 20pt above, say).

    A table can't take spacing, so where a quote starts or ends with a table, the
    unquoted node on the other side of that edge takes the gap instead (PR #1359 QA
    round 1)."""

    def quoted_table(i: int) -> bool:
        return 0 <= i < len(nodes) and isinstance(nodes[i], Table) and _in_quote(nodes[i])

    def outside_quote(i: int, *, count_separator: bool) -> bool:
        if i < 0 or i >= len(nodes):
            return True
        if id(nodes[i]) in separators:
            # After a table, the quote after the separator takes the gap: a table
            # can't take space below it (#1122).
            return count_separator or (i > 0 and isinstance(nodes[i - 1], Table))
        return not _in_quote(nodes[i])

    spacing: dict[int, _Spacing] = {}
    for i, node in enumerate(nodes):
        if isinstance(node, Table) or id(node) in separators:
            continue
        above = below = 0
        table_gap_fields: set[str] = set()
        if _is_code_paragraph(node):
            above = below = _BLOCK_SPACING_PT
        if _quoted(node) and not _has_named_spacing(node):
            if outside_quote(i - 1, count_separator=False):
                above = _BLOCK_SPACING_PT
            if outside_quote(i + 1, count_separator=True):
                below = _BLOCK_SPACING_PT
        elif not _in_quote(node) and not _has_named_spacing(node):
            if quoted_table(i - 1):
                above = _BLOCK_SPACING_PT
            if quoted_table(i + 1):
                below = _BLOCK_SPACING_PT
        if i > 0 and _gap_after_table(nodes[i - 1], node):
            above = PARAGRAPH_GAP_PT
            table_gap_fields.add("spaceAbove")
        if i + 1 < len(nodes) and _gap_before_table(node, nodes[i + 1]):
            below = PARAGRAPH_GAP_PT
            table_gap_fields.add("spaceBelow")
        elif i + 1 < len(nodes) and _paragraph_gap_between(node, nodes[i + 1]):
            below = PARAGRAPH_GAP_PT
        tight_fields: set[str] = set()
        if _is_list_item(node):
            if not above and i > 0 and _tight_between(nodes[i - 1], node):
                tight_fields.add("spaceAbove")
            if not below and i + 1 < len(nodes) and _tight_between(node, nodes[i + 1]):
                tight_fields.add("spaceBelow")
        if above or below or tight_fields:
            spacing[i] = _Spacing(
                above, below, frozenset(table_gap_fields), frozenset(tight_fields)
            )
    return spacing


def _tight_between(first: DocNode, second: DocNode) -> bool:
    """Whether two adjacent nodes are list items, at least one of them a checked item's
    stand-in (#1280). Docs leaves out the space between two real list items
    (COLLAPSE_LISTS), but a stand-in is a plain paragraph, so in a doc whose normal text
    has spacing it sat apart from the items around it (PR #1945 QA round 1). Not across
    a quote's edge, which has a gap of its own. Each side
    facing the other is set to 0 instead; style._tight_list_fields finds them again."""

    def is_checked(node: DocNode) -> bool:
        return (
            isinstance(node, (Paragraph, Heading))
            and node.literal_item_level is not None
            and isinstance(node.runs[0], Run)
            and node.runs[0].text.startswith(CHECKED_MARKER)
        )

    def is_item(node: DocNode) -> bool:
        return isinstance(node, BulletItem) or is_checked(node)

    same_quote = (first.blockquote_depth, first.blockquote_path) == (
        second.blockquote_depth,
        second.blockquote_path,
    )
    return (
        same_quote
        and is_item(first)
        and is_item(second)
        and (is_checked(first) or is_checked(second))
    )


def _spacing_requests(
    rng: dict, spacing: _Spacing, table_gaps: dict[int, str] | None = None
) -> list[dict]:
    """spaceAbove on the first paragraph of a node's range and spaceBelow on its last.
    A node whose text holds a "\\n" becomes several Docs paragraphs (#1093); spacing the
    whole range put a gap inside it (confirmed live). Each request that sets a gap
    beside a table is recorded in `table_gaps`, id(request) -> its field."""
    start, end = rng["startIndex"], rng["endIndex"]
    requests = []
    for style_field, magnitude, sub_range in (
        ("spaceAbove", spacing.above, {"startIndex": start, "endIndex": start + 1}),
        ("spaceBelow", spacing.below, {"startIndex": end - 1, "endIndex": end}),
    ):
        if magnitude or style_field in spacing.tight_fields:
            request = {
                "updateParagraphStyle": {
                    "range": sub_range,
                    "paragraphStyle": {style_field: {"magnitude": magnitude, "unit": "PT"}},
                    "fields": style_field,
                }
            }
            if table_gaps is not None and style_field in spacing.table_gap_fields:
                table_gaps[id(request)] = style_field
            requests.append(request)
    return requests


def without_paragraph_gaps(
    requests: list[dict], table_gaps: dict[int, str], own_fields: set[str]
) -> list[dict]:
    """`requests` without the paragraph gaps (#1382), for a doc whose NORMAL_TEXT has
    spacing of its own (`own_fields`: "spaceAbove", "spaceBelow"), which should stand.
    A gap beside a table (`table_gaps`, from ast_to_requests, #1427) goes only when the
    doc sets that same field: a table takes no spacing, so a doc spaced only below its
    paragraphs would leave the paragraph after a table on its border (PR #1434 QA
    round 1). The gaps are paragraph styling, so nothing else's position moves."""
    kept = []
    for request in requests:
        field = table_gaps.get(id(request))
        if field is not None:
            if field not in own_fields:
                kept.append(request)
        elif not _is_paragraph_gap(request):
            kept.append(request)
    return kept


def _is_paragraph_gap(request: dict) -> bool:
    """A paragraph break's gap: PARAGRAPH_GAP_PT of spaceBelow. _spacing_requests sends
    each field as its own request, so a gap request never carries other spacing. A gap
    beside a table is told apart by identity instead (without_paragraph_gaps)."""
    style = request.get("updateParagraphStyle", {}).get("paragraphStyle", {})
    return style.get("spaceBelow", {}).get("magnitude") == PARAGRAPH_GAP_PT


def _collapse_paragraph_requests(rng: dict, *, font_size: bool = True) -> list[dict]:
    """Shrink an empty paragraph to near-zero height: no spacing, 1% line spacing, and
    (with `font_size`) a 1pt font. Shared by the quote separators (#1098), the blank
    paragraph before a table, and, without the font, the empty paragraph after a doc's
    final table (#1100)."""
    paragraph_style = {
        "spaceAbove": {"magnitude": 0, "unit": "PT"},
        "spaceBelow": {"magnitude": 0, "unit": "PT"},
        "lineSpacing": 1,
    }
    requests = [
        {
            "updateParagraphStyle": {
                "range": rng,
                "paragraphStyle": paragraph_style,
                "fields": ",".join(paragraph_style),
            }
        }
    ]
    if font_size:
        requests.append(
            {
                "updateTextStyle": {
                    "range": rng,
                    "textStyle": {"fontSize": {"magnitude": 1, "unit": "PT"}},
                    "fields": "fontSize",
                }
            }
        )
    return requests


# A thematic break (#1096). The Docs API can't insert a horizontalRule element, so a
# rule is an empty paragraph with a bottom border, the quote bar's gray at 1pt. Docs
# joins adjacent paragraphs with the same borders into one box, drawing borderBottom
# only under the last, so two rules in a row drew one line; borderBetween draws the
# line between them (confirmed live). A 6pt line, single-spaced, with 6pt below,
# puts the line midway between the paragraphs around it and keeps two rules in a row
# apart. In a quote, though, a paragraph's spacing isn't covered by the quote bar when
# its neighbours' borders differ, so any space above or below the rule broke the bar
# into two quotes (PR #1326 QA round 1). A quoted rule gets none, and a 4pt line
# instead, which spaces it about evenly from the quoted text around it (checked live
# at 2, 3, 4 and 6pt).
_RULE_BORDER = {
    "color": _BORDER_GRAY,
    "width": {"magnitude": 1, "unit": "PT"},
    "padding": {"magnitude": 0, "unit": "PT"},
    "dashStyle": "SOLID",
}
_RULE_FONT_SIZE_PT = 6
_RULE_SPACE_BELOW_PT = 6
_QUOTED_RULE_FONT_SIZE_PT = 4


def _border_width(paragraph_style: dict, side: str) -> float:
    return (paragraph_style.get(side) or {}).get("width", {}).get("magnitude", 0)


def is_rule_style(paragraph_style: dict) -> bool:
    """Whether a live paragraph's style is a rule's, as _rule_requests writes it: a
    bottom border, the same between-border, and no top or right border. A quoted rule
    also has the quote's left border. Requiring the whole signature keeps an empty line
    inside a bordered box, which has every side, from reading as a rule (PR #1326 QA
    round 1)."""
    bottom = paragraph_style.get("borderBottom") or {}
    between = paragraph_style.get("borderBetween") or {}
    return (
        _border_width(paragraph_style, "borderBottom") > 0
        and _border_width(paragraph_style, "borderTop") == 0
        and _border_width(paragraph_style, "borderRight") == 0
        and between.get("width") == bottom.get("width")
        and between.get("color") == bottom.get("color")
    )


def _rule_requests(rng: dict, *, quoted: bool) -> list[dict]:
    """Draw a rule paragraph's line. Must come before any quote-edge spacing request
    for the same range, which replaces its spacing."""
    space_below = 0 if quoted else _RULE_SPACE_BELOW_PT
    font_size = _QUOTED_RULE_FONT_SIZE_PT if quoted else _RULE_FONT_SIZE_PT
    paragraph_style = {
        "borderBottom": _RULE_BORDER,
        "borderBetween": _RULE_BORDER,
        "lineSpacing": 100,
        "spaceAbove": {"magnitude": 0, "unit": "PT"},
        "spaceBelow": {"magnitude": space_below, "unit": "PT"},
    }
    return [
        {
            "updateParagraphStyle": {
                "range": rng,
                "paragraphStyle": paragraph_style,
                "fields": ",".join(paragraph_style),
            }
        },
        {
            "updateTextStyle": {
                "range": rng,
                "textStyle": {"fontSize": {"magnitude": font_size, "unit": "PT"}},
                "fields": "fontSize",
            }
        },
    ]


def _table_placeholder_requests(
    position: int,
    blockquote_depth: int,
    list_depth: int | None = None,
    *,
    quote_bar: bool = False,
) -> list[dict]:
    """Reset a table's placeholder paragraph (#1097) to plain before its insertTable,
    since the table takes its indent and every empty cell its text style. Plain means
    no bullet (a table between two list items sits inside their bullet range), every
    paragraph field at its default (`*`: the doc's surviving final paragraph mark can
    carry a heading's style into new content), and no text style. A table inside a
    quote keeps the quote's indent, with no border, which a table doesn't take, and a
    table inside a list item (`list_depth`, #1094) is indented to the item's text. A
    quoted table's wrapper (`quote_bar`, #1122) sits _QUOTE_BAR_OFFSET_PT left of that,
    so its bar lines up with the quote's.
    Bullets go first: deleteParagraphBullets adds indent, which the reset clears."""
    rng = {"startIndex": position, "endIndex": position + 1}
    paragraph_style: dict = {"namedStyleType": "NORMAL_TEXT"}
    first_line, start = _block_indents(blockquote_depth, content_level=list_depth)
    if quote_bar:
        first_line -= _QUOTE_BAR_OFFSET_PT
        start -= _QUOTE_BAR_OFFSET_PT
    if start > 0:
        paragraph_style["indentStart"] = {"magnitude": start, "unit": "PT"}
        paragraph_style["indentFirstLine"] = {"magnitude": first_line, "unit": "PT"}
    return [
        {"deleteParagraphBullets": {"range": rng}},
        {
            "updateParagraphStyle": {
                "range": rng,
                "paragraphStyle": paragraph_style,
                "fields": "*",
            }
        },
        {"updateTextStyle": {"range": rng, "textStyle": {}, "fields": "*"}},
    ]


def _image_insert_requests(
    image: Image, uri: str, position: int, *, in_list_item: bool = False
) -> list[dict]:
    """Build the requests that place an already-resolved image at `position`: its
    insertInlineImage, then its style requests (_image_style_requests), always both.
    in_list_item: the image is in a BulletItem's own text, so its style request may
    need a marker guard.

    Docs stores an image's link and style on its inlineObjectElement's own textStyle, so
    the style goes over the image's one-character range [position, position + 1). It
    must run right after this insert: the descending-position pass guarantees nothing
    before `position` has shifted yet at that point. An image never inherits a
    neighboring run's link on insert (confirmed live), but it does take the emphasis and
    position styles of the character before it (live, #1334): a superscript run before
    the image raised it. So the request always runs, setting the image's own span's
    style and clearing the rest. When the insert fails, the retry replaces it with the
    image's fallback text, which carries its own style requests, and drops these
    (drop_image_style_requests); otherwise its style would land on whatever character
    sits at `position`, one character of the text."""
    request: dict = {"insertInlineImage": {"uri": uri, "location": {"index": position}}}
    if image.width is not None or image.height is not None:
        object_size: dict = {}
        if image.width is not None:
            object_size["width"] = {"magnitude": image.width, "unit": "PT"}
        if image.height is not None:
            object_size["height"] = {"magnitude": image.height, "unit": "PT"}
        request["insertInlineImage"]["objectSize"] = object_size
    return [request, *_image_style_requests(image, position, position + 1, in_list_item)]


def _image_style_requests(image: Image, start: int, end: int, in_list_item: bool) -> list[dict]:
    """The requests giving [start, end), an image just inserted or its fallback text,
    the image's own character style and link and nothing it inherited from the
    character before it (#977, #1334, #1475): one updateTextStyle naming every field
    in _IMAGE_TEXT_STYLE_FIELDS, so whatever the image's span doesn't set is cleared.

    In a list item that request can cover the paragraph's whole text (`- **![a](b)**`),
    and then it restyles the bullet marker too (confirmed live; #1383). So when it
    sets anything, a throwaway character holds the paragraph open past the range while
    it's styled, as _item_run_style_requests does for a run. A request that only
    clears needs none, since the marker is plain already (_marker_guarded).

    A linked image's request leaves `underline` out of its fields unless its own span
    underlines it: Docs gives text a link sets its link color and underline, as it
    does an ordinary text link, but clearing `underline` in the same request took the
    underline away, so linked fallback text showed the color alone (#1504)."""
    text_style, _ = _character_text_style(image)
    fields = _IMAGE_TEXT_STYLE_FIELDS
    if "link" in text_style and "underline" not in text_style:
        fields = _LINKED_IMAGE_TEXT_STYLE_FIELDS
    style = {
        "updateTextStyle": {
            "range": {"startIndex": start, "endIndex": end},
            "textStyle": text_style,
            "fields": fields,
        }
    }
    if not (in_list_item and text_style):
        return [style]
    return _marker_guarded([style], end)


def _marker_guarded(style: list[dict], end: int) -> list[dict]:
    """`style`, requests styling a list paragraph's text up to `end`, wrapped so they
    don't restyle its marker: an updateTextStyle covering all of a list paragraph's
    text restyles the marker too (confirmed live, #1383), so a throwaway character
    holds the paragraph open past `end` while they run, and goes after. It goes in and
    out at `end`, so it moves no position before it. Used for a BulletItem's run
    (_item_run_style_requests) and for an image or its fallback text in one
    (_image_style_requests)."""
    return [
        {"insertText": {"location": {"index": end}, "text": _MARKER_GUARD}},
        *style,
        {"deleteContentRange": {"range": {"startIndex": end, "endIndex": end + 1}}},
    ]


def drop_image_style_requests(requests: list[dict], index: int, styles: list[dict]) -> int:
    """Remove `styles`, the style requests of the image insert at `requests[index]`
    (_image_style_requests), before that insert is replaced by fallback text or
    dropped, and return the insert's index afterwards. _image_insert_requests puts
    them right after their insert, and no split separates them (a split cuts before an
    image insert, never inside its requests), so they're looked up there and the
    index is unchanged. The identity scan is only a backstop, and returns the index
    the insert moved to, so a caller never replaces the wrong request."""
    following = requests[index + 1 : index + 1 + len(styles)]
    if len(following) == len(styles) and all(
        a is b for a, b in zip(following, styles, strict=True)
    ):
        del requests[index + 1 : index + 1 + len(styles)]
        return index
    insert = requests[index]
    ids = {id(r) for r in styles}
    requests[:] = [r for r in requests if id(r) not in ids]
    return next(i for i, r in enumerate(requests) if r is insert)


def image_fallback_text(image: Image) -> str:
    """The text written in place of an image Docs can't embed (#1099): its alt text,
    whitespace collapsed, or the last segment of its source when the alt is empty,
    since an empty line would leave no trace of the image or its link. Only that
    segment, never a whole local path, so a server path doesn't land in the doc. A
    drive: ID or a data: URI's bytes name nothing a reader would recognize, so
    those fall back to "image" (#1232 QA round 1)."""
    alt = " ".join((image.alt or "").split())
    if alt:
        return alt
    src = image.src
    kind = image_source_kind(src)
    if kind == IMAGE_SOURCE_URL:
        name = unquote(urlsplit(src).path.rstrip("/").rsplit("/", 1)[-1])
    elif kind == IMAGE_SOURCE_LOCAL:
        name = PurePath(src).name
    else:
        name = ""
    return " ".join(name.split()) or "image"


# The character styles an inserted image or its fallback text would otherwise take
# from the character before it (#1334). Every image style request names all of them:
# it sets the ones the image's own span gives it (Image's style fields, #1475) and
# clears the rest, so a style reaches the image only from its own span, never from a
# neighbor. The link is the image's own (#977). weightedFontFamily is here because the
# one font a run sets on the write side is a code span's Courier New, which fallback
# text written after a code span took (#1475); cleared, it's the paragraph's own font.
# fontSize and foregroundColor aren't: no run sets them on the write side, so they
# stay the paragraph's, and fallback text reads like the text around it (#1099).
_IMAGE_TEXT_STYLE_FIELDS = (
    "bold,italic,underline,strikethrough,baselineOffset,smallCaps,backgroundColor,"
    "weightedFontFamily,link"
)
# The same, less underline, for an image with a link whose own span doesn't underline
# it: Docs underlines text a link sets, and naming underline cleared that (#1504).
_LINKED_IMAGE_TEXT_STYLE_FIELDS = ",".join(
    f for f in _IMAGE_TEXT_STYLE_FIELDS.split(",") if f != "underline"
)


def image_fallback_requests(
    image: Image, position: int, text: str | None = None, *, in_list_item: bool = False
) -> list[dict]:
    """Write `image`'s fallback text (`text`, else image_fallback_text) at
    `position`, where its insertInlineImage would have gone, for an image that
    didn't resolve or that Docs couldn't fetch (#1099): an SVG badge, an unreachable
    URL, a missing local file.

    The text takes the character before it's styles on insert, so its style requests
    set exactly what the image would have had (_image_style_requests): the style of
    the image's own span and its link, every other character style cleared (#1334,
    #1475), behind a marker guard in a list item (`in_list_item`). Size and color
    still come from the paragraph, so it reads like the text around it (#1099). Like
    the image's own requests, these go in the descending-position pass, where they
    move nothing still to come."""
    if text is None:
        text = image_fallback_text(image)
    return [
        {"insertText": {"location": {"index": position}, "text": text}},
        *_image_style_requests(image, position, position + utf16_len(text), in_list_item),
    ]


# Holds a list paragraph open past a run while it's styled, then goes (#1383).
_MARKER_GUARD = "\u200b"


def _item_paragraph_spans(seg: _SegmentMeta) -> list[tuple[int, int]]:
    """Each paragraph of a BulletItem's text as (start, end) offsets from
    `seg.doc_start`, its newline excluded. Every one has a marker: an item's text
    holding a "\n" is several paragraphs in the same list (PR #1399 QA round 1). The
    first starts past the depth-tabs and includes the checkbox glyph."""
    text = "".join(run.text for run in seg.runs if isinstance(run, Run))
    spans: list[tuple[int, int]] = []
    start = seg.own_tabs
    position = seg.skip_len
    for line in text.split("\n"):
        position += utf16_len(line)
        spans.append((start, position))
        position += 1
        start = position
    return spans


def _item_run_style_requests(
    run: Run, seg: _SegmentMeta, offset: int, length: int, paragraphs: list[tuple[int, int]]
) -> list[dict]:
    """The style requests for a BulletItem's run `length` long at `offset` in `seg`, for
    after the bullet pass, so every position is past the item's consumed tabs (#1383).
    `paragraphs` is _item_paragraph_spans(seg).

    A marker takes its look from two moments, both confirmed live. createParagraphBullets
    gives it every style the paragraph's whole text shares, which is why this waits for
    that call. After it, an updateTextStyle whose range covers all of the paragraph's text
    restyles the marker too, whether or not the range reaches the newline. So the run is
    styled one paragraph at a time, newlines left out, and a piece that is a paragraph's
    whole text is styled while a throwaway character holds the paragraph open past it.
    Runs that only add up to a whole paragraph need nothing: no one request covers it.
    The first paragraph is never covered when it opens with a checkbox glyph, which
    isn't a run. A heading item's marker still follows its named style."""
    requests: list[dict] = []
    run_start, run_end = offset, offset + length
    for para_start, para_end in paragraphs:
        start, end = max(run_start, para_start), min(run_end, para_end)
        if start >= end:
            continue
        doc_start = _after_bullet_pass(seg.doc_start + start, seg.tabs_through)
        doc_end = doc_start + end - start
        style = _run_style_requests(run, doc_start, doc_end)
        if not style:
            return []
        if (start, end) == (para_start, para_end):
            requests.extend(_marker_guarded(style, doc_end))
        else:
            requests.extend(style)
    return requests


def _run_style_requests(run: Run, start: int, end: int) -> list[dict]:
    """Return updateTextStyle requests for all non-None style fields on a Run."""
    text_style, fields = _character_text_style(run)
    if not fields:
        return []

    return [
        {
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "textStyle": text_style,
                "fields": ",".join(fields),
            }
        }
    ]


def weighted_font_family(family: str, weight: int | None = None) -> dict:
    """A Docs `weightedFontFamily` value, the one builder for every request that sets a
    font (#1038). The family is sent without surrounding whitespace, which would make
    Docs fall back to Arial. An unset weight is 400, so a caller that keeps a run's own
    weight passes it."""
    value: dict = {"fontFamily": family.strip()}
    if weight is not None:
        value["weight"] = weight
    return value


def _character_text_style(source: Run | Image) -> tuple[dict, list[str]]:
    """The textStyle a Run's or an Image's own non-None style fields set, and the
    names of the fields it sets. An Image has no size or color of its own, since a
    run on the write side never sets them either (_IMAGE_TEXT_STYLE_FIELDS)."""
    text_style: dict = {}
    fields: list[str] = []

    for key in ("bold", "italic", "underline", "strikethrough"):
        val = getattr(source, key)
        if val is not None:
            text_style[key] = val
            fields.append(key)

    link_url = storable_link_url(source.link_url)
    if link_url is not None:
        text_style["link"] = {"url": link_url}
        fields.append("link")

    if source.font_family is not None:
        text_style["weightedFontFamily"] = weighted_font_family(source.font_family)
        fields.append("weightedFontFamily")
        # A font request writes bold: false over bold the text takes from its
        # named style (a code span in a bold heading), unless bold is named with it
        # (checked live, #1300). Named with no value, the run keeps inheriting. Its
        # weight is 400 even under a Light named style: there's no document to read
        # one from (PR #1681 QA round 1).
        if "bold" not in fields:
            fields.append("bold")

    if isinstance(source, Run) and source.font_size is not None:
        text_style["fontSize"] = {"magnitude": source.font_size, "unit": "PT"}
        fields.append("fontSize")

    if isinstance(source, Run) and source.foreground_color is not None:
        c = source.foreground_color
        text_style["foregroundColor"] = {
            "color": {"rgbColor": {"red": c.red, "green": c.green, "blue": c.blue}}
        }
        fields.append("foregroundColor")

    if source.background_color is not None:
        c = source.background_color
        text_style["backgroundColor"] = {
            "color": {"rgbColor": {"red": c.red, "green": c.green, "blue": c.blue}}
        }
        fields.append("backgroundColor")

    if source.baseline_offset is not None:
        text_style["baselineOffset"] = source.baseline_offset
        fields.append("baselineOffset")

    if source.small_caps is not None:
        text_style["smallCaps"] = source.small_caps
        fields.append("smallCaps")

    return text_style, fields


async def fill_tables(docs_service, doc_id: str, tables: list[Table], images: CellImages) -> None:
    """Fill table cells and apply inline styles using live cell indices.

    Phases:
      1. Re-fetch → get cell positions; collapse the blank paragraph before each table
         and, when the doc ends in a table, the empty paragraph after it (#1100)
      2. If any colspan/rowspan > 1: emit mergeTableCells, re-fetch
      3. Fill plain cells (no nested table) — insertText + updateTextStyle, high→low
      4. Fill cells with a nested table, segment by segment (see
         _fill_nested_cell_content) — text and tables in true source order,
         recursing into any depth of further nesting. Each nested table's own
         merges are handled by _fill_table_fully, mirroring phase 2 above (#109).
      5. If any table has a non-None col_width: re-fetch, then emit
         updateTableColumnProperties (skipping columns past the table's width)
      6. If any cell has Phase 3 style fields: emit updateTableCellStyle
      7. If any cell, at any depth, has an alignment: emit updateParagraphStyle over
         its paragraphs (#1095), in the same batch as step 6
      8. If any table is a quoted table's wrapper (Table.quote_bar, #1122): draw its
         bar and collapse its cell's empty paragraphs, in the same batch as step 6.
         Steps 5 and 6 apply a wrapped table's widths and cell styles to the table
         inside the wrapper.

    Phases 5 to 8 must use a doc fetched after phases 3 and 4: the fill shifts the
    startIndex of every table after the first, and a stale one is a 400 (#1053).
    They share one post-fill fetch, since none of them moves an index.

    images: the resolved images to embed in cells, at any nesting depth, and how each
    fill batch is sent (#1073).

    Nested table limitations: no col_widths inside nested tables, except a quoted
    table inside its quote-bar wrapper (#1122), whose widths step 5 applies. colspan/
    rowspan (#109) and text sharing a cell with one or more nested tables
    (#108, #275) are both fully supported, at any nesting depth — each run of
    text, merge, and nested table renders in the same order and shape it had
    in the source.
    """
    if not tables:
        return
    with _table_grid_scope():
        await _fill_tables(docs_service, doc_id, tables, images)


async def _fill_tables(docs_service, doc_id: str, tables: list[Table], images: CellImages) -> None:
    """fill_tables' body, inside its _table_grid_scope."""
    has_nested = any(
        any(isinstance(child, Table) for child in cell.children)
        for table in tables
        for row in table.rows
        for cell in row.cells
    )

    # Step 1: fetch doc; collapse blank paragraphs stranded immediately before tables (an
    # artifact of phase-1 insertText displacing the doc's initial empty paragraph).  The
    # Docs API rejects deleteContentRange on these paragraphs because a paragraph before a
    # table is structurally required, so we shrink them to zero visual height instead.
    live_doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id).execute,
        docs_service,
    )
    # The empty paragraph after a final table is collapsed in the same batch (#1100). Both
    # builders compute their ranges from this one fetch, which holds only because no
    # request in the batch inserts or deletes anything: an index-shifting request added
    # here would leave every range after it stale.
    blank_collapses = _build_blank_para_before_table_collapses(
        live_doc, tables
    ) + _build_trailing_para_after_table_collapse(live_doc)
    if blank_collapses:
        await execute_in_thread(
            docs_service.documents()
            .batchUpdate(documentId=doc_id, body={"requests": blank_collapses})
            .execute,
            docs_service,
        )
        live_doc = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id).execute,
            docs_service,
        )
    doc_tables = _top_level_tables(live_doc)

    # Step 2: outer merges
    doc_tables = await _apply_merges(docs_service, doc_id, doc_tables, tables, _top_level_tables)

    # Step 3: fill plain cells (no nested table) in one bulk batch
    fill_requests = _build_fill_requests(doc_tables, tables, images)
    if fill_requests:
        await images.execute(fill_requests)

    # Step 4: fill cells that contain a nested table, preserving true content order
    # at any nesting depth
    if has_nested:
        await _fill_nested_cell_content(docs_service, doc_id, tables, images)

    # Steps 5 and 6 need each table's startIndex as it is after the fill. Steps 3 and 4
    # inserted text into every earlier table's cells, so step 1's startIndex for any
    # table after the first is stale (#1053). Fetch once, after the fill, and share the
    # snapshot: updateTableColumnProperties moves no indices.
    post_fill_doc: dict | None = None

    async def fetch_post_fill_doc() -> dict:
        return await execute_in_thread(
            docs_service.documents().get(documentId=doc_id).execute,
            docs_service,
        )

    # Step 5: column widths
    if any(w is not None for t in _quote_bars_unwrapped(tables) for w in t.col_widths):
        post_fill_doc = await fetch_post_fill_doc()
        width_requests = _build_width_requests(post_fill_doc, tables)
        if width_requests:
            await execute_in_thread(
                docs_service.documents()
                .batchUpdate(documentId=doc_id, body={"requests": width_requests})
                .execute,
                docs_service,
            )

    # Step 6: Phase 3 cell styling (background, padding, borders)
    has_cell_styles = any(
        cell.background_color is not None
        or cell.padding_top is not None
        or cell.padding_right is not None
        or cell.padding_bottom is not None
        or cell.padding_left is not None
        or cell.border_color is not None
        or cell.border_width is not None
        or cell.border_dash_style is not None
        for table in _quote_bars_unwrapped(tables)
        for row in table.rows
        for cell in row.cells
    )
    # Step 7: horizontal cell alignment (#1095). It goes in step 6's batch, built from the
    # same post-fill snapshot: neither step moves an index.
    has_alignment = _has_cell_alignment(tables)
    # Step 8: each quoted table's wrapper (#1122), in the same batch: its bar, and its
    # cell's empty paragraphs collapsed. Neither moves an index.
    has_quote_bars = any(table.quote_bar for table in tables)
    if has_cell_styles or has_alignment or has_quote_bars:
        if post_fill_doc is None:
            post_fill_doc = await fetch_post_fill_doc()
        doc_tables = _top_level_tables(post_fill_doc)
        style_requests: list[dict] = []
        if has_cell_styles:
            style_requests.extend(_build_cell_style_requests(doc_tables, tables))
        if has_alignment:
            style_requests.extend(_build_cell_alignment_requests(doc_tables, tables))
        if has_quote_bars:
            style_requests.extend(_build_quote_bar_requests(doc_tables, tables))
        if style_requests:
            await execute_in_thread(
                docs_service.documents()
                .batchUpdate(documentId=doc_id, body={"requests": style_requests})
                .execute,
                docs_service,
            )


def _top_level_tables(live_doc: dict) -> list[dict]:
    return [
        elem["table"] for elem in live_doc.get("body", {}).get("content", []) if "table" in elem
    ]


def _quote_bars_unwrapped(tables: list[Table]) -> list[Table]:
    """`tables` with each quote-bar wrapper (#1122) replaced by the table it holds."""
    return [_quote_bar_inner(table) if table.quote_bar else table for table in tables]


def _quote_bar_inner(wrapper: Table) -> Table:
    inner = wrapper.rows[0].cells[0].children[0]
    assert isinstance(inner, Table)
    return inner


def _quote_bar_inner_elem(doc_wrapper: dict) -> dict | None:
    """The live content element of the table inside a quote-bar wrapper (#1122), or
    None when the wrapper's cell doesn't hold exactly one table (the fill skipped it)."""
    rows = doc_wrapper.get("tableRows", [])
    cells = rows[0].get("tableCells", []) if rows else []
    content = cells[0].get("content", []) if cells else []
    nested = [elem for elem in content if "table" in elem]
    return nested[0] if len(nested) == 1 else None


def _quote_bar_cell_style(table_start: int) -> dict:
    """updateTableCellStyle giving a wrapper's one cell the quote bar as its left
    border, no other border, and the left padding that puts the table it holds at the
    quote's indent (see _QUOTE_BAR_OFFSET_PT)."""
    hidden = {"color": _BORDER_GRAY, "width": {"magnitude": 0, "unit": "PT"}, "dashStyle": "SOLID"}
    style = {
        "borderLeft": {
            "color": _BORDER_GRAY,
            "width": {"magnitude": _QUOTE_BAR_WIDTH_PT, "unit": "PT"},
            "dashStyle": "SOLID",
        },
        "borderTop": hidden,
        "borderRight": hidden,
        "borderBottom": hidden,
        "paddingLeft": {"magnitude": _QUOTE_BAR_OFFSET_PT, "unit": "PT"},
        "paddingTop": {"magnitude": 0, "unit": "PT"},
        "paddingRight": {"magnitude": 0, "unit": "PT"},
        "paddingBottom": {"magnitude": 0, "unit": "PT"},
    }
    return {
        "updateTableCellStyle": {
            "tableStartLocation": {"index": table_start},
            "tableCellStyle": style,
            "fields": ",".join(style),
        }
    }


def _build_quote_bar_requests(doc_tables: list[dict], ast_tables: list[Table]) -> list[dict]:
    """Style each quoted table's wrapper (#1122) from a doc fetched after the fill: its
    cell's bar and padding, and the empty paragraphs Docs keeps around the table in the
    cell (one before it from the insertTable, the cell's own after it), collapsed so the
    bar hugs the table. The first one records the quote's indent, the one place a table's
    quote depth survives in the doc: doc_to_ast.py reads it back. It's empty and
    collapsed, so the indent shows nowhere. None of this moves an index."""
    requests: list[dict] = []
    for doc_table, ast_table in zip(doc_tables, ast_tables, strict=True):
        if not ast_table.quote_bar:
            continue
        table_start = _table_start_index(doc_table)
        if table_start is None:
            continue
        requests.append(_quote_bar_cell_style(table_start))
        cells = doc_table.get("tableRows", [{}])[0].get("tableCells", [])
        paragraphs = [
            elem
            for elem in (cells[0].get("content", []) if cells else [])
            if "paragraph" in elem and "startIndex" in elem and "endIndex" in elem
        ]
        _first_line, indent = _block_indents(
            ast_table.blockquote_depth, content_level=ast_table.list_depth
        )
        for i, elem in enumerate(paragraphs):
            rng = {"startIndex": elem["startIndex"], "endIndex": elem["endIndex"]}
            if i == 0:
                requests.append(_indent_style_request(rng, (indent, indent), border=False))
            requests.extend(_collapse_paragraph_requests(rng))
    return requests


def _ast_cell_to_doc_cell(doc_table: dict, ast_table: Table, r: int, ast_col: int) -> dict | None:
    """Return the physical doc cell for logical (row=r, ast column=ast_col)."""
    doc_rows = doc_table.get("tableRows", [])
    if r >= len(doc_rows):
        return None
    doc_cells = sorted(doc_rows[r].get("tableCells", []), key=lambda c: c.get("startIndex", 0))
    mapping = _table_grid(ast_table).mappings[r]
    for doc_cell, ast_cell_idx in zip(doc_cells, mapping, strict=True):
        if ast_cell_idx == ast_col:
            return doc_cell
    return None


def _is_insertable_table(child: Run | Image | Table) -> bool:
    """A Table child only actually gets an insertTable shell (and thus a
    paragraph/table/paragraph split in the live doc) if it has at least one row
    and one column — see the `num_rows > 0 and num_cols > 0` guard where
    insertTable requests are built. A degenerate table (e.g. a row with no
    cells — reachable, pre-clamp-fix, via colspan="0"/rowspan="0" HTML) must
    NOT be counted as "already inserted" by cursor/paragraph-counting logic,
    or every later segment in the same cell resolves to the wrong paragraph.
    """
    if not isinstance(child, Table):
        return False
    num_rows = len(child.rows)
    num_cols = max((sum(c.colspan for c in row.cells) for row in child.rows), default=0)
    return num_rows > 0 and num_cols > 0


def _cell_para_start_for_cursor(doc_cell: dict, ast_cell: Cell, cursor: int) -> int | None:
    """Return the startIndex of the paragraph a cell's next unfilled segment belongs in.

    That's the cell's first paragraph when no nested table precedes `cursor`, else
    the paragraph right after the Nth nested table in the cell's `content`, where
    N = how many *insertable* Table children precede `cursor` (see
    _is_insertable_table). Found by the table elements, never by counting
    paragraphs: text holding a "\\n" (a cell's <pre>) is several paragraphs, so the
    Nth paragraph can sit before the Nth table (PR #1664 QA round 1).

    This is the paragraph's own startIndex — callers inserting a Table (not text)
    must add _text_offset_since_last_table() on top, since earlier text in the same
    paragraph (inserted in a prior round), and every paragraph that text split off,
    isn't reflected in the paragraph's unchanged startIndex. Indices run on across
    those paragraphs, so the offset still lands past the text.
    """
    tables_before = sum(1 for child in ast_cell.children[:cursor] if _is_insertable_table(child))
    content = doc_cell.get("content", [])
    if tables_before == 0:
        start = next((i for i, elem in enumerate(content) if "paragraph" in elem), None)
    else:
        table_positions = [i for i, elem in enumerate(content) if "table" in elem]
        if tables_before > len(table_positions):
            return None
        after = table_positions[tables_before - 1] + 1
        start = after if after < len(content) and "paragraph" in content[after] else None
    if start is None:
        return None
    return content[start].get("startIndex")


def _text_offset_since_last_table(
    children: list[Run | Image | Table], cursor: int, images: CellImages | None = None
) -> int:
    """Sum of Run text lengths, plus each Image's length in the doc, between the nearest
    preceding *insertable* Table (exclusive) and cursor — a degenerate table is
    transparent here since it was never actually inserted (see _is_insertable_table).
    An Image counts what `images` says it took (CellImages.doc_length): one index when
    embedded (#1073), its fallback text's length when written as text (#1099). Without
    `images`, an Image counts nothing.

    A Table's insertion point is its paragraph's startIndex *plus* this offset,
    since any leading text already inserted into that same paragraph (in an
    earlier round) shifts where the table must land but doesn't change the
    paragraph's own startIndex.
    """
    offset = 0
    for i in range(cursor - 1, -1, -1):
        child = children[i]
        if _is_insertable_table(child):
            break
        if isinstance(child, Run):
            offset += utf16_len(child.text)
        elif isinstance(child, Image) and images is not None:
            offset += images.doc_length(child)
    return offset


def _find_nth_table_in_cell(
    doc_table: dict, ast_table: Table, r: int, c: int, occurrence: int
) -> dict | None:
    """Return the `occurrence`-th (0-indexed) nested table element inside cell (r, c)."""
    doc_cell = _ast_cell_to_doc_cell(doc_table, ast_table, r, c)
    if doc_cell is None:
        return None
    nested_tables = [elem["table"] for elem in doc_cell.get("content", []) if "table" in elem]
    if occurrence >= len(nested_tables):
        return None
    return nested_tables[occurrence]


def _run_group_fill_requests(
    children: Sequence[Run | Image | Table], para_start: int, images: CellImages
) -> list[dict]:
    """Build insertText + updateTextStyle requests for a contiguous run of text, then
    an insertInlineImage for each of its resolved images (#1073), or its fallback text
    for one that didn't resolve (#1099). `children` holds no Table: a caller passes a
    cell's children only up to its next nested table.

    The images go last, latest position first, like ast_to_requests's positional
    pass: the text and its styles are placed as if no image were there, and each
    image lands at the offset of the text before it without shifting any image
    already placed. Two images with no text between them share an offset, so the
    later one goes in first and the earlier one then lands ahead of it. Fallback text
    lands the same way, since it too goes in at its offset, latest first."""
    runs = [child for child in children if isinstance(child, Run)]
    text = "".join(run.text for run in runs)
    requests: list[dict] = []
    if text:
        requests.extend(_text_fill_requests(runs, text, para_start))
    placed: list[tuple[int, Image]] = []
    offset = 0
    for child in children:
        if isinstance(child, Run):
            offset += utf16_len(child.text)
        elif isinstance(child, Image):
            placed.append((offset, child))
    for offset, image in reversed(placed):
        requests.extend(images.insert_requests(image, para_start + offset))
    return requests


def _nested_table_style_reset(table_start: int, rows: int, columns: int) -> dict:
    """The updateTextStyle clearing every character style from a nested table just
    inserted at `table_start` and from the paragraph after it (#1321). It goes right
    after that table's insertTable, in the same batch, before anything else moves it.

    insertTable gives every empty cell the text style at the insertion point, and the
    paragraph after the table keeps the mark of the one it split, which Docs styles
    like that paragraph's text: so after a bold run, every cell of the nested table
    and the text after it in the cell came out bold, though the AST has them plain
    (all confirmed live). A top-level table avoids this with a plain placeholder
    paragraph (_table_placeholder_requests); in a cell, the text before the table is
    what it lands after. The range starts past the newline insertTable puts in front
    of the table, which is now the mark of the text before it and keeps that text's
    style, and ends past the next paragraph's mark. One range spanning a table is
    accepted and clears every cell inside it (confirmed live)."""
    end = table_start + _inserted_table_length(rows, columns) + 1
    return {
        "updateTextStyle": {
            "range": {"startIndex": table_start + 1, "endIndex": end},
            "textStyle": {},
            "fields": "*",
        }
    }


def _text_fill_requests(runs: list[Run], text: str, para_start: int) -> list[dict]:
    """insertText for a cell's text, then each run's own style. Inserted text takes
    the style of the text at the insertion point: a heading's fontSize (#189), or the
    style of the text before a nested table, which reaches the table's cells and the
    paragraph after it (#1321). So the text is cleared of every character style first
    (`*`), and each run sets only its own."""
    requests: list[dict] = [
        {"insertText": {"location": {"index": para_start}, "text": text}},
        {
            "updateTextStyle": {
                "range": {"startIndex": para_start, "endIndex": para_start + utf16_len(text)},
                "textStyle": {},
                "fields": "*",
            }
        },
    ]
    offset = 0
    for run in runs:
        run_len = utf16_len(run.text)
        if run_len > 0:
            requests.extend(
                _run_style_requests(run, para_start + offset, para_start + offset + run_len)
            )
        offset += run_len
    return requests


async def _fill_nested_cell_content(
    docs_service, doc_id: str, tables: list[Table], images: CellImages
) -> None:
    """Fill every cell that contains a nested table, preserving true content order.

    Cells with no nested table are handled in bulk by _build_fill_requests instead
    (faster, one batch for the whole document). This function only processes cells
    whose `children` include at least one Table, recursing into any depth of
    further nesting (#108, #275): each round emits one contiguous segment — a
    run of text or one nested table's shell — per still-pending cell, sorted
    high→low within the round, then re-fetches before the next round.
    """
    await _fill_children_recursive(
        docs_service, doc_id, lambda live_doc: _top_level_tables(live_doc), tables, images
    )


async def _fill_children_recursive(
    docs_service,
    doc_id: str,
    resolve,
    ast_tables: list[Table],
    images: CellImages,
    _doc_tables: list[dict] | None = None,
) -> None:
    """resolve(live_doc) -> doc_table dicts positionally matching ast_tables.

    _doc_tables: already-fetched, still-valid doc_tables to seed the first
    round with — pass this when the caller knows nothing has changed in the
    live doc since it last fetched, to avoid a redundant re-fetch.
    """
    pending: dict[tuple[int, int, int], int] = {}
    for t, table in enumerate(ast_tables):
        for r, row in enumerate(table.rows):
            for c, cell in enumerate(row.cells):
                if any(isinstance(child, Table) for child in cell.children):
                    pending[(t, r, c)] = 0
    if not pending:
        return

    if _doc_tables is not None:
        doc_tables = _doc_tables
    else:
        live_doc = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id).execute,
            docs_service,
        )
        doc_tables = resolve(live_doc)

    while pending:
        round_requests: list[tuple[int, list[dict]]] = []
        table_inserts: list[tuple[int, int, int, int, Table]] = []  # (t, r, c, occurrence, table)
        done = []

        for (t, r, c), cursor in pending.items():
            doc_table = doc_tables[t] if t < len(doc_tables) else None
            ast_table = ast_tables[t]
            ast_cell = ast_table.rows[r].cells[c]
            children = ast_cell.children
            if doc_table is None or cursor >= len(children):
                done.append((t, r, c))
                continue
            doc_cell = _ast_cell_to_doc_cell(doc_table, ast_table, r, c)
            if doc_cell is None:
                done.append((t, r, c))
                continue
            para_start = _cell_para_start_for_cursor(doc_cell, ast_cell, cursor)
            if para_start is None:
                done.append((t, r, c))
                continue

            child = children[cursor]
            if isinstance(child, Table):
                num_rows = len(child.rows)
                num_cols = max(
                    (sum(cc.colspan for cc in row.cells) for row in child.rows), default=0
                )
                occurrence = sum(1 for ch in children[:cursor] if _is_insertable_table(ch))
                # Any text already inserted earlier this round-chain, in the same
                # paragraph, shifts the table's landing spot past that text.
                table_start = para_start + _text_offset_since_last_table(children, cursor, images)
                if num_rows > 0 and num_cols > 0:
                    round_requests.append(
                        (
                            table_start,
                            [
                                {
                                    "insertTable": {
                                        "rows": num_rows,
                                        "columns": num_cols,
                                        "location": {"index": table_start},
                                    }
                                },
                                _nested_table_style_reset(table_start, num_rows, num_cols),
                            ],
                        )
                    )
                    table_inserts.append((t, r, c, occurrence, child))
                new_cursor = cursor + 1
            else:
                # Consume every non-Table child (text and images, #1073) up to the
                # next Table. Stopping only at a Table guarantees j > cursor, so the
                # cell can't stay pending forever (#509).
                j = cursor
                group: list[Run | Image] = []
                while j < len(children):
                    next_child = children[j]
                    if isinstance(next_child, Table):
                        break
                    group.append(next_child)
                    j += 1
                reqs = _run_group_fill_requests(group, para_start, images)
                if reqs:
                    round_requests.append((para_start, reqs))
                new_cursor = j

            pending[(t, r, c)] = new_cursor
            if new_cursor >= len(children):
                done.append((t, r, c))

        for key in done:
            del pending[key]

        if round_requests:
            round_requests.sort(key=lambda x: x[0], reverse=True)
            batch = [req for _, reqs in round_requests for req in reqs]
            await images.execute(batch)
        # No `break` here even when a round emits no requests (e.g. a degenerate
        # zero-column table skipped by the `num_rows > 0 and num_cols > 0` guard
        # above): cursors still advance every round for every non-done cell, so
        # `pending` truthfulness alone correctly drives loop termination — a
        # `break` on empty round_requests would silently abandon any cells whose
        # only remaining work that round was such a skip.

        for t, r, c, occurrence, table_child in table_inserts:
            parent_resolve = resolve

            def child_resolve(live_doc, _resolve=parent_resolve, _t=t, _r=r, _c=c, _occ=occurrence):
                parent_tables = _resolve(live_doc)
                if _t >= len(parent_tables) or parent_tables[_t] is None:
                    return [None]
                return [_find_nth_table_in_cell(parent_tables[_t], ast_tables[_t], _r, _c, _occ)]

            # This performs its own batchUpdate(s), which shift indices for any
            # outer-cell content that comes after this nested table — the outer
            # loop's own doc_tables (re-fetched below) must reflect that.
            await _fill_table_fully(docs_service, doc_id, child_resolve, table_child, images)

        if pending:
            live_doc = await execute_in_thread(
                docs_service.documents().get(documentId=doc_id).execute,
                docs_service,
            )
            doc_tables = resolve(live_doc)


async def _fill_table_fully(
    docs_service, doc_id: str, resolve, ast_table: Table, images: CellImages
) -> None:
    """Fill one (typically just-inserted) table's cells: merges first, then
    plain cells in bulk, then cells with a further nested table via the
    recursive round algorithm.

    Every nested table needs this — not just ones with further nesting — since
    a nested table's own plain-text cells (and merges) are never touched by the
    top-level fill_tables passes (those only see the outer tables list).
    """
    live_doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id).execute,
        docs_service,
    )
    doc_tables = resolve(live_doc)
    if not doc_tables or doc_tables[0] is None:
        logger.debug(
            "_fill_table_fully: could not locate nested table in live doc %s — "
            "skipping fill for this table (it will render as an empty shell)",
            doc_id,
        )
        return

    doc_tables = await _apply_merges(docs_service, doc_id, doc_tables, [ast_table], resolve)

    fill_requests = _build_fill_requests(doc_tables, [ast_table], images)
    if fill_requests:
        await images.execute(fill_requests)
        # The bulk fill just shifted indices — the recursive call must re-fetch.
        await _fill_children_recursive(docs_service, doc_id, resolve, [ast_table], images)
    else:
        # Nothing changed since doc_tables was fetched above — reuse it instead
        # of having the recursive call redundantly re-fetch identical data.
        await _fill_children_recursive(
            docs_service, doc_id, resolve, [ast_table], images, _doc_tables=doc_tables
        )


async def _apply_merges(
    docs_service, doc_id: str, doc_tables: list[dict], ast_tables: list[Table], resolve
) -> list[dict]:
    """Emit mergeTableCells for any ast_tables cell with colspan/rowspan > 1,
    re-fetch, and return the updated doc_tables — or doc_tables unchanged if
    nothing needed merging.

    mergeTableCells doesn't shift character indices or delete content (covered
    cells remain physical entries in the doc tree), so doc_tables — already
    successfully resolved by the caller — is expected to resolve again right
    after. If it doesn't, the live doc no longer matches the model used to
    build the merge requests just executed; silently returning here would mean
    every already-merged table renders with zero content and no operator-
    visible signal, so raise instead of skipping the fill.
    """
    has_merges = any(
        cell.colspan > 1 or cell.rowspan > 1
        for table in ast_tables
        for row in table.rows
        for cell in row.cells
    )
    if not has_merges:
        return doc_tables

    merge_requests = _build_merge_requests(doc_tables, ast_tables)
    if not merge_requests:
        return doc_tables

    await execute_in_thread(
        docs_service.documents()
        .batchUpdate(documentId=doc_id, body={"requests": merge_requests})
        .execute,
        docs_service,
    )
    live_doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id).execute,
        docs_service,
    )
    updated = resolve(live_doc)
    if len(updated) < len(ast_tables) or any(t is None for t in updated):
        raise RuntimeError(
            f"_apply_merges: table(s) vanished from doc {doc_id} immediately after "
            "mergeTableCells, which does not itself shift indices or delete content — "
            "refusing to silently skip the fill and leave the merged table empty."
        )
    return updated


@dataclass(frozen=True)
class _TableGrid:
    """One table's cell layout, worked out once (#1858): the slots a merge covers
    (_build_phantom_set's), the table's column count, and each row's physical-to-AST
    cell mapping (_physical_to_ast_indices')."""

    phantom: set[tuple[int, int]]
    total_cols: int
    mappings: list[list[int | None]]


# Each table's grid, by id, for the length of one fill_tables call (#1858). The fill
# looks a table's grid up per call and per cell; building it each time cost the
# table's whole grid on every lookup. The table is held with its grid, so its id
# can't be reused while the scope is open, and the AST isn't changed during a fill.
_TABLE_GRIDS: ContextVar[dict[int, tuple[Table, _TableGrid]] | None] = ContextVar(
    "_TABLE_GRIDS", default=None
)


@contextmanager
def _table_grid_scope() -> Iterator[None]:
    """Reuse each table's grid until the block ends; a scope already open is kept."""
    if _TABLE_GRIDS.get() is not None:
        yield
        return
    token = _TABLE_GRIDS.set({})
    try:
        yield
    finally:
        _TABLE_GRIDS.reset(token)


def _table_grid(ast_table: Table) -> _TableGrid:
    """ast_table's _TableGrid: built here, or reused inside a _table_grid_scope."""
    grids = _TABLE_GRIDS.get()
    if grids is not None:
        held = grids.get(id(ast_table))
        if held is not None and held[0] is ast_table:
            return held[1]
    phantom = _compute_phantom_set(ast_table)
    total_cols = max((sum(c.colspan for c in row.cells) for row in ast_table.rows), default=0)
    mappings = [
        _physical_to_ast_indices(r, row, phantom, total_cols)
        for r, row in enumerate(ast_table.rows)
    ]
    grid = _TableGrid(phantom=phantom, total_cols=total_cols, mappings=mappings)
    if grids is not None:
        grids[id(ast_table)] = (ast_table, grid)
    return grid


def _build_phantom_set(ast_table: Table) -> set[tuple[int, int]]:
    """Return (row, col) logical positions covered by rowspan from a cell in an earlier row."""
    return _table_grid(ast_table).phantom


def _compute_phantom_set(ast_table: Table) -> set[tuple[int, int]]:
    phantom: set[tuple[int, int]] = set()
    for r, ast_row in enumerate(ast_table.rows):
        col = 0
        for ast_cell in ast_row.cells:
            while (r, col) in phantom:
                col += 1
            for dr in range(ast_cell.rowspan):
                for dc in range(ast_cell.colspan):
                    if dr > 0 or dc > 0:
                        phantom.add((r + dr, col + dc))
            col += ast_cell.colspan
    return phantom


def _physical_to_ast_indices(
    r: int, ast_row: Row, phantom: set[tuple[int, int]], total_cols: int
) -> list[int | None]:
    """Map each physical doc cell index in row r to an AST cell index, or None if phantom.

    Physical cells = all logical columns except colspan-absorbed ones.
    Rowspan phantom cells are still physical (present in the doc after merge) but are skipped.
    """
    # Determine which logical cols are absorbed by colspan (not physical cells)
    absorbed: set[int] = set()
    logical_col = 0
    for ast_cell in ast_row.cells:
        while (r, logical_col) in phantom:
            logical_col += 1
        for dc in range(1, ast_cell.colspan):
            absorbed.add(logical_col + dc)
        logical_col += ast_cell.colspan

    mapping: list[int | None] = []
    ast_idx = 0
    for col in range(total_cols):
        if col in absorbed:
            # Colspan phantom — remains as a physical cell in the doc after mergeTableCells,
            # just like a rowspan phantom. Map to None so it gets skipped during fill.
            mapping.append(None)
        elif (r, col) in phantom:
            mapping.append(None)  # rowspan phantom — physical but owned by an earlier row
        elif ast_idx < len(ast_row.cells):
            mapping.append(ast_idx)
            ast_idx += 1
        else:
            # A slot no cell of the row reaches (a short row the parser didn't pad,
            # #1858): the doc cell stays empty rather than naming a cell that isn't there.
            mapping.append(None)
    return mapping


def _build_merge_requests(doc_tables: list[dict], ast_tables: list[Table]) -> list[dict]:
    """Emit mergeTableCells for any cell with colspan > 1 or rowspan > 1."""
    requests: list[dict] = []
    for doc_table, ast_table in zip(doc_tables, ast_tables, strict=True):
        table_start = _table_start_index(doc_table)
        if table_start is None:
            continue

        phantom = _table_grid(ast_table).phantom

        for r, ast_row in enumerate(ast_table.rows):
            logical_col = 0
            # Each colspan merge removes (colspan-1) physical cells from this row;
            # rowspan phantoms remain as physical cells and don't shift column indices.
            colspan_removed = 0
            for ast_cell in ast_row.cells:
                while (r, logical_col) in phantom:
                    logical_col += 1
                if ast_cell.colspan > 1 or ast_cell.rowspan > 1:
                    physical_col = logical_col - colspan_removed
                    requests.append(
                        {
                            "mergeTableCells": {
                                "tableRange": {
                                    "tableCellLocation": {
                                        "tableStartLocation": {"index": table_start},
                                        "rowIndex": r,
                                        "columnIndex": physical_col,
                                    },
                                    "rowSpan": ast_cell.rowspan,
                                    "columnSpan": ast_cell.colspan,
                                }
                            }
                        }
                    )
                if ast_cell.colspan > 1:
                    colspan_removed += ast_cell.colspan - 1
                logical_col += ast_cell.colspan
    return requests


def _build_fill_requests(
    doc_tables: list[dict], ast_tables: list[Table], images: CellImages
) -> list[dict]:
    """Build insertText + updateTextStyle requests for cells with no nested table,
    sorted high→low, so they can all be emitted in one batch. Cells that contain a
    nested table are skipped here — _fill_nested_cell_content handles those instead,
    since a nested table needs its own live-index re-fetch cycle.
    """
    all_requests: list[tuple[int, list[dict]]] = []

    for doc_table, ast_table in zip(doc_tables, ast_tables, strict=True):
        for _r, _col, doc_cell, ast_cell in _doc_and_ast_cells(doc_table, ast_table):
            if any(isinstance(child, Table) for child in ast_cell.children):
                continue  # handled by _fill_nested_cell_content instead
            cell_content = doc_cell.get("content", [])
            if not cell_content:
                continue
            para_start = cell_content[0].get("startIndex")
            if para_start is None:
                continue

            cell_requests = _run_group_fill_requests(ast_cell.children, para_start, images)
            if cell_requests:
                all_requests.append((para_start, cell_requests))

    all_requests.sort(key=lambda x: x[0], reverse=True)
    return [req for _, reqs in all_requests for req in reqs]


def _build_cell_style_requests(doc_tables: list[dict], ast_tables: list[Table]) -> list[dict]:
    """Build updateTableCellStyle requests for cells with Phase 3 style fields set. A
    quoted table's go on the table inside its wrapper (#1122)."""
    requests: list[dict] = []

    def _rgb(color) -> dict:
        return {"color": {"rgbColor": {"red": color.red, "green": color.green, "blue": color.blue}}}

    def _pt(magnitude: float) -> dict:
        return {"magnitude": magnitude, "unit": "PT"}

    for doc_table, ast_table in zip(doc_tables, ast_tables, strict=True):
        if ast_table.quote_bar:
            inner_elem = _quote_bar_inner_elem(doc_table)
            if inner_elem is None:
                continue
            doc_table, ast_table = inner_elem["table"], _quote_bar_inner(ast_table)
        table_start = _table_start_index(doc_table)
        if table_start is None:
            continue
        for r, col, _doc_cell, ast_cell in _doc_and_ast_cells(doc_table, ast_table):
            cell_style: dict = {}
            style_fields: list[str] = []

            if ast_cell.background_color is not None:
                cell_style["backgroundColor"] = _rgb(ast_cell.background_color)
                style_fields.append("backgroundColor")

            if ast_cell.padding_top is not None:
                cell_style["paddingTop"] = _pt(ast_cell.padding_top)
                style_fields.append("paddingTop")
            if ast_cell.padding_right is not None:
                cell_style["paddingRight"] = _pt(ast_cell.padding_right)
                style_fields.append("paddingRight")
            if ast_cell.padding_bottom is not None:
                cell_style["paddingBottom"] = _pt(ast_cell.padding_bottom)
                style_fields.append("paddingBottom")
            if ast_cell.padding_left is not None:
                cell_style["paddingLeft"] = _pt(ast_cell.padding_left)
                style_fields.append("paddingLeft")

            if any([ast_cell.border_color, ast_cell.border_width, ast_cell.border_dash_style]):
                border: dict = {}
                if ast_cell.border_color is not None:
                    border["color"] = _rgb(ast_cell.border_color)
                if ast_cell.border_width is not None:
                    border["width"] = _pt(ast_cell.border_width)
                if ast_cell.border_dash_style is not None:
                    border["dashStyle"] = ast_cell.border_dash_style
                for side in ("borderTop", "borderBottom", "borderLeft", "borderRight"):
                    cell_style[side] = border
                    style_fields.append(side)

            if not style_fields:
                continue

            requests.append(
                {
                    "updateTableCellStyle": {
                        "tableCellStyle": cell_style,
                        "fields": ",".join(style_fields),
                        "tableRange": {
                            "tableCellLocation": {
                                "tableStartLocation": {"index": table_start},
                                "rowIndex": r,
                                "columnIndex": col,
                            },
                            "rowSpan": 1,
                            "columnSpan": 1,
                        },
                    }
                }
            )

    return requests


def _doc_and_ast_cells(doc_table: dict, ast_table: Table):
    """Yield (row, physical column, doc cell, AST cell) for every cell of a table in the
    live doc that has an AST cell, skipping a merge's covered cells. The one doc-to-AST
    cell mapping for the fill and the post-fill steps.

    Doc cells are sorted by startIndex: after mergeTableCells, the API may return covered
    (phantom) cells last rather than in column order."""
    grid = _table_grid(ast_table)
    if grid.total_cols == 0:
        return
    for r, (doc_row, ast_row) in enumerate(
        zip(doc_table.get("tableRows", []), ast_table.rows, strict=True)
    ):
        doc_cells = sorted(doc_row.get("tableCells", []), key=lambda c: c.get("startIndex", 0))
        mapping = grid.mappings[r]
        for col, (doc_cell, ast_cell_idx) in enumerate(zip(doc_cells, mapping, strict=True)):
            if ast_cell_idx is not None:
                yield r, col, doc_cell, ast_row.cells[ast_cell_idx]


def _build_cell_alignment_requests(doc_tables: list[dict], ast_tables: list[Table]) -> list[dict]:
    """Build updateParagraphStyle requests giving each aligned cell's paragraphs its
    `Cell.alignment` (#1095), recursing into nested tables, which match a cell's
    insertable Table children in order.

    Built from a doc fetched after the fill: a cell's paragraphs only exist then, and
    aligning before a nested table's insert would hand that alignment to its cells.
    A cell's own paragraphs are styled, never a range spanning a nested table, whose
    cells carry their own alignment. updateParagraphStyle moves no indices."""
    requests: list[dict] = []
    for doc_table, ast_table in zip(doc_tables, ast_tables, strict=True):
        for _r, _col, doc_cell, ast_cell in _doc_and_ast_cells(doc_table, ast_table):
            content = doc_cell.get("content", [])
            if ast_cell.alignment is not None:
                # One request per run of paragraphs between nested tables.
                run: list[dict] = []
                for elem in [*content, {}]:
                    if "paragraph" in elem and "startIndex" in elem and "endIndex" in elem:
                        run.append(elem)
                        continue
                    if run:
                        requests.append(
                            {
                                "updateParagraphStyle": {
                                    "range": {
                                        "startIndex": run[0]["startIndex"],
                                        "endIndex": run[-1]["endIndex"],
                                    },
                                    "paragraphStyle": {"alignment": ast_cell.alignment},
                                    "fields": "alignment",
                                }
                            }
                        )
                        run = []
            nested_ast = [
                child
                for child in ast_cell.children
                if isinstance(child, Table) and _is_insertable_table(child)
            ]
            nested_doc = [elem["table"] for elem in content if "table" in elem]
            if len(nested_doc) != len(nested_ast):
                # The fill skips a nested table it can't place (_fill_children_recursive),
                # leaving the cell with fewer live tables than AST ones. Pairing them
                # would be a guess, and raising here would report a finished edit as
                # failed, so that cell's nested tables go unaligned.
                logger.debug(
                    "_build_cell_alignment_requests: %d live nested tables for %d in the "
                    "AST; skipping their alignment",
                    len(nested_doc),
                    len(nested_ast),
                )
            elif nested_ast:
                requests.extend(_build_cell_alignment_requests(nested_doc, nested_ast))
    return requests


def _has_cell_alignment(tables: list[Table]) -> bool:
    """Whether any cell _build_cell_alignment_requests can reach has an alignment: it
    recurses only into insertable nested tables, so this does too."""
    return any(
        cell.alignment is not None
        or _has_cell_alignment(
            [
                child
                for child in cell.children
                if isinstance(child, Table) and _is_insertable_table(child)
            ]
        )
        for table in tables
        for row in table.rows
        for cell in row.cells
    )


def _column_width_request(table_start: int, column_index: int, width_pt: float | None) -> dict:
    """The updateTableColumnProperties request that fixes one column at `width_pt`
    points, or, for None, makes it evenly distributed."""
    properties: dict = {"widthType": "EVENLY_DISTRIBUTED"}
    if width_pt is not None:
        properties = {
            "widthType": "FIXED_WIDTH",
            "width": {"magnitude": width_pt, "unit": "PT"},
        }
    return {
        "updateTableColumnProperties": {
            "tableStartLocation": {"index": table_start},
            "columnIndices": [column_index],
            "tableColumnProperties": properties,
            "fields": "width,widthType",
        }
    }


def _build_width_requests(live_doc: dict, ast_tables: list[Table]) -> list[dict]:
    """Build updateTableColumnProperties requests for tables with col_widths. A quoted
    table's widths go on the table inside its wrapper (#1122), not on the wrapper."""
    requests: list[dict] = []
    doc_table_elems = [
        elem for elem in live_doc.get("body", {}).get("content", []) if "table" in elem
    ]

    for elem, ast_table in zip(doc_table_elems, ast_tables, strict=True):
        if ast_table.quote_bar:
            inner_elem = _quote_bar_inner_elem(elem["table"])
            if inner_elem is None:
                continue
            elem, ast_table = inner_elem, _quote_bar_inner(ast_table)
        if not ast_table.col_widths:
            continue
        table_start = elem.get("startIndex")
        if table_start is None:
            continue
        # More <col> widths than cells is valid HTML, but an index past the table's
        # last column is a 400 that fails the whole batch.
        table = elem["table"]
        num_cols = table.get("columns") or max(
            (len(row.get("tableCells", [])) for row in table.get("tableRows", [])), default=0
        )
        for col_idx, width_pt in enumerate(ast_table.col_widths[:num_cols]):
            if width_pt is None:
                continue
            requests.append(_column_width_request(table_start, col_idx, width_pt))

    return requests


def _shared_quote_indents(first: Table, second: Table) -> tuple[int, int] | None:
    """The indents of the quote two adjacent quoted tables' wrappers share (#1122): the
    shallower one's, when both are wrappers in one quote (one's blockquote_path a prefix
    of the other's, as in _with_quote_separators). None otherwise."""
    if not (first.quote_bar and second.quote_bar):
        return None
    a, b = first.blockquote_path, second.blockquote_path
    if a[: len(b)] != b and b[: len(a)] != a:
        return None
    outer = first if first.blockquote_depth <= second.blockquote_depth else second
    return _block_indents(outer.blockquote_depth, content_level=outer.list_depth)


def _build_blank_para_before_table_collapses(
    live_doc: dict, ast_tables: list[Table] | None = None
) -> list[dict]:
    """Return requests that reset empty paragraphs immediately before tables to a plain
    paragraph and collapse them to zero visual height.

    Phase-1 insertText displaces the doc's initial empty paragraph, leaving a blank line
    stranded between the preceding content and the table.  deleteContentRange is rejected by
    the Docs API for these paragraphs (a paragraph before a table is structurally required),
    so we shrink them instead: spaceAbove/Below = 0, lineSpacing = 1 (1% of normal),
    fontSize = 1 pt, namedStyleType = NORMAL_TEXT (the displaced paragraph inherits the
    preceding heading's style, #1092), no bullet and no indent or border (see below).  Only
    paragraphs whose sole content is a newline are affected, and one sitting between two
    tables is reset but keeps its height (#1098).

    `ast_tables` are the top-level tables in document order, as fill_tables gets them.
    Between two quoted tables' wrappers in one quote, the full-height paragraph also gets
    that quote's indent and bar, so the bar runs on past the gap (PR #1359 QA round 1).
    """
    content = live_doc.get("body", {}).get("content", [])
    requests: list[dict] = []
    table_count = 0
    for i, elem in enumerate(content):
        if "table" not in elem:
            continue
        table_count += 1
        if i == 0:
            continue
        prev = content[i - 1]
        if "paragraph" not in prev:
            continue
        para_text = "".join(
            el.get("textRun", {}).get("content", "") for el in prev["paragraph"].get("elements", [])
        )
        if para_text != "\n":
            continue
        if is_rule_style(prev["paragraph"].get("paragraphStyle", {})):
            # A rule right before the table (#1096): its own empty paragraph.
            continue
        start = prev.get("startIndex")
        end = prev.get("endIndex")
        if start is None or end is None:
            continue
        rng = {"startIndex": start, "endIndex": end}
        # insertTable gives the paragraph it adds the style of the paragraph at the
        # insertion point. That's the table's plain placeholder now (#1097), but before
        # it was the block after the table: a following list's bullet (a visible empty
        # item, and the list numbered from 2 or 3), a following quote's indent and
        # border. Reset all of it anyway, as a backstop. deleteParagraphBullets adds
        # indent to keep a paragraph's visual level, so the indent reset must come after.
        requests.append({"deleteParagraphBullets": {"range": rng}})
        requests.append(
            {
                "updateParagraphStyle": {
                    "range": rng,
                    # Named in fields but absent from paragraphStyle: reset to default.
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                    "fields": "namedStyleType,indentStart,indentFirstLine,borderLeft",
                }
            }
        )
        if i >= 2 and "table" in content[i - 2]:
            # The only thing between two tables: collapsed, the tables touched and read
            # as one (#1098). Left at full height, it's the blank line between them.
            this = table_count - 1
            if ast_tables is not None and this < len(ast_tables):
                indents = _shared_quote_indents(ast_tables[this - 1], ast_tables[this])
                if indents is not None:
                    requests.append(_indent_style_request(rng, indents, border=True))
            continue
        requests.extend(_collapse_paragraph_requests(rng))
    return requests


def _build_trailing_para_after_table_collapse(live_doc: dict) -> list[dict]:
    """Collapse the empty paragraph Docs keeps after a doc's final table (#1100).

    A body always ends in a paragraph, so a doc ending in a table has an empty one after
    it. When the table reaches the bottom margin, that paragraph spills onto a page of
    its own: a blank last page. Spacing 0 and 1% line spacing take its height away
    (checked live by the PDF export's page count); a 1pt font alone doesn't, so the font
    is left alone, and text later typed there keeps the doc's size. That text still
    takes the 1% line spacing and overlaps the table until it's reset. insert_doc_text
    resets it on the text it writes there (`collapsed_trailing_paragraph`, #1439), and
    style_doc_range can set it; text typed in the Docs editor keeps it, which
    docs/known-limitations.md names. A rewrite clears it: _replace_doc_content resets
    the final paragraph mark's style before the clear.
    """
    content = live_doc.get("body", {}).get("content", [])
    if len(content) < 2 or "table" not in content[-2]:
        return []
    last = content[-1]
    paragraph = last.get("paragraph")
    if paragraph is None:
        return []
    text = "".join(el.get("textRun", {}).get("content", "") for el in paragraph.get("elements", []))
    start, end = last.get("startIndex"), last.get("endIndex")
    if text != "\n" or start is None or end is None:
        return []
    return _collapse_paragraph_requests({"startIndex": start, "endIndex": end}, font_size=False)


def _has_collapse_signature(element: dict) -> bool:
    """True for a paragraph with 1% line spacing and no space above or below, the
    style `_collapse_paragraph_requests` writes (the API omits a zero magnitude,
    checked live). A 1% line spacing is never a reader's own choice, since its lines
    overprint."""
    style = (element.get("paragraph") or {}).get("paragraphStyle")
    if style is None or style.get("lineSpacing") != 1:
        return False
    return all(
        (style.get(spacing) or {}).get("magnitude", 0) == 0
        for spacing in ("spaceAbove", "spaceBelow")
    )


def collapsed_trailing_paragraph(content: list[dict]) -> tuple[int, int] | None:
    """The (startIndex, endIndex) spanning the paragraphs after a body's final table
    that carry the collapse `_build_trailing_para_after_table_collapse` writes, else
    None (#1439).

    Every paragraph from the table to the body's end must carry the signature
    (`_has_collapse_signature`). That is one paragraph as the emitter leaves it, and
    several once text with a "\\n" (or Enter in the editor) was added there before
    #1439: each paragraph started from it takes the same spacing. Recognized by the
    signature, not by the paragraphs being empty, so text written there is found too.
    """
    first = len(content)
    while first > 0 and _has_collapse_signature(content[first - 1]):
        first -= 1
    if first == len(content) or first == 0 or "table" not in content[first - 1]:
        return None
    start, end = content[first].get("startIndex"), content[-1].get("endIndex")
    if start is None or end is None:
        return None
    return start, end


def _table_start_index(doc_table: dict) -> int | None:
    """Return the tableStartLocation index for a doc table element."""
    rows = doc_table.get("tableRows", [])
    if not rows:
        return None
    cells = rows[0].get("tableCells", [])
    if not cells:
        return None
    return cells[0].get("startIndex", 1) - 2  # rough: table startIndex = first cell - 2
