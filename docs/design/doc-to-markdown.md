# Design: Docs → Markdown Export (`get_doc_as_markdown`)

**Status:** Shipped. Issue #300, PR #591. Live-verified against real Docs/Drive API calls
(headings, styled runs, nested/ordered/checked bullets, blockquotes, inline code, fenced code
blocks, a colspan table, and open/resolved comment filtering) via scratch scripts per
`CLAUDE.md`'s "Verify a ticket's API premise live" convention. PR #591's QA round 1
(`/code-review high` + live QA against TC-DOC173–182) found three blocking correctness bugs the
initial version's own live round trip hadn't exercised — merged-cell table corruption, an
unescaped link URL, and unescaped leading block-marker text — detailed in "Merged
(colspan/rowspan) table cells" and the escaping bullets below, fixed in the same PR, with
TC-DOC183–185 added as permanent regression coverage. See `docs/qa/tests/docs_content.md` for
the full QA checklist and results.

## Problem

The Docs write side has full Markdown support (`content_format='markdown'` on
`create_doc`/`write_doc_content`, `create_doc_from_file`) via a Markdown → HTML → AST → Docs API
pipeline (see [Markdown Support](markdown-support.md)). Nothing mirrors this on the read side:
`get_doc_content` returns plain text only, and `export_file` has no Markdown output format. A
competitor server (taylorwilsdon/google_workspace_mcp) has a `get_doc_as_markdown` tool; without
an equivalent this project's Markdown story is write-only — a concrete, checkable gap flagged
during v0.9 competitive positioning work (see issue #300's comment thread).

## Approach: Docs API → AST → Markdown (not HTML export + a conversion library)

Two approaches were considered:

1. **Docs API → this project's own AST (`docs/ast.py`) → Markdown.** Walk `documents().get()`
   into the same node types the write pipeline already produces, then serialize that AST to
   Markdown — the read-side mirror of `html_to_ast` → `ast_to_requests`.
2. **`export_file(export_format='html')` → an HTML-to-Markdown library** (e.g. `markdownify`,
   `html2text`). Reuse Docs' own HTML export.

**Chosen: (1).** Google's raw Docs HTML export is heavily styled — redundant inline `<span
style="...">` wrappers rather than semantic tags — and converting that cleanly to Markdown
needs fragile cleanup heuristics. Building on the project's own AST instead means:

- Reusing exactly the node types and mapping `markdown-support.md` already documents for the
  write direction, just inverted — no new intermediate representation to design or trust.
- No new dependency (an HTML→Markdown library would have been one).
- Symmetric code structure: `doc_to_ast.py` (Docs API → AST) sits next to `html_parser.py`
  (HTML → AST); `ast_to_markdown.py` (AST → Markdown) sits next to `emitter.py` (AST → Docs API
  requests).

## Scope

Full fidelity was chosen over an MVP subset, given issue #300's own elevated-priority framing
(a competitive gap worth closing properly, not partially): headings, styled runs (bold, italic,
strikethrough, links, inline code), nested/ordered/checked bullet lists, blockquotes (including
nesting), inline code and fenced code blocks, images, tables (including nested tables,
best-effort — see below), and an opt-in comments section.

Three gaps were kept **as documented limitations, not implementation shortcuts** — see
`docs/known-limitations.md`'s `get_doc_as_markdown` entry for the full writeup:

- A table nested inside another table's cell — GFM pipe-table syntax has no way to express this
  at all, the read-side mirror of markdown-support.md's identical write-side gap.
- Inline images resolve to Drive's temporary `contentUri` (expires ~30 min) — inherent to how
  Drive serves embedded image bytes, not something this tool controls.
- Inline code vs. a fenced code block are represented identically in the Docs API (a run, or
  every run in a paragraph, styled `font_family="Courier New"` — see markdown-support.md's own
  write-side table). There's no other signal to tell them apart on read; see the heuristic below.

## Key implementation decisions

### `doc_to_ast.py` — walking `documents().get()` into the AST

- **Bullet ordered/unordered and nesting depth**: `paragraph.bullet` carries `listId` and
  `nestingLevel` but no preset field of its own — the same gap `style.py`'s
  `create_paragraph_bullets` already solved by reading `document["lists"][listId]
  ["listProperties"]["nestingLevels"][level]` (`glyphType` present → ordered, `glyphSymbol`
  present → unordered). Reused verbatim here rather than re-deriving it.
- **Ordered-item numbers (#1208)**: Docs numbers a list by `listId`, so a table, quote, code
  block or paragraph between two items doesn't restart it. `document_to_ast` counts body items
  per `listId` and nesting level in document order (`_ListCounter`), clears the deeper levels'
  counts at each item (Docs restarts a sublist under every new parent item), offsets by the
  level's `startNumber`, and sets `BulletItem.number`. A `startNumber` of 0 counts as 1 only for
  lettered and Roman-numeral levels, as the API reference says; a decimal level numbers from 0.
  Table-cell items aren't counted: with cell paragraphs and body items on one `listId`, Docs'
  txt and HTML exports both number the body items after the table from the list's start
  (measured live, PR #1234 QA round 1).
  `ast_to_markdown` writes that number, so an item resuming a list after a table starts its
  Markdown list there (`3. c`). Every ordered item renders with its own number (#1370):
  - CommonMark lets an ordered list interrupt a paragraph only when it starts at 1, and a
    sublist's first line follows its parent item's text with just a newline (`- a\n  5. a1`
    reads as one item). A blank line would keep the number but make the parent list loose, so
    the sublist goes under an HTML comment line (`  <!-- -->`), which can interrupt a paragraph,
    shows nothing, and keeps the list tight. Until #1370 that item wrote `1.` instead
    (PR #1234). An empty parent has no paragraph to interrupt and gets no comment line.
  - A Markdown list renders as its first number counting up, and two lists in a row with one
    delimiter are one list. So `_OpenItems` records the delimiter and next number of each
    ordered list Markdown still holds open, by the column its items start at, and an item
    whose number isn't that next one starts a new list with the other delimiter (`3. a` then
    `7) b`; a reversed list alternates on every item). A block at the margin ends every list,
    a block in an item ends the lists in it, and an item ends the lists deeper than it, so the
    item after any of those needs no switch. The record is by column, not AST depth: an item at
    a skipped depth, or written at the margin after a quote change, is in the list at its
    column. Keying it by depth let `<ol><ol><li>x</li></ol><li>y</li><li>z</li></ol>` export as
    `1. x\n1. y\n2. z` (PR #1661 QA round 1).
  - A task item keeps its number (`3. [x] Done`); it used to write `- [x]`, losing the number
    and the list's type.
  - A number no marker holds (a negative one, from `<ol reversed>`, or 10+ digits) is written
    as a paragraph that opens with it (`-1. c`), inside its parent item, or at the margin for a
    top-level item. As an item it read as the text of the item before it. Right after a list in
    its parent item, the paragraph follows a comment line, which ends that list and can't be
    read as its last item's text, so the parent's list stays tight (PR #1661 QA round 1).
    Right after its parent's text or another such paragraph it takes a blank line instead: a
    tight item draws no break between two paragraphs, so they'd show as one line. An item
    after the paragraph, at its column, gets the comment line when it couldn't interrupt a
    paragraph (one starting past 1, or an empty one, which would be a setext underline). The
    paragraph's own children land one level up, in its parent's item: no item is there to nest
    them under, and indenting them further makes an indented code block.

  An AST built by the write side has no number and renders `1.`. Writing a resumed list back
  still restarts it at 1 when a paragraph interrupts it, because the write side ignores a list's
  start number (#1118).
- **Checkbox state**: an item can be a task item in three ways.
  - A native checklist item (#1280), whose list level has `glyphType: GLYPH_TYPE_UNSPECIFIED`.
    The Docs API returns the same JSON for an open and a checked box (checked live), but Drive's
    `text/markdown` export writes `- [ ]` or `- [x]`. So for a document with a checklist,
    `get_doc_as_markdown` also reads that export and takes only the states from it, pairing them
    with the items in document order, across every tab. A list from Drive's HTML import has the same
    glyph type, but no `glyphFormat`, so it isn't taken for a checklist. The `revisionId` is read
    again after the export (the whole text, for someone who can't edit the Doc and so gets no
    `revisionId`): after an edit in between, both are read once more. If the counts differ, the
    export fails or the Doc changes again, every box reads as open and the result carries a `checkbox_note`.
  - The write side's stand-in for a checked item: an unbulleted paragraph at a list level's
    hanging indent that opens with `☑` and a tab.
  - A literal `"☑ "`/`"☐ "` at the start of a list item's text: a numbered task item, or any
    task item written before #1280. Read-back strips it.
- **Blockquote depth**: emitter.py's `_blockquote_style_request` writes a specific
  `indentStart` (36pt × depth) + `borderLeft`. Read-back requires *both* to be present
  (`borderLeft` alone signals "this was our blockquote styling"; `indentStart` alone is
  ambiguous — plenty of ordinary paragraphs use indentation for unrelated reasons) and infers
  depth from `round(indentStart / 36)`.
- **Blocks inside a list item** (#1302, the inverse of #1094): the write side puts a block inside
  an item (a second paragraph, code, a quote, a heading, a rule's empty paragraph) after the
  item, unbulleted, with `indentStart` and `indentFirstLine` both at the item's text indent (its
  list level's `indentStart`) plus 36pt per quote level, and Docs keeps the list's numbering
  going past it. `_ListItemContext` reads that back: a non-bullet paragraph after an item, whose
  two indents are equal and land on the text indent of that item's level or a shallower one,
  gets that level as `list_depth`, and its quote depth counts from the text indent, not the
  margin (from the margin, a quote in an item at 72pt read as `> >`). The deepest matching level
  wins, and the block closes the levels deeper than it. The context keeps the `listId` open at
  each depth, since #1072 gives a sublist of the other type its own `listId`. Anything else, a
  paragraph at the margin or an item of a list that isn't open, ends the list. Some blocks wait
  instead of being placed at once: a table, which has no indent the API reports (checked live:
  an in-item table's JSON matches a margin table's); the empty unindented paragraph Docs puts
  before a table inserted in an item; and a quote whose indent also reads as a deeper quote at
  the margin (a quote in a top-level item is at 72pt, like a margin `> >`; PR #1311 QA round 1).
  A waiting block is inside an item when the list goes on: an item of a list open at its depth,
  a sublist nested under the last item, or a plainly in-item block. A table then takes the depth
  of the item that ends the wait, capped at the last item's (so a table after a sublist, before
  the parent's next item, is the parent's). Otherwise it stays outside, as read: a table at the
  margin, a quote at its margin depth. A block that ends a list's last item therefore reads as
  outside it (`known-limitations.md`). A margin table between two items comes back as outside
  too, because the write side splits the list there into two Docs lists (measured live).
- **Bulleted headings** (#1302): a bulleted `HEADING_N` paragraph (what `- # Title` writes,
  #1094) reads back as a `BulletItem` with `heading_level`. Since it renders as a heading inside
  its item, `markdown_export._rendered_heading_slugs` counts it, like the write side's anchor
  resolver does. A checkbox item doesn't get one: GFM reads `- [ ] ## Title` as task text, so
  it would neither render nor take a slug as a heading (PR #1311 QA round 1).
- **Trailing paragraph newline**: every paragraph's content ends with a `"\n"` in the Docs API's
  own representation. Stripped from the last Run once, dropping the Run entirely if that empties
  it — mirrors `html_parser.py`'s own `<pre>`-close trailing-newline handling.
- **Soft breaks** (#1057): a `"\v"` in any run is a line break inside the paragraph, whoever
  wrote it: `emitter.py`'s code-block line breaks (#719) or `insert_softbreak_paragraph` in
  prose. `_text_run_to_run` reads it back as `"\n"`, the same character an explicit `<br>`
  produces on write. Only the raw-text views (`get_doc_structure`, `find_in_doc`) keep a prose
  soft break as `"\v"`, via `indices.decode_code_run_text`.
- **Table cells are flat, not per-paragraph**: `Cell.children` (`ast.py`) has no paragraph
  structure of its own — the write side never produces one (`html_parser.py`'s table-cell
  handling treats a `<td>` as flat inline content). Multiple paragraphs within one live Docs
  table cell are read back joined by a literal `"\n"`, the same character an explicit `<br>`
  would have produced on write.
- **Merged (colspan/rowspan) table cells — phantom physical cells (PR #591 QA round 1)**: the
  first version built one `Cell` per raw `tableCells[]` JSON entry unconditionally. Live-confirmed
  this is wrong: a merged cell does NOT remove the physical entries it covers — the Docs API
  leaves an empty, ordinary-looking (`columnSpan: 1, rowSpan: 1`) phantom cell at every absorbed
  position, both within a colspan's own row and in every later row a rowspan reaches into (a
  colspan=2 header row actually has *two* physical `tableCells[]` entries, not one). There is no
  field marking a cell as "this is a phantom" — `emitter.py`'s write-side `_build_phantom_set`/
  `_physical_to_ast_indices` already established this same fact for the opposite direction
  (mapping a known AST onto live physical cells), but that logic can't be reused directly here
  since there's no target AST yet — building one *is* the job. The fix (`_table_elem_to_ast`)
  walks each row's physical cells in `startIndex` order, tracking which `(row, col)` positions an
  earlier real cell's own `colspan`/`rowspan` already claims; a physical cell landing on a
  claimed position is consumed (advances past it) but not added to the AST, exactly mirroring the
  write side's phantom-set concept computed forward instead of backward. Before this fix, a
  colspan=2 header exported as a 3-column table (TC-DOC177, confirmed live); a rowspan=2 cell's
  covered row silently lost its own real trailing cell entirely (no test coverage existed for
  this case at all — added as TC-DOC183).

### `ast_to_markdown.py` — serializing the AST

- **CommonMark emphasis-delimiter whitespace rule**: a naive `f"**{text}**"` wrapper breaks when
  `text` has trailing whitespace (`"**Bold **"` doesn't close per CommonMark's flanking-delimiter
  rule — it renders as literal asterisks). Caught live during round-trip verification, not by
  the initial hand-written test fixtures. Fixed by moving leading/trailing whitespace outside
  the style markers before wrapping.
- **Runs Markdown can't tell apart are merged before rendering (#1462)**: Docs splits a run at
  any style change, so two struck runs that differ only in color rendered as `~~a~~~~b~~`,
  and bold struck ones as `**~~a~~****~~b~~**`. Under GFM's single-tilde strikethrough a run
  of three or more tildes is literal text, so the first re-imported as one struck run reading
  `a~~~~b`, and the second kept literal asterisks either way. `_coalesce_plain_runs` merges
  adjacent non-code runs with the same bold, italic, strikethrough and link (the only styles
  Markdown writes) into one, as `_coalesce_code_runs` does for code. The merged text is
  escaped as a whole, so an entity or tag split across several runs is still escaped. Two
  runs meeting at a line break stay apart, since an edge break renders outside its run's link
  and markers; the `<br>` between them keeps their markers from touching. Merging on the
  rendered string instead missed both the styled case and a split entity (PR #1476 QA round 1).
- **Fenced code block vs. inline code**: since the Docs representation can't distinguish them
  (see Scope above), the heuristic is: a `Paragraph` node renders as a fenced block only when
  *every* run in it is code-styled; a paragraph mixing code-styled and plain runs renders each
  code-styled run as an inline `` `span` `` instead. Confirmed live that this correctly
  distinguishes a genuine ```` ```code block``` ```` paragraph from `` `inline code` `` sitting
  next to ordinary text in the same paragraph — the one case it can't resolve (a paragraph
  containing *only* a single inline code span, nothing else) is the genuinely ambiguous case
  documented above, not a bug in the heuristic. One exception (#951): a fenced block's content
  is literal and can't carry a link, so an all-code paragraph with any linked run renders as
  inline code spans (each line its own span, joined by `<br>`) instead of a fence, keeping the
  link. Only a link that actually renders counts: a linked run that is only line breaks renders
  as bare `<br>`, so it keeps the fence (PR #976 QA round 1). A linked image doesn't trigger
  this either, since images render outside the fence anyway.
- **Line breaks in plain text** (#1057): a `"\n"` inside a non-code run renders as `<br>`, the
  same as in a code run or a table cell. A raw newline would be a Markdown soft break, joining
  the lines, and could start a new block mid-paragraph ("# x" on the next line). A trailing
  backslash hard break would end an ATX heading or a list item's line instead. A run's edges, up
  to its outermost line break and including any whitespace beside it, render outside its link,
  emphasis, and code span (`_split_edge_breaks`, shared by plain and code runs; a space beside the
  break kept it inside the link until PR #1088 QA round 1).
- **Linked images** (#951): Docs puts an image's link on its `inlineObjectElement`'s own
  `textStyle.link`, the same as a text run (confirmed live). `doc_to_ast` reads it into
  `Image.link_url`, and every image renders through `_render_image` as `[![alt](src)](url)`, in
  ordinary text, a code paragraph, and a table cell alike. The write side sets it too (#977;
  see [image-conversion.md](image-conversion.md#linked-images-977)), so a linked image
  round-trips.
- **Same-document links** (PR #976 QA round 1): Docs reports a link to a heading or bookmark by
  ID with no `url` (confirmed live for a heading: `{"headingId": "h.x"}`, on a text run and an
  image alike). `doc_to_ast._link_url`, shared by both, rebuilds it as
  `https://docs.google.com/document/d/<id>/edit?tab=<tab>#heading=<id>` (or `#bookmark=`),
  the form `get_doc_structure`'s docstring documents. The tab comes from the newer
  `heading`/`bookmark` object's `tabId`, else `t.0`. The bookmark form follows the Docs UI's
  own URLs; the API can't create a bookmark, so it isn't verified live.
- **Code delimiters** (#923, #940, #938): a code span's content is literal, so the serializer
  can only pick a delimiter and padding. A fenced block's fence and an inline span's delimiter
  are one backtick longer than the longest backtick run in the content (fences at least 3).
  An inline span is padded with one space a side when its content starts or ends with a
  backtick, or starts *and* ends with a space (CommonMark strips one space from each end in that
  case). Adjacent code runs sharing a link merge into one span, since two spans side by side
  would read as one. An inline code run's line breaks become `<br>` between separate spans: a
  span can't hold a line break, and a raw newline could start a new block. In a table cell, a
  code line containing `|` renders as raw HTML `<code>`, because the GFM `\|` escape shows its
  backslash in renderers that don't implement it. Text inside raw HTML is still parsed as
  Markdown, so every ASCII punctuation character in that line becomes a numeric entity
  (`&#124;`, `&#42;`, `&#92;`, ...). Line breaks at either end of a linked code run go outside the
  link. Because the exporter writes its own `<br>`/`<code>` HTML, plain text escapes `~`, a `<`
  that could open a tag, and an `&` that starts an entity, so typed markup can't pass for
  exporter markup. The export tests
  check these against a strict CommonMark parser (`markdown-it-py`), since Python-Markdown
  strips whitespace in code spans and closes a fence only on an exact-length match.
- **Tight vs. loose lists**: consecutive `BulletItem` nodes are joined with a single `"\n"`
  rather than the `"\n\n"` used between other block types — CommonMark still parses a
  blank-line-separated run of list items as one list either way (just "loose", wrapped in `<p>`
  tags), so this is a readability polish on the output, not a correctness fix. Caught during
  live round-trip verification (the initial version produced a blank line between every single
  list item, nested or not).
- **Blocks inside a list item** (#1302): a node with a `list_depth` is indented to its item's
  content column, the width of the item's own indent and marker (`_list_marker`), so CommonMark
  keeps it in the item and the list going past it. `_OpenItems` records the column of the last
  item at each depth. A quoted item's quote markers come before its indent (`> - a`). A block
  inside it is inside that quote too, whatever depth it reads with (a table reads none, and
  neither does the empty paragraph Docs puts before one), so the item's quote levels go outside
  the indent and only the block's extra levels inside, and the blank lines around it carry the
  item's levels (`>`) so the quote doesn't end (PR #1311 QA round 1). A bulleted heading renders
  as `- ## Title`. Every other item's text now goes through `_escape_leading_block_marker`,
  since text after the marker starts the item's first block: `- # a` is a heading inside the
  item, and `- 1. a` a sublist.
- **An empty item whose first block is a paragraph or heading** (#1658): written bare, `- ` over
  `  p` is `- p` in CommonMark, so the block came back as the item's text. The item is written
  `- <p></p>`, then a blank line. `html_parser` already takes an item's first `<p>` as its text
  and the block after it as a block inside the item, so the import needed no change, and a
  browser draws nothing for an empty `<p>`. An HTML comment (#1323's stand-in) doesn't work here:
  a comment before the `<p>` leaves the `<p>` the item's text, as in a browser, and reading one
  as empty text would misread other people's HTML. `&nbsp;` draws a blank line. Only where a bare
  marker misreads: code, quotes, rules and tables under an empty item stay as they were.
- **Tables**: the first row is always rendered as the header row — GFM pipe-table syntax
  structurally requires exactly one header + separator row, and the Docs API has no per-row
  "is this the header" signal to read back (unlike the AST's own `is_header_row`, which only
  ever gets set on the write side from an HTML `<thead>`/`<th>`). A merged cell (`colspan`/
  `rowspan` > 1) renders its text in the first spanned column and blank cells for the rest,
  reusing `emitter.py`'s own `_build_phantom_set` to find which (row, col) positions a rowspan
  covers — the closest a pipe table (no native merge concept) can represent one.
- **Comments**: `include_comments=True` fetches every comment via the same Drive `comments`
  resource `list_file_comments` uses (paginated, unlike `list_file_comments`' single-page default),
  filters to non-resolved ones (a resolved comment's discussion is already settled — not scoped
  as diff-worthy content in an export), and appends a `## Comments` section with each comment's
  author, quoted anchor text, content, and replies.
- **Link/image URL escaping (PR #591 QA round 1)**: `run.link_url`/`image.src` were interpolated
  directly into `[text](url)`/`![alt](url)` with no escaping. Live-confirmed a real-world URL
  containing an unmatched `)` (e.g. `.../wiki/Foo_(bar)`) breaks CommonMark's bare-link-destination
  parsing, which requires balanced parentheses. Fixed via `_md_link_dest`: a destination
  containing whitespace or any parenthesis is wrapped in CommonMark's `<...>` angle-bracket
  destination form instead, which has no such restriction (only a literal `<`, `>`, or backslash
  inside still needs escaping). A plain URL with none of those characters is left bare, unchanged.
- **Leading block-marker escaping (PR #591 QA round 1)**: `_MD_ESCAPE` only escaped
  `` \ ` * _ [ ] `` — not a line-leading `#`, `>`, `-`/`*`/`+`, or an ordered-list `N.`/`N)`.
  Live-confirmed a plain paragraph reading literally "1. Not actually a list item" or "# Not a
  heading either" round-tripped unescaped and any CommonMark parser reinterprets it as a real
  ordered-list item or ATX heading. Fixed via `_escape_leading_block_marker`, applied to plain
  `Paragraph` rendering (not `Heading`/`NamedBlock`, whose text follows their own `#` prefix and
  is never re-parsed as a new block; a list item's text is escaped too since #1302, see above)
  and applied *before* any blockquote `"> "` wrapping (a `"> #"` line is parsed
  as a heading nested inside the blockquote by CommonMark, so the escape has to happen first, not
  after). One CommonMark subtlety this surfaced: digits are not in CommonMark's escapable
  ASCII-punctuation set, so `\1` is not a valid escape and renders as a literal backslash — the
  fix escapes the trailing `.`/`)` punctuation after the digit run instead (`1\.`), which is the
  actual mechanism that neutralizes ordered-list-marker detection.

## Verification

1. `uv run python -m pytest tests/` — full suite passes, plus `tests/test_docs_markdown_export.py`
   (unit coverage for `doc_to_ast.py`, `ast_to_markdown.py`, and the tool itself).
2. Live round-trip via a scratch script (`mcp_gee_sweet.auth._oauth_creds()` +
   `googleapiclient.discovery.build`, per `CLAUDE.md`'s documented same-session verification
   method — the `jay` MCP server only serves the main checkout's installed code, not an
   in-progress worktree change): built a real Doc through the *existing* write pipeline from a
   Markdown source covering every construct in scope, then read it back through
   `get_doc_as_markdown` and diffed the output against the original source. Caught and fixed two
   real bugs (the emphasis-whitespace CommonMark violation and the tight-list join) this way —
   neither was caught by the hand-written unit tests, which had no way to independently verify
   what the live Docs API actually returns for `bullet.nestingLevel`, `lists[...].glyphType`, or
   `tableCellStyle.columnSpan`/`rowSpan` shapes.
3. Live-verified comment export separately: created open and resolved comments (with a reply) on
   a real Doc, confirmed only the open one appears in the rendered `## Comments` section.
4. See `docs/qa/tests/docs_content.md` for the QA checklist test cases covering this tool
   (TC-DOC173–185).
5. **PR #591 QA round 1** (`/code-review high` + live QA against TC-DOC173–182) caught three
   blocking bugs the round above's own live round trip hadn't exercised — a single Markdown
   source covering every construct doesn't guarantee coverage of every edge case within a
   construct (a *merged* table cell specifically, a URL with parens, plain text that happens to
   look like a block marker). Fixed and re-verified live via the same scratch-script method
   against the exact reported repros (a colspan header, a rowspan second row, a parenthesized
   Wikipedia-style URL, and both flagged plain-paragraph texts) — all four now round-trip
   correctly. TC-DOC183–185 added so this bug class has permanent regression coverage rather than
   living only in a PR comment thread.
