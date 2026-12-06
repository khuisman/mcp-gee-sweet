"""Tests for md_to_html — the CommonMark/GFM Markdown parser behind every Markdown
entry point (#1116), and the html_parser shapes markdown-it's HTML reaches."""

import re
import time
from pathlib import Path

import pytest

from mcp_gee_sweet.tools.docs.ast import BulletItem, Heading, Image, Paragraph, Run, Table
from mcp_gee_sweet.tools.docs.ast_to_markdown import ast_to_markdown
from mcp_gee_sweet.tools.docs.doc_to_ast import document_to_ast
from mcp_gee_sweet.tools.docs.emitter import ast_to_requests
from mcp_gee_sweet.tools.docs.html_parser import (
    _collapse_soft_breaks,
    _without_line_break_edges,
    html_to_ast,
)
from mcp_gee_sweet.tools.docs.md_to_html import (
    _gfm_autolink_matches,
    _md_to_html,
    _preprocess,
    _trim_autolink,
)


def _ast(md: str):
    return html_to_ast(_md_to_html(md))


def _text(node) -> str:
    return "".join(r.text for r in node.runs if isinstance(r, Run))


def _outline(md: str) -> list[tuple]:
    """(node type, depth or level, text) for each top-level node."""
    out = []
    for n in _ast(md):
        if isinstance(n, BulletItem):
            out.append(("OL" if n.ordered else "UL", n.depth, _text(n)))
        elif isinstance(n, Heading):
            out.append(("H", n.level, _text(n)))
        elif isinstance(n, Paragraph):
            out.append(("P", n.blockquote_depth, _text(n)))
        elif isinstance(n, Table):
            out.append(("TABLE", len(n.rows), ""))
    return out


class TestIssueTableCases:
    """The departures #1116's body lists, one test per row."""

    @pytest.mark.parametrize(
        "md, expected",
        [
            (
                "Para\n- a\n- b",
                [("P", 0, "Para"), ("UL", 0, "a"), ("UL", 0, "b")],
            ),
            (
                "Para\n1. a\n2. b",
                [("P", 0, "Para"), ("OL", 0, "a"), ("OL", 0, "b")],
            ),
            (
                "> q\n- a",
                [("P", 1, "q"), ("UL", 0, "a")],
            ),
            (
                "| K | V |\n|---|---|\n| k | v |\n- a",
                [("TABLE", 2, ""), ("UL", 0, "a")],
            ),
        ],
    )
    def test_block_directly_under_another_starts_its_own(self, md, expected):
        assert _outline(md) == expected

    def test_paren_ordered_marker(self):
        assert _outline("1) One\n2) Two") == [("OL", 0, "One"), ("OL", 0, "Two")]

    def test_backslash_hard_break(self):
        assert "a<br />\nb" in _md_to_html("a\\\nb")

    def test_seven_hashes_are_a_paragraph(self):
        assert _outline("####### Seven") == [("P", 0, "####### Seven")]

    def test_hashtag_is_a_paragraph(self):
        assert _outline("#hashtag") == [("P", 0, "#hashtag")]

    def test_every_ascii_punctuation_escape_drops_the_backslash(self):
        escaped = "".join("\\" + c for c in "\"%&',/:;<=?@^~$")
        assert _outline(escaped) == [("P", 0, "\"%&',/:;<=?@^~$")]

    def test_bold_inside_italic(self):
        (para,) = _ast("*Italic with **bold inside** and back*")
        assert [(r.text, r.bold, r.italic) for r in para.runs] == [
            ("Italic with ", None, True),
            ("bold inside", True, True),
            (" and back", None, True),
        ]

    def test_www_and_email_autolinks(self):
        (para,) = _ast("Visit www.example.com or write to me@example.com.")
        links = [(r.text, r.link_url) for r in para.runs if r.link_url]
        assert links == [
            ("www.example.com", "https://www.example.com"),
            ("me@example.com", "mailto:me@example.com"),
        ]

    def test_escaped_pipe_in_table_code_span(self):
        (table,) = _ast("| A |\n|---|\n| `a \\| b` |")
        cell = table.rows[1].cells[0]
        assert [r.text for r in cell.children] == ["a | b"]


