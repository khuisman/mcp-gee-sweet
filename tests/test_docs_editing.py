"""Tests for docs editing tools — insert_page_break, insert_softbreak_paragraph,
replace_doc_text."""

from typing import ClassVar
from unittest.mock import MagicMock

import pytest

from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools.docs.style import _is_paragraph_start


def _make_tool_registry():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    return tool, captured


def _make_ctx(**services):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


_docs_tool, _docs_tools = _make_tool_registry()
docs_module.register(_docs_tool)


# ---------------------------------------------------------------------------
# insert_page_break (#148)
# ---------------------------------------------------------------------------


class TestInsertPageBreak:
    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    async def test_sends_correct_request(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        result = await _docs_tools["insert_page_break"](doc_id="doc1", index=5, ctx=ctx)
        assert result == {"docId": "doc1", "index": 5}
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        req = body["requests"][0]["insertPageBreak"]
        assert req["location"]["index"] == 5

    async def test_marks_doc_cache_dirty(self):
        docs_svc = MagicMock()
        doc_cache = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        ctx.request_context.lifespan_context.doc_cache = doc_cache
        await _docs_tools["insert_page_break"](doc_id="doc1", index=1, ctx=ctx)
        doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_api_error_returns_error(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "API error"
        )
        ctx = self._ctx(docs_svc=docs_svc)
        result = await _docs_tools["insert_page_break"](doc_id="doc1", index=1, ctx=ctx)
        assert "error" in result


# ---------------------------------------------------------------------------
# insert_softbreak_paragraph (#332)
# ---------------------------------------------------------------------------


class TestInsertSoftbreakParagraph:
    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    async def test_lines_joined_with_soft_break(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "Line one"}, {"text": "Line two"}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        insert_req = body["requests"][0]["insertText"]
        assert insert_req["location"]["index"] == 10
        assert insert_req["text"] == "Line one\vLine two"

    async def test_default_sends_no_paragraph_style_request(self):
        # #1489: the tool used to always send updateParagraphStyle, defaulting
        # to NORMAL_TEXT, so a plain insert wiped the paragraph's existing
        # inline text styles with no named_style_type asked for. The default
        # now sends no paragraph-style request at all.
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "abc"}, {"text": "de"}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        kinds = [next(iter(r)) for r in body["requests"]]
        assert kinds == ["insertText"]

    async def test_font_family_line_sends_weighted_font_family(self):
        # #1489 item 4: font_family is part of the line-dict vocabulary
        # (_text_style_and_fields supports it), and must reach the batchUpdate
        # as a weightedFontFamily updateTextStyle request.
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        style_requests = [r["updateTextStyle"] for r in body["requests"] if "updateTextStyle" in r]
        assert style_requests == [
            {
                "range": {"startIndex": 1, "endIndex": 10},
                "textStyle": {"weightedFontFamily": {"fontFamily": "Courier New"}},
                # bold named with no value, so bold from a named style is kept (#1300)
                "fields": "weightedFontFamily,bold",
            }
        ]

    async def test_paragraph_style_set_explicitly_over_whole_span(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "abc"}, {"text": "de"}],
            named_style_type="HEADING_2",
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        style_req = body["requests"][1]["updateParagraphStyle"]
        assert style_req["paragraphStyle"]["namedStyleType"] == "HEADING_2"
        assert style_req["fields"] == "namedStyleType"
        # "abc" (3) + soft break (1) + "de" (2) = 6 units
        assert style_req["range"] == {"startIndex": 10, "endIndex": 16}
        assert result["start_index"] == 10
        assert result["end_index"] == 16

    async def test_line_ranges_and_per_line_bold_style(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "Document ID: X", "bold": True}, {"text": "Category: Y"}],
            ctx=ctx,
        )
        # Line 0: [1, 15); soft break at 15; line 1: [16, 27)
        assert result["line_ranges"] == [
            {"start_index": 1, "end_index": 15},
            {"start_index": 16, "end_index": 27},
        ]
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        style_requests = [r["updateTextStyle"] for r in body["requests"] if "updateTextStyle" in r]
        assert len(style_requests) == 1
        assert style_requests[0]["range"] == {"startIndex": 1, "endIndex": 15}
        assert style_requests[0]["textStyle"] == {"bold": True}
        assert style_requests[0]["fields"] == "bold"

    async def test_link_url_null_clears_link(self):
        # #408: shares _text_style_and_fields with style_doc_range, so a
        # link_url=None line must still send its clearing updateTextStyle
        # request rather than being skipped for having an empty textStyle.
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "no longer linked", "link_url": None}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        style_requests = [r["updateTextStyle"] for r in body["requests"] if "updateTextStyle" in r]
        assert len(style_requests) == 1
        assert style_requests[0]["fields"] == "link"
        assert "link" not in style_requests[0]["textStyle"]

    async def test_astral_character_advances_offset_by_two_utf16_units(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "hi 😀"}, {"text": "next"}],
            ctx=ctx,
        )
        # "hi 😀" is 4 Python chars but 5 UTF-16 units (the emoji is a surrogate
        # pair) -> line 0 spans [1, 6), soft break at 6, line 1 starts at 7.
        assert result["line_ranges"][0] == {"start_index": 1, "end_index": 6}
        assert result["line_ranges"][1]["start_index"] == 7

    async def test_empty_lines_returns_error(self):
        ctx = self._ctx()
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1", index=1, lines=[], ctx=ctx
        )
        assert "error" in result

    async def test_line_missing_text_returns_error(self):
        ctx = self._ctx()
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1", index=1, lines=[{"bold": True}], ctx=ctx
        )
        assert "error" in result

    async def test_invalid_named_style_type_returns_error(self):
        ctx = self._ctx()
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "x"}],
            named_style_type="NOT_A_STYLE",
            ctx=ctx,
        )
        assert "error" in result

    async def test_marks_doc_cache_dirty(self):
        docs_svc = MagicMock()
        doc_cache = MagicMock()
        ctx = self._ctx(docs_svc)
        ctx.request_context.lifespan_context.doc_cache = doc_cache
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1", index=1, lines=[{"text": "x"}], ctx=ctx
        )
        doc_cache.mark_dirty.assert_called_once_with("doc1")

    async def test_api_error_returns_error(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "API error"
        )
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1", index=1, lines=[{"text": "x"}], ctx=ctx
        )
        assert "error" in result


