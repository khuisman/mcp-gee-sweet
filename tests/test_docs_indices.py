"""Tests for docs/indices.py — Google Docs character-index helpers."""

from mcp_gee_sweet.tools.docs.indices import (
    _collect_doc_paragraphs,
    element_spans,
    isolated_bullet_run_wrap_requests,
)


def _build_doc_body(paragraph_runs: list[list[str]]) -> tuple[dict, list[tuple[int, str]]]:
    """Build a synthetic Docs API body from a list of paragraphs, each a list of
    textRun content strings (the last run of a paragraph should end in "\\n",
    matching how the real API terminates a paragraph). Returns (doc, paragraphs)
    where paragraphs is [(start_index, concatenated_text), ...] for computing
    expected offsets in tests without hand-counting characters."""
    idx = 1
    content = []
    paragraphs = []
    for runs in paragraph_runs:
        para_start = idx
        elements = []
        for text in runs:
            elements.append(
                {"startIndex": idx, "endIndex": idx + len(text), "textRun": {"content": text}}
            )
            idx += len(text)
        content.append(
            {"startIndex": para_start, "endIndex": idx, "paragraph": {"elements": elements}}
        )
        paragraphs.append((para_start, "".join(runs)))
    return {"body": {"content": content}}, paragraphs


class TestCollectDocParagraphs:
    def test_single_run_paragraph(self):
        doc, _paragraphs = _build_doc_body([["Hello world\n"]])
        result = list(_collect_doc_paragraphs(doc["body"]["content"]))
        assert result == [("Hello world\n", list(range(1, 13)))]

    def test_multi_run_paragraph_indices_stay_contiguous(self):
        doc, _ = _build_doc_body([["Contact: ", "test@example.com", " again\n"]])
        text, indices = next(_collect_doc_paragraphs(doc["body"]["content"]))
        assert text == "Contact: test@example.com again\n"
        assert indices == list(range(1, 1 + len(text)))

    def test_missing_start_index_carries_offset_forward_instead_of_dropping(self):
        # Regression: the Docs API doesn't always populate a ParagraphElement's
        # startIndex (observed on a document's very first element). The old
        # implementation silently dropped any run missing it; this run's index
        # must instead be derived from the paragraph's own startIndex.
        doc = {
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "paragraph": {
                            "elements": [{"textRun": {"content": "no index\n"}}],
                        },
                    }
                ]
            }
        }
        text, indices = next(_collect_doc_paragraphs(doc["body"]["content"]))
        assert text == "no index\n"
        assert indices == list(range(1, 1 + len(text)))

    def test_missing_start_index_at_both_levels_defaults_to_document_start(self):
        # Regression: Google Docs body content is never index 0 — when the
        # very first element of a document omits startIndex at both the
        # paragraph and its first run (the actual documented quirk), the
        # fallback must be 1, not 0.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [{"textRun": {"content": "no index anywhere\n"}}],
                        },
                    }
                ]
            }
        }
        text, indices = next(_collect_doc_paragraphs(doc["body"]["content"]))
        assert text == "no index anywhere\n"
        assert indices == list(range(1, 1 + len(text)))

    def test_astral_character_advances_offset_by_two_utf16_units(self):
        # Regression: Docs API indices are UTF-16 code units. "😀" (U+1F600) is
        # one Python character but a surrogate pair (2 units) in UTF-16 — the
        # character immediately after it must land 2 units past its own index,
        # not 1.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [{"startIndex": 1, "textRun": {"content": "hi 😀 bye\n"}}],
                        },
                    }
                ]
            }
        }
        text, indices = next(_collect_doc_paragraphs(doc["body"]["content"]))
        emoji_pos = text.index("😀")
        assert indices[emoji_pos + 1] == indices[emoji_pos] + 2

    def test_recurses_into_table_cells(self):
        doc = {
            "body": {
                "content": [
                    {
                        "startIndex": 1,
                        "endIndex": 2,
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "content": [
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {
                                                                "startIndex": 3,
                                                                "endIndex": 10,
                                                                "textRun": {
                                                                    "content": "cell one\n"
                                                                },
                                                            }
                                                        ]
                                                    }
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        },
                    }
                ]
            }
        }
        result = list(_collect_doc_paragraphs(doc["body"]["content"]))
        assert result == [("cell one\n", list(range(3, 12)))]

    def test_an_indexless_cell_paragraph_sits_at_the_running_offset(self):
        # #1740 (review): the collector used to place an index-less cell
        # paragraph at 1 — the first-element default — while
        # style._walk_body_items placed it at the running offset, where #1728's
        # real first-element table had its paragraphs (4 and 7 in the 1x2
        # case); the two agree now, so find_in_doc offsets on such a table
        # are the offsets the walk and style_doc_range work with.
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "content": [
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {"textRun": {"content": "A\n"}}
                                                        ]
                                                    }
                                                }
                                            ]
                                        },
                                        {
                                            "content": [
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {"textRun": {"content": "B\n"}}
                                                        ]
                                                    }
                                                }
                                            ]
                                        },
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        result = list(_collect_doc_paragraphs(doc["body"]["content"]))
        assert result == [("A\n", [4, 5]), ("B\n", [7, 8])]

    def test_skips_non_text_paragraph_elements(self):
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"startIndex": 1, "endIndex": 2, "pageBreak": {}},
                                {
                                    "startIndex": 2,
                                    "endIndex": 8,
                                    "textRun": {"content": "text\n"},
                                },
                            ]
                        }
                    }
                ]
            }
        }
        result = list(_collect_doc_paragraphs(doc["body"]["content"]))
        assert result == [("text\n", [2, 3, 4, 5, 6])]