class TestStrikethrough:
    def test_tildes_strike_through(self):
        (para,) = _ast("This is ~~gone~~ now")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("This is ", None),
            ("gone", True),
            (" now", None),
        ]

    def test_single_tilde_strikes_through(self):
        # GFM accepts one or two tildes: `~gone~` strikes like `~~gone~~` (#1335).
        (para,) = _ast("This is ~gone~ now")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("This is ", None),
            ("gone", True),
            (" now", None),
        ]

    def test_three_tildes_stay_literal(self):
        # A run of three or more tildes is not strikethrough in GFM (#1335).
        (para,) = _ast("This is ~~~gone~~~ now")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("This is ~~~gone~~~ now", None),
        ]

    def test_mismatched_tilde_widths_do_not_strike(self):
        # The opening and closing runs must have the same width (#1335).
        (para,) = _ast("This is ~gone~~ now")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("This is ~gone~~ now", None),
        ]

    def test_a_lone_tilde_inside_a_double_tilde_span_leaves_the_row_literal(self):
        # A `~` run inside a `~~` span that could open or close takes the span
        # with it: cmark-gfm tries the nearest opener whatever the width, and
        # consumes both when the widths differ, so the whole row renders as
        # literal text, as measured on GitHub (#1612).
        (para,) = _ast("~~was ~5 ms~~")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("~~was ~5 ms~~", None),
        ]
        # An intra-word `~` can open and close, so the pairing arithmetic
        # skips it as a closer and keeps it as an opener: the `~~` pair still
        # strikes, as on GitHub (`~~a~b~~` -> <del>a~b</del>).
        (para,) = _ast("~~a~b~~")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("a~b", True),
        ]

    def test_double_tilde_pair_survives_a_leading_lone_tilde(self):
        # `~a`'s opener can't pair with the intra-word `~~` closer under the
        # emphasis arithmetic, so it stays literal while the `~~` pair strikes,
        # as GitHub renders it: `~a~~b~~` -> `~a<del>b</del>` (#1612).
        (para,) = _ast("~a~~b~~")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("~a", None),
            ("b", True),
        ]

    def test_tilde_pair_does_not_cross_an_emphasis_pair(self):
        # Once the * pair matches, a tilde run inside it can no longer pair with
        # one outside, as CommonMark's delimiter rules gave before #1436 (#1436
        # review). The unpaired tildes stay literal.
        (para,) = _ast("*a ~~b* c~~")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("a ~~b", True, None),
            (" c~~", None, None),
        ]
        (para,) = _ast("*a ~b* c~")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("a ~b", True, None),
            (" c~", None, None),
        ]

    def test_mixed_width_tilde_rows_render_as_literal_text(self):
        # cmark-gfm pairs a closer with the nearest tilde opener whatever the
        # widths, and the attempt consumes both when they differ, so rows that
        # mix `~` and `~~` runs render as literal text, as measured on GitHub
        # (#1612). A pairing pass that matched by width first struck "a ~~b"
        # here (#1436, #1502).
        (para,) = _ast("~a ~~b~ c~~")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("~a ~~b~ c~~", None),
        ]
        # The mismatched attempt consumes only the runs it tries, so a clean
        # pair later in the row still strikes: GitHub renders this row as
        # `~gone~~ text <del>gone2</del>` (#1612).
        (para,) = _ast("~gone~~ text ~gone2~")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("~gone~~ text ", None),
            ("gone2", True),
        ]

    def test_tilde_pairing_is_linear_on_a_paragraph_of_unmatched_runs(self):
        # One-tilde openers that can never close, then intra-word 2-tilde runs
        # that pair among themselves: the 1-tilde openers are rejected for
        # each `~~` closer under the emphasis arithmetic, and the failed
        # closer sets the openers-bottom bound for later closers of its width,
        # so the whole pass stays linear in the text, as cmark-gfm's own
        # process_emphasis does (#1502, #1612).
        md = " ~a" * 8000 + "b~~" * 8000
        start = time.perf_counter()
        assert "<s>" in _md_to_html(md)
        assert time.perf_counter() - start < 2.0
        # With URLs in the text, a 1-tilde delimiter must find whether it sits
        # in a URL span without scanning every span in its window: the spans and
        # the delimiter offsets are both in order, so a bisect keeps this case
        # linear too instead of going quadratic (#1436 review). Measured on a
        # slow host: about 2s this way, 31x over when each delimiter scanned
        # every span.
        md = "www.a.com ~ " * 20000
        start = time.perf_counter()
        html = _md_to_html(md)
        assert "<s>" not in html and html.count("<a ") == 20000
        assert time.perf_counter() - start < 5.0

    def test_tilde_pairing_is_linear_on_nested_tilde_pairs(self):
        # Nested pairs: each closer pairs with the opener next to it, but the
        # naive search walked back over the tildes an earlier pair consumed,
        # one at a time, and `bottom` only moved when a closer failed — about
        # 64M search steps for this 48 KB paragraph. Each consumed tilde is
        # now unlinked from the search's previous-pointer chain (cmark's
        # remove_delimiter), so a closer finds its opener without visiting a
        # consumed one (#1617 review).
        md = "~a " * 8000 + "b~ " * 8000
        start = time.perf_counter()
        html = _md_to_html(md)
        assert html.count("<s>") == 8000
        assert time.perf_counter() - start < 5.0

    def test_tilde_pairing_is_linear_when_closers_step_back_over_consumed_pairs(
        self,
    ):
        # The other quadratic shape: each `x~~` closer's search stepped back
        # over all the `~a~` pairs consumed before it, and the span it then
        # consumed was walked again to be marked. Both now skip consumed
        # tildes outright, and the strike still nests the way cmark-gfm
        # renders it (#1617 review).
        md = "~~x " * 4000 + "~a~ " * 4000 + "x~~ " * 4000
        start = time.perf_counter()
        html = _md_to_html(md)
        assert html.count("<s>") == 8000
        assert time.perf_counter() - start < 5.0

    def test_a_strike_wraps_an_emphasis_span(self):
        # cmark pairs the `*` closer first, which consumes `~b`, so `c~`
        # pairs with `~x` and the strike wraps the emphasis: exactly what
        # develop and GitHub render (#1617 review). The tilde pass used to
        # pair `~b` with `c~` before the emphasis had paired, and cull `~x`,
        # so nothing struck.
        (para,) = _ast("~x *a ~b* c~")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("x ", None, True),
            ("a ~b", True, True),
            (" c", None, True),
        ]
        # The same shape with a `~~` strike.
        (para,) = _ast("~~x *a ~b* c~~")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("x ", None, True),
            ("a ~b", True, True),
            (" c", None, True),
        ]
        # The consumption cuts both ways: the tilde pair consumes the
        # unmatched `*a` inside it, so the later `*` finds no opener and the
        # strike stands alone, as on GitHub.
        (para,) = _ast("~x *a b~ c*")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("x *a b", None, True),
            (" c*", None, None),
        ]
        # A tilde closer inside the span pairs before the `*` closer reaches
        # it, so the strike nests in the emphasis, as on GitHub.
        (para,) = _ast("*a ~b c~ d*")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("a ", True, None),
            ("b c", True, True),
            (" d", True, None),
        ]

    def test_single_tilde_pair_inside_a_bare_url_stays_text(self):
        # A `~` inside a GFM extended autolink is part of the URL, so the whole
        # URL links and nothing strikes, as before #1436 and on GitHub (#1436 review).
        html = _md_to_html("see https://cs.example.edu/~alice/paper~v2.pdf")
        assert "<s>" not in html
        assert 'href="https://cs.example.edu/~alice/paper~v2.pdf"' in html.replace("&amp;", "&")
        # A tilde pair around a URL still strikes, with the URL linked inside.
        html = _md_to_html("~https://x.com/a~")
        assert html.count("<a ") == 1 and "<s>" in html

    def test_tilde_pair_inside_a_url_with_an_escape_stays_text(self):
        # An escaped `\_` is a `text_special` token, which must not split the
        # URL's window: text_join hands the autolink core rule one whole text
        # token, so the tildes stay inside the span, the URL links whole and
        # nothing strikes, as before #1436 (#1436 review).
        html = _md_to_html("see https://example.com/a\\_b/~site/doc~v2.pdf")
        assert "<s>" not in html
        assert html.count("<a ") == 1
        assert 'href="https://example.com/a_b/~site/doc~v2.pdf"' in html.replace("&amp;", "&")

    def test_tilde_pair_inside_a_url_with_an_entity_stays_text(self):
        # Same for `&amp;` in a query string: the entity is a `text_special`
        # token too, and the URL around it links whole, as before #1436
        # (#1436 review).
        html = _md_to_html("see https://example.com/search?q=a&amp;b=~doc~v2 end")
        assert "<s>" not in html
        assert html.count("<a ") == 1
        assert 'href="https://example.com/search?q=a&b=~doc~v2"' in html.replace("&amp;", "&")

    def test_tilde_pairs_inside_words_strike(self):
        # GFM imposes no word-boundary flanking rule on tildes, so this is the
        # expected strike (#1436, also noted in markdown-support.md).
        (para,) = _ast("100~200 and 300~400")
        assert [(r.text, r.strikethrough) for r in para.runs] == [
            ("100", None),
            ("200 and 300", True),
            ("400", None),
        ]

    def test_double_tilde_pair_inside_a_bare_url_stays_text(self):
        # A `~~` pair inside a bare URL used to split the link: the runs paired
        # and struck inside the URL text. GitHub consumes the whole URL into
        # the autolink before the tildes can pair, so a `~~` run that lies
        # entirely inside a URL span is dropped like a `~` one is (#1612).
        html = _md_to_html("see https://x.com/~~a~~/b")
        assert "<s>" not in html
        assert 'href="https://x.com/~~a~~/b"' in html
        # A `~~` run the URL's trimmed label ends before is not inside the
        # span, so it stays a delimiter — unpaired here, literal text.
        html = _md_to_html("strike ~~gone~~ at https://x.com/a~~")
        assert "<s>gone</s>" in html

    def test_a_tilde_survives_a_url_the_autolink_rule_drops(self):
        # The suppression spans come from _gfm_autolink_matches, so a URL that
        # an overlapping email match drops — and which the core rule therefore
        # never links — can't suppress a tilde: `~x~` strikes after the email
        # link (#1612).
        html = _md_to_html("a_www.b.com@c.com/~x~")
        assert html.count("<a ") == 1
        assert "mailto:a_www.b.com@c.com" in html
        assert "<s>x</s>" in html

    def test_tildes_strike_inside_a_markdown_link_label(self):
        # The autolink rule never links text inside a Markdown link, so the
        # span pass gives the label no protection: `~~a~~` strikes there, as
        # it did before #1617 and does on GitHub (#1617 review). A single
        # `~a~` strikes there too, which is new in #1617: before it, a lone
        # tilde in URL-shaped label text stayed literal (#1670).
        html = _md_to_html("[see https://x.com/~~a~~/b](http://u.com)")
        assert "<s>a</s>" in html
        assert '<a href="http://u.com">' in html
        html = _md_to_html("[see https://x.com/~a~/b](http://u.com)")
        assert "<s>a</s>" in html

    def test_tildes_strike_inside_a_raw_html_anchor(self):
        # Raw HTML <a> is the other link form its text never autolinks
        # (#1617 review).
        html = _md_to_html('<a href="http://u.com">see https://x.com/~~a~~/b</a>')
        assert "<s>a</s>" in html

    @pytest.mark.parametrize(
        "md",
        [
            "www.a.com/*~~x~~*",
            "www.a.com/*~x~*",
            "www.a.com/_~~x~~_",
            "www.a.com/**~~x~~**",
            "https://a.com/*~~x~~*",
        ],
    )
    def test_a_strike_inside_emphasis_after_a_url_strikes(self, md):
        # The autolink rule runs after emphasis pairs, so the link the reader
        # sees ends at a paired emphasis delimiter. A dry run of the pairing
        # finds the delimiters that pair, each one ends its window, and the
        # tildes past it aren't culled: `x` strikes, as it did before #1617
        # for the `~~` form (#1670).
        html = _md_to_html(md)
        assert html.count("<a ") == 1
        assert 'a.com/">' in html
        assert "<s>x</s>" in html

    def test_a_url_ending_at_strong_emphasis_lets_a_later_strike_through(self):
        # The `**` closer ends the www. window, so `~b~` is outside it (#1542's
        # window case, fixed by #1670).
        html = _md_to_html("**www.a.com**~b~")
        assert "<strong>" in html and "<s>b</s>" in html

    @pytest.mark.parametrize(
        "md, href",
        [
            # A `_` opening a path segment or a query value can open, but
            # never pairs here, so it stays part of the URL (PR #1675 QA
            # round 1).
            (
                "https://example.com/docs/_build/~x~/y",
                "https://example.com/docs/_build/~x~/y",
            ),
            ("https://x.com/search?q=_foo&u=~bob~", "https://x.com/search?q=_foo&u=~bob"),
            # The same for an unpaired `*`, and for an intraword `_`, which
            # can neither open nor close.
            ("www.a.com/a*b~~c~~", "https://www.a.com/a*b~~c"),
            ("www.a.com/a_b~~c~~", "https://www.a.com/a_b~~c"),
            ("www.a.com/*~~x~~", "https://www.a.com/*~~x"),
        ],
    )
    def test_an_emphasis_delimiter_that_never_pairs_stays_part_of_the_url(self, md, href):
        html = _md_to_html(md)
        assert "<s>" not in html
        assert html.count("<a ") == 1
        assert f'href="{href}"' in html.replace("&amp;", "&")

    def test_a_url_after_a_paired_emphasis_opener_keeps_its_own_tildes(self):
        # The text after a paired delimiter is its own window, scanned for the
        # URL the autolink rule links there (PR #1675 QA round 1).
        html = _md_to_html("www.a.com/*https://b.com/~x~*")
        assert "<s>" not in html
        assert 'href="https://www.a.com/"' in html
        assert 'href="https://b.com/~x"' in html

    def test_a_strike_crossing_a_predicted_emphasis_pair_still_ends_the_url_there(self):
        # The dry run culls against the uncut windows, so it pairs `*b~~c*`;
        # the real pass keeps both `~~`, which strike across the first `*` and
        # consume it. The URL still ends at that `*`, a documented limitation
        # (PR #1675 QA round 2). Neither link is shorter than develop's.
        html = _md_to_html("www.a.com/~~*b~~c*")
        assert html.strip() == '<p><a href="https://www.a.com/">www.a.com/</a><s>*b</s>c*</p>'
        html = _md_to_html("~www.a.com/_~*_**/")
        assert '<s><a href="https://www.a.com/">www.a.com/</a>_</s>' in html

    def test_url_shaped_text_with_emphasis_delimiters_stays_verbatim_when_autolinks_are_off(
        self,
    ):
        # With no link to end, no emphasis delimiter ends a window, so the
        # tildes stay as written (PR #1675 QA round 1).
        html = _md_to_html("https://example.com/docs/_build/~x~/y", autolink_urls=False)
        assert "<a " not in html and "<s>" not in html
        assert "https://example.com/docs/_build/~x~/y" in html

    def test_the_emphasis_dry_run_is_linear(self):
        # The dry run is one more linear pairing pass on copies (#1670).
        md = "www.a.com/*~x~* " * 10000
        start = time.perf_counter()
        html = _md_to_html(md)
        assert html.count("<s>") == 10000 and html.count("<a ") == 10000
        assert time.perf_counter() - start < 5.0

    def test_a_mismatched_tilde_attempt_consumes_the_emphasis_inside_it(self):
        # `b~` tries the nearest tilde opener, `~~`, and the widths differ, so
        # cmark-gfm consumes both and the `*a` opener between them; `c*` then
        # finds no opener and the whole row stays literal. Before #1617 folded
        # the tilde pairing into balance_pairs, `*b~ c*` turned italic (#1670
        # item 8, #1542).
        (para,) = _ast("~~a *b~ c*")
        assert [(r.text, r.italic, r.strikethrough) for r in para.runs] == [
            ("~~a *b~ c*", None, None),
        ]

    def test_url_shaped_text_stays_verbatim_when_autolinks_are_off(self):
        # autolink_urls=False leaves a URL as plain text — the parameter's
        # documented contract in create_doc/write_doc_content — so the cull
        # keeps running with autolinks off and URL-shaped text keeps its
        # tildes exactly as written (#1617 review).
        html = _md_to_html("https://example.com/~user~/docs", autolink_urls=False)
        assert "<a " not in html
        assert "https://example.com/~user~/docs" in html
        assert "<s>" not in html


class TestGfmAutolinks:
    @pytest.mark.parametrize(
        "text, href",
        [
            ("see https://x.com/a.", "https://x.com/a"),
            ("(https://x.com)", "https://x.com"),
            ("https://x.com/a_(b)_c)", "https://x.com/a_(b)_c"),
            ("www.x.com?q=1&r=2!", "https://www.x.com?q=1&r=2"),
            ("http://localhost:8000/x", "http://localhost:8000/x"),
            ("www.commonmark.org/a.b.", "https://www.commonmark.org/a.b"),
            ("https://x.com/&hl;", "https://x.com/"),
            ("*https://em.example*", "https://em.example"),
            ("foo@bar.baz.com.", "mailto:foo@bar.baz.com"),
        ],
    )
    def test_linked_and_trimmed(self, text, href):
        assert f'href="{href}"' in _md_to_html(text).replace("&amp;", "&")

    @pytest.mark.parametrize(
        "text",
        [
            "README.md",
            "file.py",
            "example.com",
            "ftp://x.org",
            "www.a_b.com",
            "`https://code.example`",
            "x-https://x.com",
            "a@b",
        ],
    )
    def test_not_linked(self, text):
        assert "<a " not in _md_to_html(text)

    def test_url_inside_markdown_link_not_relinked(self):
        assert _md_to_html("[see www.x.com](https://y.com)").count("<a ") == 1

    def test_url_inside_raw_html_link_not_relinked(self):
        html = _md_to_html('<a href="https://y.com">www.x.com</a>')
        assert html.count("<a ") == 1

    def test_autolink_urls_false_leaves_www_and_email(self):
        html = _md_to_html("www.x.com me@x.com https://x.com", autolink_urls=False)
        assert "<a " not in html


class TestDestinationsKeptAsWritten:
    def test_non_ascii_image_path_not_percent_encoded(self):
        (para,) = _ast("![a](./café.png)")
        assert para.runs[0].src == "./café.png"

    def test_link_url_not_percent_encoded(self):
        (para,) = _ast("[l](https://x.com/é?a=1&b=2)")
        assert para.runs[0].link_url == "https://x.com/é?a=1&b=2"

    def test_javascript_link_reaches_the_link_helper(self):
        # #1290: markdown-it's own validateLink used to refuse it, which left the
        # literal "[j](javascript:alert(1))" source in the Doc. It's a link now, and
        # links.storable_link_url drops it (tests/test_docs_link_storability.py).
        (para,) = _ast("[j](javascript:alert(1))")
        assert [(r.text, r.link_url) for r in para.runs] == [("j", "javascript:alert(1)")]


class TestSpacedImagePath:
    def test_path_with_spaces_is_an_image(self):
        (para,) = _ast("![shot](/Users/me/Screen Shot 2026-10-25 at 9.41.03 AM.png)")
        assert para.runs[0].src == "/Users/me/Screen Shot 2026-10-25 at 9.41.03 AM.png"

    def test_linked_spaced_image(self):
        (para,) = _ast("[![h](./a b.png)](https://x.com)")
        assert (para.runs[0].src, para.runs[0].link_url) == ("./a b.png", "https://x.com")

    def test_title_still_parsed_by_commonmark(self):
        assert 'title="t"' in _md_to_html('![c](./x.png "t")')

    def test_link_with_spaces_is_a_link(self):
        # As under Python-Markdown (PR #1228 QA round 3).
        (para,) = _ast("[l](./a b.png)")
        assert para.runs[0].link_url == "./a b.png"

    def test_inside_code_span_untouched(self):
        assert "<img" not in _md_to_html("`![g](a b)`")


