"""Tests for the Docs -> Markdown export path (issue #300): doc_to_ast.py's Docs
API -> AST walker, ast_to_markdown.py's AST -> Markdown serializer, and the
get_doc_as_markdown tool wiring them together."""

import re
from html import escape
from unittest.mock import MagicMock
from xml.etree import ElementTree

import markdown
import pytest
from markdown_it import MarkdownIt

from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools.docs import markdown_export, md_to_html
from mcp_gee_sweet.tools.docs.ast import (
    BulletItem,
    Cell,
    Heading,
    Image,
    NamedBlock,
    Paragraph,
    RGBColor,
    Row,
    Run,
    Table,
)
from mcp_gee_sweet.tools.docs.ast_to_markdown import (
    _NESTED_TABLE_PLACEHOLDER,
    _markers_flank_image_edge,
    ast_to_markdown,
)
from mcp_gee_sweet.tools.docs.doc_to_ast import document_to_ast
from mcp_gee_sweet.tools.docs.html_parser import html_to_ast

# Strict CommonMark, plus GFM pipe tables. Python-Markdown (used by some older
# tests below) strips whitespace inside code spans and closes a fence only on an
# exact-length match, so it can't catch padding or fence-length regressions
# (#938).
_COMMONMARK = MarkdownIt("commonmark").enable("table")


def _code(text, **kwargs):
    return Run(text=text, font_family="Courier New", **kwargs)


@pytest.mark.parametrize("ticks", [3, 4, 6])
@pytest.mark.parametrize("interleaved_image", [False, True])
def test_code_block_preserves_literal_backtick_fences(ticks, interleaved_image):
    content = f"before\n{'`' * ticks}\nafter"
    runs = [Run(text=content, font_family="Courier New")]
    if interleaved_image:
        runs += [Image(src="https://example.com/image.png"), *runs]
    rendered = ast_to_markdown([Paragraph(runs=runs)])
    assert rendered.startswith("`" * (ticks + 1) + "\nbefore\n")
    tokens = _COMMONMARK.parse(rendered)
    blocks = [t.content for t in tokens if t.type == "fence"]
    expected = [content + "\n"] * (2 if interleaved_image else 1)
    assert blocks == expected
    assert sum(t.type == "image" for t in tokens for t in (t.children or [])) == int(
        interleaved_image
    )


def _para(text, style=None, bullet=None, para_style=None):
    elem = {"paragraph": {"elements": [{"textRun": {"content": text, "textStyle": style or {}}}]}}
    if bullet:
        elem["paragraph"]["bullet"] = bullet
    if para_style:
        elem["paragraph"]["paragraphStyle"] = para_style
    return elem


def _make_tool_registry():
    captured = {}
    captured_annotations = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            captured_annotations[func.__name__] = annotations
            return func

        return decorator

    return tool, captured, captured_annotations


def _make_ctx(**services):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    # get_doc_as_markdown reads through the doc cache (#1527): miss by default.
    services.setdefault("doc_cache", MagicMock(get_document=MagicMock(return_value=None)))
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


_docs_tool, _docs_tools, _docs_annotations = _make_tool_registry()
docs_module.register(_docs_tool)


class TestDocToAstParagraphs:
    def test_heading_level_from_named_style(self):
        doc = {"body": {"content": [_para("Title\n", para_style={"namedStyleType": "HEADING_2"})]}}
        nodes = document_to_ast(doc)
        assert len(nodes) == 1
        assert isinstance(nodes[0], Heading)
        assert nodes[0].level == 2
        assert nodes[0].runs[0].text == "Title"

    def test_trailing_paragraph_newline_is_stripped(self):
        doc = {"body": {"content": [_para("Hello\n")]}}
        nodes = document_to_ast(doc)
        assert nodes[0].runs[0].text == "Hello"

    def test_paragraph_that_is_only_a_newline_becomes_empty_runs(self):
        doc = {"body": {"content": [_para("\n")]}}
        nodes = document_to_ast(doc)
        assert isinstance(nodes[0], Paragraph)
        assert nodes[0].runs == []

    def test_title_and_subtitle_become_named_block(self):
        doc = {
            "body": {
                "content": [
                    _para("My Doc\n", para_style={"namedStyleType": "TITLE"}),
                    _para("A subtitle\n", para_style={"namedStyleType": "SUBTITLE"}),
                ]
            }
        }
        nodes = document_to_ast(doc)
        assert isinstance(nodes[0], NamedBlock) and nodes[0].style_type == "TITLE"
        assert isinstance(nodes[1], NamedBlock) and nodes[1].style_type == "SUBTITLE"

    def test_text_style_fields_map_onto_run(self):
        style = {
            "bold": True,
            "italic": True,
            "strikethrough": True,
            "link": {"url": "https://example.com"},
            "weightedFontFamily": {"fontFamily": "Courier New"},
            "foregroundColor": {"color": {"rgbColor": {"red": 1.0}}},
        }
        doc = {"body": {"content": [_para("styled\n", style=style)]}}
        run = document_to_ast(doc)[0].runs[0]
        assert run.bold and run.italic and run.strikethrough
        assert run.link_url == "https://example.com"
        assert run.font_family == "Courier New"
        assert run.foreground_color.red == 1.0
        assert run.foreground_color.green == 0.0

    def test_courier_new_run_converts_soft_break_to_newline(self):
        # #719: emitter.py writes a multi-line fenced code block's internal
        # line breaks as "\v" (soft break) rather than "\n", so the whole
        # block stays one Docs paragraph instead of fragmenting into one
        # paragraph per line. This is the read-side reversal.
        style = {"weightedFontFamily": {"fontFamily": "Courier New"}}
        doc = {"body": {"content": [_para("line1\vline2\vline3\n", style=style)]}}
        run = document_to_ast(doc)[0].runs[0]
        assert run.text == "line1\nline2\nline3"

    def test_non_code_run_converts_soft_break_to_newline(self):
        # #1057: a soft break in prose (insert_softbreak_paragraph) is a line
        # break too, not a raw "\v" in the exported text.
        doc = {"body": {"content": [_para("line1\vline2\v\n")]}}
        run = document_to_ast(doc)[0].runs[0]
        assert run.text == "line1\nline2\n"


