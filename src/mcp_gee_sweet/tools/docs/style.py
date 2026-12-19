r"""Docs styling tools: text and table-cell styles, bullets, and themes.

Invariants
----------
Rules a change to this module must keep. Read them before changing its behavior.

Helpers (`_NAMED_STYLE_TYPES`, `_read_body_styles`, `_read_named_styles`,
`_build_named_style_requests`, `_text_style_and_fields`, `_add_or_clear_field`) and
tools (`style_doc_range`, `style_doc_table_cells`, `create_paragraph_bullets`,
`delete_paragraph_bullets`, `get_doc_theme`, `apply_theme`). `get_doc_theme(source=)`
reads `_read_body_styles`, `_read_named_styles`, or both (#1527).

- `createParagraphBullets` has no `nestingLevel` field. The API infers each paragraph's
  level from its leading tabs *relative to the other paragraphs in the same call*, then
  consumes the tabs, and it is a no-op on a paragraph already in a list. So
  `create_paragraph_bullets` always `deleteParagraphBullets` first, expands each target
  to its contiguous same-`listId` neighbors (keeping their levels), and issues one
  `createParagraphBullets` per contiguous same-preset run.

- The expansion (`_list_reach`) continues past what sits inside one of the list's items,
  since Docs numbers the items after it by `listId` (#1288): a run of paragraphs, each
  inside the item before it (`_inside_item`). That's a paragraph of a list nested deeper
  than the item whose every level one of the two presets remakes exactly
  (`_exact_preset`; any other list, a checklist say, stops the walk, since it couldn't
  be put back as it was), or an unlisted block at the text indent of the listed
  paragraph just before it, at its level or a shallower one, plus its quote, with no
  leading tab (`_in_item`). Level text indents come from the doc's `lists` map, as
  `doc_to_ast` reads them. After the run's one call, each nested list goes back out with
  that preset, parent before child (`_nested_lists`, the same sequence as
  `emitter._top_list_requests`), then each block loses its bullet and gets its own
  indents back. A requested paragraph is an item, except one in a reached nested list
  that the request keeps deeper than its item: it stays in its list, and a
  `bullet_preset` other than that list's is refused. Only an item's explicit preset sets
  the run's preset or splits a run. Every request sequence for a run
  (`_bullet_requests`) leaves every position where it was, so the later steps use the
  positions read at the start.

- A run right after a listed paragraph always starts a list of its own (#1297):
  `_bullet_requests(barrier=True)` sends it through the anchor wrap with a barrier, at
  level 0 too, since `createParagraphBullets` joins a range to the same-preset list just
  before it.

- A paragraph's quote depth is read from the document as fetched (`_body_paragraphs`),
  before any request moves its indent (#1090). A quote needs a left border with a width
  (Docs keeps the key at width 0). A listed paragraph's depth counts from its list
  level's text indent. An unlisted one counts from the text indent of the list item it
  follows (`_inside_quote_depth`, `_block_quote_depth`: the text indent of that item's
  level or a shallower one, the deepest that matches, plus 36pt per quote level, at
  least the item's own and at least one) only when the list goes on after it, in a list
  open at that item or a deeper one, as `doc_to_ast._ListItemContext` reads it;
  otherwise from the margin. `_in_item`, which the walk uses, is the same test, without
  the look-ahead. After the bullet calls a quoted paragraph's indent is set through
  `emitter._block_indents`, never touching its border. `delete_paragraph_bullets` reads
  the doc too: `deleteParagraphBullets` sets 36pt per level whatever a quote added
  (checked live), so it sets a quoted item to its quote's indent alone, which reads back
  as the quote it was.

- `deleteParagraphBullets` leaves a level-N item indented 36pt times N, and
  `createParagraphBullets` reads that indent as depth on top of the tabs. So each run
  zeroes `indentStart`/`indentFirstLine` between its delete and its tab inserts; without
  it, re-bulleting a listed paragraph compounds its level (#1069).

- A run's preset comes from the doc's own `lists` map (`glyphType` = numbered, or a
  checklist when it's unspecified, #1280; `glyphSymbol` = bulleted) unless the caller
  passed `bullet_preset`; explicit always wins. Remaking a checklist unchecks its boxes
  (checked live), so the walk above never takes a nested one in. Conflicting explicit
  presets joined by a shared context paragraph return `{"error": ...}` instead of
  picking one.

- A checked task item's stand-in (#1280) is never bulleted as a checkbox, which would
  show it as open: in a run that becomes a checklist it stays a stand-in
  (`_without_checked_items`), and in any other its marker becomes the glyph
  (`_marker_to_glyph_requests`). `_is_item` counts it as the item a block is inside.

- The sides of a list item and a stand-in that face each other carry 0 spacing
  (`emitter._tight_between`). `_tight_list_fields` finds them, by that 0, so a theme read
  leaves them out and `apply_theme`'s overwrite keeps them at 0.

- A run with no level-0 paragraph is wrapped with a throwaway 0-tab anchor paragraph
  (insert `"\n"`, create over the range +1, delete the anchor), the same fix as
  `emitter.py`; otherwise the whole run collapses to level 0.

- `createParagraphBullets` gives a marker every style its paragraph's whole text shares,
  so after a run's bullet calls `_marker_restore_requests` puts each remade marker back
  to its own `bullet.textStyle` (plain for a paragraph that wasn't listed): one
  `updateTextStyle` over the whole text, then each element's own style over the same
  fields, an element that is the whole text behind `emitter._marker_guarded` (#1405).
  `link` is never one of those fields, and neither is one only set to `false` (most
  plain markers read `underline: false`), unless the paragraph's named style, over
  NORMAL_TEXT's, sets it (`named_text_style`): there the `false` is what keeps the
  marker from that style (a Heading 6 item's upright marker turned italic, checked
  live). `createParagraphBullets` also counts the literal tabs opening a paragraph as
  depth, so `_bullet_requests` deletes them before inserting the depth-tabs (a neighbour
  with one went a level deeper, checked live), and a run's ranges after its first call
  go through `_consumed_tab_map`. Count those tabs only through `_leading_tab_count`,
  which stops at the first non-tab character or non-text element: a tab after an opening
  inline image isn't depth (checked live), and counting it deleted the image.

- To clear a nested field such as a link, omit the key from `textStyle` but name it in
  `fields` (`_add_or_clear_field`); the API rejects `link: {}`. Guard the request on `if
  fields:`, not `if text_style:`, since a clear-only call has an empty style.

- **An `updateTextStyle` that sets a font over existing text (`style_doc_range`,
  `insert_softbreak_paragraph`, `apply_theme(overwrite=True)`) goes through
  `_font_family_requests`, and every font value through `emitter.weighted_font_family`
  (#1338).** A `weightedFontFamily` update stores weight 400 unless it names one,
  whether the run's weight was its own or its named style's; it takes away a run's own
  `bold: true`, and writes `bold: false` over bold from the run's named style (all
  checked live). So the font request also names `bold`, cleared unless the range sets
  it. Then each run's own bold, and its weight when it isn't 400 (its own, else its
  named style's, else NORMAL_TEXT's: `_named_style_weights`), go back after it in the
  same batch. They're read first through `_RunLooks`, masked to `_RUN_LOOK_FIELDS` and
  read whole when the mask cut off a table nested deeper (`_has_unread_table`), and the
  batch is sent with the read's `revisionId` as `requiredRevisionId`. `_RunLooks`
  follows what earlier requests in the batch change: a `bold`, a cleared font, and a
  `named_style_type`, which gives the runs of the paragraphs it touches the new style's
  weight and, only in a paragraph already in that style, drops their own bold and
  weight; a paragraph changed to another style keeps them (`_RunLooks.set_named_style`,
  checked live). `insert_softbreak_paragraph` follows the same rule. Two font writes
  don't go through it. `_build_named_style_requests` (`updateNamedStyle`) sends the
  style's current weight itself, since a font-only update resets that to 400 too
  (checked live). The emitter's `_character_text_style` has no document to read, so it
  only names `bold` with its font, and a code run there shows weight 400 even inside a
  Light named style. A `font_family` that isn't a non-empty string is refused before any
  call (`_font_family_error`), since Docs fails the whole batch on an empty one; `null`
  clears the font where the tool allows it. Element offsets come from
  `indices.element_spans`, shared with `_collect_doc_paragraphs` and
  `content._walk_headings_and_anchor_runs`. `insert_softbreak_paragraph`'s probe
  (`_is_paragraph_start`), `_RunLooks.from_document` and `apply_theme(overwrite=True)`'s
  pass (table cells included, a table of contents' entries stepped over with
  `into_toc=False`, #1682) read the body through the same `_walk_body_items`
  (`indices._collect_doc_paragraphs`, which places an index-less cell paragraph the same
  way, `content._walk_headings_and_anchor_runs` and `style._has_unread_table` walk the
  body too): a missing `startIndex` carries the running offset forward, a missing
  `endIndex` advances it by the item's own content or, for an item with none, its own
  one-index marker, and the reconstruction matches the layout Docs gives — a table, each
  of its rows and each cell take one index for their own marker, a table of contents'
  entries start one past its own and its closing marker follows the last entry (#1636,
  #1728).

History: docs/design/module-history.md#toolsdocsstylepy
"""

import itertools
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from mcp.types import ToolAnnotations

from ...auth import INJECTED, ToolContext, execute_in_thread
from .ast import CHECKED_MARKER
from .doc_to_ast import (
    _infer_blockquote_depth,
    _list_level_indent_start,
    _quote_bar_wrapped,
    checked_stand_in,
    is_checklist_level,
    list_kind,
    one_task_list,
)
from .emitter import (
    _BLOCK_SPACING_PT,
    PARAGRAPH_GAP_PT,
    _block_indents,
    _border_width,
    _has_collapse_signature,
    _indent_style_request,
    _marker_guarded,
    list_level_indents,
)
from .emitter import weighted_font_family as _weighted_font_family
from .indices import (
    _paragraph_end,
    element_spans,
    isolated_bullet_run_wrap_requests,
    utf16_len,
)
from .invalidation import doc_invalidating
from .links import REASON_UNSAFE_SCHEME, link_refusal, storable_link_url
from .tabs import OptionalTabId, tab_scoped_context

logger = logging.getLogger(__name__)


_NAMED_STYLE_TYPES = frozenset(
    {
        "NORMAL_TEXT",
        "HEADING_1",
        "HEADING_2",
        "HEADING_3",
        "HEADING_4",
        "HEADING_5",
        "HEADING_6",
        "TITLE",
        "SUBTITLE",
    }
)


def _text_runs(para: dict) -> list[dict]:
    return [
        element["textRun"]
        for element in para.get("elements", [])
        if element.get("textRun", {}).get("content", "").strip()
    ]


def _magnitude(paragraph_style: dict, field_name: str) -> float | None:
    return paragraph_style.get(field_name, {}).get("magnitude")


def _is_block_paragraph(para: dict) -> bool:
    """Whether a NORMAL_TEXT paragraph is a block rather than body text: a quote or a
    rule (a left or bottom border), an empty line, a paragraph the emitter collapsed
    (`_has_collapse_signature`: text later added after a doc's final table takes its 1%
    line spacing, #1440), or a code block by the emitter's whole signature, since a
    paragraph merely set in Courier New is body text."""
    paragraph_style = para.get("paragraphStyle", {})
    if (
        _border_width(paragraph_style, "borderLeft")
        or _border_width(paragraph_style, "borderBottom")
        or _has_collapse_signature({"paragraph": para})
    ):
        return True
    runs = _text_runs(para)
    return not runs or (
        _magnitude(paragraph_style, "spaceAbove") == _BLOCK_SPACING_PT
        and _magnitude(paragraph_style, "spaceBelow") == _BLOCK_SPACING_PT
        and all(
            run.get("textStyle", {}).get("weightedFontFamily", {}).get("fontFamily")
            == "Courier New"
            for run in runs
        )
    )


def _is_kept_collapse(para: dict) -> bool:
    """Whether apply_theme's overwrite pass leaves a paragraph's spacing alone: one
    carrying the emitter's collapse (`_has_collapse_signature`) whose only content is its
    closing newline. Anything else in it, an inline image or text, even whitespace,
    overlaps what's around it at 1% line spacing, so it gets the theme's (PR #1647 QA
    round 2)."""
    elements = para.get("elements", [])
    only_newline = all("textRun" in element for element in elements) and "".join(
        element["textRun"].get("content", "") for element in elements
    ) in ("", "\n")
    return only_newline and _has_collapse_signature({"paragraph": para})


def _at_one_point(para: dict) -> bool:
    """Whether a paragraph's text is in the collapse's 1pt font, which a quote separator
    and the empty line before a table carry (the line after a final table doesn't)."""
    return any(
        element.get("textRun", {}).get("textStyle", {}).get("fontSize", {}).get("magnitude") == 1
        for element in para.get("elements", [])
    )


def _text_fields(run: dict) -> dict:
    ts = run.get("textStyle", {})
    fields: dict = {}
    ff = ts.get("weightedFontFamily", {}).get("fontFamily")
    if ff:
        fields["font_family"] = ff
    fs = ts.get("fontSize", {}).get("magnitude")
    if fs is not None:
        fields["font_size"] = fs
    if "bold" in ts:
        fields["bold"] = ts["bold"]
    if "italic" in ts:
        fields["italic"] = ts["italic"]
    rgb = ts.get("foregroundColor", {}).get("color", {}).get("rgbColor")
    if rgb:
        fields["color"] = {k: rgb[k] for k in ("red", "green", "blue") if k in rgb}
    return fields


def _body_style_entry(style_type: str, para: dict) -> dict:
    """The theme entry a body paragraph gives its named style. On NORMAL_TEXT, the
    spacing the emitter writes around a block or between paragraphs isn't read: that's
    what those values are on a server-written doc, and a theme carrying one would set it
    across the whole doc. A text field counts only when every run shares it: a bold
    lead-in or a code span is that run's own style, not the paragraph's.

    A paragraph carrying the emitter's collapse (`_has_collapse_signature`, of any named
    style) gives none of what the collapse wrote: not its 1% line spacing or zero
    spacing, which as a theme would overprint every line (#1440), and not a 1pt font, which
    the collapse sets on a quote separator or the empty line before a table."""
    collapsed = _has_collapse_signature({"paragraph": para})

    def spacing(field_name: str) -> float | None:
        value = _magnitude(ps, field_name)
        emitted = value in (_BLOCK_SPACING_PT, PARAGRAPH_GAP_PT)
        return None if style_type == "NORMAL_TEXT" and emitted else value

    entry: dict = {}
    ps = para.get("paragraphStyle", {})
    if not collapsed:
        if "lineSpacing" in ps:
            entry["line_spacing"] = ps["lineSpacing"]
        space_above = spacing("spaceAbove")
        if space_above is not None:
            entry["space_above"] = space_above
        space_below = spacing("spaceBelow")
        if space_below is not None:
            entry["space_below"] = space_below
    run_fields = [_text_fields(run) for run in _text_runs(para)]
    if run_fields:
        first, *rest = run_fields
        entry.update({k: v for k, v in first.items() if all(other.get(k) == v for other in rest)})
    if collapsed and entry.get("font_size") == 1:
        del entry["font_size"]
    return entry