class TestSeparateTables:
    """Plan rule D2."""

    @pytest.mark.parametrize(
        "md, first",
        [
            ("Para\n| K | V |\n|---|---|\n| k | v |", ("P", 0, "Para")),
            ("- A\n| K | V |\n|---|---|\n| k | v |", ("UL", 0, "A")),
            ("1. A\n| K | V |\n|---|---|\n| k | v |", ("OL", 0, "A")),
            ("> Q\n| K | V |\n|---|---|\n| k | v |", ("P", 1, "Q")),
        ],
    )
    def test_table_after_block_is_separate(self, md, first):
        assert _outline(md) == [first, ("TABLE", 2, "")]

    def test_table_written_inside_a_quote_stays_inside(self):
        html = _md_to_html("> Q\n> | K | V |\n> |---|---|\n> | k | v |")
        assert html.index("<table>") < html.index("</blockquote>")

    def test_table_then_table_is_one_table(self):
        # GFM: a table ends only at a blank line or another block (AJ-078).
        md = "| K | V |\n|---|---|\n| k | v |\n| K | V |\n|---|---|\n| k | v |"
        assert _outline(md) == [("TABLE", 5, "")]

    def test_fenced_table_untouched(self):
        md = "Para\n```\n| K | V |\n|---|---|\n```"
        assert _preprocess(md) == md


class TestNestLists:
    """Plan rule D1 (#1071)."""

    @pytest.mark.parametrize("indent", ["  ", "   ", "    ", "\t"])
    @pytest.mark.parametrize("parent, child", [("-", "-"), ("-", "1."), ("1.", "-"), ("1.", "1.")])
    def test_three_levels_and_back(self, indent, parent, child):
        # TC-MD106 LN-01 to LN-16: every indent width x parent/child type.
        def marker(m, n):
            return f"{n}." if m == "1." else "-"

        md = "\n".join(
            [
                f"{marker(parent, 1)} Top one",
                f"{indent}{marker(child, 1)} Child one",
                f"{indent * 2}{marker(parent, 1)} Grandchild one",
                f"{indent * 2}{marker(parent, 2)} Grandchild two",
                f"{indent}{marker(child, 2)} Child two",
                f"{marker(parent, 2)} Top two",
            ]
        )
        p = "OL" if parent == "1." else "UL"
        c = "OL" if child == "1." else "UL"
        assert _outline(md) == [
            (p, 0, "Top one"),
            (c, 1, "Child one"),
            (p, 2, "Grandchild one"),
            (p, 2, "Grandchild two"),
            (c, 1, "Child two"),
            (p, 0, "Top two"),
        ]

    def test_r16_agenda_keeps_its_numbering(self):
        md = "1. Opening\n  - Recap\n  - Rules\n2. Brainstorm\n  - Vote\n3. Wrap-up"
        assert _outline(md) == [
            ("OL", 0, "Opening"),
            ("UL", 1, "Recap"),
            ("UL", 1, "Rules"),
            ("OL", 0, "Brainstorm"),
            ("UL", 1, "Vote"),
            ("OL", 0, "Wrap-up"),
        ]
        assert "<ol start" not in _md_to_html(md)

    def test_one_space_is_a_sibling(self):
        assert _outline("- a\n - b") == [("UL", 0, "a"), ("UL", 0, "b")]

    def test_fenced_code_in_a_shifted_item_moves_with_it(self):
        md = "1. A\n  - a1\n\n    ```\n    code\n    ```\n2. B"
        assert _preprocess(md) == "1. A\n   - a1\n\n     ```\n     code\n     ```\n2. B"

    def test_top_level_fence_untouched(self):
        md = "1. A\n\n```\n  - not a list\n```"
        assert _preprocess(md) == md

    def test_list_ends_at_a_heading(self):
        md = "1. A\n# H\n  - b"
        assert _preprocess(md) == md

    def test_list_ends_after_a_blank_and_unindented_text(self):
        md = "1. A\n\ntext\n  - b"
        assert _preprocess(md) == md

    def test_thematic_break_is_not_a_marker(self):
        md = "- a\n  * * *"
        assert _preprocess(md) == md

    def test_nesting_inside_a_quote(self):
        nodes = _ast("> 1. A\n>   - a1\n> 2. B")
        assert [
            (type(n).__name__, getattr(n, "depth", None), _text(n), n.blockquote_depth)
            for n in nodes
        ] == [
            ("BulletItem", 0, "A", 1),
            ("BulletItem", 1, "a1", 1),
            ("BulletItem", 0, "B", 1),
        ]

    def test_nesting_inside_a_nested_quote(self):
        assert _preprocess("> > 1. A\n> >   - a1") == "> > 1. A\n> >    - a1"

    def test_quote_after_a_list_is_its_own_run(self):
        md = "1. A\n\n> 1. Q\n>   - q1"
        assert _preprocess(md) == "1. A\n\n> 1. Q\n>    - q1"

    def test_crlf_blank_line_still_ends_the_list(self):
        md = "1. A\r\n\r\ntext\r\n  - b"
        assert _outline(md) == [("OL", 0, "A"), ("P", 0, "text"), ("UL", 0, "b")]

    def test_crlf_nesting(self):
        assert _outline("1. A\r\n  - a1\r\n2. B") == [
            ("OL", 0, "A"),
            ("UL", 1, "a1"),
            ("OL", 0, "B"),
        ]

    def test_four_space_indent_unchanged(self):
        md = "1. A\n    - a1\n        - a2"
        assert _preprocess(md) == md


class TestQaRound1:
    """PR #1228 QA round 1: one test per send-back."""

    def test_ordered_marker_that_cannot_interrupt_a_paragraph_is_text(self):
        # Finding 1: "2019." can't start a list under paragraph text, so the bullet
        # under it starts its own list instead of being pushed into the paragraph.
        assert _md_to_html("Some text\n2019. A great year\n  - point\n") == (
            "<p>Some text\n2019. A great year</p>\n<ul>\n<li>point</li>\n</ul>\n"
        )

    def test_child_ordered_marker_other_than_1_does_not_open_a_list(self):
        # "2." can't open a sub-list under A's text, so CommonMark reads "  2. b" as
        # A's sibling; "    - c" then nests under b by D1.
        md = "1. A\n  2. b\n    - c"
        assert _preprocess(md) == "1. A\n  2. b\n     - c"
        assert _outline(md) == [("OL", 0, "A"), ("OL", 0, "b"), ("UL", 1, "c")]

    def test_other_kind_marker_that_cannot_interrupt_starts_a_list_at_the_same_level(self):
        # As markdown-it reads it unchanged: "2)" ends A's list and starts another.
        assert _outline("1. A\n  2) b") == [("OL", 0, "A"), ("OL", 0, "b")]

    def test_marker_inside_item_text_that_cannot_interrupt_is_text(self):
        # At A's content column it is inside A's paragraph: lazy text, not an item.
        md = "1. A\n   2. b"
        assert _preprocess(md) == md
        assert _outline(md) == [("OL", 0, "A 2. b")]

    def test_ordered_marker_after_a_blank_line_still_starts_a_list(self):
        assert _outline("Text\n\n2019. A\n  - point") == [
            ("P", 0, "Text"),
            ("OL", 0, "A"),
            ("UL", 1, "point"),
        ]

    def test_fence_opened_on_a_marker_line_is_left_alone(self):
        # Finding 2.
        md = "- ```\n  text\n  a | b\n  --|--\n  ```\n"
        assert _preprocess(md) == md
        assert "<pre><code>text\na | b\n--|--\n</code></pre>" in _md_to_html(md)

    def test_fence_on_a_shifted_marker_line_moves_with_it(self):
        md = "1. A\n  - ```\n    - not a list\n    ```"
        assert _preprocess(md) == "1. A\n   - ```\n     - not a list\n     ```"

    def test_raw_html_pre_block_is_left_alone(self):
        # Finding 3.
        md = "<pre>\n1. a\n  - b\n</pre>"
        assert _preprocess(md) == md
        assert _md_to_html(md) == md

    def test_raw_html_div_block_gets_no_table(self):
        md = "<div>\na | b\n--|--\n</div>"
        assert _preprocess(md) == md
        assert "<table>" not in _md_to_html(md)

    def test_indented_code_in_a_list_item_is_left_alone(self):
        md = "-   foo\n\n        - bar\n        a | b\n        --|--"
        assert _preprocess(md) == md
        assert _preprocess(md) == md

    def test_email_scan_is_linear(self):
        # Finding 4: "_" is both a left boundary and a local-part character.
        start = time.perf_counter()
        assert list(_gfm_autolink_matches("a_" * 100000)) == []
        assert time.perf_counter() - start < 0.5

    def test_email_after_underscored_token(self):
        assert list(_gfm_autolink_matches("snake_case_name me@x.com")) == [
            (16, 24, "mailto:me@x.com")
        ]

    def test_email_local_part_may_hold_underscores(self):
        assert list(_gfm_autolink_matches("a_b@x.com")) == [(0, 9, "mailto:a_b@x.com")]

    def test_setext_underline_is_not_a_delimiter_row(self):
        # Finding 5.
        assert _md_to_html("Intro text\na | b\n---\n") == "<h2>Intro text\na | b</h2>\n"

    def test_delimiter_row_needs_the_header_cell_count(self):
        md = "Para\n- x\na | b | c\n--|--"
        assert _preprocess(md) == md

    @pytest.mark.parametrize(
        "md", ["`x`www.example.com", "[a](b)www.c.com", "<b>x</b>www.c.com", "`x`me@x.com"]
    )
    def test_text_after_code_link_or_tag_is_not_autolinked(self, md):
        # Finding 6.
        assert _md_to_html(md).count("<a ") == md.count("](")

    @pytest.mark.parametrize("md", ["*a*www.x.com", "line\nwww.x.com", "~~s~~www.x.com"])
    def test_text_after_emphasis_or_a_line_break_is_autolinked(self, md):
        assert 'href="https://www.x.com"' in _md_to_html(md)

    def test_spaced_image_path_is_unescaped(self):
        # Finding 7.
        (para,) = _ast("![a](my\\_file &amp; name.png)")
        assert para.runs[0].src == "my_file & name.png"

    def test_spaced_image_does_not_match_past_a_link_label(self):
        (para,) = _ast("[![a](x y.png) z](https://l.com)")
        assert (para.runs[0].src, para.runs[0].link_url) == ("x y.png", "https://l.com")
        assert _text(para) == " z"

    def test_staircase_siblings_keep_their_columns(self):
        # CommonMark spec example 310: every item a sibling, none nested.
        md = "- a\n - b\n  - c\n   - d\n  - e\n - f\n- g\n"
        assert _preprocess(md) == md
        assert [d for _, d, _ in _outline(md)] == [0] * 7

    def test_tab_after_marker_counts_from_the_marker_column(self):
        # Finding 8: "-\tfoo" puts content at column 4, so "\t- bar" (column 4) nests
        # with no rewrite.
        assert _preprocess("-\tfoo\n\t- bar") == "-\tfoo\n\t- bar"
        assert _outline("-\tfoo\n\t- bar") == [("UL", 0, "foo"), ("UL", 1, "bar")]

    def test_tab_after_a_shifted_marker(self):
        assert _outline("1. A\n  -\tb\n\t  - c") == [
            ("OL", 0, "A"),
            ("UL", 1, "b"),
            ("UL", 2, "c"),
        ]