class TestDocToAstBullets:
    def test_ordered_detected_from_glyph_type(self):
        doc = {
            "body": {"content": [_para("one\n", bullet={"listId": "l1", "nestingLevel": 0})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{"glyphType": "DECIMAL"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert isinstance(node, BulletItem)
        assert node.ordered is True

    def test_unordered_detected_from_glyph_symbol(self):
        doc = {
            "body": {"content": [_para("one\n", bullet={"listId": "l1", "nestingLevel": 0})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert node.ordered is False

    def test_nesting_level_maps_to_depth(self):
        doc = {
            "body": {"content": [_para("deep\n", bullet={"listId": "l1", "nestingLevel": 2})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{}, {}, {"glyphSymbol": "●"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert node.depth == 2

    def test_checked_glyph_prefix_sets_checked_and_is_stripped(self):
        doc = {
            "body": {"content": [_para("☑ Done\n", bullet={"listId": "l1", "nestingLevel": 0})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert node.checked is True
        assert node.runs[0].text == "Done"

    def test_unchecked_glyph_prefix_sets_checked_false(self):
        doc = {
            "body": {"content": [_para("☐ Todo\n", bullet={"listId": "l1", "nestingLevel": 0})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert node.checked is False
        assert node.runs[0].text == "Todo"

    def test_no_checkbox_prefix_leaves_checked_none(self):
        doc = {
            "body": {"content": [_para("plain\n", bullet={"listId": "l1", "nestingLevel": 0})]},
            "lists": {"l1": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}]}}},
        }
        node = document_to_ast(doc)[0]
        assert node.checked is None


class TestDocToAstBlockquote:
    def test_indent_and_border_left_infer_depth_one(self):
        doc = {
            "body": {
                "content": [
                    _para(
                        "quoted\n",
                        para_style={"indentStart": {"magnitude": 36}, "borderLeft": {"color": {}}},
                    )
                ]
            }
        }
        node = document_to_ast(doc)[0]
        assert node.blockquote_depth == 1

    def test_indent_without_border_left_is_not_a_blockquote(self):
        doc = {
            "body": {
                "content": [_para("indented\n", para_style={"indentStart": {"magnitude": 36}})]
            }
        }
        node = document_to_ast(doc)[0]
        assert node.blockquote_depth == 0

    def test_deeper_indent_infers_higher_depth(self):
        doc = {
            "body": {
                "content": [
                    _para(
                        "double quoted\n",
                        para_style={"indentStart": {"magnitude": 72}, "borderLeft": {"color": {}}},
                    )
                ]
            }
        }
        node = document_to_ast(doc)[0]
        assert node.blockquote_depth == 2

    def _quoted_bullet_doc(self, indent_start, level=0, level_indent=None):
        nesting = [{"glyphSymbol": "●"} for _ in range(level + 1)]
        if level_indent is not None:
            nesting[level]["indentStart"] = {"magnitude": level_indent}
        return {
            "body": {
                "content": [
                    _para(
                        "item\n",
                        bullet={"listId": "l1", "nestingLevel": level},
                        para_style={
                            "indentStart": {"magnitude": indent_start},
                            "borderLeft": {"color": {}},
                        },
                    )
                ]
            },
            "lists": {"l1": {"listProperties": {"nestingLevels": nesting}}},
        }

    def test_quoted_bullet_depth_excludes_list_level_indent(self):
        """#1056: a quoted list item's indentStart is its list level's own plus the
        quote's, so the level's share isn't quote depth."""
        doc = self._quoted_bullet_doc(108, level=1, level_indent=72)
        node = document_to_ast(doc)[0]
        assert node.depth == 1
        assert node.blockquote_depth == 1

    def test_quoted_bullet_level_indent_falls_back_to_preset(self):
        doc = self._quoted_bullet_doc(144)
        assert document_to_ast(doc)[0].blockquote_depth == 3

    def test_pre_1056_quoted_bullet_still_reads_as_quoted(self):
        """Written before #1056, the bullets call left the level's own indent only."""
        doc = self._quoted_bullet_doc(36, level_indent=36)
        assert document_to_ast(doc)[0].blockquote_depth == 1


class TestDocToAstLinks:
    """PR #976 QA round 1: Docs reports a same-document link by ID, with no
    url (live shape: `{"headingId": "h.x"}`), on text runs and images alike."""

    _BASE = "https://docs.google.com/document/d/DOC/edit"

    def _doc(self, link):
        return {
            "documentId": "DOC",
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "jump", "textStyle": {"link": link}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"link": link},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {
                "img1": {
                    "inlineObjectProperties": {
                        "embeddedObject": {"imageProperties": {"contentUri": "https://i/p.png"}}
                    }
                }
            },
        }

    @pytest.mark.parametrize(
        "link, expected",
        [
            ({"url": "https://example.com"}, "https://example.com"),
            ({"headingId": "h.abc"}, f"{_BASE}?tab=t.0#heading=h.abc"),
            ({"heading": {"id": "h.abc", "tabId": "t.7"}}, f"{_BASE}?tab=t.7#heading=h.abc"),
            ({"bookmarkId": "id.xyz"}, f"{_BASE}?tab=t.0#bookmark=id.xyz"),
            ({"bookmark": {"id": "id.xyz", "tabId": "t.2"}}, f"{_BASE}?tab=t.2#bookmark=id.xyz"),
            ({"headingId": "h.abc", "tabId": "t.3"}, f"{_BASE}?tab=t.3#heading=h.abc"),
        ],
    )
    def test_link_url_on_run_and_image(self, link, expected):
        run, image = document_to_ast(self._doc(link))[0].runs
        assert run.link_url == expected
        assert isinstance(image, Image)
        assert image.link_url == expected

    def test_internal_link_without_document_id_is_dropped(self):
        doc = self._doc({"headingId": "h.abc"})
        del doc["documentId"]
        run, image = document_to_ast(doc)[0].runs
        assert run.link_url is None
        assert image.link_url is None

    def test_heading_link_exports_as_markdown_link(self):
        md = ast_to_markdown(document_to_ast(self._doc({"headingId": "h.abc"})))
        url = f"{self._BASE}?tab=t.0#heading=h.abc"
        assert md == f"[jump]({url})[![](https://i/p.png)]({url})\n"


class TestStabilizedHeadingLinks:
    """A revision's exported heading links are written as
    '#slug' anchors by _stabilize_internal_links, and that slug must be exactly
    what anchors.py's resolver (and GitHub itself) would produce for the same
    heading — hard breaks included. A link to the wrong section is worse than
    no link, so a doc holding both a hard-break heading and a plain heading
    with the same words must keep their anchors distinct."""

    @staticmethod
    def _doc():
        def heading(heading_id, text):
            return {
                "paragraph": {
                    "paragraphStyle": {
                        "headingId": heading_id,
                        "namedStyleType": "HEADING_1",
                    },
                    "elements": [{"textRun": {"content": text, "textStyle": {}}}],
                }
            }

        def linked_run(link):
            return {
                "paragraph": {
                    "elements": [
                        {"textRun": {"content": "jump", "textStyle": {"link": link}}},
                        {"textRun": {"content": "\n", "textStyle": {}}},
                    ]
                }
            }

        return {
            "body": {
                "content": [
                    # The raw doc carries the hard break as "\v" (#1230);
                    # doc_to_ast normalizes it to "\n" inside the runs.
                    heading("h.brk", "Heading one\vheading two\n"),
                    heading("h.plain", "Heading one heading two\n"),
                    linked_run({"headingId": "h.brk"}),
                ]
            }
        }

    def _link(self, doc, paragraph_index):
        elements = doc["body"]["content"][paragraph_index]["paragraph"]["elements"]
        return elements[0]["textRun"]["textStyle"]["link"]

    def test_hard_break_heading_link_gets_break_free_slug(self):
        # GitHub's own anchor for "Heading one<br>heading two" is
        # "heading-oneheading-two" — the exported link must say the same,
        # not spell the break as a hyphen.
        from mcp_gee_sweet.tools.docs.markdown_export import _stabilize_internal_links

        doc = self._doc()
        _stabilize_internal_links(doc)
        assert self._link(doc, 2) == {"url": "#heading-oneheading-two"}

    def test_hard_break_and_plain_heading_links_stay_distinct(self):
        # With the break slugified as a hyphen, BOTH headings' links read
        # "#heading-one-heading-two" and the hard-break heading's link
        # resolved to the plain heading.
        from mcp_gee_sweet.tools.docs.markdown_export import _stabilize_internal_links

        doc = self._doc()
        doc["body"]["content"].append(
            {
                "paragraph": {
                    "elements": [
                        {
                            "textRun": {
                                "content": "jump too",
                                "textStyle": {"link": {"headingId": "h.plain"}},
                            }
                        },
                        {"textRun": {"content": "\n", "textStyle": {}}},
                    ]
                }
            }
        )
        _stabilize_internal_links(doc)
        assert self._link(doc, 2) == {"url": "#heading-oneheading-two"}
        assert self._link(doc, 3) == {"url": "#heading-one-heading-two"}

    def test_exported_slug_round_trips_through_the_resolver(self):
        # End to end: the slug the export writes must resolve, via the exact
        # raw heading texts _walk_headings_and_anchor_runs would collect, back
        # to the very heading the link points at.
        from mcp_gee_sweet.tools.docs.anchors import resolve_heading_anchor
        from mcp_gee_sweet.tools.docs.markdown_export import _stabilize_internal_links

        doc = self._doc()
        _stabilize_internal_links(doc)
        slug = self._link(doc, 2)["url"]
        # Exactly what the write side's _walk_headings_and_anchor_runs
        # collects for the same doc — raw textRun content, trailing "\n"
        # stripped, "\v" intact — gathered here rather than hard-coded, so a
        # change to the walker can't silently desync this round trip.
        from mcp_gee_sweet.tools.docs.content import _walk_headings_and_anchor_runs

        walked_headings, _anchor_runs = _walk_headings_and_anchor_runs(doc["body"]["content"])
        raw_headings = [text for text, _heading_id in walked_headings]
        assert resolve_heading_anchor(slug, raw_headings) == 0


class TestDocToAstImages:
    def test_inline_object_resolves_to_image(self):
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"inlineObjectElement": {"inlineObjectId": "img1"}},
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {
                "img1": {
                    "inlineObjectProperties": {
                        "embeddedObject": {
                            "title": "A photo",
                            "imageProperties": {"contentUri": "https://example.com/img.png"},
                            "size": {
                                "width": {"magnitude": 100.0},
                                "height": {"magnitude": 50.0},
                            },
                        }
                    }
                }
            },
        }
        node = document_to_ast(doc)[0]
        image = node.runs[0]
        assert isinstance(image, Image)
        assert image.src == "https://example.com/img.png"
        assert image.alt == "A photo"
        assert image.width == 100.0
        assert image.link_url is None

    def test_linked_inline_object_carries_link_url(self):
        # #951: shape confirmed live, the link sits on the element's own textStyle.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"link": {"url": "https://x.com/t"}},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {
                "img1": {
                    "inlineObjectProperties": {
                        "embeddedObject": {
                            "imageProperties": {"contentUri": "https://example.com/img.png"},
                        }
                    }
                }
            },
        }
        image = document_to_ast(doc)[0].runs[0]
        assert isinstance(image, Image)
        assert image.link_url == "https://x.com/t"
        assert ast_to_markdown(document_to_ast(doc)) == (
            "[![](https://example.com/img.png)](https://x.com/t)\n"
        )

    def test_inline_object_with_no_content_uri_is_dropped(self):
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"inlineObjectElement": {"inlineObjectId": "img1"}},
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {
                "img1": {"inlineObjectProperties": {"embeddedObject": {"imageProperties": {}}}}
            },
        }
        node = document_to_ast(doc)[0]
        assert node.runs == []


class TestImageSpanStyle:
    """#1509: the read side records an inline image's own character style, and
    the export keeps an emphasis span open across an image that shares it, so
    a Doc written from `**bold ![logo](x) image**` reads back as the same
    Markdown instead of three spans with a plain image in the middle."""

    _URI = "https://example.com/img.png"

    @staticmethod
    def _embedded(title="logo"):
        return {
            "inlineObjectProperties": {
                "embeddedObject": {
                    "title": title,
                    "imageProperties": {"contentUri": "https://example.com/img.png"},
                }
            }
        }

    def _doc(self, before, image_style, after, extra_elements=()):
        elements = [
            {"textRun": {"content": before, "textStyle": {"bold": True}}},
            {
                "inlineObjectElement": {
                    "inlineObjectId": "img1",
                    "textStyle": {"bold": True, **image_style},
                }
            },
            *extra_elements,
            {"textRun": {"content": after, "textStyle": {"bold": True}}},
        ]
        return {
            "body": {"content": [{"paragraph": {"elements": elements}}]},
            "inlineObjects": {"img1": self._embedded()},
        }

    def test_reads_the_images_own_character_style(self):
        # The live shape #1509 confirmed: the image's inlineObjectElement carries
        # the span's bold on its own textStyle, next to the link (#951).
        doc = self._doc("bold ", {}, " image\n")
        image = document_to_ast(doc)[0].runs[1]
        assert isinstance(image, Image)
        assert image.bold is True
        assert image.alt == "logo"

    def test_bold_span_stays_open_across_the_image(self):
        doc = self._doc("bold ", {}, " image\n")
        assert ast_to_markdown(document_to_ast(doc)) == f"**bold ![logo]({self._URI}) image**\n"
        tokens = _COMMONMARK.parse(ast_to_markdown(document_to_ast(doc)))
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        # One strong span, opened before the text and closed after it, with
        # the image inside it — not three separate spans around a plain image.
        assert "strong_open" in types and "strong_close" in types
        assert types.index("strong_open") < types.index("image") < types.index("strong_close")

    def test_image_style_field_list_mirrors_the_write_side(self):
        # The same fields emitter._character_text_style writes on an image
        # (#1475), including the ones Markdown has no syntax for: they ride on
        # the AST, as a run's do, and are lost in Markdown the same way.
        doc = self._doc(
            "bold ",
            {
                "italic": True,
                "underline": True,
                "strikethrough": True,
                "baselineOffset": "SUPERSCRIPT",
                "smallCaps": True,
                "backgroundColor": {"color": {"rgbColor": {"red": 1.0}}},
                "weightedFontFamily": {"fontFamily": "Courier New"},
            },
            " image\n",
        )
        image = document_to_ast(doc)[0].runs[1]
        assert isinstance(image, Image)
        assert image.italic is True
        assert image.underline is True
        assert image.strikethrough is True
        assert image.baseline_offset == "SUPERSCRIPT"
        assert image.small_caps is True
        assert image.background_color == RGBColor(1.0, 0.0, 0.0)
        assert image.font_family == "Courier New"

    def test_size_and_color_stay_the_paragraphs(self):
        # The write side never styles fontSize or foregroundColor on an image
        # (_IMAGE_TEXT_STYLE_FIELDS), so the read side doesn't invent fields
        # an Image doesn't even have. Asserted on the paragraph's runs, which
        # DO read them — the previous form asserted only hasattr() on the
        # Image, which can't fail while the dataclass has no such field
        # (#1583).
        size = {"fontSize": {"magnitude": 12.0, "unit": "PT"}}
        color = {"foregroundColor": {"color": {"rgbColor": {"red": 1.0}}}}
        run_ts = {"bold": True, **size, **color}
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "bold ", "textStyle": run_ts}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": run_ts,
                                    }
                                },
                                {"textRun": {"content": " image\n", "textStyle": run_ts}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        before, image, after = document_to_ast(doc)[0].runs
        assert isinstance(image, Image)
        # The size and color stay the paragraph's: the runs keep reading
        # them...
        assert before.font_size == 12.0
        assert before.foreground_color == RGBColor(1.0, 0.0, 0.0)
        assert after.font_size == 12.0
        assert after.foreground_color == RGBColor(1.0, 0.0, 0.0)
        # ...and the image carries only the style it shares with them — the
        # fields its own textStyle also carries size and color in are
        # ignored for it, because _character_style has no such fields to
        # read into an Image at all (#1583). Asserted on the image itself,
        # so a future Image that grows the fields and starts reading them
        # turns this red (#1667), where the old hasattr()/key asserts
        # passed no matter what (#1644).
        assert image.bold is True
        assert image.italic is None
        assert getattr(image, "font_size", None) is None
        assert getattr(image, "foreground_color", None) is None

    def test_italic_and_strike_wrap_the_same_span(self):
        style = {"italic": True, "strikethrough": True}
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "a ", "textStyle": style}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": style,
                                    }
                                },
                                {"textRun": {"content": " b\n", "textStyle": style}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        # The image shares the italic and the strike, so both stay open across
        # it, the strike inside the italic — the order _render_plain_run writes.
        assert ast_to_markdown(document_to_ast(doc)) == f"*~~a ![logo]({self._URI}) b~~*\n"

    def test_lone_styled_image_keeps_its_own_markers(self):
        # No run shares the span; the image's own markers are the only way the
        # style survives export at all.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert ast_to_markdown(document_to_ast(doc)) == f"**![logo]({self._URI})**\n"

    def test_style_with_no_markdown_syntax_renders_plain(self):
        # Underline, highlight, superscript, small caps and a code font have no
        # Markdown marker — the same limitation a run's style has.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {
                                            "underline": True,
                                            "baselineOffset": "SUPERSCRIPT",
                                        },
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert ast_to_markdown(document_to_ast(doc)) == f"![logo]({self._URI})\n"

    def test_unstyled_image_between_bold_runs_still_splits(self):
        # Only an image that shares the span keeps it open; a plain one doesn't
        # join, exactly as before.
        doc = self._doc("bold ", {"bold": False}, " image\n")
        doc["body"]["content"][0]["paragraph"]["elements"][1]["inlineObjectElement"][
            "textStyle"
        ] = {}
        assert ast_to_markdown(document_to_ast(doc)) == (
            f"**bold** ![logo]({self._URI}) **image**\n"
        )

    def test_edge_break_keeps_the_span_closed(self):
        # A break at the boundary would land inside the markers; the runs stay
        # apart, as _coalesce_plain_runs keeps runs apart. The image still
        # joins the run before it — the break is between it and the next run.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "a", "textStyle": {"bold": True}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\nb\n", "textStyle": {"bold": True}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert ast_to_markdown(document_to_ast(doc)) == f"**a![logo]({self._URI})**<br>**b**\n"

    def test_linked_span_wraps_the_images_bare(self):
        # The span's one link wraps the whole body; the image's link is that
        # same link, so it renders bare instead of nesting a link in a link.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "textRun": {
                                        "content": "a ",
                                        "textStyle": {"bold": True, "link": {"url": "https://u"}},
                                    }
                                },
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {
                                            "bold": True,
                                            "link": {"url": "https://u"},
                                        },
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " b\n",
                                        "textStyle": {"bold": True, "link": {"url": "https://u"}},
                                    }
                                },
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert (
            ast_to_markdown(document_to_ast(doc)) == f"[**a ![logo]({self._URI}) b**](https://u)\n"
        )

    def test_cell_keeps_the_span_open_across_the_image(self):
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
                                                            {
                                                                "textRun": {
                                                                    "content": "a ",
                                                                    "textStyle": {"bold": True},
                                                                }
                                                            },
                                                            {
                                                                "inlineObjectElement": {
                                                                    "inlineObjectId": "img1",
                                                                    "textStyle": {"bold": True},
                                                                }
                                                            },
                                                            {
                                                                "textRun": {
                                                                    "content": " b",
                                                                    "textStyle": {"bold": True},
                                                                }
                                                            },
                                                        ]
                                                    }
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert ast_to_markdown(document_to_ast(doc)) == (
            f"| **a ![logo]({self._URI}) b** |\n| --- |\n"
        )

    def test_code_run_breaks_the_span(self):
        # A code run is not emphasis: a group never forms across it, and the
        # parts join without a separator, as they always have.
        doc = self._doc(
            "a",
            {},
            "b\n",
            extra_elements=[
                {
                    "textRun": {
                        "content": "`c`",
                        "textStyle": {"weightedFontFamily": {"fontFamily": "Courier New"}},
                    }
                }
            ],
        )
        elements = doc["body"]["content"][0]["paragraph"]["elements"]
        elements[1], elements[2] = elements[2], elements[1]
        assert ast_to_markdown(document_to_ast(doc)) == (
            f"**a**`` `c` ``**![logo]({self._URI})b**\n"
        )

    def test_ast_level_round_trip_keeps_one_span(self):
        # The write side reads `**bold ![logo](x) image**` into the same AST
        # (#1475); the export of that AST writes the same Markdown back.
        source = f"**bold ![logo]({self._URI}) image**"
        ast = html_to_ast(md_to_html._md_to_html(source))
        assert ast_to_markdown(ast) == source + "\n"

    def test_a_styled_image_touching_a_word_falls_back_to_split(self):
        # #1509 review: `see**![logo](u)**` — the opening ** sits between "e"
        # and "!", is not left-flanking, and CommonMark reads literal asterisks.
        # A digit before it breaks the same way. The span falls back to the
        # split rendering, the image bare, as before.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "see", "textStyle": {}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"see![logo]({self._URI})\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        assert "strong_open" not in [c.type for c in inline.children]

    def test_a_span_ending_in_an_image_falls_back_before_a_word(self):
        # The closing marker's mirror case: `**a ![logo](u)**b` — a closing **
        # before an alphanumeric, preceded by ")", is not right-flanking, and
        # the bold is lost. Split rendering keeps the run bold and the image
        # bare, as before.
        doc = self._doc("a ", {}, "b\n")
        doc["body"]["content"][0]["paragraph"]["elements"][2]["textRun"]["textStyle"] = {}
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"**a** ![logo]({self._URI})b\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_close") < types.index("image")

    def test_a_span_ending_in_an_image_falls_back_before_a_styled_run(self):
        # #1530 review: a next run with its own emphasis writes its `*`
        # directly after the span's closing `**` when it starts with no
        # whitespace, and the two merge into one `***` run the parser reads
        # as neither span — `**bold ![logo](u)***it*` would lose the bold.
        # A letter or digit next door already falls back; this pins the run
        # that starts with punctuation, which the alphanumeric test misses.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "bold ", "textStyle": {"bold": True}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": "(it)",
                                        "textStyle": {"italic": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"**bold** ![logo]({self._URI})*(it)*\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_close") < types.index("image")
        assert types.index("image") < types.index("em_open")

    def test_a_span_starting_with_an_image_falls_back_after_a_styled_run(self):
        # The opening marker's mirror of the same review: `*it***![logo](u)
        # bold**` — the italic run's closing `*` merges with the span's
        # opening `**` into one `***` run, and the bold is lost. The
        # previous rendered part ending in `*` now falls back too, keeping
        # the image bare and the runs styled, as before.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "it", "textStyle": {"italic": True}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " bold",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"*it*![logo]({self._URI}) **bold**\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("em_close") < types.index("image")
        assert types.index("image") < types.index("strong_open")

    def test_a_styled_image_falls_back_beside_an_emoji(self):
        # #1583: isalnum() didn't see a break beside an emoji or a symbol,
        # but GitHub's cmark-gfm breaks the emphasis there too — a marker
        # isn't flanking beside a character that is neither whitespace nor
        # punctuation. The span falls back to the split rendering.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "\U0001f44d", "textStyle": {}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"\U0001f44d![logo]({self._URI})\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        assert "strong_open" not in [c.type for c in inline.children]

    def test_the_grouped_form_beside_an_emoji_still_reimports_styled(self):
        # #1644: the fallback beside an emoji matches GitHub's cmark-gfm,
        # which breaks the flanking there — but markdown-it-py 4.3
        # (CommonMark 0.31.2, the re-import side) counts an emoji as
        # punctuation and keeps the grouped span, so `\U0001F44D**![logo](u)
        # b**` would still re-import with a bold image. The trade-off is
        # deliberate — GitHub's rendering wins, the round trip loses the
        # image's style — and documented in known-limitations.
        tokens = _COMMONMARK.parse(f"\U0001f44d**![logo]({self._URI}) b**\n")
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_open") < types.index("image") < types.index("strong_close")

    def test_an_empty_part_hides_no_letter_from_the_flank_check(self):
        # #1644: the opening-side check read only the last rendered part,
        # where an empty part — an empty styled run renders as one — hid
        # the letter before it, and `see`, an empty run, then the span
        # exported its literal asterisks. The check reads past empty parts
        # now, and an empty run inside the span is skipped to the first
        # member that renders.
        runs = [
            Run("see"),
            Run("", italic=True),
            Image(src=self._URI, alt="logo", bold=True),
            Run(" b", bold=True),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"see![logo]({self._URI}) **b**\n"
        runs = [
            Run("see"),
            Run("", bold=True),
            Image(src=self._URI, alt="logo", bold=True),
            Run(" b", bold=True),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"see![logo]({self._URI}) **b**\n"

    def test_a_live_strike_marker_beside_a_struck_span_falls_back(self):
        # #1644: a struck neighbour's own `~~` and a struck span's opening
        # marker merge into one delimiter run — `~~a~~` beside
        # `~~![logo](u)` read as `~~a~~~~~~...` — where the marker-merge
        # guard checked only `*`, and only for bold or italic. Both sides
        # of the guard read the span's own marker kind now.
        runs = [
            Run("a", strikethrough=True),
            Run("", italic=True),
            Image(src=self._URI, alt="logo", strikethrough=True),
            Run(" b", strikethrough=True),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"~~a~~![logo]({self._URI}) ~~b~~\n"
        # The closing side's mirror: a next run carrying strike writes its
        # `~~` directly after the span's closing one.
        group = [
            Run("b", strikethrough=True),
            Image(src=self._URI, alt="logo", strikethrough=True),
        ]
        nxt = Run("c", strikethrough=True)
        assert _markers_flank_image_edge(
            group, ["x"], [group[0], group[1], nxt], 2, (False, False, True, None)
        )
        # A live `*` before a strike span still reads as punctuation: the
        # kinds don't merge, and the span keeps its markers.
        assert not _markers_flank_image_edge(
            [Image(src=self._URI, alt="logo", strikethrough=True), Run(" b", strikethrough=True)],
            ["*a*"],
            [],
            2,
            (False, False, True, None),
        )

    def test_a_linked_or_code_run_after_the_span_no_longer_falls_back(self):
        # #1644: the next-side check read the run's raw text, where a linked
        # run renders starting "[" and a code run with a backtick — both
        # punctuation — so the span fell back for nothing and the image lost
        # its style on the re-import. Their own markers sit inside the
        # brackets and between backticks, so they can't merge with the
        # span's either.
        runs = [
            Run("a ", bold=True),
            Image(src=self._URI, alt="logo", bold=True),
            Run("b", bold=True, link_url="https://x.y"),
        ]
        md = ast_to_markdown([Paragraph(runs=runs)])
        assert md == f"**a ![logo]({self._URI})**[**b**](https://x.y)\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_open") < types.index("image") < types.index("strong_close")
        runs = [
            Run("a ", bold=True),
            Image(src=self._URI, alt="logo", bold=True),
            Run("b", bold=True, font_family="Courier New"),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"**a ![logo]({self._URI})**`b`\n"

    def test_only_commonmark_whitespace_leaves_the_flanking_rule_met(self):
        # #1644: `str.isspace()` also counted \x85, \x1c-\x1f and the
        # U+2028/U+2029 separators, which no parser reads as whitespace, and
        # an ASCII control character counted as punctuation — CommonMark
        # reads both as neither, like a letter beside the marker.
        for ch in ("\x85", "\x1c", "\x01", "\u2028"):
            runs = [
                Run(f"a{ch}"),
                Image(src=self._URI, alt="logo", bold=True),
                Run(" b", bold=True),
            ]
            assert ast_to_markdown([Paragraph(runs=runs)]) == f"a{ch}![logo]({self._URI}) **b**\n"
        # A real space still satisfies the flanking rule, and the span keeps
        # its markers.
        runs = [Run("a "), Image(src=self._URI, alt="logo", bold=True), Run(" b", bold=True)]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"a **![logo]({self._URI}) b**\n"

    def test_markers_of_different_kinds_beside_the_span_stay_grouped(self):
        # #1667: the merge guard compared presence, not kind. A struck image
        # span before a bold run writes `~~` beside `**`, and a `~~x~~`
        # before a bold+struck span's `**~~`, neither of which can merge —
        # both stayed grouped before #1654 and split on it. The guard reads
        # the marker kind that actually sits at the edge now: `*` for a
        # bold or italic span, `~` for a strike-only one, and falls back
        # only when the neighbour carries the same kind.
        runs = [
            Image(src=self._URI, alt="l", strikethrough=True),
            Run("(b)", bold=True),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"~~![l]({self._URI})~~**(b)**\n"
        runs = [
            Run("x ", strikethrough=True),
            Image(src=self._URI, alt="l", bold=True, strikethrough=True),
            Run(" b", bold=True, strikethrough=True),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"~~x~~ **~~![l]({self._URI}) b~~**\n"
        # The matching-kind cases still fall back, as #1654 pinned: a
        # struck neighbour's live `~~` merges with a struck span's marker.
        assert _markers_flank_image_edge(
            [Image(src=self._URI, alt="l", strikethrough=True), Run(" b", strikethrough=True)],
            ["~~x~~"],
            [],
            2,
            (False, False, True, None),
        )
        assert _markers_flank_image_edge(
            [Run(" b", bold=True), Image(src=self._URI, alt="l", bold=True)],
            [],
            [Run(" b", bold=True), Image(src=self._URI, alt="l", bold=True), Run("(c)", bold=True)],
            2,
            (True, False, False, None),
        )

    def test_an_empty_run_beside_the_span_hides_no_breaking_char(self):
        # #1667 (folded from #1654's review): the closing side read
        # items[next_i] raw, so an empty run there hid the next character
        # and the grouped form exported `**a ![logo](u)**b`, whose closing
        # `**` isn't right-flanking — the image's bold was lost on the
        # re-import. The guard reads past empty runs to the member that
        # renders, the mirror of the parts skip on the previous side.
        runs = [
            Run("a ", bold=True),
            Image(src=self._URI, alt="logo", bold=True),
            Run("", italic=True),
            Run("b"),
        ]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"**a** ![logo]({self._URI})b\n"

    def test_a_span_edge_run_of_parser_whitespace_stays_inside_the_markers(self):
        # #1667 (folded): _render_span's edge split read str.isspace(), so a
        # run made only of \x85 — not whitespace to any parser — moved
        # outside the markers, and the closing `**` beside it wasn't
        # right-flanking: the bold was lost. The split reads CommonMark's
        # whitespace set now, and such a run stays inside the span.
        runs = [
            Image(src=self._URI, alt="l", bold=True),
            Run("\x85", bold=True),
            Run("b"),
        ]
        md = ast_to_markdown([Paragraph(runs=runs)])
        assert md == f"**![l]({self._URI})\x85**b\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_open") < types.index("image") < types.index("strong_close")

    def test_a_span_ending_in_an_image_falls_back_before_an_emoji(self):
        # The closing marker's mirror: `**a ![logo](u)**\U0001F44D` — the
        # emoji after the span's closing marker breaks its flanking on
        # GitHub's cmark-gfm, where a word always did (#1583).
        doc = self._doc("a ", {}, "\U0001f44d\n")
        doc["body"]["content"][0]["paragraph"]["elements"][2]["textRun"]["textStyle"] = {}
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"**a** ![logo]({self._URI})\U0001f44d\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_close") < types.index("image")

    def test_a_linked_span_keeps_its_wrap_after_an_emoji(self):
        # #1610 review: a span that takes its own link wrap puts its markers
        # inside the brackets — `\U0001F44D[**![logo](u) b**](L)` — so the
        # character outside never touches them and the flanking break beside
        # an emoji or a symbol doesn't apply; the span keeps its wrap, where
        # a bare-marker span still falls back beside one.
        link = {"url": "https://example.com/target"}
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "\U0001f44d", "textStyle": {}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " b",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == (f"\U0001f44d[**![logo]({self._URI}) b**](https://example.com/target)\n")
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        # One link around one strong span around the image — not the split
        # rendering with the image bare and the link in two.
        assert (
            types.index("link_open")
            < types.index("strong_open")
            < types.index("image")
            < types.index("strong_close")
            < types.index("link_close")
        )

    def test_a_linked_span_keeps_its_wrap_before_an_emoji(self):
        # The closing-marker mirror of the test above: the emoji sits after
        # the wrap's `)`, never beside a marker.
        link = {"url": "https://example.com/target"}
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "textRun": {
                                        "content": "a ",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {"textRun": {"content": "\U0001f44d", "textStyle": {}}},
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == (f"[**a ![logo]({self._URI})**](https://example.com/target)\U0001f44d\n")
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert (
            types.index("link_open")
            < types.index("strong_open")
            < types.index("image")
            < types.index("strong_close")
            < types.index("link_close")
        )

    def test_a_letter_beside_a_linked_span_keeps_it_too(self):
        # #1610 review: the same wrap keeps the span beside a letter — the
        # wrap's bracket is between the letter and the marker, so the
        # flanking rule can't see the letter at all, where a bare-marker
        # span beside a letter has always fallen back.
        link = {"url": "https://example.com/target"}
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "x", "textStyle": {}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " b",
                                        "textStyle": {"bold": True, "link": link},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"x[**![logo]({self._URI}) b**](https://example.com/target)\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert "strong_open" in types and "strong_close" in types

    def test_a_styled_image_keeps_its_span_beside_punctuation(self):
        # The other side of #1583's character class: whitespace and Unicode
        # punctuation leave the flanking rule satisfied, so a span beside an
        # opening parenthesis still forms, unlike beside a letter or an
        # emoji.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {"textRun": {"content": "(", "textStyle": {}}},
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " b",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": ")", "textStyle": {}}},
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"(**![logo]({self._URI}) b**)\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("strong_open") < types.index("image")
        assert types.index("image") < types.index("strong_close")

    def test_a_styled_image_falls_back_after_a_backslash_ending_styled_run(self):
        # #1583: an italic run "a\" renders `*a\\*` — an escaped
        # backslash followed by a live closing marker. The old
        # endswith("\\\\*") guard misread that as an escaped marker and
        # let the span form, so the run's `*` and the span's `**` merged
        # into one `***` run the parser reads as neither span. Backslash
        # parity now decides: the marker is live, so the span falls back.
        doc = {
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "elements": [
                                {
                                    "textRun": {
                                        "content": "a\\",
                                        "textStyle": {"italic": True},
                                    }
                                },
                                {
                                    "inlineObjectElement": {
                                        "inlineObjectId": "img1",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {
                                    "textRun": {
                                        "content": " b",
                                        "textStyle": {"bold": True},
                                    }
                                },
                                {"textRun": {"content": "\n", "textStyle": {}}},
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == f"*a\\\\*![logo]({self._URI}) **b**\n"
        tokens = _COMMONMARK.parse(md)
        [inline] = [t for t in tokens if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert types.index("em_close") < types.index("image")
        assert types.index("image") < types.index("strong_open")

    def test_an_edge_break_stays_outside_the_spans_link(self):
        # #1509 review: a span starting with a line break (a table cell's
        # second paragraph) put its <br> inside the link. The span's outer
        # edges now keep the breaks outside, as _render_run does for a run.
        link = {"url": "https://u"}
        style = {"bold": True, "link": link}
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
                                                            {
                                                                "textRun": {
                                                                    "content": "x\n",
                                                                    "textStyle": {},
                                                                }
                                                            }
                                                        ]
                                                    }
                                                },
                                                {
                                                    "paragraph": {
                                                        "elements": [
                                                            {
                                                                "textRun": {
                                                                    "content": "a ",
                                                                    "textStyle": style,
                                                                }
                                                            },
                                                            {
                                                                "inlineObjectElement": {
                                                                    "inlineObjectId": "img1",
                                                                    "textStyle": style,
                                                                }
                                                            },
                                                            {
                                                                "textRun": {
                                                                    "content": " b\n",
                                                                    "textStyle": style,
                                                                }
                                                            },
                                                        ]
                                                    }
                                                },
                                            ]
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            },
            "inlineObjects": {"img1": self._embedded()},
        }
        assert ast_to_markdown(document_to_ast(doc)) == (
            f"| x<br>[**a ![logo]({self._URI}) b**](https://u) |\n| --- |\n"
        )


class TestDocToAstTables:
    def test_simple_table_round_trips_rows_and_cells(self):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {"tableCellStyle": {}, "content": [_para("a\n")]},
                                        {"tableCellStyle": {}, "content": [_para("b\n")]},
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        assert isinstance(table, Table)
        assert len(table.rows) == 1
        assert len(table.rows[0].cells) == 2
        assert table.rows[0].cells[0].children[0].text == "a"
        assert table.rows[0].cells[1].children[0].text == "b"

    def test_colspan_and_rowspan_read_from_cell_style(self):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {"columnSpan": 2, "rowSpan": 3},
                                            "content": [_para("merged\n")],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        cell = table.rows[0].cells[0]
        assert cell.colspan == 2
        assert cell.rowspan == 3

    def test_colspan_phantom_cell_in_same_row_is_skipped_not_treated_as_real(self):
        # Google's Docs API leaves a real (empty) physical tableCells[] entry
        # for the position a colspan absorbs — confirmed live (#591 QA round
        # 1): a colspan=2 header row actually has TWO physical cell entries,
        # not one. Treating the phantom as a real cell produced an extra
        # blank column.
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {"columnSpan": 2},
                                            "content": [_para("Merged\n")],
                                        },
                                        {
                                            "tableCellStyle": {"columnSpan": 1},
                                            "content": [_para("\n")],
                                        },
                                    ]
                                },
                                {
                                    "tableCells": [
                                        {"tableCellStyle": {}, "content": [_para("a\n")]},
                                        {"tableCellStyle": {}, "content": [_para("b\n")]},
                                    ]
                                },
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        assert len(table.rows[0].cells) == 1
        assert table.rows[0].cells[0].colspan == 2
        assert table.rows[0].cells[0].children[0].text == "Merged"
        assert len(table.rows[1].cells) == 2

    def test_rowspan_phantom_cell_in_later_row_is_skipped_and_sibling_survives(self):
        # The rowspan mirror of the colspan case above: the row a rowspan
        # reaches into has its own empty phantom physical cell at the covered
        # position — confirmed live to otherwise silently drop that row's own
        # real trailing cell (e.g. "b2" in a 2-column table).
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {"rowSpan": 2},
                                            "content": [_para("Tall\n")],
                                        },
                                        {"tableCellStyle": {}, "content": [_para("b1\n")]},
                                    ]
                                },
                                {
                                    "tableCells": [
                                        {"tableCellStyle": {}, "content": [_para("\n")]},
                                        {"tableCellStyle": {}, "content": [_para("b2\n")]},
                                    ]
                                },
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        assert len(table.rows[0].cells) == 2
        assert table.rows[0].cells[0].rowspan == 2
        # The phantom is consumed silently; only the real trailing cell survives.
        assert len(table.rows[1].cells) == 1
        assert table.rows[1].cells[0].children[0].text == "b2"

    def test_nested_table_is_a_table_child_in_cell_children(self):
        inner_table_elem = {
            "table": {
                "tableRows": [
                    {"tableCells": [{"tableCellStyle": {}, "content": [_para("inner\n")]}]}
                ]
            }
        }
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {},
                                            "content": [_para("outer\n"), inner_table_elem],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        outer = document_to_ast(doc)[0]
        children = outer.rows[0].cells[0].children
        assert isinstance(children[0], Run) and children[0].text == "outer"
        assert isinstance(children[1], Table)

    def test_multiple_paragraphs_in_a_cell_are_newline_joined(self):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {},
                                            "content": [_para("line1\n"), _para("line2\n")],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        text = "".join(r.text for r in table.rows[0].cells[0].children)
        assert text == "line1\nline2"

    def test_blank_spacer_paragraph_in_a_cell_is_preserved_not_dropped(self):
        # A blank spacer paragraph between two lines of real text (#594) used
        # to be `continue`d past entirely in _cell_content_to_children,
        # silently collapsing "Line 1", blank, "Line 2" into a single
        # "\n"-joined "Line 1\nLine 2" — indistinguishable from a cell with no
        # spacer at all. The spacer must still show up as a second newline.
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {},
                                            "content": [
                                                _para("Line 1\n"),
                                                _para("\n"),
                                                _para("Line 2\n"),
                                            ],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        text = "".join(r.text for r in table.rows[0].cells[0].children)
        assert text == "Line 1\n\nLine 2"

    def test_trailing_spacer_paragraph_in_a_cell_leaves_a_trailing_newline(self):
        # QA round 2 (#594): a spacer at the very end of a cell — as opposed
        # to one sandwiched between two real lines (the case above) — is a
        # distinct shape doc_to_ast.py must also represent correctly, since
        # the bug that reached this far (ast_to_markdown.py's _render_cell
        # stripping it away) is downstream of this function producing the
        # right AST in the first place.
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {},
                                            "content": [_para("Trailing test\n"), _para("\n")],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        text = "".join(r.text for r in table.rows[0].cells[0].children)
        assert text == "Trailing test\n"

    def test_leading_spacer_paragraph_in_a_cell_leaves_a_leading_newline(self):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        {
                                            "tableCellStyle": {},
                                            "content": [_para("\n"), _para("Leading test\n")],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                ]
            }
        }
        table = document_to_ast(doc)[0]
        text = "".join(r.text for r in table.rows[0].cells[0].children)
        assert text == "\nLeading test"

    @staticmethod
    def _cell_alignment_of(content):
        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {"tableCells": [{"tableCellStyle": {}, "content": content}]}
                            ]
                        }
                    }
                ]
            }
        }
        return document_to_ast(doc)[0].rows[0].cells[0].alignment

    def test_cell_whose_paragraphs_are_all_centered_reads_as_center(self):
        center = {"alignment": "CENTER"}
        content = [_para("a\n", para_style=center), _para("b\n", para_style=center)]
        assert self._cell_alignment_of(content) == "CENTER"

    @pytest.mark.parametrize(
        "second",
        [{"alignment": "END"}, {"namedStyleType": "NORMAL_TEXT"}, None],
        ids=["disagreeing", "unset-style", "no-paragraph-style"],
    )
    def test_cell_whose_paragraphs_disagree_or_leave_it_unset_reads_as_none(self, second):
        content = [
            _para("a\n", para_style={"alignment": "CENTER"}),
            _para("b\n", para_style=second),
        ]
        assert self._cell_alignment_of(content) is None

    def test_cell_with_no_alignment_set_reads_as_none(self):
        assert self._cell_alignment_of([_para("a\n")]) is None

    @pytest.mark.parametrize("alignment", ["START", "ALIGNMENT_UNSPECIFIED"])
    def test_start_or_unspecified_cell_reads_as_none(self, alignment):
        # #1503: insertTable stores START on every cell, aligned or not.
        style = {"alignment": alignment}
        content = [_para("a\n", para_style=style), _para("b\n", para_style=style)]
        assert self._cell_alignment_of(content) is None

    def test_start_is_default_only_when_every_cell_paragraph_has_a_field(self):
        from mcp_gee_sweet.tools.docs.doc_to_ast import _start_is_default

        start = {"alignment": "START"}
        unset_inner = {"tableRows": [{"tableCells": [{"content": [_para("x\n")]}]}]}

        def table(*contents):
            return {"tableRows": [{"tableCells": [{"content": c} for c in contents]}]}

        assert _start_is_default(table([_para("a\n", para_style=start)]))
        assert not _start_is_default(table([_para("a\n", para_style=start)], [_para("b\n")]))
        # A nested table's own paragraphs don't decide for the outer table.
        assert _start_is_default(table([_para("a\n", para_style=start), {"table": unset_inner}]))

    def test_justified_cell_reads_as_justified(self):
        content = [_para("a\n", para_style={"alignment": "JUSTIFIED"})]
        assert self._cell_alignment_of(content) == "JUSTIFIED"

    def test_nested_table_paragraphs_dont_count_toward_the_cells_alignment(self):
        center = {"alignment": "CENTER"}
        inner_cell = {
            "tableCellStyle": {},
            "content": [_para("x\n", para_style={"alignment": "END"})],
        }
        content = [
            _para("a\n", para_style=center),
            {"table": {"tableRows": [{"tableCells": [inner_cell]}]}},
            _para("b\n", para_style=center),
        ]
        assert self._cell_alignment_of(content) == "CENTER"


