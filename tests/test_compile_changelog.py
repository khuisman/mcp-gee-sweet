"""Tests for scripts/compile_changelog.py (#1497).

The script lives outside the mcp_gee_sweet package, so it's loaded here via
importlib rather than a normal import (same pattern as
test_check_supports_all_drives.py).
"""

import importlib.util
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "compile_changelog.py"
_spec = importlib.util.spec_from_file_location("compile_changelog", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
compile_changelog_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compile_changelog_script)

main = compile_changelog_script.main
parse_fragments = compile_changelog_script.parse_fragments
compile_changelog = compile_changelog_script.compile_changelog
CompileError = compile_changelog_script.CompileError

_HEADER = """# Changelog

All notable changes to this project are documented in this file.

---

"""


def _changelog(*body: str) -> str:
    unreleased = "## [Unreleased]\n\n" + "\n".join(body)
    return f"{_HEADER}{unreleased}\n\n## [0.9.6] — 2026-11-11\n\n### Bug fixes\n\n- Old entry — #1600\n"


class TestCompileChangelog:
    def test_dates_the_unreleased_section_with_no_fragments(self):
        # The release step's old rename, unchanged: the section is dated and
        # an empty [Unreleased] reopens above it (#1497 "Done when" 3).
        assert (
            compile_changelog(
                _changelog("### Bug fixes", "", "- Old entry — #1600"),
                "0.9.7",
                "2026-12-03",
                {},
            )
            == f"""{_HEADER}## [Unreleased]

## [0.9.7] — 2026-12-03

### Bug fixes

- Old entry — #1600

---

## [0.9.6] — 2026-11-11

### Bug fixes

- Old entry — #1600
"""
        )

    def test_folds_fragments_under_an_existing_heading_after_its_entries(self):
        compiled = compile_changelog(
            _changelog("### Bug fixes", "", "- Old entry — #1600"),
            "0.9.7",
            "2026-12-03",
            {"Bug fixes": ["Fixed the walk — #1728", "Fixed the hint — #1730"]},
        )
        assert (
            compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
            == """

### Bug fixes

- Old entry — #1600
- Fixed the walk — #1728
- Fixed the hint — #1730

---

"""
        )

    def test_folds_fragments_into_a_heading_the_section_keeps_going_past(self):
        # #1731 (review): a heading that isn't the section's last ends on the
        # blank line before the next heading — the folded bullets join the
        # entries above that blank instead of splitting the list after it.
        compiled = compile_changelog(
            _changelog(
                "### New features",
                "",
                "- Old feature — #1600",
                "",
                "### New tools",
                "",
                "- Old tool — #1600",
            ),
            "0.9.7",
            "2026-12-03",
            {"New features": ["A new feature — #1733"]},
        )
        assert (
            compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
            == """

### New features

- Old feature — #1600
- A new feature — #1733

### New tools

- Old tool — #1600

---

"""
        )

    def test_opens_missing_headings_in_section_order(self):
        compiled = compile_changelog(
            _changelog(),
            "0.9.7",
            "2026-12-03",
            {"Bug fixes": ["A fix — #1728"], "New features": ["A feature — #1729"]},
        )
        assert (
            compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
            == """

### New features

- A feature — #1729

### Bug fixes

- A fix — #1728

---

"""
        )

    def test_wraps_a_multiline_fragment_like_the_files_own_entries(self):
        compiled = compile_changelog(
            _changelog("### Bug fixes"),
            "0.9.7",
            "2026-12-03",
            {"Bug fixes": ["First line of the entry\nsecond line of the entry — #1728"]},
        )
        assert (
            compiled.split("### Bug fixes")[1].split("## [0.9.6]")[0]
            == """

- First line of the entry
  second line of the entry — #1728

---

"""
        )

    def test_an_upcoming_change_subsection_stays_with_the_release(self):
        # The release step moves an Upcoming change subsection with the
        # release that announced it; dating the section must not split it.
        compiled = compile_changelog(
            _changelog(
                "### Upcoming change",
                "",
                "- Text supplied by the maintainer",
                "",
                "### Bug fixes",
                "",
                "- Old entry — #1600",
            ),
            "0.9.7",
            "2026-12-03",
            {"Bug fixes": ["A fix — #1728"]},
        )
        dated = compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
        assert dated.index("Upcoming change") < dated.index("A fix — #1728")

    def test_folds_into_an_empty_heading_the_section_keeps_going_past(self):
        # #1741 (review): an empty heading in the middle of a section takes
        # the blank line after it as the folded entries' separator, so the
        # fold reads as the heading's own list instead of joining the one
        # below it.
        compiled = compile_changelog(
            _changelog("### New features", "", "### Bug fixes", "", "- Old entry — #1600"),
            "0.9.7",
            "2026-12-03",
            {"New features": ["A feature — #1733"]},
        )
        assert (
            compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
            == """

### New features

- A feature — #1733

### Bug fixes

- Old entry — #1600

---

"""
        )

    def test_a_version_the_changelog_already_carries_is_refused(self):
        # #1741 (review): running the compile again for a version that's
        # already dated would open a second ## [X.Y.Z] heading; a rerun has
        # to refuse instead.
        compiled = compile_changelog(_changelog("### Bug fixes"), "0.9.7", "2026-12-03", {})
        try:
            compile_changelog(compiled, "0.9.7", "2026-12-04", {})
        except CompileError as error:
            assert "0.9.7" in str(error)
        else:
            raise AssertionError("a second cut of the same version compiled")

    def test_a_subheading_the_script_does_not_know_is_refused(self):
        # #1741 (review): a ### heading that isn't in SECTION_ORDER used to
        # escape as a raw ValueError traceback the moment a fragment needed a
        # heading placed past it; it's a CompileError naming the heading now.
        try:
            compile_changelog(
                _changelog(
                    "### Notes",
                    "",
                    "- A hand-added note",
                    "",
                    "### Bug fixes",
                    "",
                    "- Old entry — #1600",
                ),
                "0.9.7",
                "2026-12-03",
                {"New tools": ["A tool — #1729"]},
            )
        except CompileError as error:
            assert "Notes" in str(error)
        else:
            raise AssertionError("an unknown subheading compiled")

    def test_a_heading_in_another_case_takes_the_fragment(self):
        # #1741 (review): a near-miss like '### Bug Fixes' is where a fix
        # fragment folds, not a heading a second, case-correct copy of it
        # opens below it.
        compiled = compile_changelog(
            _changelog("### Bug Fixes", "", "- Old entry — #1600"),
            "0.9.7",
            "2026-12-03",
            {"Bug fixes": ["A fix — #1728"]},
        )
        dated = compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
        assert dated.lower().count("### bug fixes") == 1
        assert "### Bug Fixes" in dated
        assert "- Old entry — #1600\n- A fix — #1728" in dated

    def test_a_new_heading_places_around_one_in_another_case(self):
        # #1741 (review): a heading a fragment opens is placed by its order
        # against the headings already there, and one carried in another case
        # kept that place too — `SECTION_ORDER.index` on the file's own
        # spelling of it stopped the compile with a raw ValueError.
        compiled = compile_changelog(
            _changelog("### Bug Fixes", "", "- Old entry — #1600"),
            "0.9.7",
            "2026-12-03",
            {"New tools": ["A tool — #1729"]},
        )
        dated = compiled.split("## [0.9.7] — 2026-12-03")[1].split("## [0.9.6]")[0]
        assert "### New tools" in dated
        assert dated.index("### New tools") < dated.index("### Bug Fixes")
        assert "- A tool — #1729" in dated

    def test_a_duplicate_subheading_is_refused(self):
        # #1741 (review): _heading_spans keeps the first of a duplicated
        # heading, so a fold split its entries between the two; the compile
        # refuses a section that carries one twice.
        try:
            compile_changelog(
                _changelog(
                    "### Bug fixes",
                    "",
                    "- Old entry — #1600",
                    "",
                    "### Bug fixes",
                    "",
                    "- Another old entry — #1601",
                ),
                "0.9.7",
                "2026-12-03",
                {"Bug fixes": ["A fix — #1728"]},
            )
        except CompileError as error:
            assert "twice" in str(error)
        else:
            raise AssertionError("a duplicated subheading compiled")

    def test_a_changelog_without_an_unreleased_section_is_refused(self):
        try:
            compile_changelog("# Changelog\n\n## [0.9.6] — 2026-11-11\n", "0.9.7", "2026-12-03", {})
        except CompileError as error:
            assert "[Unreleased]" in str(error)
        else:
            raise AssertionError("an undatable changelog compiled")