class TestQaRound2:
    """PR #1228 QA round 2: one test per send-back."""

    def test_table_indented_into_an_item_keeps_the_list_tight(self):
        # Finding 1: no blank line before a table that is already inside item B.
        md = "- a\n- B\n  | K | V |\n  |---|---|\n- c\n"
        assert _preprocess(md) == md
        kinds = [type(n).__name__ for n in _ast(md)]
        assert kinds == ["BulletItem", "BulletItem", "Table", "BulletItem"]

    def test_ordered_item_with_indented_paragraph_and_table_stays_tight(self):
        md = "1. A\n   more text\n   | K | V |\n   |---|---|\n2. B"
        assert _preprocess(md) == md

    def test_lazy_table_after_lazy_text_still_separates(self):
        assert _outline("- A\nlazy text\n| K | V |\n|---|---|\n| k | v |") == [
            ("UL", 0, "A lazy text"),
            ("TABLE", 2, ""),
        ]

    def test_lazy_table_inside_a_quote_separates_inside_it(self):
        md = "> - A\n> | K | V |\n> |---|---|"
        assert _preprocess(md) == "> - A\n>\n> | K | V |\n> |---|---|"
        html = _md_to_html(md)
        assert html.index("</ul>") < html.index("<table>") < html.index("</blockquote>")

    def test_trim_autolink_is_linear(self):
        # Finding 2.
        start = time.perf_counter()
        assert _trim_autolink("https://x.com/" + "&a;" * 50000) == "https://x.com/"
        assert _trim_autolink("https://x.com/" + ")" * 50000) == "https://x.com/"
        assert time.perf_counter() - start < 0.5

    @pytest.mark.parametrize(
        "url, trimmed",
        [
            ("https://x.com/a&hl;", "https://x.com/a"),
            ("https://x.com/a&b;c", "https://x.com/a&b;c"),
            ("https://x.com/a;", "https://x.com/a;"),
            ("https://x.com/(a))", "https://x.com/(a)"),
            ("https://x.com/a.)!", "https://x.com/a"),
        ],
    )
    def test_trim_autolink_cases(self, url, trimmed):
        assert _trim_autolink(url) == trimmed

    def test_deep_quote_nesting_does_not_recurse_without_bound(self):
        # Finding 3: RecursionError before. Past maxNesting markdown-it itself stops
        # nesting (and drops what's deeper); the point is that the call returns.
        assert _md_to_html(">" * 1200 + " x\n").startswith("<blockquote>")
        assert _preprocess("> " * 1200 + "1. A\n" + "> " * 1200 + "  - a").count("\n") == 1

    def test_shared_parsers_are_warmed_at_import(self):
        # Finding 4: every ruler's rule cache is built before any worker thread runs.
        from mcp_gee_sweet.tools.docs import md_to_html as module

        parsers = [*module._MARKDOWN_PARSERS.values(), module._BLOCK_SCANNER]
        for parser in parsers:
            rulers = (
                parser.core.ruler,
                parser.block.ruler,
                parser.inline.ruler,
                parser.inline.ruler2,
            )
            for ruler in rulers:
                assert ruler.__cache__ is not None

    @pytest.mark.parametrize("md", ["<b>https://example.com</b>", "URL:https://example.com"])
    def test_url_without_a_gfm_left_boundary_is_not_linked(self, md):
        # Finding 5 (documented in CHANGELOG and the design doc): GFM's boundary rule.
        assert "<a " not in _md_to_html(md)

    def test_autolink_urls_none_is_falsy(self):
        # Finding 7.
        assert "<a " not in _md_to_html("www.x.com", None)

    def test_one_block_parse_per_conversion(self, monkeypatch):
        # Finding 8: the pre-pass parses once, quote runs included.
        from mcp_gee_sweet.tools.docs import md_to_html as module

        calls = []
        real = module._BLOCK_SCANNER.parse
        monkeypatch.setattr(module._BLOCK_SCANNER, "parse", lambda s: calls.append(s) or real(s))
        _md_to_html("> 1. A\n>   - a\n> > ```\n> > x\n> > ```\n\n- b\n| K |\n|---|")
        assert len(calls) == 1


class TestQaRound3:
    """PR #1228 QA round 3: one test per send-back."""

    def _nodes(self, md):
        return [(type(n).__name__, _text(n)) for n in _ast(md)]

    def test_rule_after_a_nested_list_in_an_item(self):
        # Finding 2: a BulletItem '\n\n' (an empty bullet) before.
        assert self._nodes("- a\n  - b\n  ---\n- c\n") == [
            ("BulletItem", "a"),
            ("BulletItem", "b"),
            ("Paragraph", ""),
            ("BulletItem", "c"),
        ]

    def test_text_after_a_rule_in_an_item_has_no_leading_break(self):
        # Finding 3: "\nmore" before. "more" is item a's content, not a bullet (#1094).
        assert self._nodes("- a\n  ***\n  more\n- c\n") == [
            ("BulletItem", "a"),
            ("Paragraph", ""),
            ("Paragraph", "more"),
            ("BulletItem", "c"),
        ]

    def test_resumed_segment_keeps_an_authored_nbsp(self):
        nodes = html_to_ast("<ul><li>a<ul><li>b</li></ul>\n&nbsp;</li></ul>")
        assert _text(nodes[-1]) == "\xa0"

    def test_quote_runs_slice_the_verbatim_map(self):
        # Finding 4: O(quote runs x verbatim lines) before.
        n = 4000
        start = time.perf_counter()
        _preprocess(("> a\n\n" * n) + ("    code\n" * n))
        assert time.perf_counter() - start < 1.0

    def test_tab_in_fenced_code_of_a_moved_item_is_kept(self):
        # Finding 5: the recipe tab became spaces before.
        md = "1. A\n  - a\n\n    ```make\n    all:\n    \tgcc x\n    ```\n"
        assert "all:\n\tgcc x\n" in _md_to_html(md)

    def test_moved_code_line_keeps_its_own_indentation(self):
        md = "1. A\n  - a\n\n    ```\n      two spaces deeper\n    ```"
        assert "  two spaces deeper\n" in _md_to_html(md)

    def test_deep_list_keeps_its_text(self):
        # Finding 6: maxNesting 20 dropped every item's text from about level 10.
        md = "\n".join("  " * i + f"- x{i}" for i in range(30))
        assert all(f"<li>x{i}" in _md_to_html(md) for i in range(30))

    def test_lazy_pipe_line_does_not_end_the_list(self):
        # Finding 7.
        assert _outline("1. A\n| lazy pipe text\n  - sub\n2. B\n") == [
            ("OL", 0, "A | lazy pipe text"),
            ("UL", 1, "sub"),
            ("OL", 0, "B"),
        ]

    def test_table_after_a_quote_inside_an_item(self):
        # Finding 8: the table rows were the quote's lazy text before.
        md = "- a\n  > q\n  | x | y |\n  | - | - |\n- b\n"
        html = _md_to_html(md)
        assert html.index("</blockquote>") < html.index("<table>") < html.index("</li>")
        kinds = [type(n).__name__ for n in _ast(md)]
        assert kinds == ["BulletItem", "Paragraph", "Table", "BulletItem"]

    def test_spaced_image_with_a_title(self):
        # Finding 9.
        (para,) = _ast('![a](./My Shot.png "t")')
        assert para.runs[0].src == "./My Shot.png"

    def test_spaced_link_with_a_title_and_formatted_label(self):
        html = _md_to_html("[**my** notes](./My Notes.md 'Notes')")
        assert (
            html == '<p><a href="./My Notes.md" title="Notes"><strong>my</strong> notes</a></p>\n'
        )

    def test_spaced_link_rules_leave_commonmark_links_alone(self):
        assert _md_to_html('[a](./x.md "t")') == '<p><a href="./x.md" title="t">a</a></p>\n'
        # A spaced destination with a script scheme is a link like any other
        # (#1290); the link helper is what refuses it.
        (para,) = _ast("[j](javascript:x y)")
        assert [(r.text, r.link_url) for r in para.runs] == [("j", "javascript:x y")]

    def test_spaced_destination_that_unescapes_to_a_quote_stays_text(self):
        # CommonMark spec example 41.
        assert _md_to_html("[a](url &quot;tit&quot;)") == "<p>[a](url &quot;tit&quot;)</p>\n"

    def test_reference_label_followed_by_spaced_parens_stays_a_reference(self):
        # CommonMark spec example 568.
        assert _md_to_html("[foo](not a link)\n\n[foo]: /url1\n") == (
            '<p><a href="/url1">foo</a>(not a link)</p>\n'
        )

    def test_no_link_inside_a_link_label(self):
        # As CommonMark does with any inner link: the inner one wins and the outer
        # brackets stay text, so no <a> ever opens inside another.
        html = _md_to_html("[outer [inner](a b) text](https://x.com)")
        depth = 0
        for tag in re.findall(r"</?a\b", html):
            depth += 1 if tag == "<a" else -1
            assert depth <= 1
        assert _md_to_html("[outer [inner](a) text](https://x.com)") == html.replace(
            'href="a b"', 'href="a"'
        )


class TestQaRound4:
    """PR #1228 QA round 4: one test per in-diff send-back."""

    @pytest.mark.parametrize("text", ["http://__", "www.__", "https://a.b_c", "http://x..com"])
    def test_trim_that_leaves_no_valid_domain_is_not_a_link(self, text):
        assert "<a " not in _md_to_html(text)

    def test_scheme_is_a_prefix_check(self):
        (para,) = _ast("www.example.com/path://x")
        assert para.runs[0].link_url == "https://www.example.com/path://x"

    def test_setext_underline_under_item_text_is_a_heading(self):
        # Documented behavior change: CommonMark reads "  ---" under "- a" as an H2.
        assert "<li>\n<h2>a</h2>\n</li>" in _md_to_html("- a\n  ---\n- b\n")
        # "***" isn't a setext underline, so the item and its rule stay.
        assert "<li>a\n<hr />\n</li>" in _md_to_html("- a\n  ***\n- b\n")

    def test_resumed_pre_segment_keeps_its_line_break(self):
        nodes = html_to_ast("<pre>a<table><tr><td>x</td></tr></table>\n  b</pre>")
        assert _text(nodes[-1]) == "\n  b"


class TestHtmlShapesFromMarkdownIt:
    """html_parser changes for shapes Python-Markdown never produced."""

    def test_newline_before_nested_list_is_not_text(self):
        nodes = html_to_ast("<ul>\n<li>a\n<ul>\n<li>b</li>\n</ul>\n</li>\n</ul>\n")
        assert [_text(n) for n in nodes] == ["a", "b"]

    def test_newline_before_nested_code_block_is_not_text(self):
        nodes = html_to_ast("<ul><li>a\n<pre><code>x</code></pre></li></ul>")
        assert _text(nodes[0]) == "a"

    def test_br_before_nested_list_draws_no_line(self):
        # A browser draws no line for a <br> right before a block (PR #1356 QA round 1).
        nodes = html_to_ast("<ul><li>a<br />\n<ul><li>b</li></ul></li></ul>")
        assert _text(nodes[0]) == "a"

    @pytest.mark.parametrize("brs", [1, 2])
    def test_br_right_before_a_block_keeps_all_but_one(self, brs):
        # PR #1228 QA round 2 finding 6: the trim removed every <br>'s break. A second
        # <br> is an empty line, as a browser shows; the last one draws none.
        nodes = html_to_ast("<p>Line" + "<br>" * brs + "<table><tr><td>x</td></tr></table></p>")
        assert _text(nodes[0]) == "Line" + "\v" * (brs - 1)

    def test_rule_inside_list_item_after_text(self):
        nodes = html_to_ast("<ul>\n<li>Item\n<hr />\n</li>\n<li>Next</li>\n</ul>")
        assert [(type(n).__name__, _text(n)) for n in nodes] == [
            ("BulletItem", "Item"),
            ("Paragraph", ""),
            ("BulletItem", "Next"),
        ]

    def test_rule_inside_paragraph_after_text(self):
        nodes = html_to_ast("<p>a<hr>b</p>")
        assert [(type(n).__name__, _text(n)) for n in nodes] == [
            ("Paragraph", "a"),
            ("Paragraph", ""),
            ("Paragraph", "b"),
        ]