class TestInsertSoftbreakParagraphBoldRestore:
    """#1499 item 4: a font_family line that sends no bold of its own keeps the
    bold the insert inherits from its neighbour — the same
    weightedFontFamily request would otherwise clear it (#1273), so it is
    restored in the same batchUpdate, after the font request, as
    style_doc_range does."""

    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    @staticmethod
    def _doc_with_bold_run():
        # A directly bold run covering [1, 15), plain text around it: an insert
        # at index 10 inherits its bold from the character at 9.
        return {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 25,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 15,
                                    "textRun": {
                                        "content": "Bold text here",
                                        "textStyle": {"bold": True},
                                    },
                                },
                                {
                                    "startIndex": 15,
                                    "endIndex": 25,
                                    "textRun": {"content": " plain tail", "textStyle": {}},
                                },
                            ]
                        },
                    }
                ]
            },
        }

    async def test_font_only_line_after_bold_char_restores_bold(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc_with_bold_run()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle", "updateTextStyle"]
        font_update = reqs[1]["updateTextStyle"]
        assert font_update["fields"] == "weightedFontFamily,bold"
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": 10, "endIndex": 19}
        assert bold_restore["textStyle"] == {"bold": True}
        assert bold_restore["fields"] == "bold"

    async def test_plain_preceding_char_sends_no_restore(self):
        docs_svc = MagicMock()
        # Insert at index 20: the character at 19 sits in the plain run.
        docs_svc.documents().get().execute.return_value = self._doc_with_bold_run()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=20,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle"]
        assert reqs[1]["updateTextStyle"]["fields"] == "weightedFontFamily,bold"

    async def test_line_with_own_bold_is_left_alone(self):
        # A line that sends bold in the same request is not in the restore set,
        # and no document read happens at all (#1273: same-request bold keeps).
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "both", "font_family": "Courier New", "bold": True}],
            ctx=ctx,
        )
        docs_svc.documents().get.assert_not_called()
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle"]

    async def test_restore_covers_only_the_font_only_line(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc_with_bold_run()
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[
                {"text": "plain line"},
                {"text": "font line", "font_family": "Consolas"},
                {"text": "bold line", "bold": True},
            ],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        bold_requests = [
            r["updateTextStyle"]
            for r in reqs
            if "updateTextStyle" in r and r["updateTextStyle"]["fields"] == "bold"
        ]
        # The bold-restore belongs to the font-only line, not the bold line
        # (whose own bold=True request is [31, 40), sent either way):
        # [10,20) "plain line", [21,30) "font line", [31,40) "bold line".
        assert [b["range"] for b in bold_requests] == [
            {"startIndex": 21, "endIndex": 30},
            {"startIndex": 31, "endIndex": 40},
        ]
        assert result["line_ranges"][1] == {"start_index": 21, "end_index": 30}
        # The restore for [21, 30) follows that line's font request.
        font_idx = next(
            i
            for i, r in enumerate(reqs)
            if "updateTextStyle" in r
            and r["updateTextStyle"]["fields"] == "weightedFontFamily,bold"
        )
        restore_idx = next(
            i
            for i, r in enumerate(reqs)
            if "updateTextStyle" in r
            and r["updateTextStyle"]["fields"] == "bold"
            and r["updateTextStyle"]["range"]["startIndex"] == 21
        )
        assert font_idx < restore_idx

    async def test_failed_document_read_returns_error(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.side_effect = Exception("boom")
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            ctx=ctx,
        )
        assert "error" in result
        docs_svc.documents().batchUpdate.assert_not_called()

    async def test_named_style_type_sends_no_bold_restore(self):
        # updateParagraphStyle goes out before the line styles and clears the
        # inherited bold across the whole paragraph, so restoring the neighbour's
        # bold would re-bold the font-only lines alone (bold code line next to plain
        # ones). No bold request goes out; the read is for the named style's weight
        # (PR #1681 QA round 1), here 400, so nothing else is sent either.
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc_with_bold_run()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            named_style_type="NORMAL_TEXT",
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == [
            "insertText",
            "updateParagraphStyle",
            "updateTextStyle",
        ]
        assert reqs[2]["updateTextStyle"]["fields"] == "weightedFontFamily,bold"

    async def _insert_with_named_style(self, current_style: str) -> list[dict]:
        docs_svc = MagicMock()
        doc = self._doc_with_bold_run()
        doc["body"]["content"][0]["paragraph"]["paragraphStyle"] = {"namedStyleType": current_style}
        doc["namedStyles"] = {
            "styles": [
                {
                    "namedStyleType": "HEADING_2",
                    "textStyle": {"weightedFontFamily": {"fontFamily": "Roboto", "weight": 300}},
                }
            ]
        }
        docs_svc.documents().get().execute.return_value = doc
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "code line", "font_family": "Courier New"}],
            named_style_type="HEADING_2",
            ctx=self._ctx(docs_svc),
        )
        return docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]

    async def test_named_style_type_keeps_that_styles_light_weight(self):
        # Re-applying the paragraph's own style drops the inherited bold, so the
        # line keeps only HEADING_2's weight.
        reqs = await self._insert_with_named_style("HEADING_2")
        assert reqs[3]["updateTextStyle"] == {
            "range": {"startIndex": 10, "endIndex": 19},
            "textStyle": {"weightedFontFamily": {"fontFamily": "Courier New", "weight": 300}},
            "fields": "weightedFontFamily,bold",
        }

    async def test_a_different_named_style_keeps_the_inherited_bold(self):
        # PR #1681 QA round 2: a change to another style keeps the text's own bold.
        reqs = await self._insert_with_named_style("NORMAL_TEXT")
        assert reqs[3]["updateTextStyle"] == {
            "range": {"startIndex": 10, "endIndex": 19},
            "textStyle": {"bold": True},
            "fields": "bold",
        }

    async def test_no_font_line_reads_no_document(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "a"}, {"text": "b", "bold": True}],
            ctx=ctx,
        )
        docs_svc.documents().get.assert_not_called()