def _read_body_styles(doc: dict) -> dict:
    """Derive a theme dict from body paragraph styles — first occurrence per named style type.

    AI-generated docs apply explicit styles to individual paragraphs and runs rather than
    setting namedStyles defaults. This function reads the actual applied styles from the body
    so the returned theme reflects what the document looks like. Subsequent paragraphs of
    the same namedStyleType with different styles are ignored (treated as intentional
    individual overrides outside the theme system).

    The first occurrence decides, explicit style or not: moving past an unstyled
    paragraph read one run's inline bold as the doc's body text (PR #1388 QA round 3).

    What the emitter writes for a block or a paragraph break isn't a theme value (PR #1388
    QA rounds 1 and 2). So NORMAL_TEXT comes from body text, not a block
    (_is_block_paragraph) or a list item whose spacing holds it to a checked one
    (_tight_list_fields), and doesn't read that spacing (_body_style_entry). Only a doc
    with no body text at all takes NORMAL_TEXT from its first such list item, whose text
    is still the doc's own, or failing that its first block with text: a code block's
    font isn't body text (PR #1945 QA round 3).

    A paragraph of any other named style carrying the emitter's collapse (text added
    after a doc's final table, then made a heading) is skipped the same way, so a later
    real paragraph of that style decides; it's that style's fallback only when there is
    none (PR #1647 QA round 1).
    """
    theme: dict = {}
    seen: set[str] = set()
    fallbacks: dict[str, dict] = {}
    list_fallbacks: dict[str, dict] = {}
    content = doc.get("body", {}).get("content", [])
    tight = _tight_list_fields(content)
    for elem in content:
        para = elem.get("paragraph")
        if not para:
            continue
        style_type = para.get("paragraphStyle", {}).get("namedStyleType")
        if style_type not in _NAMED_STYLE_TYPES or style_type in seen:
            continue
        is_block = (
            _is_block_paragraph(para)
            if style_type == "NORMAL_TEXT"
            else _has_collapse_signature({"paragraph": para})
        )
        if is_block or elem.get("startIndex", 0) in tight:
            if _text_runs(para):
                (fallbacks if is_block else list_fallbacks).setdefault(style_type, elem)
            continue
        seen.add(style_type)
        entry = _body_style_entry(style_type, para)
        if entry:
            theme[style_type] = entry
    for style_type, elem in {**fallbacks, **list_fallbacks}.items():
        if style_type not in seen:
            entry = _body_style_entry(style_type, elem["paragraph"])
            for side in tight.get(elem.get("startIndex", 0), ()):
                entry.pop("space_above" if side == "spaceAbove" else "space_below", None)
            if entry:
                theme[style_type] = entry
    return theme


def _read_named_styles(doc: dict) -> dict:
    """Read a theme dict from a doc's namedStyles defaults.

    Returns what was set via Format > Paragraph styles > Update X to match in the
    Google Docs UI. For docs where styles were applied directly to paragraphs without
    updating named styles, this will reflect Google's defaults rather than the doc's
    actual appearance — use _read_body_styles in that case.
    """
    theme: dict = {}
    for style in doc.get("namedStyles", {}).get("styles", []):
        style_type = style.get("namedStyleType")
        if style_type not in _NAMED_STYLE_TYPES:
            continue
        entry: dict = {}
        ts = style.get("textStyle", {})
        ff = ts.get("weightedFontFamily", {}).get("fontFamily")
        if ff:
            entry["font_family"] = ff
        fs = ts.get("fontSize", {}).get("magnitude")
        if fs is not None:
            entry["font_size"] = fs
        if "bold" in ts:
            entry["bold"] = ts["bold"]
        if "italic" in ts:
            entry["italic"] = ts["italic"]
        rgb = ts.get("foregroundColor", {}).get("color", {}).get("rgbColor")
        if rgb:
            entry["color"] = {k: rgb[k] for k in ("red", "green", "blue") if k in rgb}
        ps = style.get("paragraphStyle", {})
        if "lineSpacing" in ps:
            entry["line_spacing"] = ps["lineSpacing"]
        space_above = ps.get("spaceAbove", {}).get("magnitude")
        if space_above is not None:
            entry["space_above"] = space_above
        space_below = ps.get("spaceBelow", {}).get("magnitude")
        if space_below is not None:
            entry["space_below"] = space_below
        if entry:
            theme[style_type] = entry
    return theme


def _tight_list_fields(content: list[dict]) -> dict[int, set[str]]:
    """The sides of NORMAL_TEXT list items that face a checked item's stand-in (#1280),
    and of the stand-in, startIndex -> "spaceAbove"/"spaceBelow", that
    emitter._tight_between set to 0 so the list doesn't come apart there. They aren't
    the doc's own spacing, and a theme's doesn't apply there.

    Only a side that is an explicit 0 now: Docs reports one as a value with no
    magnitude, apart from an unset side (checked live). The emitter leaves a quote's
    edge its gap, and a paragraph it didn't write has no 0 there (PR #1945 QA
    round 2)."""

    tight: dict[int, set[str]] = {}
    for first, second in itertools.pairwise(content):
        paras = [e.get("paragraph") or {} for e in (first, second)]
        checked = [checked_stand_in(p) is not None for p in paras]
        if not any(checked) or not all(
            is_checked or p.get("bullet") for p, is_checked in zip(paras, checked, strict=True)
        ):
            continue
        for elem, side in ((first, "spaceBelow"), (second, "spaceAbove")):
            style = elem["paragraph"].get("paragraphStyle", {})
            is_zero = side in style and not _magnitude(style, side)
            if is_zero and style.get("namedStyleType", "NORMAL_TEXT") == "NORMAL_TEXT":
                tight.setdefault(elem.get("startIndex", 0), set()).add(side)
    return tight


def _own_paragraph_spacing_fields(doc: dict) -> set[str]:
    """The paragraph spacing fields ("spaceAbove", "spaceBelow") a doc's NORMAL_TEXT
    sets, as a theme gives them, which a paragraph gap (#1382) would override."""
    return _spacing_fields(_read_named_styles(doc).get("NORMAL_TEXT", {}))


def _spacing_fields(entry: dict, *, explicit_zero: bool = False) -> set[str]:
    """The Docs fields a theme entry's space_above/space_below name: non-zero ones, or
    with `explicit_zero` (a theme a caller passes, where 0 is a value it asked for) any
    present. Read from a doc, 0 can't be told from the default."""
    return {
        api_field
        for key, api_field in (("space_above", "spaceAbove"), ("space_below", "spaceBelow"))
        if (key in entry if explicit_zero else entry.get(key))
    }


def _clear_paragraph_gap_requests(doc: dict, theme_fields: set[str]) -> list[dict]:
    """Requests that hand NORMAL_TEXT body paragraphs carrying the emitter's paragraph
    gap (#1382) back to the named style, for a theme that sets NORMAL_TEXT spacing
    (`theme_fields`: "spaceAbove", "spaceBelow"): a value set on the paragraph beats the
    style, so the theme's spacing wouldn't reach them. Fields named, values absent,
    resets it.

    A gap beside a table (#1427) is cleared only when the theme sets that same field: a
    table takes no spacing, so a theme spaced only below its paragraphs would leave the
    paragraph after a table on its border (PR #1434 QA round 1). It's found by place, as
    the emitter writes it: spaceAbove on the paragraph right after a table, spaceBelow
    on the one before a table's empty paragraph. A 10pt spaceAbove anywhere else isn't
    the emitter's, and stays."""
    content = doc.get("body", {}).get("content", [])
    requests = []
    for i, elem in enumerate(content):
        paragraph_style = elem.get("paragraph", {}).get("paragraphStyle", {})
        if paragraph_style.get("namedStyleType") != "NORMAL_TEXT":
            continue
        fields = []
        if (
            _magnitude(paragraph_style, "spaceAbove") == PARAGRAPH_GAP_PT
            and i > 0
            and "table" in content[i - 1]
            and "spaceAbove" in theme_fields
        ):
            fields.append("spaceAbove")
        if _magnitude(paragraph_style, "spaceBelow") == PARAGRAPH_GAP_PT and (
            "spaceBelow" in theme_fields or not _precedes_table(content, i)
        ):
            fields.append("spaceBelow")
        if fields:
            requests.append(
                {
                    "updateParagraphStyle": {
                        "range": {"startIndex": elem["startIndex"], "endIndex": elem["endIndex"]},
                        "paragraphStyle": {},
                        "fields": ",".join(fields),
                    }
                }
            )
    return requests


def _precedes_table(content: list[dict], i: int) -> bool:
    """Whether body element `i` comes right before a table: next to it, or with only the
    empty paragraph Docs keeps before a table between them."""
    following = content[i + 1 : i + 3]
    if following and "table" in following[0]:
        return True
    return len(following) == 2 and "table" in following[1] and _paragraph_text(following[0]) == "\n"


def _paragraph_text(elem: dict) -> str | None:
    paragraph = elem.get("paragraph")
    if paragraph is None:
        return None
    return "".join(el.get("textRun", {}).get("content", "") for el in paragraph.get("elements", []))


def _add_or_clear_field(text_style: dict, fields: list[str], api_field: str, value: Any) -> None:
    """Docs API field-mask helper: sets `api_field` to `value` in `text_style`
    when `value` is not None, or omits the key entirely while still naming
    `api_field` in `fields` when it is — the documented way to reset a
    nested message field to its API default. Confirmed for `link` via #408:
    the API rejects an empty `Link{}` object outright ("must include at
    least one type"), since that isn't a valid `Link` value, but omitting
    the key while keeping the field-mask entry clears it correctly. `fields`
    always gains `api_field` either way, so a caller must gate on whether to
    send the request on `fields` (or its own local flag), never on whether
    `text_style` itself is non-empty — a clear-only call legitimately
    produces an empty `text_style` with a non-empty `fields` list. The
    `is not None` check is deliberate, not just "falsy" — an explicitly
    passed empty dict (`{}`) is a value, not a clear request, and would
    otherwise be silently written into `text_style` as an invalid/empty
    nested object, the exact class of bug (#408) this helper exists to
    prevent (PR #778 QA round 1, finding 1).

    Mutates `text_style`/`fields` in place and returns nothing — a
    deliberate deviation from `_text_style_and_fields`'s own
    build-and-return-a-fresh-tuple convention in this same file, chosen so
    a caller can accumulate several fields (some set, some cleared) onto
    one shared `text_style`/`fields` pair across multiple calls, the way
    `content.py`'s heading-anchor code does — a return-tuple version would
    force each caller to merge dicts/lists back together itself instead
    (PR #778 QA round 1, finding 2).

    Reused by any nullable nested-message field this shape applies to (not
    just `link`) so a future one (e.g. `foreground_color: null`) doesn't
    need to hand-roll the same omit-but-mask trick inline a third time
    (issue #448) the way both `_text_style_and_fields`'s own `link_url`
    case and `content.py`'s heading-anchor link-clearing code once did.
    """
    if value is not None:
        text_style[api_field] = value
    fields.append(api_field)


def _text_style_and_fields(style: dict) -> tuple[dict, list[str]]:
    """Build a Docs API textStyle dict + field mask from a flat style dict keyed
    by bold/italic/underline/strikethrough/font_size/font_family/foreground_color/link_url.

    Shared by style_doc_range and insert_softbreak_paragraph so both tools draw
    per-run styling from the same key vocabulary and request-building logic.
    May return an empty text_style with a non-empty fields list (a
    clear-only call, e.g. link_url=None/"") — see _add_or_clear_field's own
    docstring for why a caller must gate on `fields`, not `text_style`.

    A link_url goes through links.storable_link_url, the converter's own rule, so a
    scheme-less host target is stored over https; a caller refuses one it would
    drop with _link_url_error first (#1189, #1179).
    """
    text_style: dict = {}
    fields: list[str] = []
    for key in ("bold", "italic", "underline", "strikethrough"):
        if key in style:
            text_style[key] = style[key]
            fields.append(key)
    if "font_size" in style:
        text_style["fontSize"] = {"magnitude": style["font_size"], "unit": "PT"}
        fields.append("fontSize")
    if "font_family" in style:
        # A null font_family clears the font, so the text takes its named style's
        # (#1038); a caller checks the value with _font_family_error first.
        family = style["font_family"]
        _add_or_clear_field(
            text_style,
            fields,
            "weightedFontFamily",
            None if family is None else _weighted_font_family(family),
        )
    if "foreground_color" in style:
        text_style["foregroundColor"] = {"color": {"rgbColor": style["foreground_color"]}}
        fields.append("foregroundColor")
    if "link_url" in style:
        url = storable_link_url(style["link_url"]) if style["link_url"] else None
        _add_or_clear_field(text_style, fields, "link", {"url": url} if url else None)
    return text_style, fields


# style_doc_range's paragraph spacing keys (#1439), each with its Docs field and whether
# zero is a valid value (a 0% line spacing isn't; 0pt of space is).
_PARAGRAPH_SPACING_KEYS = (
    ("line_spacing", "lineSpacing", False),
    ("space_above", "spaceAbove", True),
    ("space_below", "spaceBelow", True),
)


def _paragraph_spacing_and_fields(style: dict) -> tuple[dict, list[str]] | str:
    """Build a paragraphStyle dict + field mask from style_doc_range's line_spacing
    (percent, 100 = single), space_above and space_below (points) keys (#1439).

    A key given as null clears that field, so the paragraph takes its named style's
    value again: the Docs API resets a field named in `fields` but absent from the
    style (checked live). Returns an error string for a value that isn't a finite
    number, a negative one, or a line_spacing of 0.
    """
    paragraph_style: dict = {}
    fields: list[str] = []
    for key, api_field, zero_ok in _PARAGRAPH_SPACING_KEYS:
        if key not in style:
            continue
        value = style[key]
        fields.append(api_field)
        if value is None:
            continue
        # NaN and infinity pass every comparison below and aren't valid JSON numbers.
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            return f"{key} must be a number or null, got {value!r}"
        if value < 0 or (value == 0 and not zero_ok):
            limit = "zero or more" if zero_ok else "greater than zero"
            return f"{key} must be {limit}, got {value!r}"
        if key == "line_spacing":
            paragraph_style[api_field] = value
        else:
            paragraph_style[api_field] = {"magnitude": value, "unit": "PT"}
    return paragraph_style, fields