class TestAstToMarkdownInline:
    def test_bold_and_link_render_correctly(self):
        nodes = [Paragraph(runs=[Run(text="hello", bold=True, link_url="https://x.com")])]
        assert ast_to_markdown(nodes) == "[**hello**](https://x.com)\n"

    def test_trailing_whitespace_in_bold_run_does_not_break_commonmark(self):
        # "**Bold **" would fail to close per CommonMark's flanking rules —
        # the trailing space must land outside the delimiters.
        nodes = [
            Paragraph(
                runs=[
                    Run(text="Bold ", bold=True),
                    Run(text="and "),
                    Run(text="link", link_url="https://example.com"),
                ]
            )
        ]
        md = ast_to_markdown(nodes)
        assert md == "**Bold** and [link](https://example.com)\n"

    def test_a_styled_run_ending_in_non_commonmark_whitespace_keeps_its_emphasis(self):
        # #1698: `_render_plain_run` (and `_split_edge_breaks`) trimmed run
        # edges with `str.strip()`, which strips characters no parser reads as
        # whitespace — a bold run "(a)\x85" before a plain "b" exported
        # "**(a)**\x85b", whose closing marker no longer flanked, and
        # markdown-it read no strong. The edges read CommonMark's whitespace
        # set now, so \x85, \x1c-\x1f and the U+2028/U+2029 separators stay
        # inside the markers and the emphasis survives the re-import
        # (`doc_to_ast` maps \v to "\n", so no run reaches the export holding
        # one — markdown-it's own isWhiteSpace counts 0x0B).
        for ch in ["\x85", "\x1c", "\x1d", "\x1e", "\x1f", "\u2028", "\u2029"]:
            nodes = [Paragraph(runs=[Run(text=f"(a){ch}", bold=True), Run(text="b")])]
            md = ast_to_markdown(nodes)
            assert md == f"**(a){ch}**b\n"
            [inline] = [t for t in _COMMONMARK.parse(md) if t.type == "inline"]
            types = [c.type for c in inline.children]
            assert "strong_open" in types and "strong_close" in types
        # Italic reads the same way.
        nodes = [Paragraph(runs=[Run(text="(a)\x85", italic=True), Run(text="b")])]
        md = ast_to_markdown(nodes)
        assert md == "*(a)\x85*b\n"
        [inline] = [t for t in _COMMONMARK.parse(md) if t.type == "inline"]
        types = [c.type for c in inline.children]
        assert "em_open" in types and "em_close" in types

    def test_ordinary_whitespace_edges_still_move_outside_the_markers(self):
        # The other half of #1698's acceptance: space, tab and newline edges
        # keep exporting exactly as they did — the whitespace a parser does
        # read still lands outside the style markers.
        nodes = [Paragraph(runs=[Run(text="Bold ", bold=True), Run(text="and")])]
        assert ast_to_markdown(nodes) == "**Bold** and\n"
        nodes = [Paragraph(runs=[Run(text="a\t", bold=True), Run(text="b")])]
        assert ast_to_markdown(nodes) == "**a**\tb\n"
        nodes = [Paragraph(runs=[Run(text="a\n", bold=True), Run(text="b")])]
        assert ast_to_markdown(nodes) == "**a**<br>b\n"

    def test_paragraph_entirely_code_styled_renders_as_fenced_block(self):
        nodes = [Paragraph(runs=[Run(text="x = 1", font_family="Courier New")])]
        assert ast_to_markdown(nodes) == "```\nx = 1\n```\n"

    def test_multiline_code_paragraph_renders_as_one_fenced_block(self):
        # #719: a multi-line fenced code block round-trips as one Paragraph
        # node (its internal line breaks already restored to "\n" by
        # doc_to_ast.py's _text_run_to_run) and must render as a single
        # fence, not one fence per line.
        nodes = [Paragraph(runs=[Run(text="line1\nline2\nline3", font_family="Courier New")])]
        assert ast_to_markdown(nodes) == "```\nline1\nline2\nline3\n```\n"

    def test_image_mixed_into_code_styled_paragraph_is_not_dropped(self):
        # An Image sitting alongside Courier-New-styled Runs in the same
        # paragraph used to vanish entirely (#594) — `_is_code_block` filtered
        # to Run-only children before checking font_family, so the paragraph
        # was still correctly classified as a code block, but the fenced-block
        # render path then built its text from Run items only, dropping the
        # Image with no trace it was ever there.
        nodes = [
            Paragraph(
                runs=[
                    Image(src="https://x.com/i.png", alt="pic"),
                    Run(text="x = 1", font_family="Courier New"),
                ]
            )
        ]
        assert ast_to_markdown(nodes) == "![pic](https://x.com/i.png)\n\n```\nx = 1\n```\n"

    def test_code_run_mixed_with_plain_text_stays_inline_backtick_span(self):
        nodes = [
            Paragraph(
                runs=[Run(text="see "), Run(text="x", font_family="Courier New"), Run(text=" here")]
            )
        ]
        assert ast_to_markdown(nodes) == "see `x` here\n"

    def test_special_markdown_characters_are_escaped(self):
        nodes = [Paragraph(runs=[Run(text="a*b_c[d]")])]
        assert ast_to_markdown(nodes) == "a\\*b\\_c\\[d\\]\n"

    def test_image_renders_as_markdown_image_syntax(self):
        nodes = [Paragraph(runs=[Image(src="https://x.com/i.png", alt="pic")])]
        assert ast_to_markdown(nodes) == "![pic](https://x.com/i.png)\n"

    def test_link_url_with_unbalanced_parens_is_angle_bracket_wrapped(self):
        # A bare "(...)" link destination requires balanced parens per
        # CommonMark — "Foo_(bar)" has an unmatched ")" that would otherwise
        # terminate the destination early (#591 QA round 1, live-confirmed).
        url = "https://en.wikipedia.org/wiki/Foo_(bar)"
        nodes = [Paragraph(runs=[Run(text="link", link_url=url)])]
        assert ast_to_markdown(nodes) == f"[link](<{url}>)\n"

    def test_link_url_without_special_chars_is_not_wrapped(self):
        nodes = [Paragraph(runs=[Run(text="link", link_url="https://example.com/plain")])]
        assert ast_to_markdown(nodes) == "[link](https://example.com/plain)\n"

    def test_code_run_link_url_also_gets_escaped(self):
        # Mixed with plain text so the paragraph isn't entirely code-styled
        # (which would instead render as a fenced block — see
        # TestAstToMarkdownInline.test_paragraph_entirely_code_styled_renders_as_fenced_block).
        url = "https://x.com/(code)"
        nodes = [
            Paragraph(
                runs=[Run(text="see "), Run(text="x", font_family="Courier New", link_url=url)]
            )
        ]
        assert ast_to_markdown(nodes) == f"see [`x`](<{url}>)\n"

    def test_image_src_with_unbalanced_parens_is_angle_bracket_wrapped(self):
        url = "https://x.com/i(1).png"
        nodes = [Paragraph(runs=[Image(src=url, alt="pic")])]
        assert ast_to_markdown(nodes) == f"![pic](<{url}>)\n"


def _links(markdown_text):
    """Every (href, child token types) pair CommonMark parses out of `markdown_text`."""
    found = []
    for block in _COMMONMARK.parse(markdown_text):
        children = block.children or []
        for i, tok in enumerate(children):
            if tok.type == "link_open":
                inner = []
                for t in children[i + 1 :]:
                    if t.type == "link_close":
                        break
                    inner.append(t.type)
                found.append((tok.attrs["href"], inner))
    return found


class TestCodeBlockLinks:
    """#951: a fenced block's content is literal, so a link inside one was lost."""

    def test_linked_code_only_paragraph_keeps_link_as_inline_code(self):
        nodes = [Paragraph(runs=[_code("pkg", link_url="https://pypi.org/p/pkg")])]
        md = ast_to_markdown(nodes)
        assert md == "[`pkg`](https://pypi.org/p/pkg)\n"
        assert _links(md) == [("https://pypi.org/p/pkg", ["code_inline"])]

    def test_partly_linked_code_paragraph_keeps_every_run(self):
        nodes = [
            Paragraph(
                runs=[
                    _code("pip install "),
                    _code("pkg", link_url="https://pypi.org/p/pkg"),
                ]
            )
        ]
        md = ast_to_markdown(nodes)
        assert md == "`pip install `[`pkg`](https://pypi.org/p/pkg)\n"
        assert not any(t.type == "fence" for t in _COMMONMARK.parse(md))
        assert _links(md) == [("https://pypi.org/p/pkg", ["code_inline"])]

    def test_multiline_linked_code_paragraph_stays_one_paragraph(self):
        # Each line becomes its own span joined by <br>; a raw newline could
        # start a new block ("# x" as a heading).
        nodes = [Paragraph(runs=[_code("a\n# b", link_url="https://x.com")])]
        md = ast_to_markdown(nodes)
        assert md == "[`a`<br>`# b`](https://x.com)\n"
        tokens = _COMMONMARK.parse(md)
        assert [t.type for t in tokens] == ["paragraph_open", "inline", "paragraph_close"]

    def test_link_on_only_a_line_break_keeps_the_fence(self):
        # PR #976 QA round 1: a link covering just the soft break renders as
        # bare <br> with no link, so it must not cost the paragraph its fence.
        nodes = [Paragraph(runs=[_code("a"), _code("\n", link_url="https://x.com"), _code("b")])]
        assert ast_to_markdown(nodes) == "```\na\nb\n```\n"

    def test_unlinked_code_paragraph_still_fenced(self):
        nodes = [Paragraph(runs=[_code("x = 1")])]
        assert ast_to_markdown(nodes) == "```\nx = 1\n```\n"

    def test_linked_image_in_code_paragraph_keeps_link_and_fence(self):
        nodes = [
            Paragraph(
                runs=[
                    _code("x = 1"),
                    Image(src="https://x.com/i.png", alt="pic", link_url="https://x.com/target"),
                ]
            )
        ]
        md = ast_to_markdown(nodes)
        assert md == "```\nx = 1\n```\n\n[![pic](https://x.com/i.png)](https://x.com/target)\n"
        assert _links(md) == [("https://x.com/target", ["image"])]

    def test_linked_image_in_plain_paragraph_keeps_link(self):
        url = "https://x.com/Foo_(bar)"
        nodes = [Paragraph(runs=[Image(src="https://x.com/i.png", alt="pic", link_url=url)])]
        md = ast_to_markdown(nodes)
        assert md == f"[![pic](https://x.com/i.png)](<{url}>)\n"
        assert _links(md) == [(url, ["image"])]

    def test_linked_image_in_table_cell_keeps_link(self):
        nodes = [
            Table(
                rows=[
                    Row(
                        cells=[
                            Cell(
                                children=[
                                    Image(
                                        src="https://x.com/i.png",
                                        alt="pic",
                                        link_url="https://x.com/t",
                                    )
                                ]
                            )
                        ]
                    )
                ]
            )
        ]
        md = ast_to_markdown(nodes)
        assert "[![pic](https://x.com/i.png)](https://x.com/t)" in md
        assert _links(md) == [("https://x.com/t", ["image"])]

    def test_blockquoted_linked_code_paragraph(self):
        nodes = [Paragraph(runs=[_code("pkg", link_url="https://x.com")], blockquote_depth=1)]
        assert ast_to_markdown(nodes) == "> [`pkg`](https://x.com)\n"


class TestAstToMarkdownBlocks:
    def test_heading_level_renders_hashes(self):
        nodes = [Heading(level=3, runs=[Run(text="Sub")])]
        assert ast_to_markdown(nodes) == "### Sub\n"

    def test_title_and_subtitle_map_to_h1_h2(self):
        nodes = [
            NamedBlock(style_type="TITLE", runs=[Run(text="T")]),
            NamedBlock(style_type="SUBTITLE", runs=[Run(text="S")]),
        ]
        assert ast_to_markdown(nodes) == "# T\n\n## S\n"

    def test_bullet_item_unordered(self):
        nodes = [BulletItem(runs=[Run(text="item")], depth=0, ordered=False)]
        assert ast_to_markdown(nodes) == "- item\n"

    def test_bullet_item_with_no_exported_parent_starts_at_the_margin(self):
        """Four spaces would be an indented code block (PR #1539 QA round 1)."""
        nodes = [BulletItem(runs=[Run(text="item")], depth=2, ordered=False)]
        assert ast_to_markdown(nodes) == "- item\n"

    def test_bullet_item_ordered_uses_numeral_marker(self):
        nodes = [BulletItem(runs=[Run(text="item")], depth=0, ordered=True)]
        assert ast_to_markdown(nodes) == "1. item\n"

    def test_checked_task_item(self):
        nodes = [BulletItem(runs=[Run(text="done")], depth=0, ordered=False, checked=True)]
        assert ast_to_markdown(nodes) == "- [x] done\n"

    def test_unchecked_task_item(self):
        nodes = [BulletItem(runs=[Run(text="todo")], depth=0, ordered=False, checked=False)]
        assert ast_to_markdown(nodes) == "- [ ] todo\n"

    def test_blockquote_depth_prefixes_each_line(self):
        nodes = [Paragraph(runs=[Run(text="quoted")], blockquote_depth=2)]
        assert ast_to_markdown(nodes) == "> > quoted\n"

    def test_paragraph_starting_with_ordered_marker_is_escaped(self):
        # Live-confirmed (#591 QA round 1): unescaped, this reparses as a
        # real ordered-list item under any CommonMark parser.
        nodes = [Paragraph(runs=[Run(text="1. Not actually a list item")])]
        assert ast_to_markdown(nodes) == "1\\. Not actually a list item\n"

    def test_paragraph_starting_with_hash_is_escaped(self):
        nodes = [Paragraph(runs=[Run(text="# Not a heading either")])]
        assert ast_to_markdown(nodes) == "\\# Not a heading either\n"

    def test_paragraph_starting_with_blockquote_marker_is_escaped(self):
        nodes = [Paragraph(runs=[Run(text="> not a quote")])]
        assert ast_to_markdown(nodes) == "\\> not a quote\n"

    def test_paragraph_starting_with_blockquote_marker_without_space_is_escaped(self):
        # CommonMark's blockquote marker needs no whitespace after it, so
        # ">word" opens a quote under any CommonMark renderer (GitHub
        # included) while "#word" and "-word" stay paragraphs. The marker
        # escape must never look past the ">" (#1627).
        nodes = [Paragraph(runs=[Run(text=">not a quote")])]
        assert ast_to_markdown(nodes) == "\\>not a quote\n"

    def test_list_item_starting_with_blockquote_marker_without_space_is_escaped(self):
        # "- >word" would read back as an item holding a nested blockquote.
        nodes = [BulletItem(runs=[Run(text=">word")], depth=0)]
        assert ast_to_markdown(nodes) == "- \\>word\n"

    def test_paragraph_starting_with_bullet_marker_is_escaped(self):
        nodes = [Paragraph(runs=[Run(text="- not a bullet")])]
        assert ast_to_markdown(nodes) == "\\- not a bullet\n"

    @pytest.mark.parametrize(
        "text",
        [
            " - a",
            "  - a",
            "   - a",
            "  # h",
            "## h",
            "###### h",
            "  ### h",
            "   > q",
            "  >q",
            ">q",
            ">>q",
            " 1. x",
            "---",
            "- - -",
            "--",
            "===",
            "===  ",
            "* * *",
            "___",
            "    four-space indent",
            "\ttab indent",
        ],
    )
    def test_paragraph_never_renders_as_another_block(self, text):
        # Leading spaces before a marker, rule lines, and 4+ space or tab
        # indents (an indented code block) all stay a plain paragraph (#993).
        html = _COMMONMARK.render(ast_to_markdown([Paragraph(runs=[Run(text=text)])]))
        assert html == f"<p>{escape(text.strip(), quote=False)}</p>\n"

    def test_paragraph_starting_with_digit_but_no_marker_punctuation_is_untouched(self):
        # "123 apples" isn't an ordered-list marker (no "." or ")" after the
        # digits) — must not be escaped.
        nodes = [Paragraph(runs=[Run(text="123 apples")])]
        assert ast_to_markdown(nodes) == "123 apples\n"

    def test_heading_starting_with_hash_text_is_not_double_escaped(self):
        # A real Heading node's own "# " prefix is legitimate — the escape
        # only applies to plain Paragraph rendering, not Heading/BulletItem/
        # NamedBlock, which already have their own distinguishing prefix.
        nodes = [Heading(level=1, runs=[Run(text="# looks like a heading")])]
        assert ast_to_markdown(nodes) == "# # looks like a heading\n"

    def test_leading_marker_inside_blockquote_is_still_escaped(self):
        # A "> #" line is parsed as a heading *inside* the blockquote by
        # CommonMark — the escape must happen before the "> " prefix is
        # applied, not after.
        nodes = [Paragraph(runs=[Run(text="# fake heading")], blockquote_depth=1)]
        assert ast_to_markdown(nodes) == "> \\# fake heading\n"

    def test_consecutive_bullet_items_form_a_tight_list_no_blank_line(self):
        nodes = [
            BulletItem(runs=[Run(text="one")], depth=0),
            BulletItem(runs=[Run(text="two")], depth=1),
            BulletItem(runs=[Run(text="three")], depth=0),
        ]
        assert ast_to_markdown(nodes) == "- one\n  - two\n- three\n"

    def test_bullet_list_still_blank_line_separated_from_surrounding_paragraphs(self):
        nodes = [
            Paragraph(runs=[Run(text="before")]),
            BulletItem(runs=[Run(text="item")], depth=0),
            Paragraph(runs=[Run(text="after")]),
        ]
        assert ast_to_markdown(nodes) == "before\n\n- item\n\nafter\n"


class TestAstToMarkdownTables:
    def _table(self, rows):
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        return Table(rows=[Row(cells=[Cell(children=[Run(text=t)]) for t in row]) for row in rows])

    def test_first_row_renders_as_header(self):
        table = self._table([["H1", "H2"], ["a", "b"]])
        md = ast_to_markdown([table])
        assert md.splitlines()[:3] == ["| H1 | H2 |", "| --- | --- |", "| a | b |"]

    def test_colspan_leaves_blank_trailing_cell(self):
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        table = Table(rows=[Row(cells=[Cell(children=[Run(text="merged")], colspan=2)])])
        md = ast_to_markdown([table])
        assert md.splitlines()[0] == "| merged |  |"

    def test_pipe_character_in_cell_is_escaped(self):
        table = self._table([["a|b"]])
        assert "a\\|b" in ast_to_markdown([table])

    def test_a_spans_link_destination_escapes_a_pipe_once_in_a_cell(self):
        # #1583's single-escape fix had no pin (#1644): a linked span in a
        # table cell renders its destination through _table_safe once, where
        # a pre-escaped destination came out double-escaped — an escaped
        # backslash and a live pipe that split the row. Removing the fix
        # would fail here.
        table = Table(
            rows=[
                Row(
                    cells=[Cell(children=[Run(text="link", bold=True, link_url="https://x.y/a|b")])]
                )
            ]
        )
        md = ast_to_markdown([table])
        assert md == "| [**link**](https://x.y/a\\|b) |\n| --- |\n", md

    def test_multiline_cell_with_blank_spacer_renders_as_double_br(self):
        # Mirrors test_blank_spacer_paragraph_in_a_cell_is_preserved_not_dropped
        # one layer up, at the actual Markdown-rendering level: the cell's
        # internal "\n\n" (real line, spacer, real line) must survive
        # _render_cell's newline->"<br>" conversion as two consecutive <br>
        # tags, not collapse into a single one indistinguishable from a cell
        # with no spacer at all.
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        table = Table(rows=[Row(cells=[Cell(children=[Run(text="Line 1\n\nLine 2")])])])
        md = ast_to_markdown([table])
        assert "Line 1<br><br>Line 2" in md

    def test_trailing_spacer_in_a_cell_renders_a_trailing_br(self):
        # #594 QA round 2: _render_cell's `.strip()` used to run BEFORE the
        # "\n" -> "<br>" conversion, silently eating a spacer newline sitting
        # at the very edge of the cell's text — indistinguishable from a
        # cell with no spacer at all. Only the mid-cell case (the test above)
        # was covered by round 1's own new tests, which is exactly why this
        # slipped through code review and unit tests and only surfaced in
        # live QA. strip() must now run AFTER the <br> conversion.
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        table = Table(rows=[Row(cells=[Cell(children=[Run(text="Trailing test\n")])])])
        md = ast_to_markdown([table])
        assert "Trailing test<br>" in md
        assert "Trailing test |" not in md

    def test_leading_spacer_in_a_cell_renders_a_leading_br(self):
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        table = Table(rows=[Row(cells=[Cell(children=[Run(text="\nLeading test")])])])
        md = ast_to_markdown([table])
        assert "<br>Leading test" in md
        assert "| Leading test" not in md

    def test_nested_table_in_cell_renders_placeholder(self):
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        inner = Table(rows=[Row(cells=[Cell(children=[Run(text="inner")])])])
        outer = Table(rows=[Row(cells=[Cell(children=[inner])])])
        md = ast_to_markdown([outer])
        assert "nested table omitted" in md

    @staticmethod
    def _nested_table_cell(*before, after=()):
        """The exported cell holding `before`, a nested table, then `after`."""
        inner = Table(rows=[Row(cells=[Cell(children=[Run(text="inner")])])])
        outer = Table(rows=[Row(cells=[Cell(children=[*before, inner, *after])])])
        md = ast_to_markdown([outer])
        line = md.splitlines()[0]
        return line.removeprefix("| ").removesuffix(" |"), _COMMONMARK.render(md)

    @pytest.mark.parametrize(
        ("run", "text"),
        [
            (Run(text="a"), "a"),
            (Run(text="a  "), "a  "),
            (Run(text="a", bold=True), "**a**"),
            (Run(text="a", italic=True), "*a*"),
            (Run(text="a", bold=True, italic=True), "***a***"),
            (Run(text="a", strikethrough=True), "~~a~~"),
            (Run(text="a", link_url="https://x.y"), "[a](https://x.y)"),
            (Run(text="a", font_family="Courier New"), "`a`"),
            (Run(text="<br>"), "\\<br>"),
            (Image(src="https://x.y/i.png", alt="i"), "![i](https://x.y/i.png)"),
        ],
    )
    def test_nested_table_note_after_content_is_on_its_own_line(self, run, text):
        # #1669: straight after the text, the note's "*" ran into its markers.
        cell, html = self._nested_table_cell(run, after=[Run(text="\nb")])
        assert cell == f"{text}<br>{_NESTED_TABLE_PLACEHOLDER}<br>b"
        assert "<em>(nested table omitted" in html
        assert "*" not in html

    def test_nested_table_note_after_an_image_in_a_bold_span(self):
        cell, html = self._nested_table_cell(
            Run(text="a ", bold=True), Image(src="https://x.y/i.png", alt="i", bold=True)
        )
        assert cell == f"**a ![i](https://x.y/i.png)**<br>{_NESTED_TABLE_PLACEHOLDER}"
        assert "*" not in html

    @pytest.mark.parametrize(
        "before",
        [
            [],
            [Run(text=""), Run(text=" ")],
            [Run(text="\xa0")],
            [Run(text="\xa0", bold=True)],
        ],
    )
    def test_nested_table_note_at_the_cells_start_takes_no_break(self, before):
        cell, html = self._nested_table_cell(*before)
        assert cell == _NESTED_TABLE_PLACEHOLDER
        assert "<em>(nested table omitted" in html

    @pytest.mark.parametrize(
        ("before", "rendered"),
        [
            ([Run(text="a", bold=True), Run(text="\n")], "**a**<br><br>"),
            ([Run(text="a\n"), Run(text="", bold=True)], "a<br><br>"),
            ([Run(text="a\n\n")], "a<br><br><br>"),
            # Docs' own empty paragraph before a table, then one blank line.
            ([Run(text="\n")], "<br>"),
        ],
    )
    def test_blank_line_before_a_nested_table_is_kept(self, before, rendered):
        # The blank paragraph's own break isn't the note's separator (#594).
        cell, html = self._nested_table_cell(*before)
        assert cell == rendered + _NESTED_TABLE_PLACEHOLDER
        assert "<em>(nested table omitted" in html

    @pytest.mark.parametrize("code", ["  ", "\xa0", "<br>"])
    def test_nested_table_note_after_a_code_span_is_on_its_own_line(self, code):
        cell, html = self._nested_table_cell(_code(code))
        assert cell.endswith(f"<br>{_NESTED_TABLE_PLACEHOLDER}")
        assert f"<code>{escape(code)}</code>" in html
        assert "<em>(nested table omitted" in html

    @pytest.mark.parametrize(
        ("between", "rendered"),
        [
            # Docs always keeps one paragraph between two tables, so an empty one
            # isn't a blank line of the author's; a second one is.
            ([], "<br>"),
            ([Run(text="\n")], "<br>"),
            ([Run(text="\n\xa0")], "<br>\xa0"),
            ([Run(text="\n"), Run(text="\n")], "<br><br>"),
            ([Run(text="\nb")], "<br>b<br>"),
            ([Run(text="\nb\n")], "<br>b<br><br>"),
        ],
    )
    def test_breaks_between_two_nested_tables(self, between, rendered):
        inner = Table(rows=[Row(cells=[Cell(children=[Run(text="inner")])])])
        cell, html = self._nested_table_cell(Run(text="a", bold=True), after=[*between, inner])
        note = _NESTED_TABLE_PLACEHOLDER
        assert cell == f"**a**<br>{note}{rendered}{note}"
        assert html.count("<em>(nested table omitted") == 2

    def test_blank_line_before_a_nested_table_is_kept_from_docs_json(self):
        inner = {"table": {"tableRows": [{"tableCells": [{"content": [_para("x\n")]}]}]}}
        content = [_para("a\n"), _para("\n"), inner, _para("\n"), inner, _para("\n")]
        doc = {
            "body": {
                "content": [{"table": {"tableRows": [{"tableCells": [{"content": content}]}]}}]
            },
            "lists": {},
        }
        note = _NESTED_TABLE_PLACEHOLDER
        md = ast_to_markdown(document_to_ast(doc))
        assert md.splitlines()[0] == f"| a<br><br>{note}<br>{note}<br> |"

    @staticmethod
    def _aligned(rows):
        """A table from rows of (text, alignment) pairs."""
        return Table(
            rows=[
                Row(cells=[Cell(children=[Run(text=t)] if t else [], alignment=a) for t, a in row])
                for row in rows
            ]
        )

    def test_center_and_end_columns_render_their_delimiters(self):
        table = self._aligned([[("a", "CENTER"), ("b", "END")], [("1", "CENTER"), ("2", "END")]])
        md = ast_to_markdown([table])
        assert md.splitlines()[:3] == ["| a | b |", "| :-: | --: |", "| 1 | 2 |"]

    def test_start_column_renders_its_delimiter(self):
        table = self._aligned([[("a", "START")], [("1", "START")]])
        assert ast_to_markdown([table]).splitlines()[1] == "| :-- |"

    @pytest.mark.parametrize("other", ["END", None], ids=["disagreeing", "unaligned-text"])
    def test_mixed_column_stays_unaligned(self, other):
        table = self._aligned([[("a", "CENTER")], [("1", other)]])
        assert ast_to_markdown([table]).splitlines()[1] == "| --- |"

    def test_justified_column_stays_unaligned(self):
        table = self._aligned([[("a", "JUSTIFIED")], [("1", "JUSTIFIED")]])
        assert ast_to_markdown([table]).splitlines()[1] == "| --- |"

    @pytest.mark.parametrize("empty_alignment", [None, "END"])
    def test_empty_cell_doesnt_vote(self, empty_alignment):
        table = self._aligned([[("a", "CENTER")], [("", empty_alignment)], [("1", "CENTER")]])
        assert ast_to_markdown([table]).splitlines()[1] == "| :-: |"

    def test_colspan_cell_votes_in_every_column_it_spans(self):
        table = Table(
            rows=[
                Row(cells=[Cell(children=[Run(text="wide")], colspan=2, alignment="CENTER")]),
                Row(
                    cells=[
                        Cell(children=[Run(text="a")], alignment="CENTER"),
                        Cell(children=[Run(text="b")], alignment="END"),
                    ]
                ),
            ]
        )
        # Column 1 agrees with the spanning cell; column 2's END disagrees with it.
        assert ast_to_markdown([table]).splitlines()[1] == "| :-: | --- |"

    def test_colspan_cell_alone_aligns_every_column_it_spans(self):
        table = Table(
            rows=[
                Row(cells=[Cell(children=[Run(text="wide")], colspan=2, alignment="END")]),
                Row(cells=[Cell(children=[]), Cell(children=[])]),
            ]
        )
        assert ast_to_markdown([table]).splitlines()[1] == "| --: | --: |"