class TestHiddenBlockAfterItemText:
    """#1619: a raw HTML comment, <script> or <style> block after a list item's
    text, and the line break markdown-it writes after it, draw no empty bullet."""

    @pytest.mark.parametrize(
        "md",
        [
            "- c\n  <!-- markdownlint-disable-line -->\n- d\n",
            "- c\n  <!-- multi\n  line -->\n- d\n",
            "- c\n  <script>x</script>\n- d\n",
            "- c\n  <style>s</style>\n- d\n",
        ],
    )
    def test_hidden_block_after_item_text_draws_no_empty_bullet(self, md):
        # A browser shows nothing for the block or the break after it; the item
        # held ["c\n"], and an item's "\n" is a paragraph break — the extra
        # empty bullet. Under markdown-it-py 4.2.0 the same shapes reached the
        # same runs.
        assert _outline(md) == [("UL", 0, "c"), ("UL", 0, "d")]

    def test_hidden_attribute_element_after_item_text(self):
        # The same boundary for an element hidden by attribute, whose end tag
        # arrives where a comment's never does.
        nodes = html_to_ast("<ul><li>c<span hidden>x</span>\n</li><li>d</li></ul>")
        assert [_text(n) for n in nodes] == ["c", "d"]

    def test_text_after_a_hidden_block_keeps_its_paragraph(self):
        # A blank line still ends the item's paragraph: the comment is a block
        # boundary, and the text after it is the item's own second paragraph.
        md = "- c\n  <!-- x -->\n\n  tail text\n- d\n"
        assert _outline(md) == [("UL", 0, "c"), ("P", 0, "tail text"), ("UL", 0, "d")]

    def test_a_break_before_the_comment_does_not_survive_a_nested_block(self):
        # #1625 review: the arm's flush moved `c\n` into pending runs, where
        # _trim_source_line_break — which reads only the run buffer — can't
        # reach it, and the armed pop kept it because it isn't all
        # whitespace: `c\n` and the extra empty bullet under it, where
        # develop trims the same break. The armed trim now cuts a trailing
        # line-break edge from the last kept run.
        nodes = html_to_ast("<ul><li>c\n<!-- note -->\n<ul><li>n</li></ul></li></ul>")
        assert [_text(n) for n in nodes] == ["c", "n"]

    def test_a_break_before_the_comment_does_not_survive_a_rule(self):
        # The same shape above a rule, the review's second example.
        nodes = html_to_ast("<p>Intro\n<!-- x -->\n<hr>")
        assert [_text(n) for n in nodes] == ["Intro", ""]

    def test_a_pretty_printed_break_before_the_comment_draws_no_empty_bullet(self):
        # The tight close: no nested block follows, so the break before the
        # comment reaches the item only through the armed trim.
        nodes = html_to_ast("<ul><li>c\n<!-- lint -->\n</li></ul>")
        assert [_text(n) for n in nodes] == ["c"]

    def test_a_comment_right_after_a_task_marker_keeps_the_checkbox(self):
        # #1625 review: flushing at a boundary mid-text split "[x]" from
        # " Ship it", and the marker check on the item's first run missed
        # the checkbox — the Doc read a plain bullet "[x] Ship it". The
        # flush now waits for a formatting-whitespace edge, so the item's
        # text stays one run and the checkbox reads.
        md = "- [x]<!-- done --> Ship it\n"
        [item] = _ast(md)
        assert item.checked is True
        assert _text(item) == "Ship it"

    def test_a_loose_item_opening_with_a_comment_keeps_its_bullet(self):
        # #1625 review: at the comment the run buffer held only the <li>'s
        # "\n" padding, and the arm's flush moved it into pending runs,
        # where the transparent-<p> and item-heading checks — both
        # `not _pending_runs` — no longer saw a fresh item: the <p>
        # interrupted it, and the item read empty. The flush now waits
        # while everything buffered so far is formatting whitespace, so the
        # li-to-<p> path drops the padding as develop does.
        assert _outline("- <!-- x -->\n\n  text\n") == [("UL", 0, "text")]
        # A bulleted heading keeps its level the same way: `- <!-- x -->\n
        # # Title` loses its bullet identically.
        assert _outline("- <!-- x -->\n  # Title\n") == [("UL", 0, "Title")]
        assert _ast("- <!-- x -->\n  # Title\n")[0].heading_level == 1

    def test_an_empty_task_item_before_a_comment_keeps_its_checkbox(self):
        # #1625 review: the arm flushed "[ ] " at the comment and the armed
        # trim's trailing-space strip left "[ ]", which the marker check —
        # which reads the marker with its following space — no longer
        # matched, so the empty checkbox read as a plain bullet "[ ]". The
        # strip keeps a task-list marker's trailing space; the marker reads,
        # and the item stays the empty checkbox develop shows.
        [item] = _ast("- [ ] <!-- todo -->\n")
        assert item.checked is False
        assert _text(item) == ""
        [item] = _ast("- [x] <!-- done -->\n")
        assert item.checked is True
        assert _text(item) == ""

    def test_a_paragraph_holding_only_whitespace_around_a_comment_stays(self):
        # #1625 review: the armed pop removed every whitespace-only run, so a
        # fresh <p> holding only whitespace around the comment — a blank
        # spacer paragraph on develop, as <p> </p> is — ended up empty and
        # wasn't emitted. The trim stands aside when it would empty a freshly-
        # closed <p> (#402's blank-line-spacer rule), and the paragraph keeps
        # its whitespace: a space either side of the comment. Source line breaks
        # around one are the block's edges (#1229): the spacer stays, as one
        # empty paragraph rather than three.
        nodes = html_to_ast("<p> <!-- spacer --> </p>")
        assert [type(n).__name__ for n in nodes] == ["Paragraph"]
        assert _text(nodes[0]) == "  "
        nodes = html_to_ast("<p>\n<!-- x -->\n</p>")
        assert [type(n).__name__ for n in nodes] == ["Paragraph"]
        assert _text(nodes[0]) == ""
        # The pop still trims a fresh <p>'s padding when the paragraph has
        # real content before it.
        nodes = html_to_ast("<p>a\n<!-- x -->\n</p>")
        assert [type(n).__name__ for n in nodes] == ["Paragraph"]
        assert _text(nodes[0]) == "a"

    def test_a_styled_run_keeps_its_authored_trailing_space_across_the_boundary(self):
        # #1703: the armed trailing-space strip reached the segment's last run
        # whatever flushed it, so a code or link run an inline end tag had
        # already flushed before the boundary lost the trailing space it was
        # authored with — `- `a ` ` read as code "a" — where develop before
        # #1625 kept it. The strip now reaches only the run the arming flush
        # isolated at the boundary, and an arm that saw an empty buffer — the
        # flush at `</code>` already ended that text — strips nothing.
        nodes = html_to_ast("<ul>\n<li><p><code>a </code></p>\n</li>\n</ul>\n")
        [item] = nodes
        (run,) = item.runs
        assert run.text == "a "
        assert run.font_family == "Courier New"
        nodes = html_to_ast('<ul>\n<li><p><a href="u">link </a></p>\n</li>\n</ul>\n')
        [item] = nodes
        (run,) = item.runs
        assert run.text == "link "
        assert run.link_url == "u"

    def test_text_after_the_boundary_keeps_its_trailing_space(self):
        # #1703: `a <!-- c -->b ` kept both authored edges before #1625; the
        # armed strip reached the segment's last run — "b ", which the arm
        # never touched — and cut it to "b". Only the run the arming flush
        # put at the boundary is ever stripped now, and `item ` before a
        # comment still loses its padding edge (the test above this one).
        nodes = html_to_ast("<p>a <!-- c -->b </p>\n")
        assert [type(n).__name__ for n in nodes] == ["Paragraph"]
        assert _text(nodes[0]) == "a b "
        # The same for a code run the comment directly follows: its trailing
        # space is authored, not padding after the boundary.
        nodes = html_to_ast("<p><code>a </code><!-- x --></p>\n")
        assert _text(nodes[0]) == "a "

    def test_an_empty_task_item_with_a_break_before_the_comment_keeps_its_checkbox(self):
        # #1703: the armed line-break trim ran before the marker exception, so
        # "[ ] \n" trimmed to "[ ]" — the marker check reads the marker with
        # its following space, and the empty checkbox read as a plain bullet.
        # The trim now keeps a task-list marker's space before the break, and
        # reads the parser's marker constants rather than its own literals.
        [item] = html_to_ast("<li>[ ] \n<!-- todo -->\n</li>\n")
        assert item.checked is False
        assert _text(item) == ""
        [item] = html_to_ast("<li>[x] \n<!-- done -->\n</li>\n")
        assert item.checked is True
        assert _text(item) == ""

    def test_a_whitespace_only_first_paragraph_does_not_swallow_next(self):
        # #1703: a loose item's first transparent <p> held only whitespace,
        # which the arming flush left in the run buffer — its all-whitespace
        # wait — so the second <p> still saw a fresh item and stayed
        # transparent too: the item swallowed the next paragraph's text.
        # The segment now counts its transparent paragraphs, and a second
        # one interrupts the item, as any paragraph after real text always
        # has. Before #1625 the item stayed empty and "b" was a paragraph
        # inside it.
        nodes = html_to_ast("<li><p> </p>\n<p>b</p></li>\n")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "Paragraph"]
        assert _text(nodes[0]) == ""
        assert _text(nodes[1]) == "b"
        # A heading reads the same way: after the item's first paragraph it
        # is a block of its own, not the item's own bulleted heading text.
        nodes = html_to_ast("<li><p> </p>\n<h3>T</h3></li>\n")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "Heading"]
        assert _text(nodes[0]) == ""
        assert nodes[1].level == 3
        assert _text(nodes[1]) == "T"

    def test_the_armed_trim_strips_a_trailing_space_from_the_last_kept_run(self):
        # #1625 review: "item " ends in whitespace, so the arm's flush put it
        # in pending runs on its own, and neither the pop (whitespace-only
        # runs) nor the line-break trim (an edge holding a break) reached its
        # trailing space — the item read "item " where develop reads "item".
        # The trim strips the trailing formatting whitespace of the run the
        # arming flush isolated at the boundary, and of a run the arm left in
        # the buffer when its whitespace grew after the boundary (#1703); an
        # authored "&nbsp;" beside the comment still isn't ASCII formatting
        # whitespace and stays.
        md = "- item <!-- markdownlint-disable-line -->\n  - x\n"
        assert _outline(md) == [("UL", 0, "item"), ("UL", 1, "x")]
        nodes = html_to_ast("<ul><li><p>a</p> </li></ul>")
        assert [_text(n) for n in nodes] == ["a"]
        md = "- item\u00a0<!-- x -->\n  - x\n"
        assert _outline(md) == [("UL", 0, "item\u00a0"), ("UL", 1, "x")]

    # #1710: text after the boundary disarms the trim, so an authored edge after
    # it stays (v0.9.6's output); a second boundary keeps the first one's edge
    # run; the task-marker space is kept only where the marker check runs.

    def test_a_code_run_after_a_comment_keeps_its_trailing_space(self):
        # With no space between the text and the comment, the arm's shared flag
        # stayed set past the flush at <code> and the strip reached the code run.
        nodes = html_to_ast("<p>x<!-- c --><code>a </code></p>")
        assert [(r.text, r.font_family) for r in nodes[0].runs] == [
            ("x", None),
            ("a ", "Courier New"),
        ]

    def test_a_link_run_after_a_comment_keeps_its_trailing_space(self):
        nodes = html_to_ast('<p>x<!-- c --><a href="https://e.com">link </a></p>')
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [
            ("x", None),
            ("link ", "https://e.com"),
        ]

    def test_text_joined_to_a_comment_keeps_its_trailing_space(self):
        nodes = html_to_ast("<p>a<!-- c -->b </p>")
        assert _text(nodes[0]) == "ab "

    def test_an_image_after_a_comment_keeps_the_items_edges_but_not_its_break(self):
        # An image is content too, so the authored edges after it stay; the
        # source line break that ends the item still goes (PR #1726 QA round 1).
        [item] = html_to_ast('<ul><li>x<!-- c --><img src="https://e.com/i.png"> \n</li></ul>')
        assert [getattr(r, "text", None) for r in item.runs] == ["x", None]

    @pytest.mark.parametrize(
        ("html", "texts"),
        [
            ("<ul><li>a <!-- x --><code>b</code>\n</li></ul>", ["a ", "b"]),
            ("<ul><li><!-- c -->x\n</li></ul>", ["x"]),
            ("<h2><!-- c -->x\n</h2>", ["x"]),
            ("<p><!-- c -->x\n</p>", ["x"]),
        ],
    )
    def test_content_after_a_comment_still_loses_the_final_source_break(self, html, texts):
        # PR #1726 QA round 1: once content followed the comment the trim was
        # off, and the "\n" before the close stayed in the last run, an empty
        # bullet in a Doc. Authored spaces after the comment stay; the break goes.
        [node] = html_to_ast(html)
        assert [r.text for r in node.runs] == texts

    def test_a_checkbox_after_a_comment_with_a_final_break_still_reads(self):
        [item] = html_to_ast("<ul><li><!-- c -->[ ]\n</li></ul>")
        assert item.checked is False
        assert _text(item) == ""

    def test_markdown_item_opening_with_a_comment_draws_no_empty_bullet(self):
        # PR #1726 QA round 1: `- <!-- c -->x` renders `<li>\n<!-- c -->x\n</li>`,
        # and the Doc read "", "x", "", "y".
        assert _outline("- <!-- c -->x\n- y\n") == [("UL", 0, "x"), ("UL", 0, "y")]

    @pytest.mark.parametrize(
        "md",
        ["- <!-- c -->\n  item\n", "- <script>a()</script>\n  item\n"],
    )
    def test_line_breaks_around_a_leading_hidden_block_draw_no_empty_bullets(self, md):
        # PR #1726 QA round 1: the breaks on either side of a hidden block that
        # opens an item stayed at the front of its text, two empty bullets.
        assert _outline(md) == [("UL", 0, "item")]

    @pytest.mark.parametrize(
        "md",
        [
            "- <!-- c -->\n  **x**\n- z\n",
            "- <!-- c -->\n  `x`\n- z\n",
            "- <!-- c -->\n  [x](https://e.com)\n- z\n",
        ],
    )
    def test_an_inline_tag_after_a_leading_comment_draws_no_empty_bullets(self, md):
        # PR #1726 QA round 2: the inline tag's start flushed the breaks around
        # the comment into a run of their own, which the leading trim in
        # handle_data never saw: the Doc read "", "", "x", "z".
        assert _outline(md) == [("UL", 0, "x"), ("UL", 0, "z")]

    def test_an_image_after_a_leading_comment_draws_no_empty_bullets(self):
        nodes = _ast("- <!-- c -->\n  ![a](https://e.com/i.png)\n- z\n")
        assert [type(r).__name__ for r in nodes[0].runs] == ["Image"]
        assert _text(nodes[1]) == "z"

    def test_a_no_break_space_after_a_leading_comment_and_inline_tag_stays(self):
        [node] = html_to_ast("<p>\n<!-- c -->\n&nbsp;<b>x</b></p>")
        assert [r.text for r in node.runs] == ["\u00a0", "x"]

    @pytest.mark.parametrize(
        "html",
        [
            "<ul><li>\n<!-- c -->\n<br>x</li></ul>",
            "<ul><li>\n<!-- c --><br>x</li></ul>",
            "<ul><li>\n<!-- c -->\n<b><br>x</b></li></ul>",
        ],
    )
    def test_a_line_break_after_a_leading_comment_keeps_only_its_own_break(self, html):
        # PR #1726 QA round 3: the drop ran before text and images but not a
        # <br>, so the source breaks in front of it stayed: "", "", "\vx" in a
        # Doc. It now runs once at the flush, whatever the first content is;
        # the <br>'s own "\v" is authored and stays.
        [item] = html_to_ast(html)
        assert _text(item) == "\vx"

    def test_markdown_line_break_after_a_leading_comment_draws_no_empty_bullets(self):
        nodes = _ast("- <!-- c -->\n  <br>x\n- z\n")
        assert [_text(n) for n in nodes] == ["\vx", "z"]

    def test_an_item_holding_only_a_comment_and_a_sublist_stays_an_empty_bullet(self):
        nodes = html_to_ast("<ul><li>\n<!-- c -->\n<ul><li>s</li></ul></li></ul>")
        assert [(type(n).__name__, _text(n)) for n in nodes] == [
            ("BulletItem", ""),
            ("BulletItem", "s"),
        ]

    def test_a_checkbox_after_a_leading_comment_still_reads(self):
        [item] = html_to_ast("<ul><li>\n<!-- c -->\n[ ] task</li></ul>")
        assert item.checked is False
        assert _text(item) == "task"

    def test_an_authored_space_after_a_leading_comment_stays(self):
        # No line break: the space is authored, not source formatting, and a
        # no-break space never counts as formatting whitespace (#444).
        [node] = html_to_ast("<p><!-- c --> x</p>")
        assert _text(node) == " x"
        [node] = html_to_ast("<p>\n<!-- c -->\n\u00a0x</p>")
        assert _text(node) == "\u00a0x"

    def test_a_loose_item_opening_with_a_comment_keeps_its_code_runs_space(self):
        # The shared flag was set on the "\n" padding the transparent <p> then
        # dropped, and reached the paragraph's code run.
        [item] = html_to_ast("<ul><li>\n<!-- x -->\n<p><code>a </code></p>\n</li></ul>")
        assert [(r.text, r.font_family) for r in item.runs] == [("a ", "Courier New")]

    def test_a_second_comment_keeps_the_first_ones_edge_run(self):
        # The second arm flushed the " " between the comments and made it the
        # edge run, so "item " kept its padding space.
        nodes = html_to_ast("<ul><li>item <!-- a --> <!-- b --><ul><li>s</li></ul></li></ul>")
        assert [_text(n) for n in nodes] == ["item", "s"]

    def test_text_between_two_comments_loses_only_the_later_padding(self):
        nodes = html_to_ast("<ul><li>item <!-- a -->b<!-- c --> <ul><li>s</li></ul></li></ul>")
        assert [_text(n) for n in nodes] == ["item b", "s"]

    @pytest.mark.parametrize(
        ("html", "kind"),
        [
            ("<p>[ ]\n<!-- c --></p>", "Paragraph"),
            ("<h2>[x]\n<!-- c --></h2>", "Heading"),
        ],
    )
    def test_a_checkbox_outside_a_list_item_gains_no_space(self, html, kind):
        [node] = html_to_ast(html)
        assert type(node).__name__ == kind
        assert _text(node) in ("[ ]", "[x]")

    def test_a_checkbox_in_a_resumed_item_segment_gains_no_space(self):
        # A resumed segment is a paragraph inside the item, where `[ ]` is text.
        nodes = html_to_ast("<ul><li>a\n<ul><li>s</li></ul>\n[ ]\n<!-- d -->\n</li></ul>")
        assert [type(n).__name__ for n in nodes] == ["BulletItem", "BulletItem", "Paragraph"]
        assert _text(nodes[2]) == "[ ]"

    def test_a_checkbox_before_a_comment_still_reads_in_its_item(self):
        [item] = html_to_ast("<ul><li>[ ]\n<!-- c --></li></ul>")
        assert item.checked is False
        assert _text(item) == ""