def _build_named_style_requests(
    style_type: str, entry: dict, *, weight: int | None = None
) -> list[dict]:
    """Build an updateNamedStyle batchUpdate request for one named style type.

    Field mask paths use snake_case (per Docs API spec) and must include
    named_style_type. The root named_style prefix is implied by the API.
    `weight` is the weight the style shows now (`_named_style_weights`), sent with a
    font_family so the style keeps it: a font update with no weight stores 400
    (checked live, PR #1681 QA round 1).
    """
    ts: dict = {}
    ts_fields: list[str] = []
    if "font_family" in entry:
        # A font-only named style update keeps the style's own bold (checked live).
        if weight == _DEFAULT_WEIGHT or entry.get("bold") is True:
            weight = None
        ts["weightedFontFamily"] = _weighted_font_family(entry["font_family"], weight)
        ts_fields.append("text_style.weighted_font_family")
    if "font_size" in entry:
        ts["fontSize"] = {"magnitude": entry["font_size"], "unit": "PT"}
        ts_fields.append("text_style.font_size")
    if "bold" in entry:
        ts["bold"] = entry["bold"]
        ts_fields.append("text_style.bold")
    if "italic" in entry:
        ts["italic"] = entry["italic"]
        ts_fields.append("text_style.italic")
    if "color" in entry:
        ts["foregroundColor"] = {"color": {"rgbColor": entry["color"]}}
        ts_fields.append("text_style.foreground_color")

    ps: dict = {}
    ps_fields: list[str] = []
    if "line_spacing" in entry:
        ps["lineSpacing"] = entry["line_spacing"]
        ps_fields.append("paragraph_style.line_spacing")
    if "space_above" in entry:
        ps["spaceAbove"] = {"magnitude": entry["space_above"], "unit": "PT"}
        ps_fields.append("paragraph_style.space_above")
    if "space_below" in entry:
        ps["spaceBelow"] = {"magnitude": entry["space_below"], "unit": "PT"}
        ps_fields.append("paragraph_style.space_below")

    all_fields = ts_fields + ps_fields
    if not all_fields:
        return []

    # named_style_type must always be present in the field mask
    named_style: dict = {"namedStyleType": style_type}
    if ts:
        named_style["textStyle"] = ts
    if ps:
        named_style["paragraphStyle"] = ps

    return [
        {
            "updateNamedStyle": {
                "namedStyle": named_style,
                "fields": "named_style_type," + ",".join(all_fields),
            }
        }
    ]


def _quoted_table_element(elem: dict) -> dict:
    """The body element holding the table a quote-bar wrapper (#1122) holds, recognized
    by the whole signature `doc_to_ast._quote_bar_wrapped` reads; `elem` itself when it
    isn't one."""
    if _quote_bar_wrapped(elem["table"]) is None:
        return elem
    cell = elem["table"]["tableRows"][0]["tableCells"][0]
    return next(item for item in cell.get("content", []) if "table" in item)


def _walk_body_items(
    items: list,
    start: int,
    on_paragraph: Callable[[dict, int, int], None],
    *,
    into_toc: bool = True,
) -> int:
    """Walk body content items in document order — a table's cells, nested
    tables included, and a table of contents' entries too — calling
    `on_paragraph(item, item_start, item_end)` for each paragraph-bearing item
    with its worked-out span. Returns the offset after the last item walked.

    The walk both `insert_softbreak_paragraph`'s paragraph-start probe
    (`_is_paragraph_start`) and `_RunLooks.from_document`'s read share, so the
    two can't disagree about where a paragraph starts (#1636) — the probe
    picks the character the bold/weight read must look at, so a disagreement
    skips the bold restore. An item's own startIndex is trusted when present;
    a missing one carries the running offset forward (#1606), and a missing
    endIndex advances the walk by the item's own content — a paragraph by its
    last element's end, a table by its last cell plus its own closing
    marker, a table of contents past its closing marker — or by the item's own
    one-index marker when it has no
    content to walk, so the next item never reuses its start (#1636, #1728).
    A paragraph with no elements — `{}` and `{"elements": []}` alike — isn't
    a paragraph start: nothing in it carries a style a probe could read, and
    the item still advances the walk by its own endIndex or marker (#1740).
    The reconstruction matches the layout Docs really gives: a table, each of
    its rows and each cell take one index for their own structural marker and
    the content starts one past it — a 1x2 index-less table at 1 reads its
    paragraphs at 4 and 7, where Docs has them (#1728) — a row's or cell's
    own startIndex and endIndex are trusted the same way when present (#1740),
    and the table's own
    closing marker follows its last cell, one past the last cell's endIndex,
    where Docs puts the item after it. A table of
    contents' entries begin one past the TOC's own marker, and its closing
    marker follows the last entry. Real API output only ever lacks indices on
    a document's first element, so the reconstruction paths are for
    consistency on shapes the API doesn't produce.

    With `into_toc=False` a table of contents' entries are stepped over, never
    passed to `on_paragraph` (apply_theme's overwrite pass, #1682)."""
    offset = start
    for item in items or []:
        item_start = item.get("startIndex", offset)
        item_end = item.get("endIndex")
        para = item.get("paragraph")
        if para and para.get("elements"):
            if item_end is None:
                item_end = _paragraph_end(para, item_start)
            on_paragraph(item, item_start, item_end)
        table = item.get("table")
        if table is not None:
            cell_offset = item_start + 1
            for row in table.get("tableRows") or []:
                cell_offset = row.get("startIndex", cell_offset) + 1
                for cell in row.get("tableCells") or []:
                    cell_start = cell.get("startIndex", cell_offset)
                    cell_offset = _walk_body_items(
                        cell.get("content") or [], cell_start + 1, on_paragraph, into_toc=into_toc
                    )
                    if cell.get("endIndex") is not None:
                        cell_offset = cell["endIndex"]
                if row.get("endIndex") is not None:
                    cell_offset = row["endIndex"]
            if item_end is None:
                item_end = cell_offset + 1
        toc = item.get("tableOfContents")
        if toc is not None:
            toc_end = (
                _walk_body_items(
                    toc.get("content") or [],
                    item_start + 1,
                    on_paragraph if into_toc else lambda *_: None,
                )
                + 1
            )
            if item_end is None:
                item_end = toc_end
        offset = item_end if item_end is not None else item_start + 1
    return offset


def _is_paragraph_start(doc: dict, index: int) -> bool:
    """Whether index is a paragraph's first index — the position right after
    the previous paragraph's newline, at the start of a paragraph's own text.
    #1584: Docs styles text inserted at such an index from the character
    after index (the paragraph's own first character), not from the newline
    before it, so a style-inheritance read must probe there instead. Walks
    table cells and a table of contents' entries through `_walk_body_items`,
    the same walk `_RunLooks.from_document` reads, so the probe and the read
    can't disagree; `_walk_body_items`'s own docstring describes the layout an
    index-less item gets (#1606, #1636, #1728), including what the walk calls
    an empty paragraph (#1740)."""
    found = False

    def on_paragraph(item: dict, item_start: int, item_end: int) -> None:
        nonlocal found
        if item_start == index:
            found = True

    _walk_body_items((doc.get("body") or {}).get("content") or [], 1, on_paragraph)
    return found


# The ParagraphElement kinds that carry their own `textStyle` (Docs API v1;
# tests/test_docs_style.py pins this against the discovery document). Checked
# live for seven of them (inlineObjectElement, footnoteReference, pageBreak,
# person, dateElement, richLink, dropdown): Docs styles text inserted beside
# each from its bold, and a font request with no bold clears that bold (#1635,
# PR #1655). autoText, columnBreak and horizontalRule are assumed to behave the
# same from the schema alone, since no request inserts them.
_STYLED_ELEMENT_KINDS = (
    "textRun",
    "inlineObjectElement",
    "person",
    "richLink",
    "autoText",
    "footnoteReference",
    "dateElement",
    "dropdown",
    "pageBreak",
    "columnBreak",
    "horizontalRule",
)


def _element_spans(para: dict, para_start: int) -> list[tuple[int, int, dict | None]]:
    """Each ParagraphElement of `para` as (start, end, the element's styled payload, or
    None for a kind with no `textStyle` of its own, `_STYLED_ELEMENT_KINDS`). Offsets
    come from indices.element_spans, the one place a missing startIndex or endIndex is
    worked out (#1289 item 7)."""
    return [
        (
            start,
            end,
            next(
                (element[k] for k in _STYLED_ELEMENT_KINDS if isinstance(element.get(k), dict)),
                None,
            ),
        )
        for start, end, element in element_spans(para, para_start)
    ]


def _font_family_error(value: Any, *, nullable: bool) -> str | None:
    """Why `value` can't be a font_family, or None when it can (#1038). Docs refuses an
    empty or missing fontFamily with a 400 that fails the whole batchUpdate (checked
    live), so it's caught before any call. None clears the font where `nullable`."""
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not value.strip():
        allowed = "a non-empty string or null" if nullable else "a non-empty string"
        return f"font_family must be {allowed}, got {value!r}"
    return None