class TestTableAlignmentRoundTrip:
    """#1337: a Doc whose cells carry a GFM table's alignment exports that table."""

    def test_center_and_end_columns_round_trip_from_docs_json(self):
        def cell(text, alignment):
            return {
                "tableCellStyle": {},
                "content": [_para(f"{text}\n", para_style={"alignment": alignment})],
            }

        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {"tableCells": [cell("a", "CENTER"), cell("b", "END")]},
                                {"tableCells": [cell("1", "CENTER"), cell("2", "END")]},
                            ]
                        }
                    }
                ]
            },
            "lists": {},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == "| a | b |\n| :-: | --: |\n| 1 | 2 |\n"
        html = _COMMONMARK.render(md)
        assert html == _COMMONMARK.render("| a | b |\n|:-:|--:|\n| 1 | 2 |\n")
        assert html.count('style="text-align:center"') == 2
        assert html.count('style="text-align:right"') == 2

    def test_start_on_every_cell_exports_unaligned_columns(self):
        """#1503: insertTable leaves alignment START on every cell paragraph, so
        an unaligned column reads START from the Docs API. It exports `---`, and
        a CENTER column beside it, or a column mixing CENTER and START, keeps
        its own delimiter."""

        def cell(text, alignment):
            return {
                "tableCellStyle": {},
                "content": [_para(f"{text}\n", para_style={"alignment": alignment})],
            }

        doc = {
            "body": {
                "content": [
                    {
                        "table": {
                            "tableRows": [
                                {
                                    "tableCells": [
                                        cell("p", "START"),
                                        cell("q", "CENTER"),
                                        cell("r", "CENTER"),
                                    ]
                                },
                                {
                                    "tableCells": [
                                        cell("1", "START"),
                                        cell("2", "CENTER"),
                                        cell("3", "START"),
                                    ]
                                },
                            ]
                        }
                    }
                ]
            },
            "lists": {},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == "| p | q | r |\n| --- | :-: | --- |\n| 1 | 2 | 3 |\n"

    def test_start_is_a_left_column_where_unaligned_cells_have_no_field(self):
        """#1503 QA round 1: a Drive `.docx` import leaves an unaligned cell's
        `alignment` field out, so in that table START is a real `:--`. Cells
        read `[START] [CENTER] [None]` there, as Kit's live import did."""

        def cell(text, alignment):
            style = {"alignment": alignment} if alignment else {}
            return {"tableCellStyle": {}, "content": [_para(f"{text}\n", para_style=style)]}

        def row(left, center, plain):
            return {"tableCells": [cell(left, "START"), cell(center, "CENTER"), cell(plain, None)]}

        doc = {
            "body": {
                "content": [{"table": {"tableRows": [row("l", "c", "n"), row("1", "2", "3")]}}]
            },
            "lists": {},
        }
        md = ast_to_markdown(document_to_ast(doc))
        assert md == "| l | c | n |\n| :-- | :-: | --- |\n| 1 | 2 | 3 |\n"


class TestAstToMarkdownComments:
    def test_comments_section_appended_with_author_and_quote(self):
        nodes = [Paragraph(runs=[Run(text="body")])]
        comments = [
            {
                "author": {"display_name": "Alice"},
                "quoted_text": "the sentence",
                "content": "please fix",
                "replies": [{"author": {"display_name": "Bob"}, "content": "done"}],
            }
        ]
        md = ast_to_markdown(nodes, comments=comments)
        assert "## Comments" in md
        assert "**Alice**" in md
        assert "> the sentence" in md
        assert "please fix" in md
        assert "**Bob**: done" in md

    def _quote_md(self, quoted_text):
        comments = [{"author": {"display_name": "A"}, "quoted_text": quoted_text, "content": "fix"}]
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=comments)
        return md.split("## Comments\n\n", 1)[1]

    def test_quote_keeps_plain_text_and_escapes_only_markdown_syntax(self):
        # "&" before a non-entity and "<" before a space stay as-is; "*" and
        # a "<" that could open a tag are escaped (#984).
        section = self._quote_md('Café & Tom, a < b, <x> "hi" *two*')
        assert section == '**A**\n> Café & Tom, a < b, \\<x> "hi" \\*two\\*\n\nfix\n'

    def test_multiline_quote_prefixes_every_line_and_escapes_block_markers(self):
        section = self._quote_md("one\n\n# head\n- item\n1. num")
        assert section == "**A**\n> one\n>\n> \\# head\\\n> \\- item\\\n> 1\\. num\n\nfix\n"

    def test_quote_is_closed_before_the_comment_text(self):
        # Without the blank line, "fix" would be a lazy continuation of the quote.
        assert "> the sentence\n\nfix" in self._quote_md("the sentence")

    def test_author_content_and_replies_are_escaped_as_plain_text(self):
        comments = [
            {
                "author": {"display_name": "A_b*"},
                "content": "use <b> and *x*\n# not a heading",
                "replies": [{"author": {"display_name": "C"}, "content": "ok *y*\n- not an item"}],
            }
        ]
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=comments)
        section = md.split("## Comments\n\n", 1)[1]
        assert section == (
            "**A\\_b\\***\\\n"
            "use \\<b> and \\*x\\*\\\n"
            "\\# not a heading\n"
            "  - **C**: ok \\*y\\*\\\n"
            "    \\- not an item\n"
        )

    def test_a_blockquote_marker_line_in_comment_text_is_escaped(self):
        # #1634: the leading-">" escape (#1627) covers comment text too —
        # `include_comments` runs every line that can start a block through
        # _escape_leading_block_marker; a reply's first line is the one that
        # can't, after "**author**: " on its own line (#1644) — where a
        # comment whose second line reads ">word" used to export unescaped
        # and re-import as a blockquote.
        comments = [{"author": {"display_name": "A"}, "content": "see below\n>word"}]
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=comments)
        section = md.split("## Comments\n\n", 1)[1]
        assert section == "**A**\\\nsee below\\\n\\>word\n"

    def test_a_blockquote_marker_line_in_a_quote_and_a_reply_is_escaped(self):
        # #1644: the #1634 escape covers the quote's own lines and a reply's
        # continuation lines too, where only the comment's own lines and the
        # reply's first line were pinned — the reply's first line follows
        # "**B**: " on its own line, so it can't start a block, but its
        # continuation lines are lines of their own.
        section = self._quote_md("intro\n>word")
        assert section == "**A**\n> intro\\\n> \\>word\n\nfix\n"
        comments = [
            {
                "author": {"display_name": "A"},
                "content": "see the reply",
                "replies": [{"author": {"display_name": "B"}, "content": "r\n>word"}],
            }
        ]
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=comments)
        section = md.split("## Comments\n\n", 1)[1]
        assert section == "**A**\\\nsee the reply\n  - **B**: r\\\n    \\>word\n"

    def _render(self, content=None, quoted_text=None, reply=None):
        comment = {"author": {"display_name": "A"}, "content": content or "c", "replies": []}
        if quoted_text is not None:
            comment["quoted_text"] = quoted_text
        if reply is not None:
            comment["replies"].append({"author": {"display_name": "B"}, "content": reply})
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=[comment])
        return _COMMONMARK.render(md.split("## Comments\n\n", 1)[1])

    @pytest.mark.parametrize(
        "content, lines",
        [
            # setext underline / thematic break (PR #991 QA round 1)
            ("Summary\n---\nmore", ["Summary", "---", "more"]),
            ("Title\n===\n--", ["Title", "===", "--"]),
            # multi-"#" ATX headings (PR #991 QA round 2)
            ("Probe heading\n## Notes\n###### six", ["Probe heading", "## Notes", "###### six"]),
            # leading spaces before a marker
            ("Points:\n - a\n   - b\n  # c", ["Points:", "- a", "- b", "# c"]),
            # GFM table
            ("a | b\n-|-\nc | d", ["a | b", "-|-", "c | d"]),
            # every line keeps its own line, not one soft-wrapped line
            ("step 1\nstep 2\nstep 3", ["step 1", "step 2", "step 3"]),
            # a literal trailing backslash stays literal before the hard break
            ("path C:\\\nnext", ["path C:\\", "next"]),
        ],
    )
    def test_content_lines_render_as_plain_text_lines(self, content, lines):
        html = self._render(content=content)
        assert html == "<p><strong>A</strong><br />\n" + "<br />\n".join(lines) + "</p>\n"

    def test_indented_content_after_blank_line_is_not_a_code_block(self):
        html = self._render(content="intro\n\n    indented *x*")
        assert "<pre>" not in html
        assert "<p>indented *x*</p>" in html

    def test_quote_ending_in_equals_with_trailing_spaces_is_not_a_setext_heading(self):
        # Drive keeps trailing whitespace in quoted_text (PR #991 QA round 2, live).
        html = self._render(quoted_text="Summary\n===  ")
        assert "<h1>" not in html
        assert "<blockquote>\n<p>Summary<br />\n===</p>\n</blockquote>" in html

    def test_indented_quote_line_is_not_a_list(self):
        html = self._render(quoted_text="   - indented quote")
        assert "<blockquote>\n<p>- indented quote</p>\n</blockquote>" in html

    @pytest.mark.parametrize(
        "reply, expected",
        [
            ("r\n\n---", "<p><strong>B</strong>: r</p>\n<p>---</p>"),
            ("r\n\n        deep *x*", "<p><strong>B</strong>: r</p>\n<p>deep *x*</p>"),
            ("r\n- not an item", "<strong>B</strong>: r<br />\n- not an item"),
        ],
    )
    def test_reply_continuation_stays_plain_text_in_the_item(self, reply, expected):
        html = self._render(reply=reply)
        assert "<pre>" not in html and "<hr" not in html
        assert expected in html
        assert html.count("<li>") == 1

    def test_reply_first_line_is_not_block_escaped(self):
        # It follows "**B**: " on the same line, so "1." can't start a list.
        comments = [
            {
                "author": {"display_name": "A"},
                "content": "c",
                "replies": [{"author": {"display_name": "B"}, "content": "1. agreed"}],
            }
        ]
        md = ast_to_markdown([Paragraph(runs=[Run(text="body")])], comments=comments)
        assert "  - **B**: 1. agreed\n" in md

    def test_no_comments_section_when_comments_is_none(self):
        nodes = [Paragraph(runs=[Run(text="body")])]
        assert "## Comments" not in ast_to_markdown(nodes, comments=None)


class TestGetDocAsMarkdownTool:
    def test_is_read_only(self):
        assert _docs_annotations["get_doc_as_markdown"].read_only_hint is True

    async def test_returns_markdown_for_simple_doc(self):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para("Hello\n", para_style={"namedStyleType": "HEADING_1"})]},
        }
        ctx = _make_ctx(docs_service=docs_service, drive_service=MagicMock())
        result = await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=ctx)
        assert result["doc_id"] == "doc1"
        assert result["title"] == "My Doc"
        assert result["markdown"] == "# Hello\n"

    async def test_include_comments_fetches_and_appends_open_comments_only(self):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para("Hello\n")]},
        }
        drive_service = MagicMock()
        drive_service.comments.return_value.list.return_value.execute.return_value = {
            "comments": [
                {
                    "id": "c1",
                    "content": "open one",
                    "author": {"displayName": "Alice"},
                    "resolved": False,
                    "deleted": False,
                    "replies": [],
                },
                {
                    "id": "c2",
                    "content": "resolved one",
                    "author": {"displayName": "Bob"},
                    "resolved": True,
                    "deleted": False,
                    "replies": [],
                },
            ]
        }
        ctx = _make_ctx(docs_service=docs_service, drive_service=drive_service)
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", include_comments=True, ctx=ctx
        )
        assert "open one" in result["markdown"]
        assert "resolved one" not in result["markdown"]

    async def test_no_comments_section_when_include_comments_false(self):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para("Hello\n")]},
        }
        drive_service = MagicMock()
        ctx = _make_ctx(docs_service=docs_service, drive_service=drive_service)
        result = await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=ctx)
        assert "## Comments" not in result["markdown"]
        drive_service.comments.assert_not_called()

    async def test_api_error_returns_error_dict(self):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.side_effect = RuntimeError(
            "boom"
        )
        ctx = _make_ctx(docs_service=docs_service, drive_service=MagicMock())
        result = await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=ctx)
        assert "error" in result

    async def test_local_path_writes_to_disk_and_returns_manifest(self, tmp_path):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para("Hello\n")]},
        }
        ctx = _make_ctx(docs_service=docs_service, drive_service=MagicMock())
        dest = tmp_path / "out.md"
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", local_path=str(dest), ctx=ctx
        )
        assert result == {
            "local_path": str(dest),
            "bytes_written": dest.stat().st_size,
            "doc_id": "doc1",
            "title": "My Doc",
        }

    async def test_local_path_file_is_byte_identical_to_inline_markdown(self, tmp_path):
        """#958: the file holds the raw Markdown (comments included), not the JSON envelope."""
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para('Héllo 😀 "quoted"\n'), _para("Second\n")]},
        }
        drive_service = MagicMock()
        drive_service.comments.return_value.list.return_value.execute.return_value = {
            "comments": [
                {
                    "id": "c1",
                    "content": "open one",
                    "author": {"displayName": "Alice"},
                    "resolved": False,
                    "deleted": False,
                    "replies": [],
                }
            ]
        }
        ctx = _make_ctx(docs_service=docs_service, drive_service=drive_service)
        inline = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", include_comments=True, ctx=ctx
        )
        dest = tmp_path / "out.md"
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", include_comments=True, local_path=str(dest), ctx=ctx
        )
        assert "## Comments" in inline["markdown"]
        assert dest.read_bytes() == inline["markdown"].encode("utf-8")
        assert result["bytes_written"] == len(inline["markdown"].encode("utf-8"))

    async def test_local_path_directory_writes_doc_id_md(self, tmp_path):
        docs_service = MagicMock()
        docs_service.documents.return_value.get.return_value.execute.return_value = {
            "documentId": "doc1",
            "title": "My Doc",
            "body": {"content": [_para("Hello\n")]},
        }
        ctx = _make_ctx(docs_service=docs_service, drive_service=MagicMock())
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", local_path=str(tmp_path), ctx=ctx
        )
        assert result["local_path"] == str(tmp_path / "doc1.md")
        assert (tmp_path / "doc1.md").read_text(encoding="utf-8").startswith("Hello")


_MD_CACHE_DOC = {
    "documentId": "doc1",
    "title": "My Doc",
    "revisionId": "rev-1",
    "body": {"content": [_para("Hello\n")]},
}


class _FakeDocs:
    """Backs a docs service whose documents().get() serves a revisionId probe
    (fields="revisionId") or the full document, counting each kind. `service` is
    the MagicMock the tool is given."""

    def __init__(self, document):
        self.document = document
        self.probes = 0
        self.reads = 0
        self.on_read = None
        self.service = MagicMock()
        self.service.documents.return_value.get.side_effect = self.get

    def get(self, documentId, fields=None, includeTabsContent=False):
        def execute(**_):
            if fields == "revisionId":
                self.probes += 1
                return {"revisionId": self.document.get("revisionId")}
            self.reads += 1
            if self.on_read:
                self.on_read()
            return self.document

        return MagicMock(execute=execute)


class TestGetDocAsMarkdownCache:
    """get_doc_as_markdown reads through the doc cache (#1527), validated against
    the Docs API's revisionId (PR #1548 QA round 1)."""

    def _setup(self, document=None):
        from mcp_gee_sweet.cache import DocContentCache

        docs = _FakeDocs(dict(document or _MD_CACHE_DOC))
        drive_service = MagicMock()
        doc_cache = DocContentCache(db_path=":memory:", ttl=60, principal="test")
        ctx = _make_ctx(docs_service=docs.service, drive_service=drive_service, doc_cache=doc_cache)
        return docs, drive_service, doc_cache, ctx

    async def _export(self, ctx, **kwargs):
        return await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=ctx, **kwargs)

    @pytest.mark.parametrize("validate", [False, True])
    async def test_second_call_is_served_from_the_cache(self, validate, monkeypatch):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", validate)
        docs, drive_service, _, ctx = self._setup()
        first = await self._export(ctx)
        second = await self._export(ctx)
        assert first == second == {"doc_id": "doc1", "title": "My Doc", "markdown": "Hello\n"}
        assert docs.reads == 1
        assert docs.probes == (2 if validate else 0)
        drive_service.files.assert_not_called()

    async def test_a_new_revision_is_read_at_once(self, monkeypatch):
        # An edit made outside this server (the Docs editor) changes revisionId at
        # once, where Drive's modifiedTime lagged by minutes (PR #1548 QA round 1).
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        docs, _, _, ctx = self._setup()
        await self._export(ctx)
        docs.document = {
            **_MD_CACHE_DOC,
            "revisionId": "rev-2",
            "body": {"content": [_para("Edited\n")]},
        }
        result = await self._export(ctx)
        assert result["markdown"] == "Edited\n"
        assert docs.reads == 2

    async def test_a_document_without_a_revision_id_is_read_live(self, monkeypatch):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        document = {k: v for k, v in _MD_CACHE_DOC.items() if k != "revisionId"}
        docs, _, _, ctx = self._setup(document)
        await self._export(ctx)
        await self._export(ctx)
        assert docs.reads == 2

    async def test_a_failed_revision_probe_is_an_error_without_drive(self, monkeypatch):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        _, drive_service, _, ctx = self._setup()
        failing = MagicMock()
        failing.documents.return_value.get.return_value.execute.side_effect = RuntimeError("boom")
        ctx.request_context.lifespan_context.docs_service = failing
        assert await self._export(ctx) == {"error": "boom"}
        drive_service.files.assert_not_called()

    async def test_mark_dirty_invalidates_it(self, monkeypatch):
        # Every Docs edit marks the doc dirty through doc_cache.mark_dirty(doc_id).
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", False)
        docs, _, doc_cache, ctx = self._setup()
        await self._export(ctx)
        doc_cache.mark_dirty("doc1")
        await self._export(ctx)
        assert docs.reads == 2

    async def test_edit_landing_mid_fetch_isnt_overwritten(self, monkeypatch):
        # #1032: an edit's mark_dirty during the fetch stops the pre-edit store.
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        docs, _, doc_cache, ctx = self._setup()
        docs.on_read = lambda: doc_cache.mark_dirty("doc1")
        await self._export(ctx)
        assert doc_cache.get_document("doc1") is None

    async def test_comments_are_read_on_every_call(self, monkeypatch):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        docs, drive_service, _, ctx = self._setup()
        drive_service.comments.return_value.list.return_value.execute.return_value = {
            "comments": []
        }
        for _ in range(2):
            await self._export(ctx, include_comments=True)
        assert docs.reads == 1
        assert drive_service.comments.return_value.list.call_count == 2

    @pytest.mark.parametrize(
        ("document", "max_age"),
        [
            ({**_MD_CACHE_DOC, "inlineObjects": {"img1": {}}}, "_IMAGE_DOCUMENT_MAX_AGE"),
            (_MD_CACHE_DOC, "_REVISION_ID_MAX_AGE"),
        ],
    )
    async def test_an_entry_expires_at_its_max_age(self, document, max_age, monkeypatch):
        import time

        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        docs, _, doc_cache, ctx = self._setup(document)
        doc_cache.set_ttl(10 * 24 * 3600)
        await self._export(ctx)
        await self._export(ctx)
        assert docs.reads == 1
        later = time.time() + getattr(markdown_export, max_age) + 1
        monkeypatch.setattr(time, "time", lambda: later)
        await self._export(ctx)
        assert docs.reads == 2

    async def test_refetch_of_an_expired_entry_is_cached(self, monkeypatch):
        # PR #1264 QA round 1: a lookup that finds a stale row marks it dirty
        # itself. A snapshot taken before the lookup made every refetch's store a
        # no-op, so the doc was re-read on every call.
        import time

        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", False)
        docs, _, doc_cache, ctx = self._setup()
        await self._export(ctx)
        later = time.time() + 61  # past the 60 s TTL
        monkeypatch.setattr(time, "time", lambda: later)
        await self._export(ctx)
        await self._export(ctx)
        assert docs.reads == 2
        assert doc_cache.get_document("doc1") is not None

    async def test_refetch_at_a_new_revision_is_cached(self, monkeypatch):
        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", True)
        docs, _, doc_cache, ctx = self._setup()
        await self._export(ctx)
        docs.document = {**_MD_CACHE_DOC, "revisionId": "rev-2"}
        await self._export(ctx)
        await self._export(ctx)
        assert docs.reads == 2
        assert doc_cache.get_document("doc1", current_revision_id="rev-2") is not None

    async def test_cached_oversized_result_also_raises(self, monkeypatch):
        # #242: the cap applies to a result built from a cached document too.
        from mcp_gee_sweet.tools import response_limits

        monkeypatch.setattr(markdown_export, "CACHE_VALIDATE_MODIFIED_TIME", False)
        docs, _, _, ctx = self._setup()
        await self._export(ctx)
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError, match="safety cap"):
            await self._export(ctx)
        assert docs.reads == 1


@pytest.mark.parametrize("text", ["call(`value`)", "`leading", "trailing`", "``nested``"])
@pytest.mark.parametrize("link_url", [None, "https://example.com/code"])
def test_inline_code_backticks_survive_markdown_rendering(text, link_url):
    nodes = [
        Paragraph(
            runs=[Run(text="see "), Run(text=text, font_family="Courier New", link_url=link_url)]
        )
    ]
    rendered = ElementTree.fromstring(markdown.markdown(ast_to_markdown(nodes)))
    code = rendered.find(".//code")
    assert code is not None
    assert code.text == text
    if link_url:
        assert rendered.find("a").attrib["href"] == link_url


def _inline_code(markdown_text):
    """Each code span's content in the first paragraph, as strict CommonMark parses it."""
    inline = next(t for t in _COMMONMARK.parse(markdown_text) if t.type == "inline")
    return [t.content for t in inline.children if t.type == "code_inline"]


class TestInlineCodeCommonMark:
    """#938: code-span edge cases checked against a strict CommonMark parser."""

    @pytest.mark.parametrize(
        "text",
        [
            "call(`value`)",
            "`leading",
            "trailing`",
            "``nested``",
            " both ends ",
            " leading only",
            "trailing only ",
            "  ",
            " `x` ",
            "  double  ",
        ],
    )
    @pytest.mark.parametrize("link_url", [None, "https://example.com/code"])
    def test_code_span_content_survives_exactly(self, text, link_url):
        nodes = [Paragraph(runs=[Run(text="see "), _code(text, link_url=link_url), Run(text=".")])]
        assert _inline_code(ast_to_markdown(nodes)) == [text]

    def test_adjacent_code_runs_merge_into_one_span(self):
        # Docs splits a run at a style change; Markdown can't show bold code.
        nodes = [Paragraph(runs=[Run(text="a "), _code("x`"), _code("`y", bold=True)])]
        assert _inline_code(ast_to_markdown(nodes)) == ["x``y"]

    def test_adjacent_code_runs_with_same_link_merge(self):
        url = "https://example.com"
        nodes = [
            Paragraph(runs=[Run(text="a "), _code("x", link_url=url), _code("y", link_url=url)])
        ]
        assert ast_to_markdown(nodes) == f"a [`xy`]({url})\n"

    def test_adjacent_code_runs_with_different_links_stay_separate(self):
        nodes = [
            Paragraph(
                runs=[
                    Run(text="a "),
                    _code("x", link_url="https://a.example"),
                    _code("y", link_url="https://b.example"),
                    _code("z"),
                ]
            )
        ]
        assert _inline_code(ast_to_markdown(nodes)) == ["x", "y", "z"]

    def test_code_run_merge_does_not_mutate_input(self):
        first, second = _code("x"), _code("y")
        ast_to_markdown([Paragraph(runs=[Run(text="a "), first, second])])
        assert (first.text, second.text) == ("x", "y")

    def test_newline_in_inline_code_does_not_start_a_new_block(self):
        nodes = [Paragraph(runs=[Run(text="a "), _code("x\n# y\n- z\n\nw"), Run(text=" b")])]
        rendered = ast_to_markdown(nodes)
        tokens = _COMMONMARK.parse(rendered)
        assert [t.type for t in tokens] == ["paragraph_open", "inline", "paragraph_close"]
        assert _inline_code(rendered) == ["x", "# y", "- z", "w"]
        assert rendered == "a `x`<br>`# y`<br>`- z`<br><br>`w` b\n"

    def test_newline_in_inline_code_inside_blockquote_stays_one_line(self):
        nodes = [Paragraph(runs=[Run(text="a "), _code("x\ny")], blockquote_depth=1)]
        assert ast_to_markdown(nodes) == "> a `x`<br>`y`\n"