class TestLooseListsAfter1164:
    """With #1164 in, CommonMark's loose lists (`<li><p>…</p></li>`) keep their bullets
    (#1111), and a block inside a numbered item leaves the parser's one `<ol>` intact."""

    def test_blank_line_between_items_keeps_every_bullet(self):
        assert _outline("- a\n- b\n\n- c\n- d\n") == [("UL", 0, t) for t in "abcd"]

    def test_loose_numbered_list_keeps_every_number(self):
        assert _outline("1. a\n2. b\n\n3. c\n") == [("OL", 0, t) for t in "abc"]

    def test_indented_paragraph_under_item_keeps_the_bullet(self):
        assert _outline("- a\n\n  more a\n- b\n") == [
            ("UL", 0, "a"),
            ("P", 0, "more a"),
            ("UL", 0, "b"),
        ]

    def test_rule_in_loose_item_keeps_the_bullets(self):
        assert _outline("- a\n\n  ---\n- b\n") == [("UL", 0, "a"), ("P", 0, ""), ("UL", 0, "b")]

    @pytest.mark.parametrize(
        "md",
        [
            "1. one\n\n       code\n\n2. two\n3. three\n",
            "1. one\n\n   ```\n   code\n   ```\n\n2. two\n3. three\n",
            "1. one\n   ```\n   code\n   ```\n2. two\n3. three\n",
        ],
        ids=["indented", "fenced-loose", "fenced-tight"],
    )
    def test_code_in_numbered_item_keeps_one_list(self, md):
        html = _md_to_html(md)
        assert html.count("<ol") == 1 and "start=" not in html
        nodes = _ast(md)
        assert _outline(md) == [
            ("OL", 0, "one"),
            ("P", 0, "code"),
            ("OL", 0, "two"),
            ("OL", 0, "three"),
        ]
        assert all(r.font_family == "Courier New" for r in nodes[1].runs if isinstance(r, Run))


class TestFrontMatter:
    """Plan rule D3 (#1173): leading YAML front matter isn't shown."""

    @pytest.mark.parametrize("fixture", ["ds-14-front-matter.md", "ds-16-front-matter-lists.md"])
    def test_fixture_starts_with_its_heading(self, fixture):
        md = (
            Path(__file__).parent / "../docs/qa/fixtures/md/syntax/docstart" / fixture
        ).read_text()
        assert _outline(md) == [("H", 1, "Body heading"), ("P", 0, "Body text.")]

    def test_crlf_front_matter(self):
        md = "---\r\ntitle: x\r\n---\r\n\r\n# Body\r\n"
        assert _outline(md) == [("H", 1, "Body")]

    def test_rule_and_setext_heading_unchanged(self):
        assert _md_to_html("---\nSome text\n---\n") == "<hr />\n<h2>Some text</h2>\n"


def _inserted_text(md: str) -> str:
    requests, _ = ast_to_requests(_ast(md))
    return "".join(r["insertText"]["text"] for r in requests if "insertText" in r)


