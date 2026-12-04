"""Tests for GitHub/GitLab-style heading-anchor slug resolution (issue #409)."""

from mcp_gee_sweet.tools.docs.anchors import (
    _SLUGIFY_FUNCS,
    _github_style_slugify,
    _gitlab_style_slugify,
    _slugs_with_dedup,
    compute_scheme_slugs,
    resolve_heading_anchor,
)


class TestResolveHeadingAnchor:
    def test_github_style_non_collapsed_hyphens(self):
        # Issue #409's own real-world example: " - " in the heading becomes
        # three literal hyphens in the anchor, not one.
        headings = ["Appendix A - Approved Hashing Algorithms"]
        assert resolve_heading_anchor("#appendix-a---approved-hashing-algorithms", headings) == 0

    def test_github_style_keeps_every_hyphen_of_a_spaced_dash(self):
        # The slugify-level pin of the same shape: the resolver-level test
        # above passes through the fuzzy fallback, which normalizes "- " and
        # "-" alike, so it would still resolve if the scheme collapsed the
        # hyphens (#1579).
        assert _github_style_slugify("A - Approved") == "a---approved"

    def test_gitlab_style_collapsed_hyphens(self):
        headings = ["Appendix A - Approved Hashing Algorithms"]
        assert resolve_heading_anchor("#appendix-a-approved-hashing-algorithms", headings) == 0

    def test_github_style_drops_a_hard_break_no_separator(self):
        # #1357: a heading's stored "\v" hard break (#1230) adds nothing to
        # GitHub's slug — "Heading one<br>heading two" is "heading-oneheading-two",
        # with no hyphen where the break sits.
        headings = ["Heading one\vheading two"]
        assert resolve_heading_anchor("#heading-oneheading-two", headings) == 0

    def test_gitlab_style_keeps_a_hyphen_for_a_hard_break(self):
        # The collapsed GitLab scheme slugifies a heading's stored "\v" break
        # to a single hyphen (#1357), pinned on the scheme's own slug list —
        # resolving "#heading-one-heading-two" would pass even if the scheme
        # dropped the break, because the fuzzy pass resolves the hyphen form
        # anyway (#1460). GitLab's own <br> anchor is separator-free too; the
        # hyphen form is tolerance, not reproduction — see
        # docs/design/heading-anchor-resolution.md.
        headings = ["Heading one\vheading two"]
        gitlab = compute_scheme_slugs(headings)[_SLUGIFY_FUNCS.index(_gitlab_style_slugify)]
        assert gitlab == ["heading-one-heading-two"]

    def test_hard_break_heading_still_matches_right_heading_among_several(self):
        headings = ["Introduction", "Heading one\vheading two", "Appendix"]
        assert resolve_heading_anchor("#heading-oneheading-two", headings) == 1

    def test_hard_break_heading_and_plain_heading_have_distinct_anchors(self):
        # #1357: GitHub's scheme drops the break entirely, so a heading
        # with a hard break and a plain-space heading slug differently, and
        # each anchor must find its own heading — never the other's.
        headings = ["Heading one\vheading two", "Heading one heading two"]
        assert resolve_heading_anchor("#heading-oneheading-two", headings) == 0
        assert resolve_heading_anchor("#heading-one-heading-two", headings) == 1

    def test_leading_hash_is_optional(self):
        headings = ["Overview"]
        assert resolve_heading_anchor("overview", headings) == 0
        assert resolve_heading_anchor("#overview", headings) == 0

    def test_matches_correct_heading_among_several(self):
        headings = ["Introduction", "Appendix A - Approved Hashing Algorithms", "Appendix B"]
        assert resolve_heading_anchor("#appendix-b", headings) == 2

    def test_no_match_returns_none(self):
        headings = ["Introduction", "Appendix A"]
        assert resolve_heading_anchor("#totally-unrelated-slug", headings) is None

    def test_empty_anchor_returns_none(self):
        assert resolve_heading_anchor("#", ["Overview"]) is None
        assert resolve_heading_anchor("", ["Overview"]) is None

    def test_no_headings_returns_none(self):
        assert resolve_heading_anchor("#overview", []) is None

    def test_duplicate_headings_disambiguated_with_numeric_suffix(self):
        headings = ["Notes", "Notes", "Notes"]
        assert resolve_heading_anchor("#notes", headings) == 0
        assert resolve_heading_anchor("#notes-1", headings) == 1
        assert resolve_heading_anchor("#notes-2", headings) == 2

    def test_fuzzy_fallback_matches_reworded_punctuation(self):
        # Anchor slug doesn't exactly match either known scheme's output (e.g.
        # the heading was edited slightly after the source markdown's anchors
        # were generated), but the words are unambiguously the same.
        headings = ["Appendix A: Approved Hashing Algorithms!"]
        assert resolve_heading_anchor("#appendix-a-approved-hashing-algorithms", headings) == 0

    def test_fuzzy_fallback_does_not_guess_when_requested_occurrence_is_missing(self):
        # Only one "Notes and Caveats" heading exists, but the anchor's "-2"
        # suffix claims it's the third duplicate. Resolving to the lone
        # heading anyway would be a guess, not a confirmed match — the
        # anchor's own claimed occurrence doesn't exist, so this must decline
        # rather than silently pick the only candidate.
        headings = ["Notes and Caveats"]
        assert resolve_heading_anchor("#totally-different-notes-and-caveats-2", headings) is None
        assert resolve_heading_anchor("#notes-and-caveats-2", headings) is None

    def test_fuzzy_fallback_does_not_strip_digits_that_are_real_heading_content(self):
        # Regression for a confirmed QA finding: unconditionally treating a
        # trailing "-<digits>" as a dedup suffix let an anchor whose digits
        # were genuine heading wording ("Chapter: 2024 Edition") resolve to a
        # completely different, wrong heading ("Chapter") that only matched
        # once the (real) "2024" was stripped away.
        headings = ["Chapter: 2024 Edition", "Chapter"]
        assert resolve_heading_anchor("#chapter-2024", headings) is None

    def test_fuzzy_fallback_bare_anchor_matches_first_duplicate_occurrence(self):
        # No known scheme matches (reworded with punctuation), but the
        # bare (unsuffixed) anchor should resolve to the FIRST duplicate,
        # matching GitHub/GitLab's own convention that only the second and
        # later occurrences get a numeric suffix.
        headings = ["Notes: extra!", "Notes: extra!", "Notes: extra!"]
        assert resolve_heading_anchor("#notes-extra", headings) == 0

    def test_fuzzy_fallback_suffix_picks_correct_duplicate_occurrence(self):
        headings = ["Notes: extra!", "Notes: extra!", "Notes: extra!"]
        assert resolve_heading_anchor("#notes-extra-1", headings) == 1
        assert resolve_heading_anchor("#notes-extra-2", headings) == 2
        # Only 3 occurrences exist (indices 0-2) — a claimed 4th must not
        # fall back to guessing one of the existing three.
        assert resolve_heading_anchor("#notes-extra-3", headings) is None