class TestTableCellCodeCommonMark:
    """#938: inline code inside a GFM pipe-table cell."""

    def _render_cell(self, children):
        from mcp_gee_sweet.tools.docs.ast import Cell, Row

        table = Table(
            rows=[
                Row(cells=[Cell(children=[Run(text="h")])]),
                Row(cells=[Cell(children=children)]),
            ]
        )
        rendered = ast_to_markdown([table])
        html = _COMMONMARK.render(rendered)
        return rendered, html[html.index("<td>") + 4 : html.index("</td>")]

    def test_pipe_in_code_has_no_backslash(self):
        rendered, cell = self._render_cell([_code("a|b")])
        assert "\\" not in rendered
        assert cell == "<code>a|b</code>"

    def test_pipe_code_escapes_html_special_characters(self):
        _, cell = self._render_cell([_code("<a> & b|c")])
        assert cell == "<code>&lt;a&gt; &amp; b|c</code>"

    def test_code_without_pipe_stays_a_code_span(self):
        rendered, cell = self._render_cell([_code(" `x` ")])
        assert "| ``  `x`  `` |" in rendered
        assert cell == "<code> `x` </code>"

    def test_newline_in_code_becomes_br_outside_the_code(self):
        _, cell = self._render_cell([Run(text="t "), _code("x\ny")])
        assert cell == "t <code>x</code><br><code>y</code>"

    def test_code_paragraphs_in_one_cell_join_with_br(self):
        # doc_to_ast prefixes the second paragraph's first run with "\n".
        _, cell = self._render_cell([_code("x"), _code("\ny|z")])
        assert cell == "<code>x</code><br><code>y|z</code>"

    def test_plain_pipe_next_to_code_is_still_escaped(self):
        _, cell = self._render_cell([Run(text="a|b "), _code("c")])
        assert cell == "a|b <code>c</code>"

    def test_linked_code_with_pipe_in_url_stays_in_one_cell(self):
        rendered, cell = self._render_cell([_code("c", link_url="https://e.example/a|b")])
        assert rendered.splitlines()[2].count("|") - rendered.splitlines()[2].count("\\|") == 2
        assert cell == '<a href="https://e.example/a%7Cb"><code>c</code></a>'

    def test_pipe_code_keeps_markdown_punctuation_literal(self):
        # Text inside raw <code> is still parsed as Markdown (PR #968 QA round 1).
        text = "a|*b* _c_ [x](y) ~~d~~ `e` <i> &amp;"
        _, cell = self._render_cell([_code(text)])
        assert cell == "<code>a|*b* _c_ [x](y) ~~d~~ `e` &lt;i&gt; &amp;amp;</code>"

    def test_backslash_before_pipe_in_code_survives(self):
        _, cell = self._render_cell([_code("C:\\|x")])
        assert cell == "<code>C:\\|x</code>"

    def test_linked_code_paragraph_break_lands_outside_the_link(self):
        url = "https://e.example"
        _, cell = self._render_cell([_code("x"), _code("\nb", link_url=url)])
        assert cell == f'<code>x</code><br><a href="{url}"><code>b</code></a>'

    def test_plain_run_rendered_in_table_is_table_safe(self):
        from mcp_gee_sweet.tools.docs.ast_to_markdown import _render_run

        assert _render_run(Run(text="a|b\nc"), in_table=True) == "a\\|b<br>c"


class TestPlainTextEscapingCommonMark:
    """PR #968 QA round 1: plain text that looks like HTML, an entity, or GFM
    strikethrough must export as literal text."""

    def test_html_entity_and_tilde_render_literally(self):
        text = "Use <br> or &#124; and &amp; and ~~old~~ </p> <!-- x -->"
        rendered = ast_to_markdown([Paragraph(runs=[Run(text=text)])])
        inline = next(t for t in _COMMONMARK.parse(rendered) if t.type == "inline")
        assert [t.type for t in inline.children] == ["text"]
        assert inline.children[0].content == text

    def test_prose_ampersand_and_less_than_stay_unescaped(self):
        rendered = ast_to_markdown([Paragraph(runs=[Run(text="AT&T: a < b & c")])])
        assert rendered == "AT&T: a < b & c\n"

    def test_linked_code_trailing_soft_break_lands_outside_the_link(self):
        url = "https://e.example"
        nodes = [Paragraph(runs=[Run(text="a "), _code("x\n", link_url=url), Run(text="b")])]
        rendered = ast_to_markdown(nodes)
        assert rendered == f"a [`x`]({url})<br>b\n"
        assert _COMMONMARK.render(rendered) == (
            f'<p>a <a href="{url}"><code>x</code></a><br>b</p>\n'
        )


class TestSoftBreakCommonMark:
    """#1057: a soft break in non-code text exports as a <br> hard break, in
    every block type, never as a raw "\\v" or a newline that joins the lines."""

    def _html(self, nodes):
        rendered = ast_to_markdown(nodes)
        assert "\v" not in rendered
        return _COMMONMARK.render(rendered)

    def test_paragraph_from_live_doc_shape(self):
        doc = {"body": {"content": [_para("first\vsecond\vthird\n")]}}
        rendered = ast_to_markdown(document_to_ast(doc))
        assert rendered == "first<br>second<br>third\n"
        assert _COMMONMARK.render(rendered) == "<p>first<br>second<br>third</p>\n"

    def test_line_that_looks_like_a_block_stays_in_the_paragraph(self):
        html = self._html([Paragraph(runs=[Run(text="intro\n# not a heading\n- not a list")])])
        assert html == "<p>intro<br># not a heading<br>- not a list</p>\n"

    def test_heading_and_bullet_keep_their_line(self):
        nodes = [
            Heading(level=2, runs=[Run(text="Title\nsubtitle")]),
            BulletItem(runs=[Run(text="item\nmore")], ordered=False, depth=0),
        ]
        assert self._html(nodes) == (
            "<h2>Title<br>subtitle</h2>\n<ul>\n<li>item<br>more</li>\n</ul>\n"
        )

    def test_blockquote(self):
        html = self._html([Paragraph(runs=[Run(text="a\nb")], blockquote_depth=1)])
        assert html == "<blockquote>\n<p>a<br>b</p>\n</blockquote>\n"

    def test_emphasis_closes_around_edge_breaks(self):
        nodes = [Paragraph(runs=[Run(text="\nbold\n", bold=True), Run(text="x")])]
        assert self._html(nodes) == "<p><br><strong>bold</strong><br>x</p>\n"

    def test_emphasis_spans_an_inner_break(self):
        nodes = [Paragraph(runs=[Run(text="one\ntwo", italic=True)])]
        assert self._html(nodes) == "<p><em>one<br>two</em></p>\n"

    def test_edge_breaks_land_outside_the_link(self):
        url = "https://e.example"
        nodes = [Paragraph(runs=[Run(text="a"), Run(text="\nlink\n", link_url=url), Run(text="b")])]
        rendered = ast_to_markdown(nodes)
        assert rendered == f"a<br>[link]({url})<br>b\n"
        assert _COMMONMARK.render(rendered) == f'<p>a<br><a href="{url}">link</a><br>b</p>\n'

    # PR #1088 QA round 1: a space between the edge break and the run's own
    # edge kept the break inside the link, on both the plain and code paths.
    @pytest.mark.parametrize("code", [False, True])
    def test_space_beside_edge_break_stays_outside_the_link(self, code):
        url = "https://e.example"
        run = (_code if code else Run)(text=" \nlink\n ", link_url=url)
        rendered = ast_to_markdown([Paragraph(runs=[Run(text="a"), run, Run(text="b")])])
        inner = "`link`" if code else "link"
        assert rendered == f"a <br>[{inner}]({url})<br> b\n"
        html = _COMMONMARK.render(rendered)
        inner_html = "<code>link</code>" if code else "link"
        assert html == f'<p>a <br><a href="{url}">{inner_html}</a><br> b</p>\n'

    def test_space_beside_edge_break_in_table_cell(self):
        url = "https://e.example"
        cell = Cell(children=[Run(text="x"), Run(text=" \nlink", link_url=url)])
        rendered = ast_to_markdown([Table(rows=[Row(cells=[cell])])])
        assert rendered == f"| x <br>[link]({url}) |\n| --- |\n"

    def test_code_run_of_whitespace_and_breaks_keeps_the_fence(self):
        # Its link can't render, so it doesn't give up the fenced block.
        nodes = [Paragraph(runs=[_code("x"), _code(" \n ", link_url="https://e.example")])]
        assert ast_to_markdown(nodes).startswith("```\nx")

    def test_break_only_run(self):
        nodes = [Paragraph(runs=[Run(text="a"), Run(text="\n", bold=True), Run(text="b")])]
        assert self._html(nodes) == "<p>a<br>b</p>\n"

    def test_table_cell(self):
        doc_cell = {"content": [_para("x\vy\n")]}
        doc = {"body": {"content": [{"table": {"tableRows": [{"tableCells": [doc_cell]}]}}]}}
        rendered = ast_to_markdown(document_to_ast(doc))
        assert rendered == "| x<br>y |\n| --- |\n"

    def test_markup_next_to_a_break_stays_literal(self):
        text = "a <\nb> &\namp; c"
        html = self._html([Paragraph(runs=[Run(text=text)])])
        assert html == "<p>a &lt;<br>b&gt; &amp;<br>amp; c</p>\n"


class TestBangBeforeLinkCommonMark:
    """#969: a run ending in "!" followed by a linked run exported as
    "wow![x](url)", which CommonMark reads as an image."""

    URL = "https://e.example"

    def _html(self, runs):
        return _COMMONMARK.render(ast_to_markdown([Paragraph(runs=runs)]))

    def test_plain_bang_before_link_stays_text(self):
        runs = [Run(text="wow!"), Run(text="x", link_url=self.URL)]
        assert ast_to_markdown([Paragraph(runs=runs)]) == f"wow\\![x]({self.URL})\n"
        assert self._html(runs) == f'<p>wow!<a href="{self.URL}">x</a></p>\n'

    def test_plain_bang_before_linked_code(self):
        runs = [Run(text="wow!"), _code("x", link_url=self.URL)]
        assert self._html(runs) == f'<p>wow!<a href="{self.URL}"><code>x</code></a></p>\n'

    def test_plain_bang_before_linked_image(self):
        runs = [Run(text="wow!"), Image(src="https://i.example/p.png", alt="p", link_url=self.URL)]
        assert self._html(runs) == (
            f'<p>wow!<a href="{self.URL}"><img src="https://i.example/p.png" alt="p" /></a></p>\n'
        )

    def test_empty_run_between_does_not_hide_the_boundary(self):
        runs = [Run(text="wow!"), Run(text=""), Run(text="x", link_url=self.URL)]
        assert self._html(runs) == f'<p>wow!<a href="{self.URL}">x</a></p>\n'

    def test_literal_backslash_before_bang(self):
        # "a\" escapes to "a\\", which leaves the "!" live, so it still needs one.
        runs = [Run(text="a\\!"), Run(text="x", link_url=self.URL)]
        assert self._html(runs) == f'<p>a\\!<a href="{self.URL}">x</a></p>\n'

    def test_bang_not_before_link_is_left_alone(self):
        assert ast_to_markdown([Paragraph(runs=[Run(text="wow! "), Run(text="ok!")])]) == (
            "wow! ok!\n"
        )
        runs = [Run(text="wow!"), Image(src="https://i.example/p.png", alt="p")]
        assert ast_to_markdown([Paragraph(runs=runs)]) == "wow!![p](https://i.example/p.png)\n"
        assert self._html(runs) == '<p>wow!<img src="https://i.example/p.png" alt="p" /></p>\n'

    def test_table_cell(self):
        cell = Cell(children=[Run(text="wow!"), Run(text="x", link_url=self.URL)])
        table = Table(rows=[Row(cells=[cell]), Row(cells=[Cell(children=[Run(text="b")])])])
        html = _COMMONMARK.render(ast_to_markdown([table]))
        assert f'<th>wow!<a href="{self.URL}">x</a></th>' in html


class TestLookaheadEscapeAcrossRunsCommonMark:
    """PR #981 QA round 1: "<" and "&" are escaped only when the text after
    them would make a tag, autolink, or entity. A run boundary (e.g. a color
    change mid-word, which Markdown doesn't render) hid that text."""

    def _render(self, *texts):
        rendered = ast_to_markdown([Paragraph(runs=[Run(text=t) for t in texts])])
        inline = next(t for t in _COMMONMARK.parse(rendered) if t.type == "inline")
        return rendered, inline

    @pytest.mark.parametrize(
        "texts",
        [
            ("a <", "b> text"),
            ("AT&", "amp;T"),
            ("see <", "https://x.io>"),
            ("x &", "#124; y"),
            ("&", "am", "p; split three ways"),
            ("a <", "", "b> empty run between"),
        ],
    )
    def test_split_syntax_renders_literally(self, texts):
        _, inline = self._render(*texts)
        assert [t.type for t in inline.children] == ["text"]
        assert inline.children[0].content == "".join(texts)

    @pytest.mark.parametrize(
        "texts",
        [("a <", " b"), ("AT&", "T"), ("a &", " b"), ("1 <", "2")],
    )
    def test_prose_stays_unescaped(self, texts):
        rendered, _ = self._render(*texts)
        assert rendered == "".join(texts) + "\n"

    def test_less_than_before_inline_code_is_left_alone(self):
        rendered = ast_to_markdown([Paragraph(runs=[Run(text="a <"), _code("b")])])
        assert rendered == "a <`b`\n"

    def test_table_cell(self):
        cell = Cell(children=[Run(text="a <"), Run(text="b> text")])
        table = Table(rows=[Row(cells=[cell]), Row(cells=[Cell(children=[Run(text="c")])])])
        html = _COMMONMARK.render(ast_to_markdown([table]))
        assert "<th>a &lt;b&gt; text</th>" in html


_DECIMAL_LEVEL = {"glyphType": "DECIMAL"}


class TestOrderedListNumbering:
    """#1208: every ordered item rendered as "1.", so an item continuing a Docs
    list after an interrupting block read back as the start of a second list.
    doc_to_ast numbers items per listId and nesting level; ast_to_markdown
    writes that number."""

    @staticmethod
    def _item(text, list_id="l1", level=0):
        return _para(f"{text}\n", bullet={"listId": list_id, "nestingLevel": level})

    @staticmethod
    def _table():
        return {
            "table": {
                "tableRows": [{"tableCells": [{"tableCellStyle": {}, "content": [_para("c\n")]}]}]
            }
        }

    def _doc(self, content, lists=None):
        return {
            "body": {"content": content},
            "lists": lists or {"l1": {"listProperties": {"nestingLevels": [_DECIMAL_LEVEL] * 3}}},
        }

    def _numbers(self, doc):
        return [n.number for n in document_to_ast(doc) if isinstance(n, BulletItem)]

    def test_table_between_items_continues_the_count(self):
        doc = self._doc([self._item("step one"), self._table(), self._item("step two")])
        assert self._numbers(doc) == [1, 2]

    def test_paragraph_between_items_continues_the_count(self):
        doc = self._doc([self._item("a"), _para("aside\n"), self._item("b"), self._item("c")])
        assert self._numbers(doc) == [1, 2, 3]

    def test_each_list_id_counts_separately(self):
        lists = {
            lid: {"listProperties": {"nestingLevels": [_DECIMAL_LEVEL]}} for lid in ("l1", "l2")
        }
        doc = self._doc(
            [self._item("a"), self._item("x", "l2"), self._item("b"), self._item("y", "l2")],
            lists,
        )
        assert self._numbers(doc) == [1, 1, 2, 2]

    def test_sublevel_restarts_under_each_parent_item(self):
        doc = self._doc(
            [
                self._item("a"),
                self._item("a1", level=1),
                self._item("a2", level=1),
                self._item("b"),
                self._item("b1", level=1),
            ]
        )
        assert self._numbers(doc) == [1, 1, 2, 2, 1]

    def test_unordered_parent_still_restarts_an_ordered_sublevel(self):
        lists = {
            "l1": {"listProperties": {"nestingLevels": [{"glyphSymbol": "●"}, _DECIMAL_LEVEL]}}
        }
        doc = self._doc(
            [
                self._item("a"),
                self._item("a1", level=1),
                self._item("a2", level=1),
                self._item("b"),
                self._item("b1", level=1),
            ],
            lists,
        )
        assert self._numbers(doc) == [None, 1, 2, None, 1]

    @pytest.mark.parametrize(
        ("glyph", "start", "expected"),
        [
            ("DECIMAL", None, [1, 2]),
            ("DECIMAL", 5, [5, 6]),
            # The NestingLevel.startNumber reference: 0 is 1 only for lettered and
            # Roman-numeral lists (PR #1234 QA round 1).
            ("DECIMAL", 0, [0, 1]),
            ("ZERO_DECIMAL", 0, [0, 1]),
            ("ALPHA", 0, [1, 2]),
            ("UPPER_ALPHA", 0, [1, 2]),
            ("ROMAN", 0, [1, 2]),
            ("UPPER_ROMAN", 0, [1, 2]),
        ],
    )
    def test_start_number_offsets_the_count(self, glyph, start, expected):
        level = {"glyphType": glyph}
        if start is not None:
            level["startNumber"] = start
        doc = self._doc(
            [self._item("a"), self._item("b")],
            {"l1": {"listProperties": {"nestingLevels": [level]}}},
        )
        assert self._numbers(doc) == expected

    def test_table_cell_items_do_not_advance_the_body_count(self):
        """Measured live (PR #1234 QA round 1): with cell paragraphs and the body
        items after the table on one listId, Docs' txt and HTML exports number
        the body items from the list's start."""
        cell = {"tableCellStyle": {}, "content": [self._item("cell")]}
        table = {"table": {"tableRows": [{"tableCells": [cell]}]}}
        doc = self._doc([table, self._item("P"), self._item("b")])
        assert self._numbers(doc) == [1, 2]

    def test_number_does_not_take_part_in_equality(self):
        """Read-side metadata, like blockquote_path: a write-side AST (no number)
        equals a read-side one of the same list."""
        read = BulletItem(runs=[Run(text="a")], ordered=True, number=3)
        assert read == BulletItem(runs=[Run(text="a")], ordered=True)

    def test_renderer_writes_the_number(self):
        nodes = [
            BulletItem(runs=[Run(text="a")], ordered=True, number=1),
            BulletItem(runs=[Run(text="b")], ordered=True, number=2),
        ]
        assert ast_to_markdown(nodes) == "1. a\n2. b\n"

    def test_renderer_writes_a_zero(self):
        nodes = [BulletItem(runs=[Run(text="a")], ordered=True, number=0)]
        assert ast_to_markdown(nodes) == "0. a\n"

    def test_renderer_without_a_number_keeps_one(self):
        nodes = [BulletItem(runs=[Run(text="a")], ordered=True)]
        assert ast_to_markdown(nodes) == "1. a\n"

    @pytest.mark.parametrize("parent_ordered", [False, True])
    @pytest.mark.parametrize("quoted", [0, 1])
    def test_sublist_starting_past_one_stays_a_list_in_commonmark(self, parent_ordered, quoted):
        """PR #1234 QA round 1: CommonMark doesn't let a list starting at N != 1
        interrupt a paragraph, so "- a\\n  5. a1" read "5. a1" as the parent's
        text. An HTML comment line can interrupt it, so the sublist after it keeps
        its start number (#1370), and the parent list stays tight."""
        nodes = [
            BulletItem(
                runs=[Run(text="a")],
                ordered=parent_ordered,
                number=1 if parent_ordered else None,
                blockquote_depth=quoted,
            ),
            BulletItem(
                runs=[Run(text="a1")], depth=1, ordered=True, number=5, blockquote_depth=quoted
            ),
            BulletItem(
                runs=[Run(text="a2")], depth=1, ordered=True, number=6, blockquote_depth=quoted
            ),
        ]
        md = ast_to_markdown(nodes)
        assert "<!-- -->\n" in md
        assert "5. a1\n" in md
        assert "6. a2\n" in md
        html = "".join(_COMMONMARK.render(md).split())
        assert '<li>a<!----><olstart="5"><li>a1</li><li>a2</li></ol></li>' in html

    def test_item_at_same_or_shallower_depth_keeps_its_number(self):
        """Only an item deeper than the one before it starts a sublist mid-item.
        "- x\\n3. c" parses as a new list starting at 3."""
        nodes = [
            BulletItem(runs=[Run(text="x")]),
            BulletItem(runs=[Run(text="c")], ordered=True, number=3),
            BulletItem(runs=[Run(text="c1")], depth=1, ordered=True, number=1),
            BulletItem(runs=[Run(text="d")], ordered=True, number=4),
        ]
        md = ast_to_markdown(nodes)
        assert md.startswith("- x\n3. c\n")
        assert "\n4. d\n" in md
        assert '<ol start="3">' in _COMMONMARK.render(md)

    def test_interrupted_list_resumes_at_its_ordinal_in_commonmark(self):
        """The ticket's observed case (PR #1201 QA, TC-DOC233 step 5): one Docs
        list with a table between its two items.

        Since #1302 a table the same list continues past reads as inside the item
        before it, so the Markdown list doesn't end at it: both items are one list,
        numbered 1 and 2."""
        doc = self._doc([self._item("step one"), self._table(), self._item("step two")])
        md = ast_to_markdown(document_to_ast(doc))
        assert "\n2. step two\n" in md
        html = "".join(_COMMONMARK.render(md).split())
        assert html.startswith("<ol><li><p>stepone</p><table>")
        assert html.endswith("</table></li><li><p>steptwo</p></li></ol>")


def _indents(start, first_line=None, quoted=False):
    """paragraphStyle with both indents (pt), as emitter.py writes a block inside a
    list item, plus a quote's left border when `quoted`."""
    style = {
        "indentStart": {"magnitude": start},
        "indentFirstLine": {"magnitude": start if first_line is None else first_line},
    }
    if quoted:
        style["borderLeft"] = {"color": {}}
    return style


def _item(text, list_id="l1", level=0, named_style=None):
    para = _para(f"{text}\n", bullet={"listId": list_id, "nestingLevel": level})
    para["paragraph"]["paragraphStyle"] = {
        "indentStart": {"magnitude": 36 + 36 * level},
        "indentFirstLine": {"magnitude": 18 + 36 * level},
    }
    if named_style:
        para["paragraph"]["paragraphStyle"]["namedStyleType"] = named_style
    return para


def _one_cell_table(text="c"):
    cell = {"tableCellStyle": {}, "content": [_para(text)]}
    return {"table": {"tableRows": [{"tableCells": [cell]}]}}


def _flat_html(markdown_text):
    return "".join(_COMMONMARK.render(markdown_text).split())