class TestBoldRestoreAtParagraphStart:
    """#1584: at a paragraph's first index, Docs styles the inserted text from
    the character after index — the paragraph's own first character — not from
    the previous paragraph's newline, so the bold restore must probe there,
    in both directions (live-verified in the issue via raw documents().get())."""

    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    @staticmethod
    def _two_paragraph_doc(first: dict, second: dict) -> dict:
        # Two one-run paragraphs: <p>{first}</p><p>{second}</p>, the trailing
        # newline inside each paragraph's run (the Docs API shape).
        content = []
        start = 1
        for text, style in (first, second):
            end = start + len(text) + 1  # +1 for the paragraph's newline
            element = {
                "startIndex": start,
                "endIndex": end,
                "textRun": {"content": text + "\n", "textStyle": style},
            }
            content.append(
                {"startIndex": start, "endIndex": end, "paragraph": {"elements": [element]}}
            )
            start = end
        return {"documentId": "doc1", "body": {"content": content}}

    async def test_plain_paragraph_start_after_bold_sends_no_restore(self):
        # <p><b>Header</b></p><p>tail</p>, insert at the start of `tail`
        # (index 8): Docs renders the insert plain — it follows `tail` — so a
        # restore reading the previous paragraph's bold newline would bold a
        # line that should stay plain.
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._two_paragraph_doc(
            ("Header", {"bold": True}), ("tail", {})
        )
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=8,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle"]
        assert reqs[1]["updateTextStyle"]["fields"] == "weightedFontFamily,bold"

    async def test_bold_paragraph_start_after_plain_restores_bold(self):
        # <p>plain</p><p><b>Bold</b></p>, insert at the start of `Bold`
        # (index 7): Docs renders the insert bold — it follows `Bold` — so the
        # font request clears the inherited bold and the restore must bring it
        # back (the original #1499 symptom).
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._two_paragraph_doc(
            ("plain", {}), ("Bold", {"bold": True})
        )
        ctx = self._ctx(docs_svc)
        result = await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=7,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        assert result["line_ranges"][0] == {"start_index": 7, "end_index": 11}
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle", "updateTextStyle"]
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": 7, "endIndex": 11}
        assert bold_restore["textStyle"] == {"bold": True}
        assert bold_restore["fields"] == "bold"

    async def test_empty_paragraph_read_pins_its_lone_newline(self):
        # <p><b>Header</b></p><p></p>, insert at the empty paragraph's start
        # (index 8, its lone newline): the neighbour read is the character at
        # index — the empty paragraph's own plain newline — not the previous
        # paragraph's bold one, so nothing restores.
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._two_paragraph_doc(
            ("Header", {"bold": True}), ("", {})
        )
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=8,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle"]
        assert reqs[1]["updateTextStyle"]["fields"] == "weightedFontFamily,bold"

    async def test_paragraph_start_inside_a_table_cell_probes_the_cell_text(self):
        # The paragraph-start walk recurses into table cells (#1606): an
        # insert at a cell paragraph's first index inherits from that cell's
        # own first character — a probe that missed the cell's start would
        # read the table structure before it and find nothing bold.
        doc = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 6,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 6,
                                    "textRun": {"content": "Head\n", "textStyle": {}},
                                }
                            ]
                        },
                    },
                    {
                        "startIndex": 6,
                        "endIndex": 15,
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "content": [
                                                {
                                                    "startIndex": 8,
                                                    "endIndex": 13,
                                                    "paragraph": {
                                                        "elements": [
                                                            {
                                                                "startIndex": 8,
                                                                "endIndex": 13,
                                                                "textRun": {
                                                                    "content": "Bold\n",
                                                                    "textStyle": {"bold": True},
                                                                },
                                                            }
                                                        ]
                                                    },
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        },
                    },
                ]
            },
        }
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = doc
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=8,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == [
            "insertText",
            "updateTextStyle",
            "updateTextStyle",
        ]
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": 8, "endIndex": 12}
        assert bold_restore["textStyle"] == {"bold": True}

    async def test_document_first_paragraph_without_start_index_starts_at_one(self):
        # A document's very first element can carry no startIndex; the walk
        # starts its offset at 1 (#1606), so index 1 still reads as that
        # paragraph's start and the probe reads the paragraph's own first
        # character — not the character before the document's beginning.
        doc = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "endIndex": 6,
                        "paragraph": {
                            "elements": [
                                {
                                    "endIndex": 6,
                                    "textRun": {"content": "Bold\n", "textStyle": {"bold": True}},
                                }
                            ]
                        },
                    }
                ]
            },
        }
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = doc
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=1,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == [
            "insertText",
            "updateTextStyle",
            "updateTextStyle",
        ]
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": 1, "endIndex": 5}
        assert bold_restore["textStyle"] == {"bold": True}

    async def test_a_later_paragraph_without_start_index_probes_its_own_start(self):
        # #1636 item 4: the full-flow case the #1606 unit tests don't cover —
        # a paragraph past the document's first element missing its
        # startIndex. The carried offset starts it at the previous item's
        # end, the probe reads the paragraph's own first character, and the
        # bold/weight read walks the same offsets, so the bold restore
        # happens exactly as it does for an indexed paragraph.
        doc = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 6,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 6,
                                    "textRun": {"content": "Head\n", "textStyle": {}},
                                }
                            ]
                        },
                    },
                    {
                        "endIndex": 11,
                        "paragraph": {
                            "elements": [
                                {
                                    "endIndex": 11,
                                    "textRun": {
                                        "content": "Bold\n",
                                        "textStyle": {"bold": True},
                                    },
                                }
                            ]
                        },
                    },
                ]
            },
        }
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = doc
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=6,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert [next(iter(r)) for r in reqs] == [
            "insertText",
            "updateTextStyle",
            "updateTextStyle",
        ]
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": 6, "endIndex": 10}
        assert bold_restore["textStyle"] == {"bold": True}