class TestPercentEncodedAnchors:
    r"""#1553: a browser's address bar percent-encodes the URL fragment, so
    an anchor copied from GitHub arrives as "#caf%C3%A9" for a "Café"
    heading (or "#cafe%CC%81" — the UTF-8 percent-encoding of the
    decomposed "cafe\u0301"). The literal string matches no slug; the
    resolver retries urllib.parse.unquote(anchor) once the literal anchor
    has failed."""

    def test_percent_encoded_nfc_heading_resolves(self):
        assert resolve_heading_anchor("#caf%C3%A9", ["Café"]) == 0

    def test_percent_encoded_nfd_heading_resolves(self):
        assert resolve_heading_anchor("#cafe%CC%81", ["Cafe\u0301"]) == 0

    def test_percent_encoded_anchor_with_dedup_suffix_resolves(self):
        headings = ["Café", "Café"]
        assert resolve_heading_anchor("#caf%C3%A9", headings) == 0
        assert resolve_heading_anchor("#caf%C3%A9-1", headings) == 1

    def test_percent_decoding_never_rewrites_the_anchor(self):
        # A percent-encoded anchor can never exact-match a slug as written
        # (every scheme strips "%"), so the literal-vs-decoded ordering at
        # the exact match is unobservable and this test can't pin it — the
        # observable ordering claim, decoded-exact over literal-fuzzy, is
        # pinned by test_decoded_exact_match_outranks_a_literal_fuzzy_match
        # (#1579). What this pins instead: the retry is additive — a heading
        # named by the decoded form resolves, and a plain anchor for a heading
        # literally spelled the encoded form's plain reading still resolves
        # too, so the resolver never swapped one for the other.
        headings = ["Café", "Cafe"]
        assert resolve_heading_anchor("#caf%C3%A9", headings) == 0
        assert resolve_heading_anchor("#cafe", headings) == 1

    def test_only_the_literal_form_resolves_a_fuzzy_encoded_reading(self):
        # The other half of what "never rewrites" pins (#1579 item 4, #1633
        # item 2): a heading literally named by the encoded reading — "Caf
        # C3 A9" — resolves through the literal form's fuzzy tokens, and
        # code that replaced the anchor with its decoded form ("café") would
        # return None here, so this case catches the rewrite the test above
        # is named for: its own fixtures resolve under either, since
        # "#caf%C3%A9" exact-matches "Café"'s slug decoded whether the
        # literal form is tried whole or not.
        assert resolve_heading_anchor("#caf%C3%A9", ["Caf C3 A9"]) == 0

    def test_percent_decoding_still_requires_a_real_match(self):
        assert resolve_heading_anchor("#%3F%21", ["Overview"]) is None

    def test_decoded_anchor_does_not_reach_the_fuzzy_match(self):
        # _normalize_tokens keeps only [a-z0-9], so a decoded anchor's
        # non-ASCII letters drop out of the token comparison and only its
        # ASCII words are compared. A stale "#step-1-実行" must not
        # fuzzy-resolve to the first "Step 1" heading: a wrong-section link
        # is worse than none (#1553 review). The exact scheme match still
        # applies to the decoded form — the encoded CJK letters just don't
        # name either heading — on either side of the anchor's own case; the
        # lowercase retries change the ASCII part of the anchor but not the
        # outcome here, since the CJK letters still name no heading (#1677
        # review).
        headings = ["Step 1: 準備", "Step 1: 設定"]
        assert resolve_heading_anchor("#step-1-%E5%AE%9F%E8%A1%8C", headings) is None
        assert resolve_heading_anchor("#Step-1-%E5%AE%9F%E8%A1%8C", headings) is None

    def test_decoded_exact_match_outranks_a_literal_fuzzy_match(self):
        # Both forms get the exact scheme match before the literal fuzzy
        # fallback runs: "#caf%C3%A9" must resolve to the heading its
        # decoded form names exactly ("Café"), not the heading the encoded
        # reading token-matches ("Caf C3 A9") — the order changes the
        # result here, where test_percent_decoding_never_rewrites_the_anchor
        # passes in either order (#1553 review).
        headings = ["Café", "Caf C3 A9"]
        assert resolve_heading_anchor("#caf%C3%A9", headings) == 0

    def test_an_uppercase_percent_encoded_anchor_resolves(self):
        # A browser's address bar percent-encodes the fragment with the
        # character's own case preserved: "#Caf%C3%A9" for a "Café" heading.
        # The decoded form keeps that case, and every scheme slugifies
        # lowercase, so the case-sensitive retry missed the exact match its
        # lowercase form wins; the literal tokens ("caf", "c3", "a9") match
        # nothing either, and the link stripped (#1633).
        assert resolve_heading_anchor("#Caf%C3%A9", ["Café"]) == 0

    def test_a_typed_uppercase_non_ascii_anchor_resolves(self):
        # #1677: the lowercase retry used to run only when percent-decoding
        # changed the anchor, so an anchor typed with its own non-ASCII
        # characters — "#Ελλάδα" for an "Ελλάδα" heading — never got it and
        # stripped, while "#ελλάδα" resolved. The retry now runs for the
        # typed form too; it adds exact matches only, so it still can't
        # resolve a stale anchor ("#Ελλάδα" names no heading here). When
        # the anchor's literal tokens do fuzzy-match some heading, the
        # added exact match can pick a heading that fallback would not
        # have — ASCII or not; see the #1701 tests below.
        assert resolve_heading_anchor("#Ελλάδα", ["Ελλάδα", "x"]) == 0
        assert resolve_heading_anchor("#ελλάδα", ["Ελλάδα", "x"]) == 0
        assert resolve_heading_anchor("#Ελλάδα", ["Step 1"]) is None

    def test_an_uppercase_decoded_anchor_exact_match_outranks_a_fuzzy_one(self):
        # The lowercase retry must not change what an exact match means:
        # "#Caf%C3%A9" resolves to the heading its decoded form names
        # exactly ("Café"), not one the encoded reading token-matches
        # ("Caf C3 A9"), and the decoded form still never reaches the fuzzy
        # match on its own (#1633).
        headings = ["Caf C3 A9", "Café"]
        assert resolve_heading_anchor("#Caf%C3%A9", headings) == 1

    def test_an_uppercase_ascii_anchor_picks_the_exact_match(self):
        # #1701: the lowercase retry applies to ASCII anchors too. The
        # lowercased form's exact match runs before the literal form's
        # fuzzy fallback, so an uppercase ASCII anchor resolves to the
        # heading its lowercase form names — which can be a different
        # heading than the fallback picked before the retry ran (0 here),
        # always the one "#a-b" already gave.
        headings = ["A - B", "A B"]
        assert resolve_heading_anchor("#A-B", headings) == 1
        assert resolve_heading_anchor("#a-b", headings) == 1

    def test_an_uppercase_ascii_anchor_with_a_digit_suffix_exact_matches(self):
        # #1701: the literal "#Pricelist-1" used to fall through to the
        # fuzzy fallback, whose literal tokens — "pricelist", "1" —
        # matched the "Pricelist-1" heading at occurrence 0 (2; the
        # suffix was never read as a duplicate index — that path would
        # have given 1, the second "Pricelist"); the lowercased form now
        # exact-matches the second, as "#pricelist-1" always did.
        headings = ["Pricelist", "Pricelist", "Pricelist-1"]
        assert resolve_heading_anchor("#Pricelist-1", headings) == 1
        assert resolve_heading_anchor("#pricelist-1", headings) == 1

    def test_an_uppercase_ascii_anchor_exact_matches_the_gitlab_slug(self):
        # #1701: "#Cafe" never exact-matched GitHub's slug for "Café"
        # ("café") and the fuzzy tokens didn't match its ASCII letters
        # either, so it stripped; the lowercased form now exact-matches the
        # GitLab scheme's ASCII slug ("cafe"), as "#cafe" always did.
        assert resolve_heading_anchor("#Cafe", ["Café"]) == 0
        assert resolve_heading_anchor("#cafe", ["Café"]) == 0

    def test_a_mixed_anchor_switches_like_an_ascii_one(self):
        # #1701: the switch the lowercase retry can make isn't drawn at
        # ASCII. "#Café"'s literal tokens ("caf") fuzzy-matched "Caf" and
        # resolved there before #1693; the lowercased form's exact match
        # outranks that fallback, so it resolves to "Café", the heading
        # "#café" always named.
        headings = ["Caf", "Café"]
        assert resolve_heading_anchor("#Café", headings) == 1
        assert resolve_heading_anchor("#café", headings) == 1

    def test_a_multiword_mixed_anchor_switches_like_an_ascii_one(self):
        # #1701: the same switch with the anchor's ASCII words on either
        # side of the non-ASCII one: "#Café-Menu"'s tokens ("caf",
        # "menu") fuzzy-matched "Caf Menu" before #1693; the lowercased
        # form's exact match now picks "Café Menu".
        headings = ["Caf Menu", "Café Menu"]
        assert resolve_heading_anchor("#Café-Menu", headings) == 1
        assert resolve_heading_anchor("#café-menu", headings) == 1