class TestParseFragments:
    def _dir(self, tmp_path, **files: str) -> Path:
        fragments = tmp_path / "changelog.d"
        fragments.mkdir()
        for name, content in files.items():
            (fragments / name).write_text(content, encoding="utf-8")
        return fragments

    def test_groups_fragments_by_heading_in_pr_number_order(self, tmp_path):
        fragments = self._dir(
            tmp_path,
            **{
                "1730.fix.md": "Second — #1730",
                "1728.fix.md": "First — #1728",
                "1729.feature.md": "A feature — #1729",
            },
        )
        assert parse_fragments(fragments) == {
            "New features": ["A feature — #1729"],
            "Bug fixes": ["First — #1728", "Second — #1730"],
        }

    def test_the_fragment_readme_and_dotfiles_are_not_fragments(self, tmp_path):
        fragments = self._dir(
            tmp_path,
            **{
                "README.md": "not a fragment",
                ".gitignore": "ignored",
                "1728.fix.md": "A fix — #1728",
            },
        )
        assert parse_fragments(fragments) == {"Bug fixes": ["A fix — #1728"]}

    def test_the_repos_own_fragments_parse(self):
        # #1741 (review): a wrong name, type or an empty or bullet-carrying
        # fragment under the repo's own changelog.d/ fails here, in its own
        # PR, instead of at the release cut.
        parse_fragments(Path(__file__).resolve().parent.parent / "changelog.d")

    def test_a_wrongly_named_file_is_refused(self, tmp_path):
        fragments = self._dir(tmp_path, **{"my-fix.md": "A fix — #1728"})
        try:
            parse_fragments(fragments)
        except CompileError as error:
            assert "my-fix.md" in str(error)
        else:
            raise AssertionError("a wrongly named fragment parsed")

    def test_an_unknown_type_is_refused(self, tmp_path):
        fragments = self._dir(tmp_path, **{"1728.mistake.md": "A fix — #1728"})
        try:
            parse_fragments(fragments)
        except CompileError as error:
            assert "mistake" in str(error)
        else:
            raise AssertionError("an unknown fragment type parsed")

    def test_a_fragment_that_already_carries_the_bullet_is_refused(self, tmp_path):
        fragments = self._dir(tmp_path, **{"1728.fix.md": "- A fix — #1728"})
        try:
            parse_fragments(fragments)
        except CompileError as error:
            assert "'- '" in str(error)
        else:
            raise AssertionError("a bullet-carrying fragment parsed")

    def test_an_empty_fragment_is_refused(self, tmp_path):
        fragments = self._dir(tmp_path, **{"1728.fix.md": "  \n"})
        try:
            parse_fragments(fragments)
        except CompileError as error:
            assert "empty" in str(error)
        else:
            raise AssertionError("an empty fragment parsed")