class TestLineBreaks:
    """A soft break is a space, a hard break or <br> a "\\v" (#1230: #1093, #1117,
    #1091)."""

    def test_soft_break_joins_the_paragraph(self):
        # #1093's repro, C10.
        md = "The team agreed to ship the\nindexing service on Friday.\n"
        assert _outline(md) == [("P", 0, "The team agreed to ship the indexing service on Friday.")]
        assert _inserted_text(md) == "The team agreed to ship the indexing service on Friday.\n"

    def test_soft_break_in_a_list_item_stays_in_the_item(self):
        # #1093's r08 repro: the continuation line was its own item.
        md = (
            "1. **The first week matters most.** New hires who had a buddy\n"
            "   were 2.3x more likely.\n"
            "2. Next\n"
        )
        assert _outline(md) == [
            (
                "OL",
                0,
                "The first week matters most. New hires who had a buddy were 2.3x more likely.",
            ),
            ("OL", 0, "Next"),
        ]

    def test_soft_break_in_a_quote_and_a_heading(self):
        assert _outline("> one\n> two\n") == [("P", 1, "one two")]
        assert _outline("Title\nmore\n=====\n") == [("H", 1, "Title more")]

    def test_soft_break_keeps_each_runs_style(self):
        nodes = _ast("a **bold\nword** c\n")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [
            ("a ", None),
            ("bold word", True),
            (" c", None),
        ]

    def test_soft_break_after_an_image(self):
        # Aziz's AJ-009: the text after an image started a new paragraph.
        nodes = _ast("![x](https://example.com/a.png)\nafter image\n")
        assert isinstance(nodes[0].runs[0], Image)
        assert _text(nodes[0]) == " after image"

    @pytest.mark.parametrize("md", ["a  \nb\n", "a\\\nb\n", "a<br>b\n", "a<br>\nb\n"])
    def test_hard_break_is_a_line_break_in_one_paragraph(self, md):
        # #1117's BR-02/HT-03 and #1091.
        assert _outline(md) == [("P", 0, "a\vb")]
        assert _inserted_text(md) == "a\vb\n"

    def test_br_in_a_heading_and_a_list_item(self):
        assert _outline("# a<br>b\n") == [("H", 1, "a\vb")]
        assert _outline("- a  \n  b\n- c\n") == [("UL", 0, "a\vb"), ("UL", 0, "c")]

    def test_html_whitespace_around_a_line_break_collapses(self):
        nodes = html_to_ast("<p>a \n   b\n  <br>\n  c</p>")
        assert _text(nodes[0]) == "a b\vc"

    def test_stretch_across_runs_becomes_one_space_in_the_first(self):
        nodes = html_to_ast("<p><b>a \n</b>\n c</p>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("a ", True), ("c", None)]

    def test_authored_nbsp_stays(self):
        nodes = html_to_ast("<p>a\n&nbsp;\nb</p>")
        assert _text(nodes[0]) == "a \xa0 b"

    def test_code_block_keeps_its_line_breaks(self):
        assert _text(_ast("```\na\nb\n```\n")[0]) == "a\nb"
        assert _text(html_to_ast("<pre>a<br>b</pre>")[0]) == "a\nb"

    def test_inline_code_soft_break_is_a_space(self):
        assert _text(html_to_ast("<p><code>a\nb</code></p>")[0]) == "a b"

    def test_cells_are_left_alone(self):
        # #1221 owns these; a block's own edges are #1229's (TestBlockEdgeLineBreaks).
        table = html_to_ast("<table><tr><td>a\nb</td></tr></table>")[0]
        cell_runs = [r for r in table.rows[0].cells[0].children if isinstance(r, Run)]
        assert "".join(r.text for r in cell_runs) == "a\nb"

    def test_input_runs_are_not_changed(self):
        runs: list = [Run(text="a\nb")]
        assert _collapse_soft_breaks(runs)[0].text == "a b"
        assert runs[0].text == "a\nb"

    def test_exported_line_break_round_trips(self):
        # get_doc_as_markdown writes a Docs line break as <br> (#1057); writing that
        # back gives one paragraph again, not two (#1091).
        run = {"textRun": {"content": "a\vb\n", "textStyle": {}}}
        doc = {"body": {"content": [{"paragraph": {"elements": [run]}}]}}
        md = ast_to_markdown(document_to_ast(doc))
        assert _inserted_text(md) == "a\vb\n"


def _html_inserted_text(html: str) -> str:
    requests, _ = ast_to_requests(html_to_ast(html))
    return "".join(r["insertText"]["text"] for r in requests if "insertText" in r)


class TestLineBreakQaRound1:
    """PR #1356 QA round 1."""

    @pytest.mark.parametrize(
        "html",
        [
            "<ul><li>a<ul><li>b</li></ul><br></li><li>c</li></ul>",
            "<ul><li>a<ul><li>b</li></ul>\n<br>\n</li><li>c</li></ul>",
        ],
    )
    def test_br_after_a_nested_list_is_one_empty_line(self, html):
        # Finding 1, as corrected in round 3: a browser draws one line for a segment
        # holding a single <br> (Chromium-measured), so one empty paragraph in the item.
        nodes = html_to_ast(html)
        assert [type(n).__name__ for n in nodes] == [
            "BulletItem",
            "BulletItem",
            "Paragraph",
            "BulletItem",
        ]
        assert nodes[2].runs == [] and nodes[2].list_depth == 0
        assert _html_inserted_text(html) == "a\n\tb\n\nc\n"

    def test_two_brs_after_a_nested_list_are_two_lines(self):
        html = "<ul><li>a<ul><li>b</li></ul><br><br></li><li>c</li></ul>"
        assert _html_inserted_text(html) == "a\n\tb\n\v\nc\n"

    def test_br_after_a_table_is_one_empty_line(self):
        nodes = html_to_ast("<p>a<table><tr><td>x</td></tr></table><br></p>")
        assert [type(n).__name__ for n in nodes] == ["Paragraph", "Table", "Paragraph"]
        assert nodes[2].runs == []

    @pytest.mark.parametrize(
        ("html", "text"),
        [
            ("<p>text<br></p>", "text"),
            ("<p>text<br>\n</p>", "text"),  # and the source edge after it (#1229)
            ("<h1>Title<br></h1>", "Title"),
            ("<ul><li>item<br></li></ul>", "item"),
            ("<p>a<br><br></p>", "a\v"),
            ("<p>a<br><b> </b></p>", "a "),
        ],
    )
    def test_final_br_draws_no_line(self, html, text):
        # Finding 2: a browser draws nothing for a <br> ending a block.
        assert _text(html_to_ast(html)[0]) == text

    @pytest.mark.parametrize("html", ["<p><br></p>", "<p>\n<br>\n</p>"])
    def test_br_only_paragraph_is_one_empty_line(self, html):
        nodes = html_to_ast(html)
        assert len(nodes) == 1 and isinstance(nodes[0], Paragraph) and nodes[0].runs == []
        assert _html_inserted_text(html) == "\n"

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            ("<h2><br></h2><p>x</p>", "\nx\n"),
            ("<h2><br><br></h2><p>x</p>", "\v\nx\n"),
            ("<ul><li><br></li></ul>", "\n"),
            ("<ul><li><br><br></li></ul>", "\v\n"),
            ("<ol><li><p><br><br></p></li></ol>", "\v\n"),
        ],
    )
    def test_br_only_heading_and_item_keep_their_lines(self, html, inserted):
        # Round 3, findings 2 and 3: "\v" is content, though str.strip() strips it.
        assert _html_inserted_text(html) == inserted

    def test_br_only_heading_is_a_heading(self):
        nodes = html_to_ast("<h2><br><br></h2>")
        assert isinstance(nodes[0], Heading) and _text(nodes[0]) == "\v"

    def test_nbsp_only_heading_is_still_dropped(self):
        # PR #441: no <br>, so no line to keep.
        assert html_to_ast("<h1>&nbsp;</h1><p>x</p>") == html_to_ast("<p>x</p>")

    def test_authored_vertical_tab_at_the_end_stays(self):
        # Only a <br>'s break is dropped; a typed "\v" is content (PR #772).
        assert _text(html_to_ast("<p>a\x0b</p>")[0]) == "a\x0b"
        assert _text(html_to_ast("<p>a<br>\x0b</p>")[0]) == "a\v\x0b"

    def test_br_then_image_keeps_its_break(self):
        nodes = html_to_ast('<p>a<br><img src="https://example.com/i.png"></p>')
        assert _text(nodes[0]) == "a\v"
        assert isinstance(nodes[0].runs[-1], Image)

    def test_long_space_run_is_linear(self):
        # Finding 3: the regex backtracked quadratically.
        text = "a" + " " * 200000 + "b\nc"
        start = time.perf_counter()
        assert _collapse_soft_breaks([Run(text=text)])[0].text == text[:-2] + " c"
        assert time.perf_counter() - start < 0.5

    def test_many_runs_is_linear(self):
        # Finding 4: every run scanned every edit.
        runs: list = [Run(text=f"w{i}\n", bold=bool(i % 2) or None) for i in range(30000)]
        runs.append(Run(text="end"))
        start = time.perf_counter()
        result = _collapse_soft_breaks(runs)
        assert time.perf_counter() - start < 1.0
        assert result[0].text == "w0 " and result[-1].text == "end"

    def test_bare_text_keeps_its_lines(self):
        # Finding 6: text sent with no tags is plain lines, not HTML to reflow.
        assert _html_inserted_text("Line one\nLine two\nLine three") == (
            "Line one\nLine two\nLine three\n"
        )

    def test_bare_text_resumed_after_a_list_keeps_its_lines(self):
        html = "Intro\n<ul><li>x</li></ul>\nLine two\nLine three"
        assert _html_inserted_text(html).endswith("Line two\nLine three\n")

    @pytest.mark.parametrize(("brs", "text"), [(2, "\v"), (3, "\v\v")])
    def test_several_brs_keep_all_but_the_last(self, brs, text):
        # PR #1356 QA round 2, finding 1: "\v" passed str.strip() as empty.
        html = "<p>" + "<br>" * brs + "</p>"
        assert _text(html_to_ast(html)[0]) == text
        assert _html_inserted_text(html) == text + "\n"

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            ("Line one<br>\nLine two", "Line one\nLine two\n"),
            # Bare text keeps its own spaces, as before this PR.
            ("Line one<br>  \n  Line two", "Line one  \n  Line two\n"),
            ("Line <b>one<br></b>\nLine two", "Line one\nLine two\n"),
            ("Line one<br><br>\nLine two", "Line one\v\nLine two\n"),
            ("Line one<br>Line two\nLine three", "Line one\vLine two\nLine three\n"),
        ],
    )
    def test_bare_text_br_before_a_line_break_draws_no_line(self, html, inserted):
        # Finding 2: the "\v" ending a bare-text line was an extra empty line.
        assert _html_inserted_text(html) == inserted

    def test_bare_text_authored_vertical_tab_before_a_line_break_stays(self):
        assert _html_inserted_text("a\x0b\nb") == "a\x0b\nb\n"

    def test_text_in_tags_still_collapses(self):
        assert _html_inserted_text("<p>Line one\nLine two</p>") == "Line one Line two\n"


class TestMarkdownItPy43:
    """Behavior that needs markdown-it-py 4.3.0, the floor in pyproject.toml (#1596).
    Under 4.2.0 each of these lost content."""

    def test_comment_with_a_blank_line_in_an_item_hides_only_itself(self):
        # 4.2.0 ended the comment at the blank line and escaped its "-->", so
        # html_to_ast saw an unclosed "<!--" and dropped the rest of the document.
        md = "- a\n  <!-- c\n\n  - hidden\n  -->\n  - b\n- after\n"
        assert _outline(md) == [("UL", 0, "a"), ("UL", 1, "b"), ("UL", 0, "after")]

    def test_pre_with_a_blank_line_in_an_item_stays_one_block(self):
        md = "- a\n  <pre>\n  x\n\n  - y\n  </pre>\n- b\n"
        html = _md_to_html(md)
        assert "<pre>\nx\n\n- y\n</pre>" in html
        assert "&lt;/pre&gt;" not in html

    @pytest.mark.parametrize(
        ("md", "alt"),
        [
            ("![a \\* b](x.png)", "a * b"),
            ("![a &amp; b &copy;](x.png)", "a & b ©"),
            ("![see `code` here](x.png)", "see code here"),
            ("![line\\\nbreak](x.png)", "line\nbreak"),
            # A spaced destination (_spaced_image_rule) gets the same alt text.
            ("![a \\* `c` &amp;](./Screen Shot.png)", "a * c &"),
        ],
    )
    def test_image_alt_keeps_escapes_entities_code_and_breaks(self, md, alt):
        # The alt is the fallback text for an image Docs can't embed (#1099); 4.2.0
        # dropped each of these from it.
        images = [r for r in _ast(md)[0].runs if isinstance(r, Image)]
        assert [i.alt for i in images] == [alt]

    @pytest.mark.parametrize(
        ("md", "item_text"),
        [
            # A header row ending in a character CommonMark's trim keeps.
            (
                "- item\n| a | b |\x85\n|---|---|\n| c | d |\n",
                "item | a | b |\x85 |---|---| | c | d |",
            ),
            (
                "- item\n| a | b |\x1f\n|---|---|\n| c | d |\n",
                "item | a | b |\x1f |---|---| | c | d |",
            ),
            # A delimiter row ending in one, which already disagreed under 4.2.0.
            (
                "- item\n| a | b |\n|---|---|\x85\n| c | d |\n",
                "item | a | b | |---|---|\x85 | c | d |",
            ),
        ],
    )
    def test_row_ending_where_markdown_it_keeps_it_is_not_a_table(self, md, item_text):
        # 4.3.0 trims table rows with CommonMark's whitespace set, which keeps
        # U+0085 and U+001C-U+001F, so a row ending in one is plain text. D2 trimmed
        # with Python's set, put its blank line before the rows anyway and ended the
        # list — for text markdown-it then read as the item's lazy continuation.
        assert _preprocess(md) == md
        assert _outline(md) == [("UL", 0, item_text)]

    def test_row_starting_where_markdown_it_keeps_it_opens_a_table(self):
        # The same set read the other way: a row starting in U+0085 opens a table
        # for markdown-it (Python's \S said no), so D2 separates it as one.
        md = "- item\n\x85| a | b\n|-|-|-|\n| c | d |\n"
        assert _outline(md) == [("UL", 0, "item"), ("TABLE", 2, "")]