class TestDocToAstBlocksInsideListItems:
    """#1302: the read-side inverse of #1094. A block emitter.py wrote inside a list
    item is unbulleted, with both indents at its item's text indent (plus 36pt per
    quote level), and the list goes on past it."""

    def _nodes(self, content, lists=None):
        return document_to_ast({"body": {"content": content}, "lists": lists or {}})

    def test_second_paragraph_is_inside_the_item(self):
        nodes = self._nodes([_item("one"), _para("more\n", para_style=_indents(36)), _item("two")])
        assert nodes[1].list_depth == 0
        assert nodes[1].blockquote_depth == 0

    def test_block_after_the_last_item_is_inside_it(self):
        nodes = self._nodes([_item("one"), _para("more\n", para_style=_indents(36))])
        assert nodes[1].list_depth == 0

    def test_quote_depth_counts_from_the_item_text_indent(self):
        """The issue's `> >` case: a quote in an item sits at 72pt, which from the
        margin reads as depth 2."""
        nodes = self._nodes(
            [_item("one"), _para("q\n", para_style=_indents(72, quoted=True)), _item("two")]
        )
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (0, 1)

    def test_nested_quote_inside_an_item(self):
        nodes = self._nodes(
            [_item("one"), _para("q\n", para_style=_indents(108, quoted=True)), _item("two")]
        )
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (0, 2)

    @pytest.mark.parametrize("after", [None, "margin"])
    def test_quote_after_the_last_item_keeps_its_margin_depth(self, after):
        """PR #1311 QA round 1: a margin `> > b` right after a list sits at 72pt,
        exactly where a quote in a level-0 item does. With no sign the list goes
        on, it reads as the margin quote, not one level shallower in the item."""
        content = [_item("a"), _para("b\n", para_style=_indents(72, quoted=True))]
        if after:
            content.append(_para("after\n"))
        nodes = self._nodes(content)
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (None, 2)

    def test_quote_followed_by_a_block_in_the_item_is_inside_it(self):
        nodes = self._nodes(
            [
                _item("a"),
                _para("q\n", para_style=_indents(72, quoted=True)),
                _para("more\n", para_style=_indents(36)),
            ]
        )
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (0, 1)
        assert nodes[2].list_depth == 0

    def test_block_under_a_nested_item(self):
        nodes = self._nodes(
            [_item("outer"), _item("inner", level=1), _para("more\n", para_style=_indents(72))]
        )
        assert nodes[2].list_depth == 1

    def test_block_under_an_outer_item_after_a_nested_one(self):
        nodes = self._nodes(
            [
                _item("outer"),
                _item("inner", level=1),
                _para("outer more\n", para_style=_indents(36)),
                _para("still outer\n", para_style=_indents(72, quoted=True)),
                _item("outer two"),
            ]
        )
        assert nodes[2].list_depth == 0
        # The nested item ended at the block before, so 72pt is a quote in the
        # outer item, not a paragraph in the inner one.
        assert (nodes[3].list_depth, nodes[3].blockquote_depth) == (0, 1)

    def test_text_indent_comes_from_the_documents_list_levels(self):
        level = {"indentStart": {"magnitude": 50}, "glyphType": "DECIMAL"}
        lists = {"l1": {"listProperties": {"nestingLevels": [level]}}}
        nodes = self._nodes([_item("one"), _para("more\n", para_style=_indents(50))], lists)
        assert nodes[1].list_depth == 0

    def test_heading_and_code_inside_an_item(self):
        heading = _para("H\n", para_style={**_indents(36), "namedStyleType": "HEADING_2"})
        code = _para("x = 1\n", style={"weightedFontFamily": {"fontFamily": "Courier New"}})
        code["paragraph"]["paragraphStyle"] = _indents(36)
        nodes = self._nodes([_item("one"), heading, code, _item("two")])
        assert isinstance(nodes[1], Heading)
        assert nodes[1].list_depth == 0
        assert nodes[2].list_depth == 0

    @pytest.mark.parametrize(
        "para_style",
        [
            None,  # at the margin
            _indents(36, first_line=18),  # a hanging indent isn't how a block is written
            _indents(54),  # between two levels' text indents
            _indents(36, quoted=True),  # a quote at the margin, after the list
        ],
    )
    def test_other_paragraphs_end_the_list(self, para_style):
        nodes = self._nodes(
            [
                _item("one"),
                _para("p\n", para_style=para_style),
                _para("q\n", para_style=_indents(36)),
            ]
        )
        assert nodes[1].list_depth is None
        assert nodes[2].list_depth is None

    def test_margin_quote_keeps_its_depth(self):
        nodes = self._nodes([_item("one"), _para("q\n", para_style=_indents(36, quoted=True))])
        assert (nodes[1].list_depth, nodes[1].blockquote_depth) == (None, 1)

    def test_block_without_a_list_is_not_inside_one(self):
        nodes = self._nodes([_para("more\n", para_style=_indents(36))])
        assert nodes[0].list_depth is None

    def test_table_the_list_continues_past_is_inside_the_item(self):
        """A table has no indent the API reports (checked live), so the list going
        on after it is the signal. Docs puts an empty, unindented paragraph before a
        table inserted in an item; it waits along with the table."""
        nodes = self._nodes([_item("one"), _para("\n"), _one_cell_table(), _item("two")])
        assert nodes[1].list_depth == 0
        assert nodes[2].list_depth == 0

    def test_table_before_an_indented_block_is_inside_the_item(self):
        nodes = self._nodes(
            [_item("one"), _one_cell_table(), _para("more\n", para_style=_indents(36))]
        )
        assert nodes[1].list_depth == 0

    def test_table_after_the_last_item_is_outside(self):
        nodes = self._nodes([_item("one"), _one_cell_table(), _para("after\n")])
        assert nodes[1].list_depth is None
        nodes = self._nodes([_item("one"), _one_cell_table()])
        assert nodes[1].list_depth is None

    def test_table_between_two_lists_is_outside(self):
        """What the write side makes of a table at the margin between two items:
        two Docs lists (measured live)."""
        nodes = self._nodes([_item("one"), _one_cell_table(), _item("two", list_id="l2")])
        assert nodes[1].list_depth is None

    def test_table_under_a_nested_item_takes_its_depth(self):
        nodes = self._nodes(
            [_item("outer"), _item("inner", level=1), _one_cell_table(), _item("next", level=1)]
        )
        assert nodes[2].list_depth == 1

    def test_table_before_a_sublist_of_the_other_type_is_inside_the_item(self):
        """PR #1311 QA round 1: #1072 gives a sublist of the other type its own
        listId, so the item right after the table is in a different list, but a
        nested one: the outer list goes on."""
        nodes = self._nodes(
            [
                _item("a"),
                _one_cell_table(),
                _item("b", list_id="l2", level=1),
                _item("c"),
            ]
        )
        assert nodes[1].list_depth == 0

    def test_table_after_a_sublist_of_the_other_type_is_inside_the_parent(self):
        nodes = self._nodes(
            [
                _item("a"),
                _item("b", list_id="l2", level=1),
                _one_cell_table(),
                _item("c"),
            ]
        )
        assert nodes[2].list_depth == 0

    def test_table_after_a_sublist_takes_the_depth_of_the_item_that_follows(self):
        """PR #1311 QA round 1: `- a` / `  - b` / table at 2 spaces / `- c`. The
        table is in a, not b."""
        nodes = self._nodes([_item("a"), _item("b", level=1), _one_cell_table(), _item("c")])
        assert nodes[2].list_depth == 0

    def test_block_after_a_sublist_of_the_other_type_uses_each_levels_list(self):
        nodes = self._nodes(
            [
                _item("a"),
                _item("b", list_id="l2", level=1),
                _para("in b\n", para_style=_indents(72)),
                _para("in a\n", para_style=_indents(36)),
                _item("c"),
            ]
        )
        assert nodes[2].list_depth == 1
        assert nodes[3].list_depth == 0

    def test_item_of_a_list_that_is_not_open_ends_the_list(self):
        nodes = self._nodes([_item("a"), _one_cell_table(), _item("x", list_id="l2"), _item("b")])
        assert nodes[1].list_depth is None

    def test_checkbox_heading_item_is_not_a_heading_item(self):
        """PR #1311 QA round 1: GFM reads `- [ ] ## Title` as task text, so a
        checkbox item styled HEADING_N stays a plain task item."""
        para = _item("☐ Title", named_style="HEADING_2")
        node = self._nodes([para])[0]
        assert node.checked is False
        assert node.heading_level is None

    def test_bulleted_heading_is_a_heading_item(self):
        """Sky's addition to #1302: "- # Title" writes a bulleted HEADING_1."""
        nodes = self._nodes([_item("Title", named_style="HEADING_1"), _item("plain")])
        assert isinstance(nodes[0], BulletItem)
        assert nodes[0].heading_level == 1
        assert nodes[1].heading_level is None