class TestMain:
    def _run(self, tmp_path, changelog_text, **files: str):
        changelog = tmp_path / "CHANGELOG.md"
        changelog.write_text(changelog_text, encoding="utf-8")
        fragments = tmp_path / "changelog.d"
        fragments.mkdir(exist_ok=True)
        for name, content in files.items():
            (fragments / name).write_text(content, encoding="utf-8")
        code = main(
            ["0.9.7", "2026-12-03", "--changelog", str(changelog), "--fragments", str(fragments)]
        )
        return (
            code,
            changelog.read_text(encoding="utf-8"),
            sorted(p.name for p in fragments.iterdir()),
        )

    def test_compiles_and_deletes_the_fragments_it_used(self, tmp_path):
        code, text, remaining = self._run(
            tmp_path,
            _changelog("### Bug fixes", "", "- Old entry — #1600"),
            **{"1728.fix.md": "Fixed the walk — #1728", "README.md": "not a fragment"},
        )
        assert code == 0
        assert remaining == ["README.md"]
        assert "## [0.9.7] — 2026-12-03" in text
        assert "- Old entry — #1600\n- Fixed the walk — #1728" in text
        assert text.split("## [Unreleased]")[1].startswith("\n\n## [0.9.7]")

    def test_a_bad_fragment_leaves_the_changelog_untouched(self, tmp_path):
        original = _changelog("### Bug fixes")
        code, text, _remaining = self._run(
            tmp_path, original, **{"1728.mistake.md": "A fix — #1728"}
        )
        assert code == 1
        assert text == original

    def test_a_directory_named_like_a_fragment_never_fails_the_compile(self, tmp_path):
        # #1741 (review): a directory named like a fragment isn't one — the
        # compile deletes only the files it read, so its unlink can't raise
        # after the changelog was already dated.
        changelog = tmp_path / "CHANGELOG.md"
        changelog.write_text(_changelog("### Bug fixes"), encoding="utf-8")
        fragments = tmp_path / "changelog.d"
        fragments.mkdir()
        (fragments / "1728.fix.md").write_text("Fixed the walk — #1728", encoding="utf-8")
        (fragments / "123.fix.md").mkdir()
        code = main(
            ["0.9.7", "2026-12-03", "--changelog", str(changelog), "--fragments", str(fragments)]
        )
        assert code == 0
        assert (fragments / "123.fix.md").is_dir()
        assert "## [0.9.7] — 2026-12-03" in changelog.read_text(encoding="utf-8")
        assert sorted(p.name for p in fragments.iterdir()) == ["123.fix.md"]

    def test_a_fragment_that_cannot_be_deleted_leaves_the_changelog_undated(self, tmp_path):
        # #1741 (review): the fragments go before the changelog is written,
        # so a run whose unlink fails dates nothing instead of leaving a
        # dated changelog behind that a rerun would date twice. Each platform
        # gets that failure its own way: chmod(0o555) on the directory stops
        # POSIX unlinking a file inside it, and Windows ignores the chmod, so
        # there the fragment itself is also held open — Windows refuses to
        # unlink an open file (no FILE_SHARE_DELETE), and POSIX doesn't, so
        # one of the two fails everywhere and the other is harmless.
        original = _changelog("### Bug fixes")
        changelog = tmp_path / "CHANGELOG.md"
        changelog.write_text(original, encoding="utf-8")
        fragments = tmp_path / "changelog.d"
        fragments.mkdir()
        fragment = fragments / "1728.fix.md"
        fragment.write_text("Fixed the walk — #1728", encoding="utf-8")
        held = fragment.open("r")
        fragments.chmod(0o555)
        try:
            code = main(
                [
                    "0.9.7",
                    "2026-12-03",
                    "--changelog",
                    str(changelog),
                    "--fragments",
                    str(fragments),
                ]
            )
        finally:
            held.close()
            fragments.chmod(0o755)
        assert code == 1
        assert changelog.read_text(encoding="utf-8") == original

    def test_a_bad_version_or_date_is_refused(self, tmp_path):
        code, text, _remaining = self._run(
            tmp_path, _changelog("### Bug fixes"), **{"1728.fix.md": "A fix — #1728"}
        )
        assert code == 0 and text  # sanity: the fixture runs clean
        changelog = tmp_path / "CHANGELOG.md"
        changelog.write_text(_changelog("### Bug fixes"), encoding="utf-8")
        assert (
            main(
                [
                    "next",
                    "2026-12-03",
                    "--changelog",
                    str(changelog),
                    "--fragments",
                    str(tmp_path / "changelog.d"),
                ]
            )
            == 1
        )
        assert (
            main(
                [
                    "0.9.7",
                    "today",
                    "--changelog",
                    str(changelog),
                    "--fragments",
                    str(tmp_path / "changelog.d"),
                ]
            )
            == 1
        )
        assert "## [Unreleased]" in changelog.read_text(encoding="utf-8")
        assert changelog.read_text(encoding="utf-8") == _changelog("### Bug fixes")
