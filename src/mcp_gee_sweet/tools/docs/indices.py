"""Google Docs character-index helpers."""

from collections.abc import Iterator
from typing import Any


def utf16_len(text: str) -> int:
    """Return the number of UTF-16 code units in ``text``."""
    return sum(2 if ord(char) > 0xFFFF else 1 for char in text)


def decode_code_run_text(content: str, text_style: dict[str, Any]) -> str:
    """Reverse emitter.py's write-side "\\n" -> "\\v" substitution for a
    multi-line fenced code block's *internal* line breaks (issue #719).

    get_doc_structure and find_in_doc read a textRun's own content straight
    off the raw Docs API response and would otherwise leak a literal "\\v"
    (U+000B) with nothing indicating why (issue #731). Scoped to a
    Courier-New-styled run specifically, the only place the substitution is
    ever written, so these raw-text views keep an unrelated genuine soft
    break from insert_softbreak_paragraph as written. doc_to_ast.py doesn't
    use this: Markdown export turns every soft break into a line break
    (#1057)."""
    if text_style.get("weightedFontFamily", {}).get("fontFamily") == "Courier New":
        return content.replace("\v", "\n")
    return content


def isolated_bullet_run_wrap_requests(
    run_start: int, run_end: int, preset: str, *, barrier: bool = False
) -> list[dict]:
    """Build the insert/createParagraphBullets/delete triple that lets an
    "isolated" bullet run — every paragraph at nesting depth > 0, with no
    depth-0 member for createParagraphBullets to anchor its relative-depth
    inference on — land at its true nesting level instead of collapsing to 0
    (issue #439, generalized to #713's live-document variant; shared between
    emitter.py's fresh-document build and style.py's create_paragraph_bullets
    per issue #727, which previously hand-rolled this mechanic twice).

    A throwaway 0-tab anchor paragraph is inserted at `run_start`, bulleted
    alongside the real range, then deleted — the insert (+1) and delete (-1)
    cancel, so every position outside [run_start, run_end] is left exactly
    where it would be without this wrapping.

    `run_end` must already reflect every tab character the caller has
    inserted (or will insert) ahead of this call: emitter.py's run_end
    already includes tabs baked into its freshly-built full_text; style.py's
    caller adds its own total_tabs before calling this.

    `barrier=True` also inserts an unbulleted paragraph ahead of the anchor, and
    deletes it with the anchor. createParagraphBullets joins its range to the list
    of the paragraph just before it when that list has the same preset, whatever
    the levels (confirmed live, #1241); the barrier keeps the run a list of its own
    when the paragraph before `run_start` is already listed.
    """
    extra = 1 if barrier else 0
    return [
        {"insertText": {"location": {"index": run_start}, "text": "\n" * (1 + extra)}},
        {
            "createParagraphBullets": {
                "range": {"startIndex": run_start + extra, "endIndex": run_end + 1 + extra},
                "bulletPreset": preset,
            }
        },
        {
            "deleteContentRange": {
                "range": {"startIndex": run_start, "endIndex": run_start + 1 + extra}
            }
        },
    ]


def element_spans(para: dict[str, Any], para_start: int) -> Iterator[tuple[int, int, dict]]:
    """Each ParagraphElement of `para` as (start, end, element), the one place the
    element offsets are worked out (#1289 item 7).

    The Docs API doesn't always populate an element's startIndex (observed on a
    document's very first element). When present it's trusted, resyncing the running
    offset; when absent, the element starts where the one before it ended, from
    `para_start`. An element with no endIndex is its text's UTF-16 length long, or one
    index for a non-text element, which is what every non-text element takes."""
    offset = para_start
    for element in para.get("elements") or []:
        start = element.get("startIndex")
        if start is None:
            start = offset
        end = element.get("endIndex")
        if end is None:
            text_run = element.get("textRun")
            if text_run is not None:
                end = start + utf16_len(text_run.get("content") or "")
            else:
                end = start + 1
        offset = end
        yield start, end, element


def _paragraph_end(para: dict[str, Any], para_start: int) -> int:
    """The end of a paragraph item that carries no endIndex of its own: its
    last element's end — element_spans, the one place element offsets are
    worked out, so a run with no endIndex is its text's UTF-16 length — or one
    past the start for a paragraph with no elements, which is still its
    newline. A paragraph's last run includes the newline that ends it, so the
    last element's end is the paragraph's end too (#1636)."""
    end = None
    for _start, element_end, _element in element_spans(para, para_start):
        end = element_end
    return end if end is not None else para_start + 1


def _collect_doc_paragraphs(
    content: list[dict[str, Any]], start: int = 1
) -> Iterator[tuple[str, list[int]]]:
    """Walk document body content, recursing into table cells, yielding each
    paragraph's text paired with a parallel list of document character indices
    (one per Python character in the text, in UTF-16 code units) — lets a
    match's in-paragraph span be translated back into document offsets usable
    with style_doc_range.

    A generator so a caller (e.g. find_in_doc bounding results by max_results)
    can stop pulling early without walking the rest of a large document.

    Element offsets come from element_spans, so a missing startIndex carries the
    offset forward instead of dropping that element's text. A missing item
    startIndex carries the running offset forward — the same reconstruction
    style._walk_body_items makes — and a table's rows and cells each take one
    index for their own structural marker, with their own startIndex and
    endIndex trusted where present, so an index-less cell paragraph sits at the
    running offset instead of 1 (#1740): real output only ever lacks indices on
    a document's first element, and #1728's first element was a table. A table
    of contents' entries are not walked; find_in_doc reads a document's text,
    not its generated TOC. Returns the offset after the last item walked, so
    the recursive cell walk can carry it forward (yield from binds it)."""
    offset = start
    for elem in content:
        item_start = elem.get("startIndex", offset)
        item_end = elem.get("endIndex")
        para = elem.get("paragraph")
        if para is not None:
            text_parts: list[str] = []
            indices: list[int] = []
            for element_start, _end, pe in element_spans(para, item_start):
                tr = pe.get("textRun")
                if tr and tr.get("content"):
                    run_text = decode_code_run_text(tr["content"], tr.get("textStyle", {}))
                    text_parts.append(run_text)
                    position = element_start
                    for ch in run_text:
                        indices.append(position)
                        position += utf16_len(ch)
            if text_parts:
                yield "".join(text_parts), indices
            if item_end is None:
                item_end = _paragraph_end(para, item_start)
        elif "table" in elem:
            cell_offset = item_start + 1
            for row in elem["table"].get("tableRows") or []:
                cell_offset = row.get("startIndex", cell_offset) + 1
                for cell in row.get("tableCells") or []:
                    cell_start = cell.get("startIndex", cell_offset)
                    cell_offset = yield from _collect_doc_paragraphs(
                        cell.get("content") or [], cell_start + 1
                    )
                    if cell.get("endIndex") is not None:
                        cell_offset = cell["endIndex"]
                if row.get("endIndex") is not None:
                    cell_offset = row["endIndex"]
            if item_end is None:
                item_end = cell_offset + 1
        offset = item_end if item_end is not None else item_start + 1
    return offset