def _link_url_error(value: Any) -> str | None:
    """Why `value` can't be a link_url, or None when it can. Null or "" clears the
    link. Anything else must be a target links.storable_link_url stores: the
    converter writes a refused one as plain text, but here the caller named this one
    link, so the call is refused before any request rather than reporting a link
    that wasn't set (#1189, #1179; Docs would store a scheme-less target as
    "http://./x")."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        return f"link_url must be a string or null, got {value!r}"
    if value.strip().startswith("#"):
        # The converter keeps "#slug" only because its anchor pass resolves it after
        # the write; nothing here does, and Docs stores it as a link to nowhere
        # (checked live, PR #1692 QA round 1).
        return (
            f"link_url {value!r} is a #heading anchor, which this tool doesn't resolve; "
            "link to the heading's URL instead (…/edit?tab=<tabId>#heading=<headingId>, "
            "with the tab and headingId from get_doc_structure; t.0 when it reports no tabId)"
        )
    reason = link_refusal(value)
    if reason == REASON_UNSAFE_SCHEME:
        return (
            f"link_url {value!r} uses a javascript:, vbscript: or data: scheme, "
            "which isn't stored as a link"
        )
    if reason is not None:
        return (
            f"link_url {value!r} has no URL scheme, so Docs can't store it as a "
            "working link; give an absolute URL such as https://example.com/page"
        )
    return None


_BORDER_SIDES = ("top", "right", "bottom", "left")


def _cell_border_styles(spec: dict, label: str) -> dict[str, dict] | str:
    """The `TableCellBorder` each edge of a cell gets from `spec`, keyed by side, or
    why it can't be sent. Shared by `style_doc_table_cells` (a cell dict) and
    `apply_theme` (its "table" entry).

    An edge with a `border_<side>` dict takes each field it leaves out from the
    uniform `border_color`/`border_width`/`border_dash_style`; an edge without one
    takes the uniform border, if any of those keys is given, else is left out.

    Docs refuses a border with no color as "transparent", even at width 0, and tells
    the caller to "make its width 0", and one with no width as "Unsupported dimension
    unit" (both checked live, #1789). Neither names what's missing, so an edge that
    would go without either is refused here, before any call, naming the keys.

    A key whose value is null counts as left out, in the uniform keys and in a
    `border_<side>` dict: sent as given, a null color stored a black border and a
    null width a 0-width one (checked live, PR #1794 QA round 1).
    """
    color = spec.get("border_color")
    width = spec.get("border_width")
    dash_style = spec.get("border_dash_style")
    uniform: dict | None = None
    if color is not None or width is not None or dash_style is not None:
        uniform = {}
        if color is not None:
            uniform["color"] = {"color": {"rgbColor": color}}
        if width is not None:
            uniform["width"] = {"magnitude": width, "unit": "PT"}
        uniform["dashStyle"] = dash_style if dash_style is not None else "SOLID"

    borders: dict[str, dict] = {}
    for side in _BORDER_SIDES:
        edge_key = f"border_{side}"
        if edge_key not in spec:
            if uniform is not None:
                borders[side] = uniform
            continue
        edge_spec = spec[edge_key]
        if not isinstance(edge_spec, dict):
            return (
                f"{label}'{edge_key}' must be a dict with optional "
                f"'color'/'width'/'dash_style' keys, got {type(edge_spec).__name__}"
            )
        border: dict = {}
        if edge_spec.get("color") is not None:
            border["color"] = {"color": {"rgbColor": edge_spec["color"]}}
        elif uniform is not None and "color" in uniform:
            border["color"] = uniform["color"]
        if edge_spec.get("width") is not None:
            border["width"] = {"magnitude": edge_spec["width"], "unit": "PT"}
        elif uniform is not None and "width" in uniform:
            border["width"] = uniform["width"]
        if edge_spec.get("dash_style") is not None:
            border["dashStyle"] = edge_spec["dash_style"]
        elif uniform is not None:
            border["dashStyle"] = uniform["dashStyle"]
        else:
            border["dashStyle"] = "SOLID"
        borders[side] = border

    problems = []
    for field, uniform_key in (("color", "border_color"), ("width", "border_width")):
        sides = [side for side in _BORDER_SIDES if side in borders and field not in borders[side]]
        if sides:
            edges = sides[0] if len(sides) == 1 else f"{', '.join(sides[:-1])} and {sides[-1]}"
            problems.append(
                f"the {edges} border{'s' if len(sides) > 1 else ''} would be sent with no "
                f"{field}: give {uniform_key}, or '{field}' in border_<side>"
            )
    if problems:
        return (
            f"{label}{'; '.join(problems)}. Docs refuses a table cell border without "
            "both a color and a width; to hide a border, give border_width 0 with a "
            "border_color"
        )
    return borders


# The weight Docs gives text when nothing sets one, and what a font request sends
# when it names none.
_DEFAULT_WEIGHT = 400


def _named_style_weights(doc: dict) -> dict[str, int]:
    """The font weight each named style gives its text: its own, else NORMAL_TEXT's,
    else 400. A named style's text style inherits from NORMAL_TEXT's (the Docs API's
    TextStyle reference), and a run with no weight of its own takes its paragraph's
    named style's (#1338, PR #1681 QA round 1)."""
    own: dict[str, int] = {}
    for style in (doc.get("namedStyles") or {}).get("styles") or []:
        weight = ((style.get("textStyle") or {}).get("weightedFontFamily") or {}).get("weight")
        if weight is not None:
            own[style.get("namedStyleType")] = weight
    normal = own.get("NORMAL_TEXT", _DEFAULT_WEIGHT)
    return {name: own.get(name, normal) for name in _NAMED_STYLE_TYPES}


@dataclass(frozen=True)
class _Look:
    """A span of text's bold and font weight: `bold` and `weight` are the span's own
    (None when it has none), `inherited` the weight its paragraph's named style gives
    it, which it shows when it has no weight of its own."""

    start: int
    end: int
    bold: bool | None = None
    weight: int | None = None
    inherited: int = _DEFAULT_WEIGHT

    @property
    def shown_weight(self) -> int:
        return self.inherited if self.weight is None else self.weight


class _RunLooks:
    """Every styled element's bold and weight, read from a document, kept up to date
    as the requests built from it would change them, so a font request later in the same
    batch keeps what the earlier ones left (#1273 review, #1338).

    Docs ties a font change to bold and weight (checked live): a `weightedFontFamily`
    update sends weight 400 unless it names one, whether the weight was the run's own
    or its named style's, takes away a run's own `bold: true`, and writes `bold: false`
    over bold the run takes from its named style (#1300). Setting `bold: true` also
    stores weight 400 over a run's own weight."""

    def __init__(
        self,
        looks: list[_Look],
        paragraphs: list[tuple[int, int, str]],
        named_weights: dict[str, int] | None = None,
    ):
        """`paragraphs` holds each paragraph's [start, end) and named style type."""
        self._looks = looks
        self._paragraphs = paragraphs
        self._named_weights = named_weights or {}

    @classmethod
    def from_document(cls, doc: dict) -> "_RunLooks":
        """Walk the body, table cells (#1289 item 4) and a table of contents'
        entries (#1289 item 6) through `_walk_body_items` — the same walk
        `_is_paragraph_start` probes, so the read and the probe can't disagree
        about where a paragraph starts (#1636). `_walk_body_items`'s own
        docstring describes the layout an index-less item gets (#1636, #1728)
        and what the walk calls an empty paragraph (#1740)."""
        named_weights = _named_style_weights(doc)
        looks: list[_Look] = []
        paragraphs: list[tuple[int, int, str]] = []

        def on_paragraph(item: dict, item_start: int, item_end: int) -> None:
            para = item["paragraph"]
            style_type = (para.get("paragraphStyle") or {}).get("namedStyleType", "NORMAL_TEXT")
            paragraphs.append((item_start, item_end, style_type))
            inherited = named_weights.get(style_type, named_weights["NORMAL_TEXT"])
            for run_start, run_end, payload in _element_spans(para, item_start):
                if payload is None or run_end <= run_start:
                    continue
                text_style = payload.get("textStyle") or {}
                weight = (text_style.get("weightedFontFamily") or {}).get("weight")
                looks.append(_Look(run_start, run_end, text_style.get("bold"), weight, inherited))

        _walk_body_items((doc.get("body") or {}).get("content") or [], 1, on_paragraph)
        looks.sort(key=lambda look: look.start)
        return cls(looks, paragraphs, named_weights)

    def named_weight(self, style_type: str) -> int:
        return self._named_weights.get(style_type, _DEFAULT_WEIGHT)

    def at(self, index: int) -> _Look:
        """The look of the character at `index`."""
        for look in self._looks:
            if look.start <= index < look.end:
                return look
        return _Look(index, index + 1, inherited=self.named_weight("NORMAL_TEXT"))

    def within(self, start: int, end: int) -> list[_Look]:
        """The looks inside [start, end), clipped to it."""
        return [
            replace(look, start=max(look.start, start), end=min(look.end, end))
            for look in self._looks
            if look.end > start and look.start < end
        ]

    def _update(self, start: int, end: int, change: Callable[[_Look], _Look]) -> None:
        """Apply `change` to the looks over [start, end), splitting them at its edges."""
        out: list[_Look] = []
        for look in self._looks:
            if look.end <= start or look.start >= end:
                out.append(look)
                continue
            if look.start < start:
                out.append(replace(look, end=start))
            out.append(change(replace(look, start=max(look.start, start), end=min(look.end, end))))
            if look.end > end:
                out.append(replace(look, start=end))
        self._looks = out

    def set_bold(self, start: int, end: int, bold: bool | None) -> None:
        def change(look: _Look) -> _Look:
            if bold and look.weight is not None:
                return replace(look, bold=True, weight=_DEFAULT_WEIGHT)
            return replace(look, bold=bold)

        self._update(start, end, change)

    def clear_font(self, start: int, end: int) -> None:
        """A cleared font takes its named style's family and weight."""
        self._update(start, end, lambda look: replace(look, weight=None))

    def style_at(self, index: int) -> str:
        """The named style type of the paragraph holding `index`."""
        for p_start, p_end, style_type in self._paragraphs:
            if p_start <= index < p_end:
                return style_type
        return "NORMAL_TEXT"

    def set_named_style(self, start: int, end: int, style_type: str) -> None:
        """An updateParagraphStyle setting `style_type` over every paragraph the range
        touches. Its runs then show that style's weight. A paragraph already in that
        style also loses every run's own text style, bold and weight included; one
        changed to another style keeps them (both checked live, PR #1681 QA round 2)."""
        inherited = self.named_weight(style_type)
        paragraphs = []
        for p_start, p_end, current in self._paragraphs:
            if p_end > start and p_start < end:
                if current == style_type:
                    self._update(
                        p_start,
                        p_end,
                        lambda look: replace(look, bold=None, weight=None, inherited=inherited),
                    )
                else:
                    self._update(p_start, p_end, lambda look: replace(look, inherited=inherited))
                current = style_type
            paragraphs.append((p_start, p_end, current))
        self._paragraphs = paragraphs


def _font_family_requests(
    rng: dict[str, int], text_style: dict, fields: list[str], looks: list[_Look]
) -> list[dict]:
    """The updateTextStyle requests that set `text_style` (which sets a font) over `rng`
    and leave each run's bold and weight as `looks` has them (#1038, #1273, #1300).

    The first request sets the range's style, and unless the style sets bold it also
    clears bold, so text whose bold comes from its named style keeps inheriting it:
    without the clear, Docs writes `bold: false` there. Then each run with a bold of
    its own, or a weight other than 400 (its own or its named style's), gets them back
    in one request, after the first, in the same batch. A bold run's weight isn't sent,
    since Docs stores 400 under `bold: true`. Adjacent runs that need the same request
    share one."""
    family = text_style["weightedFontFamily"]["fontFamily"]
    sets_bold = "bold" in fields
    base_fields = fields if sets_bold else [*fields, "bold"]
    requests = [
        {
            "updateTextStyle": {
                "range": rng,
                "textStyle": text_style,
                "fields": ",".join(base_fields),
            }
        }
    ]
    corrections: list[tuple[int, int, dict, str]] = []
    for look in looks:
        bold = text_style.get("bold") if sets_bold else look.bold
        weight = None if bold is True or look.shown_weight == _DEFAULT_WEIGHT else look.shown_weight
        if weight is None and (sets_bold or look.bold is None):
            continue
        style: dict = {}
        style_fields: list[str] = []
        if weight is not None:
            style["weightedFontFamily"] = _weighted_font_family(family, weight)
            style_fields.append("weightedFontFamily")
        _add_or_clear_field(style, style_fields, "bold", bold)
        mask = ",".join(style_fields)
        if (
            corrections
            and corrections[-1][1] == look.start
            and corrections[-1][2:] == (style, mask)
        ):
            corrections[-1] = (corrections[-1][0], look.end, style, mask)
        else:
            corrections.append((look.start, look.end, style, mask))
    requests.extend(
        {
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "textStyle": style,
                "fields": mask,
            }
        }
        for start, end, style, mask in corrections
    )
    return requests


# The named styles' weights, all a read for _named_style_weights needs.
_NAMED_STYLE_WEIGHT_FIELDS = "namedStyles(styles(namedStyleType,textStyle/weightedFontFamily))"


def _run_look_fields(table_depth: int = 4) -> str:
    """The fields mask for a read that only feeds `_RunLooks` (#1289 item 2): each
    structural element's range, each paragraph's named style, each element's range and
    own textStyle (never a run's text), the named styles' weights, and the revision the
    read saw. Tables nest up to `table_depth` deep (the emitter writes a quoted table
    inside a one-cell wrapper, so two levels are ordinary); a table past that reads only
    its `rows`, which `_has_unread_table` notices. A table of contents sits only in the
    body and holds paragraphs."""
    kinds = ",".join(f"{k}/textStyle" for k in _STYLED_ELEMENT_KINDS)
    paragraph = f"paragraph(paragraphStyle/namedStyleType,elements(startIndex,endIndex,{kinds}))"

    def content(depth: int) -> str:
        parts = f"startIndex,endIndex,{paragraph}"
        if depth:
            return parts + f",table/tableRows/tableCells/content({content(depth - 1)})"
        return parts + ",table/rows"

    toc = f"tableOfContents/content({content(0)})"
    return f"revisionId,{_NAMED_STYLE_WEIGHT_FIELDS},body/content({content(table_depth)},{toc})"


_RUN_LOOK_FIELDS = _run_look_fields()


def _has_unread_table(doc: dict) -> bool:
    """Whether a masked read left out a table's rows: a table nested deeper than
    `_RUN_LOOK_FIELDS` reads (PR #1681 QA round 1)."""

    def _walk(items: list) -> bool:
        for item in items or []:
            table = item.get("table")
            if table is not None:
                if "tableRows" not in table:
                    return True
                for row in table["tableRows"] or []:
                    for cell in row.get("tableCells") or []:
                        if _walk(cell.get("content") or []):
                            return True
        return False

    return _walk((doc.get("body") or {}).get("content") or [])


# Docs' answer to a batchUpdate whose writeControl.requiredRevisionId is no longer the
# document's latest revision (checked live: a 400 naming the revision ID).
_STALE_REVISION_TEXT = "does not match the latest revision"


def _write_error(error: Exception, guarded: bool) -> str:
    """A batchUpdate's error for the caller. When the batch was built from a read and
    sent with its revision (#1289 item 1), a stale revision means nothing was applied
    and the call can just be made again."""
    if guarded and _STALE_REVISION_TEXT in str(error):
        return (
            "the document changed after this call read it, and the edit was built from "
            "that read, so nothing was applied; call again"
        )
    return str(error)


async def _read_for_run_looks(docs_service, doc_id: str) -> dict:
    """The document as `_RunLooks` reads it: masked to `_RUN_LOOK_FIELDS`, or read whole
    when the mask left out a deeply nested table's rows."""
    doc = await execute_in_thread(
        docs_service.documents().get(documentId=doc_id, fields=_RUN_LOOK_FIELDS).execute,
        docs_service,
    )
    if _has_unread_table(doc):
        doc = await execute_in_thread(
            docs_service.documents().get(documentId=doc_id).execute,
            docs_service,
        )
    return doc


_BULLET_PRESET = "BULLET_DISC_CIRCLE_SQUARE"
_NUMBERED_PRESET = "NUMBERED_DECIMAL_ALPHA_ROMAN"
_CHECKLIST_PRESET = "BULLET_CHECKBOX"
_LIST_SIGNATURE_FIELDS = (
    "glyphSymbol",
    "glyphType",
    "glyphFormat",
    "startNumber",
    "bulletAlignment",
)


def _preset_level_signature(preset: str, level: int) -> dict:
    """The fields createParagraphBullets gives nesting level `level` of a list made
    with `preset`, one of the two this module writes (read live, PR #1662 QA round 1),
    indents aside (`list_level_indents`)."""
    if preset == _BULLET_PRESET:
        glyph = {"glyphSymbol": "●○■"[level % 3], "glyphFormat": f"%{level}"}
    else:
        glyph_type = ("DECIMAL", "ALPHA", "ROMAN")[level % 3]
        glyph = {"glyphType": glyph_type, "glyphFormat": f"%{level}."}
    alignment = "END" if glyph.get("glyphType") == "ROMAN" else "START"
    return {**glyph, "startNumber": 1, "bulletAlignment": alignment}


def _exact_preset(list_entry: dict) -> str | None:
    """The preset `list_entry` (a doc's `lists` entry) was made with, when every level
    matches one of the two presets this module writes exactly, glyphs, numbering and
    indents alike, else None. A list nested inside an item can be taken back out only
    with a preset that remakes it as it was: a checklist, arrow glyphs or a custom
    start number would come back as one of the two (PR #1662 QA round 1)."""
    levels = list_entry.get("listProperties", {}).get("nestingLevels", [])
    if not levels:
        return None
    for preset in (_BULLET_PRESET, _NUMBERED_PRESET):
        if all(
            {f: props.get(f) for f in _LIST_SIGNATURE_FIELDS}
            == {f: _preset_level_signature(preset, level).get(f) for f in _LIST_SIGNATURE_FIELDS}
            and (_magnitude(props, "indentFirstLine"), _magnitude(props, "indentStart"))
            == list_level_indents(level)
            for level, props in enumerate(levels)
        ):
            return preset
    return None


def _leading_tab_count(para: dict) -> int:
    """How many tabs open paragraph `para`: the tabs of its text runs from its start,
    up to its first other character or non-text element. createParagraphBullets reads
    those as depth and consumes them. A tab after an opening inline image it neither
    counts nor consumes (checked live, PR #1665 QA round 1), so it isn't one."""
    count = 0
    for element in para.get("elements") or []:
        content = (element.get("textRun") or {}).get("content")
        if content is None:
            break
        stripped = content.lstrip("\t")
        count += len(content) - len(stripped)
        if stripped:
            break
    return count


def _body_paragraphs(doc: dict) -> list[dict]:
    """The body's top-level paragraphs in order, each with its range, bullet, quote
    depth, indents, the text indent its list gives each level up to its own
    (`text_indents`, from the doc's `lists` map as doc_to_ast reads it), its list's
    exact preset, its list's kind (`kind`, `doc_to_ast.list_kind`), whether it opens with a tab and with how many (`_leading_tab_count`),
    the text style its named style gives it (`named_text_style`), and the range
    and own text style of each element that has one (`styled`). All of it is read here, from
    the document as fetched, since every request after the bullet delete moves the
    indents (#1090).

    A quote needs a left border with a width: Docs keeps the key when a border is set
    to width 0 (checked live). An unlisted quoted paragraph inside a list item counts
    its quote from the item's text indent, since its own indent holds that too
    (`_inside_quote_depth`).

    A checked task item's stand-in (#1280) has no bullet, but is an item here too: `kind`
    is "checked" and `checked_level` its list level (None for any other paragraph), with
    the text indents and quote depth of that level."""
    doc_lists = doc.get("lists", {})
    named_text_styles = {
        s.get("namedStyleType"): s.get("textStyle") or {}
        for s in (doc.get("namedStyles") or {}).get("styles") or []
    }
    paragraphs: list[dict] = []
    for elem in doc.get("body", {}).get("content", []):
        if "paragraph" not in elem:
            continue
        para = elem["paragraph"]
        style = para.get("paragraphStyle", {})
        bullet = para.get("bullet")
        leading_tabs = _leading_tab_count(para)
        text_indents: list[float] = []
        preset = None
        if bullet:
            entry = doc_lists.get(bullet.get("listId"), {})
            levels = entry.get("listProperties", {}).get("nestingLevels", [])
            preset = _exact_preset(entry)
            for level in range(bullet.get("nestingLevel", 0) + 1):
                props = levels[level] if level < len(levels) else None
                text_indents.append(_list_level_indent_start({"nestingLevel": level}, props))
        quoted = _border_width(style, "borderLeft") > 0
        stand_in = checked_stand_in(para)
        if stand_in:
            text_indents = [list_level_indents(level)[1] for level in range(stand_in[0] + 1)]
        paragraph = {
            "start": elem.get("startIndex", 0),
            "end": elem.get("endIndex", 0),
            "bullet": bullet,
            "preset": preset,
            "kind": "checked" if stand_in else list_kind(bullet, doc) if bullet else None,
            "checked_level": stand_in[0] if stand_in else None,
            "text_indents": text_indents,
            "quoted": quoted,
            "quote_depth": stand_in[1] if stand_in else 0,
            "indents": (
                _magnitude(style, "indentFirstLine") or 0,
                _magnitude(style, "indentStart") or 0,
            ),
            # Where its first text is, past an image or chip it opens with.
            "text_start": next(
                (
                    lo
                    for lo, _, element in element_spans(para, elem.get("startIndex", 0))
                    if (element.get("textRun") or {}).get("content")
                ),
                elem.get("startIndex", 0),
            ),
            "leading_tab": bool(leading_tabs),
            "leading_tabs": leading_tabs,
            # The text style its named style gives it, over NORMAL_TEXT's, which every
            # other named style inherits from.
            "named_text_style": {
                **named_text_styles.get("NORMAL_TEXT", {}),
                **named_text_styles.get(style.get("namedStyleType", "NORMAL_TEXT"), {}),
            },
            "styled": [
                (lo, hi, run.get("textStyle") or {})
                for lo, hi, run in _element_spans(para, elem.get("startIndex", 0))
                if run is not None
            ],
            "style": style,
        }
        if quoted and bullet:
            paragraph["quote_depth"] = _infer_blockquote_depth(style, text_indents[-1])
        paragraphs.append(paragraph)
    # An unlisted one goes second, since it can read its quote from an item before it.
    for i, paragraph in enumerate(paragraphs):
        if paragraph["quoted"] and not _is_item(paragraph):
            depth = _inside_quote_depth(paragraphs, i)
            if depth is None:
                depth = _infer_blockquote_depth(paragraph["style"], 0)
            paragraph["quote_depth"] = depth
    return paragraphs