class TestComputeSchemeSlugs:
    def test_precomputed_scheme_slugs_match_default_internal_computation(self):
        # A caller resolving several anchors against the same heading list
        # (issue #454) precomputes scheme_slugs once and passes it in on
        # every call — must resolve identically to the default (omitted)
        # path, which recomputes it internally.
        headings = ["Appendix A - Approved Hashing Algorithms", "Notes", "Notes"]
        scheme_slugs = compute_scheme_slugs(headings)

        for anchor in (
            "#appendix-a---approved-hashing-algorithms",
            "#appendix-a-approved-hashing-algorithms",
            "#notes",
            "#notes-1",
            "#totally-unrelated-slug",
        ):
            assert resolve_heading_anchor(anchor, headings, scheme_slugs) == resolve_heading_anchor(
                anchor, headings
            )

    def test_precomputed_scheme_slugs_still_falls_back_to_fuzzy_match(self):
        # A precomputed scheme_slugs miss must still fall through to
        # _fuzzy_match, exactly like the default (recompute-internally) path.
        #
        # "Setup/Installation" genuinely requires the fuzzy fallback: the
        # '/' is stripped by both known slugify schemes with no separator
        # left behind ("setupinstallation", no hyphen), so neither scheme's
        # slug list ever contains "setup-installation" — confirmed directly
        # against _slugs_with_dedup for both schemes before picking this
        # fixture. Only _fuzzy_match's word-token normalization (which
        # treats '/' and '-' as equivalent word breaks) resolves it.
        headings = ["Setup/Installation"]
        scheme_slugs = compute_scheme_slugs(headings)
        assert all("setup-installation" not in slugs for slugs in scheme_slugs)
        assert resolve_heading_anchor("#setup-installation", headings, scheme_slugs) == 0

    def test_stale_scheme_slugs_recomputed_rather_than_trusted(self):
        # scheme_slugs computed against a different (here: shorter) heading
        # list than the one actually passed must not be trusted as-is — a
        # length mismatch means it can't correspond to heading_texts, so
        # it's silently recomputed instead of risking a wrong-index match.
        stale = compute_scheme_slugs(["Old Heading"])
        headings = ["New Heading"]
        assert resolve_heading_anchor("#new-heading", headings, stale) == resolve_heading_anchor(
            "#new-heading", headings
        )