class TestIsolatedBulletRunWrapRequests:
    """#727: the anchor-wrap mechanic shared by emitter.py and style.py."""

    def test_returns_insert_bullet_delete_triple_in_order(self):
        reqs = isolated_bullet_run_wrap_requests(10, 20, "BULLET_DISC_CIRCLE_SQUARE")
        assert [next(iter(r)) for r in reqs] == [
            "insertText",
            "createParagraphBullets",
            "deleteContentRange",
        ]

    def test_anchor_insert_targets_run_start(self):
        reqs = isolated_bullet_run_wrap_requests(10, 20, "BULLET_DISC_CIRCLE_SQUARE")
        assert reqs[0]["insertText"] == {"location": {"index": 10}, "text": "\n"}

    def test_bullet_range_extends_run_end_by_one_for_the_anchor(self):
        reqs = isolated_bullet_run_wrap_requests(10, 20, "NUMBERED_DECIMAL_ALPHA_ROMAN")
        assert reqs[1]["createParagraphBullets"] == {
            "range": {"startIndex": 10, "endIndex": 21},
            "bulletPreset": "NUMBERED_DECIMAL_ALPHA_ROMAN",
        }

    def test_anchor_delete_removes_exactly_the_inserted_character(self):
        reqs = isolated_bullet_run_wrap_requests(10, 20, "BULLET_DISC_CIRCLE_SQUARE")
        assert reqs[2]["deleteContentRange"] == {"range": {"startIndex": 10, "endIndex": 11}}

    def test_barrier_leaves_an_unbulleted_paragraph_before_the_anchor(self):
        # #1241: the barrier paragraph at 10 stays out of the bullet range, so the
        # range doesn't join a same-preset list ending just before it; both go.
        reqs = isolated_bullet_run_wrap_requests(
            10, 20, "NUMBERED_DECIMAL_ALPHA_ROMAN", barrier=True
        )
        assert reqs == [
            {"insertText": {"location": {"index": 10}, "text": "\n\n"}},
            {
                "createParagraphBullets": {
                    "range": {"startIndex": 11, "endIndex": 22},
                    "bulletPreset": "NUMBERED_DECIMAL_ALPHA_ROMAN",
                }
            },
            {"deleteContentRange": {"range": {"startIndex": 10, "endIndex": 12}}},
        ]


class TestElementSpans:
    """#1289 item 7: the one element-offset walk the three paragraph walkers share."""

    def test_trusts_present_indices(self):
        para = {"elements": [{"startIndex": 4, "endIndex": 7, "textRun": {"content": "abc"}}]}
        assert [(s, e) for s, e, _ in element_spans(para, 1)] == [(4, 7)]

    def test_missing_start_follows_the_element_before(self):
        para = {
            "elements": [
                {"textRun": {"content": "a😀"}},
                {"endIndex": 7, "textRun": {"content": "bcd"}},
            ]
        }
        # The emoji is two UTF-16 code units.
        assert [(s, e) for s, e, _ in element_spans(para, 1)] == [(1, 4), (4, 7)]

    def test_non_text_element_without_end_takes_one_index(self):
        para = {
            "elements": [
                {"inlineObjectElement": {"inlineObjectId": "i"}},
                {"textRun": {"content": "x"}},
            ]
        }
        assert [(s, e) for s, e, _ in element_spans(para, 5)] == [(5, 6), (6, 7)]

    def test_collect_doc_paragraphs_counts_an_image_without_an_end(self):
        # The text after it is at the index after the image, not the image's own.
        content = [
            {
                "startIndex": 1,
                "paragraph": {
                    "elements": [
                        {"inlineObjectElement": {"inlineObjectId": "i"}},
                        {"textRun": {"content": "ab\n"}},
                    ]
                },
            }
        ]
        assert list(_collect_doc_paragraphs(content)) == [("ab\n", [2, 3, 4])]