def _inside_quote_depth(paragraphs: list[dict], i: int) -> int | None:
    """The quote depth of unlisted quoted paragraph `i` when it reads as a block inside
    the list item it follows (through touching unlisted paragraphs), else None. A
    checked item's stand-in is an item here (`_is_item`). As
    doc_to_ast._ListItemContext reads a quote at an item's text indent, it's inside
    only when the list goes on after it (PR #1662 QA round 2: `- A` / `> x` is a quote
    after the list, not a block in A): the next touching listed paragraph past the
    blocks inside the same item is in a list open at the item or goes on with one
    (`one_task_list`), or is nested in an item still open."""
    item = None
    open_lists: set = set()
    # The kind of the list open at each level, the nearest item of each.
    open_kinds: dict[int, Any] = {}
    for j in range(i - 1, -1, -1):
        if paragraphs[j]["end"] != paragraphs[j + 1]["start"]:
            break
        if _is_item(paragraphs[j]):
            if item is None:
                item = paragraphs[j]
            if paragraphs[j]["bullet"]:
                open_lists.add(paragraphs[j]["bullet"].get("listId"))
            level = _nesting_level(paragraphs[j])
            if all(level < seen for seen in open_kinds):
                open_kinds[level] = paragraphs[j]["kind"]
        elif item is not None and _block_quote_depth(paragraphs[j], item) is None:
            break
    if item is None:
        return None
    depth = _block_quote_depth(paragraphs[i], item)
    if depth is None:
        return None
    for k in range(i + 1, len(paragraphs)):
        if paragraphs[k - 1]["end"] != paragraphs[k]["start"]:
            return None
        after = paragraphs[k]
        if _is_item(after):
            level = _nesting_level(after)
            continues = (
                level > _nesting_level(item)
                or (after["bullet"] or {}).get("listId") in open_lists
                or one_task_list(open_kinds.get(level), after["kind"])
                or any(open_level < level for open_level in open_kinds)
            )
            return depth if continues else None
        if _block_quote_depth(after, item) is None:
            return None
    return None


def _is_item(paragraph: dict) -> bool:
    """A listed paragraph, or a checked task item's stand-in (#1280)."""
    return bool(paragraph["bullet"]) or paragraph["checked_level"] is not None


def _nesting_level(paragraph: dict) -> int:
    if paragraph["checked_level"] is not None:
        return paragraph["checked_level"]
    return (paragraph["bullet"] or {}).get("nestingLevel", 0)


def _block_quote_depth(block: dict, item: dict) -> int | None:
    """The quote depth unlisted paragraph `block` has as a block inside list item
    `item` (#1094), or None when it doesn't read as one. As doc_to_ast._ListItemContext
    reads one: both lines at the text indent of the item's level or a shallower one,
    plus 36pt per quote level, the item's own and any the block adds (PR #1662 QA round
    2). The deepest level that matches wins, as there: a shallower one would count the
    levels between as quotes (PR #1662 QA round 3). A quoted block has at least one; an
    unquoted one is at the text indent plus the item's quote exactly. Its text mustn't
    open with a tab, which createParagraphBullets would consume as depth."""
    first_line, start = block["indents"]
    if block["leading_tab"] or first_line != start:
        return None
    step = _block_indents(1)[1]
    for indent in reversed(item["text_indents"]):
        quote_levels, remainder = divmod(start - indent, step)
        if remainder or quote_levels < item["quote_depth"]:
            continue
        if block["quoted"] and quote_levels >= 1:
            return int(quote_levels)
        if not block["quoted"] and quote_levels == item["quote_depth"]:
            return 0
    return None


def _in_item(block: dict, item: dict) -> bool:
    """Whether unlisted paragraph `block` reads as a block inside list item `item`."""
    return _block_quote_depth(block, item) is not None


def _inside_item(paragraphs: list[dict], gap: list[int], parent: dict) -> bool:
    """Whether every paragraph of `gap` (indices, in document order) sits inside list
    item `parent`, the item just before them: a paragraph of a list nested deeper than
    `parent` whose preset can remake it (`_exact_preset`), or an unlisted block inside
    the listed paragraph just before it, `parent` or a nested one (PR #1662 QA round 1:
    a block in a nested item)."""
    holder = parent
    for g in gap:
        paragraph = paragraphs[g]
        if paragraph["bullet"]:
            if paragraph["preset"] is None or _nesting_level(paragraph) <= _nesting_level(parent):
                return False
            holder = paragraph
        elif not _in_item(paragraph, holder):
            return False
    return True


def _list_reach(paragraphs: list[dict], i: int, step: int) -> list[tuple[int, str, int]]:
    """The paragraphs of paragraph `i`'s list reached from it in direction `step` (+1
    or -1), each as (index, role, the index of the item of `i`'s list it's inside, or
    its own). Its own list's items ("item") are reached through touching paragraphs.
    So is a run of other paragraphs between two of its items (#1288) when every one of
    them is inside the item before it (`_inside_item`), which Docs numbers past: a
    paragraph of a list nested deeper than that item ("nested"; the converter writes
    `1. A` / `- a1` / `2. B` as one numbered list with a bullet list inside), or an
    unlisted block inside it ("block", #1094). The walk stops at a table, or at a run
    that isn't inside the item before it."""
    list_id = paragraphs[i]["bullet"].get("listId")
    reached: list[tuple[int, str, int]] = []
    gap: list[int] = []
    last_item = i
    j = i
    while 0 <= j + step < len(paragraphs):
        k = j + step
        before, after = (
            (paragraphs[j], paragraphs[k]) if step > 0 else (paragraphs[k], paragraphs[j])
        )
        if before["end"] != after["start"]:
            break
        bullet = paragraphs[k]["bullet"]
        if bullet and bullet.get("listId") == list_id:
            # The item a gap is inside is the one before it in the document.
            parent = last_item if step > 0 else k
            in_order = sorted(gap)
            if not _inside_item(paragraphs, in_order, paragraphs[parent]):
                break
            reached.extend(
                (g, "nested" if paragraphs[g]["bullet"] else "block", parent) for g in in_order
            )
            reached.append((k, "item", k))
            gap = []
            last_item = k
        elif bullet or paragraphs[k]["indents"][1] > 0:
            gap.append(k)
        else:
            break
        j = k
    return reached


def _zero_indent_request(start: int, end: int) -> dict:
    """deleteParagraphBullets leaves a level-N item indented 36pt * N, and
    createParagraphBullets counts that indent as depth on top of the inserted tabs,
    so re-bulleting an already-listed paragraph compounded its level (#1069,
    confirmed live). Zeroing both indents first lets the tabs alone set the level."""
    return {
        "updateParagraphStyle": {
            "range": {"startIndex": start, "endIndex": end},
            "paragraphStyle": {
                "indentStart": {"magnitude": 0, "unit": "PT"},
                "indentFirstLine": {"magnitude": 0, "unit": "PT"},
            },
            "fields": "indentStart,indentFirstLine",
        }
    }


def _bullet_requests(units: list[dict], preset: str, *, barrier: bool) -> list[dict]:
    """Delete, zero the indent, insert each unit's depth-tabs, and bullet `units` (a
    contiguous span) in one createParagraphBullets call. Every position before the
    span ends where it was. One in or after it moves back by the literal tabs deleted
    before it (below), and by nothing else once the call has consumed the depth-tabs;
    _consumed_tab_map gives where each ends.

    A span with no level-0 unit goes through the anchor wrap (#713), and so does one
    that needs a `barrier`: createParagraphBullets joins its range to the list of the
    paragraph just before it when the presets match, whatever the levels (confirmed
    live, #1241), so a span after a listed paragraph starts its own list (#1297).

    The call counts every tab opening a paragraph as depth, a paragraph's own literal
    ones (`leading_tabs`) included, and consumes them all, so those are deleted first:
    left in, they pushed the paragraph a level deeper per tab (checked live, #1405).
    The tabs go either way; the emitter drops them too (_strip_bullet_leading_tabs)."""
    start, end = units[0]["start"], units[-1]["end"]
    requests = [
        {"deleteParagraphBullets": {"range": {"startIndex": start, "endIndex": end}}},
        _zero_indent_request(start, end),
    ]
    total_tabs = 0
    # Descending, so an insert or delete never moves a later unit's start.
    for unit in reversed(units):
        literal = unit.get("leading_tabs", 0)
        if literal:
            total_tabs -= literal
            requests.append(
                {
                    "deleteContentRange": {
                        "range": {"startIndex": unit["start"], "endIndex": unit["start"] + literal}
                    }
                }
            )
        total_tabs += unit["nesting_level"]
        if unit["nesting_level"]:
            requests.append(
                {
                    "insertText": {
                        "location": {"index": unit["start"]},
                        "text": "\t" * unit["nesting_level"],
                    }
                }
            )
    if min(u["nesting_level"] for u in units) == 0 and not barrier:
        requests.append(
            {
                "createParagraphBullets": {
                    "range": {"startIndex": start, "endIndex": end + total_tabs},
                    "bulletPreset": preset,
                }
            }
        )
    else:
        # The anchor wrap's insert and delete cancel, so positions outside the span
        # are left where the plain call leaves them.
        requests.extend(
            isolated_bullet_run_wrap_requests(start, end + total_tabs, preset, barrier=barrier)
        )
    return requests


def _without_checked_items(run: list[dict]) -> tuple[list[list[dict]], list[dict]]:
    """`run`, about to become a checklist, as the stretches between its checked items'
    stand-ins (#1280), and the requests for the stand-ins. A native box can't be
    checked, so bulleting one showed a finished item as an open box with the "☑" left in
    its text (PR #1945 QA round 1): it stays as it is, moved to the level asked for."""
    stretches: list[list[dict]] = [[]]
    requests = []
    for unit in run:
        if unit["checked_level"] is None:
            stretches[-1].append(unit)
            continue
        stretches.append([])
        if unit["nesting_level"] != unit["checked_level"]:
            rng = {"startIndex": unit["start"], "endIndex": unit["end"]}
            indents = _block_indents(unit["quote_depth"], item_level=unit["nesting_level"])
            requests.append(_indent_style_request(rng, indents, border=False))
    return [s for s in stretches if s], requests


def _marker_to_glyph_requests(unit: dict) -> list[dict]:
    """Requests that turn a checked stand-in's "☑" and tab into CHECKED_PREFIX, the text
    a task item in a plain or numbered list opens with. The same length, so no position
    moves."""
    tab = unit["text_start"] + utf16_len(CHECKED_MARKER)
    return [
        {"insertText": {"location": {"index": tab + 1}, "text": " "}},
        {"deleteContentRange": {"range": {"startIndex": tab, "endIndex": tab + 1}}},
    ]


def _consumed_tab_map(run: list[dict]):
    """A function mapping a position read before `run`'s requests to where it is after
    them. A run's first _bullet_requests call deletes each paragraph's own literal
    leading tabs (each unit's `leading_tabs`), so a run's own text moves back by those;
    every other request in its sequence ends with each position where it started. A position inside a paragraph's leading tabs maps
    to the paragraph's text start."""
    consumed = [(u["start"], u["leading_tabs"]) for u in run if u["leading_tabs"]]

    def mapped(position: int) -> int:
        shift = 0
        for start, tabs in consumed:
            if position <= start:
                break
            shift += min(position - start, tabs)
        return position - shift

    return mapped


# A marker's look is never restored through a link: a link isn't something
# createParagraphBullets hands a marker (a whole-item link left it plain, live, #1405),
# and a link read back can't always be written back as read.
_MARKER_RESTORE_EXCLUDED = frozenset({"link"})