class TestBlockEdgeLineBreaks:
    """#1229: a source line break at a block's start or end, with the indentation
    around it, is layout a browser doesn't show; left in the block's text, each one
    reached the Docs API as a paragraph break, an empty paragraph."""

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            # The issue's three rows.
            ("<p>a\n</p><p>b</p>", "a\nb\n"),
            ("<p>\n  Hello\n</p>\n<p>World</p>", "Hello\nWorld\n"),
            ("<h1>\n  Title\n</h1>", "Title\n"),
            # A list item's edge was an empty bullet (seen live on PR #1715's QA).
            ("<ul><li>a\n</li></ul>", "a\n"),
            ("<ul>\n  <li>\n    a\n  </li>\n  <li>\n    b\n  </li>\n</ul>", "a\nb\n"),
            ("<ol>\n<li>\n<p>a</p>\n</li>\n</ol>", "a\n"),
            # A quote and a named-style block.
            ("<blockquote>\n  <p>\n    q\n  </p>\n</blockquote>", "q\n"),
            ('<p data-style="TITLE">\n  T\n</p>', "T\n"),
            # A resumed segment's end: the text after a nested list.
            ("<ul><li>a<ul><li>b</li></ul>\n  tail\n</li></ul>", "a\n\tb\ntail\n"),
        ],
    )
    def test_edge_line_breaks_insert_no_empty_paragraph(self, html, inserted):
        assert _html_inserted_text(html) == inserted

    def test_kits_task_list_row(self):
        # The issue comment's row: "[x]" with nothing after it is literal text, as
        # #1699 reads it, and its trailing line break no longer adds a bullet.
        nodes = html_to_ast("<ul><li>[x]\n</li><li>[ ]\ntask</li></ul>")
        assert [(type(n).__name__, _text(n)) for n in nodes] == [
            ("BulletItem", "[x]"),
            ("BulletItem", "task"),
        ]
        assert nodes[1].checked is False

    def test_an_empty_task_item_keeps_its_marker(self):
        # The marker is read before the edges go, so "[ ] \n" is still an empty
        # unchecked item, not the literal text "[ ]".
        nodes = html_to_ast("<ul><li>[ ] \n</li></ul>")
        assert len(nodes) == 1 and nodes[0].checked is False and _text(nodes[0]) == ""

    def test_an_edge_spanning_inline_tags_goes_whole(self):
        # An inline tag flushes the text before it into a run of its own, so the
        # edge is read across runs.
        nodes = html_to_ast("<h2>\n  <a href='https://x.test'>link</a>\n</h2>")
        assert [(r.text, r.link_url) for r in nodes[0].runs] == [("link", "https://x.test")]
        nodes = html_to_ast("<p>a\n<b>\n bold\n</b>\n</p>")
        assert [(r.text, r.bold) for r in nodes[0].runs] == [("a ", None), ("bold", True)]

    def test_an_image_is_content(self):
        nodes = html_to_ast("<p>\n <img src='https://x.test/a.png'>\n</p>")
        assert [type(r).__name__ for r in nodes[0].runs] == ["Image"]

    def test_a_final_br_and_the_source_line_break_after_it_both_go(self):
        assert _html_inserted_text("<p>a<br>\n</p>") == "a\n"

    def test_a_leading_br_stays(self):
        # A <br> first in a block draws a line in a browser; only the source line
        # break before it goes.
        assert _text(html_to_ast("<p>\n<br>a</p>")[0]) == "\va"

    @pytest.mark.parametrize(
        ("html", "text"),
        [
            # An edge holding no line break is the author's.
            ("<p> a </p>", " a "),
            # "&nbsp;" isn't formatting whitespace (#402, #444).
            ("<p>\n&nbsp;x&nbsp;\n</p>", "\xa0x\xa0"),
            ("<p>&nbsp;</p>", "\xa0"),
            ("<p>\n&nbsp;\n</p>", "\xa0"),
        ],
    )
    def test_authored_edges_stay(self, html, text):
        assert _text(html_to_ast(html)[0]) == text

    def test_a_resumed_segments_authored_nbsp_stays(self):
        # #444: an "&nbsp;" after a nested list is the author's, line breaks or not.
        nodes = html_to_ast("<ul><li>a<ul><li>b</li></ul>\n&nbsp;\n</li></ul>")
        assert _text(nodes[-1]) == "\xa0"

    def test_a_whitespace_only_paragraph_is_one_spacer(self):
        # A fresh <p> holding only whitespace is a spacer (#402): `<p>\n</p>` reads
        # as `<p> </p>` does, one empty line, where its "\n" made two.
        assert _html_inserted_text("<p>a</p><p>\n</p><p>b</p>") == "a\n\nb\n"
        # An empty heading or resumed segment is still dropped.
        assert _html_inserted_text("<p>a</p><h1>\n</h1><p>b</p>") == "a\nb\n"

    def test_pre_text_keeps_its_whitespace(self):
        assert _text(html_to_ast("<pre>a\n  b\n</pre>")[0]) == "a\n  b"
        assert _text(html_to_ast("<pre>  code\n\n  more</pre>")[0]) == "  code\n\n  more"

    @pytest.mark.parametrize(
        ("html", "text"),
        [
            # A browser's parser ignores one line break right after <pre>, so
            # pretty-printed code has no empty first line.
            ("<pre>\n  code\n</pre>", "  code"),
            ("<pre>\r\n  code</pre>", "  code"),
            ("<pre>&#10;code</pre>", "code"),
            # Only one: a second is the code's own empty line.
            ("<pre>\n\ncode</pre>", "\ncode"),
            # Only when it's the next token: a tag, comment, processing instruction
            # or declaration first keeps it (PR #1799 QA round 1).
            ("<pre><code>\ncode</code></pre>", "\ncode"),
            ("<pre><!-- c -->\ncode</pre>", "\ncode"),
            ("<pre><?x?>\ncode</pre>", "\ncode"),
            ("<pre><!DOCTYPE x>\ncode</pre>", "\ncode"),
            ("<pre><![CDATA[x]]>\ncode</pre>", "\ncode"),
            # <listing> takes the rule too; <xmp> and <plaintext> parse as <pre>
            # but keep the line break, as a browser does (PR #1799 QA round 1).
            ("<listing>\ncode</listing>", "code"),
            ("<xmp>\ncode</xmp>", "\ncode"),
            ("<plaintext>\ncode", "\ncode"),
        ],
    )
    def test_pre_drops_the_line_break_right_after_its_start_tag(self, html, text):
        assert _text(html_to_ast(html)[0]) == text
        assert _html_inserted_text(html) == text.replace("\n", "\v") + "\n"

    @pytest.mark.parametrize(
        ("html", "text"),
        [
            ("<pre>\ncode</pre>", "code"),
            ("<pre>\r\ncode</pre>", "code"),
            ("<pre>\n\ncode</pre>", "\ncode"),
            ("<xmp>\ncode</xmp>", "\ncode"),
            ("<pre><b>\ncode</b></pre>", "\ncode"),
        ],
    )
    def test_a_cells_pre_drops_it_too(self, html, text):
        # PR #1799 QA round 1: the body and caption <pre> dropped it, a cell's kept it.
        table = html_to_ast(f"<table><tr><td>{html}</td></tr></table>")[0]
        cell = table.rows[0].cells[0]
        assert "".join(r.text for r in cell.children if isinstance(r, Run)) == text

    @pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
    def test_a_captions_pre_drops_any_line_break_after_it(self, newline):
        # PR #1799 QA round 1: the caption path checked only "\n", so CRLF left "\v".
        html = f"<table><caption><pre>{newline}code</pre></caption><tr><td>x</td></tr></table>"
        assert _text(html_to_ast(html)[0]) == "code"

    @pytest.mark.parametrize(
        ("html", "text"),
        [
            ("<p>\r  Hello\r</p>", "Hello"),
            ("<p>\r\n  Hello\r\n</p>", "Hello"),
            ("<ul><li>a\r</li></ul>", "a"),
        ],
    )
    def test_a_carriage_return_is_a_line_break_at_an_edge(self, html, text):
        # PR #1799 QA round 1: a lone CR, which a browser's parser reads as a line
        # break, was kept with the edge around it.
        assert _text(html_to_ast(html)[0]) == text

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            # PR #1799 QA round 2: a CR inside the text never became a line break, and
            # the Docs API drops a "\r", so its two sides merged ("ab"). html_to_ast
            # normalizes CRLF and CR to LF first, as a browser's input preprocessing
            # does: a soft break in a block, a paragraph break in bare text, the
            # code's own break in a <pre>.
            ("<p>a\rb</p>", "a b\n"),
            ("<p>a\r\nb</p>", "a b\n"),
            ("a\rb", "a\nb\n"),
            ("<pre>a\rb</pre>", "a\vb\n"),
            ("<pre>\r\ra</pre>", "\va\n"),
        ],
    )
    def test_a_carriage_return_inside_the_text_is_a_line_break(self, html, inserted):
        assert _html_inserted_text(html) == inserted

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            ("<p>a&#13;b</p>", "a b\n"),
            ("<p>a&#x0D;b</p>", "a b\n"),
            ("<pre>c&#13;d</pre>", "c d\n"),
            # Not the line break right after <pre>: a CR token isn't one.
            ("<pre>&#13;x</pre>", " x\n"),
            # Two of them failed the whole create_doc with a 400: every position
            # after a CR counted a character the Doc doesn't hold.
            ("<p>a&#13;b</p><pre>c&#13;d</pre><p>end</p>", "a b\nc d\nend\n"),
        ],
    )
    def test_a_cr_reference_is_a_space(self, html, inserted):
        # PR #1799 QA round 3: the input normalization runs before references
        # decode, so a "&#13;" still made a CR, which the Docs API drops. A browser
        # draws it as a space (CSS Text), in <pre> too.
        assert _html_inserted_text(html) == inserted

    def test_a_cr_reference_in_a_cell_is_a_space(self):
        table = html_to_ast("<table><tr><td>a&#13;b</td></tr></table>")[0]
        cell = table.rows[0].cells[0]
        assert "".join(r.text for r in cell.children if isinstance(r, Run)) == "a b"

    @pytest.mark.parametrize(
        ("html", "inserted"),
        [
            # Tagless text is plain lines, not HTML to reflow (PR #1356 QA round 1):
            # a line break inside it, a blank line included, stays a paragraph break.
            ("hello\nworld", "hello\nworld\n"),
            ("a\n\nb", "a\n\nb\n"),
            # Its edges don't: a final line's end, and the break after a tag.
            ("line1\nline2\n", "line1\nline2\n"),
            ("\n\nhello", "hello\n"),
            ("<p>x</p>\nhello\n<p>y</p>", "x\nhello\ny\n"),
            # Only through the edge's last line break: the first line keeps its
            # indentation, as the others do (PR #1799 QA round 1).
            ("<p>x</p>\n  line1\n  line2", "x\n  line1\n  line2\n"),
            ("\n\n  a\n  b\n", "  a\n  b\n"),
        ],
    )
    def test_bare_text_keeps_its_lines_but_not_its_edges(self, html, inserted):
        assert _html_inserted_text(html) == inserted

    def test_input_runs_are_not_changed(self):
        runs: list = [Run(text="\n a"), Run(text="b \n", bold=True)]
        assert [r.text for r in _without_line_break_edges(runs)] == ["a", "b"]
        assert [r.text for r in runs] == ["\n a", "b \n"]

    def test_keep_indent_cuts_at_the_last_line_break_across_runs(self):
        runs: list = [Run(text=" \n"), Run(text="\n  ", bold=True), Run(text="  a\n")]
        kept = _without_line_break_edges(runs, keep_indent=True)
        assert [(r.text, r.bold) for r in kept] == [("  ", True), ("  a", None)]
        assert [r.text for r in _without_line_break_edges(runs)] == ["a"]

    def test_whitespace_only_runs(self):
        assert _without_line_break_edges([Run(text=" \n"), Run(text=" ")]) == []
        runs: list = [Run(text="  ")]
        assert _without_line_break_edges(runs) == runs