class TestGithubSchemeStripsOtherWhitespace:
    r"""#1460: the GitHub scheme hyphenated every whitespace run, where GitHub's
    own anchor (github-slugger) strips a tab, an NBSP and a heading's "<br>"
    break with no hyphen at all, so a "#pricelist" link to a heading written
    "Price\xa0List" — HTML input with `&nbsp;` — resolved to nothing."""

    def test_nbsp_and_tab_slug_separator_free(self):
        # Checked against github-slugger master: its disallowed-character regex
        # removes \t (\0-\x1F) and \xa0 (\xA0-\xA9), so GitHub's real
        # anchor for both is "pricelist".
        assert _github_style_slugify("Price\xa0List") == "pricelist"
        assert _github_style_slugify("Price\tList") == "pricelist"

    def test_issue_repro_resolves_the_nbsp_heading(self):
        assert resolve_heading_anchor("#pricelist", ["Price\xa0List"]) == 0

    def test_space_runs_still_become_matching_hyphens(self):
        # The "A - Approved" -> "a---approved" shape is pinned at the
        # slugify level too (test_github_style_keeps_every_hyphen_of_a_
        # spaced_dash); only the space-run form needs its own test here
        # (#1553).
        assert _github_style_slugify("a  b") == "a--b"

    def test_slash_still_strips_with_no_separator(self):
        assert _github_style_slugify("Setup/Installation") == "setupinstallation"