class TestAstToMarkdownBlocksInsideListItems:
    """#1302: a block with a list_depth is written indented to its item's content
    column, so CommonMark keeps it in the item and the list going past it."""

    def test_paragraph_inside_an_ordered_item(self):
        nodes = [
            BulletItem(runs=[Run(text="one")], ordered=True, number=1),
            Paragraph(runs=[Run(text="more")], list_depth=0),
            BulletItem(runs=[Run(text="two")], ordered=True, number=2),
        ]
        md = ast_to_markdown(nodes)
        assert md == "1. one\n\n   more\n\n2. two\n"
        assert _flat_html(md) == "<ol><li><p>one</p><p>more</p></li><li><p>two</p></li></ol>"

    def test_content_column_follows_the_marker_width(self):
        nodes = [
            BulletItem(runs=[Run(text="ten")], ordered=True, number=10),
            Paragraph(runs=[Run(text="more")], list_depth=0),
        ]
        md = ast_to_markdown(nodes)
        assert "\n    more\n" in md
        assert "<li><p>ten</p><p>more</p></li>" in _flat_html(md)

    def test_quote_inside_a_bullet_item(self):
        nodes = [
            BulletItem(runs=[Run(text="a")]),
            Paragraph(runs=[Run(text="quoted")], blockquote_depth=1, list_depth=0),
            BulletItem(runs=[Run(text="b")]),
        ]
        md = ast_to_markdown(nodes)
        assert "\n  > quoted\n" in md
        assert _flat_html(md) == (
            "<ul><li><p>a</p><blockquote><p>quoted</p></blockquote></li><li><p>b</p></li></ul>"
        )

    def test_code_block_inside_an_item(self):
        code = Paragraph(runs=[_code("x = 1\n\ny = 2")], list_depth=0)
        nodes = [BulletItem(runs=[Run(text="a")], ordered=True, number=1), code]
        tokens = _COMMONMARK.parse(ast_to_markdown(nodes))
        assert [t.content for t in tokens if t.type == "fence"] == ["x = 1\n\ny = 2\n"]
        types = [t.type for t in tokens]
        assert types[:2] == ["ordered_list_open", "list_item_open"]
        assert types.index("fence") < types.index("list_item_close")

    def test_table_inside_an_item(self):
        table = Table(rows=[Row(cells=[Cell(children=[Run(text="c")])])], list_depth=0)
        nodes = [
            BulletItem(runs=[Run(text="one")], ordered=True, number=1),
            table,
            BulletItem(runs=[Run(text="two")], ordered=True, number=2),
        ]
        html = _flat_html(ast_to_markdown(nodes))
        assert html.startswith("<ol><li><p>one</p><table>")
        assert html.endswith("</table></li><li><p>two</p></li></ol>")

    def test_block_under_a_nested_item(self):
        nodes = [
            BulletItem(runs=[Run(text="outer")]),
            BulletItem(runs=[Run(text="inner")], depth=1),
            Paragraph(runs=[Run(text="more")], list_depth=1),
            BulletItem(runs=[Run(text="outer two")]),
        ]
        md = ast_to_markdown(nodes)
        assert "\n    more\n" in md
        assert _flat_html(md) == (
            "<ul><li><p>outer</p><ul><li><p>inner</p><p>more</p></li></ul></li>"
            "<li><p>outertwo</p></li></ul>"
        )

    def test_quoted_item_keeps_its_quote_outside_the_indent(self):
        """A quoted list's item writes "> - a"; a quote inside that item has one
        quote level from the list's quote and one of its own."""
        nodes = [
            BulletItem(runs=[Run(text="a")], blockquote_depth=1),
            Paragraph(runs=[Run(text="inner")], blockquote_depth=2, list_depth=0),
        ]
        md = ast_to_markdown(nodes)
        assert md == "> - a\n>\n>   > inner\n"
        assert _flat_html(md) == (
            "<blockquote><ul><li><p>a</p><blockquote><p>inner</p></blockquote></li>"
            "</ul></blockquote>"
        )

    def test_quoted_list_continues_past_a_block_inside_an_item(self):
        """The blank lines around a block inside a quoted list's item keep the
        list's quote going (">"), so the list continues past the block."""
        nodes = [
            BulletItem(runs=[Run(text="a")], ordered=True, number=1, blockquote_depth=1),
            Paragraph(runs=[Run(text="more")], blockquote_depth=1, list_depth=0),
            BulletItem(runs=[Run(text="b")], ordered=True, number=2, blockquote_depth=1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "> 1. a\n>\n>    more\n>\n> 2. b\n"
        assert _flat_html(md) == (
            "<blockquote><ol><li><p>a</p><p>more</p></li><li><p>b</p></li></ol></blockquote>"
        )

    def test_table_inside_a_quoted_item_keeps_the_quote(self):
        """PR #1311 QA round 1: the table took no quote markers, which ended the
        list's quote and the list."""
        table = Table(rows=[Row(cells=[Cell(children=[Run(text="c")])])], list_depth=0)
        nodes = [
            BulletItem(runs=[Run(text="a")], blockquote_depth=1),
            table,
            BulletItem(runs=[Run(text="b")], blockquote_depth=1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "> - a\n>\n>   | c |\n>   | --- |\n>\n> - b\n"
        html = _flat_html(md)
        assert html.startswith("<blockquote><ul><li><p>a</p><table>")
        assert html.endswith("</table></li><li><p>b</p></li></ul></blockquote>")

    def test_list_depth_with_no_open_item_renders_at_the_margin(self):
        md = ast_to_markdown([Paragraph(runs=[Run(text="orphan")], list_depth=0)])
        assert md == "orphan\n"

    def test_margin_block_ends_the_items(self):
        nodes = [
            BulletItem(runs=[Run(text="a")]),
            Paragraph(runs=[Run(text="margin")]),
            Paragraph(runs=[Run(text="late")], list_depth=0),
        ]
        assert ast_to_markdown(nodes) == "- a\n\nmargin\n\nlate\n"

    @pytest.mark.parametrize("ordered", [False, True])
    def test_heading_item(self, ordered):
        nodes = [
            BulletItem(runs=[Run(text="Title")], ordered=ordered, number=1, heading_level=2),
            BulletItem(runs=[Run(text="plain")], ordered=ordered, number=2),
        ]
        md = ast_to_markdown(nodes)
        assert md.split("\n")[0].endswith(" ## Title")
        assert "<li><h2>Title</h2></li><li>plain</li>" in _flat_html(md)

    @pytest.mark.parametrize("text", ["# not a heading", "> not a quote", "1. not a sublist"])
    def test_item_text_that_looks_like_a_block_stays_text(self, text):
        md = ast_to_markdown([BulletItem(runs=[Run(text=text)])])
        expected = escape(text, quote=False).replace(" ", "")
        assert _flat_html(md) == f"<ul><li>{expected}</li></ul>"


class TestBlocksInsideListItemsRoundTrip:
    """#1302's repro: LB fixture cases, with the indents a live create_doc of
    md-lists-blocks.md reported, export with the same structure as their source."""

    def _export(self, content):
        return ast_to_markdown(document_to_ast({"body": {"content": content}, "lists": {}}))

    def test_lb06_quote(self):
        md = self._export(
            [
                _item("A bullet with a quote under it:"),
                _para("Quoted text inside the item.\n", para_style=_indents(72, quoted=True)),
                _item("Next bullet."),
            ]
        )
        assert "> >" not in md
        source = (
            "- A bullet with a quote under it:\n\n  > Quoted text inside the item.\n\n"
            "- Next bullet.\n"
        )
        assert _flat_html(md) == _flat_html(source)

    def test_table_in_a_quoted_item_stays_in_the_quote(self):
        """PR #1311 QA round 1, as read live: quoted items (72/54pt, bordered),
        then the empty unindented paragraph Docs puts before a table, the table,
        and the next item. Every line keeps the list's quote."""

        def quoted_item(text):
            para = _item(text)
            para["paragraph"]["paragraphStyle"] = {
                **_indents(72, first_line=54),
                "borderLeft": {"color": {}},
            }
            return para

        md = self._export([quoted_item("a"), _para("\n"), _one_cell_table(), quoted_item("c")])
        assert all(line.startswith(">") for line in md.strip().split("\n"))
        html = _flat_html(md)
        assert html.startswith("<blockquote><ul><li><p>a</p><table>")
        assert html.endswith("</table></li><li><p>c</p></li></ul></blockquote>")

    def test_lb11_two_quotes_stay_two(self):
        md = self._export(
            [
                _item("Two quotes follow:"),
                _para("First quote.\n", para_style=_indents(72, quoted=True)),
                _para("\n", para_style=_indents(36)),
                _para("Second quote.\n", para_style=_indents(72, quoted=True)),
                _item("Next item"),
            ]
        )
        html = _flat_html(md)
        assert html.count("<blockquote>") == 2
        assert html.endswith("<li><p>Nextitem</p></li></ul>")


class TestAdjacentQuotedBlocksStayOneQuote:
    """Adjacent quoted paragraphs in Docs are one quote (one bar); a plain blank line
    between them exported two (#1096 review)."""

    @staticmethod
    def _quotes(markdown_text):
        return [t.type for t in _COMMONMARK.parse(markdown_text)].count("blockquote_open")

    def test_two_quoted_paragraphs_are_one_quote(self):
        markdown_text = ast_to_markdown(
            [
                Paragraph(runs=[Run("a")], blockquote_depth=1),
                Paragraph(runs=[Run("b")], blockquote_depth=1),
            ]
        )
        assert markdown_text == "> a\n>\n> b\n"
        assert self._quotes(markdown_text) == 1

    def test_separator_paragraph_keeps_two_quotes(self):
        # emitter.py writes an unquoted empty paragraph between two separate quotes.
        markdown_text = ast_to_markdown(
            [
                Paragraph(runs=[Run("a")], blockquote_depth=1),
                Paragraph(runs=[]),
                Paragraph(runs=[Run("b")], blockquote_depth=1),
            ]
        )
        assert self._quotes(markdown_text) == 2

    def test_nested_quote_shares_the_outer_level(self):
        markdown_text = ast_to_markdown(
            [
                Paragraph(runs=[Run("a")], blockquote_depth=1),
                Paragraph(runs=[Run("b")], blockquote_depth=2),
                Paragraph(runs=[Run("c")], blockquote_depth=1),
            ]
        )
        assert markdown_text == "> a\n>\n> > b\n>\n> c\n"
        assert self._quotes(markdown_text) == 2  # the outer quote and the nested one

    def test_quoted_list_then_quoted_paragraph(self):
        markdown_text = ast_to_markdown(
            [
                BulletItem(runs=[Run("x")], blockquote_depth=1),
                Paragraph(runs=[Run("after")], blockquote_depth=1),
            ]
        )
        assert markdown_text == "> - x\n>\n> after\n"
        assert self._quotes(markdown_text) == 1

    def test_unquoted_neighbour_still_gets_a_blank_line(self):
        markdown_text = ast_to_markdown(
            [Paragraph(runs=[Run("a")], blockquote_depth=1), Paragraph(runs=[Run("b")])]
        )
        assert markdown_text == "> a\n\nb\n"


def _quote_bar_wrapper(indent, inner=None, *, borders=None):
    """A quoted table as emitter.py writes it (#1122): a 1x1 wrapper whose cell has only
    a left border and holds the table between two empty paragraphs, the first recording
    the quote's indent."""
    zero = {"width": {}}
    style = borders or {
        "borderLeft": {"width": {"magnitude": 3}},
        "borderTop": zero,
        "borderRight": zero,
        "borderBottom": zero,
    }
    content = [
        _para("\n", para_style=_indents(indent)),
        inner or _one_cell_table("k"),
        _para("\n"),
    ]
    cell = {"tableCellStyle": style, "content": content}
    return {"table": {"tableRows": [{"tableCells": [cell]}]}}


class TestQuotedTableReadBack:
    """#1122: a quoted table is written inside a 1x1 wrapper table whose left border is
    the quote bar. Reading it back unwraps it into the quoted table it holds."""

    def _nodes(self, content):
        return document_to_ast({"body": {"content": content}, "lists": {}})

    def test_wrapper_reads_as_a_quoted_table(self):
        (table,) = self._nodes([_quote_bar_wrapper(36)])
        assert isinstance(table, Table)
        assert (table.blockquote_depth, table.list_depth) == (1, None)
        assert [[c.children for c in r.cells] for r in table.rows] == [[[Run("k")]]]

    def test_quoted_table_exports_its_inner_tables_alignment(self):
        cell = {
            "tableCellStyle": {},
            "content": [_para("k\n", para_style={"alignment": "CENTER"})],
        }
        inner = {"table": {"tableRows": [{"tableCells": [cell]}]}}
        nodes = self._nodes([_quote_bar_wrapper(36, inner)])
        assert ast_to_markdown(nodes) == "> | k |\n> | :-: |\n"

    def test_wrapper_depth_comes_from_the_recorded_indent(self):
        (table,) = self._nodes([_quote_bar_wrapper(72)])
        assert table.blockquote_depth == 2

    def test_newline_before_the_wrapper_is_dropped(self):
        nodes = self._nodes(
            [
                _para("Quote line\n", para_style=_indents(36, quoted=True)),
                _para("\n"),
                _quote_bar_wrapper(36),
            ]
        )
        assert [type(n) for n in nodes] == [Paragraph, Table]

    def test_newline_before_an_ordinary_table_is_kept(self):
        nodes = self._nodes([_para("a\n"), _para("\n"), _one_cell_table()])
        assert [type(n) for n in nodes] == [Paragraph, Paragraph, Table]

    def test_one_cell_table_with_every_border_stays_a_nested_table(self):
        width = {"width": {"magnitude": 1}}
        sides = ("borderLeft", "borderTop", "borderRight", "borderBottom")
        (table,) = self._nodes([_quote_bar_wrapper(36, borders=dict.fromkeys(sides, width))])
        assert table.blockquote_depth == 0
        assert any(isinstance(child, Table) for child in table.rows[0].cells[0].children)

    def test_wrapper_without_a_recorded_indent_stays_a_nested_table(self):
        (table,) = self._nodes([_quote_bar_wrapper(0)])
        assert table.blockquote_depth == 0

    def test_wrapper_with_text_in_its_cell_stays_a_nested_table(self):
        wrapper = _quote_bar_wrapper(36)
        wrapper["table"]["tableRows"][0]["tableCells"][0]["content"][2] = _para("text\n")
        (table,) = self._nodes([wrapper])
        assert table.blockquote_depth == 0

    def test_wrapper_in_a_list_item_reads_inside_the_item(self):
        # A quote inside an item, holding a table: the item's text at 36pt, plus a quote.
        nodes = self._nodes(
            [
                _item("a"),
                _para("Quote in item\n", para_style=_indents(72, quoted=True)),
                _para("\n"),
                _quote_bar_wrapper(72),
                _item("b"),
            ]
        )
        table = next(n for n in nodes if isinstance(n, Table))
        assert (table.list_depth, table.blockquote_depth) == (0, 1)

    def test_newline_before_a_wrapper_is_dropped_even_once_placed_in_an_item(self):
        # PR #1359 QA round 1: a list whose text indent isn't a whole number of quote
        # steps (40pt, edited in the UI) places the table by its item, which settled
        # the waiting newline into the item too; it then stayed and ended the quote.
        lists = {
            "l1": {
                "listProperties": {
                    "nestingLevels": [
                        {"indentStart": {"magnitude": 40}, "indentFirstLine": {"magnitude": 22}}
                    ]
                }
            }
        }
        item = _item("a")
        item["paragraph"]["paragraphStyle"] = _indents(40, first_line=22)
        nodes = document_to_ast(
            {
                "body": {
                    "content": [
                        item,
                        _para("Quote in item\n", para_style=_indents(76, quoted=True)),
                        _para("\n"),
                        _quote_bar_wrapper(76),
                        _item("b"),
                    ]
                },
                "lists": lists,
            }
        )
        assert [type(n) for n in nodes] == [BulletItem, Paragraph, Table, BulletItem]
        table = nodes[2]
        assert (table.list_depth, table.blockquote_depth) == (0, 1)
        md = ast_to_markdown(nodes)
        assert "  > Quote in item\n  >\n  > | k |" in md

    def test_quoted_newline_between_two_wrappers_is_dropped(self):
        # Between two wrappers in one quote, the newline carries the quote's bar.
        nodes = self._nodes(
            [
                _para("\n"),
                _quote_bar_wrapper(36),
                _para("\n", para_style=_indents(36, quoted=True)),
                _quote_bar_wrapper(36),
            ]
        )
        assert [type(n) for n in nodes] == [Table, Table]
        assert ast_to_markdown(nodes).count("\n>\n") == 1

    def test_unquoted_gap_between_two_wrappers_keeps_two_quotes(self):
        nodes = self._nodes(
            [_para("\n"), _quote_bar_wrapper(36), _para("\n"), _quote_bar_wrapper(36)]
        )
        assert [type(n) for n in nodes] == [Table, Paragraph, Table]
        md = ast_to_markdown(nodes)
        assert [t.type for t in _COMMONMARK.parse(md)].count("blockquote_open") == 2

    def test_round_trip_keeps_one_quote(self):
        md = ast_to_markdown(
            self._nodes(
                [
                    _para("Quote line\n", para_style=_indents(36, quoted=True)),
                    _para("\n"),
                    _quote_bar_wrapper(36),
                ]
            )
        )
        assert md == "> Quote line\n>\n> | k |\n> | --- |\n"
        html = _flat_html(md)
        assert html.startswith("<blockquote><p>Quoteline</p><table>")
        assert html.endswith("</table></blockquote>")


class TestQuotedTableMarkdown:
    """#1122: a quoted table writes its quote markers, at the margin and in an item, and
    two quoted blocks in one item share one quote."""

    def _table(self, **kwargs):
        return Table(rows=[Row(cells=[Cell(children=[Run("k")])])], **kwargs)

    def test_quoted_table_at_the_margin(self):
        md = ast_to_markdown([self._table(blockquote_depth=2)])
        assert md == "> > | k |\n> > | --- |\n"

    def test_quoted_table_inside_an_item(self):
        md = ast_to_markdown(
            [BulletItem(runs=[Run("a")]), self._table(blockquote_depth=1, list_depth=0)]
        )
        assert md == "- a\n\n  > | k |\n  > | --- |\n"
        html = _flat_html(md)
        assert html.startswith("<ul><li><p>a</p><blockquote><table>")
        assert html.endswith("</table></blockquote></li></ul>")

    def test_quoted_paragraph_and_table_in_an_item_stay_one_quote(self):
        md = ast_to_markdown(
            [
                BulletItem(runs=[Run("item")]),
                Paragraph(runs=[Run("a")], blockquote_depth=1, list_depth=0),
                self._table(blockquote_depth=1, list_depth=0),
            ]
        )
        assert md == "- item\n\n  > a\n  >\n  > | k |\n  > | --- |\n"
        assert _flat_html(md).count("<blockquote>") == 1

    def test_two_quoted_paragraphs_in_a_quoted_item_stay_one_quote(self):
        md = ast_to_markdown(
            [
                BulletItem(runs=[Run("item")], blockquote_depth=1),
                Paragraph(runs=[Run("a")], blockquote_depth=2, list_depth=0),
                Paragraph(runs=[Run("b")], blockquote_depth=2, list_depth=0),
            ]
        )
        assert md == "> - item\n>\n>   > a\n>   >\n>   > b\n"
        assert _flat_html(md) == (
            "<blockquote><ul><li><p>item</p><blockquote><p>a</p><p>b</p>"
            "</blockquote></li></ul></blockquote>"
        )

    def test_blocks_in_different_items_dont_share_a_quote(self):
        md = ast_to_markdown(
            [
                BulletItem(runs=[Run("x")]),
                Paragraph(runs=[Run("a")], blockquote_depth=1, list_depth=0),
                BulletItem(runs=[Run("y")]),
                Paragraph(runs=[Run("b")], blockquote_depth=1, list_depth=0),
            ]
        )
        assert _flat_html(md).count("<blockquote>") == 2


def _single_tilde_parsers(on):
    # _md_to_html's parsers with GFM single-tilde strikethrough set as given.
    # markdown-it reads the option at parse time, so each parser is built the
    # usual way and then has it set or cleared (#1462, ahead of #1436).
    parsers = {}
    for flag in (True, False):
        parser = md_to_html._build_markdown_parser(flag)
        parser.options["strikethrough_single_tilde"] = on
        parsers[flag] = parser
    return parsers


@pytest.fixture(params=[False, True], ids=["double-tilde", "single-tilde"])
def single_tilde(request, monkeypatch):
    monkeypatch.setattr(md_to_html, "_MARKDOWN_PARSERS", _single_tilde_parsers(request.param))
    return request.param


def _reimported_runs(markdown_text):
    (node,) = html_to_ast(md_to_html._md_to_html(markdown_text))
    if isinstance(node, Table):
        return [(r.text, r.strikethrough) for r in node.rows[0].cells[0].children]
    return [(r.text, r.strikethrough) for r in node.runs]


def _struck_text(runs):
    # The reimported runs with adjacent runs of the same kind (struck or not)
    # joined, so a split html_to_ast makes at a tag boundary doesn't count.
    merged = []
    for text, struck in runs:
        if merged and merged[-1][1] == struck:
            merged[-1] = (merged[-1][0] + text, struck)
        else:
            merged.append((text, struck))
    return merged


_RED = RGBColor(1.0, 0.0, 0.0)


class TestAdjacentStruckRunsRoundTrip:
    """#1462: two struck runs side by side (split by another style, e.g. a
    color) exported as "~~a~~~~b~~". Under GFM single-tilde strikethrough a run
    of three or more tildes is literal, so that came back as one struck run
    reading "a~~~~b". Each case round-trips through _md_to_html with the
    option off and on."""

    def test_two_struck_runs_share_one_strike(self, single_tilde):
        runs = [Run("a", strikethrough=True), Run("b", strikethrough=True, foreground_color=_RED)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "~~ab~~\n"
        assert _reimported_runs(rendered) == [("ab", True)]

    def test_three_struck_runs_with_text_around(self, single_tilde):
        runs = [
            Run("x "),
            Run("a", strikethrough=True),
            Run("b", strikethrough=True, foreground_color=_RED),
            Run("c", strikethrough=True),
            Run(" y"),
        ]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "x ~~abc~~ y\n"
        assert _reimported_runs(rendered) == [("x ", None), ("abc", True), (" y", None)]

    def test_literal_tildes_at_the_boundary_stay_literal(self, single_tilde):
        runs = [Run("a~", strikethrough=True), Run("~b", strikethrough=True, foreground_color=_RED)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "~~a\\~\\~b~~\n"
        assert _reimported_runs(rendered) == [("a~~b", True)]

    def test_escaped_backslash_before_the_delimiter(self, single_tilde):
        runs = [Run("a\\", strikethrough=True), Run("b", strikethrough=True, foreground_color=_RED)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "~~a\\\\b~~\n"
        assert _reimported_runs(rendered) == [("a\\b", True)]

    def test_boundary_syntax_is_checked_after_the_join(self, single_tilde):
        # "<" ends the first run's text and "b>" starts the second's: joined
        # under one strike, they must not make a raw <b> tag.
        runs = [Run("a <", strikethrough=True), Run("b> c", strikethrough=True)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert _reimported_runs(rendered) == [("a <b> c", True)]

    @pytest.mark.parametrize(
        "texts",
        [("AT&", "amp", ";T"), ("x &", "#38", ";"), ("a <", "b", "> c")],
    )
    def test_syntax_split_across_three_struck_runs_stays_literal(self, single_tilde, texts):
        # PR #1476 QA round 1: an entity or tag split over three runs of
        # alternating color. Merged before escaping, it's escaped as a whole.
        runs = [
            Run(t, strikethrough=True, foreground_color=_RED if i % 2 else None)
            for i, t in enumerate(texts)
        ]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert _reimported_runs(rendered) == [("".join(texts), True)]

    @pytest.mark.parametrize(
        ("style", "expected"),
        [
            ({"bold": True}, "**~~ab~~**"),
            ({"italic": True}, "*~~ab~~*"),
            ({"bold": True, "italic": True}, "***~~ab~~***"),
            ({"link_url": "https://e.example"}, "[~~ab~~](https://e.example)"),
        ],
    )
    def test_styled_struck_runs_differing_only_in_color(self, single_tilde, style, expected):
        # PR #1476 QA round 1: "**~~a~~****~~b~~**" re-imported with literal
        # asterisks between a and b.
        runs = [
            Run("a", strikethrough=True, **style),
            Run("b", strikethrough=True, foreground_color=_RED, **style),
        ]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == expected + "\n"
        assert _reimported_runs(rendered) == [("ab", True)]

    def test_struck_runs_with_different_markers_stay_apart(self, single_tilde):
        runs = [
            Run("a", strikethrough=True, bold=True),
            Run("b", strikethrough=True),
            Run("c", strikethrough=True, link_url="https://e.example"),
            Run("d", strikethrough=True),
        ]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "**~~a~~**~~b~~[~~c~~](https://e.example)~~d~~\n"
        assert _struck_text(_reimported_runs(rendered)) == [("abcd", True)]

    def test_whitespace_between_struck_runs_is_struck_too(self, single_tilde):
        # Both runs are struck, so the space between them is as well.
        runs = [Run("a ", strikethrough=True), Run("b", strikethrough=True, foreground_color=_RED)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "~~a b~~\n"
        assert _reimported_runs(rendered) == [("a b", True)]

    @pytest.mark.parametrize("texts", [("a\n", "b"), ("a", "\nb"), ("a \n ", "b")])
    def test_runs_meeting_at_a_line_break_stay_apart(self, texts):
        # The break stays outside the link, as an edge break always renders.
        url = "https://e.example"
        runs = [Run(texts[0], link_url=url), Run(texts[1], link_url=url, foreground_color=_RED)]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered.count(f"]({url})") == 2
        assert all("<br>" not in label for label in re.findall(r"\[([^\]]*)\]", rendered))

    def test_many_alternating_runs_render_in_linear_time(self):
        # PR #1476 QA round 1: joining on the rendered string copied the
        # output once per run.
        runs = [
            Run("ab", strikethrough=True, foreground_color=_RED if i % 2 else None)
            for i in range(50_000)
        ]
        rendered = ast_to_markdown([Paragraph(runs=runs)])
        assert rendered == "~~" + "ab" * 50_000 + "~~\n"

    def test_table_cell(self, single_tilde):
        cell = Cell(
            children=[
                Run("a", strikethrough=True),
                Run("b", strikethrough=True, foreground_color=_RED),
            ]
        )
        table = Table(rows=[Row(cells=[cell]), Row(cells=[Cell(children=[Run("c")])])])
        rendered = ast_to_markdown([table])
        assert rendered.startswith("| ~~ab~~ |")
        assert _reimported_runs(rendered) == [("ab", True)]


class TestNestedStrikeImport:
    """#1462 (from #1436's review): how a strike inside a strike imports.
    Decided: as GitHub renders it. With single-tilde strikethrough on, the
    inner delimiters pair too, and nested <s> is one strike in a Doc, so all
    the text is struck and no tilde is left. With it off, a lone "~" is text."""

    @pytest.mark.parametrize("source", ["~~a ~b~ c~~", "~a ~~b~~ c~"])
    def test_nested_strike(self, single_tilde, source):
        runs = _struck_text(_reimported_runs(source))
        if single_tilde:
            assert runs == [("a b c", True)]
        elif source.startswith("~~"):
            assert runs == [("a ~b~ c", True)]
        else:
            assert runs == [("~a ", None), ("b", True), (" c~", None)]


def _bullet(text, depth=0, ordered=False, number=None, **kwargs):
    if ordered and number is None:
        number = 1
    return BulletItem(runs=[Run(text=text)], depth=depth, ordered=ordered, number=number, **kwargs)


def _tight_html(markdown_text: str) -> str:
    return "".join(_COMMONMARK.render(markdown_text).split())


class TestNestedListIndentsToParentContentColumn:
    """#1128: a nested item was indented two spaces per depth whatever its
    parent's marker, so a child of "1. " (content column 3) read as more of
    the parent's list in CommonMark. Each item now starts at its parent's
    content column. Checked against plain CommonMark, not a round trip through
    our importer, whose pre-pass (md_to_html rule D1) repairs an under-indented
    marker, so a round trip passes with or without the fix."""

    def test_numbered_under_numbered(self):
        nodes = [_bullet("Top", ordered=True), _bullet("Nested", 1, ordered=True)]
        nodes.append(_bullet("Next", ordered=True, number=2))
        md = ast_to_markdown(nodes)
        assert md == "1. Top\n   1. Nested\n2. Next\n"
        assert "<li>Top<ol><li>Nested</li></ol></li><li>Next</li>" in _tight_html(md)

    def test_bullet_bullet_numbered(self):
        nodes = [_bullet("a"), _bullet("b", 1), _bullet("c", 2, ordered=True)]
        md = ast_to_markdown(nodes)
        assert md == "- a\n  - b\n    1. c\n"
        assert "<li>a<ul><li>b<ol><li>c</li></ol></li></ul></li>" in _tight_html(md)

    def test_numbered_bullet(self):
        md = ast_to_markdown([_bullet("a", ordered=True), _bullet("b", 1)])
        assert md == "1. a\n   - b\n"
        assert "<li>a<ul><li>b</li></ul></li>" in _tight_html(md)

    def test_numbered_numbered_bullet(self):
        nodes = [_bullet("a", ordered=True), _bullet("b", 1, ordered=True), _bullet("c", 2)]
        md = ast_to_markdown(nodes)
        assert md == "1. a\n   1. b\n      - c\n"
        assert "<li>a<ol><li>b<ul><li>c</li></ul></li></ol></li>" in _tight_html(md)

    @pytest.mark.parametrize("number", [10, 99, 100, 1000])
    def test_wide_numbered_parent(self, number):
        """The child clears the parent's real marker, "10. " or "100. ", where a
        fixed 4-space indent would land short from 100 on (#1128's comment)."""
        nodes = [
            _bullet("p", ordered=True, number=number),
            _bullet("c", 1, ordered=True),
            _bullet("d", 2),
        ]
        md = ast_to_markdown(nodes)
        column = len(f"{number}. ")
        assert md == f"{number}. p\n{' ' * column}1. c\n{' ' * (column + 3)}- d\n"
        assert "<li>p<ol><li>c<ul><li>d</li></ul></li></ol></li>" in _tight_html(md)

    def test_children_of_different_width_parents(self):
        nodes = [
            _bullet("nine", ordered=True, number=9),
            _bullet("n1", 1),
            _bullet("ten", ordered=True, number=10),
            _bullet("t1", 1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "9. nine\n   - n1\n10. ten\n    - t1\n"
        html = _tight_html(md)
        assert "<li>nine<ul><li>n1</li></ul></li><li>ten<ul><li>t1</li></ul></li>" in html

    def test_quoted_numbered_outline(self):
        nodes = [
            _bullet("a", ordered=True, blockquote_depth=1),
            _bullet("b", 1, ordered=True, blockquote_depth=1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "> 1. a\n>    1. b\n"
        assert "<blockquote><ol><li>a<ol><li>b</li></ol></li></ol></blockquote>" in _tight_html(md)

    def test_block_under_a_numbered_child_indents_to_its_column(self):
        nodes = [
            _bullet("a", ordered=True),
            _bullet("b", 1, ordered=True),
            Paragraph(runs=[Run(text="more")], list_depth=1),
            _bullet("c", ordered=True, number=2),
        ]
        md = ast_to_markdown(nodes)
        assert md == "1. a\n   1. b\n\n      more\n\n2. c\n"
        html = _tight_html(md)
        assert "<li><p>a</p><ol><li><p>b</p><p>more</p></li></ol></li><li><p>c</p></li>" in html

    def test_item_with_no_exported_parent_is_a_list_item(self):
        """An orphan item has no column to nest under, and Markdown can't hold a
        list 4+ columns in at the margin: that's an indented code block, which
        develop wrote too (PR #1539 QA round 1)."""
        md = ast_to_markdown([Paragraph(runs=[Run(text="p")]), _bullet("x", 2)])
        assert md == "p\n\n- x\n"
        assert "<p>p</p><ul><li>x</li></ul>" in _tight_html(md)

    @pytest.mark.parametrize("depth", [2, 3, 5])
    def test_skipped_depths_nest_in_the_deepest_open_item(self, depth):
        """A skipped level has no marker of its own, so a step past the parent's
        column per level put the child 4+ columns past it, lazy text of the
        parent (PR #1539 QA round 1). It nests one level down instead."""
        md = ast_to_markdown([_bullet("a", ordered=True), _bullet("x", depth)])
        assert md == "1. a\n   - x\n"
        assert "<li>a<ul><li>x</li></ul></li>" in _tight_html(md)

    @pytest.mark.parametrize("parent_quote, child_quote", [(0, 1), (1, 0), (1, 2), (2, 1)])
    def test_child_in_another_quote_starts_at_the_margin(self, parent_quote, child_quote):
        """The child's quote markers go at the margin, outside any indent, so the
        parent's column put it 4+ columns past its quote's margin, an indented
        code block (PR #1539 QA round 1). It can't nest in the parent, so it
        starts a list of its own."""
        nodes = [
            _bullet("ten", ordered=True, number=10, blockquote_depth=parent_quote),
            _bullet("x", 1, blockquote_depth=child_quote),
        ]
        md = ast_to_markdown(nodes)
        assert f"{'> ' * child_quote}- x\n" in md
        html = _tight_html(md)
        assert "<pre>" not in html
        assert "<li>x</li>" in html

    def test_after_a_child_in_another_quote_the_lists_above_are_closed(self):
        """The quoted child ended the unquoted list in Markdown, so a later item
        or block at that list's depth starts at the margin, not at its column."""
        nodes = [
            _bullet("ten", ordered=True, number=10),
            _bullet("q", 1, blockquote_depth=1),
            _bullet("c", 2),
            Paragraph(runs=[Run(text="more")], list_depth=0),
        ]
        md = ast_to_markdown(nodes)
        assert md == "10. ten\n\n> - q\n\n- c\n\nmore\n"
        assert "<pre>" not in _tight_html(md)

    @pytest.mark.parametrize("quote", [0, 1])
    def test_block_naming_a_skipped_depth(self, quote):
        """A skipped depth sits at the column its item nests under, with that
        item's quote, so a block naming it isn't pushed 4+ columns in (PR #1539
        QA round 1)."""
        nodes = [
            _bullet("x", 2, blockquote_depth=quote),
            Paragraph(runs=[Run(text="more")], list_depth=1, blockquote_depth=quote),
        ]
        md = ast_to_markdown(nodes)
        prefix = "> " * quote
        assert md.endswith(f"{prefix}more\n")
        html = _tight_html(md)
        assert "<pre>" not in html
        assert "<p>more</p>" in html

    def test_block_naming_a_skipped_depth_under_an_item_is_inside_it(self):
        nodes = [
            _bullet("a", ordered=True),
            _bullet("x", 3),
            Paragraph(runs=[Run(text="more")], list_depth=1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "1. a\n   - x\n\n   more\n"
        assert "<li><p>a</p><ul><li>x</li></ul><p>more</p></li>" in _tight_html(md)


class TestTaskItemContentColumn:
    """A checkbox's "[ ] " is the item's text in CommonMark, so a task item's
    content column is 2, after "- ". Counting the box put a block inside the item
    at column 6, an indented code block (found while fixing #1128)."""

    @pytest.mark.parametrize("checked", [False, True])
    def test_block_inside_a_task_item(self, checked):
        nodes = [_bullet("a", checked=checked), Paragraph(runs=[Run(text="more")], list_depth=0)]
        md = ast_to_markdown(nodes)
        box = "[x]" if checked else "[ ]"
        assert md == f"- {box} a\n\n  more\n"
        html = _tight_html(md)
        assert "<pre>" not in html
        assert f"<li><p>{box.replace(' ', '')}a</p><p>more</p></li>" in html

    def test_child_of_a_task_item(self):
        nodes = [
            _bullet("a", checked=False),
            _bullet("b", 1, checked=True),
            _bullet("c", 2, ordered=True),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- [ ] a\n  - [x] b\n    1. c\n"
        assert "<li>[]a<ul><li>[x]b<ol><li>c</li></ol></li></ul></li>" in _tight_html(md)

    def test_ordered_task_item_keeps_its_number(self):
        """#1370: "- [ ]" lost the item's number and the list's type."""
        assert ast_to_markdown([_bullet("a", ordered=True, checked=False)]) == "1. [ ] a\n"

    def test_block_inside_an_ordered_task_item_is_at_the_number_s_column(self):
        nodes = [
            _bullet("a", ordered=True, number=10, checked=True),
            Paragraph(runs=[Run(text="more")], list_depth=0),
        ]
        md = ast_to_markdown(nodes)
        assert md == "10. [x] a\n\n    more\n"
        html = _tight_html(md)
        assert "<pre>" not in html
        assert '<olstart="10"><li><p>[x]a</p><p>more</p></li></ol>' in html


def _empty_bullet(depth=0, ordered=False, number=None, **kwargs):
    if ordered and number is None:
        number = 1
    return BulletItem(runs=[], depth=depth, ordered=ordered, number=number, **kwargs)


def _code_block(text, list_depth):
    return Paragraph(runs=[_code(text)], list_depth=list_depth)


def _in_item(text, list_depth=0, **kwargs):
    return Paragraph(runs=[Run(text=text)], list_depth=list_depth, **kwargs)


def _shape(nodes):
    """What a round trip has to keep: each node's type, text, item depth, the
    item it's inside, its quote depth, its checkbox and its heading level."""
    return [
        (
            type(n).__name__,
            "".join(getattr(r, "text", "") for r in getattr(n, "runs", None) or []),
            getattr(n, "depth", None),
            getattr(n, "list_depth", None),
            n.blockquote_depth,
            getattr(n, "checked", None),
            getattr(n, "heading_level", None),
        )
        for n in nodes
    ]


def _reimported(markdown_text):
    return html_to_ast(md_to_html._md_to_html(markdown_text))


class TestEmptyFirstSubItem:
    """#1323: an empty item opening a sublist sat right under its parent's text as
    a bare marker, and CommonMark lets only an item with content interrupt a
    paragraph. "- a\\n  - " read the "-" as a setext underline, turning the parent
    into a heading and dropping the item; "1. a\\n   1. " read as more of the
    parent's text. The item's text is now an HTML comment, which html_parser
    ignores. Every case is checked under plain CommonMark and as a round trip
    through our own import."""

    @pytest.mark.parametrize(
        "nodes, expected",
        [
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _bullet("c", 1)],
                "- a\n  - <!-- -->\n  - c\n",
                id="bullet",
            ),
            pytest.param(
                [
                    _bullet("a", ordered=True),
                    _empty_bullet(1, ordered=True),
                    _bullet("b", 1, ordered=True, number=2),
                ],
                "1. a\n   1. <!-- -->\n   2. b\n",
                id="ordered",
            ),
            pytest.param(
                [_bullet("a", ordered=True, number=10), _empty_bullet(1, ordered=True)],
                "10. a\n    1. <!-- -->\n",
                id="under-a-wide-number",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _bullet("b")],
                "- a\n  - <!-- -->\n- b\n",
                id="only-child",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _bullet("g", 2), _bullet("b")],
                "- a\n  - <!-- -->\n\n    - g\n- b\n",
                id="with-a-child-of-its-own",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _empty_bullet(2), _bullet("c", 2)],
                "- a\n  - <!-- -->\n\n    - <!-- -->\n    - c\n",
                id="empty-under-empty",
            ),
            pytest.param(
                [
                    _bullet("a", blockquote_depth=1),
                    _empty_bullet(1, blockquote_depth=1),
                    _bullet("c", 1, blockquote_depth=1),
                ],
                "> - a\n>   - <!-- -->\n>   - c\n",
                id="quoted",
            ),
            pytest.param(
                [_bullet("a", checked=False), _empty_bullet(1), _bullet("c", 1)],
                "- [ ] a\n  - <!-- -->\n  - c\n",
                id="under-a-task-item",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _code_block("x", 1), _bullet("b")],
                "- a\n  - <!-- -->\n\n    ```\n    x\n    ```\n\n- b\n",
                id="holding-a-code-block",
            ),
            pytest.param(
                [
                    _bullet("a"),
                    _empty_bullet(1),
                    Paragraph(runs=[Run(text="q")], list_depth=1, blockquote_depth=1),
                    _bullet("b"),
                ],
                "- a\n  - <!-- -->\n\n    > q\n\n- b\n",
                id="holding-a-quote",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), Paragraph(runs=[], rule=True, list_depth=1)],
                "- a\n  - <!-- -->\n\n    ---\n",
                id="holding-a-rule",
            ),
        ],
    )
    def test_reads_back_as_an_empty_item(self, nodes, expected):
        md = ast_to_markdown(nodes)
        assert md == expected
        html = _tight_html(md)
        assert "<h2>" not in html
        assert html.count("<li>") == sum(isinstance(n, BulletItem) for n in nodes)
        assert _shape(_reimported(md)) == _shape(nodes)

    def test_whitespace_only_text_counts_as_empty(self):
        nodes = [_bullet("a"), BulletItem(runs=[Run(text="  ")], depth=1), _bullet("c", 1)]
        md = ast_to_markdown(nodes)
        assert md == "- a\n  - <!-- -->\n  - c\n"
        assert "<h2>" not in _tight_html(md)

    @pytest.mark.parametrize(
        "nodes, expected",
        [
            pytest.param(
                [_bullet("a"), _empty_bullet(), _bullet("c")], "- a\n- \n- c\n", id="sibling"
            ),
            pytest.param([_empty_bullet()], "- \n", id="alone"),
        ],
    )
    def test_an_empty_item_that_interrupts_nothing_stays_bare(self, nodes, expected):
        """A sibling item doesn't interrupt the paragraph before it, so it needs no
        comment."""
        md = ast_to_markdown(nodes)
        assert md == expected
        assert _shape(_reimported(md)) == _shape(nodes)


class TestEmptyItemHoldingText:
    """#1658: an empty item whose first block is a paragraph or heading read back as
    an item with that block's text, since "- " over "  p" is "- p" in CommonMark. The
    item's text is now an empty HTML paragraph, which html_parser takes as the item's
    text, so the block after it is a block inside the item."""

    @pytest.mark.parametrize(
        "nodes, expected",
        [
            pytest.param(
                [_empty_bullet(), _in_item("p"), _bullet("b")],
                "- <p></p>\n\n  p\n\n- b\n",
                id="paragraph",
            ),
            pytest.param(
                [_empty_bullet(), Heading(level=2, runs=[Run(text="h")], list_depth=0)],
                "- <p></p>\n\n  ## h\n",
                id="heading",
            ),
            pytest.param(
                [_empty_bullet(), _in_item("p"), _in_item("q"), _bullet("c", 1)],
                "- <p></p>\n\n  p\n\n  q\n\n  - c\n",
                id="two-paragraphs-and-a-sublist",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(), _in_item("p")],
                "- a\n- <p></p>\n\n  p\n",
                id="after-a-sibling",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1), _in_item("p", 1), _bullet("b")],
                "- a\n  - <p></p>\n\n    p\n\n- b\n",
                id="first-sub-item",
            ),
            pytest.param(
                [
                    _bullet("a", ordered=True),
                    _empty_bullet(1, ordered=True),
                    _in_item("p", 1),
                    _bullet("b", 1, ordered=True, number=2),
                ],
                "1. a\n   1. <p></p>\n\n      p\n\n   2. b\n",
                id="ordered-first-sub-item",
            ),
            pytest.param(
                [_bullet("a"), _empty_bullet(1, ordered=True, number=3), _in_item("p", 1)],
                "- a\n  <!-- -->\n  3. <p></p>\n\n     p\n",
                id="sublist-starting-past-1",
            ),
            pytest.param(
                [_empty_bullet(blockquote_depth=1), _in_item("p", blockquote_depth=1)],
                "> - <p></p>\n>\n>   p\n",
                id="quoted",
            ),
        ],
    )
    def test_reads_back_as_an_empty_item_holding_the_block(self, nodes, expected):
        md = ast_to_markdown(nodes)
        assert md == expected
        assert _shape(_reimported(md)) == _shape(nodes)

    @pytest.mark.parametrize(
        "block",
        [
            pytest.param(_in_item("p"), id="paragraph"),
            pytest.param(_code_block("x", 0), id="code"),
            pytest.param(_bullet("c", 1), id="sub-item"),
            pytest.param(
                Table(rows=[Row(cells=[Cell(children=[Run(text="c")])])], list_depth=0), id="table"
            ),
        ],
    )
    def test_an_empty_paragraph_first_keeps_what_follows_in_the_item(self, block):
        """The empty paragraph's blank line ended the item, so what followed it fell
        out of the list. Docs puts one before a table in an item. The paragraph
        itself isn't exported, as anywhere else."""
        empty = Paragraph(runs=[], list_depth=0)
        md = ast_to_markdown([_empty_bullet(), empty, block, _bullet("b")])
        assert md.startswith("- <p></p>\n\n\n\n  ")
        out = _reimported(md)
        assert [type(n) for n in out] == [BulletItem, type(block), BulletItem]
        assert out[1].list_depth == 0 if not isinstance(block, BulletItem) else out[1].depth == 1

    def test_an_image_first_stays_a_block(self):
        image = Image(src="https://example.com/x.png", alt="z")
        md = ast_to_markdown([_empty_bullet(), Paragraph(runs=[image], list_depth=0)])
        assert md == "- <p></p>\n\n  ![z](https://example.com/x.png)\n"
        item, block = _reimported(md)
        assert item.runs == []
        assert (type(block), block.list_depth) == (Paragraph, 0)

    def test_an_image_opening_a_code_paragraph_stays_a_block(self):
        """The image is written before the fence, so it would be the item's text."""
        image = Image(src="https://example.com/x.png", alt="z")
        md = ast_to_markdown([_empty_bullet(), Paragraph(runs=[image, _code("x")], list_depth=0)])
        assert md.startswith("- <p></p>\n\n  ![z]")

    @pytest.mark.parametrize(
        "nodes, expected",
        [
            pytest.param(
                [_empty_bullet(), _code_block("x", 0)], "- \n  ```\n  x\n  ```\n", id="code"
            ),
            pytest.param(
                [_empty_bullet(), _in_item("q", blockquote_depth=1)], "- \n  > q\n", id="quote"
            ),
            pytest.param(
                [_empty_bullet(), Paragraph(runs=[], rule=True, list_depth=0)],
                "- \n  ---\n",
                id="rule",
            ),
            pytest.param([_empty_bullet(), _bullet("c", 1)], "- \n  - c\n", id="sub-item"),
            pytest.param(
                [_empty_bullet(checked=False), _in_item("p")],
                "- [ ] <!-- -->\n\n  p\n",
                id="task-item",
            ),
            pytest.param(
                [_empty_bullet(heading_level=2), _in_item("p")], "- ##\n\n  p\n", id="heading-item"
            ),
            pytest.param([_bullet("a"), _in_item("p")], "- a\n\n  p\n", id="item-with-text"),
        ],
    )
    def test_shapes_that_already_round_tripped_are_written_as_before(self, nodes, expected):
        md = ast_to_markdown(nodes)
        assert md == expected
        assert _shape(_reimported(md)) == _shape(nodes)

    @pytest.mark.parametrize("spaces", ["  ", "\t"])
    @pytest.mark.parametrize(
        "block",
        [
            pytest.param(_code_block("x", 0), id="code"),
            pytest.param(_in_item("q", blockquote_depth=1), id="quote"),
            pytest.param(Paragraph(runs=[], rule=True, list_depth=0), id="rule"),
            pytest.param(
                Table(rows=[Row(cells=[Cell(children=[Run(text="c")])])], list_depth=0), id="table"
            ),
            pytest.param(_in_item("p"), id="paragraph"),
        ],
    )
    def test_an_item_of_only_spaces_is_written_as_an_empty_one(self, block, spaces):
        """Its separator was a blank line, which ended the item, so the block fell out
        of the list (PR #1841 QA round 1)."""
        blank = BulletItem(runs=[Run(text=spaces)], depth=0)
        md = ast_to_markdown([blank, block, _bullet("b")])
        assert md == ast_to_markdown([_empty_bullet(), block, _bullet("b")])
        out = _reimported(md)
        assert [type(n) for n in out] == [BulletItem, type(block), BulletItem]
        assert out[1].list_depth == 0

    def test_a_paragraph_outside_the_item_leaves_it_bare(self):
        assert ast_to_markdown([_empty_bullet(), Paragraph(runs=[Run(text="p")])]) == "- \n\np\n"

    def test_literal_markup_as_an_items_text_is_not_the_stand_in(self):
        nodes = [_bullet("<p></p>"), _in_item("p")]
        assert _shape(_reimported(ast_to_markdown(nodes))) == _shape(nodes)


class TestEmptyTaskItem:
    """GFM reads "[ ]" as a checkbox only with text after it, so an empty task item
    exported as "- [ ] " came back as a plain item with the text "[ ]" (PR #1656 QA
    round 1). It gets the same comment as an empty first sub-item."""

    @pytest.mark.parametrize("checked", [False, True])
    @pytest.mark.parametrize(
        "make_nodes, expected",
        [
            pytest.param(lambda c: [_empty_bullet(checked=c)], "- {box} <!-- -->\n", id="alone"),
            pytest.param(
                lambda c: [_bullet("a"), _empty_bullet(checked=c), _bullet("b")],
                "- a\n- {box} <!-- -->\n- b\n",
                id="sibling",
            ),
            pytest.param(
                lambda c: [_bullet("a"), _empty_bullet(1, checked=c), _bullet("c", 1)],
                "- a\n  - {box} <!-- -->\n  - c\n",
                id="first-sub-item",
            ),
            pytest.param(
                lambda c: [_empty_bullet(checked=c), _code_block("x", 0)],
                "- {box} <!-- -->\n\n  ```\n  x\n  ```\n",
                id="holding-a-code-block",
            ),
            # A tight item lost the box: html_parser trims the line break before
            # the nested list together with the space after "[ ]" (QA round 2).
            pytest.param(
                lambda c: [_empty_bullet(checked=c), _bullet("x", 1), _bullet("b", checked=c)],
                "- {box} <!-- -->\n\n  - x\n- {box} b\n",
                id="with-a-sub-item",
            ),
            pytest.param(
                lambda c: [
                    _bullet("a"),
                    _empty_bullet(1, checked=c),
                    _bullet("x", 2),
                    _bullet("c", 1),
                ],
                "- a\n  - {box} <!-- -->\n\n    - x\n  - c\n",
                id="first-sub-item-with-a-sub-item",
            ),
            pytest.param(
                lambda c: [
                    _empty_bullet(checked=c, blockquote_depth=1),
                    _bullet("x", 1, blockquote_depth=1),
                ],
                "> - {box} <!-- -->\n>\n>   - x\n",
                id="quoted-with-a-sub-item",
            ),
        ],
    )
    def test_keeps_its_checkbox(self, make_nodes, expected, checked):
        nodes = make_nodes(checked)
        md = ast_to_markdown(nodes)
        assert md == expected.format(box="[x]" if checked else "[ ]")
        assert _shape(_reimported(md)) == _shape(nodes)


class TestEmptyItemHoldingOnlyABlock:
    """#1324: an empty item whose only content is a block exported a blank line
    after its marker, and CommonMark ends an item that starts blank at that line,
    so the block fell out of the list and the next item restarted it. PR #1326's
    separator fix (a newline after an empty item, `_starts_empty_item`) covered
    this, with only a rule tested (`test_docs_rule.py`); these pin the shapes the
    issue reported."""

    @pytest.mark.parametrize(
        "block, expected",
        [
            pytest.param(
                _code_block("x", 0),
                "1. \n   ```\n   x\n   ```\n\n2. b\n",
                id="code-block",
            ),
            pytest.param(
                Paragraph(runs=[Run(text="q")], list_depth=0, blockquote_depth=1),
                "1. \n   > q\n\n2. b\n",
                id="quote",
            ),
        ],
    )
    def test_block_stays_in_the_empty_item(self, block, expected):
        nodes = [_empty_bullet(ordered=True), block, _bullet("b", ordered=True, number=2)]
        md = ast_to_markdown(nodes)
        assert md == expected
        tokens = [t.type for t in _COMMONMARK.parse(md)]
        assert tokens.count("ordered_list_open") == 1
        assert tokens.count("list_item_open") == 2
        assert _shape(_reimported(md)) == _shape(nodes)

    def test_table_stays_in_the_empty_item(self):
        table = Table(rows=[Row(cells=[Cell(children=[Run(text="c")])])], list_depth=0)
        nodes = [_empty_bullet(), table, _bullet("b")]
        md = ast_to_markdown(nodes)
        assert md == "- \n  | c |\n  | --- |\n\n- b\n"
        tokens = [t.type for t in _COMMONMARK.parse(md)]
        assert tokens.count("bullet_list_open") == 1
        assert tokens.count("table_open") == 1
        assert _shape(_reimported(md)) == _shape(nodes)


class TestNestedListParsesTheSameEverywhere:
    """#1314's done-when: an exported list with bullet and numbered children
    under numbered parents, one numbered 10 or higher, nests the same under plain
    CommonMark as under our own import. #1128 fixed the indent
    (`TestNestedListIndentsToParentContentColumn`); this compares the parsers."""

    def test_issue_examples(self):
        nodes = [
            _bullet("Top", ordered=True),
            _bullet("Nested", 1),
            _bullet("Sub", 1, ordered=True),
            _bullet("Next", ordered=True, number=2),
            _bullet("Ten", ordered=True, number=10),
            _bullet("Deep", 1, ordered=True),
            _bullet("Deeper", 2),
            _bullet("Eleven", ordered=True, number=11),
        ]
        md = ast_to_markdown(nodes)
        plain = "".join(MarkdownIt("commonmark").render(md).split())
        ours = "".join(md_to_html._md_to_html(md).split())
        assert plain == ours
        assert _shape(_reimported(md)) == _shape(nodes)


def _rendered_numbers(markdown_text):
    """The number CommonMark renders each ordered item with, in order, from the
    token stream: a list's `start` counting up, item by item."""
    numbers, counters = [], []
    for token in MarkdownIt("commonmark").parse(markdown_text):
        if token.type == "ordered_list_open":
            start = token.attrGet("start")
            counters.append(1 if start is None else int(start))
        elif token.type == "bullet_list_open":
            counters.append(None)
        elif token.type in ("ordered_list_close", "bullet_list_close"):
            counters.pop()
        elif token.type == "list_item_open" and counters[-1] is not None:
            numbers.append(counters[-1])
            counters[-1] += 1
    return numbers


class TestOrderedNumbersRenderAsWritten:
    """#1370: an exported ordered list renders with the numbers the Doc shows,
    under plain CommonMark and through our own import."""

    def test_sublist_starting_past_one_keeps_its_numbers(self):
        """The issue's first case: literal "c.", "d." under a parent exported "1.",
        "4.", which rendered 1, 2."""
        nodes = [
            _bullet("Parent"),
            _bullet("Child three", 1, ordered=True, number=3),
            _bullet("Child four", 1, ordered=True, number=4),
            _bullet("Next"),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- Parent\n  <!-- -->\n  3. Child three\n  4. Child four\n- Next\n"
        assert _rendered_numbers(md) == [3, 4]
        # Still tight: no item's text is wrapped in <p>.
        assert "<p>" not in _COMMONMARK.render(md)
        reimported = _reimported(md)
        assert _shape(reimported) == _shape(nodes)
        assert [n.number for n in reimported] == [None, 3, 4, None]

    @pytest.mark.parametrize("parent_ordered", [False, True])
    @pytest.mark.parametrize("quote", [0, 1, 2])
    def test_sublist_break_line_sits_in_the_parent_and_its_quote(self, parent_ordered, quote):
        nodes = [
            _bullet("p", ordered=parent_ordered, blockquote_depth=quote),
            _bullet("c", 1, ordered=True, number=7, blockquote_depth=quote),
        ]
        md = ast_to_markdown(nodes)
        assert _rendered_numbers(md) == ([1, 7] if parent_ordered else [7])
        assert _shape(_reimported(md)) == _shape(nodes)
        assert "".join(MarkdownIt("commonmark").render(md).split()) == "".join(
            md_to_html._md_to_html(md).split()
        )

    @pytest.mark.parametrize("number", [0, 2, 10])
    def test_any_start_past_one_gets_the_break_line(self, number):
        nodes = [_bullet("p"), _bullet("c", 1, ordered=True, number=number)]
        assert _rendered_numbers(ast_to_markdown(nodes)) == [number]

    def test_sublist_starting_at_one_needs_no_break_line(self):
        nodes = [_bullet("p"), _bullet("c", 1, ordered=True, number=1)]
        assert ast_to_markdown(nodes) == "- p\n  1. c\n"

    def test_empty_parent_needs_no_break_line(self):
        """An empty parent has no paragraph to interrupt, so the sublist after it
        can start past 1, under a bare marker or the empty-item comment."""
        nodes = [_empty_bullet(), _bullet("c", 1, ordered=True, number=3)]
        md = ast_to_markdown(nodes)
        assert md == "- \n  3. c\n"
        assert _rendered_numbers(md) == [3]
        assert _shape(_reimported(md)) == _shape(nodes)

        nodes = [
            _bullet("p"),
            _empty_bullet(1),
            _bullet("c", 2, ordered=True, number=3),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- p\n  - <!-- -->\n\n    3. c\n"
        assert _rendered_numbers(md) == [3]
        assert _shape(_reimported(md)) == _shape(nodes)

    @pytest.mark.parametrize("checked", [False, True])
    def test_ordered_task_items_keep_their_numbers(self, checked):
        """The issue's second case: "3. [x] Done" exported "- [x] Done"."""
        nodes = [
            _bullet("Done", ordered=True, number=3, checked=checked),
            _bullet("Next", ordered=True, number=4, checked=not checked),
        ]
        md = ast_to_markdown(nodes)
        box, other = ("[x]", "[ ]") if checked else ("[ ]", "[x]")
        assert md == f"3. {box} Done\n4. {other} Next\n"
        assert _rendered_numbers(md) == [3, 4]
        reimported = _reimported(md)
        assert _shape(reimported) == _shape(nodes)
        assert all(n.ordered for n in reimported)

    def test_adjacent_lists_stay_apart(self):
        """The issue's third case: "3. a" right above "7. b" rendered 3, 4."""
        nodes = [_bullet("a", ordered=True, number=3), _bullet("b", ordered=True, number=7)]
        md = ast_to_markdown(nodes)
        assert md == "3. a\n7) b\n"
        assert _rendered_numbers(md) == [3, 7]
        assert [n.number for n in _reimported(md)] == [3, 7]

    def test_delimiter_alternates_across_several_lists(self):
        """A reversed list: every item starts a list of its own."""
        nodes = [_bullet(t, ordered=True, number=n) for t, n in (("a", 3), ("b", 2), ("c", 1))]
        md = ast_to_markdown(nodes)
        assert md == "3. a\n2) b\n1. c\n"
        assert _rendered_numbers(md) == [3, 2, 1]

    def test_a_list_counting_up_keeps_one_delimiter(self):
        nodes = [_bullet(t, ordered=True, number=n) for t, n in (("a", 5), ("b", 6), ("c", 9))]
        md = ast_to_markdown(nodes)
        assert md == "5. a\n6. b\n9) c\n"
        assert _rendered_numbers(md) == [5, 6, 9]

    def test_adjacent_sublists_stay_apart(self):
        nodes = [
            _bullet("p"),
            _bullet("x", 1, ordered=True, number=1),
            _bullet("y", 1, ordered=True, number=5),
            _bullet("z", 1, ordered=True, number=6),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- p\n  1. x\n  5) y\n  6) z\n"
        assert _rendered_numbers(md) == [1, 5, 6]
        assert _shape(_reimported(md)) == _shape(nodes)

    def test_list_continues_across_a_sublist_and_a_block_in_its_item(self):
        """The open list at a depth outlives a deeper list and a block inside its
        item, so the item after them continues it with the same delimiter."""
        nodes = [
            _bullet("a", ordered=True, number=1),
            _bullet("a1", 1),
            Paragraph(runs=[Run(text="more")], list_depth=0),
            _bullet("b", ordered=True, number=2),
            _bullet("d", ordered=True, number=4),
        ]
        md = ast_to_markdown(nodes)
        assert "\n2. b\n4) d\n" in md
        assert _rendered_numbers(md) == [1, 2, 4]

    def test_list_after_a_margin_block_starts_fresh(self):
        """A block at the margin ends the Markdown list, so the next one needs no
        delimiter switch."""
        nodes = [
            _bullet("a", ordered=True, number=1),
            Paragraph(runs=[Run(text="between")]),
            _bullet("b", ordered=True, number=7),
        ]
        md = ast_to_markdown(nodes)
        assert md.endswith("\n\n7. b\n")
        assert _rendered_numbers(md) == [1, 7]

    def test_unknown_numbers_continue_the_open_list(self):
        nodes = [
            _bullet("a", ordered=True, number=4),
            BulletItem(runs=[Run(text="b")], ordered=True),
        ]
        md = ast_to_markdown(nodes)
        assert md == "4. a\n1. b\n"
        assert _rendered_numbers(md) == [4, 5]

    def test_quoted_list_after_an_unquoted_one_starts_fresh(self):
        nodes = [
            _bullet("a", ordered=True, number=1),
            _bullet("b", ordered=True, number=5, blockquote_depth=1),
        ]
        md = ast_to_markdown(nodes)
        assert md == "1. a\n\n> 5. b\n"
        assert _rendered_numbers(md) == [1, 5]

    @pytest.mark.parametrize("number", [-1, -20, 1_000_000_000, 1234567890])
    def test_number_no_marker_holds_is_a_paragraph(self, number):
        """The issue's comment: "-1. c" and "1234567890. x" aren't CommonMark
        markers, so as items they joined the item before them."""
        nodes = [_bullet("a", ordered=True, number=1), _bullet("c", ordered=True, number=number)]
        md = ast_to_markdown(nodes)
        assert md == f"1. a\n\n{number}. c\n"
        assert _rendered_numbers(md) == [1]
        assert _shape(_reimported(md))[-1] == (
            "Paragraph",
            f"{number}. c",
            None,
            None,
            0,
            None,
            None,
        )

    def test_largest_marker_number_is_still_an_item(self):
        md = ast_to_markdown([_bullet("x", ordered=True, number=999_999_999)])
        assert md == "999999999. x\n"
        assert _rendered_numbers(md) == [999_999_999]

    def test_nested_number_no_marker_holds_is_a_block_in_its_parent(self):
        """A reversed sublist under "1. p" that counts past zero: its negative
        item is a paragraph inside "p", and "2. q" still continues p's list."""
        nodes = [
            _bullet("p", ordered=True, number=1),
            _bullet("c", 1, ordered=True, number=0),
            _bullet("d", 1, ordered=True, number=-1, checked=True),
            _bullet("q", ordered=True, number=2),
        ]
        md = ast_to_markdown(nodes)
        assert md == "1. p\n   <!-- -->\n   0. c\n   <!-- -->\n   -1. \\[x\\] d\n2. q\n"
        assert _rendered_numbers(md) == [1, 0, 2]
        assert "<p>" not in _COMMONMARK.render(md)
        assert _shape(_reimported(md)) == [
            ("BulletItem", "p", 0, None, 0, None, None),
            ("BulletItem", "c", 1, None, 0, None, None),
            ("Paragraph", "-1. [x] d", None, 0, 0, None, None),
            ("BulletItem", "q", 0, None, 0, None, None),
        ]

    def test_item_paragraph_between_sublists_keeps_the_list_tight(self):
        """PR #1661 QA round 1: an item written as a paragraph after a list in its
        parent item follows it with a comment line, not a blank line, and the sublist
        after it starts past 1 under another one."""
        nodes = [
            _bullet("a"),
            _bullet("x", 1, ordered=True, number=3),
            _bullet("y", 1, ordered=True, number=-1),
            _bullet("z", 1, ordered=True, number=7),
            _bullet("b"),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- a\n  <!-- -->\n  3. x\n  <!-- -->\n  -1. y\n  <!-- -->\n  7. z\n- b\n"
        assert _rendered_numbers(md) == [3, 7]
        assert "<p>" not in _COMMONMARK.render(md)
        assert _shape(_reimported(md)) == [
            ("BulletItem", "a", 0, None, 0, None, None),
            ("BulletItem", "x", 1, None, 0, None, None),
            ("Paragraph", "-1. y", None, 0, 0, None, None),
            ("BulletItem", "z", 1, None, 0, None, None),
            ("BulletItem", "b", 0, None, 0, None, None),
        ]

    def test_item_paragraph_after_its_parent_s_text_takes_a_blank_line(self):
        """A tight item draws no break between its text and a paragraph after it, so
        "a" and "-1. y" would show as one line: the list goes loose there."""
        nodes = [_bullet("a"), _bullet("y", 1, ordered=True, number=-1), _bullet("b")]
        md = ast_to_markdown(nodes)
        assert md == "- a\n\n  -1. y\n- b\n"
        assert "<li><p>a</p><p>-1.y</p></li>" in _tight_html(md)

    def test_consecutive_item_paragraphs_take_a_blank_line(self):
        nodes = [
            _bullet("a"),
            _bullet("x", 1, ordered=True, number=1),
            _bullet("y", 1, ordered=True, number=-1),
            _bullet("w", 1, ordered=True, number=-2),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- a\n  1. x\n  <!-- -->\n  -1. y\n\n  -2. w\n"
        assert "<p>-1.y</p><p>-2.w</p>" in _tight_html(md)

    @pytest.mark.parametrize("number", [1, 4])
    def test_item_after_an_item_paragraph_needs_a_comment_unless_it_can_interrupt(self, number):
        nodes = [
            _bullet("a"),
            _bullet("x", 1, ordered=True, number=1),
            _bullet("y", 1, ordered=True, number=-1),
            _bullet("z", 1, ordered=True, number=number),
        ]
        md = ast_to_markdown(nodes)
        lead = "" if number == 1 else "  <!-- -->\n"
        assert md.endswith(f"  -1. y\n{lead}  {number}. z\n")
        assert _rendered_numbers(md) == [1, number]
        assert _shape(_reimported(md))[-1] == ("BulletItem", "z", 1, None, 0, None, None)

    def test_empty_item_after_an_item_paragraph_gets_a_comment(self):
        """A bare "- " can't interrupt a paragraph: it would read as a setext
        underline under "-1. y"."""
        nodes = [
            _bullet("a"),
            _bullet("x", 1, ordered=True, number=1),
            _bullet("y", 1, ordered=True, number=-1),
            _empty_bullet(1),
        ]
        md = ast_to_markdown(nodes)
        assert md.endswith("  -1. y\n  <!-- -->\n  - \n")
        assert "<h2>" not in _COMMONMARK.render(md)
        assert _shape(_reimported(md))[-1] == ("BulletItem", "", 1, None, 0, None, None)

    def test_children_of_an_item_paragraph_lose_a_level(self):
        """PR #1661 QA round 1, a documented loss: Markdown has no item to nest
        "5. y" under, and indenting it further makes an indented code block."""
        nodes = [
            _bullet("a"),
            _bullet("x0", 1),
            _bullet("x", 1, ordered=True, number=-3),
            _bullet("y", 2, ordered=True, number=5),
        ]
        md = ast_to_markdown(nodes)
        assert md == "- a\n  - x0\n  <!-- -->\n  -3. x\n  <!-- -->\n  5. y\n"
        assert "<pre>" not in _COMMONMARK.render(md)
        assert _rendered_numbers(md) == [5]
        assert _shape(_reimported(md))[-1] == ("BulletItem", "y", 1, None, 0, None, None)

    @pytest.mark.parametrize(
        ("nodes", "numbers"),
        [
            # PR #1661 QA round 1's live case: "x" at level 1 with no parent, then
            # "y" and "z" at level 0, all written at the margin.
            (
                [
                    _bullet("x", 1, ordered=True, number=1),
                    _bullet("y", ordered=True, number=1),
                    _bullet("z", ordered=True, number=2),
                ],
                [1, 1, 2],
            ),
            # A skipped level: "x" at level 2 is written at "y"'s column.
            (
                [
                    _bullet("a", ordered=True, number=1),
                    _bullet("x", 2, ordered=True, number=1),
                    _bullet("y", 1, ordered=True, number=7),
                ],
                [1, 1, 7],
            ),
            # A quote change writes the nested item at the margin.
            (
                [
                    _bullet("a", ordered=True, number=1),
                    _bullet("x", 1, ordered=True, number=4, blockquote_depth=1),
                    _bullet("y", 1, ordered=True, number=9, blockquote_depth=1),
                ],
                [1, 4, 9],
            ),
        ],
    )
    def test_lists_at_one_column_stay_apart_whatever_their_depths(self, nodes, numbers):
        """PR #1661 QA round 1: the open list was read by AST depth, so an item at a
        placeholder depth joined a list written at the same column."""
        md = ast_to_markdown(nodes)
        assert _rendered_numbers(md) == numbers
        assert "".join(MarkdownIt("commonmark").render(md).split()) == "".join(
            md_to_html._md_to_html(md).split()
        )

    def test_heading_item_needs_no_comment_before_its_sublist(self):
        """An item whose text is a heading leaves no paragraph to interrupt."""
        nodes = [_bullet("T", heading_level=2), _bullet("c", 1, ordered=True, number=3)]
        md = ast_to_markdown(nodes)
        assert md == "- ## T\n  3. c\n"
        assert _rendered_numbers(md) == [3]

    def test_heading_item_no_marker_holds_stays_a_heading(self):
        nodes = [_bullet("T", ordered=True, number=-1, heading_level=2)]
        md = ast_to_markdown(nodes)
        assert md == "## -1. T\n"
        assert _shape(_reimported(md)) == [("Heading", "-1. T", None, None, 0, None, None)]

    def test_issue_examples_parse_the_same_everywhere(self):
        nodes = [
            _bullet("Parent"),
            _bullet("Child three", 1, ordered=True, number=3),
            _bullet("Child four", 1, ordered=True, number=4),
            _bullet("Done", ordered=True, number=3, checked=True),
            _bullet("b", ordered=True, number=7),
        ]
        md = ast_to_markdown(nodes)
        plain = "".join(MarkdownIt("commonmark").render(md).split())
        ours = "".join(md_to_html._md_to_html(md).split())
        assert plain == ours
        assert _rendered_numbers(md) == [3, 4, 3, 7]