def _marker_restore_requests(unit: dict, mapped) -> list[dict]:
    """Requests that put list paragraph `unit`'s marker back to the look it had before
    this call (`marker_style`, its `bullet.textStyle`; a paragraph that wasn't listed
    gets a plain one), after the bullet pass that remade it, and leave its text as it
    was (#1405). createParagraphBullets gives a marker every style the paragraph's
    whole text shares (`docs/design/markdown-support.md`), so a neighbour whose whole
    text is bold came out with a bold marker, unlike the rest of its list.

    An updateTextStyle covering all of a paragraph's text restyles its marker too, so
    the first request sets the old marker style over the whole text, naming every field
    the marker or any element's own style sets to anything but `false` (or to `false`
    against a paragraph named style that sets it), and the rest put each element's own
    style back over those fields, one element at a time. An element that is the
    paragraph's whole text is restored behind emitter._marker_guarded, as the converter
    styles a run after its bullet pass (`emitter._item_run_style_requests`), or its
    restore would restyle the marker again. An element whose style over those fields is
    the marker's needs no restore. That comparison is exact, `false` included: an
    element's own `bold: false` can be what keeps a heading item's text from its named
    style's bold, so it's written back whenever its field is named. Nothing is sent when neither the marker nor any
    element carries a style, or the paragraph has no text."""
    text_start = mapped(unit["start"])
    text_end = mapped(unit["end"]) - 1
    if text_end <= text_start:
        return []
    marker = unit["marker_style"]
    pieces = []
    for lo, hi, style in unit["styled"]:
        lo, hi = max(mapped(lo), text_start), min(mapped(hi), text_end)
        if lo < hi:
            pieces.append((lo, hi, style))
    # A `false` counts only where it overrides something: Docs reports most plain
    # markers with `underline: false` and plain text with no underline at all, and
    # naming that field sent four requests per item that changed nothing (PR #1665 QA
    # round 1). But a `false` against a named style that sets the field (a Heading 6
    # item's `italic: false` marker) is what keeps the marker upright, so it's named
    # then (QA round 2).
    named = unit.get("named_text_style") or {}
    fields = sorted(
        {
            f
            for style in (marker, *(s for _, _, s in pieces))
            for f, v in style.items()
            if v is not False or named.get(f) not in (None, False)
        }
        - _MARKER_RESTORE_EXCLUDED
    )
    if not fields:
        return []

    def update(lo: int, hi: int, style: dict) -> dict:
        return {
            "updateTextStyle": {
                "range": {"startIndex": lo, "endIndex": hi},
                "textStyle": {f: style[f] for f in fields if f in style},
                "fields": ",".join(fields),
            }
        }

    first = update(text_start, text_end, marker)
    requests = [first]
    for lo, hi, style in pieces:
        restore = [update(lo, hi, style)]
        if restore[0]["updateTextStyle"]["textStyle"] == first["updateTextStyle"]["textStyle"]:
            # The first request already gave it exactly this.
            continue
        if (lo, hi) == (text_start, text_end):
            restore = _marker_guarded(restore, hi)
        requests.extend(restore)
    return requests


def _nested_lists(run: list[dict]) -> list[list[dict]]:
    """The lists nested in `run` (#1288) that go back out after its one call: for
    each stretch of units inside an item, one span per nested list, from its first
    unit to its last, in document order, so a list comes before the lists nested in
    it. A span holds what is nested in it too, which the later spans (and the blocks,
    after them) take back out in turn, as emitter._top_list_requests does."""
    spans: list[list[dict]] = []
    stretch: list[dict] = []
    for unit in [*run, None]:
        if unit is not None and unit["role"] != "item":
            stretch.append(unit)
            continue
        first: dict[str, int] = {}
        last: dict[str, int] = {}
        for index, nested in enumerate(stretch):
            if nested["role"] != "nested":
                continue
            list_id = nested["existing_bullet"].get("listId")
            first.setdefault(list_id, index)
            last[list_id] = index
        for list_id in sorted(first, key=first.__getitem__):
            spans.append(stretch[first[list_id] : last[list_id] + 1])
        stretch = []
    return spans