class TestBoldRestoreFromNonTextNeighbour:
    """#1635: Docs styles inserted text from a directly bold inline image (and
    any other ParagraphElement that carries a textStyle) just as from text, so
    the bold restore must read the neighbour whatever its kind — at a
    paragraph's start and mid-paragraph. Live-confirmed for an inline image in
    the issue."""

    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    @staticmethod
    def _doc(neighbour: dict) -> dict:
        # <p>plain</p><p>{neighbour} tail</p>: the neighbour sits at [7, 8).
        return {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 7,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 7,
                                    "textRun": {"content": "plain\n", "textStyle": {}},
                                }
                            ]
                        },
                    },
                    {
                        "startIndex": 7,
                        "endIndex": 14,
                        "paragraph": {
                            "elements": [
                                {"startIndex": 7, "endIndex": 8, **neighbour},
                                {
                                    "startIndex": 8,
                                    "endIndex": 14,
                                    "textRun": {"content": " tail\n", "textStyle": {}},
                                },
                            ]
                        },
                    },
                ]
            },
        }

    async def _requests(self, doc: dict, index: int) -> list[dict]:
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = doc
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=index,
            lines=[{"text": "code", "font_family": "Courier New"}],
            ctx=self._ctx(docs_svc),
        )
        return docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]

    @staticmethod
    def _assert_restored(reqs: list[dict], index: int) -> None:
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle", "updateTextStyle"]
        assert reqs[1]["updateTextStyle"]["fields"] == "weightedFontFamily,bold"
        bold_restore = reqs[2]["updateTextStyle"]
        assert bold_restore["range"] == {"startIndex": index, "endIndex": index + 4}
        assert bold_restore["textStyle"] == {"bold": True}
        assert bold_restore["fields"] == "bold"

    _BOLD_IMAGE: ClassVar[dict] = {
        "inlineObjectElement": {"inlineObjectId": "kix.img", "textStyle": {"bold": True}}
    }

    async def test_bold_image_at_paragraph_start_restores_bold(self):
        # Insert at the paragraph's first index: the neighbour is the image itself.
        self._assert_restored(await self._requests(self._doc(self._BOLD_IMAGE), 7), 7)

    async def test_insert_right_after_bold_image_restores_bold(self):
        # Mid-paragraph, right after the image: the neighbour is the image before index.
        self._assert_restored(await self._requests(self._doc(self._BOLD_IMAGE), 8), 8)

    async def test_plain_image_sends_no_restore(self):
        plain = {"inlineObjectElement": {"inlineObjectId": "kix.img", "textStyle": {}}}
        reqs = await self._requests(self._doc(plain), 8)
        assert [next(iter(r)) for r in reqs] == ["insertText", "updateTextStyle"]

    @pytest.mark.parametrize(
        "kind, body",
        [
            ("person", {"personId": "p1", "personProperties": {"email": "a@example.com"}}),
            ("autoText", {"type": "PAGE_NUMBER"}),
            ("footnoteReference", {"footnoteId": "f1", "footnoteNumber": "1"}),
            ("richLink", {"richLinkId": "r1"}),
            ("dateElement", {"dateId": "d1"}),
        ],
    )
    async def test_other_bold_non_text_neighbours_restore_bold(self, kind, body):
        neighbour = {kind: {**body, "textStyle": {"bold": True}}}
        self._assert_restored(await self._requests(self._doc(neighbour), 8), 8)

    async def test_image_without_indices_counts_as_one_index(self):
        # A document's first element can come without startIndex/endIndex: the
        # offset carried past an image must advance by its one index, or the
        # bold run after it is read one position early and the probe misses it.
        doc = {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "kix.img",
                                        "textStyle": {},
                                    }
                                },
                                {"textRun": {"content": "B", "textStyle": {"bold": True}}},
                                {"textRun": {"content": " tail\n", "textStyle": {}}},
                            ]
                        },
                    }
                ]
            },
        }
        # "B" sits at [2, 3); an insert at 3 inherits from it.
        self._assert_restored(await self._requests(doc, 3), 3)