class TestGithubSchemeMatchesGithubSlugger:
    r"""#1482: Python's \w and github-slugger's strip set disagree on two
    character classes — Other_Number ("²", "½"), which \w kept, and combining
    marks ("\u0301"), which \w dropped — so the strip is category-based, built
    from github-slugger's own generate-regex.js rule."""

    def test_other_number_characters_are_stripped(self):
        # github-slugger removes "²" in its \xAB-\xB4 range and "½" in
        # \xBB-\xBF; Python's \w kept both, so the heading's real anchor
        # "#area-in-m" was unreachable. The "½" leaves both its flanking
        # spaces, which hyphenate one-per-space as GitHub's does.
        assert _github_style_slugify("Area in m²") == "area-in-m"
        assert _github_style_slugify("half ½ off") == "half--off"
        assert resolve_heading_anchor("#area-in-m", ["Area in m²"]) == 0

    def test_combining_marks_are_kept(self):
        # github-slugger's strip set leaves combining marks alone, where \w
        # dropped them: decomposed "cafe\u0301" must keep its accent, in
        # either normalization form.
        assert _github_style_slugify("cafe\u0301") == "cafe\u0301"
        assert _github_style_slugify("café") == "café"

    def test_enclosed_latin_letters_are_kept(self):
        # The Alphabetic carve-out inside the stripped Symbol-other category:
        # github-slugger keeps circled and squared Latin letters too.
        assert _github_style_slugify("Ⓐ Team") == "ⓐ-team"


class TestDedupKeepsEverySlugUnique:
    """#1482: the -1, -2 suffix used to be assigned without checking the
    numbered form was itself free, missing github-slugger's keep-incrementing
    behavior (BananaSlug.slug)."""

    def test_a_literal_suffixed_heading_after_duplicates_gets_a_free_slug(self):
        # The NBSP heading slugs to the same base as "Pricelist", so the
        # duplicate takes "pricelist-1" — and the heading literally titled
        # "Pricelist-1" must not collide with it.
        slugs = _slugs_with_dedup(
            ["Pricelist", "Price\xa0List", "Pricelist-1"], _github_style_slugify
        )
        assert slugs == ["pricelist", "pricelist-1", "pricelist-1-1"]

    def test_a_literal_suffixed_heading_before_duplicates_jumps_the_gap(self):
        # The first "Pricelist" repeat claims "pricelist-1" in passing; the
        # second must skip past it to a slug that is actually free.
        slugs = _slugs_with_dedup(["Pricelist-1", "Pricelist", "Pricelist"], _github_style_slugify)
        assert slugs == ["pricelist-1", "pricelist", "pricelist-2"]