def register(tool):
    @tool(
        annotations=ToolAnnotations(title="Style Document Range", destructive_hint=True),
        default=True,
    )
    async def style_doc_range(
        doc_id: str,
        ranges: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply paragraph and/or text styles to one or more index ranges in a Google Doc.

        Use get_doc_structure to obtain the startIndex and endIndex for each target range.
        Multiple ranges can be styled in a single call; all batchUpdate requests are
        sent together.

        Args:
            doc_id: The Google Doc file ID.
            ranges: List of range dicts. Each dict must include start_index and end_index,
                plus any combination of the style fields below:

                Paragraph style:
                  named_style_type (str): NORMAL_TEXT, HEADING_1 … HEADING_6,
                      TITLE, SUBTITLE
                  line_spacing (float | null): percent of single spacing
                      (100 = single, 115 = 1.15x, 150 = 1.5x)
                  space_above (float | null): points above the paragraph
                  space_below (float | null): points below the paragraph
                  Null for any of the three clears the paragraph's own value, so it
                  takes its named style's again. Paragraph style applies to every
                  paragraph the range touches.

                Text style:
                  bold (bool), italic (bool), underline (bool), strikethrough (bool)
                  font_size (float): size in points
                  font_family (str | null): font family name (e.g. "Courier New",
                      "Consolas"); null clears it, so the text takes its named
                      style's font. A name Docs doesn't recognise renders as Arial
                      with no error. Each run keeps its bold and font weight (a
                      Light or Medium face), its own or its named style's, unless
                      the same range dict sets bold.
                  foreground_color (dict): {"red": 0-1, "green": 0-1, "blue": 0-1}
                  link_url (str | null): set a hyperlink (null to clear). A target
                      with no URL scheme ("./guide.md", "C:/x.pdf",
                      "localhost:3000"), a "#heading" anchor (not resolved here;
                      link the heading's URL), or a javascript:, vbscript: or data:
                      one returns {"error"} and changes nothing; "//host/x" and
                      "www.host" are linked over https.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of batchUpdate requests sent. A call
            that sets a font reads the document first; if it changes before the
            write, nothing is applied and the error says to call again.

        Note:
            Setting named_style_type to the style a paragraph already has clears its
            runs' bold, italic, underline and font, and the paragraph's own
            line_spacing, space_above and space_below, except any the same range
            dict sets; changing to a different style keeps all of them. Text styles
            in the same range dict are applied after the named style, so they
            stick.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not ranges:
            return {"error": "ranges list is empty"}

        # Validated before any read, so a bad value costs no API call and isn't hidden
        # by a read's error (PR #1631 QA round 1).
        spacing: list[tuple[dict, list[str]]] = []
        for i, r in enumerate(ranges):
            built = _paragraph_spacing_and_fields(r)
            if isinstance(built, str):
                return {"error": f"ranges[{i}]: {built}"}
            spacing.append(built)

        for i, r in enumerate(ranges):
            if "font_family" in r:
                problem = _font_family_error(r["font_family"], nullable=True)
                if problem:
                    return {"error": f"ranges[{i}]: {problem}"}
            if "link_url" in r:
                problem = _link_url_error(r["link_url"])
                if problem:
                    return {"error": f"ranges[{i}]: {problem}"}

        # A font request changes bold and weight too (_RunLooks), so each run's own
        # bold and weight are read first and kept (#1273, #1300, #1038). A range that
        # also sets bold=True needs nothing kept: bold stores weight 400.
        looks: _RunLooks | None = None
        revision_id: str | None = None
        if any(isinstance(r.get("font_family"), str) and r.get("bold") is not True for r in ranges):
            try:
                doc = await _read_for_run_looks(lc.docs_service, doc_id)
            except Exception as e:
                return {"error": f"failed to fetch doc: {e}"}
            looks = _RunLooks.from_document(doc)
            revision_id = doc.get("revisionId")

        requests = []
        for i, r in enumerate(ranges):
            start, end = r["start_index"], r["end_index"]
            rng = {"startIndex": start, "endIndex": end}

            # One updateParagraphStyle carries the named style and the spacing (#1439),
            # so the spacing named here is set together with the named style's.
            paragraph_style, paragraph_fields = spacing[i]
            if "named_style_type" in r:
                paragraph_style = {"namedStyleType": r["named_style_type"], **paragraph_style}
                paragraph_fields = ["namedStyleType", *paragraph_fields]
                if looks:
                    looks.set_named_style(start, end, r["named_style_type"])
            if paragraph_fields:
                requests.append(
                    {
                        "updateParagraphStyle": {
                            "range": rng,
                            "paragraphStyle": paragraph_style,
                            "fields": ",".join(paragraph_fields),
                        }
                    }
                )

            text_style, text_fields = _text_style_and_fields(r)

            if "weightedFontFamily" in text_style:
                # The looks read before the batch, as the earlier ranges in it leave
                # them (#1273 review).
                run_looks = looks.within(start, end) if looks else []
                requests.extend(_font_family_requests(rng, text_style, text_fields, run_looks))
            elif text_fields:
                # A link-clear-only range (link_url=null, #408) legitimately produces
                # an empty text_style with a non-empty field mask ("link") — the
                # request must still be sent, so gate on text_fields, not text_style.
                requests.append(
                    {
                        "updateTextStyle": {
                            "range": rng,
                            "textStyle": text_style,
                            "fields": ",".join(text_fields),
                        }
                    }
                )
            if looks:
                if "bold" in r:
                    looks.set_bold(start, end, r["bold"])
                if "font_family" in r and r["font_family"] is None:
                    looks.clear_font(start, end)

        if not requests:
            return {"error": "no recognised style fields in any range"}

        # Built from the read, so sent only against the revision it read (#1289).
        body: dict[str, Any] = {"requests": requests}
        if revision_id:
            body["writeControl"] = {"requiredRevisionId": revision_id}
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents().batchUpdate(documentId=doc_id, body=body).execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": _write_error(e, bool(revision_id))}

        logger.debug("style_doc_range: %d requests in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "requests": len(requests)}

    @tool(annotations=ToolAnnotations(title="Style Document Table Cells", destructive_hint=True))
    async def style_doc_table_cells(
        doc_id: str,
        table_start_index: int,
        cells: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply border, padding, and background styles to table cells in a Google Doc.

        Args:
            doc_id: The Google Doc file ID.
            table_start_index: The startIndex of the table (from get_doc_structure or
                insert_doc_table).
            cells: List of cell style dicts. Each dict must include row_index and
                column_index, plus any combination of:

                background_color (dict): {"red": 0-1, "green": 0-1, "blue": 0-1}
                padding_top, padding_right, padding_bottom, padding_left (float): points
                border_color (dict): {"red": 0-1, "green": 0-1, "blue": 0-1}
                    Applies the same color to all four borders (any edge not given its
                    own border_top/right/bottom/left below).
                border_width (float): border line width in points
                border_dash_style (str): "SOLID", "DOT", "DASH", "DASH_DOT",
                    "LONG_DASH", "LONG_DASH_DOT" (default SOLID)
                border_top, border_right, border_bottom, border_left (dict): optional
                    per-edge override, each {"color": {...}, "width": float,
                    "dash_style": str}. Any field omitted from a per-edge dict falls
                    back to the uniform border_color/border_width/border_dash_style
                    above, if given. An edge with no border_<side> key falls back
                    entirely to the uniform border_color/border_width/border_dash_style,
                    if given; with neither, that edge's border is left untouched.
                    Every border set needs both a color and a width, from its own
                    dict or the uniform keys, even a hidden one at width 0: a call
                    that leaves either out (a null value counts as left out)
                    returns {"error"} naming the edge and the key, before any
                    request.
                row_span (int): default 1
                column_span (int): default 1
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of batchUpdate requests sent.

        Example — standard data-room table style (grey header, thin border, 3.6pt padding):
            table_start_index: <from insert_doc_table>
            cells: [
              {"row_index": 0, "column_index": 0, "column_span": <num_cols>,
               "background_color": {"red": 0.953, "green": 0.953, "blue": 0.953},
               "padding_top": 3.6, "padding_right": 3.6,
               "padding_bottom": 3.6, "padding_left": 3.6,
               "border_color": {"red": 0, "green": 0, "blue": 0},
               "border_width": 0.5, "border_dash_style": "SOLID"}
            ]

        Example — signature line (bottom border only):
            cells: [
              {"row_index": 0, "column_index": 0,
               "border_bottom": {"color": {"red": 0, "green": 0, "blue": 0}, "width": 1.0}}
            ]

        For labels and values lined up without a visible table (the Docs API can't
        set tab stops), set border_width 0 with a border_color, and padding_top,
        padding_right, padding_bottom and padding_left all 0, on every cell of a
        table from insert_doc_table.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not cells:
            return {"error": "cells list is empty"}

        requests = []
        for position, cell in enumerate(cells):
            table_cell_style = {}
            fields = []

            if "background_color" in cell:
                table_cell_style["backgroundColor"] = {
                    "color": {"rgbColor": cell["background_color"]}
                }
                fields.append("backgroundColor")

            for side in ("top", "right", "bottom", "left"):
                key = f"padding_{side}"
                if key in cell:
                    api_key = f"padding{side.capitalize()}"
                    table_cell_style[api_key] = {"magnitude": cell[key], "unit": "PT"}
                    fields.append(api_key)

            borders = _cell_border_styles(cell, f"cells[{position}]: ")
            if isinstance(borders, str):
                return {"error": borders}
            for side, border in borders.items():
                api_key = f"border{side.capitalize()}"
                table_cell_style[api_key] = border
                fields.append(api_key)

            if not table_cell_style:
                continue

            requests.append(
                {
                    "updateTableCellStyle": {
                        "tableCellStyle": table_cell_style,
                        "tableRange": {
                            "tableCellLocation": {
                                "tableStartLocation": {"index": table_start_index},
                                "rowIndex": cell["row_index"],
                                "columnIndex": cell["column_index"],
                            },
                            "rowSpan": cell.get("row_span", 1),
                            "columnSpan": cell.get("column_span", 1),
                        },
                        "fields": ",".join(fields),
                    }
                }
            )

        if not requests:
            return {"error": "no style fields found in any cell"}

        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("style_doc_table_cells: %d requests in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "requests": len(requests)}

    # The Docs API quirks this tool works around (full detail: this module's
    # docstring):
    # - createParagraphBullets is a no-op on a paragraph already in a list, leaving
    #   its leading tabs as literal text, so every paragraph is deleteParagraphBullets'd
    #   first. That keeps a removed item's indent, which createParagraphBullets would
    #   read as extra depth, so the indent is zeroed between the two.
    # - createParagraphBullets has no nestingLevel field: it infers depth from leading
    #   tabs, relative only to the other paragraphs in the same call. So a target in a
    #   list is expanded to its contiguous same-list run (_list_reach), each run goes
    #   in one call, runs are applied in descending position order so tab inserts
    #   don't move a later run's indices, and a run with no level-0 member is wrapped
    #   with a throwaway 0-tab anchor paragraph, the same fix emitter.py carries.
    # - createParagraphBullets joins a range to a same-preset list just before it, so a
    #   run right after a listed paragraph goes through the anchor wrap with a barrier.
    # - It gives a marker every style its paragraph's whole text shares, so each
    #   remade marker's own style is put back afterwards (_marker_restore_requests).
    @tool(annotations=ToolAnnotations(title="Create Paragraph Bullets", destructive_hint=True))
    async def create_paragraph_bullets(
        doc_id: str,
        ranges: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Turn one or more paragraph ranges into a bulleted or numbered list, with
        explicit nesting depth.

        nesting_level is absolute: a paragraph already in a list is re-bulleted at
        the level asked for, with no need to clear it first, and repeating the same
        call changes nothing. The other items of a target paragraph's list keep
        their own levels and numbering. A target in an existing list is re-bulleted
        together with the touching stretch of that list around it: its items, and
        the blocks and nested lists inside them, which keep their own list (or
        none). The stretch ends at a table, an unindented paragraph outside the
        list, another list at the same or a shallower level, or a nested list that
        isn't exactly one of the two presets below (a checklist, custom glyphs, or
        a custom start number or indents). A target paragraph inside a nested list,
        kept deeper than its item, stays in that list.

        A range right after a list item always starts a list of its own; to add a
        paragraph to an existing list, include that list's items in the call. A
        quoted paragraph keeps its quote's indent on top of its list level's. Every
        marker the call remakes keeps the look it had (a paragraph that wasn't
        listed gets a plain one), and each paragraph's text keeps its own styles. A
        paragraph whose text opens with a literal tab loses it.

        Use get_doc_structure to obtain start_index/end_index for each target
        range: typically one paragraph's own startIndex/endIndex, or a contiguous
        span covering several (all given the same nesting_level and bullet_preset).
        For independent depths per paragraph, pass one range per paragraph.

        Args:
            doc_id: The Google Doc file ID.
            ranges: List of range dicts, each with:
                start_index (int), end_index (int): from get_doc_structure —
                    must overlap at least one existing paragraph.
                bullet_preset (str, optional): "BULLET_DISC_CIRCLE_SQUARE"
                    (unordered) or "NUMBERED_DECIMAL_ALPHA_ROMAN" (ordered), the
                    two presets this tool is tested with; any other Docs API
                    preset name is passed through as given. If omitted, a run
                    of touching paragraphs takes the preset another range in it
                    names; failing that, the kind (numbered or bulleted) of the
                    first item of an existing list in it whose level has a
                    numbered or symbol glyph, remade with the matching preset
                    above, or a checklist, remade with "BULLET_CHECKBOX" and
                    every box unchecked (the Docs API can't check one); failing
                    that, "BULLET_DISC_CIRCLE_SQUARE". Adjacent ranges with
                    different presets become separate lists. A checked item this
                    server wrote ("☑" in place of a bullet) counts as a checklist's:
                    it keeps its "☑" in a checklist, and with any other preset gets
                    the bullet or number, with "☑ " opening its text.
                nesting_level (int, optional): 0 = top-level (default), 1 =
                    one level indented, etc. Must be >= 0.
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of batchUpdate requests sent.
            {"error": ...} if ranges is empty, a nesting_level is negative, a
            range doesn't overlap any paragraph, two different bullet_presets end
            up in one run of touching paragraphs (joined by a listed paragraph or
            by a range without a preset), a paragraph that stays in a nested list
            is given another preset, or the Docs API call fails.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not ranges:
            return {"error": "ranges list is empty"}
        for r in ranges:
            if r.get("nesting_level", 0) < 0:
                return {"error": f"nesting_level must be >= 0, got {r['nesting_level']}"}

        try:
            doc = await execute_in_thread(
                lc.docs_service.documents().get(documentId=doc_id).execute,
                lc.docs_service,
            )

            doc_lists = doc.get("lists", {})

            def infer_preset(bullet: dict | None) -> str | None:
                # Reads the existing list's own glyph info (not just its
                # listId/nestingLevel) so an already-listed paragraph's
                # style is preserved rather than silently overridden by
                # this tool's own default preset (#334 round 2).
                if not bullet:
                    return None
                levels = (
                    doc_lists.get(bullet.get("listId"), {})
                    .get("listProperties", {})
                    .get("nestingLevels", [])
                )
                level = bullet.get("nestingLevel", 0)
                if level >= len(levels):
                    return None
                info = levels[level]
                if is_checklist_level(info):
                    return _CHECKLIST_PRESET
                if "glyphType" in info:
                    return "NUMBERED_DECIMAL_ALPHA_ROMAN"
                if "glyphSymbol" in info:
                    return "BULLET_DISC_CIRCLE_SQUARE"
                return None

            paragraphs = _body_paragraphs(doc)
            index_of = {(p["start"], p["end"]): i for i, p in enumerate(paragraphs)}

            def unit(i: int, **fields: Any) -> dict:
                p = paragraphs[i]
                return {
                    "start": p["start"],
                    "end": p["end"],
                    "existing_bullet": p["bullet"],
                    "list_preset": p["preset"],
                    "quote_depth": p["quote_depth"],
                    "checked_level": p["checked_level"],
                    "text_start": p["text_start"],
                    "indents": p["indents"],
                    "leading_tabs": p["leading_tabs"],
                    "styled": p["styled"],
                    "marker_style": (p["bullet"] or {}).get("textStyle") or {},
                    "named_text_style": p["named_text_style"],
                    **fields,
                }

            requested: dict[tuple[int, int], dict] = {}
            for r in ranges:
                r_start, r_end = r["start_index"], r["end_index"]
                covered = [
                    i for i, p in enumerate(paragraphs) if p["start"] < r_end and p["end"] > r_start
                ]
                if not covered:
                    return {"error": f"no paragraph overlaps range {r_start}-{r_end}"}
                for i in covered:
                    p = paragraphs[i]
                    requested[(p["start"], p["end"])] = unit(
                        i,
                        nesting_level=r.get("nesting_level", 0),
                        preset=r.get("bullet_preset"),
                        preset_explicit="bullet_preset" in r,
                        role="item",
                    )

            # Expand each already-listed requested paragraph to its whole list (see
            # docstring), across what is inside its items (#1288). Context paragraphs
            # keep their own current nesting level and carry no explicit preset of
            # their own (resolved per run below). A context paragraph that any
            # expansion reached as inside an item stays inside it. A requested one
            # reached in a nested list stays in that list when the request keeps it
            # deeper than the item it's in (PR #1662 QA round 1: it moved into the
            # outer list and split its own); any other requested one is an item, and
            # goes where the request puts it.
            expanded: dict[tuple[int, int], dict] = dict(requested)
            for key in requested:
                i = index_of[key]
                if not paragraphs[i]["bullet"]:
                    continue
                for step in (-1, 1):
                    for k, role, parent in _list_reach(paragraphs, i, step):
                        p = paragraphs[k]
                        kkey = (p["start"], p["end"])
                        if kkey in requested:
                            req = requested[kkey]
                            stays = role == "nested" and req["nesting_level"] > _nesting_level(
                                paragraphs[parent]
                            )
                            if not stays:
                                continue
                            if req["preset_explicit"] and req["preset"] != p["preset"]:
                                return {
                                    "error": f"the paragraph at index {p['start']} is in a "
                                    "list nested in another list's item; a bullet_preset "
                                    "other than its list's own would split that list. "
                                    "Request its whole list with the new preset instead."
                                }
                            req["role"] = "nested"
                            continue
                        if kkey in expanded:
                            if role != "item":
                                expanded[kkey]["role"] = role
                            continue
                        expanded[kkey] = unit(
                            k,
                            nesting_level=_nesting_level(p),
                            preset=None,
                            preset_explicit=False,
                            role=role,
                        )

            units = sorted(expanded.values(), key=lambda u: u["start"])

            # Group touching paragraphs into runs — each run gets exactly one
            # createParagraphBullets call, since the API infers nesting level
            # relative to siblings within that one call. Only an explicit,
            # conflicting caller-specified preset breaks an otherwise-
            # touching run; an unspecified (context or defaulted) preset
            # never does, since it's resolved per-run below. Neither does a
            # paragraph inside an item, which keeps its own list's preset.
            def explicit(u: dict) -> bool:
                return u["preset_explicit"] and u["role"] == "item"

            runs: list[list[dict]] = [[units[0]]]
            for u in units[1:]:
                last = runs[-1][-1]
                conflicts = explicit(u) and explicit(last) and u["preset"] != last["preset"]
                if u["start"] == last["end"] and not conflicts:
                    runs[-1].append(u)
                else:
                    runs.append([u])

            requests: list[dict] = []
            resolved: list[tuple[list[dict], str]] = []
            for run in runs:
                explicit_presets = {u["preset"] for u in run if explicit(u)}
                if len(explicit_presets) > 1:
                    return {
                        "error": "conflicting bullet_preset values among contiguous "
                        f"paragraphs at index {run[0]['start']}"
                    }
                if explicit_presets:
                    resolved_preset = next(iter(explicit_presets))
                else:
                    resolved_preset = next(
                        (
                            inferred
                            for u in run
                            if u["role"] == "item"
                            and (
                                inferred := _CHECKLIST_PRESET
                                if u["checked_level"] is not None
                                else infer_preset(u["existing_bullet"])
                            )
                            is not None
                        ),
                        "BULLET_DISC_CIRCLE_SQUARE",
                    )

                # A checked item's stand-in (#1280). None of these requests moves a
                # position, so they can all go before the runs' own.
                if resolved_preset == _CHECKLIST_PRESET:
                    for u in run:
                        if u["checked_level"] is not None and (
                            u["quote_depth"] and u["nesting_level"]
                        ):
                            return {
                                "error": f"the paragraph at index {u['start']} is a checked "
                                "task item in a quote, which can't be nested in a "
                                "checklist. Pass bullet_preset "
                                f'"{_BULLET_PRESET}" for it, or nesting_level 0.'
                            }
                    stretches, stand_in_requests = _without_checked_items(run)
                    requests.extend(stand_in_requests)
                    resolved.extend((stretch, resolved_preset) for stretch in stretches)
                else:
                    for u in run:
                        if u["checked_level"] is not None:
                            requests.extend(_marker_to_glyph_requests(u))
                    resolved.append((run, resolved_preset))

            # Runs applied in descending document-position order so one
            # run's tab insertions never invalidate a not-yet-processed
            # run's own indices — same convention as insert_doc_text.
            for run, resolved_preset in sorted(
                resolved, key=lambda entry: entry[0][0]["start"], reverse=True
            ):
                first = index_of[(run[0]["start"], run[0]["end"])]
                previous = paragraphs[first - 1] if first else None
                follows_list = bool(
                    previous and previous["end"] == run[0]["start"] and previous["bullet"]
                )
                requests.extend(_bullet_requests(run, resolved_preset, barrier=follows_list))
                # That call put what is inside the run's items in its list. Each
                # nested list goes back out with the preset that made it (the walk
                # takes in only a list one of them remakes exactly), a barrier keeping
                # it from joining the item just before it, the way
                # emitter._top_list_requests takes a nested list out (#1288). Every
                # one of these sequences ends with every position where it started.
                # Every range from here on is mapped past the tabs the run's first
                # call consumed: a paragraph's own literal leading tabs go with them.
                mapped = _consumed_tab_map(run)
                for span in _nested_lists(run):
                    # The first call already took out each one's literal tabs.
                    span = [
                        {
                            **u,
                            "start": mapped(u["start"]),
                            "end": mapped(u["end"]),
                            "leading_tabs": 0,
                        }
                        for u in span
                    ]
                    requests.extend(_bullet_requests(span, span[0]["list_preset"], barrier=True))
                # A block inside an item goes back out last, since a nested list's
                # call bullets one inside it again, and back to its own indents.
                # Docs numbers the items after it by listId, past it (#1094).
                for u in run:
                    if u["role"] == "block":
                        rng = {"startIndex": mapped(u["start"]), "endIndex": mapped(u["end"])}
                        requests.append({"deleteParagraphBullets": {"range": rng}})
                        requests.append(_indent_style_request(rng, u["indents"], border=False))
                # createParagraphBullets sets the list level's indents, dropping a
                # quoted paragraph's quote indent; its border survives (#1090).
                for u in run:
                    if u["quote_depth"] and u["role"] != "block":
                        indents = _block_indents(u["quote_depth"], item_level=u["nesting_level"])
                        requests.append(
                            _indent_style_request(
                                {"startIndex": mapped(u["start"]), "endIndex": mapped(u["end"])},
                                indents,
                                border=False,
                            )
                        )
                # Each marker the calls remade goes back to its own look (#1405).
                for u in run:
                    if u["role"] != "block":
                        requests.extend(_marker_restore_requests(u, mapped))

            # Only checked items, already at the level asked for: nothing to change.
            if not requests:
                return {"docId": doc_id, "requests": 0}

            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("create_paragraph_bullets: %d requests in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "requests": len(requests)}

    @tool(annotations=ToolAnnotations(title="Delete Paragraph Bullets", destructive_hint=True))
    async def delete_paragraph_bullets(
        doc_id: str,
        ranges: list[dict],
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Remove bullets/numbering from one or more paragraph ranges; text and
        character styles are unchanged. A nested item keeps an indent of 36pt per
        former level (a top-level item has none); a quoted item keeps only its
        quote's indent.

        Args:
            doc_id: The Google Doc file ID.
            ranges: List of range dicts, each with start_index and end_index
                (from get_doc_structure).
            tab_id: Optional ID of the document tab to edit, e.g. "t.abc123" from a
                tab URL's ?tab=t.abc123, or from get_doc_structure's tabs list.
                Indices count from the start of that tab, as get_doc_structure
                reports them for the same tab_id. Default: the document's
                default (first) tab.

        Returns:
            Confirmation with docId and count of batchUpdate requests sent.
            {"error": ...} if ranges is empty, a range lacks start_index or
            end_index, or reading or updating the doc fails.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        if not ranges:
            return {"error": "ranges list is empty"}
        # Checked before any call: the request list below indexes both keys, and a
        # missing one raised a bare KeyError (PR #1776 QA round 1).
        for r in ranges:
            missing = [k for k in ("start_index", "end_index") if k not in r]
            if missing:
                return {
                    "error": f"each range needs start_index and end_index; missing {missing[0]}"
                }

        requests = [
            {
                "deleteParagraphBullets": {
                    "range": {"startIndex": r["start_index"], "endIndex": r["end_index"]}
                }
            }
            for r in ranges
        ]

        try:
            doc = await execute_in_thread(
                lc.docs_service.documents().get(documentId=doc_id).execute,
                lc.docs_service,
            )
            # deleteParagraphBullets sets both indents to 36pt per nesting level,
            # whatever a quote added (confirmed live), so a quoted item lost its
            # quote's indent and read back unquoted (#1090). It goes to its quote's
            # indent alone: a level's 36pt on top read back as another quote level
            # (PR #1662 QA round 1).
            for p in _body_paragraphs(doc):
                if not p["bullet"] or not p["quote_depth"]:
                    continue
                if not any(
                    p["start"] < r["end_index"] and p["end"] > r["start_index"] for r in ranges
                ):
                    continue
                requests.append(
                    _indent_style_request(
                        {"startIndex": p["start"], "endIndex": p["end"]},
                        _block_indents(p["quote_depth"]),
                        border=False,
                    )
                )

            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents()
                    .batchUpdate(documentId=doc_id, body={"requests": requests})
                    .execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": str(e)}

        logger.debug("delete_paragraph_bullets: %d requests in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "requests": len(requests)}

    @tool(annotations=ToolAnnotations(title="Get Document Theme", read_only_hint=True))
    async def get_doc_theme(
        doc_id: str,
        source: Literal["body", "named_styles", "both"] = "body",
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Read a Google Doc's theme: from its actual paragraph styles (source="body",
        the default), from its named style defaults (source="named_styles"), or both.

        source="body" scans the document body and reads the style of the first paragraph found for
        each named style type (NORMAL_TEXT, HEADING_1 through HEADING_6, TITLE, SUBTITLE).
        Text-level fields (font_family, font_size, bold, italic, color) are the ones every
        non-empty text run in that paragraph shares, so a bold lead-in isn't reported;
        paragraph-level fields (line_spacing, space_above, space_below) come from the
        paragraph's paragraphStyle. A named style type that doesn't appear in the body, or
        whose first paragraph has no explicit style, is left out.

        NORMAL_TEXT's first paragraph is the first of body text: a quote, a rule, a code
        block or an empty line is skipped, unless the doc has no body text, and then the
        first of them with text is used. Its space_above and space_below leave out 8pt
        and 10pt, the spacing a Markdown or HTML write puts around blocks and between
        paragraphs. Text added after a doc's final table, where a write leaves an empty
        paragraph at 1% line spacing with no spacing, is skipped too, whatever its named
        style; it's used only when no other paragraph of its style exists, and then
        without its line spacing, spacing or 1pt size.

        Subsequent paragraphs of the same named style type that differ in style are
        ignored — they are treated as intentional individual overrides outside the theme.

        source="named_styles" reads the named style defaults set via Format > Paragraph
        styles > Update X to match in the Google Docs UI, which paragraphs with no
        explicit overrides inherit. Most docs leave them at Google's defaults even when
        paragraphs look custom, since people usually format text directly; then this
        returns Google's defaults (Arial/Roboto etc.), not what the doc looks like. Only
        entries with at least one non-default field are included.

        Use "body" when styles were applied directly to paragraphs (the common case),
        and "named_styles" when the human set named style defaults explicitly. "both"
        returns the two side by side: if they agree, named styles are in sync with the
        content; if they differ, styles were applied directly to paragraphs without
        updating the named style definitions.

        A "body" or "named_styles" result is suitable for passing directly to apply_theme.

        Args:
            doc_id: The Google Doc file ID.
            source: "body" (default), "named_styles", or "both".
            tab_id: Optional ID of the document tab to read the theme of (each tab
                has its own named styles), e.g. "t.abc123" from a tab URL's
                ?tab=t.abc123. Default: the document's default (first) tab.

        Returns:
            For "body" or "named_styles", a theme dict keyed by named style type, empty
            if no explicit styles are found. For "both", {"body": <theme dict>,
            "named_styles": <theme dict>}.
        """
        if source not in ("body", "named_styles", "both"):
            return {"error": f"source must be 'body', 'named_styles' or 'both', got {source!r}"}
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)
        try:
            doc = await execute_in_thread(
                lc.docs_service.documents().get(documentId=doc_id).execute,
                lc.docs_service,
            )
        except Exception as e:
            return {"error": str(e)}
        if source == "body":
            return _read_body_styles(doc)
        if source == "named_styles":
            return _read_named_styles(doc)
        return {"body": _read_body_styles(doc), "named_styles": _read_named_styles(doc)}

    @tool(annotations=ToolAnnotations(title="Apply Document Theme", destructive_hint=True))
    async def apply_theme(
        doc_id: str,
        theme: dict,
        overwrite: bool = False,
        tab_id: OptionalTabId = None,
        ctx: ToolContext = INJECTED,
    ) -> dict[str, Any]:
        """
        Apply a theme dict to a Google Doc by updating its named style definitions.

        By default (overwrite=False), theme entries are applied as document-level named
        style defaults via updateNamedStyle. Paragraphs that have explicit individual style
        overrides are unaffected — their styles take precedence over the named style
        defaults. This preserves intentional per-paragraph variations (e.g. a section
        deliberately styled in a different colour).

        In either mode, a NORMAL_TEXT entry with space_above or space_below removes the
        10pt paragraph gaps a Markdown or HTML write added (next to tables too, on the
        side the theme sets), so the theme's spacing shows.

        For AI-generated docs where all content uses explicit paragraph/run styles, the
        default mode updates the named style definitions but does not visually change
        existing content. New paragraphs added without explicit styles will inherit the
        updated named style defaults.

        Set overwrite=True to also apply the theme directly to every body paragraph,
        table cells included (nested tables too), overwriting their current styles
        including any individual overrides. Headers, footers, footnotes and a table of
        contents' entries are left alone. A header row's text is ordinary cell text:
        its bold is each run's own, kept by a font_family entry and replaced only by an
        entry that sets bold. An empty line that a Markdown or HTML write shrank to
        nearly no height (between two quotes, before a table, after a doc's final
        table, or around a quoted table inside its wrapper) keeps its spacing and its
        1pt font, or it would show as a blank line or push a blank last page; anything
        put in one (text or an image) gets the theme's spacing.

        Theme entry keys (NORMAL_TEXT, HEADING_1-6, TITLE, SUBTITLE). Each entry can
        include (all optional):
          font_family (str), font_size (float, points), bold (bool), italic (bool),
          color (dict {"red": 0-1, "green": 0-1, "blue": 0-1}),
          line_spacing (float, 100=single, 115=1.15x, 150=1.5x),
          space_above (float, points), space_below (float, points)
        font_family must be a non-empty string; a name Docs doesn't recognise renders
        as Arial with no error. A font_family entry keeps the named style's font
        weight (a Light or Medium face), and with overwrite=True each run's bold and
        weight, its own or its named style's, unless the entry sets bold.

        An optional "table" key applies styling to every top-level table in the body (a
        table nested in a cell isn't styled; a quoted table is, not the one-cell
        wrapper that draws its quote bar):
          border_color (dict), border_width (float, points),
          border_dash_style (str, default "SOLID"),
          border_top, border_right, border_bottom, border_left (dict): optional
              per-edge override, each {"color": {...}, "width": float, "dash_style": str}.
              Any field omitted from a per-edge dict falls back to the uniform
              border_color/border_width/border_dash_style above, if given. An edge with
              no border_<side> key falls back entirely to the uniform border_color/
              border_width/border_dash_style, if given. Every border set needs both a
              color and a width, even a hidden one at width 0: a theme that leaves
              either out (a null value counts as left out) returns {"error"} naming
              the edge and the key, before any request.
          cell_padding (float, points — all four sides),
          header_background (dict) — first row only

        Args:
            doc_id: The Google Doc file ID.
            theme: Theme dict. See above for schema.
            overwrite: If True, also apply styles directly to every body paragraph,
                table cells included, overwriting individual per-paragraph style
                overrides.
            tab_id: Optional ID of the document tab to restyle (each tab has its
                own named styles and page style), e.g. "t.abc123" from a tab
                URL's ?tab=t.abc123. Default: the document's default (first) tab.

        Returns:
            Confirmation with docId and count of batchUpdate requests sent.
        """
        lc = tab_scoped_context(ctx.request_context.lifespan_context, tab_id)

        named_style_keys = {k: v for k, v in theme.items() if k in _NAMED_STYLE_TYPES}
        table_style = theme.get("table")

        if not named_style_keys and not table_style:
            return {"error": "theme contains no recognised style keys"}
        for style_type, entry in named_style_keys.items():
            if isinstance(entry, dict) and "font_family" in entry:
                problem = _font_family_error(entry["font_family"], nullable=False)
                if problem:
                    return {"error": f"theme[{style_type!r}]: {problem}"}
        table_borders: dict[str, dict] = {}
        if table_style:
            if not isinstance(table_style, dict):
                return {"error": f"theme['table'] must be a dict, got {type(table_style).__name__}"}
            borders = _cell_border_styles(table_style, "theme['table']: ")
            if isinstance(borders, str):
                return {"error": borders}
            table_borders = borders

        requests = []

        normal_text = named_style_keys.get("NORMAL_TEXT", {})
        sets_paragraph_spacing = "space_above" in normal_text or "space_below" in normal_text
        sets_font = any("font_family" in entry for entry in named_style_keys.values())

        # Fetch the doc only when needed (overwrite mode, table styling, or paragraph
        # gaps), or just its named styles' weights for a font entry, which a font-only
        # updateNamedStyle would reset to 400 (checked live, PR #1681 QA round 1).
        doc: dict | None = None
        named_weights: dict[str, int] = {}
        if overwrite or table_style or sets_paragraph_spacing or sets_font:
            whole = overwrite or table_style or sets_paragraph_spacing
            get_kwargs = {} if whole else {"fields": _NAMED_STYLE_WEIGHT_FIELDS}
            try:
                read = await execute_in_thread(
                    lc.docs_service.documents().get(documentId=doc_id, **get_kwargs).execute,
                    lc.docs_service,
                )
            except Exception as e:
                return {"error": f"failed to fetch doc: {e}"}
            named_weights = _named_style_weights(read)
            if whole:
                doc = read

        # Always update named style definitions for each theme entry
        for style_type, entry in named_style_keys.items():
            requests.extend(
                _build_named_style_requests(style_type, entry, weight=named_weights.get(style_type))
            )

        # Before the overwrite pass, whose own space_below on a paragraph must win.
        if sets_paragraph_spacing and doc:
            theme_fields = _spacing_fields(normal_text, explicit_zero=True)
            requests.extend(_clear_paragraph_gap_requests(doc, theme_fields))

        # When overwrite=True, also apply styles directly to all existing paragraphs
        if overwrite and named_style_keys and doc:
            # A theme font keeps each run's own bold and weight unless the entry sets
            # bold, as style_doc_range's does (#1038 review).
            looks = _RunLooks.from_document(doc)
            tight = _tight_list_fields(doc.get("body", {}).get("content", []))

            # Table cells too, nested tables included (#1682), through the walk
            # _RunLooks reads, so both see the same paragraphs at the same spans. A
            # table of contents is left alone: Docs regenerates its entries.
            def on_paragraph(item: dict, item_start: int, item_end: int) -> None:
                para = item["paragraph"]
                style_type = para.get("paragraphStyle", {}).get("namedStyleType")
                if style_type not in named_style_keys:
                    return
                entry = named_style_keys[style_type]
                rng = {"startIndex": item_start, "endIndex": item_end}
                # An empty paragraph the emitter collapsed (a quote separator, the line
                # before a table, the one after a doc's final table, the lines around a
                # quoted table inside its one-cell wrapper) keeps its collapse:
                # the theme's spacing would show it as a blank line, or bring back the
                # blank last page (PR #1647 QA round 1). Text typed into one gets the
                # theme's spacing, as insert_doc_text gives it the doc's (#1439).
                kept_collapse = _is_kept_collapse(para)

                ps: dict = {}
                ps_fields: list[str] = []
                if not kept_collapse:
                    if "line_spacing" in entry:
                        ps["lineSpacing"] = entry["line_spacing"]
                        ps_fields.append("lineSpacing")
                    if "space_above" in entry:
                        ps["spaceAbove"] = {"magnitude": entry["space_above"], "unit": "PT"}
                        ps_fields.append("spaceAbove")
                    if "space_below" in entry:
                        ps["spaceBelow"] = {"magnitude": entry["space_below"], "unit": "PT"}
                        ps_fields.append("spaceBelow")
                for side in tight.get(item_start, ()):
                    if side in ps:
                        ps[side] = {"magnitude": 0, "unit": "PT"}
                if ps_fields:
                    requests.append(
                        {
                            "updateParagraphStyle": {
                                "range": rng,
                                "paragraphStyle": ps,
                                "fields": ",".join(ps_fields),
                            }
                        }
                    )

                ts: dict = {}
                ts_fields: list[str] = []
                if "font_family" in entry:
                    ts["weightedFontFamily"] = _weighted_font_family(entry["font_family"])
                    ts_fields.append("weightedFontFamily")
                if "font_size" in entry and not (kept_collapse and _at_one_point(para)):
                    ts["fontSize"] = {"magnitude": entry["font_size"], "unit": "PT"}
                    ts_fields.append("fontSize")
                if "bold" in entry:
                    ts["bold"] = entry["bold"]
                    ts_fields.append("bold")
                if "italic" in entry:
                    ts["italic"] = entry["italic"]
                    ts_fields.append("italic")
                if "color" in entry:
                    ts["foregroundColor"] = {"color": {"rgbColor": entry["color"]}}
                    ts_fields.append("foregroundColor")
                if "weightedFontFamily" in ts:
                    requests.extend(
                        _font_family_requests(
                            rng, ts, ts_fields, looks.within(rng["startIndex"], rng["endIndex"])
                        )
                    )
                elif ts_fields:
                    requests.append(
                        {
                            "updateTextStyle": {
                                "range": rng,
                                "textStyle": ts,
                                "fields": ",".join(ts_fields),
                            }
                        }
                    )

            _walk_body_items(
                doc.get("body", {}).get("content", []), 1, on_paragraph, into_toc=False
            )

        if table_style and doc:
            for elem in doc.get("body", {}).get("content", []):
                if "table" not in elem:
                    continue
                # A quoted table sits in the emitter's one-cell quote-bar wrapper
                # (#1122): style the table inside it, never the wrapper, whose cell
                # border is the quote bar and whose signature doc_to_ast reads it back
                # by (PR #1825 QA round 1).
                elem = _quoted_table_element(elem)
                table_start = elem.get("startIndex")
                if table_start is None:
                    continue
                doc_table = elem["table"]
                num_rows = doc_table.get("rows", 0)
                num_cols = doc_table.get("columns", 0)
                if num_rows == 0 or num_cols == 0:
                    continue

                for r in range(num_rows):
                    cell_style: dict = {}
                    style_fields: list[str] = []

                    if r == 0 and "header_background" in table_style:
                        cell_style["backgroundColor"] = {
                            "color": {"rgbColor": table_style["header_background"]}
                        }
                        style_fields.append("backgroundColor")

                    if "cell_padding" in table_style:
                        pad = table_style["cell_padding"]
                        for side in ("Top", "Right", "Bottom", "Left"):
                            cell_style[f"padding{side}"] = {"magnitude": pad, "unit": "PT"}
                            style_fields.append(f"padding{side}")

                    for side, border in table_borders.items():
                        cell_style[f"border{side.capitalize()}"] = border
                        style_fields.append(f"border{side.capitalize()}")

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
                                        "columnIndex": 0,
                                    },
                                    "rowSpan": 1,
                                    "columnSpan": num_cols,
                                },
                            }
                        }
                    )

        if not requests:
            return {"error": "no style requests could be built from the given theme"}

        # Ranges built from the read go only against the revision it read (#1289).
        revision_id = doc.get("revisionId") if doc else None
        body: dict[str, Any] = {"requests": requests}
        if revision_id:
            body["writeControl"] = {"requiredRevisionId": revision_id}
        try:
            with doc_invalidating(lc.doc_cache, doc_id):
                await execute_in_thread(
                    lc.docs_service.documents().batchUpdate(documentId=doc_id, body=body).execute,
                    lc.docs_service,
                )
        except Exception as e:
            return {"error": _write_error(e, bool(revision_id))}

        logger.debug("apply_theme: %d requests in doc %s", len(requests), doc_id)
        return {"docId": doc_id, "requests": len(requests)}