class TestIsParagraphStart:
    """#1606: the walk carries a missing startIndex forward from the previous
    item's endIndex, instead of defaulting every list position back to 1."""

    @staticmethod
    def _doc(second_has_start_index: bool) -> dict:
        second = {
            "endIndex": 11,
            "paragraph": {
                "elements": [
                    {
                        "endIndex": 11,
                        "textRun": {"content": "Tail\n", "textStyle": {}},
                    }
                ]
            },
        }
        if second_has_start_index:
            second["startIndex"] = 6
        return {
            "documentId": "doc1",
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 6,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 6,
                                    "textRun": {"content": "Head\n", "textStyle": {}},
                                }
                            ]
                        },
                    },
                    second,
                ]
            },
        }

    def test_a_later_paragraph_without_start_index_carries_forward(self):
        # A missing startIndex is seen on a document's first element; when it
        # isn't, the offset carries forward from the previous item's endIndex
        # (#1606), so the second paragraph still starts where the first ends.
        assert _is_paragraph_start(self._doc(second_has_start_index=False), 6)
        assert not _is_paragraph_start(self._doc(second_has_start_index=False), 7)

    def test_an_indexed_later_paragraph_is_read_from_its_own_start(self):
        assert _is_paragraph_start(self._doc(second_has_start_index=True), 6)
        assert not _is_paragraph_start(self._doc(second_has_start_index=True), 7)

    @staticmethod
    def _indexless_item(text: str) -> dict:
        """A paragraph item carrying neither startIndex nor endIndex, with one
        text run that carries neither either."""
        return {
            "paragraph": {"elements": [{"textRun": {"content": text, "textStyle": {}}}]},
        }

    def test_an_item_with_no_indices_at_all_advances_the_walk(self):
        # #1636 item 3: an item with neither startIndex nor endIndex used to
        # leave the offset at its own start, so the next item reused it; the
        # walk now advances by the item's own content — the same fallback
        # element_spans gives at element level.
        doc = {
            "body": {
                "content": [
                    self._indexless_item("Head\n"),
                    self._indexless_item("Tail\n"),
                ]
            }
        }
        assert _is_paragraph_start(doc, 6)
        assert not _is_paragraph_start(doc, 7)

    def test_two_cells_of_an_indexless_table_do_not_share_a_start(self):
        # #1636 item 2: a table's cells seed the running offset across its
        # rows, not the table's own start, so with every index missing the
        # second cell's paragraph starts after the first cell's content
        # instead of colliding with it. #1728: the reconstruction matches
        # the layout Docs really gives — the table, its row and each cell
        # take one index for their own marker — so the paragraphs sit at 4
        # and 7.
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {"content": [self._indexless_item("A\n")]},
                                        {"content": [self._indexless_item("B\n")]},
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        assert _is_paragraph_start(doc, 4)
        assert _is_paragraph_start(doc, 7)
        assert not _is_paragraph_start(doc, 1)
        assert not _is_paragraph_start(doc, 3)


class TestInsertSoftbreakParagraphExplicitNormalText:
    """#1499 item 5: the fix depends on telling None apart from an explicit
    NORMAL_TEXT — pin that the explicit one still sends updateParagraphStyle."""

    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    async def test_explicit_normal_text_still_sends_paragraph_style(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc)
        await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=10,
            lines=[{"text": "abc"}],
            named_style_type="NORMAL_TEXT",
            ctx=ctx,
        )
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        style_req = reqs[1]["updateParagraphStyle"]
        assert style_req["paragraphStyle"]["namedStyleType"] == "NORMAL_TEXT"
        assert style_req["fields"] == "namedStyleType"


# ---------------------------------------------------------------------------
# insert_doc_text: the collapsed paragraph after a doc's final table (#1439)
# ---------------------------------------------------------------------------

_COLLAPSED = {
    "lineSpacing": 1,
    "spaceAbove": {"unit": "PT"},  # the API omits a zero magnitude (checked live)
    "spaceBelow": {"unit": "PT"},
}


def _doc_ending_in_table(trailing_style=None, *, last_is_table_neighbor=True):
    content = [
        {"startIndex": 1, "endIndex": 17, "paragraph": {"paragraphStyle": {}}},
        {"startIndex": 17, "endIndex": 18, "paragraph": {"paragraphStyle": dict(_COLLAPSED)}},
        {"startIndex": 18, "endIndex": 34, "table": {"rows": 2}},
        {
            "startIndex": 34,
            "endIndex": 35,
            "paragraph": {
                "paragraphStyle": _COLLAPSED if trailing_style is None else trailing_style
            },
        },
    ]
    if not last_is_table_neighbor:
        content.insert(3, {"startIndex": 34, "endIndex": 35, "paragraph": {"paragraphStyle": {}}})
        content[-1] = {**content[-1], "startIndex": 35, "endIndex": 36}
    return {"revisionId": "rev-1", "body": {"content": content}}


class TestInsertDocTextTrailingParagraphReset:
    async def _call(self, insertions, doc=None):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.return_value = (
            doc if doc is not None else _doc_ending_in_table()
        )
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        result = await _docs_tools["insert_doc_text"](doc_id="doc1", insertions=insertions, ctx=ctx)
        call = docs_svc.documents.return_value.batchUpdate.call_args
        self.body = call.kwargs["body"] if call else None
        return result, (self.body["requests"] if call else None), docs_svc

    async def test_reset_batch_targets_the_revision_it_was_read_at(self):
        # PR #1631 QA round 1: an edit between the read and the write would leave the
        # range stale; targetRevisionId has Docs transform the batch against it.
        await self._call([{"index": 34, "text": "x"}])
        assert self.body["writeControl"] == {"targetRevisionId": "rev-1"}

    async def test_batch_without_reset_has_no_write_control(self):
        await self._call([{"index": 5, "text": "x"}])
        assert "writeControl" not in self.body

    async def test_read_asks_for_the_revision(self):
        _, _, docs_svc = await self._call([{"index": 34, "text": "x"}])
        fields = docs_svc.documents.return_value.get.call_args.kwargs["fields"]
        assert fields.startswith("revisionId,")

    @pytest.mark.parametrize("segment_id", ["", None])
    async def test_empty_segment_id_is_the_body(self, segment_id):
        # PR #1631 QA round 1: Docs reads an empty or null segmentId as the body.
        result, reqs, _ = await self._call(
            [{"index": 34, "text": "tail", "segment_id": segment_id}, {"index": 1, "text": "ab"}]
        )
        assert result["trailingParagraphReset"] is True
        assert reqs[0]["insertText"]["location"] == {"index": 34}
        assert reqs[-1]["updateParagraphStyle"]["range"] == {"startIndex": 36, "endIndex": 41}

    async def test_several_collapsed_paragraphs_after_the_table_are_reset_from_the_first(self):
        # PR #1631 QA round 1: text with a "\n" added there before #1439 left several
        # paragraphs, each with the collapse; an insert into any of them resets all.
        doc = _doc_ending_in_table()
        content = doc["body"]["content"]
        content[-1]["endIndex"] = 38
        content.append(
            {"startIndex": 38, "endIndex": 42, "paragraph": {"paragraphStyle": dict(_COLLAPSED)}}
        )
        result, reqs, _ = await self._call([{"index": 40, "text": "z"}], doc)
        assert result["trailingParagraphReset"] is True
        assert reqs[-1]["updateParagraphStyle"]["range"] == {"startIndex": 34, "endIndex": 43}

    async def test_uncollapsed_paragraph_between_breaks_the_run(self):
        # Only the paragraphs from the table to the end count: one without the
        # collapse in between means the last ones don't follow the table.
        doc = _doc_ending_in_table()
        doc["body"]["content"][-1]["paragraph"]["paragraphStyle"] = {}
        doc["body"]["content"].append(
            {"startIndex": 35, "endIndex": 36, "paragraph": {"paragraphStyle": dict(_COLLAPSED)}}
        )
        result, reqs, _ = await self._call([{"index": 35, "text": "z"}], doc)
        assert "trailingParagraphReset" not in result
        assert len(reqs) == 1

    async def test_insert_into_collapsed_paragraph_resets_its_spacing(self):
        result, reqs, _ = await self._call([{"index": 34, "text": "After"}])
        assert result == {"docId": "doc1", "insertions": 1, "trailingParagraphReset": True}
        assert reqs == [
            {"insertText": {"location": {"index": 34}, "text": "After"}},
            {
                "updateParagraphStyle": {
                    "range": {"startIndex": 34, "endIndex": 40},
                    "paragraphStyle": {},
                    "fields": "lineSpacing,spaceAbove,spaceBelow",
                }
            },
        ]

    async def test_range_counts_earlier_inserts_and_utf16_length(self):
        # An insert before the paragraph moves its start; every insert moves the end.
        # "🙂" is two UTF-16 code units.
        _, reqs, _ = await self._call(
            [{"index": 1, "text": "Lead 🙂"}, {"index": 34, "text": "a\nb🙂"}]
        )
        assert [next(iter(r)) for r in reqs] == ["insertText", "insertText", "updateParagraphStyle"]
        assert reqs[-1]["updateParagraphStyle"]["range"] == {
            "startIndex": 34 + 7,
            "endIndex": 35 + 7 + 5,
        }

    async def test_insert_elsewhere_sends_no_reset(self):
        result, reqs, _ = await self._call([{"index": 5, "text": "x"}])
        assert result == {"docId": "doc1", "insertions": 1}
        assert len(reqs) == 1

    async def test_header_insert_at_same_index_neither_reads_nor_resets(self):
        result, reqs, docs_svc = await self._call(
            [{"index": 34, "text": "x", "segment_id": "kix.h"}]
        )
        assert result == {"docId": "doc1", "insertions": 1}
        assert len(reqs) == 1
        docs_svc.documents.return_value.get.assert_not_called()

    async def test_header_insert_does_not_shift_the_range(self):
        _, reqs, _ = await self._call(
            [{"index": 1, "text": "hdr", "segment_id": "kix.h"}, {"index": 34, "text": "ab"}]
        )
        assert reqs[-1]["updateParagraphStyle"]["range"] == {"startIndex": 34, "endIndex": 37}

    @pytest.mark.parametrize(
        "style",
        [
            {},
            {"lineSpacing": 100, "spaceAbove": {"unit": "PT"}, "spaceBelow": {"unit": "PT"}},
            {"lineSpacing": 1, "spaceAbove": {"magnitude": 6, "unit": "PT"}},
            {"lineSpacing": 1, "spaceBelow": {"magnitude": 10, "unit": "PT"}},
        ],
    )
    async def test_paragraph_without_the_full_signature_is_left_alone(self, style):
        result, reqs, _ = await self._call(
            [{"index": 34, "text": "x"}], _doc_ending_in_table(style)
        )
        assert "trailingParagraphReset" not in result
        assert len(reqs) == 1

    async def test_collapsed_paragraph_not_after_a_table_is_left_alone(self):
        doc = _doc_ending_in_table(last_is_table_neighbor=False)
        result, reqs, _ = await self._call([{"index": 35, "text": "x"}], doc)
        assert "trailingParagraphReset" not in result
        assert len(reqs) == 1

    async def test_text_already_in_the_paragraph_is_reset_too(self):
        # Text written there before #1439 still has the 1% spacing; inserting
        # anywhere in that paragraph resets all of it.
        doc = _doc_ending_in_table()
        doc["body"]["content"][-1]["endIndex"] = 40
        _, reqs, _ = await self._call([{"index": 38, "text": "z"}], doc)
        assert reqs[-1]["updateParagraphStyle"]["range"] == {"startIndex": 34, "endIndex": 41}

    async def test_read_failure_returns_error_without_writing(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.get.return_value.execute.side_effect = Exception("boom")
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        result = await _docs_tools["insert_doc_text"](
            doc_id="doc1", insertions=[{"index": 34, "text": "x"}], ctx=ctx
        )
        assert result == {"error": "boom"}
        docs_svc.documents.return_value.batchUpdate.assert_not_called()


class TestInsertSoftbreakParagraphKeepsLook:
    """#1338: a font_family line keeps its neighbour's own weight as well as its bold,
    refuses an empty font before any call, and is sent against the revision it read."""

    def _ctx(self, docs_svc):
        return _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())

    @staticmethod
    def _doc(text_style: dict, revision: str | None = "rev-1") -> dict:
        doc: dict = {
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 10,
                        "paragraph": {
                            "elements": [
                                {
                                    "startIndex": 1,
                                    "endIndex": 10,
                                    "textRun": {"content": "Light te\n", "textStyle": text_style},
                                }
                            ]
                        },
                    }
                ]
            }
        }
        if revision:
            doc["revisionId"] = revision
        return doc

    async def _insert(self, docs_svc, **line):
        return await _docs_tools["insert_softbreak_paragraph"](
            doc_id="doc1",
            index=5,
            lines=[{"text": "abc", "font_family": "Courier New", **line}],
            ctx=self._ctx(docs_svc),
        )

    async def test_light_neighbour_keeps_its_weight(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc(
            {"weightedFontFamily": {"fontFamily": "Roboto", "weight": 300}}
        )
        await self._insert(docs_svc)
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert reqs[2]["updateTextStyle"] == {
            "range": {"startIndex": 5, "endIndex": 8},
            "textStyle": {"weightedFontFamily": {"fontFamily": "Courier New", "weight": 300}},
            "fields": "weightedFontFamily,bold",
        }

    async def test_read_is_masked_and_the_write_requires_its_revision(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc({"bold": True})
        await self._insert(docs_svc)
        get_kwargs = docs_svc.documents().get.call_args.kwargs
        assert get_kwargs["fields"].startswith("revisionId,namedStyles(")
        assert ",body/content(" in get_kwargs["fields"]
        body = docs_svc.documents().batchUpdate.call_args.kwargs["body"]
        assert body["writeControl"] == {"requiredRevisionId": "rev-1"}

    async def test_no_read_sends_no_write_control(self):
        docs_svc = MagicMock()
        await self._insert(docs_svc, bold=True)
        docs_svc.documents().get.assert_not_called()
        assert "writeControl" not in docs_svc.documents().batchUpdate.call_args.kwargs["body"]

    async def test_a_changed_document_reports_nothing_applied(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.return_value = self._doc({"bold": True})
        docs_svc.documents().batchUpdate().execute.side_effect = Exception(
            "The required revision ID 'rev-1' does not match the latest revision."
        )
        result = await self._insert(docs_svc)
        assert "nothing was applied" in result["error"]

    async def test_read_failure_is_named_as_the_read(self):
        docs_svc = MagicMock()
        docs_svc.documents().get().execute.side_effect = Exception("boom")
        result = await self._insert(docs_svc)
        assert result["error"] == "failed to fetch doc: boom"
        docs_svc.documents().batchUpdate.assert_not_called()

    @pytest.mark.parametrize("bad", ["", "  ", 7, ["Arial"]])
    async def test_bad_font_family_refused_before_any_call(self, bad):
        docs_svc = MagicMock()
        result = await self._insert(docs_svc, font_family=bad)
        assert result["error"].startswith("lines[0]: font_family must be")
        docs_svc.documents().get.assert_not_called()
        docs_svc.documents().batchUpdate.assert_not_called()

    async def test_null_font_family_clears_the_font_without_a_read(self):
        docs_svc = MagicMock()
        await self._insert(docs_svc, font_family=None)
        docs_svc.documents().get.assert_not_called()
        reqs = docs_svc.documents().batchUpdate.call_args.kwargs["body"]["requests"]
        assert reqs[1]["updateTextStyle"]["textStyle"] == {}
        assert reqs[1]["updateTextStyle"]["fields"] == "weightedFontFamily"


# ---------------------------------------------------------------------------
# replace_doc_text (#1204)
# ---------------------------------------------------------------------------


class TestReplaceDocText:
    """#1204: one replaceAllText per pair, in order, in one batch; per-pair counts."""

    @staticmethod
    def _svc(replies=None, tabs=None):
        docs_svc = MagicMock()
        documents = docs_svc.documents.return_value
        documents.batchUpdate.return_value.execute.return_value = {"replies": replies or []}
        documents.get.return_value.execute.return_value = {"tabs": tabs or []}
        return docs_svc

    @staticmethod
    def _ctx(docs_svc, doc_cache=None):
        return _make_ctx(docs_service=docs_svc, doc_cache=doc_cache or MagicMock())

    async def _call(self, docs_svc, **kwargs):
        kwargs.setdefault("replacements", [{"find": "{{name}}", "replace": "Ada"}])
        return await _docs_tools["replace_doc_text"](
            doc_id="doc1", ctx=self._ctx(docs_svc), **kwargs
        )

    @staticmethod
    def _requests(docs_svc):
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        return body["requests"]

    async def test_one_request_per_pair_in_order_case_sensitive_by_default(self):
        docs_svc = self._svc(
            replies=[
                {"replaceAllText": {"occurrencesChanged": 5}},
                {"replaceAllText": {"occurrencesChanged": 2}},
            ]
        )
        result = await self._call(
            docs_svc,
            replacements=[
                {"find": "{{name}}", "replace": "Ada"},
                {"find": "{{date}}", "replace": ""},
            ],
        )
        assert self._requests(docs_svc) == [
            {
                "replaceAllText": {
                    "containsText": {"text": "{{name}}", "matchCase": True},
                    "replaceText": "Ada",
                }
            },
            {
                "replaceAllText": {
                    "containsText": {"text": "{{date}}", "matchCase": True},
                    "replaceText": "",
                }
            },
        ]
        assert docs_svc.documents.return_value.batchUpdate.call_count == 1
        assert result == {
            "docId": "doc1",
            "replacements": [
                {"find": "{{name}}", "occurrences": 5},
                {"find": "{{date}}", "occurrences": 2},
            ],
            "total_occurrences": 7,
        }

    async def test_ignore_case_sends_match_case_false(self):
        docs_svc = self._svc(replies=[{"replaceAllText": {"occurrencesChanged": 3}}])
        await self._call(docs_svc, case_sensitive=False)
        assert self._requests(docs_svc)[0]["replaceAllText"]["containsText"]["matchCase"] is False

    async def test_a_pair_with_no_match_reports_zero(self):
        # Docs leaves occurrencesChanged out of a reply that changed nothing (checked live).
        docs_svc = self._svc(
            replies=[{"replaceAllText": {}}, {"replaceAllText": {"occurrencesChanged": 1}}]
        )
        result = await self._call(
            docs_svc,
            replacements=[{"find": "nomatch", "replace": "x"}, {"find": "a", "replace": "b"}],
        )
        assert "error" not in result
        assert [r["occurrences"] for r in result["replacements"]] == [0, 1]
        assert result["total_occurrences"] == 1

    async def test_no_tab_ids_reads_nothing_and_sends_no_tabs_criteria(self):
        docs_svc = self._svc(replies=[{"replaceAllText": {}}])
        await self._call(docs_svc)
        docs_svc.documents.return_value.get.assert_not_called()
        assert "tabsCriteria" not in self._requests(docs_svc)[0]["replaceAllText"]

    async def test_tab_ids_are_checked_then_sent_on_every_pair(self):
        tabs = [
            {
                "tabProperties": {"tabId": "t.0"},
                "childTabs": [
                    {
                        "tabProperties": {"tabId": "t.child"},
                        "childTabs": [{"tabProperties": {"tabId": "t.grand"}}],
                    }
                ],
            }
        ]
        docs_svc = self._svc(replies=[{"replaceAllText": {}}, {"replaceAllText": {}}], tabs=tabs)
        result = await self._call(
            docs_svc,
            replacements=[{"find": "a", "replace": "b"}, {"find": "c", "replace": "d"}],
            tab_ids=["t.grand", "t.0"],
        )
        assert "error" not in result
        get_kwargs = docs_svc.documents.return_value.get.call_args.kwargs
        assert get_kwargs["includeTabsContent"] is True
        assert get_kwargs["fields"].startswith("tabs(tabProperties(tabId),childTabs(")
        for request in self._requests(docs_svc):
            assert request["replaceAllText"]["tabsCriteria"] == {"tabIds": ["t.grand", "t.0"]}

    async def test_unknown_tab_id_is_refused_before_the_write(self):
        # Docs answers an unknown tab ID with a bare 500 (checked live).
        docs_svc = self._svc(tabs=[{"tabProperties": {"tabId": "t.0"}}])
        result = await self._call(docs_svc, tab_ids=["t.0", "t.nope", "t.nope"])
        assert result == {
            "error": "this doc has no tab with ID t.nope; a tab's ID is the ?tab= value in its URL"
        }
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"replacements": []}, "replacements list is empty"),
            ({"replacements": ["x"]}, "replacements[0] must be an object"),
            ({"replacements": [{"find": "", "replace": "x"}]}, "'find' must be non-empty"),
            ({"replacements": [{"find": None, "replace": "x"}]}, "'find' must be non-empty"),
            ({"replacements": [{"find": "a"}]}, "'replace' must be text"),
            ({"replacements": [{"find": "a", "replace": 3}]}, "'replace' must be text"),
            (
                {"replacements": [{"find": "a", "replace": "b", "replace_with": "c"}]},
                "unknown key(s) replace_with",
            ),
            ({"tab_ids": []}, "tab_ids is empty"),
            ({"tab_ids": [""]}, "every tab_ids entry"),
        ],
    )
    async def test_malformed_input_is_refused_before_any_call(self, kwargs, message):
        docs_svc = self._svc()
        result = await self._call(docs_svc, **kwargs)
        assert message in result["error"]
        docs_svc.documents.return_value.get.assert_not_called()
        docs_svc.documents.return_value.batchUpdate.assert_not_called()

    async def test_api_error_returns_error_and_marks_doc_dirty(self):
        docs_svc = self._svc()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "boom"
        )
        doc_cache = MagicMock()
        result = await _docs_tools["replace_doc_text"](
            doc_id="doc1",
            replacements=[{"find": "a", "replace": "b"}],
            ctx=self._ctx(docs_svc, doc_cache),
        )
        assert result == {"error": "boom"}
        doc_cache.mark_dirty.assert_called_with("doc1")
